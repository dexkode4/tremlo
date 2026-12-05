# Tremlo — Design Doc

> **See the tremor before you ship.**
> An AI agent that traces blast radius, root cause, and compliance scope across your infrastructure graph — built on Relate by Neo4j.

**Status:** Draft v1 · **Owner:** Kabir · **Target:** Relate by Neo4j Hackathon · **Deadline:** Dec 11, 2026, 6:00 PM PST

---

## 0. Instructions for Claude Code (read first)

1. **Relate is new and its API is not yet verified.** Before writing project code, complete **Milestone 0** (spike): install `relate-db`, persist one node + one edge + one query to a `.rl` file, and confirm the exact Python API, Cypher subset (especially variable-length paths `*1..5`), full-text/vector search syntax, and MCP server flags against https://relatedb.ai/docs. Record findings in `docs/relate-notes.md`. Adapt this doc's code sketches to what you find — the sketches are intent, not verified API.
2. Build milestone by milestone. Each milestone has acceptance criteria; don't start the next until they pass.
3. Keep it runnable by a stranger: one clone, one install, one command to first result. No cloud accounts. LLM key optional.
4. Never commit secrets. `.env` is gitignored; ship `.env.example`.
5. Prefer small, boring, readable code over abstraction. This is a 10-day hackathon build.

---

## 1. Problem

Infrastructure dependencies are scattered across Terraform, Kubernetes manifests, and CI/CD pipelines. Engineers change things blind:

- **Before a change:** "If I modify this security group / DB / service, what breaks?"
- **During an incident:** "Checkout is throwing 502s — which recent change caused it?"
- **For compliance:** "Which systems are in PCI scope, and why?"

Each answer is a **path through relationships**, not a row in a table. Flat tools and dashboards can't show the path. A graph can.

## 2. Solution

Tremlo ingests infra-as-code into a local **Relate** graph (single `.rl` file) and exposes three graph queries plus an AI agent that answers in plain English — always returning the **path** it traversed as evidence.

## 3. Goals / Non-goals

**Goals**
- Three core queries working end-to-end: blast radius, root cause, PCI scope.
- Relate is the core of the product, not a bolt-on.
- Runs offline from a committed `data/tremlo.rl`; no cloud account needed.
- Natural-language agent (optional LLM key) that cites graph paths.
- Browser graph view that highlights the "tremor" path.
- README that follows the hackathon template exactly.

**Non-goals (explicitly cut)**
- Live cloud API ingestion (AWS/GCP/Azure).
- Real-time pricing, cost optimization, anomaly detection.
- Compliance frameworks other than PCI (no SOC 2, HIPAA, GDPR, ISO).
- Multi-provider LLM routing. One provider, configurable.
- Auth, multi-tenancy, hosted deployment.
- Any accuracy/savings claims we can't demo.

## 4. Hackathon constraints (hard requirements)

| Requirement | How Tremlo meets it |
|---|---|
| Meaningful, running Relate integration | Graph store, all queries, search, and agent tools go through Relate |
| Persistent store judges can inspect | `data/tremlo.rl` committed to repo |
| Public GitHub repo, topic `relate` (+ `relate-neo4j-hackathon`) | Owner sets topics at publish time |
| README: how/why Relate, mode, graph model, setup, data location | Section 12 template |
| Judges clone → run → see graph without asking | `make demo` / single CLI command; no key needed for core |
| Paid LLM: judges use own key; name provider, model, key location | `.env.example` + README |
| Disclose AI tools used | README "AI usage" section |
| Demo video 1–2 min | Owner records; script in Section 14 |

**Judging weights:** Relate & connected context 30 · Functionality 25 · Usefulness 20 · Docs & reproducibility 15 · Creativity 10.

## 5. Architecture

