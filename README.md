# Tremlo

See the tremor before you ship. Tremlo loads your Terraform, Kubernetes and CI/CD files into a single
[Relate](https://relatedb.ai) graph file and answers three questions with the exact dependency path as
evidence: **what could be affected if I change this, which change caused this outage, and what is in PCI scope.**

▶ **[Watch the 2-minute demo](https://youtu.be/iQSEDcCqchc)** · **[Try the browser view](https://dexkode4.github.io/tremlo/#why:checkout)** (no install;
it shows the sample graph and the answers exported from it. The CLI, `tremlo ask` and MCP need a clone: see
[Setup and run](#setup-and-run))

**The graph is persisted and committed:** [`data/tremlo.rl`](data/tremlo.rl) (about 76 KB) is the Relate store every
answer comes from. Open it read-only with `tremlo stats`, Python or the `relate` CLI; see
[Where the data lives](#where-the-data-lives).

![Tremlo's browser view during the planted incident (red incident strip, checkout marked FAILING) answering "Why is checkout failing?": the change chg-0412 to the sg-payments firewall is highlighted, with the path checkout → payments → sg-payments ← chg-0412 and the Cypher query that found it](docs/img/web-view.png)

```text
$ tremlo why "checkout 502s"          # output abridged
Resolved 'checkout 502s' → checkout (Service, text match)
 #  Change    Summary                                      Changed node  Hops  Score
 1  chg-0412  Tighten sg-payments ingress to 10.0.2.0/24   sg-payments      2   1.67
 2  chg-0410  Scale auth from 3 to 5 replicas              auth             1   0.59

  checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412
```

## Use case

Infrastructure dependencies are spread across Terraform state, Kubernetes manifests and CI/CD pipelines, so
engineers change things blind:

- **Before a change:** "If I modify this security group, database or service, what breaks?"
- **During an incident:** "Checkout is throwing 502s. Which recent change caused it?"
- **For compliance:** "Which systems are in PCI scope, and why?"

Each answer is a **path through relationships**, not a row in a table, which is why a graph fits. Tremlo is
for platform, SRE and DevOps engineers on call or about to ship, and for the security and compliance people
who have to scope an audit.

The relationships that matter:

- **Dependency edges** (`DEPENDS_ON`, `READS_FROM`, `WRITES_TO`) give the blast radius and the PCI scope.
- **Change edges** (`MODIFIES`, `PRODUCED_BY`) tie each recent commit, pull request or `terraform apply` to what it touched, which is how root cause works.
- **Deploy edges** (`DEPLOYS`) show which pipeline would ship a fix or a rollback.

The repository includes a small, believable e-commerce stack in [sample-infra/](sample-infra/) with a
**planted incident**. Two hours before checkout started failing, change `chg-0412` tightened the
`sg-payments` firewall to `10.0.2.0/24`, but checkout runs in `10.0.1.0/24`. Decoy changes, including one
that is closer in the graph, make the root-cause ranking earn its answer.

### What is simplified

This is a hackathon build, so some things are deliberately simple:

- **The data:** the sample infrastructure is synthetic (35 nodes). The ingesters read the shapes used in [sample-infra/](sample-infra/), and the rules are written down in [sample-infra/CONVENTIONS.md](sample-infra/CONVENTIONS.md). The Terraform ingester also reads real `terraform show -json` output; see [Tested on real Terraform state](#tested-on-real-terraform-state).
- **Kubernetes links:** security-group, IAM-role and read/write links come from `tremlo.io/*` annotations on the Deployments. Real manifests don't carry these.
- **Changes:** they come from `changes.json`, not from live git or CI history.
- **Incident time:** it's fixed at `2026-11-30T16:00:00Z` and stored in the graph, so `tremlo why` gives the same answer every run. Use `--at` and `--window` to ask about other times.
- **Root-cause ranking:** it's a transparent heuristic, not proof. It multiplies a type weight by a mix of closeness and recency, and the weights are tuned to this sample.
- **PCI scope:** it uses a simplified version of PCI DSS's "connected systems" rule and covers PCI only. It is a starting point for an assessor, not a compliance verdict.

## How it uses Relate

- **Mode:** single file, [`data/tremlo.rl`](data/tremlo.rl), opened in-process by the embedded Python library (`relate.connect`). No server is involved.
- **Why this mode:**
  - *Portable:* one file you can commit and copy.
  - *Inspectable:* judges open the same file with Python, the `relate` CLI or MCP.
  - *Offline:* no account, no server, no network.
  - *Fast:* every query here runs in milliseconds on a laptop.
- **What the graph models:**

  | Node label | Count | Examples | Key properties |
  |---|---|---|---|
  | `Resource` | 13 | `vpc-main`, `sg-payments`, `alb-public`, `iam-role-checkout` | `provider`, `type`, `env` |
  | `Service` | 6 | `storefront`, `checkout`, `payments` | `namespace`, `replicas`, `image`, `owner_team` |
  | `DataStore` | 4 | `payments-db`, `orders-db`, `redis-cache` | `engine`, `classification` (`pci` / `pii` / `internal`) |
  | `Pipeline` | 4 | `deploy-checkout`, `terraform-apply` | `trigger`, `repo`, `paths` |
  | `Change` | 8 | `chg-0412` | `ts`, `author`, `summary`, `pr` |

  Every node also has the label `:Node`, plus `id`, `name`, `kind`, `description` and `source`.

  | Relationship | From → to | Count | Meaning |
  |---|---|---|---|
  | `DEPENDS_ON` | Service / Resource / DataStore → Service / Resource | 38 | needs it to work |
  | `READS_FROM` | Service → DataStore | 5 | reads data |
  | `WRITES_TO` | Service → DataStore | 4 | writes data |
  | `DEPLOYS` | Pipeline → node | 20 | the pipeline ships it |
  | `MODIFIES` | Change → node | 7 | the change touched it |
  | `PRODUCED_BY` | Change → Pipeline | 6 | the change shipped through it |

- **Relate features used:**
  - **Embedded Python library:** ingestion with idempotent `MERGE`, one transaction per source, and every query.
  - **Single-file persistent store:** `data/tremlo.rl` is committed to the repository.
  - **Schema:** a uniqueness constraint on `:Node(id)`.
  - **Variable-length path queries:** for example `<-[:DEPENDS_ON|READS_FROM|WRITES_TO*1..6]-` for blast radius and `*0..6` for root cause. Every command prints the Cypher it ran.
  - **Full-text index and `SEARCH ... FULLTEXT INDEX`:** turns phrases like "checkout 502s" or "the payments firewall" into node ids.
  - **Read-only connections:** every query command, the browser export and the AI agent open the store read-only.
  - **MCP server:** `relate serve --mcp stdio --read-only` lets any MCP agent query the same file.
  - **Not used:** vector search and the WebAssembly build. Vector search would need an embedding model to install, and the WebAssembly build cannot open `.rl` files. The findings are in [docs/relate-notes.md](docs/relate-notes.md).

## Setup and run

**You need:** Python 3.10 or newer, and `make` (optional). No account, API key or internet connection is
needed after installing. Tested on macOS with Python 3.12 and 3.14.

On a Mac, the built-in `python3` is often 3.9, which is too old. `make install` checks this and says so.
Install a newer Python (python.org, or `brew install python`), then run `make install PYTHON=python3.12`
(with the version you installed).

```bash
git clone https://github.com/dexkode4/tremlo.git && cd tremlo
make install      # creates .venv and installs Tremlo (under a minute)
make demo         # runs the three core questions against the committed graph
```

`make demo` runs `tremlo why "checkout 502s"`, `tremlo blast sg-payments` and `tremlo pci`.

Without `make` (on Windows, use `.venv\Scripts\` instead of `.venv/bin/`):

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/tremlo why "checkout 502s"
```

To use plain `tremlo` instead of `.venv/bin/tremlo`, activate the virtual environment first with
`source .venv/bin/activate`.

### Commands

| Command | What it does |
|---|---|
| `tremlo why "checkout 502s"` | Root cause: recent changes to the failing node or anything it depends on, ranked, with paths. Options: `--window 72h`, `--at <ISO time>`. |
| `tremlo blast sg-payments` | Tremor check (blast radius): everything that depends on a node, so could be affected if it changes, plus the pipelines that deploy those nodes and any PCI data involved. It shows what to check, not what will definitely break: Tremlo doesn't yet look at what the change itself does. |
| `tremlo pci` | PCI scope: every in-scope node, with the reason and the path that pulled it in. |
| `tremlo find "payments firewall"` | Search nodes by plain text. |
| `tremlo stats` | Node and edge counts in the store. |
| `tremlo ingest sample-infra/ --reset` | Rebuild the store from the files (safe to re-run without `--reset`). |
| `tremlo export` | Write the browser view's data (`web/graph.json`, `web/graph.js`). With `--out <folder>`, it writes there and copies the page in too. |
| `tremlo ask "..."` | Plain-English questions answered by an LLM through the same queries. Optional, and needs a key (see below). |
| `tremlo mcp-config` | Print a ready-to-paste MCP config. |

Every node argument takes an exact id (`sg-payments`) or plain text (`"the payments firewall"`). Add `--json`
to `why`, `blast`, `pci` or `find` for machine-readable output. `make test` runs the test suite (300+ tests). The tests build
their own temporary stores and never modify `data/tremlo.rl`.

### Browser view

```bash
make web          # serves http://localhost:8000 (Ctrl+C to stop)
```

Or open `web/index.html` directly in a browser. It is one self-contained file (code, styles and fonts
inlined), so it needs no server and no internet. The same page is published at
<https://dexkode4.github.io/tremlo/> by [.github/workflows/pages.yml](.github/workflows/pages.yml) on every
push that changes `web/`.

By default the graph reads top to bottom: arrows point to what each thing needs, so services are at the top and the infrastructure they rely on is below them. Every node is a tile with an
icon for its kind (server, database, firewall, network, key, bucket, change, pipeline); dashed lines are
changes and deploys. A legend in the bottom right of the graph explains the lines and the PCI badge.

- **Incident strip:** when the store records an incident (`incident` and `incident_node` in `changes.json`), a red strip under the title says what is failing and since when, and the failing service carries a red **FAILING** badge. **Find the cause** runs the root-cause question for it. The × hides the strip.
- **Ask tab:** pick one of the three questions and watch the "tremor" spread hop by hop. The **Answer** tab lists each result with its path and shows the Cypher that produced it. Click an answer to see just its path.
- **Nodes tab:** search by name and show or hide groups (pipelines and changes are hidden at first).
- **Layout:** the arrow buttons in the toolbar choose which way the graph reads: top to bottom (the default), left to right, bottom to top or right to left. The browser remembers your choice. Changing it lays the graph out again and puts dragged tiles back.
- **Arrange:** drag any tile to move it; your arrangement stays while you ask questions. The grid button in the zoom controls (bottom left), or **Reset**, puts every tile back.
- **Details tab:** click any node, on the graph or in the list, for its properties and connections. Services, data stores and resources also get two buttons, **Check tremor** (what could be affected if it changes) and **Why is this failing?**, which play the same animation for that node.
- **Light or dark:** the page follows your system setting. The moon/sun button in the top right switches it, and the browser remembers your choice.
- **Links:** link straight to a question or a node, for example `web/index.html#why:checkout`, `#blast:payments-db`, `#pci` or `#node:payments`.

The page doesn't query the database. `tremlo export` runs the same Relate queries as the commands above and
saves the answers, so the page and the terminal always agree. After you change the store, run
`tremlo export` again.

The page's source is in `web-src/` (React, [React Flow](https://reactflow.dev) and dagre for the layout,
Lucide icons, IBM Plex fonts). You only need it to change the page itself: `make web-build` rebuilds
`web/index.html` (requires Node.js 20.19+ or 22.12+). Running Tremlo never needs Node.js. CI fails if the
committed page doesn't match a fresh build of its source.

### Optional: plain-English questions with `tremlo ask`

```bash
cp .env.example .env    # then fill in one provider and its key
tremlo ask "checkout is throwing 502s, what changed?"
```

The model calls Tremlo's own queries as tools (at most 6 calls per question), prints each call, and must
answer only from their results and quote the evidence path. Its `run_cypher` tool rejects any write, and the
store is opened read-only anyway. Without a key, `tremlo ask` prints the plain command that answers your
question instead.

| Setting in `.env` | Values |
|---|---|
| `LLM_PROVIDER` | `anthropic` (default) or `openai` |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | your key for the chosen provider |
| `LLM_MODEL` | optional override. Defaults: `claude-opus-5-5` (Anthropic), `gpt-6-luna` (OpenAI) |

This feature is paid by whoever supplies the key: judges use their own. `.env` is git-ignored, so never put a
key anywhere else.

### Use Tremlo's graph from any MCP agent

Relate ships a Model Context Protocol server, so Claude Desktop, Claude Code or any MCP client can query the
same graph directly. Tremlo serves it **read-only**.

1. Install the `relate` command-line tool (the Python package does not include it):
   <https://relatedb.ai/docs/get-started/install/>. The CLI sends anonymous usage metrics by default; turn
   them off with `relate telemetry off` (check with `relate telemetry status`).
2. Print a config with your absolute paths filled in:

   ```bash
   tremlo mcp-config
   ```

3. Add it to your client:
   - **Claude Desktop:** paste the `mcpServers` entry into `claude_desktop_config.json` (on macOS, `~/Library/Application Support/Claude/claude_desktop_config.json`), then restart the app. There's an example with placeholders in [mcp/claude_desktop_config.example.json](mcp/claude_desktop_config.example.json).
   - **Claude Code:** `claude mcp add tremlo -- /path/to/relate serve --mcp stdio --database /path/to/tremlo/data/tremlo.rl --read-only`, using the command and paths that `tremlo mcp-config` printed.

The server offers two tools: `get_schema` (labels, properties and relationship types) and `read_cypher` (one
read-only Cypher query, with the argument `statement`). Try:

- *"Using the tremlo tools, what is the shortest dependency path from `checkout` to `sg-payments`, and which change touched `sg-payments`?"*
- *"Which services read from or write to a data store classified as `pci`?"*

Writes are refused, and `write_cypher` is not even listed. Tremlo's tests start the server exactly as the
config describes and check both a read and a refused write. They do not drive a desktop app.

### From demo to production

This repository runs on built-in sample data. This section describes how a company would run Tremlo on its
own infrastructure. Each step is marked **(works today)** or **(planned)**: the planned parts are not built
yet.

**Tremlo is a tool, not a service.** Like `git` or `terraform`, each company installs it in its CI jobs and on
engineers' laptops. Nothing is hosted, no account is needed, and a company's data never leaves its own
repositories.

**Setup, once:**

1. **Install Tremlo** where it will run (works today):

   ```bash
   pip install "git+https://github.com/dexkode4/tremlo.git"
   ```

2. **Create a private "infra-graph" git repository** that holds:
   - `infra/`: the inputs (a `terraform show -json` export, Kubernetes manifests, deploy workflows)
   - `changes/`: one small JSON record per change
   - `tremlo.rl`: the built graph
   - `web/`: the exported browser view

   The repo layout and the CI templates are planned. A `tremlo init` command to set it up is planned too.

**Every day, automatically:**

```text
 Developer merges a PR
        │
        ▼
 Deploy pipeline (any CI)
   1. deploys the service or runs terraform apply              (unchanged)
   2. tremlo record-change … → pushes changes/<time>-<what>.json to the infra-graph repo  (planned)
        │
        ▼
 Graph build job, in the infra-graph repo (on each new change, and nightly)
   1. export current Terraform state, copy manifests and workflows into infra/
   2. tremlo ingest infra/ --db tremlo.rl --reset             (works today)
   3. tremlo export --db tremlo.rl --out web/                 (works today)
   4. commit tremlo.rl and web/
   5. publish web/ to an internal URL                          (planned CI template)
```

The pipelines **push** what they did. Tremlo never needs credentials for your cloud, cluster or CI system.
The only secret is a CI token that can push to the one infra-graph repository. The graph is therefore at most
a few minutes behind production.

**When someone needs an answer**, they `git pull` the infra-graph repo and ask the local copy. Answers come
from the file on disk, offline.

| Moment | What they run | Status |
|---|---|---|
| Before a risky change | `tremlo blast "<what is changing>" --db tremlo.rl` (check the tremor) | works today |
| Same, automatically in PR review: CI posts the tremor check as a PR comment | (CI template) | planned |
| During an outage | `tremlo why "checkout 502s" --db tremlo.rl` looks back from now and names the likely change, with the path. Nothing to paste. | works today, once changes are recorded |
| Same, started by an alert (PagerDuty, Alertmanager) at the alert's time | `tremlo why <service> --at <alert time>` | planned hook |
| Several incidents at once: one strip line and FAILING badge per failing service, each checked from its own start time, plus a **shared cause** check (recent changes that every failing service depends on, ranked first) | `incidents` list in `changes.json` | planned (today: one incident) |
| Plain English, browser view, MCP | `tremlo ask`, `web/index.html`, `tremlo mcp-config` | works today |
| Compliance review | `tremlo pci --db tremlo.rl` | works today |

### Tested on real Terraform state

Beyond the sample, Tremlo was run on the state of a small real AWS deployment (a VPC, two subnets, two
security groups, an IAM role and an S3 bucket): 7 nodes and 5 dependency edges, no warnings. Real state refers to
resources by cloud id (`vpc-0a9f…`) and Terraform address (`aws_vpc.main`) rather than by name; Tremlo matches
all of these, reads child modules, skips data sources, and keeps resources that share a name apart. Kubernetes
ingest still relies on the `tremlo.io/*` annotations described in [CONVENTIONS.md](sample-infra/CONVENTIONS.md),
which real manifests don't carry yet.

To try it on your own Terraform, put the four inputs in one folder (the Kubernetes, workflow and change inputs
can be empty) and build a separate store, so the committed `data/tremlo.rl` is untouched:

```bash
mkdir -p my-infra/terraform my-infra/k8s my-infra/.github/workflows
terraform show -json > my-infra/terraform/terraform.tfstate.json   # run where your Terraform lives
echo '{"changes": []}' > my-infra/changes.json
tremlo ingest my-infra --db /tmp/mine.rl --reset
tremlo blast <resource name> --db /tmp/mine.rl
```

To see it in the browser: `tremlo export --db /tmp/mine.rl --out /tmp/mine-web` writes the data and a copy of
the page into that folder; open `/tmp/mine-web/index.html`.

**What each question needs from your files.** The tremor check works from Terraform alone; the others need a
little more. Keep all four inputs in place: the `k8s/` and `.github/workflows/` folders must exist, even empty.

| Question | Needs | Without it |
|---|---|---|
| `tremlo blast <node>` (tremor check) | Terraform state only | — |
| `tremlo why <node>` (root cause) | Entries in `changes.json`, each naming the node ids it changed (example below). It looks back 24 hours from now; use `--at <time>` and `--window` for older changes. | "No changes to this node or anything it depends on" |
| `tremlo pci` (PCI scope) | A database (`aws_db_instance` or `aws_elasticache_cluster`) tagged `classification = "pci"` in Terraform | "PCI scope: 0 nodes" |
| Links from services to infrastructure | Kubernetes Deployments with `tremlo.io/*` annotations ([CONVENTIONS.md](sample-infra/CONVENTIONS.md#kubernetes-k8syaml)) | Services appear, but unconnected to Terraform resources |

A minimal `changes.json` (`modifies` takes node ids, as `tremlo find` shows them; `author`, `pr` and `pipeline`
are optional):

```json
{"changes": [
  {"id": "chg-1", "ts": "2026-12-08T10:00:00Z", "summary": "Narrow the VPC CIDR", "modifies": ["main"]}
]}
```

**Viewing it without pulling.** Pulling the repo is only needed on the command line. For everyday use, the
build job can publish the result, so people open a page instead. There are three ways, from least to most work:

1. **Host Tremlo's browser view.** `web/` is a static page (`index.html` plus `graph.js`), so any static hosting
   works: an internal web server, a bucket behind the company's sign-in, or GitHub Pages. People bookmark it and
   always see the latest graph, with nothing to install. Keep it private, because this is a map of your
   infrastructure: GitHub Pages on a public repository is visible to everyone. Hosting works today; the CI step
   that publishes is planned.
2. **Build your own UI on the exported data.** `web/graph.json` holds every node and edge plus pre-computed
   answers (the tremor check and root cause for every node, with paths and the Cypher used), so it can feed a
   developer portal, a dashboard or a report in your own design. The format is documented in
   [docs/graph-json.md](docs/graph-json.md). It only covers questions answered at export time.
3. **A live UI that can ask anything.** For any node, any time window or custom Cypher, a UI needs to query the
   graph live: through Relate's read-only HTTP API (`relate serve --database tremlo.rl --read-only --http 7474`)
   or a small backend using Relate's Python or Node library. That is a service to run inside your
   infrastructure; the data still never leaves the company. Tremlo's tests do not cover the HTTP API.

**Many companies:** each one runs its own separate copy: its own repo, its own graph, its own CI steps. There
is no shared server, so there's nothing to isolate between companies. A hosted, multi-company version would
need logins, tenant isolation and trust in uploaded infrastructure data. It is deliberately out of scope
(see DESIGN.md's non-goals).

**What still has to be built for production:**

1. **Importers for more real files.** Real Terraform state already works (see above). Still to do:
   - `kubectl get … -o yaml` output, with links read from the manifests themselves instead of `tremlo.io/*` annotations
   - more Kubernetes kinds and deploy tools
   - links from Terraform resources to the Kubernetes services that use them, which real state doesn't name
2. **`tremlo record-change`**, plus reading a `changes/` folder instead of one `changes.json`.
3. **Ready-made CI templates** for the deploy step, the graph build job and publishing `web/`, plus
   `tremlo init`.
4. **Optional:** the PR comment and the alert hook.

## Where the data lives

- **The graph:** [`data/tremlo.rl`](data/tremlo.rl), one Relate file committed to the repository. Inspect it with `tremlo stats`, with Python (`relate.connect("data/tremlo.rl", read_only=True)`) or with the `relate` CLI (`relate --database data/tremlo.rl --read-only`).
- **The sources it is built from:** [`sample-infra/`](sample-infra/), which has Terraform state, Kubernetes manifests, GitHub Actions workflows and `changes.json`.
- **Where Tremlo looks:** in the project folder (the one holding `data/` and `sample-infra/`). An editable install (`pip install -e .`) finds it automatically. After a plain `pip install .`, run commands from inside the project folder, or set `TREMLO_HOME` to it.
- **To rebuild it:** run `tremlo ingest sample-infra/ --reset` (or `make ingest`), then `tremlo export` to refresh the browser view.
- **The browser view's data:** [`web/graph.json`](web/graph.json) and [`web/graph.js`](web/graph.js), generated from the store.

## AI usage

- **Building Tremlo:** the code, tests, sample data, task breakdown and this README were written with
  **Claude Code** (Anthropic's coding agent), using the models **Claude Opus 5.5** and **Claude Sonnet 5.5**.
  The project owner set the direction and requirements, shaped the design in [DESIGN.md](DESIGN.md) together
  with Claude Code, directed the work milestone by milestone, and reviewed and tested the results. No other AI tools were used to build it.
- **At runtime, only `tremlo ask` uses an LLM, and it is optional.** Every other command, the browser view and
  MCP are deterministic graph queries with no model involved.
  - **Providers:** **Anthropic** (default model `claude-opus-5-5`) or **OpenAI** (default model `gpt-6-luna`), chosen with `LLM_PROVIDER`.
  - **Keys:** they go in `.env` as `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` (copy [.env.example](.env.example)).
  - **Live testing:** the OpenAI path was tested live with `gpt-6-luna` on the three demo questions. The Anthropic path is tested against the real SDK with a stubbed HTTP server, not live.
  - **What leaves your machine:** Tremlo sends the question and the tool results (graph data) to the provider you choose. OpenAI keeps Responses API requests by default, because Tremlo links turns by response id.

## License

[MIT](LICENSE). The browser view bundles third-party code and fonts under their own licenses: React and
React Flow (MIT), dagre (MIT), Lucide icons (ISC) and IBM Plex fonts (SIL Open Font License 1.1). The exact
versions are pinned in [web-src/package.json](web-src/package.json).
