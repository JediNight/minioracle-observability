# MiniOracle Observability — As-Built and Production Architecture

**Date:** 2026-07-19
**Status:** As-built local demo complete; production design proposed
**Audience:** A team migrating off the Grafana metrics stack onto VictoriaMetrics

---

## 1. Overview

MiniOracle is a toy **decentralized oracle network (DON)** — a Chainlink-style
price oracle — built to serve as a realistic, always-busy **telemetry source**.
An `aggregator` fans a price request out to three `oracle-node` replicas; each
node calls a `data-feed-adapter` that fetches a live crypto price (Alpaca in the
demo); the aggregator medianizes the responses into a signed answer. Every round
emits a distributed trace, business metrics, structured logs, and — once the
answer is written — a durable analytics row. The point is not the oracle; it is
that one oracle round exercises **every observability plane at once**, which
makes the platform easy to demonstrate and easy to reason about.

The platform is deliberately **VictoriaMetrics-forward**. It exists to show a
team that VictoriaMetrics (metrics), VictoriaLogs (logs), and Grafana Tempo
(traces) are a credible, lighter-footprint replacement for a Prometheus-centred
Grafana stack — and that the migration keeps the parts that matter: Prometheus
scrape compatibility, PromQL, dashboards-as-code, and a Prometheus-style alerting
chain. A single oracle round is observable across **five planes**: a trace
(Tempo), metrics (VictoriaMetrics), logs (VictoriaLogs), eBPF network flows
(Hubble), and a durable Iceberg row on object storage — and when a price deviates
too far, an alert fires through the whole chain.

---

## 2. As-Built (Local) Architecture

![Local (KIND) architecture](../diagrams/architecture-local.png)

The whole system runs on a single **Cilium-native KIND cluster**, provisioned
from zero with one command and thereafter self-healing through GitOps.

### Platform / CNI

Terraform seeds **Cilium** imperatively (resolving the bootstrap paradox — a
CNI-less cluster cannot schedule ArgoCD), installs **ArgoCD**, then hands control
to an **App-of-ApplicationSets** that manages every other component in
dependency-ordered sync waves. Cilium provides the CNI, a sidecar-free **L7
service mesh**, the **Gateway API** ingress (Envoy-based), and **Hubble** for
eBPF network-flow visibility. Ingress reaches Grafana through the Cilium Gateway.

### Applications (`ns: minioracle`)

Three OpenTelemetry-instrumented Python/FastAPI services: `aggregator`,
`oracle-node` (a 3-replica **StatefulSet**, giving each node a stable identity),
and `data-feed-adapter`, which calls the external **Alpaca Crypto API**. An L7
Cilium network policy on the adapter demonstrates the mesh: unauthorized `POST`
is rejected at L7 (403) and unlabeled pods are dropped at L3.

### Observability (`ns: observability`)

- **Collection.** An **OTel Collector gateway** is the single OTLP front door;
  an **OTel log agent** (DaemonSet) ships pod logs to it. **vmagent** provides
  the Prometheus-style pull path.
- **Storage.** **VictoriaMetrics** (single-node), **VictoriaLogs**, and
  **Tempo** — each backed by a PersistentVolume via `local-path-provisioner`.
- **Visualize / alert.** **Grafana** (datasources via Helm; dashboards as code
  via the Terraform `grafana` provider), **vmalert**, and **Alertmanager**.

**Two ingestion paths, on purpose:**

1. **OTLP push** — apps and the log agent send traces and logs to the OTel
   Collector gateway, which routes metrics → VictoriaMetrics (Prometheus
   remote-write), logs → VictoriaLogs (OTLP HTTP), traces → Tempo (OTLP gRPC).
2. **Prometheus pull** — **vmagent** service-discovers and scrapes `/metrics`
   from the apps, Kafka, and Postgres, then `remote_write`s to VictoriaMetrics.
   This is the drop-in replacement for a Prometheus server and the heart of the
   migration story.

### Data pipeline (`ns: datalake`)

