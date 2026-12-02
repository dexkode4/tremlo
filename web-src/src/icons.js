// One icon per category (and per resource type), instead of a plain coloured blob.
import {
  Archive, Boxes, Cloud, Database, GitCommitHorizontal, KeyRound, Network, Rocket, Server, Shield, Split, Waypoints, Zap,
} from "lucide-react";

const RESOURCE_ICONS = {
  aws_security_group: Shield,
  aws_vpc: Network,
  aws_subnet: Waypoints,
  aws_lb: Split,
  aws_iam_role: KeyRound,
  aws_s3_bucket: Archive,
  aws_eks_cluster: Boxes,
};

export function iconFor(node) {
  const props = node.props || {};
  switch (node.group) {
    case "Service": return Server;
    case "DataStore": return props.engine === "redis" ? Zap : Database;
    case "Pipeline": return Rocket;
    case "Change": return GitCommitHorizontal;
    case "Resource": return RESOURCE_ICONS[props.type] || Cloud;
    default: return Cloud;
  }
}
