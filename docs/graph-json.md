# `graph.json` format

`tremlo export` writes the graph and its pre-computed answers to `web/graph.json` (and the same data to
`web/graph.js`, which sets `window.TREMLO_GRAPH`, so a page opened from disk can load it). Tremlo's own
browser view reads it. You can read it to build your own UI: a developer-portal plugin, a dashboard, or a
report.

Every answer in this file was computed by Relate with the same queries as the command line
(`tremlo blast`, `tremlo why`, `tremlo pci`). A UI that reads it shows exactly what the terminal would.
It only holds answers computed at export time: for other questions, query the store live (see the README's
production section).

The output is deterministic (no timestamps), so re-exporting an unchanged store gives an identical file.

## Top level

```json
{ "meta": {…}, "nodes": [ … ], "edges": [ … ], "presets": [ … ], "explore": { … } }
```

| Key | What it holds |
|---|---|
| `meta` | Title, tagline, the incident, counts, and the Cypher used to read nodes and edges |
| `nodes` | Every node, in Cytoscape-style `{ "data": … }` objects |
| `edges` | Every relationship, in the same style |
| `presets` | The featured questions with their answers and animation steps |
| `explore` | The tremor check and root cause for **every** service, data store and resource |

## `meta`

| Key | Type | Meaning |
|---|---|---|
| `title`, `tagline` | string | Display text |
| `incident_at` | string or `null` | Stored incident time (ISO-8601 UTC). Root-cause answers look back from it; `null` when the store has none |
| `incident` | object or `null` | The recorded incident: `at` (same as `incident_at`), `summary` (one line) and `node` (the failing service's id, or `null` if unknown or not in the graph). The browser view shows it as a red strip and marks `node` FAILING; `null` when the store has none |
| `node_counts` | object | Nodes per label, e.g. `{ "Service": 6, … }` |
| `edge_counts` | object | Relationships per type, e.g. `{ "DEPENDS_ON": 38, … }` |
| `nodes_cypher`, `edges_cypher` | string | The queries that read `nodes` and `edges` |

## `nodes[].data`

```json
{ "id": "payments-db", "name": "payments-db", "group": "DataStore", "kind": "database (DB)",
  "description": "Database (DB) payments-db: Primary database for card and payment data. …",
  "classification": "pci", "source": "terraform/terraform.tfstate.json", "props": { "engine": "postgres" } }
```

| Key | Meaning |
|---|---|
| `id` | Unique node id, used everywhere else in the file |
| `name` | Display name |
| `group` | Node label: `Service`, `DataStore`, `Resource`, `Pipeline` or `Change` |
| `kind` | Human-readable kind, e.g. `security group (firewall)` |
| `description` | One sentence, also used by search |
| `classification` | `pci`, `pii`, `internal`, or `null` (data stores only) |
| `source` | Input file the node came from, relative to the ingested folder |
| `props` | Other properties, depending on the label (`type`, `env`, `owner_team`, `replicas`, `ts`, `author`, …) |

## `edges[].data`

```json
{ "id": "payments|DEPENDS_ON|sg-payments", "source": "payments", "target": "sg-payments", "rel": "DEPENDS_ON" }
```

`source` → `target` points from the dependent to its dependency for `DEPENDS_ON`, `READS_FROM` and `WRITES_TO`;
`DEPLOYS` points from a pipeline, `MODIFIES` and `PRODUCED_BY` from a change. The `id` is always
`source|rel|target`.

## `presets[]`

One object per featured question.

| Key | Meaning |
|---|---|
| `id` | `blast:<node>`, `why:<node>` or `pci`; also the browser view's link (`index.html#why:checkout`) |
| `title`, `question` | Display text, e.g. `Tremor check: sg-payments` / `What could be affected if sg-payments changes?` |
| `kind` | `blast_radius`, `root_cause` or `pci_scope` |
| `subject` | The node asked about (`null` for PCI scope) |
| `answers` | The results, best first (below) |
| `layers` | Animation steps: each `{ "nodes": [ids], "edges": [edge ids] }` lights up one hop further out |
| `focus` | Node ids to zoom to |
| `empty` | Message to show when `answers` is empty, otherwise `null` |
| `cypher`, `params` | The exact query and parameters that produced the answers |

### `answers[]`

```json
{ "id": "chg-0412", "title": "#1  chg-0412  ·  score 1.67",
  "detail": "Tighten sg-payments ingress to 10.0.2.0/24  (2026-11-30 14:00:00 UTC, 2 hop(s) from checkout)",
  "path": "checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412",
  "flag": "culprit",
  "nodes": ["checkout", "payments", "sg-payments", "chg-0412"],
  "edges": ["checkout|DEPENDS_ON|payments", "payments|DEPENDS_ON|sg-payments", "chg-0412|MODIFIES|sg-payments"] }
```

| Key | Meaning |
|---|---|
| `id` | The answer's node: an affected node, a suspected change, or an in-scope node |
| `title`, `detail` | Display text |
| `path` | The evidence path as text |
| `flag` | `culprit` (top root-cause suspect), `pci`, or `null` |
| `nodes`, `edges` | The path's node ids and edge ids, for highlighting it |

## `explore`

The same answers for every service, data store and resource, so a UI can offer "Check tremor" and
"Why is this failing?" on any node.

```json
{ "blast": { "<node id>": {…} }, "why": { "<node id>": {…} },
  "cypher": { "blast": "…", "why": "…" }, "why_params": { "since": "…", "at": "…" } }
```

Each entry under `blast` and `why` has `layers`, `answers`, `focus` and `empty`, exactly as in a preset. The
Cypher is the same for every node (only `$id` changes), so it is stored once in `cypher`; root cause also
used the time window in `why_params`.