```
 sample-infra/ (Terraform state JSON, K8s YAML, GH Actions YAML, changes.json)
        │
        ▼
 ┌──────────────┐    nodes + edges     ┌────────────────────────┐
 │  Ingesters   │ ───────────────────▶ │  Relate (single file)  │
 │ tf / k8s /   │                      │   data/tremlo.rl       │
 │ gha / changes│                      │  + full-text / vector  │
 └──────────────┘                      └───────────┬────────────┘
                                                   │ Cypher (in-process)
                       ┌───────────────────────────┼──────────────────────┐
                       ▼                           ▼                      ▼
              ┌────────────────┐         ┌──────────────────┐   ┌──────────────────┐
              │ queries.py     │◀────────│ agent.py (LLM    │   │ export → web/    │
              │ blast_radius   │  tools  │ tool-calling,    │   │ graph view       │
              │ root_cause     │         │ optional)        │   │ (path highlight) │
              │ pci_scope      │         └──────────────────┘   └──────────────────┘
              │ find_node      │
              └───────┬────────┘
                      ▼
                 CLI (tremlo ...)        + Relate MCP server (read-only) for external agents
```

**Relate usage surfaces (each one earns judging points — document all in README):**
1. Embedded Python library — ingestion + queries, in-process.
2. Single-file persistent mode — `data/tremlo.rl`.
3. Full-text and/or vector search — map free text ("checkout 502s") to a node (hybrid retrieval).
4. MCP server, read-only — `relate serve --mcp stdio --database ./data/tremlo.rl --read-only` so Claude Desktop/Code or any MCP agent can query the graph directly. Provide a ready-made config snippet.
5. (Stretch) WebAssembly build for the browser graph view.

## 6. Repo layout

```
tremlo/
├── DESIGN.md                 # this file
├── README.md                 # hackathon template (Section 12)
├── pyproject.toml            # package + `tremlo` console script
├── Makefile                  # install / ingest / demo / test
├── .env.example              # LLM_PROVIDER, LLM_MODEL, API key name
├── .gitignore
├── tremlo/
│   ├── __init__.py
│   ├── __main__.py           # CLI entry (typer or argparse)
│   ├── config.py             # paths, env
│   ├── graph.py              # Relate connection, schema/constraints, upsert helpers
│   ├── ingest/
│   │   ├── __init__.py       # run_all(sample_dir) -> stats
│   │   ├── terraform.py
│   │   ├── kubernetes.py
│   │   ├── github_actions.py
│   │   └── changes.py
│   ├── queries.py            # blast_radius, root_cause, pci_scope, find_node, neighbors
│   ├── search.py             # full-text / vector lookup
│   ├── agent.py              # LLM tool-calling loop (optional)
│   ├── render.py             # pretty CLI output (rich) + path formatting
│   └── export.py             # graph/path → JSON for web view
├── sample-infra/
│   ├── terraform/terraform.tfstate.json
│   ├── k8s/*.yaml
│   ├── .github/workflows/*.yml   # sample workflows (NOT the repo's own CI)
│   └── changes.json
├── data/
│   └── tremlo.rl             # committed persistent store
├── web/
│   ├── index.html            # graph view
│   └── graph.json            # exported by `tremlo export`
├── mcp/
│   └── claude_desktop_config.example.json
├── docs/
│   └── relate-notes.md       # Milestone 0 findings
└── tests/
    ├── test_ingest.py
    └── test_queries.py
```

**Stack:** Python 3.10+, `relate-db`, `typer` + `rich` for CLI, `pyyaml`, `pytest`. LLM SDK only as optional extra (`pip install tremlo[agent]`).

## 7. Graph model

### 7.1 Nodes

All nodes carry: `id` (unique, stable string), `name`, `kind`, `description` (one sentence, used for search), `source` (file it came from).

| Label | Examples | Extra properties |
|---|---|---|
| `Resource` | VPC, subnet, security group, ALB, IAM role, S3 bucket | `provider`, `type` (e.g. `aws_security_group`), `env` |
| `Service` | checkout, payments, catalog, auth, storefront, notifications | `namespace`, `replicas`, `image`, `owner_team` |
| `DataStore` | payments-db, orders-db, catalog-db, redis-cache | `engine`, `classification` (`pci` / `pii` / `internal`) |
| `Pipeline` | deploy-checkout, deploy-payments, terraform-apply | `trigger`, `repo` |
| `Change` | a commit/PR/apply that modified something | `ts` (ISO-8601), `author`, `summary`, `pr` |
| `Control` | PCI-DSS requirement groups (e.g. "Req 1: Network security controls") | `framework`=`PCI-DSS`, `ref` |

### 7.2 Relationships

Direction convention: **dependent → dependency** for `DEPENDS_ON`.

