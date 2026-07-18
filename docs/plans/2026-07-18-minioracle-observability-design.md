# MiniOracle Observability Platform — Design

**Date:** 2026-07-18
**Status:** Design approved, pending implementation plan
**Author:** design session (brainstorming)

---

## 1. Context & goal

Build a complete, **local-only** observability pipeline that ingests and stores
**metrics, logs, and traces** from running applications. The stack must be
reliable, repeatable, and operable — provisioned from zero with a single
command and self-healing thereafter.

This is a demonstration for an audience **migrating off the Grafana stack onto
VictoriaMetrics**, so VictoriaMetrics (and VictoriaLogs) sit at the centre of
the design. It fuses two projects: a new **MiniOracle** toy decentralized
oracle network (the telemetry source) layered on top of a ported-to-local
**CDC data pipeline** (Debezium → Kafka → Iceberg → MinIO), all running on a
**Cilium-native** KIND cluster bootstrapped through Terraform + ArgoCD GitOps.

### Requirements mapping

| Assignment requirement | How this design satisfies it |
|---|---|
| Define architecture, tools, signals | §3–§9 |
| Local Kubernetes | KIND, single command (`task up`) |
| Persist data via PersistentVolumes | `local-path-provisioner`, PVs for every stateful store (§7) |
| Receive telemetry via OTLP | OTel Collector gateway, OTLP gRPC/HTTP (§5) |
| Metrics scraping (Prometheus pull) | `vmagent` service-discovers and scrapes `/metrics` (§5) |
| Three logical pipelines | Metrics, logs, traces — each independently routed (§5) |
| Dataflow diagrams (context + sequence) | §11 |
| Operability signals (health, alerting, dashboards, logs) | §9 |
| Bonus: PoC with sample apps | MiniOracle, 3 FastAPI services (§6) |

---

## 2. Design decisions log

