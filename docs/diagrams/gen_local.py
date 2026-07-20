#!/usr/bin/env python3
"""Generate the AS-BUILT local (KIND) architecture diagram for MiniOracle.

Run: uv run --with diagrams python3 docs/diagrams/gen_local.py

Icon substitutions (no native diagrams icon exists for these components):
  - Cilium CNI/Hubble : shown in cluster labels; Cilium Gateway -> Envoy (it is Envoy-based)
  - VictoriaMetrics    : onprem.monitoring.Prometheus (metrics TSDB)
  - vmagent            : onprem.monitoring.PrometheusOperator (Prometheus-family scraper)
  - vmalert            : onprem.monitoring.Nagios (rule/alert engine)
  - Alertmanager       : saas.alerting.Opsgenie (alert routing)
  - VictoriaLogs       : onprem.logging.Loki (log store)
  - Tempo              : onprem.tracing.Tempo (native)
  - OTel Collector     : onprem.logging.Fluentbit (telemetry collector)
  - OTel log agent     : k8s.compute.DaemonSet
  - Kafka Connect      : k8s.compute.Deployment
  - MinIO              : generic.storage.Storage (S3-compatible)
  - Iceberg REST       : k8s.compute.Pod
  - Alpaca API         : onprem.network.Internet (external)
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.onprem.gitops import ArgoCD
from diagrams.onprem.monitoring import Prometheus, PrometheusOperator, Grafana, Nagios
from diagrams.onprem.logging import Loki, Fluentbit
from diagrams.onprem.tracing import Tempo
from diagrams.onprem.queue import Kafka
from diagrams.onprem.database import PostgreSQL
from diagrams.onprem.network import Envoy, Internet
from diagrams.onprem.client import Users
from diagrams.saas.alerting import Opsgenie
from diagrams.k8s.compute import Deployment, StatefulSet, DaemonSet, Pod
from diagrams.generic.storage import Storage

graph_attr = {
    "fontsize": "22",
    "labelloc": "t",
    "pad": "0.6",
    "nodesep": "0.55",
    "ranksep": "0.85",
    "splines": "ortho",
    "bgcolor": "white",
}

with Diagram(
    "MiniOracle Observability - Local (KIND)",
    filename="docs/diagrams/architecture-local",
    show=False,
    direction="LR",
    graph_attr=graph_attr,
    outformat="png",
):
    user = Users("User / Browser")
    alpaca = Internet("Alpaca Crypto API\n(external)")

    with Cluster("KIND cluster - Cilium CNI + Hubble + ArgoCD (GitOps)"):
        argocd = ArgoCD("ArgoCD\n(App-of-ApplicationSets)")
        gw = Envoy("Cilium Gateway\n(ingress, L7)")

        with Cluster("ns: minioracle"):
            aggregator = Deployment("aggregator")
            oracle_nodes = StatefulSet("oracle-node x3\n(StatefulSet)")
            adapter = Deployment("data-feed-adapter")

        with Cluster("ns: observability"):
            otel_gw = Fluentbit("OTel Collector\n(gateway, OTLP)")
            log_agent = DaemonSet("OTel log agent\n(DaemonSet)")
            vmagent = PrometheusOperator("vmagent\n(scrape / pull)")
            vm = Prometheus("VictoriaMetrics")
            vlogs = Loki("VictoriaLogs")
            tempo = Tempo("Tempo\n(traces)")
            vmalert = Nagios("vmalert")
            alertmgr = Opsgenie("Alertmanager")
            grafana = Grafana("Grafana")

        with Cluster("ns: datalake"):
            postgres = PostgreSQL("Postgres")
            connect = Deployment("Kafka Connect\n(Debezium + Iceberg sink)")
            kafka = Kafka("Kafka\n(Strimzi)")
            minio = Storage("MinIO\n(S3-compatible)")
            iceberg = Pod("Iceberg REST\ncatalog")

        # --- application telemetry (OTLP push) ---
        apps = [aggregator, oracle_nodes, adapter]
        for a in apps:
            a >> Edge(label="OTLP", color="darkgreen") >> otel_gw
        log_agent >> Edge(label="OTLP", color="darkgreen") >> otel_gw
        otel_gw >> Edge(color="darkgreen") >> vm
        otel_gw >> Edge(color="darkgreen") >> vlogs
        otel_gw >> Edge(color="darkgreen") >> tempo

        # --- metrics (Prometheus pull) ---
        vmagent >> Edge(label="scrape /metrics", color="orange", style="dashed") >> aggregator
        vmagent >> Edge(color="orange", style="dashed") >> kafka
        vmagent >> Edge(color="orange", style="dashed") >> postgres
        vmagent >> Edge(label="remote_write", color="orange") >> vm

        # --- oracle app round + CDC fused path ---
        aggregator >> Edge(color="black") >> oracle_nodes
        oracle_nodes >> Edge(color="black") >> adapter
        adapter >> Edge(label="fetch price", color="blue") >> alpaca
        aggregator >> Edge(label="write answer", color="purple") >> postgres
        postgres >> Edge(label="CDC (Debezium)", color="purple") >> connect
        connect >> Edge(color="purple") >> kafka
        kafka >> Edge(label="Iceberg sink", color="purple") >> connect
        connect >> Edge(label="parquet rows", color="purple") >> minio
        connect >> Edge(style="dashed", color="gray") >> iceberg

        # --- alerting chain ---
        vmalert >> Edge(label="read rules", color="firebrick", style="dashed") >> vm
        vmalert >> Edge(label="notify", color="firebrick") >> alertmgr

        # --- dashboards ---
        grafana >> Edge(color="gray") >> vm
        grafana >> Edge(color="gray") >> vlogs
        grafana >> Edge(color="gray") >> tempo

        # --- ingress ---
        gw >> Edge(color="black") >> grafana

    user >> Edge(label="HTTPS", color="black") >> gw
