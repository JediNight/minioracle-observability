#!/usr/bin/env python3
"""Generate the AS-BUILT local (KIND) architecture diagram for MiniOracle.

Run: uv run --with diagrams python3 docs/diagrams/gen_local.py

Legibility choices: high DPI + large fonts so it stays crisp when embedded; the
observability namespace is sub-grouped into Collection -> Storage -> Visualize/Alert
so the pipeline reads left-to-right; a colour legend maps each edge type.

Icon substitutions (no native diagrams icon for these components):
  VictoriaMetrics->Prometheus, vmagent->PrometheusOperator, vmalert->Nagios,
  Alertmanager->Opsgenie, VictoriaLogs->Loki, Tempo->native, OTel Collector->Fluentbit,
  OTel log agent->DaemonSet, Kafka Connect->Deployment, MinIO->generic Storage,
  Iceberg REST->Pod, Cilium Gateway->Envoy (Envoy-based), Alpaca->Internet.
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.onprem.gitops import ArgoCD
from diagrams.onprem.monitoring import Grafana          # real product, correct icon
from diagrams.onprem.tracing import Tempo               # real product (Grafana Tempo)
from diagrams.onprem.queue import Kafka
from diagrams.onprem.database import PostgreSQL
from diagrams.onprem.network import Envoy, Internet
from diagrams.onprem.client import Users
# VictoriaMetrics-family + OTel Collector + Alertmanager have no correct library icon —
# render them as honest Kubernetes workloads (StatefulSet = PV-backed, Deployment = stateless).
from diagrams.k8s.compute import Deployment, StatefulSet, DaemonSet, Pod
from diagrams.generic.storage import Storage

graph_attr = {
    "fontsize": "34",
    "fontname": "Helvetica-Bold",
    "labelloc": "t",
    "pad": "0.8",
    "nodesep": "0.8",
    "ranksep": "1.45",
    "splines": "spline",
    "bgcolor": "white",
    "dpi": "220",          # higher DPI so node labels stay crisp when scaled to fit
}
node_attr = {"fontsize": "26", "fontname": "Helvetica-Bold"}
edge_attr = {"fontsize": "26", "fontname": "Helvetica-Bold", "fontcolor": "#0b0b0b"}
cluster_attr = {"fontsize": "32", "fontname": "Helvetica-Bold"}
# diagrams.Edge injects its own fontsize=13 per-edge, overriding edge_attr above — so
# raise the class default once here to make every edge label legible.
Edge._default_edge_attrs = {"fontcolor": "#0b0b0b", "fontname": "Helvetica-Bold", "fontsize": "28"}

with Diagram(
    "MiniOracle Observability — Local (KIND)",
    filename="docs/diagrams/architecture-local",
    show=False,
    direction="LR",
    graph_attr=graph_attr,
    node_attr=node_attr,
    edge_attr=edge_attr,
    outformat="png",
):
    user = Users("User / Browser")
    alpaca = Internet("Alpaca Crypto API\n(external market data)")

    with Cluster("KIND cluster  —  Cilium CNI + Hubble  ·  ArgoCD GitOps", graph_attr=cluster_attr):
        gw = Envoy("Cilium Gateway\n(L7 ingress)")

        # ---------- applications ----------
        with Cluster("ns: minioracle  (the workload / telemetry source)", graph_attr=cluster_attr):
            aggregator = Deployment("aggregator\n(OCR leader)")
            oracle_nodes = StatefulSet("oracle-node ×3\n(StatefulSet)")
            adapter = Deployment("data-feed-adapter")

        # ---------- observability, sub-grouped by stage ----------
        with Cluster("ns: observability", graph_attr=cluster_attr):
            with Cluster("1 · Collection", graph_attr=cluster_attr):
                otel_gw = Deployment("OTel Collector\n(gateway · OTLP)")
                log_agent = DaemonSet("OTel log agent\n(DaemonSet)")
                vmagent = Deployment("vmagent\n(scrape · pull)")
            with Cluster("2 · Storage (PV-backed)", graph_attr=cluster_attr):
                vm = StatefulSet("VictoriaMetrics\n(metrics)")
                vlogs = StatefulSet("VictoriaLogs\n(logs)")
                tempo = Tempo("Tempo\n(traces)")
            with Cluster("3 · Visualize & Alert", graph_attr=cluster_attr):
                grafana = Grafana("Grafana")
                vmalert = Deployment("vmalert")
                alertmgr = StatefulSet("Alertmanager\n→ email")

        # ---------- data pipeline ----------
        with Cluster("ns: datalake  (fused CDC → analytics)", graph_attr=cluster_attr):
            postgres = PostgreSQL("Postgres")
            connect = Deployment("Kafka Connect\n(Debezium + Iceberg sink)")
            kafka = Kafka("Kafka (Strimzi)")
            minio = Storage("MinIO\n(S3-compatible)")
            iceberg = Pod("Iceberg REST\ncatalog")

        # ===== edges =====
        # OTLP push (green)
        for a in (aggregator, oracle_nodes, adapter):
            a >> Edge(label="OTLP", color="darkgreen", penwidth="2") >> otel_gw
        log_agent >> Edge(label="stdout logs", color="darkgreen", penwidth="2") >> otel_gw
        otel_gw >> Edge(color="darkgreen", penwidth="2") >> vm
        otel_gw >> Edge(color="darkgreen", penwidth="2") >> vlogs
        otel_gw >> Edge(color="darkgreen", penwidth="2") >> tempo

        # Prometheus pull (orange)
        vmagent >> Edge(label="scrape /metrics", color="orange", style="dashed", penwidth="2") >> aggregator
        vmagent >> Edge(color="orange", style="dashed", penwidth="2") >> kafka
        vmagent >> Edge(color="orange", style="dashed", penwidth="2") >> postgres
        vmagent >> Edge(label="remote_write", color="orange", penwidth="2") >> vm

        # oracle round + external fetch (blue) / app calls (black)
        aggregator >> Edge(color="black", penwidth="2") >> oracle_nodes
        oracle_nodes >> Edge(color="black", penwidth="2") >> adapter
        adapter >> Edge(label="fetch price", color="blue", penwidth="2") >> alpaca

        # fused CDC path (purple)
        aggregator >> Edge(label="write answer", color="purple", penwidth="2") >> postgres
        postgres >> Edge(label="CDC (Debezium)", color="purple", penwidth="2") >> connect
        connect >> Edge(color="purple", penwidth="2") >> kafka
        kafka >> Edge(label="Iceberg sink", color="purple", penwidth="2") >> connect
        connect >> Edge(label="parquet", color="purple", penwidth="2") >> minio
        connect >> Edge(style="dashed", color="gray") >> iceberg

        # alerting (firebrick)
        vmalert >> Edge(label="read rules", color="firebrick", style="dashed", penwidth="2") >> vm
        vmalert >> Edge(label="notify", color="firebrick", penwidth="2") >> alertmgr

        # dashboards (gray)
        grafana >> Edge(color="gray", penwidth="2") >> vm
        grafana >> Edge(color="gray", penwidth="2") >> vlogs
        grafana >> Edge(color="gray", penwidth="2") >> tempo
        gw >> Edge(color="black", penwidth="2") >> grafana

        # ---------- legend (maps edge colours) ----------
        with Cluster("Legend — data flows", graph_attr=cluster_attr):
            l1 = Deployment("apps")
            l2 = Deployment("collector")
            l3 = StatefulSet("stores")
            l4 = PostgreSQL("CDC")
            l1 >> Edge(label="OTLP push", color="darkgreen", penwidth="2") >> l2
            l2 >> Edge(label="scrape / pull", color="orange", style="dashed", penwidth="2") >> l3
            l3 >> Edge(label="alerting", color="firebrick", penwidth="2") >> l4
            l3 >> Edge(label="dashboards", color="gray", penwidth="2") >> l1
            l4 >> Edge(label="CDC → MinIO", color="purple", penwidth="2") >> l2

    user >> Edge(label="HTTPS", color="black", penwidth="2") >> gw
    adapter >> Edge(color="blue", penwidth="2") >> alpaca