| # | Decision | Choice | Rationale |
|---|---|---|---|
| D1 | Metrics backend | **VictoriaMetrics** | Given (migration target); large RAM/disk reduction vs Prometheus (VM's *published benchmarks* claim ~7–10×; verify for our load), horizontal scale without Thanos, MetricsQL ⊇ PromQL |
| D2 | Logs backend | **VictoriaLogs** | Mature; same-vendor migration story; native Grafana datasource |
| D3 | Traces backend | **Grafana Tempo** | VictoriaTraces still early; Tempo is proven; local filesystem backend (no S3/MinIO needed for traces) |
| D4 | Visualization | **Grafana** | One pane of glass across VM + VL + Tempo + Hubble |
| D5 | Collector topology | **Single OTel gateway** (OTLP push) + **slim DaemonSet** (stdout logs) + **vmagent** (pull) | Two-tier agent→gateway complexity unjustified at demo scale; DaemonSet added only for platform stdout logs |
| D6 | Prometheus pull | **vmagent** | Drop-in Prometheus replacement — the core migration demonstration |
| D7 | Alerting | **vmalert + Alertmanager** | Authentic "your rules & Alertmanager carry over" story |
| D8 | Sample app | **MiniOracle** — 3 Python FastAPI services | Web3/Chainlink OCR analogue; domain-meaningful SLIs; distributed traces |
| D9 | CNI & mesh | **Cilium** CNI + Gateway API + service mesh + **Hubble** | eBPF network-observability plane complements OTel app plane; sidecar-free mesh |
| D10 | Repo & storage | **New repo**, fully local, **MinIO** for Iceberg | "Runs entirely on local machine" with zero AWS/SSO dependency |

---

## 3. Architecture overview

Four layers, deployed bottom-up by ArgoCD sync-waves:

```
┌──────────────────────────────────────────────────────────────────┐
│ Layer 4  MiniOracle apps    aggregator · oracle-node×N · adapter   │
├──────────────────────────────────────────────────────────────────┤
│ Layer 3  Data pipeline      postgres → Debezium → Kafka → Iceberg  │
│                             sink → MinIO   (ported from data-lake) │
├──────────────────────────────────────────────────────────────────┤
│ Layer 2  Observability      OTel Collector (gateway) · log agent   │
│                             DaemonSet · vmagent · VictoriaMetrics · │
│                             VictoriaLogs · Tempo · vmalert ·        │
│                             Alertmanager · Grafana                 │
├──────────────────────────────────────────────────────────────────┤
│ Layer 1  Platform           Cilium CNI + Gateway API + Hubble ·    │
│                             ArgoCD · local-path-provisioner        │
└──────────────────────────────────────────────────────────────────┘
                         KIND cluster (Cilium-native)
```

- **Layer 1** is seeded imperatively (the CNI bootstrap paradox, §10), then
  adopted by ArgoCD.
- **Layers 2–4** are pure GitOps: committed Kustomize/Helm manifests that
  ArgoCD discovers and reconciles with auto-prune + self-heal.

---

## 4. Component inventory

| Component | Role | Namespace | Persistent? |
|---|---|---|---|
| Cilium | eBPF CNI, kube-proxy replacement, service mesh | `kube-system` | no |
| Hubble (Relay + UI) | Network flow observability | `kube-system` | no |
| Cilium Gateway API | L7 ingress for UIs | `kube-system` | no |
| ArgoCD | GitOps reconciler | `argocd` | no |
| local-path-provisioner | Default StorageClass (`local-path`) | `local-path-storage` | — |
| OTel Collector (gateway) | OTLP front door, all 3 signals | `observability` | no |
| OTel log agent (DaemonSet) | Tail pod stdout → gateway | `observability` | no |
| vmagent | Prometheus pull → remote-write to VM | `observability` | (WAL buffer) |
| VictoriaMetrics | Metrics TSDB | `observability` | **yes** |
| VictoriaLogs | Log store | `observability` | **yes** |
| Tempo | Trace store (local filesystem) | `observability` | **yes** |
| vmalert | Rule evaluation against VM | `observability` | no |
| Alertmanager | Alert routing / dedup | `observability` | **yes** |
| Grafana | Dashboards & explore | `observability` | **yes** |
| MinIO | S3-compatible object store (Iceberg) | `minio` | **yes** |
| Iceberg REST catalog | Table catalog (replaces AWS Glue) | `minio` | **yes** |
| Strimzi operator | Manages Kafka & Connect | `strimzi` | no |
| Kafka (Strimzi) | CDC event bus | `strimzi` | dev: ephemeral |
| sample-postgres | CDC source (WAL, logical) | `data` | **yes** |
| Debezium source connector | Postgres WAL → Kafka | `strimzi` | — |
| Iceberg sink connector | Kafka → Iceberg on MinIO | `strimzi` | — |
| aggregator | Oracle round leader | `minioracle` | no |
| oracle-node ×N | Independent oracle nodes (**StatefulSet + headless Service** so the aggregator can address each pod by ordinal DNS) | `minioracle` | no |
| data-feed-adapter | Simulated external price API | `minioracle` | no |

---

## 5. The telemetry pipelines

The OTel Collector gateway is the single OTLP front door (gRPC `4317` /
HTTP `4318`). Per-signal only the *exporters* differ.

### Pipeline 1 — Metrics (dual-path, both required)

- **Push:** apps emit OTLP metrics → gateway (`otlp` receiver → `batch` →
  `prometheusremotewrite` exporter) → **VictoriaMetrics**. Carries app/business
  metrics the app computes (oracle price, deviation).
- **Pull:** apps expose `/metrics`; **vmagent** service-discovers pods via
  Kubernetes SD, scrapes them, and `remote_write`s to **VictoriaMetrics**.
  Carries runtime/infra metrics (process CPU, GC, HTTP histograms) plus Cilium
  Hubble, Kafka, and VM self-metrics.

One backend, two ingestion styles — the push/pull duality the prompt names.

### Pipeline 2 — Logs

- **App logs:** apps emit structured JSON logs via OTLP → gateway →
  **VictoriaLogs** (OTLP endpoint). `trace_id` injected for correlation.
- **Platform stdout logs:** a slim OTel Collector **DaemonSet** (`filelog`
  receiver over `/var/log/pods`) tails every pod's stdout (Kafka, Cilium,
  MinIO, ArgoCD, …) → gateway → **VictoriaLogs**.

