// Top-to-bottom layered layout: a node sits below everything that depends on it, so arrows point down.
import dagre from "@dagrejs/dagre";

export const NODE_W = 132;
export const NODE_H = 118;

export function layout(nodeIds, edges) {
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: "TB", nodesep: 26, ranksep: 120, marginx: 20, marginy: 20 });
  g.setDefaultEdgeLabel(() => ({}));
  const ids = new Set(nodeIds);
  // Sort for a stable result between runs.
  [...ids].sort().forEach((id) => g.setNode(id, { width: NODE_W, height: NODE_H }));
  edges
    .filter((e) => ids.has(e.source) && ids.has(e.target))
    .sort((a, b) => a.id.localeCompare(b.id))
    .forEach((e) => g.setEdge(e.source, e.target));
  dagre.layout(g);
  const positions = {};
  ids.forEach((id) => {
    const n = g.node(id);
    positions[id] = { x: n.x - NODE_W / 2, y: n.y - NODE_H / 2 };
  });
  return positions;
}
