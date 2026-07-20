# Multi-Cluster Observability — Victoria Stack + Grafana Tempo

**Scope:** fleet aggregation — many workload clusters (across regions) ship
metrics, logs, and traces to regional observability hubs, with a single global
query view on top. Grounded in the official VictoriaMetrics
[multi-regional guide](https://docs.victoriametrics.com/guides/multi-regional-setup-dedicated-regions/),
[cluster docs](https://docs.victoriametrics.com/victoriametrics/cluster-victoriametrics/),
the [VictoriaLogs multilevel](https://docs.victoriametrics.com/helm/victoria-logs-multilevel/)
chart, and [Grafana Tempo multi-tenancy](https://grafana.com/docs/tempo/latest/operations/manage-advanced-systems/multitenancy/).

---

## 1. Topology: thin spokes, regional hubs, global read

- **Spokes (every workload cluster):** stateless agents only —
  `vmagent` (metrics, Prometheus-style scrape → remote-write), an OTel
  Collector + a log-collection agent (traces + logs → OTLP). No storage on the
  spoke; it just ships to its **regional** hub. This keeps blast radius small and
  spokes disposable.
- **Regional hub (one per region):** the stateful tier —
  a VictoriaMetrics **cluster** (`vminsert` / `vmstorage` / `vmselect`),
  **VictoriaLogs** (`vlinsert` / `vlstorage` / `vlselect`), **Tempo** with an
  object-store backend (S3/GCS), plus a **regional** `vmalert` + Alertmanager.
  Each region holds *its own* clusters' data.
- **Global read layer:** a single pane that federates across regions
  (§2), fronted by one global Grafana.

Data stays in-region (lower egress, data-residency friendly); the global layer
reads across regions on demand.

## 2. Global query view (per official docs)

| Signal | Mechanism | Region-down behavior |
|---|---|---|
| **Metrics** | **Multi-level `vmselect`** — a top-level `vmselect` reads from each region's cluster-level `vmselect`, merges + dedups (`-dedup.minScrapeInterval`). Full **MetricsQL**. | Returns **partial** results (a down region is skipped, not a stalled query). |
| **Logs** | **VictoriaLogs multilevel** — `vmauth` → `vlselect` fanning out over regional VL storage groups (`storageNodes`). | Partial results. |
| **Traces** | Grafana **per-region Tempo datasource** + a `region` template variable. True cross-cluster trace federation is **Grafana Enterprise Traces** only. | Switch region in the UI. |

**Why multi-level `vmselect` and not the "global vmselect" the guide calls
"recommended":** that recommended variant assumes every region holds a *full
copy* (vmagent multi-writes to all regions) and the global `vmselect` waits on
*all* storages — that's a **DR / identical-data** model, wasteful for
*aggregation* and it degrades queries when a region is down. Multi-level
`vmselect` aggregates *distinct* regional datasets and tolerates a region
outage as partial data. Match the pattern to the driver.

**Promxy — migration-only bridge, not a target component.** Promxy federates
*any* Prometheus-compatible source but is **PromQL-only (no MetricsQL)**, and
its one real advantage (graceful region-down handling) is already provided by
multi-level `vmselect`. Use it *transitionally* while the fleet is mixed
(some regions still on Prometheus/Thanos during the VM migration) to present one
query endpoint; **sunset it** once every region is on VM. Do not bake it into
the end-state.

## 3. Load balancing

Every VM component that is **stateless** scales horizontally behind a load
balancer; **`vmauth`** is the VM-native auth + routing + load-balancing proxy
and is the standard front door.

| Path | Front door | Backends (scaled) |
|---|---|---|
| **Ingest (metrics)** | regional `vmauth` (or k8s Service/LB) | `vminsert` ×N (stateless) → `vmstorage` shards |
| **Ingest (logs)** | regional `vmauth` | `vlinsert` ×N → `vlstorage` |
| **Ingest (traces)** | OTel gateway (autoscaled) / LB | Tempo distributors |
| **Query (metrics)** | global `vmauth` | top-level `vmselect` ×N → regional `vmselect` |
| **Query (logs)** | `vmauth` | `vlselect` ×N |
| **Grafana → backends** | `vmauth` (metrics/logs), per-region Tempo | — |

Principles: `vminsert`/`vmselect`/`vlinsert`/`vlselect` are stateless → run
≥2 replicas behind the LB with a PodDisruptionBudget. `vmstorage`/`vlstorage`
are stateful (sharded, `-replicationFactor≥2` for HA). `vmagent` on each spoke
can list **multiple** `remoteWrite.url`s (or point at regional `vmauth`) so a
single vminsert/AZ loss doesn't drop ingestion; its on-disk queue buffers
during a hub outage and replays on recovery.

## 4. Meta-monitoring — "who watches the watcher"

**Cardinal rule: the monitor of the observability stack must not depend on the
stack it monitors.** Three layers:

### 4a. Self-instrumentation (necessary, not sufficient)
Every component exposes `/metrics`; the stack scrapes itself (`vmagent` scrapes
`vminsert`/`vmselect`/`vmstorage`, the OTel Collector, Tempo, VL, Alertmanager).
This gives the *internal* SLIs (below) — but it can't catch a total stack
outage, because the thing reporting the outage is the thing that's down.

### 4b. An independent meta-monitor
A **small, separate** VictoriaMetrics single-node per region (the "monitor of
monitors") that scrapes the main stack's components and runs its **own**
`vmalert` + Alertmanager with a **separate notification path**. Crucially it is
**cross-region**: region A's meta-monitor watches region B's stack and vice
versa (mutual monitoring), so a *full regional* outage is detected from
outside. The meta-monitor is deliberately tiny and boring so it rarely fails.

### 4c. Dead-man's-switch (catches "alerting itself is down")
A **`Watchdog`** alert that is **always firing** (expr `vector(1)`), routed
through vmalert → Alertmanager → an **external** heartbeat receiver
(PagerDuty/Opsgenie heartbeat, healthchecks.io, Grafana OnCall). While the
pipeline is healthy the heartbeat arrives continuously; if it **stops**, the
external service pages — this is the only thing that catches a dead vmalert or
Alertmanager, because a dead pipeline produces *silence*, and silence is
invisible to threshold alerts.

## 5. Alerting on observability-pipeline failures

Failure-mode → signal → alert (evaluated by the meta-monitor where the target
is the main stack):

| Failure | Signal | Alert |
|---|---|---|
| A spoke went dark | no samples from `cluster="X"` | `absent(up{cluster="X"})` for N min — **absence alerting** |
| vmagent can't ship | `vmagent_remotewrite_requests_total{status!~"2.."}` rising; queue growing | `RemoteWriteFailing` |
| Ingestion stalled | `rate(vm_rows_inserted_total[5m]) == 0` | `IngestionStopped` |
| vmstorage full / at risk | `vm_free_disk_space_bytes` low; `vm_rows` plateau | `StorageDiskLow` |
| Query path degraded | `vmselect` request errors / p99 latency | `QuerySlowOrErroring` |
| Collector dropping spans | `otelcol_exporter_send_failed_spans_total` rising | `CollectorDroppingData` |
| Tempo/VL ingester down | `up{job="tempo|victoria-logs"} == 0` | `BackendDown` |
| Alerting pipeline dead | **Watchdog heartbeat stops** (§4c) | external dead-man's-switch pages |

Route by severity: pipeline-down / dead-man's-switch → page immediately;
capacity/latency → ticket + Slack.

## 6. Rollout & retention notes

- **Retention tiering:** regional hubs keep recent/hot data on fast disk (e.g.
  15–30d on EBS gp3); long-term/downsampled data goes to object storage (VM
  supports S3-backed long-term; Tempo blocks live on S3 natively). Global
  queries hit the multi-level read layer; long-range/global historical queries
  hit the object-store tier.
- **Spoke onboarding is a one-liner:** a new workload cluster just deploys the
  agent bundle (`vmagent` + OTel/log agent) pointed at its regional hub —
  GitOps templated, no hub change required.
- **Auth between spoke and hub:** `vmauth` tokens or mTLS on the remote-write /
  OTLP path; the meta-monitor uses independent credentials so a compromised or
  broken main-stack secret doesn't blind it.

---

*Diagram: `docs/diagrams/architecture-multicluster.png`.*