### Pipeline 3 — Traces

- Apps emit OTLP spans → gateway (`otlp` receiver → `batch` → `otlp` exporter)
  → **Tempo** → Grafana (Tempo datasource, trace-to-logs correlation on
  `trace_id`).

### Two observability planes

- **Application plane (OTel):** spans, business metrics, structured logs.
- **Network plane (Hubble/eBPF):** L3/L4/L7 flows, DNS, drops, service maps —
  no app code, seen at the kernel. Hubble metrics are scraped by vmagent into
  VictoriaMetrics; flow logs can be shipped to VictoriaLogs.

Together they answer the incident-ending question: *is it the app or the
network?*

---

## 6. MiniOracle — the sample apps

A toy decentralized price-feed oracle network, mirroring Chainlink's OCR
(Off-Chain Reporting) shape. Three Python FastAPI services, OTel
auto-instrumented.

```
                  ┌─────────────────┐
   (round tick)   │   aggregator    │  computes median, publishes answer,
        ───────►  │  (OCR leader)   │  tracks round state / deviation / staleness
                  └────────┬─────────┘
                   fan-out │ request observations (HTTP)
              ┌────────────┼────────────┐
        ┌─────▼─────┐ ┌────▼──────┐ ┌───▼───────┐
        │oracle-node│ │oracle-node│ │oracle-node│  StatefulSet + headless svc;
        │    -0     │ │    -1     │ │    -2     │  aggregator calls each by
        └─────┬─────┘ └────┬──────┘ └───┬───────┘  ordinal DNS (NOT a ClusterIP —
                                                    that would hit one random pod)
              └────────────┼────────────┘
                   fetch   │ price (HTTP)
                  ┌────────▼─────────┐
                  │ data-feed-adapter│  simulated market API,
                  │ jitter+latency+  │  injects realistic faults
                  │ random faults    │
                  └──────────────────┘
```

**Telemetry produced (domain-meaningful SLIs):**

- **Metrics:** `oracle_price`, `oracle_round_deviation_pct`,
  `oracle_round_duration_seconds`, `oracle_nodes_responded`,
  `oracle_feed_staleness_seconds`, `adapter_fetch_errors_total`,
  `adapter_fetch_latency_seconds`
- **Logs:** round started/completed, observation submitted, adapter fetch
  failed, deviation-threshold breached, insufficient responses
- **Traces:** one round = one trace. Root span (aggregator round) → child spans
  per oracle-node → grandchild span per adapter fetch. Slow/failing fetches show
  in the Tempo waterfall.

**The fused data path (finale):** the aggregator writes each published answer
into `sample-postgres`. Debezium captures the WAL → Kafka → Iceberg sink →
MinIO. So a single oracle round produces a **trace, metrics, logs, and a
durable analytics row** — one action observed across every plane.

---

## 7. Persistence

`local-path-provisioner` is the default StorageClass; every stateful store gets
a hostPath-backed PV on the KIND node.

| PVC | Backs | Proof in demo |
|---|---|---|
| `vm-storage` | VictoriaMetrics TSDB | kill VM pod → history survives |
| `vl-storage` | VictoriaLogs | logs survive restart |
| `tempo-storage` | Tempo trace blocks | traces survive restart |
| `am-storage` | Alertmanager silences/state | — |
| `grafana-storage` | Grafana state | dashboards also provisioned from Git |
| `minio-storage` | MinIO object data (Iceberg) | analytics data durable |
| `catalog-storage` | Iceberg REST catalog metadata | — |
| `postgres-data` | CDC source DB | — |