| Type | From → To | Meaning |
|---|---|---|
| `DEPENDS_ON` | Service/Resource → Service/Resource/DataStore | needs it to function |
| `READS_FROM` | Service → DataStore | reads data |
| `WRITES_TO` | Service → DataStore | writes data |
| `DEPLOYS` | Pipeline → Service/Resource | pipeline ships it |
| `MODIFIES` | Change → Resource/Service/DataStore/Pipeline | change touched it |
| `PRODUCED_BY` | Change → Pipeline | change shipped via pipeline (optional) |
| `IN_SCOPE_OF` | any → Control | materialized by `pci_scope` (optional) |

`READS_FROM` / `WRITES_TO` also count as dependencies in traversals (treat as `DEPENDS_ON|READS_FROM|WRITES_TO`).

### 7.3 Constraints / indexes
- Unique `id` per label (or a global unique `id` if Relate prefers).
- Full-text index on `name` + `description` across Service/Resource/DataStore.
- Vector index on `embedding` (stretch; only if Milestone 0 confirms a practical offline embedding path).

## 8. Sample infrastructure (the demo world)

A believable e-commerce stack, ~40 nodes. **Must contain a planted incident** so root-cause is demoable.

**Network/infra (Terraform):** `vpc-main`, `subnet-private-a/b`, `subnet-public-a`, `alb-public`, `sg-alb`, `sg-app`, `sg-payments`, `sg-db`, `iam-role-checkout`, `iam-role-payments`, `s3-assets`, `rds-payments` (payments-db), `rds-orders`, `rds-catalog`, `elasticache-redis`, `eks-cluster`.

**Services (K8s):** `storefront`, `checkout`, `payments`, `catalog`, `auth`, `notifications`, each a Deployment + Service with env vars pointing at their dependencies (e.g. `PAYMENTS_URL`, `DB_HOST`). Ingesters derive `DEPENDS_ON` from these env vars and from Service/selector wiring.

Dependency shape (key paths for demos):
- `storefront → checkout → payments → payments-db` (PCI)
- `checkout → orders-db`, `checkout → auth`, `checkout → redis`
- `catalog → catalog-db`, `storefront → catalog`
- `notifications → orders-db` (reads order data)
- `payments` runs behind `sg-payments`; `payments-db` behind `sg-db`

**Pipelines (GH Actions):** `deploy-checkout.yml`, `deploy-payments.yml`, `deploy-catalog.yml`, `terraform-apply.yml`.

**Changes (`changes.json`)**, ~8 entries over the last 72h, including:
- **The culprit:** `chg-0412` — "Tighten sg-payments ingress to 10.0.2.0/24" via `terraform-apply`, modifies `sg-payments`, 2h before incident. (Checkout lives in 10.0.1.0/24 → checkout can no longer reach payments → checkout 502s.)
- Decoys: a catalog image bump, a notifications config change, an auth replica scale-up, a README edit pipeline run.

**PCI classification:** `payments-db` is `classification: pci`. `orders-db` stores last-4 + tokens → `pii`. Everything else `internal`.

## 9. Ingestion

`tremlo ingest sample-infra/ --db data/tremlo.rl [--reset]`

- **terraform.py** — parse `terraform show -json`-style state: each `resources[]` → `Resource`/`DataStore` node; edges from `depends_on` and attribute references (`vpc_id`, `security_groups`, `subnet_ids`), matched by name, cloud id, ARN or Terraform address so real state works too (checked against a small AWS deployment on Dec 5).
- **kubernetes.py** — parse Deployments/Services: each Deployment → `Service` node; env var values matching other service hostnames or Terraform resource endpoints → `DEPENDS_ON` / `READS_FROM` / `WRITES_TO`; annotations like `tremlo.io/security-group: sg-payments` → `DEPENDS_ON` to Resource. (Annotations are an honest, documented simplification.)
- **github_actions.py** — each workflow → `Pipeline`; `paths:` filters and deploy targets (e.g. `kubectl set image deployment/checkout`) → `DEPLOYS`.
- **changes.py** — each change → `Change` + `MODIFIES` (+ `PRODUCED_BY`).

Rules: idempotent upserts (MERGE on `id`); ingestion wrapped in a transaction per source; print stats (nodes/edges per type). `--reset` recreates the file.

## 10. Core queries