The **fused CDC path** turns each oracle answer into analytics data. The
aggregator writes the answer to **Postgres**; **Debezium** (running in **Kafka
Connect**) captures the change and publishes to **Kafka** (Strimzi); the
**Iceberg sink** connector writes **parquet rows** to **MinIO** (S3-compatible),
with table metadata served by the **Iceberg REST catalog**.

### One round, five planes

A single oracle round produces, at once: a **trace** in Tempo
(`aggregator → oracle-node → data-feed-adapter`); the round's `oracle_price` and
SLI **metrics** in VictoriaMetrics; a structured **log** (carrying the
`trace_id`) in VictoriaLogs; eBPF **network flows** in Hubble; and — after the
write — a durable **Iceberg row** on MinIO. When deviation exceeds 5%, a
`PriceDeviationSpike` **alert** fires vmalert → Alertmanager → webhook and is
itself queryable back in VictoriaLogs.

---

## 3. Production (AWS) Architecture

![Production (AWS) architecture](../diagrams/architecture-production.png)

The production design keeps the same shape and the same VictoriaMetrics-forward
telemetry model, but replaces every local shortcut with a managed, multi-AZ,
horizontally-scalable service.

### Managed-service mapping

- **EKS with Cilium CNI** replaces KIND, spread across three Availability Zones,
  with **HPA** on the apps and **PodDisruptionBudgets** for safe rollouts.
  Ingress is **Route 53 → ALB → Cilium Gateway**.
- **Aurora PostgreSQL (Multi-AZ)** replaces the Postgres pod. Its WAL feeds
  **MSK Connect (Debezium)** → **Amazon MSK (Kafka)** → **MSK Connect (Iceberg
  sink)** → **S3** data lake, with the **Glue Data Catalog** replacing the local
  Iceberg REST catalog.
- **VictoriaMetrics runs as a cluster** — `vminsert` / `vmstorage` / `vmselect`
  — so ingestion, storage, and query scale independently; `vmstorage` PVs are
  **EBS gp3**, with long-term storage and backups to **S3**. **VictoriaLogs**
  runs clustered; **Tempo** uses an **S3** backend for trace blocks.
- **OTel Collector is two-tier**: an **agent DaemonSet** on every node forwards
  to an **autoscaled gateway Deployment** — decoupling per-node collection from
  fan-out to the backends (the local demo runs the gateway tier only).
- **Grafana** runs HA (2+ replicas); **vmalert** and **Alertmanager** run as HA
  clusters. **Secrets Manager** holds feed credentials and DB secrets;
  external **premium market-data feeds** replace the Alpaca paper feed.

### HA / scaling / DR posture

- **Multi-AZ everywhere** — EKS node groups, Aurora, and MSK span three AZs;
  an AZ loss degrades but does not down the platform.
- **Independent scaling** — the VM cluster scales query (`vmselect`), ingest
  (`vminsert`), and storage (`vmstorage`) separately; the OTel gateway and all
  apps scale on load via HPA.
- **Durability / DR** — S3 (11 nines) holds the Iceberg data lake, Tempo trace
  blocks, and VM backups; Aurora and MSK provide managed, replicated storage
  with point-in-time recovery. State that matters survives node, pod, and AZ
  failure.

---

## 4. Local → Production Delta

| Concern | Local (as-built) | Production (AWS) |
|---|---|---|
| Cluster | KIND (single node) | **EKS, multi-AZ** (Cilium CNI) |
| Metrics store | VictoriaMetrics **single-node** | **VM cluster** (vminsert / vmstorage / vmselect) |
| OTel collection | Single **gateway** | **Agent (DaemonSet) + gateway (autoscaled)** two tiers |
| Log store | VictoriaLogs single | **VictoriaLogs cluster** |
| Traces backend | Tempo, local filesystem | **Tempo, S3 backend** |
| Kafka | Strimzi, ephemeral single-node | **Amazon MSK** (managed, multi-AZ) |
| CDC connectors | Kafka Connect pod | **MSK Connect** (Debezium + Iceberg sink) |
| Object storage | MinIO | **Amazon S3** |
| Table catalog | Iceberg REST (in-memory) | **Glue Data Catalog** |
| Relational DB | Postgres pod | **Aurora PostgreSQL, Multi-AZ** |
| Block storage | `local-path` PV | **EBS gp3** (vmstorage PVs) |
| Secrets | Kubernetes Secret | **AWS Secrets Manager** |
| Market data | Alpaca paper feed | **Premium feeds** (Alpaca / Coinbase / …) |
| App availability | Single replicas | **HPA + PDB**, multi-replica |
| Grafana / alerting | Single instances | **HA Grafana, vmalert & Alertmanager clusters** |
| Ingress | Cilium Gateway (NodePort) | **Route 53 → ALB → Cilium Gateway** |

