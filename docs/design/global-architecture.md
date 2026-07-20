# Global / Production Architecture — Victoria Stack + Tempo on AWS

**Status:** reference design for production questions (the submission itself is
the local pipeline — see `local-observability-design.md`).
**Decision:** central self-hosted **VictoriaMetrics cluster on EKS** as the
metrics store; thin agents in every workload cluster; regional hubs are an
*optional* scale-out, not the default.

---

## 1. Production baseline (single cluster → managed AWS)

The local pipeline maps onto managed, multi-AZ AWS services with the same
VictoriaMetrics-forward telemetry model:

| Concern | Local (as-built) | Production (AWS) |
|---|---|---|
| Cluster | KIND (single node) | **EKS, multi-AZ** (Cilium CNI) |
| Metrics store | VictoriaMetrics **single-node** | **VM cluster** (vminsert / vmstorage / vmselect) |
| OTel collection | Single **gateway** | **Agent DaemonSet + autoscaled gateway** (two tiers) |
| Logs | VictoriaLogs single | **VictoriaLogs cluster** |
| Traces | Tempo, local filesystem | **Tempo, S3 backend** |
| Kafka | Strimzi, ephemeral | **Amazon MSK** (multi-AZ) |
| CDC connectors | Kafka Connect pod | **MSK Connect** (Debezium + Iceberg sink) |
| Object storage | MinIO | **Amazon S3** |
| Table catalog | Iceberg REST (in-mem) | **Glue Data Catalog** |
| Relational DB | Postgres pod | **Aurora PostgreSQL, Multi-AZ** |
| Block storage | `local-path` PV | **EBS gp3** (vmstorage PVs) |
| Secrets | Kubernetes Secret | **Secrets Manager** + External Secrets Operator |
| Market data | Alpaca paper | **Premium feeds** |
| App availability | Single replicas | **HPA + PDB**, multi-replica |
| Grafana / alerting | Single | **HA Grafana, vmalert & Alertmanager clusters** |
| Ingress | Cilium GW (NodePort) | **Route 53 → ALB → Cilium GW** |

**HA/DR posture:** multi-AZ everywhere (EKS node groups, Aurora, MSK); the VM
cluster scales ingest/storage/query independently; S3 (11 nines) holds the
Iceberg lake, Tempo blocks, and VM backups; Aurora/MSK give managed replicated
storage with PITR. An AZ loss degrades but does not down the platform.

---

## 2. Fleet aggregation — central store, thin spokes (the chosen model)

Many workload clusters, one observability view, **without** running a full
observability stack in every region.

```
 workload cluster (region A) ─ vmagent ─┐   remote_write (metrics)
                               OTel agent┤   OTLP (logs/traces)
 workload cluster (region B) ─ vmagent ─┼──────────────► CENTRAL OBSERVABILITY (primary region, EKS)
                               OTel agent┤                  VM cluster (vminsert/vmstorage/vmselect)
 workload cluster (region C) ─ vmagent ─┘                  VictoriaLogs cluster · Tempo (S3)
                                                           vmalert · Alertmanager · global Grafana
```

- **Spokes are thin & stateless:** each workload cluster runs only `vmagent`
  (metrics pull → remote-write) and an OTel Collector + log agent (traces/logs →
  OTLP). No storage on the spoke; onboarding a cluster is a templated agent
  bundle pointed at the central endpoints.
- **One central cluster holds the data:** a self-hosted **VM cluster** on EKS
  (vminsert/vmstorage/vmselect) + **VictoriaLogs** + **Tempo** (S3 backend), with
  **vmalert/Alertmanager** and **one global Grafana**. Single pane, full
  MetricsQL, lowest cost per sample.
- **Why not AMP:** AWS Managed Prometheus is PromQL-only (no MetricsQL),
  metrics-only (logs/traces still need VL + Tempo), and its per-sample pricing
  climbs at exactly the volumes that justify VM — it would invert the migration.
  If "managed" is the goal, **VictoriaMetrics Cloud** keeps MetricsQL + VM
  efficiency; self-hosted (chosen here) keeps full control and lowest cost.

### Cross-region connectivity
Spoke → central remote-write/OTLP runs **privately over AWS Transit Gateway**
(hub-and-spoke VPC mesh) to the central region's **internal NLBs** — no public
internet. `vmagent`'s on-disk queue buffers during a central-region blip and
replays on recovery, so a transient outage doesn't lose data. **Route 53**
fronts the Grafana/query ALB. Cross-region **egress** is the main cost to watch;
if it or scale becomes a problem, graduate to regional hubs (§5).

---

## 3. Load balancing (AWS / EKS)

Provisioned by the **AWS Load Balancer Controller**; the LB type is **per-path**
— L4 **NLB** for high-throughput/gRPC ingest, L7 **ALB** for HTTP query/UI.
`vmauth` sits behind the LB as the app-layer auth / tenant-routing / dedup proxy.

