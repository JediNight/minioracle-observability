#!/usr/bin/env python3
"""High-level CONTEXT diagram for the local observability platform.

A deliberately simple, landscape overview that articulates "what is what":
the three telemetry pipelines (push + pull), the stores, the pane of glass,
and the fused CDC path — without the full node-level detail (see
architecture-local.png for that).

Run: uv run --with diagrams python3 docs/diagrams/gen_local_context.py
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.onprem.gitops import ArgoCD
from diagrams.onprem.monitoring import Grafana                 # real product, correct icon
from diagrams.onprem.tracing import Tempo                      # real product (Grafana Tempo)
from diagrams.onprem.queue import Kafka                        # real (Strimzi runs Kafka)
from diagrams.onprem.database import PostgreSQL                # real
from diagrams.onprem.network import Envoy, Internet            # Cilium GW is Envoy-based; Alpaca=external
from diagrams.onprem.client import Users
# VictoriaMetrics-family + OTel Collector + Alertmanager have no correct icon in the
# library — show them as honest Kubernetes workloads (StatefulSet = PV-backed store,
# Deployment = stateless) instead of a misleading rival vendor's logo.
from diagrams.k8s.group import NS
from diagrams.k8s.compute import Deployment, StatefulSet
from diagrams.generic.storage import Storage

graph_attr = {
    "fontsize": "40", "fontname": "Helvetica-Bold", "labelloc": "t",
    "pad": "0.9", "nodesep": "0.9", "ranksep": "1.7",
    "splines": "spline", "bgcolor": "white", "dpi": "170",
}
node_attr = {"fontsize": "24", "fontname": "Helvetica"}
# large, bold, dark edge labels so the words on the arrows are legible
edge_attr = {"fontsize": "30", "fontname": "Helvetica-Bold", "fontcolor": "#111111"}
cattr = {"fontsize": "28", "fontname": "Helvetica-Bold"}

with Diagram(
    "MiniOracle — Local Observability (context)",
    filename="docs/diagrams/architecture-local-context",
    show=False, direction="LR",
    graph_attr=graph_attr, node_attr=node_attr, edge_attr=edge_attr,
    outformat="png",
):
    user = Users("User")

    with Cluster("KIND cluster · Cilium CNI + Hubble · ArgoCD GitOps", graph_attr=cattr):
        gw = Envoy("Cilium\nGateway")
        argocd = ArgoCD("ArgoCD\n(App-of-ApplicationSets)")

        with Cluster("Applications  (MiniOracle)", graph_attr=cattr):
            apps = NS("aggregator ·\noracle-node ×3 ·\ndata-feed-adapter")

        with Cluster("Collection", graph_attr=cattr):
            otel = Deployment("OTel Collector\n(OTLP push)")
            vmagent = Deployment("vmagent\n(Prometheus pull)")

        with Cluster("Storage  (PV-backed)", graph_attr=cattr):
            vm = StatefulSet("VictoriaMetrics\nmetrics")
            vl = StatefulSet("VictoriaLogs\nlogs")
            tempo = Tempo("Tempo\ntraces")

        with Cluster("Visualize & Alert", graph_attr=cattr):
            grafana = Grafana("Grafana")
            alerts = Deployment("vmalert")
            am = StatefulSet("Alertmanager\n→ email")

        with Cluster("Data pipeline  (bonus)", graph_attr=cattr):
            pg = PostgreSQL("Postgres")
            kafka = Kafka("Debezium →\nKafka → Iceberg")
            minio = Storage("MinIO")

        alpaca = Internet("Alpaca API")

        # metrics (pull, orange) + logs/traces (push, green)
        apps >> Edge(label="traces + logs (OTLP)", color="darkgreen", penwidth="3") >> otel
        otel >> Edge(color="darkgreen", penwidth="3") >> vl
        otel >> Edge(color="darkgreen", penwidth="3") >> tempo
        otel >> Edge(color="darkgreen", penwidth="3") >> vm
        vmagent >> Edge(label="scrape /metrics", color="orange", style="dashed", penwidth="3") >> apps
        vmagent >> Edge(label="remote_write", color="orange", penwidth="3") >> vm

        # pane of glass + alerting
        grafana >> Edge(label="query", color="gray", penwidth="3") >> vm
        grafana >> Edge(color="gray", penwidth="3") >> vl
        grafana >> Edge(color="gray", penwidth="3") >> tempo
        alerts >> Edge(color="firebrick", penwidth="3") >> vm
        alerts >> Edge(label="notify", color="firebrick", penwidth="3") >> am

        # oracle round + fused CDC
        apps >> Edge(label="live price", color="blue", penwidth="3") >> alpaca
        apps >> Edge(label="answer", color="purple", penwidth="3") >> pg
        pg >> Edge(label="CDC", color="purple", penwidth="3") >> kafka
        kafka >> Edge(label="parquet", color="purple", penwidth="3") >> minio

        gw >> Edge(color="black", penwidth="3") >> grafana

        # ArgoCD control plane — GitOps-manages every namespace (dashed gray)
        argocd >> Edge(label="GitOps", color="gray", style="dashed", penwidth="2.5") >> apps
        argocd >> Edge(color="gray", style="dashed", penwidth="2.5") >> otel
        argocd >> Edge(color="gray", style="dashed", penwidth="2.5") >> grafana
        argocd >> Edge(color="gray", style="dashed", penwidth="2.5") >> pg

    user >> Edge(label="HTTPS", color="black", penwidth="3") >> gw
