#!/usr/bin/env python3
"""Generate the PRODUCTION (AWS) architecture diagram for MiniOracle.

Run: uv run --with diagrams python3 docs/diagrams/gen_production.py

Icon substitutions (no native diagrams icon exists for these components):
  - VictoriaMetrics cluster : vminsert -> PrometheusOperator, vmstorage -> Prometheus,
                              vmselect -> Thanos (Prometheus-family metrics stack)
  - VictoriaLogs            : onprem.logging.Loki (log store)
  - Tempo                   : onprem.tracing.Tempo (native)
  - OTel Collector          : agent -> k8s.DaemonSet, gateway -> k8s.Deployment
  - vmalert                 : onprem.monitoring.Nagios ; Alertmanager -> saas.alerting.Opsgenie
  - Cilium Gateway          : onprem.network.Envoy (Envoy-based)
  - MSK Connect (Debezium / Iceberg sink) : aws.analytics.ManagedStreamingForKafka (same family, labelled)
  - Premium market data feed : onprem.network.Internet (external)
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.aws.compute import EKS
from diagrams.aws.network import ELB, Route53
from diagrams.aws.database import Aurora
from diagrams.aws.storage import S3, EBS
from diagrams.aws.analytics import GlueDataCatalog, ManagedStreamingForKafka
from diagrams.aws.security import SecretsManager
from diagrams.onprem.monitoring import Prometheus, PrometheusOperator, Grafana, Nagios, Thanos
from diagrams.onprem.logging import Loki
from diagrams.onprem.tracing import Tempo
from diagrams.onprem.network import Envoy, Internet
from diagrams.onprem.client import Users
from diagrams.saas.alerting import Opsgenie
from diagrams.k8s.compute import Deployment, StatefulSet, DaemonSet

graph_attr = {
    "fontsize": "22",
    "dpi": "200",
    "labelloc": "t",
    "pad": "0.6",
    "nodesep": "0.5",
    "ranksep": "0.9",
    "splines": "spline",
    "bgcolor": "white",
}

with Diagram(
    "MiniOracle Observability - Production (AWS)",
    filename="docs/diagrams/architecture-production",
    show=False,
    direction="LR",
    graph_attr=graph_attr,
    outformat="png",
):
    user = Users("User / Browser")
    feed = Internet("Premium market data\n(Alpaca / Coinbase / ...)")
    dns = Route53("Route 53")

    with Cluster("AWS account"):
        secrets = SecretsManager("Secrets Manager\n(feed creds, DB, etc.)")

        with Cluster("Object storage + catalog"):
            s3_lake = S3("S3 - data lake\n(Iceberg)")
            s3_obs = S3("S3 - Tempo blocks\n+ VM long-term / backups")
            glue = GlueDataCatalog("Glue Data Catalog")

        with Cluster("VPC (multi-AZ: us-east-1a / 1b / 1c)"):
            alb = ELB("ALB\n(-> Cilium Gateway)")

            with Cluster("EKS - Cilium CNI + Hubble (HPA / PDB, multi-AZ)"):
                gw = Envoy("Cilium Gateway\n(L7)")

                with Cluster("MiniOracle apps (HPA)"):
                    aggregator = Deployment("aggregator\n(Deployment + HPA)")
                    oracle_nodes = StatefulSet("oracle-node\n(StatefulSet + HPA)")
                    adapter = Deployment("data-feed-adapter\n(Deployment + HPA)")

                with Cluster("Collection (two tiers)"):
                    otel_agent = DaemonSet("OTel agent\n(DaemonSet)")
                    otel_gw = Deployment("OTel gateway\n(autoscaled Deployment)")
                    vmagent = PrometheusOperator("vmagent\n(scrape / pull)")

                with Cluster("VictoriaMetrics cluster"):
                    vminsert = PrometheusOperator("vminsert")
                    vmstorage = Prometheus("vmstorage\n(EBS gp3, replicated)")
                    vmselect = Thanos("vmselect")

                with Cluster("Logs / Traces / Viz / Alerting (HA)"):
                    vlogs = Loki("VictoriaLogs\n(cluster)")
                    tempo = Tempo("Tempo\n(S3 backend)")
                    grafana = Grafana("Grafana\n(HA x2+)")
                    vmalert = Nagios("vmalert (HA)")
                    alertmgr = Opsgenie("Alertmanager\n(HA cluster)")

            with Cluster("Managed data tier"):
                aurora = Aurora("Aurora PostgreSQL\n(Multi-AZ)")
                msk_src = ManagedStreamingForKafka("MSK Connect\n(Debezium source)")
                msk = ManagedStreamingForKafka("Amazon MSK\n(Kafka)")
                msk_sink = ManagedStreamingForKafka("MSK Connect\n(Iceberg sink)")

            ebs = EBS("EBS gp3\n(vmstorage PVs)")

        # --- application telemetry (OTLP push, two-tier collector) ---
        apps = [aggregator, oracle_nodes, adapter]
        for a in apps:
            a >> Edge(label="OTLP", color="darkgreen") >> otel_agent
        otel_agent >> Edge(label="OTLP", color="darkgreen") >> otel_gw
        otel_gw >> Edge(color="darkgreen") >> vminsert
        otel_gw >> Edge(color="darkgreen") >> vlogs
        otel_gw >> Edge(color="darkgreen") >> tempo

        # --- metrics pull ---
        vmagent >> Edge(label="scrape /metrics", color="orange", style="dashed") >> aggregator
        vmagent >> Edge(label="remote_write", color="orange") >> vminsert

        # --- VM cluster internals + durable storage ---
        vminsert >> Edge(color="black") >> vmstorage
        vmselect >> Edge(color="black") >> vmstorage
        vmstorage >> Edge(color="gray", style="dashed") >> ebs
        vmstorage >> Edge(label="backups / LTS", color="gray", style="dashed") >> s3_obs
        tempo >> Edge(label="trace blocks", color="gray", style="dashed") >> s3_obs

        # --- oracle round + CDC fused path (managed) ---
        aggregator >> Edge(color="black") >> oracle_nodes
        oracle_nodes >> Edge(color="black") >> adapter
        adapter >> Edge(label="fetch price", color="blue") >> feed
        aggregator >> Edge(label="write answer", color="purple") >> aurora
        aurora >> Edge(label="CDC (WAL)", color="purple") >> msk_src
        msk_src >> Edge(color="purple") >> msk
        msk >> Edge(color="purple") >> msk_sink
        msk_sink >> Edge(label="parquet rows", color="purple") >> s3_lake
        msk_sink >> Edge(label="register tables", color="gray", style="dashed") >> glue

        # --- alerting + dashboards ---
        vmalert >> Edge(label="read rules", color="firebrick", style="dashed") >> vmselect
        vmalert >> Edge(label="notify", color="firebrick") >> alertmgr
        grafana >> Edge(color="gray") >> vmselect
        grafana >> Edge(color="gray") >> vlogs
        grafana >> Edge(color="gray") >> tempo

        # --- secrets ---
        secrets >> Edge(color="brown", style="dotted") >> adapter
        secrets >> Edge(color="brown", style="dotted") >> aurora

        # --- ingress ---
        alb >> Edge(color="black") >> gw
        gw >> Edge(color="black") >> grafana

    user >> Edge(color="black") >> dns
    dns >> Edge(label="HTTPS", color="black") >> alb