| Path | AWS LB | Behind it | Backends (scaled, ≥2 AZs, PDB) |
|---|---|---|---|
| Ingest — metrics (spoke remote-write) | **NLB** (internal) | `vmauth` | `vminsert` ×N → `vmstorage` shards |
| Ingest — logs | **NLB** (internal) | `vmauth` | `vlinsert` ×N → `vlstorage` |
| Ingest — traces (OTLP gRPC) | **NLB** (internal) | OTel gateway (autoscaled) | Tempo distributors |
| Query — metrics/logs (Grafana) | **ALB** (TLS/WAF) | `vmauth` | `vmselect` / `vlselect` ×N |
| UI — Grafana | **ALB** + **OIDC** | — | Grafana (HA) |

NLB for millions of remote-write/OTLP-gRPC req/s (L4, low latency, static IPs,
gRPC-native, cheaper per request); ALB for the HTTP surface (routing, TLS, WAF,
SSO). Storage PVs on **EBS gp3**; S3 access via **IRSA** (no static keys).

---

## 4. Meta-monitoring — "who watches the watcher"

**Cardinal rule: the monitor of the observability stack must not depend on the
stack it monitors.** Three layers:

1. **Self-instrumentation** — every component exposes `/metrics`; the stack
   scrapes itself for internal SLIs. Necessary, but can't catch a total outage
   (the reporter is the thing that's down).
2. **Independent meta-monitor** — a small, separate VictoriaMetrics single-node
   in a **separate account/VPC**, scraping the central stack with its **own**
   vmalert + Alertmanager and an independent notification path. It is
   deliberately tiny and boring so it rarely fails.
3. **Dead-man's-switch** — an always-firing `Watchdog` alert routed to an
   **external** heartbeat (PagerDuty/healthchecks). While healthy the heartbeat
   arrives continuously; if it **stops**, the external service pages — the only
   thing that catches a dead vmalert/Alertmanager, because a dead pipeline
   produces *silence*, invisible to threshold alerts.

**Alert on pipeline failure** (evaluated by the meta-monitor):

| Failure | Signal | Alert |
|---|---|---|
| A spoke went dark | no samples from `cluster="X"` | `absent(up{cluster="X"})` — **absence alerting** |
| vmagent can't ship | `vmagent_remotewrite_requests_total{status!~"2.."}` rising | `RemoteWriteFailing` |
| Ingestion stalled | `rate(vm_rows_inserted_total[5m]) == 0` | `IngestionStopped` |
| vmstorage at risk | `vm_free_disk_space_bytes` low | `StorageDiskLow` |
| Query degraded | `vmselect` errors / p99 latency | `QuerySlowOrErroring` |
| Collector dropping | `otelcol_exporter_send_failed_spans_total` rising | `CollectorDroppingData` |
| Backend down | `up{job="tempo|victoria-logs"} == 0` | `BackendDown` |
| Alerting dead | **Watchdog heartbeat stops** | external dead-man's-switch pages |

---

## 5. When to graduate to regional hubs (the escape hatch)

Keep the central model until a concrete driver forces regionalization:

- **Egress cost** — cross-region remote-write volume gets expensive.
- **Data residency** — telemetry must stay in-region for compliance.
- **Scale / blast radius** — one central store is a single failure domain, or
  ingest outgrows a single region.

![Regional-hub scale-out](../diagrams/architecture-multicluster.png)

Then: run a **VM cluster + VL + Tempo hub per region** (spokes write to their
local hub), and put a **global read layer** on top —
- **Metrics:** **multi-level `vmselect`** (top-level → regional vmselects;
  MetricsQL; a down region returns *partial* results, not a stalled query).
- **Logs:** **VictoriaLogs multilevel** (`vmauth` → `vlselect` over regional VL).
- **Traces:** Grafana **per-region Tempo datasource** + a `region` variable
  (true cross-cluster trace federation is Grafana Enterprise Traces).

*(Grounded in the VictoriaMetrics
[multi-regional guide](https://docs.victoriametrics.com/guides/multi-regional-setup-dedicated-regions/),
[VictoriaLogs multilevel](https://docs.victoriametrics.com/helm/victoria-logs-multilevel/),
and [Tempo multi-tenancy](https://grafana.com/docs/tempo/latest/operations/manage-advanced-systems/multitenancy/).)*

**Note on Promxy:** a migration-only bridge — it federates any
Prometheus-compatible source but is **PromQL-only (no MetricsQL)**, and its one
advantage (graceful region-down handling) is already covered by multi-level
`vmselect`. Use it *transitionally* while the fleet is mixed Prometheus/VM;
sunset it once everything is on VM.

---

*Diagram: `docs/diagrams/architecture-global.png`.*
