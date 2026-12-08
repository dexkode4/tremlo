# Tremlo — Task Breakdown

> Derived from [DESIGN.md](DESIGN.md). Each task is sized to roughly 10–30 minutes and has a single, checkable outcome.
> Work milestone by milestone. Don't start the next milestone until its **Gate** passes.

**Calendar assumption:** Day 1 = Tue Dec 1, 2026 · Deadline = Fri Dec 11, 2026, 6:00 PM PST.

**Legend:** `[ ]` todo · `★` must-have (M0–M5) · `◇` nice-to-have (M6) · `☆` stretch · Task IDs are `M<milestone>.<n>`.

---

## Milestone 0 — Relate spike ★ (Day 1 · Dec 1)

Goal: verify the real Relate API before writing any project code. Everything learned goes in `docs/relate-notes.md`.

### 0A. Environment
- [x] **M0.1** Confirm Python ≥ 3.10 is installed (`python3 --version`).
- [x] **M0.2** Create a throwaway `spike/` folder outside the package (gitignored later).
- [x] **M0.3** Create and activate a virtualenv (`python3 -m venv .venv`).
- [x] **M0.4** `pip install relate-db`; record the installed version.
- [x] **M0.5** Confirm the `relate` CLI binary is on PATH (`relate --help`); save its help output.

### 0B. Read the docs
- [x] **M0.6** Read https://relatedb.ai/docs quickstart; note how to open/create a single-file DB.
- [x] **M0.7** Note the Python API for: open, close, run query, parameters, transactions.
- [x] **M0.8** Note the supported Cypher subset page (MERGE, OPTIONAL MATCH, collect, variable-length paths).
- [x] **M0.9** Note full-text index creation + query syntax.
- [x] **M0.10** Note vector index syntax and whether it needs an external embedding model.
- [x] **M0.11** Note MCP server flags (`serve --mcp stdio --database --read-only`).
- [x] **M0.12** Note whether a WASM build exists and whether it can open a `.rl` file.

### 0C. Persistence spike (`spike/spike.py`)
- [x] **M0.13** Write code that creates `spike.rl`.
- [x] **M0.14** Create node `(:Service {id:'a', name:'a'})`.
- [x] **M0.15** Create node `(:DataStore {id:'b', name:'b'})`.
- [x] **M0.16** Create edge `(a)-[:DEPENDS_ON]->(b)`.
- [x] **M0.17** Close the DB handle cleanly.
- [x] **M0.18** Reopen `spike.rl` in a fresh process and `MATCH` the edge back — confirm persistence.
- [x] **M0.19** Test `MERGE` on `id` twice → confirm no duplicate node (idempotency).
- [x] **M0.20** Test a parameterized query (`$id`).

### 0D. Cypher capability checks
- [x] **M0.21** Add a 4-node chain a→b→c→d; run `MATCH p=(x)-[:DEPENDS_ON*1..5]->(y)`; confirm it works.
- [x] **M0.22** Test `*0..6` (zero-length) paths.
- [x] **M0.23** Test multi-type rel pattern `[:DEPENDS_ON|READS_FROM|WRITES_TO*1..6]`.
- [x] **M0.24** Test reverse direction `<-[...*1..6]-`.
- [x] **M0.25** Test returning a path `p` — record how nodes/rels in a path are exposed in Python.
- [x] **M0.26** Test `length(p)`, `ORDER BY`, `collect(DISTINCT ...)`, `OPTIONAL MATCH`.
- [x] **M0.27** Test string comparison on ISO timestamps (`c.ts >= $since`).
- [x] **M0.28** Test unique constraint creation on `id`.
- [x] **M0.29** If var-length paths fail → write a tiny iterative 1-hop BFS fallback and note it. *(not needed: var-length paths work)*

### 0E. Search & MCP checks
- [x] **M0.30** Create a full-text index on `name` + `description`; query it; record score field.
- [x] **M0.31** Try a vector index with a tiny hand-written embedding; record whether it's practical offline.
- [x] **M0.32** Start `relate serve --mcp stdio --database spike.rl --read-only`; confirm it launches.
- [x] **M0.33** Confirm a write query is rejected in read-only mode.

### 0F. Record findings
- [x] **M0.34** Create `docs/relate-notes.md` with sections: Install, Python API, Cypher support, Search, MCP, WASM, Gotchas.
- [x] **M0.35** Paste working snippets for each verified feature.
- [x] **M0.36** List every deviation from DESIGN.md code sketches and the chosen adaptation.

**Gate M0:** spike.rl round-trips; var-length path works (or fallback chosen); search syntax confirmed; notes written.

---

## Milestone 1 — Scaffold + sample infra ★ (Day 1–2 · Dec 1–2)

