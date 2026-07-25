# MiniOracle — Local Observability Pipeline (Design & As-Built)

**Date:** 2026-07-20
**Scope:** a complete observability pipeline (metrics, logs, traces) that runs
**entirely on a local machine**, per the project brief.
**Framing:** built VictoriaMetrics-forward, for a team evaluating a move off the
Prometheus-centred Grafana stack.
**Repository:** https://github.com/JediNight/minioracle-observability (runs via `task up`)

---

## 1. Overview

MiniOracle is a toy **decentralized oracle network (DON)** — a Chainlink-style
price oracle — built to serve as a realistic, always-busy **telemetry source**.
An `aggregator` fans a price request out to three `oracle-node` replicas; each
node calls a `data-feed-adapter` that fetches a live crypto price (Alpaca); the
aggregator medianizes the responses into a signed answer. The point is not the
oracle; it is that **one oracle round exercises every observability plane at
once**, which makes the pipeline easy to demonstrate and easy to reason about.

The stack is deliberately **VictoriaMetrics-forward**: it shows that
VictoriaMetrics (metrics), VictoriaLogs (logs), and Grafana Tempo (traces) are a
credible, lighter-footprint replacement for a Prometheus-centred Grafana stack —
while keeping the parts that matter: Prometheus scrape compatibility, PromQL,
dashboards-as-code, and a Prometheus-style alerting chain.

---

## 2. Architecture (as-built)

**Figure 1 — Context diagram.** The three telemetry planes (push + pull), the
PV-backed stores, the single pane of glass, and the fused CDC path at a glance.

![Local (KIND) architecture — context](../diagrams/architecture-local-context.png)

*Edge colours: green = OTLP push · orange = Prometheus pull · gray = dashboard
queries / GitOps · firebrick = alerting · purple = CDC · blue = external.*

<details><summary><b>Figure 1b — full node-level detail</b> (click to expand)</summary>

![Local (KIND) architecture — detail](../diagrams/architecture-local.png)

</details>

The whole system runs on a single **Cilium-native KIND cluster**, provisioned
from zero with one command (`task up`) and thereafter self-healing through
GitOps.

### Platform / CNI
Terraform seeds **Cilium** imperatively (resolving the bootstrap paradox — a
CNI-less cluster cannot schedule ArgoCD), installs **ArgoCD**, then hands control
to an **App-of-ApplicationSets** that manages every other component in
dependency-ordered sync waves. That Terraform→ArgoCD handoff is the **GitOps
Bridge** pattern: Terraform owns only the imperative bootstrap (cluster, CNI,
ArgoCD itself), and declarative GitOps owns everything after. Cilium provides the
CNI, a sidecar-free **L7 service mesh**, the **Gateway API** ingress
(Envoy-based), and **Hubble** for eBPF network-flow visibility.

**Figure 1c — Deployment & bootstrap.** Terraform resolves the CNI paradox
imperatively, then hands off to ArgoCD, which converges the whole platform in
ordered sync waves (adopting the Terraform-seeded Cilium at wave −10):

![Deployment / bootstrap — Terraform seed → ArgoCD sync waves](../diagrams/architecture-deploy-bootstrap.png)

### Applications (`ns: minioracle`)
Three OpenTelemetry-instrumented Python/FastAPI services: `aggregator`,
`oracle-node` (a 3-replica **StatefulSet**, giving each node a stable identity),
and `data-feed-adapter`, which calls the external **Alpaca Crypto API**. An L7
Cilium network policy on the adapter demonstrates the mesh: an unauthorized
`POST` is rejected at L7 (403) and unlabeled pods are dropped at L3.

### Observability (`ns: observability`)
- **Collection.** An **OTel Collector gateway** is the single OTLP front door;
  an **OTel log agent** (DaemonSet) ships pod logs to it. **vmagent** provides
  the Prometheus-style pull path.
- **Storage (PersistentVolume-backed).** **VictoriaMetrics** (single-node),
  **VictoriaLogs**, and **Tempo** — each on a PV via `local-path-provisioner`.
- **Visualize / alert.** **Grafana** (datasources via Helm; dashboards as code
  via the Terraform `grafana` provider), **vmalert**, and **Alertmanager**.

### The three logical pipelines
The brief asks for one pipeline each for metrics, logs, and traces; the stack
provides all three, with **both OTLP-push and Prometheus-pull** ingestion:

1. **Metrics** — *pull:* **vmagent** service-discovers and scrapes `/metrics`
   from the apps, Kafka, and Postgres, then `remote_write`s to VictoriaMetrics
   (the drop-in Prometheus replacement, and the heart of the migration story).
   *push:* app OTLP metrics via the collector are also accepted.
2. **Logs** — apps and the OTel log-agent DaemonSet send logs (OTLP / pod-stdout)
   to the collector → **VictoriaLogs**; `trace_id` is carried for correlation.
3. **Traces** — apps emit OTLP spans → collector → **Tempo**; Grafana links
   trace → logs on `trace_id`.

