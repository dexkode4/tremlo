# Sample infrastructure conventions

How the sample files encode relationships. The ingesters (`tremlo/ingest/`) rely on these rules.

## IDs
- Terraform: a node's `id` is the resource's `name` (for example `sg-payments`, `payments-db`). When two resources share a name (an IAM role and a security group both called `app`), each of them uses its full Terraform address instead (`aws_security_group.app`). In this sample the Terraform `id` also equals the name; a real state file holds cloud ids, which are resolved as described below.
- Kubernetes: a node's `id` is the Deployment `metadata.name` (`checkout`).
- Pipelines: the workflow file name without extension (`deploy-checkout`).
- Changes: the `id` field in `changes.json` (`chg-0412`).

## Terraform (`terraform/terraform.tfstate.json`)
- Shape follows `terraform show -json`: `values.root_module.resources[]` (and `child_modules[]`, read recursively), each with `type`, `name`, `values` and optional `depends_on`. Data sources (`mode: "data"`) are skipped.
- References are top-level `values` keys: `vpc_id`, `subnet_id`, `subnet_ids`, `subnets`, `security_groups`, `vpc_security_group_ids`, `security_group_ids`, plus `depends_on`. Each becomes a `DEPENDS_ON` edge.
- A reference may name a resource by its name (as this sample does), its cloud id (`values.id`, e.g. `vpc-0a9f…`), its ARN or its Terraform address (`aws_vpc.main`, which is what real `depends_on` holds). A reference that matches nothing in the state, or matches two resources, is skipped with a warning.
- `values.tags` may be `null` (real state writes that for untagged resources).
- `aws_db_instance` and `aws_elasticache_cluster` are DataStores. Their `values.address` is the endpoint hostname, and `values.tags.classification` is `pci`, `pii` or `internal`.
- `aws_s3_bucket` stays a Resource. Its `values.bucket_domain_name` is its endpoint.

## Kubernetes (`k8s/*.yaml`)
- Each file holds one Deployment and one Service with the same name.
- In-cluster hostname: `<service>.default.svc` (for example `http://payments.default.svc:8443`). An env value containing one makes a `DEPENDS_ON` edge to that Service.
- Datastore and bucket hostnames are the Terraform endpoint (`values.address` or `bucket_domain_name`). An env value containing one makes an edge to that node: `READS_FROM` and/or `WRITES_TO` for DataStores, `DEPENDS_ON` for Resources.
- Deployment annotations (documented simplification, since real manifests do not carry these):
  - `tremlo.io/security-group: <id>` gives `DEPENDS_ON` to that security group.
  - `tremlo.io/iam-role: <id>` gives `DEPENDS_ON` to that IAM role.
  - `tremlo.io/access: "<datastore>=<mode>,..."` where mode is `read` (`READS_FROM` only), `write` (`WRITES_TO` only) or `rw` (both). A datastore reached through an env var but missing from this annotation gets `rw`.
- The `team` label is the Service's `owner_team`.

## GitHub Actions (`.github/workflows/*.yml`)
- A step running `kubectl set image deployment/<name>` makes a `DEPLOYS` edge to that Service.
- A step running `terraform apply` makes a `DEPLOYS` edge to every Terraform node.
- These workflows sit under `sample-infra/` and are not this repository's own CI.

## Changes (`changes.json`)
- `incident_at` is the fixed time of the planted incident. Queries default to it, so the demo is reproducible.
- `incident` describes it in one line, and `incident_node` names the failing service (optional). The browser view uses them for its incident strip and FAILING badge.
- `modifies` lists node ids. `pipeline` (optional) is a Pipeline id.