### 1A. Repo scaffold
- [x] **M1.1** `git init`; create `.gitignore` (`.venv/`, `__pycache__/`, `.env`, `spike/`, `*.pyc`, `.pytest_cache/`).
- [x] **M1.2** Create `.env.example` with `LLM_PROVIDER=anthropic`, `LLM_MODEL=`, `ANTHROPIC_API_KEY=`.
- [x] **M1.3** Create `pyproject.toml`: name, version, Python ≥3.10, deps (`relate-db`, `typer`, `rich`, `pyyaml`).
- [x] **M1.4** Add optional extras: `agent` (LLM SDK), `dev` (`pytest`).
- [x] **M1.5** Add console script `tremlo = tremlo.__main__:app`.
- [x] **M1.6** Create package dirs: `tremlo/`, `tremlo/ingest/`, `tests/`, `data/`, `web/`, `mcp/`, `docs/`.
- [x] **M1.7** Create empty modules: `__init__.py`, `__main__.py`, `config.py`, `graph.py`, `queries.py`, `search.py`, `agent.py`, `render.py`, `export.py`.
- [x] **M1.8** Create empty ingesters: `ingest/__init__.py`, `terraform.py`, `kubernetes.py`, `github_actions.py`, `changes.py`.
- [x] **M1.9** Write a minimal Typer `app` with a `version` command.
- [x] **M1.10** `pip install -e .[dev]`; confirm `tremlo version` runs.
- [x] **M1.11** Write `config.py`: repo root, default DB path `data/tremlo.rl`, sample dir, `.env` loading.
- [x] **M1.12** Create `Makefile` targets: `install`, `ingest`, `demo`, `test`, `export`, `clean` (stubs ok).
- [x] **M1.13** Create placeholder `README.md` with the section headings from DESIGN §12.

### 1B. Sample infra — Terraform (`sample-infra/terraform/terraform.tfstate.json`)
- [x] **M1.14** Write the state skeleton in `terraform show -json` shape (`values.root_module.resources[]`).
- [x] **M1.15** Add `vpc-main`.
- [x] **M1.16** Add `subnet-private-a` (10.0.1.0/24), `subnet-private-b` (10.0.2.0/24), `subnet-public-a`, each with `vpc_id`.
- [x] **M1.17** Add `sg-alb`, `sg-app`, `sg-payments`, `sg-db` with `vpc_id` + ingress rules.
- [x] **M1.18** Set `sg-payments` ingress to post-change value `10.0.2.0/24` (the planted break).
- [x] **M1.19** Add `alb-public` referencing `sg-alb` + `subnet-public-a`.
- [x] **M1.20** Add `iam-role-checkout`, `iam-role-payments`.
- [x] **M1.21** Add `s3-assets`.
- [x] **M1.22** Add `rds-payments` (payments-db) → `sg-db`, private subnets; tag `classification=pci`.
- [x] **M1.23** Add `rds-orders` (tag `pii`), `rds-catalog` (tag `internal`).
- [x] **M1.24** Add `elasticache-redis` → `sg-app`.
- [x] **M1.25** Add `eks-cluster` → private subnets, `sg-app`.
- [x] **M1.26** Add `depends_on` arrays where helpful; validate JSON parses.

### 1C. Sample infra — Kubernetes (`sample-infra/k8s/*.yaml`)
- [x] **M1.27** Decide naming convention for hostnames (e.g. `payments.default.svc`, DB endpoints matching TF addresses); note it in the file header.
- [x] **M1.28** `storefront.yaml` — Deployment + Service; env `CHECKOUT_URL`, `CATALOG_URL`.
- [x] **M1.29** `checkout.yaml` — env `PAYMENTS_URL`, `AUTH_URL`, `ORDERS_DB_HOST`, `REDIS_HOST`; annotation `tremlo.io/security-group: sg-app`.
- [x] **M1.30** `payments.yaml` — env `PAYMENTS_DB_HOST`; annotation `tremlo.io/security-group: sg-payments`.
- [x] **M1.31** `catalog.yaml` — env `CATALOG_DB_HOST`.
- [x] **M1.32** `auth.yaml` — minimal deps; replicas field set.
- [x] **M1.33** `notifications.yaml` — env `ORDERS_DB_HOST` (read-only access marker, e.g. annotation `tremlo.io/access: read`).
- [x] **M1.34** Add `owner_team`, `image`, `replicas`, `namespace` to every Deployment.
- [x] **M1.35** Decide + document how READS_FROM vs WRITES_TO is encoded (annotation or env suffix).
- [x] **M1.36** Validate every YAML file parses (`python -c "import yaml..."`).

### 1D. Sample infra — GitHub Actions (`sample-infra/.github/workflows/`)
- [x] **M1.37** `deploy-checkout.yml` — `paths:` filter + `kubectl set image deployment/checkout ...`.
- [x] **M1.38** `deploy-payments.yml` — same pattern for payments.
- [x] **M1.39** `deploy-catalog.yml` — same pattern for catalog.
- [x] **M1.40** `terraform-apply.yml` — `paths: terraform/**`, runs `terraform apply`.
- [x] **M1.41** Confirm these live under `sample-infra/` and won't be picked up as the repo's own CI.