Kafka uses ephemeral storage in dev (single broker, RF=1) — acceptable, matches
the source project's dev profile.

---

## 8. Networking — Cilium

- **CNI:** Cilium eBPF dataplane with `kubeProxyReplacement`, replacing kindnet
  + iptables kube-proxy. Chosen at cluster birth (`disableDefaultCNI: true`,
  `kubeProxyMode: none`).
- **Gateway API:** Cilium's native Gateway API implementation routes the UIs
  (Grafana, Hubble UI, ArgoCD) via `HTTPRoute`s — no separate ingress
  controller. Note: on bare KIND a Gateway's `LoadBalancer` Service has no
  address, so host access is via `kubectl port-forward` (`task ui`) by default;
  Cilium **L2 announcements** can provide a real LoadBalancer IP as a bonus.
- **Service mesh:** sidecar-free (eBPF) L7 traffic management + mTLS. No Envoy
  sidecars → far lighter than Istio on a laptop cluster. **Demonstrated
  concretely** by an L7 `CiliumNetworkPolicy` + mutual auth between the oracle
  services (impl plan Task 7.6) — not just claimed.
- **Hubble:** the observability layer of Cilium (Relay + UI + metrics).

---

## 9. Operability signals

- **Health checks:** every service exposes `/healthz` (liveness) + `/readyz`
  (readiness); the OTel Collector uses its `health_check` extension; Cilium
  provides `cilium status`.
- **Alerting:** `vmalert` evaluates MetricsQL rules against VictoriaMetrics →
  fires to **Alertmanager** → webhook receiver (watchable). Domain rules:
  - `FeedStale` — no completed round in > 60s
  - `TooFewNodes` — responding nodes < quorum
  - `PriceDeviationSpike` — round deviation over threshold
  - `AdapterErrorRateHigh` — adapter 5xx rate elevated
- **Dashboards** (Grafana, provisioned from Git):
  1. **MiniOracle domain** — price, deviation, round latency, node
     participation, staleness
  2. **Platform health** — collector throughput, vmagent scrape success,
     backend ingestion rates, Kafka lag
  3. **Network (Hubble)** — service map, L7 rates, drops, DNS
- **Service logs:** structured JSON from every component in VictoriaLogs, queryable
  in Grafana, correlated to traces by `trace_id`.

**Meta-monitoring:** the collector, vmagent, and VM expose their *own*
`/metrics`; the platform monitors itself (e.g. `otelcol_exporter_send_failed_spans`).

---

## 10. Bootstrap sequence & the CNI paradox

**The paradox:** with `disableDefaultCNI: true`, nodes come up `NotReady` and
all pods stay `Pending` until a CNI exists. ArgoCD is itself pods — it cannot
install the CNI it depends on. So Cilium's *first* install must be imperative.

**Bootstrap-then-adopt:**

1. `kind create cluster --config kind-config.yaml` (no CNI, no kube-proxy)
2. `terraform apply` → `helm_release`: **Cilium** (seed) → wait `Ready` →
   **ArgoCD** → **local-path-provisioner**
3. `kubectl wait` Cilium + ArgoCD healthy
4. build + `kind load`: `aggregator`, `oracle-node`, `data-feed-adapter` images
5. `kubectl apply root-appset.yaml` — ArgoCD takes over
6. `kubectl wait applications --all`

All of this is wrapped in **`task up`** (Taskfile orchestration, the proven
pattern from the source project — adapted so the KIND cluster is created by a
raw `kind` step because the `tehcyx/kind` Terraform provider cannot disable the
default CNI).

### ArgoCD sync-waves

