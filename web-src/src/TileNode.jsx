import { memo } from "react";
import { Handle, Position } from "@xyflow/react";
import { iconFor } from "./icons.js";

/** An n8n-style tile: icon card, name and kind underneath; arrows arrive on top and leave from the bottom. */
function TileNode({ data }) {
  const Icon = iconFor(data.node);
  const classes = ["tile", `g-${data.node.group}`];
  if (data.lit) classes.push("is-lit");
  if (data.faded) classes.push("is-faded");
  if (data.culprit) classes.push("is-culprit");
  if (data.selected) classes.push("is-selected");
  return (
    <div className={classes.join(" ")} title={data.node.description || data.node.name}>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <div className="tile-card">
        {data.litAt ? <span key={data.litAt} className="ripple" aria-hidden="true" /> : null}
        <Icon className="tile-icon" size={30} strokeWidth={1.6} aria-hidden="true" />
        {data.node.classification === "pci" ? <span className="pill pill-pci">PCI</span> : null}
        {data.culprit ? <span className="pill pill-culprit">CULPRIT</span> : null}
      </div>
      <div className="tile-name">{data.node.name}</div>
      <div className="tile-kind">{data.node.kind}</div>
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </div>
  );
}

export default memo(TileNode);