### 1E. Sample infra — Changes (`sample-infra/changes.json`)
- [x] **M1.42** Define schema: `id`, `ts`, `author`, `summary`, `pr`, `pipeline`, `modifies[]`.
- [x] **M1.43** Pick a fixed incident time (e.g. `2026-11-30T14:00:00Z`) and record it in the file/README.
- [x] **M1.44** Add culprit `chg-0412`: "Tighten sg-payments ingress to 10.0.2.0/24", via `terraform-apply`, modifies `sg-payments`, 2h before incident.
- [x] **M1.45** Add decoy: catalog image bump (via `deploy-catalog`).
- [x] **M1.46** Add decoy: notifications config change.
- [x] **M1.47** Add decoy: auth replica scale-up.
- [x] **M1.48** Add decoy: README-only pipeline run.
- [x] **M1.49** Add 2–3 older changes (>24h) so the time window is exercised.
- [x] **M1.50** Sanity-check: walking checkout→payments→sg-payments by hand reaches chg-0412.

**Gate M1:** layout matches DESIGN §6; `pip install -e .` works; sample-infra complete with planted incident.

---

## Milestone 2 — Ingestion ★ (Day 3–4 · Dec 3–4)

### 2A. Graph layer (`tremlo/graph.py`)
- [x] **M2.1** `open_db(path, reset=False)` — create/open `.rl`; delete file first when `reset`.
- [x] **M2.2** Context manager / close helper so files are always flushed.
- [x] **M2.3** `ensure_schema(db)` — unique `id` constraints per label (or global, per M0 notes).
- [x] **M2.4** Create full-text index on `name` + `description` for Service/Resource/DataStore.
- [x] **M2.5** `upsert_node(tx, label, id, props)` using `MERGE (n:Label {id:$id}) SET n += $props`.
- [x] **M2.6** `upsert_edge(tx, from_id, rel_type, to_id, props=None)` using MERGE.
- [x] **M2.7** Whitelist allowed labels/rel types to prevent Cypher injection via string formatting.
- [x] **M2.8** `run_read(db, cypher, params)` helper returning plain dicts.
- [x] **M2.9** `stats(db)` — counts of nodes per label and edges per type.

### 2B. Common ingest pieces
- [x] **M2.10** Define a tiny `NodeSpec` / `EdgeSpec` dataclass (or dicts) shared by ingesters.
- [x] **M2.11** Ensure every node gets `id`, `name`, `kind`, `description`, `source`.
- [x] **M2.12** Write a helper that generates a one-sentence `description` per node type.

### 2C. Terraform ingester
- [x] **M2.13** Load state JSON and iterate `resources[]`.
- [x] **M2.14** Map resource `type` → label (`aws_db_instance`/`aws_elasticache_*` → `DataStore`, else `Resource`).
- [x] **M2.15** Extract props: `provider`, `type`, `env`, `engine`, `classification`.
- [x] **M2.16** Build `id` from resource name (e.g. `sg-payments`, `payments-db`).
- [x] **M2.17** Emit `DEPENDS_ON` from `depends_on`.
- [x] **M2.18** Emit `DEPENDS_ON` from attribute refs: `vpc_id`, `security_groups`/`vpc_security_group_ids`, `subnet_ids`.
- [x] **M2.19** Build an endpoint→id map (DB/redis hostnames) for the K8s ingester to use.

### 2D. Kubernetes ingester
- [x] **M2.20** Load all YAML docs in `k8s/` (multi-doc files supported).
- [x] **M2.21** Each Deployment → `Service` node with `namespace`, `replicas`, `image`, `owner_team`.
- [x] **M2.22** Build service hostname→id map from K8s `Service` objects / selectors.
- [x] **M2.23** Scan env values; match against service hostnames → `DEPENDS_ON`.
- [x] **M2.24** Match env values against TF endpoint map → `READS_FROM` / `WRITES_TO` per M1.35 convention.
- [x] **M2.25** Parse `tremlo.io/security-group` annotation → `DEPENDS_ON` Resource.
- [x] **M2.26** Add `payments → payments-db` and `catalog → catalog-db` edges via env (verify).
- [x] **M2.27** Optional: `Service → eks-cluster` `DEPENDS_ON`.

### 2E. GitHub Actions ingester
- [x] **M2.28** Load each workflow YAML → `Pipeline` node (`trigger`, `repo`).
- [x] **M2.29** Regex `kubectl set image deployment/<name>` → `DEPLOYS` Service.
- [x] **M2.30** `terraform apply` workflows → `DEPLOYS` relevant Resources (or all TF resources; document choice).

### 2F. Changes ingester
- [x] **M2.31** Load `changes.json` → `Change` nodes (`ts`, `author`, `summary`, `pr`).
- [x] **M2.32** Emit `MODIFIES` to each id in `modifies[]`; warn on unknown ids.
- [x] **M2.33** Emit `PRODUCED_BY` → Pipeline when `pipeline` set.

