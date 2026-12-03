// Layered layout: a node sits after everything that depends on it, so arrows point away from the
// services toward the infrastructure they rely on. `direction` says which way that is.
import dagre from "@dagrejs/dagre";

export const NODE_W = 132;
export const NODE_H = 118;

// Direction -> what the picker shows. TB is the default.
export const DIRECTIONS = [
  { id: "TB", label: "Top to bottom" },
  { id: "LR", label: "Left to right" },
  { id: "BT", label: "Bottom to top" },
  { id: "RL", label: "Right to left" },
];
export const DEFAULT_DIRECTION = "TB";
export const isDirection = (value) => DIRECTIONS.some((d) => d.id === value);
export const isHorizontal = (direction) => direction === "LR" || direction === "RL";

export function layout(nodeIds, edges, direction = DEFAULT_DIRECTION) {
  const g = new dagre.graphlib.Graph();
  // Tiles are taller than wide (name and kind under the card), so side-by-side layouts need less room
  // between layers and more between tiles in a layer.
  const spacing = isHorizontal(direction) ? { nodesep: 18, ranksep: 110 } : { nodesep: 26, ranksep: 120 };
  g.setGraph({ rankdir: direction, ...spacing, marginx: 20, marginy: 20 });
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
