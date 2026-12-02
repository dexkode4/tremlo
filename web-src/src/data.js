// Graph data comes from `tremlo export` (web/graph.js sets window.TREMLO_GRAPH). Nothing is computed
// here that the command line would answer differently: presets and per-node answers were produced
// by the same Relate queries as `tremlo blast | why | pci`.

export async function loadGraph() {
  if (window.TREMLO_GRAPH) return window.TREMLO_GRAPH;
  const response = await fetch("graph.json");
  if (!response.ok) throw new Error("graph.json not found");
  return response.json();
}

export const GROUP_ORDER = ["Service", "DataStore", "Resource", "Pipeline", "Change", "Control"];
export const GROUP_LABEL = {
  Service: "Services", DataStore: "Data stores", Resource: "Resources",
  Pipeline: "Pipelines", Change: "Changes", Control: "Controls",
};
export const DEFAULT_GROUPS = ["Service", "DataStore", "Resource"];
export const DEPENDENCY_RELS = new Set(["DEPENDS_ON", "READS_FROM", "WRITES_TO"]);
export const DASHED_RELS = new Set(["DEPLOYS", "MODIFIES", "PRODUCED_BY"]);

/** A per-node question ("Check tremor" / "Why is this failing?") as a preset. */
export function explorePreset(data, kind, id) {
  const ex = data.explore;
  const lite = ex && ex[kind] && ex[kind][id];
  if (!lite) return null;
  const blast = kind === "blast";
  return {
    id: `${kind}:${id}`,
    kind: blast ? "blast_radius" : "root_cause",
    subject: id,
    title: (blast ? "Tremor check: " : "Root cause: ") + id,
    question: blast ? `What could be affected if ${id} changes?` : `Why is ${id} failing?`,
    layers: lite.layers, answers: lite.answers, focus: lite.focus, empty: lite.empty,
    cypher: ex.cypher[kind],
    params: blast ? { id } : { id, ...(ex.why_params || {}) },
  };
}

/** `#why:checkout`, `#blast:sg-payments`, `#pci` or `#blast:<any node>` → a preset, or null. */
export function presetFromHash(data, hash) {
  const key = decodeURIComponent((hash || "").replace(/^#/, ""));
  if (!key) return null;
  const [kind, id] = key.split(":");
  return data.presets.find((p) => p.id === key) || (id ? explorePreset(data, kind, id) : null);
}