| Wave | Component | Why here |
|---|---|---|
| **-10** | Cilium (ArgoCD *adopts* the seed) | CNI must precede everything |
| **-5** | Gateway API CRDs, Hubble, cert-manager | network + TLS primitives |
| **0** | local-path storage, MinIO, Iceberg REST catalog | storage before consumers |
| **1** | Observability stack (VM, VL, Tempo, OTel, vmagent, vmalert, AM, Grafana) | collectors before emitters |
| **2** | Strimzi operator | CRDs before Kafka |
| **3** | Kafka, sample-postgres, Debezium + Iceberg sinks | pipeline |
| **4** | MiniOracle apps | emit telemetry last |

Waves guarantee that by the time an app that *emits* telemetry syncs, the
collector that *receives* it already exists.

---

## 11. Dataflow diagrams

### 11.1 Context diagram

```mermaid
flowchart LR
  subgraph minioracle["ns: minioracle"]
    ADP[data-feed-adapter]
    ND["oracle-node xN"]
    AGG[aggregator]
    AGG -->|HTTP| ND
    ND -->|HTTP| ADP
  end
  subgraph data["ns: data / strimzi / minio"]
    PG[(sample-postgres)]
    DBZ[Debezium]
    KAFKA[Kafka/Strimzi]
    SINK[Iceberg sink]
    MINIO[(MinIO)]
    PG --> DBZ --> KAFKA --> SINK --> MINIO
  end
  subgraph obs["ns: observability"]
    OTEL["OTel Collector gateway<br/>OTLP 4317/4318"]
    LOGDS["log agent DaemonSet<br/>filelog"]
    VMA[vmagent]
    VM[(VictoriaMetrics)]
    VL[(VictoriaLogs)]
    TMP[(Tempo)]
    VMAL[vmalert] --> AM[Alertmanager] --> WH[webhook receiver]
    GRAF[Grafana]
  end
  HUBBLE[Hubble/eBPF]

  AGG -->|OTLP m/l/t| OTEL
  ND  -->|OTLP m/l/t| OTEL
  ADP -->|OTLP m/l/t| OTEL
  AGG -->|write answer| PG
  LOGDS -->|stdout logs| OTEL
  VMA -->|scrape /metrics| minioracle
  VMA -->|scrape| HUBBLE
  OTEL -->|remote_write| VM
  OTEL -->|OTLP| VL
  OTEL -->|OTLP| TMP
  VMA -->|remote_write| VM
  VMAL -->|MetricsQL| VM
  GRAF --> VM
  GRAF --> VL
  GRAF --> TMP
```

### 11.2 Sequence diagram — one oracle round

```mermaid
sequenceDiagram
  participant AGG as aggregator
  participant ND as oracle-node
  participant ADP as data-feed-adapter
  participant OTEL as OTel Collector
  participant VM as VictoriaMetrics
  participant PG as postgres
  Note over AGG: round ticker fires (root span)
  AGG->>ND: GET /observe (trace ctx propagated)
  ND->>ADP: GET /price (child span)
  ADP-->>ND: price (±jitter, maybe 5xx)
  ND-->>AGG: observation
  Note over AGG: median, deviation, staleness reset
  AGG->>OTEL: OTLP spans + metrics + logs
  OTEL->>VM: remote_write metrics
  AGG->>PG: INSERT published answer (→ Debezium → Kafka → Iceberg → MinIO)
  AGG-->>AGG: publish "on-chain" answer
```

### 11.3 Bootstrap & sync-wave order

```mermaid
flowchart TB
  K[kind create cluster<br/>no CNI] --> C[helm: Cilium seed]
  C --> A[helm: ArgoCD + provisioner]
  A --> R[apply root-appset]
  R --> W10["wave -10: Cilium adopt"]
  W10 --> W5["wave -5: Gateway API, Hubble, cert-manager"]
  W5 --> W0["wave 0: storage, MinIO, Iceberg catalog"]
  W0 --> W1["wave 1: observability stack"]
  W1 --> W2["wave 2: Strimzi operator"]
  W2 --> W3["wave 3: Kafka, postgres, CDC connectors"]
  W3 --> W4["wave 4: MiniOracle apps"]
```

---