### Data pipeline (`ns: datalake`) — bonus fused CDC path
Each oracle answer becomes analytics data: the aggregator writes to **Postgres**;
**Debezium** (in **Kafka Connect**) captures the change → **Kafka** (Strimzi) →
the **Iceberg sink** writes **parquet** to **MinIO** (S3-compatible), catalogued
by the **Iceberg REST catalog**.

### One round, five planes
A single oracle round produces, at once: a **trace** in Tempo
(`aggregator → oracle-node → data-feed-adapter`, with the Alpaca call as a child
span); the round's `oracle_price` and SLI **metrics** in VictoriaMetrics; a
structured **log** (carrying `trace_id`) in VictoriaLogs; eBPF **network flows**
in Hubble; and — after the write — a durable **Iceberg row** on MinIO. When
deviation exceeds 5%, a `PriceDeviationSpike` **alert** fires vmalert →
Alertmanager → webhook and is itself queryable back in VictoriaLogs.

**Figure 2 — Sequence diagram.** How telemetry flows through the system for a
single oracle round: the request path, the **PUSH** plane (OTLP spans/logs/metrics,
all carrying `trace_id`), the **PULL** plane (vmagent scrape → remote_write), the
fused CDC branch, and the operability loop (rule eval → Alertmanager → email, alert
written back to VictoriaLogs) feeding Grafana's single pane of glass.

![Telemetry sequence — one oracle round](../diagrams/architecture-local-sequence.png)

---

## 3. Design rationale

**VictoriaMetrics over Prometheus.** VictoriaMetrics keeps Prometheus's scrape
model, PromQL, and remote-write, at a fraction of the memory/disk footprint —
the migration thesis in one line: keep the interface, shed the cost.

**Push *and* pull, both.** OTLP push suits traces and logs (event streams the app
emits). Pull (`vmagent` scraping `/metrics`) suits metrics — central control of
cardinality, relabeling, and discovery, and exactly what a Prometheus shop
already runs. Supporting both fits existing instrumentation without a rewrite.

**VictoriaLogs & Tempo.** VictoriaLogs pairs naturally with VictoriaMetrics
(same operational model, LogsQL beside PromQL) and is far lighter than ELK.
Tempo is the pragmatic trace store: cheap object-storage backend and
trace-to-logs correlation in Grafana via `trace_id`.

**Cilium / Hubble as a second observability plane.** OTel gives *application*
truth; Hubble's eBPF gives *network* truth — together they answer "is it the app
or the network?" without hand-instrumenting the network. Concretely, the eBPF win
here is **metrics and flows, not traces**: `vmagent` scrapes Hubble's
`hubble_http_requests_total` / `hubble_http_request_duration_seconds` for **L7
HTTP RED per workload with zero app instrumentation**, plus `hubble_drop_total`
(by reason) and flow verdicts. The *Hubble — eBPF Network & L7 Observability*
dashboard makes this actionable: it shows the L7 network policy denial as a **403
at the network layer** and the adapter's injected faults as **503s**, alongside
`POLICY_DENIED` drops — the exact signals OTel alone cannot surface. Distributed
traces remain OTel's job (eBPF here does flow-level correlation, not span
propagation); `exemplars=true` links the Hubble latency histogram back to Tempo.
This is the payoff that justifies Cilium's extra bootstrap complexity (the CNI
paradox in §2); without an actionable network plane, a plain CNI + kube-proxy
would be simpler to operate.

**Dashboards & alerting as code.** Dashboards are provisioned through the
Terraform `grafana` provider (version-controlled, reviewable). `vmalert` reads
rules from VictoriaMetrics and notifies **Alertmanager**; alert state is written
back to VM (survives restarts) and alert events land in VictoriaLogs — actionable
*and* auditable.

**Reliability / repeatability / operability.** Terraform + ArgoCD make the whole
stack reproducible from `task up` and self-healing thereafter; every stateful
store is PersistentVolume-backed (`proof-persistence.sh` kills the VM pod to
prove history survives); `task verify` asserts all five planes end-to-end.

---

## 4. Operability signals

**Health checks.** Every service exposes liveness/readiness probes; ArgoCD
reports sync/health per application; `task verify` asserts all five planes plus
the CDC path; `proof-persistence.sh` proves PV-backed history survives a pod
restart.

**Alert rules** (`vmalert`, groups `minioracle` + `availability`):

| Alert | Expression (summary) | Severity |
|---|---|---|
| `FeedStale` | `max(oracle_feed_staleness_seconds) > 60` | critical |
| `TooFewNodes` | `min(oracle_nodes_responded) < 2` | warning |
| `PriceDeviationSpike` | `max(oracle_round_deviation_pct) > 5` | warning |
| `AdapterErrorRateHigh` | adapter fetch error ratio `> 0.2` over 2m | warning |
| `AppDown` | `up{namespace="minioracle"} == 0` for 2m | critical |
| `OracleMetricsAbsent` | `absent(oracle_feed_staleness_seconds)` for 2m | critical |
| `TargetDown` | `up{namespace=~"minioracle\|observability\|datalake"} == 0` for 5m | warning |
| `PostgresDown` | `pg_up == 0` for 2m | critical |
| `KafkaDown` | `up{job="kafka"} == 0` for 3m | critical |
| `KafkaConnectDown` | `up{job="kafka-connect"} == 0` for 3m | critical |

