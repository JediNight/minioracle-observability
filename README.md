# MiniOracle Observability Platform

A fully-local, Cilium-native observability pipeline (metrics, logs, traces) that
observes a toy decentralized oracle network (**MiniOracle**) fused with a
MinIO-backed Debezium/Kafka/Iceberg CDC pipeline.

Built as a demonstration for a team migrating off the Grafana stack onto
**VictoriaMetrics**.

## Stack

| Concern | Tool |
|---|---|
| Metrics | VictoriaMetrics (+ vmagent pull, vmalert) |
| Logs | VictoriaLogs |
| Traces | Grafana Tempo |
| Collection | OpenTelemetry Collector (gateway) + log DaemonSet |
| Dashboards | Grafana |
| Alerting | vmalert + Alertmanager |
| Networking | Cilium CNI + Gateway API + service mesh + Hubble |
| GitOps | KIND + Terraform + ArgoCD |
| Apps | MiniOracle — 3 Python FastAPI services |
| CDC | Strimzi Kafka + Debezium + Iceberg → MinIO |

## Quickstart

```bash
mise install                 # pinned toolchain (see mise.toml)
brew install cilium-cli hubble   # not managed by mise
task up                      # zero → running platform
task status                  # cluster + bootstrap status
task down                    # tear down
```

Docker must be running with **≥ 12 GB** allocated for the full stack (M0–M1
bootstrap alone needs only ~2–3 GB).

## Documentation

- **Design:** [`docs/plans/2026-07-18-minioracle-observability-design.md`](docs/plans/2026-07-18-minioracle-observability-design.md)
- **Implementation plan:** [`docs/plans/2026-07-18-minioracle-observability-implementation.md`](docs/plans/2026-07-18-minioracle-observability-implementation.md)
- **Diagrams:** `docs/diagrams/`

## Status

Bootstrap (M0–M1) under active construction. See the implementation plan for
milestone progress.