All return a structured result: `{answer_nodes, paths, cypher}` where each path is an ordered list of `(node, rel, node)` hops. **Always return the Cypher used** — it's shown to the user and judges.

Cypher below is intent; verify syntax against Relate in Milestone 0.

### 10.1 Blast radius — "What breaks if I change X?"
```cypher
MATCH p = (x {id: $id})<-[:DEPENDS_ON|READS_FROM|WRITES_TO*1..6]-(d)
RETURN d, length(p) AS hops, p
ORDER BY hops
```
Also return pipelines that deploy affected services and flag any affected `DataStore{classification:'pci'}` or service touching one.

### 10.2 Root cause — "Why is service S failing?"
1. Walk S's dependency subgraph (outbound, ≤6 hops), including S itself.
2. Find `Change`s that `MODIFIES` any node in it within a time window (default 24h before `--at`).
3. Rank by: (a) hop distance from S (closer = more likely), (b) recency, (c) node type weight (network/security changes weigh higher).
```cypher
MATCH p = (s {id: $id})-[:DEPENDS_ON|READS_FROM|WRITES_TO*0..6]->(n)
MATCH (c:Change)-[:MODIFIES]->(n)
WHERE c.ts >= $since
RETURN c, n, length(p) AS hops, p
ORDER BY hops ASC, c.ts DESC
```
Expected demo result: `checkout` → top suspect `chg-0412` on `sg-payments` via `checkout → payments → sg-payments`.

### 10.3 PCI scope — "What's in PCI scope and why?"
Scope = PCI data stores + anything that reads/writes them + anything they depend on for network/security (connected-system rule, simplified).
```cypher
MATCH (db:DataStore {classification: 'pci'})
OPTIONAL MATCH p1 = (svc)-[:READS_FROM|WRITES_TO|DEPENDS_ON*1..3]->(db)
OPTIONAL MATCH p2 = (db)-[:DEPENDS_ON*1..2]->(infra:Resource)
RETURN db, collect(DISTINCT p1) AS consumers, collect(DISTINCT p2) AS infra
```
Output: each in-scope node with the path that pulled it in. Optionally materialize `IN_SCOPE_OF` edges to `Control` nodes.

### 10.4 Helpers
- `find_node(text)` — full-text (and vector, if available) search → top-k candidate nodes with scores. Lets users say "checkout 502s" or "the payments firewall".
- `neighbors(id, depth)` — for agent exploration and the web view.

## 11. Interfaces

### 11.1 CLI
```
tremlo ingest sample-infra/ [--reset]
tremlo blast <id|text>
tremlo why <id|text> [--at ISO] [--window 24h]
tremlo pci
tremlo find "<text>"
tremlo ask "<question>"          # agent; needs LLM key
tremlo export [--path-from <query>] # writes web/graph.json
tremlo stats
```
Output via `rich`: tree/table of results, then the path(s) as `checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments`, then the Cypher in a dim panel. Add `--json` for agent/scripting use.

### 11.2 Agent (`tremlo ask`)
- Provider configurable via `.env` (`LLM_PROVIDER`, `LLM_MODEL`, key). Default: Anthropic. README must name provider + model + where the key goes.
- Tool-calling loop with tools: `find_node`, `blast_radius`, `root_cause`, `pci_scope`, `neighbors`, `run_cypher` (read-only; reject write clauses).
- System prompt: answer only from tool results; always cite the path; if unsure, say so.
- Max ~6 tool calls per question. Print each tool call (name + args) so the demo shows the reasoning.
- No key → print a clear message and suggest the equivalent deterministic command.

### 11.3 MCP
`mcp/claude_desktop_config.example.json` wiring `relate serve --mcp stdio --database <abs path>/data/tremlo.rl --read-only`. README section: "Use Tremlo's graph from any MCP agent."

### 11.4 Web view
`web/index.html`, static, opened directly or via `python -m http.server`.
- Default: loads `web/graph.json` (from `tremlo export`) and renders with Cytoscape.js (CDN), colored by label, PCI nodes outlined.
- Query buttons: Blast radius / Root cause / PCI scope for preset demo nodes → highlights the path ("tremor" animation spreading outward hop by hop).
- **Stretch:** load `tremlo.rl` directly with `@relate/relate-wasm` and run the Cypher in-browser. Only if Milestone 0 shows the WASM build can open a `.rl` file.

