# MiniOracle Observability Platform

A complete, **local-only** observability pipeline (metrics, logs, traces) that
observes a toy **decentralized oracle network** fused with a MinIO-backed
**CDC → Iceberg** analytics pipeline — all on a Cilium-native KIND cluster,
bootstrapped by Terraform + ArgoCD GitOps.

Built as a demonstration for a team migrating off the Grafana stack onto
**VictoriaMetrics**.

> **The headline:** a single oracle round is observable across **five planes** —
> a distributed **trace** (Tempo), business **metrics** (VictoriaMetrics),
> structured **logs** (VictoriaLogs), eBPF **network flows** (Hubble), and a
> durable **Iceberg row** on object storage (MinIO) — and when a price deviates
> too far, an **alert fires** through the whole chain.

---

## Architecture

```
 ┌──────────────────────────────────────────────────────────────────────┐
 │  MiniOracle apps   aggregator ─▶ oracle-node×3 (StatefulSet) ─▶ adapter │  each round emits:
 │                         │                                              │   • OTLP trace  → Tempo
 │                         ▼ writes answer                                │   • /metrics    → vmagent → VM
 │  Data pipeline    postgres ─▶ Debezium ─▶ Kafka ─▶ Iceberg sink ─▶ MinIO│   • JSON log    → DaemonSet → VL
 ├──────────────────────────────────────────────────────────────────────┤   • a durable Iceberg row
 │  Collection      OTel Collector (OTLP push) · log DaemonSet · vmagent  │
 │  Storage         VictoriaMetrics · VictoriaLogs · Tempo   (PV-backed)  │
 │  Visualize/Alert Grafana · vmalert · Alertmanager                      │
 │  Platform        Cilium CNI + Gateway API + L7 mesh + Hubble · ArgoCD  │
 └──────────────────────────────────────────────────────────────────────┘
                          KIND cluster (Cilium-native)
```

Two ingestion paths, on purpose: **OTLP push** (apps → collector) for traces &
logs, and **Prometheus pull** (`vmagent` scraping `/metrics`) for metrics — the
latter is the drop-in replacement for a Prometheus server, the core of the
VictoriaMetrics migration story.

Full design rationale + dataflow diagrams:
[`docs/plans/2026-07-18-minioracle-observability-design.md`](docs/plans/2026-07-18-minioracle-observability-design.md).

## Stack

| Concern | Tool |
|---|---|
| Metrics | VictoriaMetrics (+ `vmagent` pull, `vmalert`) |
| Logs | VictoriaLogs |
| Traces | Grafana Tempo (local filesystem backend) |
| Collection | OpenTelemetry Collector (gateway) + log DaemonSet |
| Dashboards | Grafana (datasources via Helm; **dashboards-as-code via the Terraform `grafana` provider**) |
| Alerting | vmalert → Alertmanager → webhook (→ VictoriaLogs) |
| Networking | Cilium CNI + Gateway API + sidecar-free L7 mesh + Hubble |
| GitOps | KIND + Terraform + ArgoCD (App-of-ApplicationSets) |
| Apps | MiniOracle — 3 Python/FastAPI services (OTel-instrumented) |
| CDC pipeline | Postgres → Debezium → Strimzi Kafka → Iceberg sink → MinIO |

## Prerequisites

- Docker Desktop with **≥ 12 GB** RAM and **≥ 50 GB** disk allocated
- `mise install` (installs kind, kubectl, helm, kustomize, terraform, task, uv)
- `brew install cilium-cli hubble` (not managed by mise)

## Quickstart

```bash
task up          # kind create + build/load images + terraform (Cilium seed → ArgoCD) + GitOps sync
task dashboards  # apply Grafana dashboards-as-code (run once Grafana is Healthy)
task verify      # end-to-end assertion of all five observability planes
task ui          # print the UI endpoints
task down        # tear everything down
```

`task up` handles the **CNI bootstrap paradox** (a CNI-less cluster can't run
ArgoCD until a CNI exists): it seeds Cilium imperatively via Terraform, then
ArgoCD *adopts* it as an early sync-wave and manages everything else.

## Access

| UI | URL | Login |
|---|---|---|
| Grafana | http://localhost:8091 | admin / minioracle-admin |
| ArgoCD | http://localhost:8090 | admin / `task argocd-password` |
| Hubble | `cilium hubble ui` | — |

In Grafana, open the **MiniOracle → Platform & Network Health** dashboard, and
use Explore to pivot: VictoriaMetrics (`oracle_price`), VictoriaLogs
(`nodes_responded`), Tempo (find an `oracle_round` trace → jump to its logs).

## Demo tour (what to show)

1. **One round, five planes.** In Tempo find an `oracle_round` trace — it spans
   `aggregator → oracle-node → data-feed-adapter`. The same round's `oracle_price`
   is in VictoriaMetrics, its log line (with `trace_id`) in VictoriaLogs.
2. **Push *and* pull.** Metrics arrive via `vmagent` scraping `/metrics`
   (Prometheus-compatible), traces/logs via OTLP push — both live.
3. **Alerting.** Price deviation regularly exceeds 5% → `PriceDeviationSpike`
   fires → Alertmanager → webhook → the alert is queryable in VictoriaLogs.
4. **Sidecar-free mesh.** `POST /price` from oracle-node → **403** (L7 rule);
   an unlabeled pod → **dropped at L3** (`hubble observe --verdict DROPPED`).
5. **Two observability planes.** OTel (application truth) + Hubble/eBPF (network
   truth) — answer "is it the app or the network?".
6. **The fused finale.** Each round writes to Postgres → Debezium → Kafka →
   Iceberg sink → **a durable parquet row on MinIO**. One action, observed
   *and* persisted as analytics data.

## Verification & proofs

- `task verify` / `scripts/verify-e2e.sh` — asserts all five planes + the CDC path.
- `scripts/proof-persistence.sh` — kills the VictoriaMetrics pod, proves history
  survives (PersistentVolume works).

## Known limitations / trade-offs

- **Cilium Gateway on KIND has no LoadBalancer address** — UIs are reached via
  NodePort/port-forward (documented; the Gateway still does in-cluster L7).
- **mTLS/SPIRE deferred** — the L7 identity + HTTP policy demonstrates the mesh;
  Cilium mutual-auth (SPIRE) is a documented follow-up.
- **Single-node/ephemeral Kafka** — dev profile; not restart-durable (intentional).
- **CDC connect image** — the upstream image was missing Iceberg S3/Parquet jars;
  a derived image (`gitops/datalake/kafka-connect/Dockerfile`) adds them and is
  built + loaded by `task build-images`.

## Repo layout

```
terraform/          bootstrap (Cilium seed, ArgoCD) + grafana/ (dashboards-as-code)
gitops/             ArgoCD App-of-ApplicationSets — platform, observability, datalake, apps
services/           the 3 MiniOracle Python services
scripts/            verify-e2e.sh, proof-persistence.sh
docs/plans/         design + implementation plan
```