The **`availability`** group is the floor beneath the domain rules: the domain
rules assume the apps are up and exporting, so `up == 0` (target down) and
`absent(...)` (series vanished) catch the case where they are not — including the
blind spot where a crashed aggregator's metrics disappear and a `max()`/ratio rule
can no longer fire (a no-data result never alerts). The **`datalake`** group
(Postgres, Kafka, Kafka Connect) keys off `up`/`pg_up`, so it is **profile-safe**:
under the `core` profile the datalake tier isn't deployed, those series are absent,
and the rules stay quiet instead of false-firing on an intentionally-absent tier.

**Email notifications (Mailpit).** Alertmanager's `global.smtp_smarthost` points at
**Mailpit** (`axllent/mailpit`, ns `observability`), a local SMTP catcher + web UI
(SMTP `:1025`, UI `:8025`, host `mailpit.mo.test`). The default `notifications`
receiver fans real alerts out to BOTH the webhook-receiver AND an
`email_configs` target (`oncall@minioracle.local`, `send_resolved: true`), so
every firing/resolved alert lands as a browsable message in Mailpit — a realistic,
inspectable notification path with no external mail provider.

**Dead-man's-switch.** The classic failure mode of an alerting stack is that it
goes silent — *nothing* fires precisely because the pipeline that would fire is
itself down. We guard against it with an always-firing `Watchdog` rule
(`expr: vector(1)`, group `meta`) that Alertmanager routes — via a dedicated child
route (`group_wait: 0s`, `repeat_interval: 30s`, `continue: false`, no email) — to
the **`deadmanswitch`** receiver, whose webhook target is the **heartbeat-monitor**
service. heartbeat-monitor is a small FastAPI app in **its own pod** (ns
`observability`, `:9099`), deliberately **independent of vmalert and Alertmanager**:
it records `last_seen` on every `POST /heartbeat` and a background loop trips when
`now - last_seen > DEAD_THRESHOLD` (default **90s**). Because the heartbeat only
flows while the *whole* chain (vmalert → Alertmanager → routing) is healthy, the
absence of heartbeats — not the presence of an alert — is the signal. On trip it
emits a loud structured `DEAD_MANS_SWITCH_TRIPPED` log line, sends a **distinct**
email to Mailpit (`deadmanswitch@minioracle.local` → `oncall@minioracle.local`,
subject "🚨 DEAD MAN'S SWITCH — observability alerting pipeline is DOWN"), and sets
the gauge `deadmanswitch_tripped=1` (alongside `deadmanswitch_seconds_since_heartbeat`),
both scraped into VictoriaMetrics so the switch is visible in Grafana too.

*Demo:* `kubectl delete pod -n observability -l app.kubernetes.io/name=alertmanager`
stops the Watchdog webhooks; after ~90s heartbeat-monitor logs
`DEAD_MANS_SWITCH_TRIPPED`, a distinct email appears in Mailpit, and
`deadmanswitch_tripped` flips to 1. When ArgoCD/kubelet restores Alertmanager the
heartbeats resume, the monitor logs recovery, and the gauge flips back to 0.

**Dashboards** (provisioned as code):
1. **MiniOracle — Oracle SLIs & Alert Signals** — one panel per domain/availability
   alert (FeedStale, TooFewNodes, PriceDeviationSpike, AdapterErrorRateHigh, AppDown)
   with its threshold line drawn in, plus round latency, source live-vs-fallback,
   the dead-man's-switch, and a firing-alerts table. Every alert has a corresponding
   panel — the investigate-here view when one pages.
2. **Platform & Network Health** — Hubble flows/drops, scrape targets up, pod memory.
3. **Hubble — eBPF Network & L7 Observability** — the network plane made actionable:
   L7 HTTP RED per workload (method / status / p50-p95-p99), error ratio, flow
   verdicts, and drops by reason — surfacing the policy `403` and injected `503`s
   at the network layer without app instrumentation.
4. **Gateway Ingress** — request/latency/status by backend + Hubble L7 HTTP.
5. **Kafka Broker** — controller, under-replicated/offline partitions, throughput.
6. **Kafka Connect / CDC** — task status, sink/source rates, consumer lag.
7. **Postgres / CDC Source** — the source side, including replication-slot lag.

**Service logs.** All component stdout is shipped by the OTel log-agent DaemonSet
into VictoriaLogs, queryable in Grafana and correlated to traces by `trace_id`.

**CDC SLI.** **Replication-slot lag** is the primary CDC service-level indicator —
how far the Iceberg sink trails live writes (i.e. how stale the data lake is);
consumer lag and the sink's active-record backlog corroborate it.