## 12. README (hackathon template — must match)

```
# Tremlo
See the tremor before you ship. <one-line pitch>

## Use case
<problem, who it's for, which relationships matter>

## How it uses Relate
- Mode: single file (data/tremlo.rl)
- Why this mode: portable, inspectable, committable, no server, offline
- What the graph models: <nodes, relationships table>
- Relate features used: embedded Python, single-file store, full-text/vector search, MCP (read-only), [WASM]

## Setup and run
<prereqs, install, `make demo`, first-result commands, optional LLM key>

## Where the data lives
data/tremlo.rl (rebuild: tremlo ingest sample-infra/ --reset)

## AI usage
<tools used to build it + the runtime LLM provider/model>
```
Plus a 20-second GIF/screenshot of the web view near the top.

## 13. Milestones & acceptance criteria

| # | Milestone | Target day | Acceptance criteria |
|---|---|---|---|
| 0 | Relate spike | Day 1 | `relate-db` installed; script creates `spike.rl`, writes 2 nodes + 1 edge, reopens file, queries it; variable-length path query works; search syntax confirmed; findings in `docs/relate-notes.md` |
| 1 | Scaffold + sample infra | Day 1–2 | Repo layout exists; `pip install -e .` works; `sample-infra/` complete with planted incident |
| 2 | Ingestion | Day 3–4 | `tremlo ingest sample-infra/ --reset` builds `data/tremlo.rl`; stats show ~40 nodes; re-running is idempotent; tests pass |
| 3 | Core queries + CLI | Day 5 | `tremlo blast sg-payments`, `tremlo why checkout`, `tremlo pci` return correct results with paths + Cypher; `chg-0412` ranks #1 for `why checkout`; tests pass |
| 4 | Search | Day 6 | `tremlo find "checkout 502s"` returns `checkout` top-1; `why`/`blast` accept free text |
| 5 | Agent | Day 6–7 | `tremlo ask "checkout is throwing 502s, what changed?"` names `chg-0412` with path; graceful no-key fallback |
| 6 | Web view + MCP | Day 8 | `tremlo export` + `web/index.html` show graph and animated path for 3 presets; MCP config works in Claude Desktop |
| 7 | Docs + fresh-clone test | Day 9–10 | README per template; fresh clone on clean machine → first result in < 2 min following README only |
| 8 | Submit | Day 10–11 | Repo public, topics set, video uploaded (public), Devpost submitted before Dec 11 6 PM PST |

## 14. Demo video script (≤ 2 min)

The recordable version, with exact commands, clicks, on-screen results and spoken lines, is in
[docs/demo-script.md](docs/demo-script.md). The outline:

1. (0:00–0:12) Hook, in the browser overview: "Checkout is throwing 502s. Something changed. What?"
2. (0:12–0:38) `tremlo why "checkout 502s"` → `chg-0412` on `sg-payments`, the evidence path and the Cypher.
3. (0:38–1:02) Browser: "Root cause: checkout" (the tremor travels from the change to checkout), then "Tremor check: sg-payments" (what could be affected).
4. (1:02–1:20) `tremlo pci` → scope with reasons.
5. (1:20–1:45) `tremlo ask …` with visible tool calls; mention MCP.
6. (1:45–2:00) "One file. No server. Clone and run." Show `data/tremlo.rl` and the GitHub repo.

## 15. Testing