---

## 5. Observability design rationale

**VictoriaMetrics over Prometheus.** VictoriaMetrics keeps Prometheus's scrape
model, PromQL, and remote-write, but at a fraction of the memory and disk
footprint and with a clustered mode that scales ingest, storage, and query
independently. That is the whole migration thesis: keep the interface, shed the
cost, gain horizontal scale.

**Push *and* pull, both.** OTLP push (apps → collector) is the right model for
traces and logs, which are event streams best emitted by the application. Pull
(vmagent scraping `/metrics`) is the right model for metrics, because it gives
central control of cardinality, relabeling, and target discovery — and because
it is exactly what a Prometheus shop already runs. Supporting both means the
platform fits existing instrumentation without a rewrite.

**VictoriaLogs and Tempo.** VictoriaLogs pairs naturally with VictoriaMetrics
(same operational model, LogsQL alongside PromQL) and is far lighter than an
ELK stack. Tempo is the pragmatic trace store: cheap object-storage backend,
trace-to-logs correlation in Grafana via `trace_id`, and no sampling infra to
run for demo-scale volume.

**Cilium / Hubble as a second observability plane.** OTel gives *application*
truth; Hubble's eBPF flow logs give *network* truth. Together they answer the
question incident responders actually ask — "is it the app or the network?" —
without instrumenting the network by hand.

**Dashboards as code.** Grafana dashboards are provisioned through the Terraform
`grafana` provider, so they are version-controlled, reviewable, and reproducible
rather than clicked into a database.

**Alerting chain.** `vmalert` reads rules from VictoriaMetrics, evaluates them,
and notifies **Alertmanager**, which routes to a webhook; alert state is written
back into VM (surviving restarts) and alert events land in VictoriaLogs — so
alerts are both actionable and auditable.

---

## 6. Operability signals

**Health checks.** Every service exposes liveness/readiness probes; ArgoCD
reports sync/health per application; `task verify` asserts all five planes plus
the CDC path end-to-end, and `proof-persistence.sh` kills the VictoriaMetrics
pod to prove PersistentVolume-backed history survives.

**Alert rules** (`vmalert`, group `minioracle`):

| Alert | Expression (summary) | Severity |
|---|---|---|
| `FeedStale` | `max(oracle_feed_staleness_seconds) > 60` | critical |
| `TooFewNodes` | `min(oracle_nodes_responded) < 2` | warning |
| `PriceDeviationSpike` | `max(oracle_round_deviation_pct) > 5` | warning |
| `AdapterErrorRateHigh` | adapter fetch error ratio `> 0.2` over 2m | warning |

**Dashboards** (provisioned as code):

1. **Platform & Network Health** — Hubble flows by verdict, flow drops, scrape
   targets up, observability pod memory.
2. **Gateway Ingress** — request/latency/status by backend, plus Hubble L7 HTTP.
3. **Kafka Broker** — controller, under-replicated/offline partitions,
   throughput, ISR churn.
4. **Kafka Connect / CDC** — task status, sink/source write rates, consumer lag.
5. **Postgres / CDC Source** — the source side of the pipeline.

**CDC SLI.** **Replication-slot lag** is the primary CDC service-level
indicator: it measures how far the Iceberg sink trails live writes, i.e. how
stale the analytics data lake is. Consumer lag on the sink topic and the
"sink active records" backlog corroborate it. In production these become the
alerting signals that guard data-lake freshness.