### 2G. Orchestration + CLI
- [x] **M2.34** `ingest.run_all(sample_dir, db)` — run TF → K8s → GHA → changes in order (deps between maps).
- [x] **M2.35** Wrap each source in its own transaction.
- [x] **M2.36** Return stats; print a `rich` table of nodes/edges per type.
- [x] **M2.37** Wire `tremlo ingest <dir> [--db] [--reset]` command.
- [x] **M2.38** Wire `tremlo stats` command.
- [x] **M2.39** Run ingest; eyeball counts (~40 nodes).
- [x] **M2.40** Run ingest twice without `--reset`; confirm counts unchanged.

### 2H. Tests (`tests/test_ingest.py`)
- [x] **M2.41** Pytest fixture: build a temp `.rl` from `sample-infra/` (`tmp_path`).
- [x] **M2.42** Test node counts per label.
- [x] **M2.43** Test edge counts per type.
- [x] **M2.44** Test idempotency (ingest twice → same counts).
- [x] **M2.45** Test key edges: `checkout→payments`, `payments→sg-payments`, `payments→payments-db`.
- [x] **M2.46** Test `chg-0412 -MODIFIES-> sg-payments` exists.
- [x] **M2.47** Commit the generated `data/tremlo.rl`. *(generated and not git-ignored; the actual `git commit` is left to you)*

**Gate M2:** `tremlo ingest sample-infra/ --reset` builds the DB; ~40 nodes; idempotent; tests pass.

---

## Milestone 3 — Core queries + CLI ★ (Day 5 · Dec 5)

### 3A. Result shape
- [x] **M3.1** Define `QueryResult` dataclass: `answer_nodes`, `paths`, `cypher`, `params`, `extra`.
- [x] **M3.2** Define `Hop = (node, rel_type, node)` and a path-from-Relate converter (per M0.25).
- [x] **M3.3** `to_json()` on results for `--json`.

### 3B. Blast radius (`queries.blast_radius`)
- [x] **M3.4** Write the reverse var-length Cypher from DESIGN §10.1.
- [x] **M3.5** Dedupe affected nodes; keep the shortest path per node.
- [x] **M3.6** Second query: pipelines that `DEPLOYS` any affected service.
- [x] **M3.7** Flag affected PCI datastores and services touching one.
- [x] **M3.8** Python BFS fallback if var-length unsupported (only if M0.29 triggered).

### 3C. Root cause (`queries.root_cause`)
- [x] **M3.9** Parse `--at` (default: incident time or now) and `--window` (`24h`, `72h`, `30m`).
- [x] **M3.10** Compute `$since` ISO string.
- [x] **M3.11** Write the outbound `*0..6` + `MODIFIES` Cypher from DESIGN §10.2.
- [x] **M3.12** Also filter `c.ts <= $at`.
- [x] **M3.13** Implement score: hop distance weight + recency weight + type weight (security group/network ×N).
- [x] **M3.14** Dedupe changes; keep best path per change; sort by score.
- [x] **M3.15** Verify `why checkout` → `chg-0412` #1 via `checkout → payments → sg-payments`.

### 3D. PCI scope (`queries.pci_scope`)
- [x] **M3.16** Write the Cypher from DESIGN §10.3.
- [x] **M3.17** Flatten into a list of in-scope nodes, each with the path + reason ("consumer of", "infra of").
- [x] **M3.18** Include the PCI datastore itself with reason "classified pci".
- [ ] **M3.19** Optional: materialize `IN_SCOPE_OF` edges to a `Control` node (behind a flag). *(skipped: optional, third on the cut list)*

### 3E. Helpers
- [x] **M3.20** `neighbors(id, depth)` — both directions, returns nodes + edges.
- [x] **M3.21** `get_node(id)` — exact lookup; clear error when not found.

### 3F. Rendering (`tremlo/render.py`)
- [x] **M3.22** `format_path(path)` → `checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments`.
- [x] **M3.23** Rich table for blast radius (node, label, hops, PCI flag).
- [x] **M3.24** Rich table for root cause (rank, change id, summary, ts, target, hops, score).
- [x] **M3.25** Rich tree for PCI scope grouped by reason.
- [x] **M3.26** Dim panel showing the Cypher used.
- [x] **M3.27** Color by label consistently (shared palette with web view).

### 3G. CLI commands
- [x] **M3.28** `tremlo blast <id>` (+ `--json`).
- [x] **M3.29** `tremlo why <id> [--at] [--window]` (+ `--json`).
- [x] **M3.30** `tremlo pci` (+ `--json`).
- [x] **M3.31** Friendly error for unknown ids (suggest `tremlo find`).