- `tests/test_ingest.py` — node/edge counts per type; idempotency; key edges exist (`checkout→payments`, `payments→sg-payments`, `payments→payments-db`).
- `tests/test_queries.py` — blast radius of `sg-payments` includes `payments`, `checkout`, `storefront`; root cause of `checkout` ranks `chg-0412` first; PCI scope includes `payments`, `payments-db`, `sg-db`, and excludes `catalog`.
- Tests build a temp `.rl` from `sample-infra/` (don't mutate the committed store).

## 16. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Relate API/Cypher subset differs from assumptions | Milestone 0 first; adapt queries; fall back to iterative 1-hop expansion in Python if var-length paths unsupported |
| Vector search needs an embedding model that's heavy to install | Default to full-text search; vector is a stretch with precomputed embeddings |
| WASM can't open `.rl` | Web view uses exported JSON (already the default) |
| Judges lack LLM key | All core features deterministic; agent optional |
| Scope creep | Section 3 non-goals are binding |
| Time | Milestones 0–5 are the must-have; 6 is nice-to-have; WASM is stretch |

## 17. Submission checklist

- [ ] Public repo `tremlo`, topics `relate`, `relate-neo4j-hackathon`
- [ ] `data/tremlo.rl` committed
- [ ] README per template + AI usage + LLM provider/model/key location
- [ ] `.env.example`, no secrets in history
- [ ] Demo video 1–2 min, publicly viewable
- [ ] Devpost: description (use case + what connects to what), repo link, setup, video, capabilities/tools/AI used
- [ ] Fresh-clone test passed

## 18. What changed during the build

The sections above are the plan as written before the build. Where the result differs, the code and
[README.md](README.md) are the source of truth. The differences, and why:

**Relate and the graph** (findings in [docs/relate-notes.md](docs/relate-notes.md))
- Every node also carries a shared `:Node` label, so one uniqueness constraint and one full-text index cover all node types (§7.3).
- The planted incident's time is stored in the graph as a `(:Meta {id: 'incident'})` node, outside `:Node`, so `tremlo why` gives the same answer from the committed store alone.
- Data stores use the ids `payments-db`, `orders-db`, `catalog-db` and `redis-cache` rather than `rds-payments` and similar (§8). The graph has 35 nodes and 80 edges, not about 40 nodes.
- Kubernetes ingestion also reads `tremlo.io/iam-role` and `tremlo.io/access` (read, write or both) besides `tremlo.io/security-group` (§9). The rules are in [sample-infra/CONVENTIONS.md](sample-infra/CONVENTIONS.md).
- `terraform-apply` `DEPLOYS` every Terraform-managed node.
- Vector search was not built (§7.3, stretch). It would need an embedding model to install. Full-text search covers free text.
- The WebAssembly build was not used (§5, §11.4). It cannot open `.rl` files.

**Queries**
- Root-cause ranking is `type weight × (0.6 × proximity + 0.4 × recency)`, with security and network changes weighted 3.0 (§10.2). The sample includes a closer decoy (`chg-0410`, 1 hop) that this ranking must beat.
- PCI scope follows §10.3 exactly, so `sg-payments` (which protects `payments`) is not in scope. `IN_SCOPE_OF` edges and `Control` nodes were not built (§7.2, optional).
- Blast radius is shown to users as **Check tremor / "What could be affected if X changes?"**, not "What breaks" (§10.1): it lists everything that depends on X from the graph's shape alone, so it is the potential impact, not a prediction of what will break. Change-aware impact (e.g. checking whether a firewall rule change still allows each dependent's traffic) is a possible next step.
- Free-text search drops noise words and HTTP status codes, ranks by how many of the query's words a node matches, and falls back to typo-tolerant matching.

**Interfaces**
- `tremlo ask` supports two providers, chosen with `LLM_PROVIDER`: Anthropic (default, `claude-opus-5-5`) and OpenAI (`gpt-6.2-sol`) (§11.2). It has no `--json` option.
- The browser view is built with React Flow (dagre layout, Lucide icons, IBM Plex fonts) instead of Cytoscape.js from a CDN (§11.4), styled after IBM Carbon (panel) and n8n (canvas). Its source is in `web-src/`, and the build inlines everything into one `web/index.html` so it works offline and when opened as a file. `tremlo export` writes `graph.js` alongside `graph.json` for the same reason. CI rebuilds the page and fails if the committed copy is stale.
- The browser view uses a layered layout, top to bottom by default (left to right, bottom to top and right to left can be chosen in the toolbar), offers blast radius and root cause for every infrastructure node (precomputed by `tremlo export`), and accepts links such as `index.html#why:checkout` and `#node:payments`.
- Incident mode: `changes.json` can name the failing service (`incident_node`). The browser view then shows a red incident strip with **Find the cause** (runs root cause for that service) and a FAILING badge on its tile.
- New commands: `tremlo find` (§10.4, now a command) and `tremlo mcp-config`, which prints the MCP config with real paths (§11.3).
- The MCP server needs the separate `relate` command-line tool; `pip install relate-db` does not include it.
- `make demo` uses the committed store and only rebuilds it if it is missing.