## 12. Repository layout

```
minioracle-observability/
├── Taskfile.yml                  # task up / down / reset / verify
├── kind-config.yaml              # disableDefaultCNI, kubeProxyMode:none, port maps, mounts
├── terraform/                    # cilium + argocd + provisioner (helm_release)
│   └── main.tf  cilium.tf  argocd.tf  outputs.tf
├── gitops/
│   ├── root-appset.yaml          # app-of-applicationsets (recurse */applicationset.yaml)
│   ├── platform/
│   │   ├── cilium/  gateway-api/  hubble/  cert-manager/
│   ├── observability/
│   │   ├── victoria-metrics/  victoria-logs/  tempo/
│   │   ├── otel-collector/  otel-log-agent/  vmagent/
│   │   ├── vmalert/  alertmanager/  grafana/
│   ├── storage/
│   │   ├── minio/  iceberg-rest-catalog/
│   ├── pipeline/
│   │   ├── strimzi-operator/  strimzi/  sample-postgres/
│   └── apps/
│       ├── aggregator/  oracle-node/  data-feed-adapter/
├── services/                     # Python source + Dockerfiles
│   ├── aggregator/  oracle-node/  data-feed-adapter/
├── dashboards/                   # Grafana JSON (provisioned)
└── docs/
    ├── plans/  diagrams/
```

Each `gitops/**/` component follows the **base + overlays/localdev** Kustomize
convention (mirrors the source project). ArgoCD reads a local path mount
(`file:///mnt/...`) at git `HEAD` — changes must be committed to sync.

---

## 13. CDC porting notes (AWS → local)

The source project's "local" CDC stack secretly wrote to real AWS S3 + Glue.
Porting to fully-local requires two swaps:

1. **Object store:** AWS S3 → **MinIO** (S3-compatible). Iceberg sink
   `s3.endpoint` points at the in-cluster MinIO service; path-style access.
2. **Catalog:** AWS Glue catalog → **Iceberg REST catalog** (e.g.
   `tabulario/iceberg-rest` or Nessie), backed by a PV.
3. **Schema registry:** AWS Glue Schema Registry + Avro → **JSON converters**
   (schemaless) to avoid running a registry. Simplifies the local port; Debezium
   still unwraps the envelope with `ExtractNewRecordState`.

---

## 14. Verification plan

- `cilium status && hubble observe` — network plane healthy
- `task verify`:
  - trigger an oracle round → assert a 3-hop distributed trace lands in Tempo
  - assert `oracle_price` present in VictoriaMetrics
  - assert a round log present in VictoriaLogs, correlated by `trace_id`
  - assert the published answer appears as an Iceberg row on MinIO
- **Persistence:** delete the VM pod → query historical metrics → history intact
- **Alerting:** enable adapter fault injection → `FeedStale` / `AdapterErrorRateHigh`
  fire through vmalert → Alertmanager → webhook

---

## 15. Out of scope (YAGNI)

- No multi-node HA, no clustered VictoriaMetrics (single-node VM is right for local)
- No tail-based sampling / load-balancing exporter (single gateway replica sees
  every span — trace completeness is free at this scale)
- No real cloud storage, no AWS anything
- No Avro/Schema Registry locally (JSON converters instead)
- No VictoriaTraces (Tempo chosen for maturity)
- Kafka persistence (dev ephemeral is acceptable)

---

## 16. Trade-offs acknowledged

- **Single OTel gateway** = a single point for OTLP push. Acceptable locally;
  the DaemonSet handles logs independently, and vmagent buffers pull metrics.
- **Cilium CNI swap** forces raw `kind create` (the Terraform kind provider
  can't disable the default CNI) — a one-time bootstrap cost paid regardless.
- **Resource pressure:** observability + Cilium + CDC on a laptop KIND cluster
  is heavy. Mitigation: bump the KIND node / Docker memory (≥ 8 GB), trim
  replicas, ephemeral Kafka.
```
