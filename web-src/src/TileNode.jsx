import { memo } from "react";
import { Handle, Position } from "@xyflow/react";
import { iconFor } from "./icons.js";

// Where arrows arrive (target) and leave (source) for each layout direction.
const HANDLES = {
  TB: [Position.Top, Position.Bottom],
  BT: [Position.Bottom, Position.Top],
  LR: [Position.Left, Position.Right],
  RL: [Position.Right, Position.Left],
};

/** Let a long name wrap after `.`, `_`, `-`, `/` or `:` (as in `aws_security_group.app`) instead of
 *  mid-word. A name that fits on one line is unchanged. */
function breakable(name) {
  const parts = String(name).split(/(?<=[._\-/:])/);
  return parts.flatMap((part, i) => (i ? [<wbr key={i} />, part] : [part]));
}

/** An n8n-style tile: icon card, name and kind underneath. Arrows arrive on the side facing what
 *  depends on it and leave from the opposite side, following the layout direction. */
function TileNode({ data }) {
  const Icon = iconFor(data.node);
  const [inSide, outSide] = HANDLES[data.direction] || HANDLES.TB;
  const classes = ["tile", `g-${data.node.group}`];
  if (data.lit) classes.push("is-lit");
  if (data.faded) classes.push("is-faded");
  if (data.culprit) classes.push("is-culprit");
  if (data.selected) classes.push("is-selected");
  if (data.failing) classes.push("is-failing");
  return (
    <div className={classes.join(" ")} title={data.node.description || data.node.name}>
      <Handle type="target" position={inSide} isConnectable={false} />
      <div className="tile-card">
        {data.litAt ? <span key={data.litAt} className="ripple" aria-hidden="true" /> : null}
        <Icon className="tile-icon" size={30} strokeWidth={1.6} aria-hidden="true" />
        {data.node.classification === "pci" ? <span className="pill pill-pci">PCI</span> : null}
        {data.culprit ? <span className="pill pill-culprit">CULPRIT</span> : null}
        {data.failing ? <span className="pill pill-failing">FAILING</span> : null}
      </div>
      <div className="tile-name">{breakable(data.node.name)}</div>
      <div className="tile-kind">{data.node.kind}</div>
      <Handle type="source" position={outSide} isConnectable={false} />
    </div>
  );
}

export default memo(TileNode);