### 3H. Tests (`tests/test_queries.py`)
- [x] **M3.32** Blast radius of `sg-payments` includes `payments`, `checkout`, `storefront`.
- [x] **M3.33** Root cause of `checkout` ranks `chg-0412` first.
- [x] **M3.34** Root cause respects the window (older changes excluded).
- [x] **M3.35** PCI scope includes `payments`, `payments-db`, `sg-db`.
- [x] **M3.36** PCI scope excludes `catalog`.
- [x] **M3.37** Every result has non-empty `cypher` and `paths`.

**Gate M3:** blast/why/pci correct with paths + Cypher; `chg-0412` is #1; tests pass.

---

## Milestone 4 — Search ★ (Day 6 · Dec 6)

- [x] **M4.1** `search.find_node(text, k=5)` using the full-text index; return `(node, score)`.
- [x] **M4.2** Normalize query text (lowercase, strip punctuation, drop noise words like "502s", "is", "throwing").
- [x] **M4.3** Improve node `description`s so "checkout 502s" and "payments firewall" match well. *(done in the scoring instead: the existing descriptions already contain the key words; see M4.5 and the coverage factor)*
- [x] **M4.4** Add simple synonyms (`firewall`→`security group`, `db`→`database`) if needed.
- [x] **M4.5** Tie-break by label preference (Service > DataStore > Resource) for incident phrasing.
- [x] **M4.6** `tremlo find "<text>"` CLI with score table.
- [x] **M4.7** `resolve(id_or_text)` — exact id first, else top-1 search hit (print "Resolved 'x' → checkout").
- [x] **M4.8** Use `resolve` in `blast` and `why`.
- [x] **M4.9** Test: `find "checkout 502s"` → `checkout` top-1.
- [x] **M4.10** Test: `find "payments firewall"` → `sg-payments` in top-3.
- [ ] **M4.11** ☆ Vector search with precomputed embeddings stored on nodes (only if M0.31 says practical).

**Gate M4:** `tremlo find "checkout 502s"` returns `checkout` #1; `why`/`blast` accept free text.

---

## Milestone 5 — Agent ★ (Day 6–7 · Dec 6–7)

### 5A. Config
- [x] **M5.1** Read `LLM_PROVIDER`, `LLM_MODEL`, API key from env/.env in `config.py`.
- [x] **M5.2** Pick and document the default model (Anthropic). *(default `claude-opus-5-5`, set in `.env.example`)*
- [x] **M5.3** Lazy-import the LLM SDK so core install doesn't need it.

### 5B. Tools
- [x] **M5.4** JSON-schema tool def: `find_node(text)`.
- [x] **M5.5** Tool def: `blast_radius(id)`.
- [x] **M5.6** Tool def: `root_cause(id, at?, window?)`.
- [x] **M5.7** Tool def: `pci_scope()`.
- [x] **M5.8** Tool def: `neighbors(id, depth)`.
- [x] **M5.9** Tool def: `run_cypher(query)`.
- [x] **M5.10** Read-only guard for `run_cypher`: reject `CREATE|MERGE|SET|DELETE|REMOVE|DROP|LOAD` (case-insensitive, outside strings).
- [x] **M5.11** Truncate large tool outputs before sending to the model.

### 5C. Loop
- [x] **M5.12** Write system prompt: answer only from tool results, always cite the path, say when unsure.
- [x] **M5.13** Implement tool-calling loop with max 6 tool calls.
- [x] **M5.14** Print each tool call (name + args) live with `rich`.
- [x] **M5.15** Print final answer in a panel.
- [x] **M5.16** Handle API errors (bad key, rate limit) with a clear message.

### 5D. CLI + fallback
- [x] **M5.17** `tremlo ask "<question>"` command.
- [x] **M5.18** No key → explain how to set it, then suggest the deterministic equivalent (e.g. `tremlo why "checkout 502s"`).
- [x] **M5.19** Manual test: "checkout is throwing 502s, what changed?" → names `chg-0412` with path. *(passed live on 2026-12-02: openai, gpt-6-luna)*
- [x] **M5.20** Manual test: "what breaks if I change sg-payments?" *(passed live on 2026-12-02: openai, gpt-6-luna)*
- [x] **M5.21** Manual test: "what's in PCI scope?" *(passed live on 2026-12-02: openai, gpt-6-luna)*
- [x] **M5.22** Unit test: `run_cypher` guard rejects write clauses.
- [x] **M5.23** Unit test: no-key path exits cleanly with suggestion.
- [x] **M5.24** Add OpenAI as a second provider (`LLM_PROVIDER=openai`, `OPENAI_API_KEY`), same tools and loop. *(added after M5; default model `gpt-6-luna`, the model the live tests passed with; switched from `gpt-6.2-sol` on Dec 7)*
- [x] **M5.25** Run both backends through the real SDK clients against a fake HTTP server. *(`tests/test_sdk_integration.py`)*

**Gate M5:** `tremlo ask` names `chg-0412` with path; graceful no-key fallback.

