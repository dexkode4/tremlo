# Tremlo

See the tremor before you ship. Tremlo loads your Terraform, Kubernetes and CI/CD files into a single
[Relate](https://relatedb.ai) graph file and answers three questions with the exact dependency path as
evidence: **what breaks if I change this, which change caused this outage, and what is in PCI scope.**

![Tremlo's browser view answering "Why is checkout failing?": the change chg-0412 to the sg-payments firewall is highlighted, with the path checkout → payments → sg-payments ← chg-0412 and the Cypher query that found it](docs/img/web-view.png)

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

- **The data:** the sample infrastructure is synthetic (35 nodes). The ingesters read the shapes used in [sample-infra/](sample-infra/), and the rules are written down in [sample-infra/CONVENTIONS.md](sample-infra/CONVENTIONS.md).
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
git clone <this repository> tremlo && cd tremlo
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
| `tremlo blast sg-payments` | Blast radius: everything that depends on a node, the pipelines that deploy those nodes, and any PCI data involved. |
| `tremlo pci` | PCI scope: every in-scope node, with the reason and the path that pulled it in. |
| `tremlo find "payments firewall"` | Search nodes by plain text. |
| `tremlo stats` | Node and edge counts in the store. |
| `tremlo ingest sample-infra/ --reset` | Rebuild the store from the files (safe to re-run without `--reset`). |
| `tremlo export` | Write the browser view's data (`web/graph.json`, `web/graph.js`). |
| `tremlo ask "..."` | Plain-English questions answered by an LLM through the same queries. Optional, and needs a key (see below). |
| `tremlo mcp-config` | Print a ready-to-paste MCP config. |

Every node argument takes an exact id (`sg-payments`) or plain text (`"the payments firewall"`). Add `--json`
to `why`, `blast`, `pci` or `find` for machine-readable output. `make test` runs the test suite (300+ tests), which builds
their own temporary stores and never modify `data/tremlo.rl`.

### Browser view

```bash
make web          # serves http://localhost:8000 (Ctrl+C to stop)
```

Or open `web/index.html` directly in a browser: it needs no server and no internet, because Cytoscape.js is
bundled in `web/vendor/`.

- **Questions:** pick a question on the right and watch the "tremor" spread hop by hop. The path and the Cypher that produced it appear underneath.
- **Any node:** click a service, data store or resource to see its properties and connections. Two buttons, **What breaks if this changes?** and **Why is this failing?**, play the same animation for that node.
- **Filters:** the chips show or hide pipelines and changes. A red ring marks the PCI data store.
- **Links:** you can link straight to a question, for example `web/index.html#why:checkout` or `#blast:payments-db`.

The page doesn't query the database. `tremlo export` runs the same Relate queries as the commands above and
saves the answers, so the page and the terminal always agree. After you change the store, run
`tremlo export` again.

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
| `LLM_MODEL` | optional override. Defaults: `claude-opus-5-5` (Anthropic), `gpt-6.2-sol` (OpenAI) |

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

## Where the data lives

- **The graph:** [`data/tremlo.rl`](data/tremlo.rl), one Relate file committed to the repository. Inspect it with `tremlo stats`, with Python (`relate.connect("data/tremlo.rl", read_only=True)`) or with the `relate` CLI (`relate --database data/tremlo.rl --read-only`).
- **The sources it is built from:** [`sample-infra/`](sample-infra/), which has Terraform state, Kubernetes manifests, GitHub Actions workflows and `changes.json`.
- **Where Tremlo looks:** in the project folder (the one holding `data/` and `sample-infra/`). An editable install (`pip install -e .`) finds it automatically. After a plain `pip install .`, run commands from inside the project folder, or set `TREMLO_HOME` to it.
- **To rebuild it:** run `tremlo ingest sample-infra/ --reset` (or `make ingest`), then `tremlo export` to refresh the browser view.
- **The browser view's data:** [`web/graph.json`](web/graph.json) and [`web/graph.js`](web/graph.js), generated from the store.

## AI usage

- **Building Tremlo:** the code, tests, sample data, task breakdown and this README were written with
  **Claude Code** (Anthropic's coding agent), using the models **Claude Opus 5.5** and **Claude Sonnet 5.5**.
  The project owner set the design in [DESIGN.md](DESIGN.md), directed the work milestone by milestone, and
  reviewed and tested the results.
- **At runtime, only `tremlo ask` uses an LLM, and it is optional.** Every other command, the browser view and
  MCP are deterministic graph queries with no model involved.
  - **Providers:** **Anthropic** (default model `claude-opus-5-5`) or **OpenAI** (default model `gpt-6.2-sol`), chosen with `LLM_PROVIDER`.
  - **Keys:** they go in `.env` as `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` (copy [.env.example](.env.example)).
  - **Live testing:** the OpenAI path was tested live with `gpt-6-luna` on the three demo questions. The Anthropic path is tested against the real SDK with a stubbed HTTP server, not live.
  - **What leaves your machine:** Tremlo sends the question and the tool results (graph data) to the provider you choose. OpenAI keeps Responses API requests by default, because Tremlo links turns by response id.

## License

[MIT](LICENSE). Cytoscape.js in `web/vendor/` is © The Cytoscape Consortium, under the MIT license.