---

## Milestone 6 — Web view + MCP ◇ (Day 8 · Dec 8)

### 6A. Export (`tremlo/export.py`)
- [x] **M6.1** Export all nodes/edges to Cytoscape JSON (`elements.nodes/edges`, with `label`, `classification`).
- [x] **M6.2** Precompute 3 preset results (blast `sg-payments`, why `checkout`, pci) with ordered hops into `presets`.
- [x] **M6.3** `tremlo export [--path-from <query>]` writes `web/graph.json`.

### 6B. Web page (`web/index.html`)
- [x] **M6.4** Static HTML shell; load Cytoscape.js from CDN with a pinned version. *(Cytoscape.js 3.35.0 is bundled in `web/vendor/` instead of loaded from a CDN, so the view works offline; the file matches cdnjs's published hash)*
- [x] **M6.5** Fetch `graph.json`; render with a readable layout (e.g. `cose` / `breadthfirst`). *(reads `graph.js`, which has the same data, so opening the file directly works; custom layered layout so arrows point down the page)*
- [x] **M6.6** Style nodes by label (same palette as CLI); outline PCI nodes.
- [x] **M6.7** Node click → side panel with properties.
- [x] **M6.8** Buttons: Blast radius / Root cause / PCI scope.
- [x] **M6.9** "Tremor" animation: highlight hop 0, then hop 1, … with a delay and pulse.
- [x] **M6.10** Show path text + Cypher for the active preset.
- [x] **M6.11** Reset button; fade non-path nodes during a preset.
- [x] **M6.12** Document opening: `python -m http.server -d web` (fetch needs a server).
- [x] **M6.13** Add `make web` target.

### 6C. MCP
- [x] **M6.14** Write `mcp/claude_desktop_config.example.json` with `relate serve --mcp stdio --database <ABS_PATH>/data/tremlo.rl --read-only`.
- [ ] **M6.15** Test in Claude Desktop (or Claude Code) — run one Cypher query through MCP. *(partly done: the generated config was started exactly as a client would and answered a Cypher query, but not tested inside Claude Desktop or Claude Code)*
- [x] **M6.16** Draft README section "Use Tremlo's graph from any MCP agent" with 2 example prompts.
- [x] **M6.18** Per-node questions in the web view: `tremlo export` precomputes blast radius and root cause for all 23 infrastructure nodes; selecting a node offers both animations. *(added after M6)*
- [x] **M6.19** Rebuilt the web view with React Flow + dagre + Lucide icons + IBM Plex (Carbon-style panel, n8n-style canvas) as one inlined `web/index.html` built from `web-src/`; CI checks the committed build matches its source. *(added after M7)*
- [x] **M6.20** Incident mode: red incident strip with **Find the cause**, FAILING badge on the service named by `incident_node` in `changes.json` (exported as `meta.incident`). *(added Dec 3)*

### 6D. Stretch ☆
- [ ] **M6.17** ☆ Try `@relate/relate-wasm` opening `tremlo.rl` in-browser (only if M0.12 is positive).

**Gate M6:** export + web view show the graph and animated path for 3 presets; MCP config works.

---

## Milestone 7 — Docs + fresh-clone test ★ (Day 9–10 · Dec 9–10)

### 7A. README
- [x] **M7.1** Title + one-line pitch.
- [x] **M7.2** "Use case": problem, audience, which relationships matter.
- [x] **M7.3** "How it uses Relate": mode, why this mode, graph model table, features used.
- [x] **M7.4** "Setup and run": prereqs, install, `make demo`, first-result commands, optional LLM key.
- [x] **M7.5** "Where the data lives": `data/tremlo.rl` + rebuild command.
- [x] **M7.6** "AI usage": build-time tools (Claude Code) + runtime provider/model + key location.
- [x] **M7.7** MCP section (from M6.16).
- [x] **M7.8** Document honest simplifications (annotations, fixed incident time, PCI rule simplified).
- [x] **M7.9** Record a 20-second GIF/screenshot of the web view; embed near the top. *(screenshot `docs/img/web-view.png`, rendered with headless Chrome; no GIF)*

### 7B. Polish
- [x] **M7.10** `make demo` runs: ingest (if needed) → `why "checkout 502s"` → `blast sg-payments` → `pci`.
- [x] **M7.11** Check `--help` text for every command.
- [x] **M7.12** Run full test suite; fix failures.
- [x] **M7.13** Grep repo + git history for secrets/keys.
- [x] **M7.14** Remove dead code (`spike/` already deleted). *(removed the unused `graph.run_read`)*
- [x] **M7.15** Add a LICENSE (e.g. MIT). *(MIT, copyright "Kabir": please confirm the holder name)*

### 7C. Fresh-clone test
- [x] **M7.16** Clone into a new directory (ideally a clean machine/container). *(not a separate machine: a clean folder holding exactly the files git would commit, cloned with `git clone`, run in an empty environment with no API keys, no `relate` CLI and no pip cache)*
- [x] **M7.17** Follow the README only, with a timer.
- [x] **M7.18** Confirm first result in < 2 minutes. *(49 s and 75 s on two runs; install time depends on download speed)*
- [x] **M7.19** Confirm everything works with no LLM key.
- [x] **M7.20** Fix any README gaps found; repeat once. *(found and fixed 3 tests that only passed on my machine; repeated the run once, clean)*

- [x] **M7.21** Review fixes: `make install` checks for Python 3.10+ (macOS's built-in 3.9 gets a clear message; `PYTHON=` override); data is found from the current folder after a plain `pip install .` (or `TREMLO_HOME`); dependency versions capped; Relate CLI telemetry noted in README; "What changed during the build" added to DESIGN.md; CI workflow `.github/workflows/tests.yml` (Python 3.10/3.12/3.14, not yet run: needs a push).

**Gate M7:** README matches template; fresh clone → first result in < 2 min.

---

## Milestone 8 — Submit ★ (Day 10–11 · Dec 10–11)

### 8.0 Before submitting: action list, in order

Deadline: **Thu Dec 11, 6:00 PM PST**. Aim to submit by **Dec 11 noon PST**. "You" = the project owner; "Claude" = done in a Claude Code session.

- [x] **S1 · Claude · Replace README placeholders** with `https://github.com/dexkode4/tremlo.git`.
  Done when: no `<this repository>`, `<owner>` or `<you>` left in README.md. *(done Dec 3)*
- [x] **S2 · Claude + you · Commit and push everything.** *(done Dec 3: pushed as `c9bfd88`)*
  1. Claude: commit the uncommitted work (README production section, `docs/graph-json.md`, its test, TASKS.md).
  2. You: `git push origin main`. `main` was 2 commits ahead of GitHub on Dec 3.
  Done when: `git status -sb` shows `## main...origin/main` with nothing ahead.
- [x] **S3 · You · Make the repository public and add topics** (covers M8.10, M8.11, M8.18). *(done Dec 3: public, both topics set)*
  1. GitHub → dexkode4/tremlo → **Settings → General → Danger Zone → Change visibility → Public**.
  2. Repository home page → ⚙ next to **About** → **Topics**: `relate`, `relate-neo4j-hackathon` → Save.
  Done when: https://github.com/dexkode4/tremlo opens in a private/incognito window and shows both topics.
- [x] **S4 · Claude · Check the first CI run is green.** *(done Dec 3: run for `c9bfd88` green on all 5 jobs, incl. Python 3.10 and the page-build check)*
  1. Open the repo's **Actions** tab (or `gh run list`).
  2. Both jobs must pass: **tests** (Python 3.10, 3.12, 3.14 on Linux; 3.14 on macOS) and **Browser view is built from its source**.
  3. If one fails: fix, push, repeat. Python 3.10 has never been run before this.
  Done when: the latest run on `main` is green for every job.
- [x] **S5 · Claude, then ideally you on another machine · Fresh-clone test from GitHub** (covers M8.12, M8.24). *(done Dec 3 by Claude from GitHub in a clean environment: first result at 68 s, 299 passed / 12 skipped. A run on a second machine by you is still a good idea.)*
  1. In an empty folder: `git clone https://github.com/dexkode4/tremlo.git && cd tremlo`, then `make install` and `make demo`, timed, with no API key set.
  2. Check `data/tremlo.rl` and `web/index.html` arrived, and `make test` passes.
  Done when: the first result appears in under 2 minutes, following the README only.
- [x] **S6 · You · Confirm two wordings.** *(target Dec 4)*
  1. **LICENSE**: is "Copyright (c) 2026 Kabir" the right name, and MIT the licence you want? *(confirmed Dec 3: Kabir, MIT)*
  2. **README → AI usage**: is the description of your role and of the AI tools accurate? The hackathon requires this disclosure. *(confirmed Dec 3: no other AI tools; role reworded to say DESIGN.md was shaped together with Claude Code)*
  Done when: you've said "OK" or given the corrections, and they're committed.
- [x] **S7 · Claude · Update the demo script** in DESIGN.md §14 for the current product: "Check tremor" wording, top-to-bottom graph, collapsible panel, `#why:checkout` links, `tremlo ask` with OpenAI. *(done Dec 3 as `docs/demo-script.md`; removed Dec 8 once the video was recorded)*
  Done when: the script has exact commands, the browser link to open, and timings that add up to 2:00 or less.
- [x] **S8 · You · Record and upload the video** (covers M8.1–M8.9 below and M8.22). *(target Dec 8–9)* Done Dec 8: https://youtu.be/iQSEDcCqchc (unlisted or public, plays without sign-in).
  1. Follow the updated script. Use a large terminal font and close unrelated tabs.
  2. Upload to YouTube or Vimeo as **Public** or **Unlisted** (the rules need "publicly viewable"), and check it plays in a private window.
  Done when: you have a link that plays while logged out, and the video is 2:00 or shorter.
- [x] **S9 · Claude · Add the video link to the README** (covers M8.13), then commit; you push. *(after S8)*
  Done when: the link is near the top of the README on GitHub.
- [ ] **S10 · Claude drafts, you submit · Devpost entry** (covers M8.14–M8.17 and M8.23). *(draft by Dec 9, submit by Dec 11 noon PST)*
  1. Claude: draft the description (use case, what connects to what), how Relate is used, setup steps, capabilities, and the AI tools used.
  2. You: paste it into Devpost, add the repo link and video link, and submit.
  Done when: Devpost shows the entry as submitted before the deadline.

**Optional, if there's time**
- [ ] **O1 · You · MCP in Claude Desktop** (M6.15, 5 minutes): `tremlo mcp-config` → paste into `claude_desktop_config.json` → restart → ask the README's first MCP prompt. Then the video can say "works with Claude Desktop".
- [ ] **O2 · Claude · Change-aware tremor check for firewall rules** (1–2 days): say "this change will block `checkout` → `payments`" instead of "could be affected". The strongest demo upgrade, but not required.
- [x] **O4 · You + Claude · Real Terraform test** *(done Dec 5)*: you deployed a small free AWS setup (VPC, 2 subnets, 2 security groups, IAM role, S3 bucket) and exported its state. It found three gaps, now fixed in `tremlo/ingest/terraform.py`: `"tags": null` crashed ingest; an IAM role and a security group both named `app` merged into one node; and references held cloud ids (`vpc-0a9f…`) and addresses (`aws_vpc.main`), so no edges matched. Now: 7 nodes, 5 edges, no warnings. Also reads child modules and skips data sources. Remember to `terraform destroy` and delete the `terraform-test` IAM user.
- [ ] **O3 · Claude · Multiple incidents + shared cause** (about half a day, plus sample data and script changes): an `incidents` list in `changes.json` (the single fields keep working), root cause per incident time, one strip line and FAILING badge per failing service, and a query that ranks recent changes every failing service depends on. Decided Dec 3: planned, not before submission.

### 8A. Demo video (≤ 2 min, per DESIGN §14)
- [ ] **M8.1** Prepare terminal (large font, clean prompt) and browser tab.
- [ ] **M8.2** Rehearse script once end-to-end with a timer.
- [ ] **M8.3** Record 0:00–0:15 problem framing.
- [ ] **M8.4** Record 0:15–0:40 `tremlo why "checkout 502s"`.
- [ ] **M8.5** Record 0:40–1:05 web view tremor animation.
- [ ] **M8.6** Record 1:05–1:25 `tremlo pci`.
- [ ] **M8.7** Record 1:25–1:45 `tremlo ask` + MCP mention.
- [ ] **M8.8** Record 1:45–2:00 "One file. No server." outro.
- [ ] **M8.9** Edit, check length ≤ 2:00, upload as public; copy link.

### 8B. Publish
- [x] **M8.10** Create public GitHub repo `tremlo`; push. *(done: public at github.com/dexkode4/tremlo)*
- [x] **M8.11** Set topics `relate`, `relate-neo4j-hackathon`. *(done)*
- [x] **M8.12** Confirm `data/tremlo.rl` is in the pushed repo. *(done: verified in the fresh clone)*
- [ ] **M8.13** Add video link to README.

### 8C. Devpost
- [ ] **M8.14** Write description: use case + what connects to what.
- [ ] **M8.15** Add repo link, setup summary, video link.
- [ ] **M8.16** List capabilities, Relate features, tools, and AI used.
- [ ] **M8.17** Submit before **Dec 11, 6:00 PM PST** (aim for Dec 11 noon).

### 8D. Final checklist (DESIGN §17)
- [x] **M8.18** Public repo + topics. *(done)*
- [x] **M8.19** `data/tremlo.rl` committed. *(done: committed)*
- [x] **M8.20** README per template + AI usage + LLM provider/model/key location. *(done in M7; S6 confirms the AI-usage wording)*
- [x] **M8.21** `.env.example` present; no secrets in history. *(done: checked in M7.13; recheck after S2)*
- [ ] **M8.22** Demo video 1–2 min, publicly viewable.
- [ ] **M8.23** Devpost complete.
- [x] **M8.24** Fresh-clone test passed. *(done Dec 3: from GitHub, 68 s to first result)*

---

## Cut list (if behind schedule)

Cut in this order, top first:
1. ☆ WASM in-browser query (M6.17)
2. ☆ Vector search (M4.11)
3. `IN_SCOPE_OF` / `Control` materialization (M3.19)
4. Web view node side panel + fade effects (M6.7, M6.11)
5. Entire web view → replace with a screenshot of CLI output (keep MCP)

Never cut: M0, ingestion, the three core queries, README, fresh-clone test, submission.
