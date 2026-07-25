#!/usr/bin/env python3
"""Generate the GLOBAL / PRODUCTION (fleet aggregation) architecture diagram for
MiniOracle, for the CHOSEN CENTRAL model, rendered AWS/EKS-native.

Mirrors docs/design/global-architecture.md (sections 2-4): many THIN spokes
(vmagent + OTel/log agent, no storage) in every workload cluster, remote-writing
/ OTLP-shipping PRIVATELY over an AWS Transit Gateway to ONE central,
self-hosted VictoriaMetrics cluster on EKS in the primary region -- NOT regional
hubs. The central hub holds all data (VM cluster + VictoriaLogs + Tempo->S3 +
vmalert/Alertmanager + one global Grafana). A tiny meta-monitor in a separate
account/VPC watches the central stack, plus an external dead-man's-switch
heartbeat outside all VPCs.

Run: uv run --with diagrams python3 docs/diagrams/gen_global.py

Icon substitutions (no native diagrams icon exists for these VM/VL components;
each node carries a clear text label). Conventions reused verbatim from
gen_multicluster.py:
  - vmagent / vminsert / vmselect / OTel gateway : onprem.monitoring.PrometheusOperator
  - vmstorage / meta-monitor VM                  : onprem.monitoring.Prometheus
  - vmalert                                       : onprem.monitoring.Nagios
  - Alertmanager                                  : saas.alerting.Opsgenie
  - external heartbeat (PagerDuty)                : saas.alerting.Pagerduty
  - VictoriaLogs (vlinsert/vlstorage/vlselect)    : onprem.logging.Loki
  - Tempo                                         : onprem.tracing.Tempo (native)
  - Grafana                                       : onprem.monitoring.Grafana
  - vmauth (auth / LB / routing)                  : onprem.network.Nginx
  - OTel / log agent (spoke)                      : k8s.compute.DaemonSet
AWS-native nodes (all verified imports):
  - cluster wrapper                : aws.compute.EKS
  - ingest LB (L4, internal)       : aws.network.ElbNetworkLoadBalancer (NLB)
  - query/UI LB (L7)               : aws.network.ElbApplicationLoadBalancer (ALB)
  - cross-region private fabric    : aws.network.TransitGateway
  - DNS latency/failover           : aws.network.Route53
  - object storage                 : aws.storage.S3
Edge colour legend:
  - darkgreen = ingest (remote_write / OTLP, spoke -> TGW -> central NLB)
  - blue      = query / UI (Route 53 -> ALB -> Grafana/query)
  - firebrick = meta-monitoring cross-watch + dead-man's-switch heartbeat
  - gray dash = object storage / durable writes (Tempo blocks + VM LTS via IRSA)
Spoke ingest edges pass VISIBLY through the Transit Gateway (private) -- never
the public internet.
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.onprem.monitoring import Prometheus, PrometheusOperator, Grafana, Nagios
from diagrams.onprem.logging import Loki
from diagrams.onprem.tracing import Tempo
from diagrams.onprem.network import Nginx
from diagrams.onprem.client import Users
from diagrams.saas.alerting import Opsgenie, Pagerduty
from diagrams.k8s.compute import DaemonSet
from diagrams.aws.compute import EKS
from diagrams.aws.network import (
    ElbNetworkLoadBalancer as NLB,
    ElbApplicationLoadBalancer as ALB,
    TransitGateway,
    Route53,
)
from diagrams.aws.storage import S3

graph_attr = {
    "fontsize": "24",
    "dpi": "200",
    "labelloc": "t",
    "pad": "0.7",
    "nodesep": "0.5",
    "ranksep": "1.2",
    "splines": "spline",
    "bgcolor": "white",
    "compound": "true",
}

# edge colours
IN = "darkgreen"     # ingest (remote_write / OTLP)
Q = "blue"           # query / UI
META = "firebrick"   # meta-monitoring + heartbeat
STO = "gray"         # object storage / durable

ALB_LBL = "ALB (L7, TLS/WAF/OIDC)"
NLB_LBL = "NLB (L4, internal)"

with Diagram(
    "Global Observability on AWS - Central VM Cluster (fleet aggregation)",
    filename="docs/diagrams/architecture-global",
    show=False,
    direction="TB",
    graph_attr=graph_attr,
    outformat="png",
):
    # ---- shared / external AWS nodes (outside any VPC/cluster) ----
    route53 = Route53("Route 53\n(latency/failover)")
    tgw = TransitGateway("Transit Gateway\n(private, hub-and-spoke VPC mesh)")
    s3 = S3("Object storage (S3)\nTempo blocks + VM long-term (IRSA)")
    heartbeat = Pagerduty("External heartbeat\n(PagerDuty / healthchecks.io)\ndead-man's-switch receiver")

    # ---- three THIN workload spokes (EKS, agents only, NO storage) ----
    spoke_agents = []
    for region in ("Region A", "Region B", "Region C"):
        with Cluster(f"Workload cluster - {region} (EKS, multi-AZ)\nthin spoke - no storage"):
            EKS(f"EKS {region}")
            vmagent = PrometheusOperator(f"vmagent\n(scrape -> remote_write)")
            otel = DaemonSet(f"OTel / log agent\n(traces + logs, OTLP)")
            spoke_agents.append((vmagent, otel))

    # ---- CENTRAL observability cluster (the hub, own EKS, primary region) ----
    with Cluster("CENTRAL Observability cluster - EKS (primary region, single pane / hub)"):
        EKS("EKS central")

        # ingest edge: internal L4 NLBs (AWS LB Controller), one per ingest path
        ingest_nlb_m = NLB(f"metrics/logs ingest\n{NLB_LBL}")
        ingest_nlb_t = NLB(f"traces ingest\n{NLB_LBL}")

        with Cluster("Ingest + storage (stateful tier, multi-AZ)"):
            vmauth_in = Nginx("vmauth\n(app-layer auth / tenant routing)")
            vminsert = PrometheusOperator("vminsert x N\n(stateless)")
            vmstore1 = Prometheus("vmstorage 1\n(shard, RF>=2, 1/AZ)")
            vmstore2 = Prometheus("vmstorage 2\n(shard, RF>=2, 1/AZ)")
            vmstore3 = Prometheus("vmstorage 3\n(shard, RF>=2, 1/AZ)")

            vlinsert = Loki("VictoriaLogs\nvlinsert")
            vlstorage = Loki("VictoriaLogs\nvlstorage")

            otel_gw = PrometheusOperator("OTel gateway\n(autoscaled)")
            tempo = Tempo("Tempo\n(distributors/ingester)")

        with Cluster("Query + alerting + UI"):
            vmselect = PrometheusOperator("vmselect\n(MetricsQL)")
            vlselect = Loki("VictoriaLogs\nvlselect")
            vmalert = Nagios("vmalert")
            alertmgr = Opsgenie("Alertmanager")
            grafana = Grafana("Global Grafana (HA)")

    # ---- meta-monitor (separate account/VPC, own creds) ----
    with Cluster("Meta-monitor (separate acct/VPC, own creds)"):
        EKS("EKS meta")
        meta_vm = Prometheus("meta VM\n(single-node, tiny)")
        meta_alert = Nagios("meta vmalert")
        meta_am = Opsgenie("meta Alertmanager")

    # ---- edge: Route 53 -> ALB (L7, TLS/WAF/OIDC) fronting Grafana/query ----
    user = Users("Operators")
    ui_alb = ALB(f"UI/query {ALB_LBL}")

    # ================= ingest: spoke -> TGW -> central NLB (green) =============
    # every spoke ships PRIVATELY through the Transit Gateway -- no internet
    for vmagent, otel in spoke_agents:
        vmagent >> Edge(label="remote_write", color=IN) >> tgw
        otel >> Edge(label="OTLP gRPC", color=IN) >> tgw
    tgw >> Edge(label="metrics/logs (private)", color=IN) >> ingest_nlb_m
    tgw >> Edge(label="traces (private)", color=IN) >> ingest_nlb_t

    # ingest NLBs -> central backends
    ingest_nlb_m >> Edge(color=IN) >> vmauth_in
    ingest_nlb_t >> Edge(color=IN) >> otel_gw
    otel_gw >> Edge(label="OTLP", color=IN) >> tempo

    # ---- central hub internals: metrics ----
    vmauth_in >> Edge(label="metrics", color=IN) >> vminsert
    vminsert >> Edge(color="black") >> vmstore1
    vminsert >> Edge(color="black") >> vmstore2
    vminsert >> Edge(color="black") >> vmstore3
    vmselect >> Edge(color="black") >> vmstore1
    vmselect >> Edge(color="black") >> vmstore2
    vmselect >> Edge(color="black") >> vmstore3
    # ---- central hub internals: logs ----
    vmauth_in >> Edge(label="logs", color=IN) >> vlinsert
    vlinsert >> Edge(color="black") >> vlstorage
    vlselect >> Edge(color="black") >> vlstorage

    # ---- durable object storage: Tempo blocks + VM long-term (gray dash) ----
    tempo >> Edge(label="trace blocks", color=STO, style="dashed") >> s3
    vmstore1 >> Edge(label="LTS (IRSA)", color=STO, style="dashed") >> s3

    # ---- central alerting ----
    vmalert >> Edge(label="read rules", color="orange", style="dashed") >> vmselect
    vmalert >> Edge(label="notify", color="orange") >> alertmgr

    # ================= query / UI: Route 53 -> ALB -> Grafana (blue) ===========
    user >> Edge(color="black") >> route53
    route53 >> Edge(label="latency/failover", color=Q) >> ui_alb
    ui_alb >> Edge(label="OIDC/SSO", color=Q) >> grafana
    grafana >> Edge(label="metrics (MetricsQL)", color=Q) >> vmselect
    grafana >> Edge(label="logs", color=Q) >> vlselect
    grafana >> Edge(label="traces", color=Q, style="dashed") >> tempo

    # ================= meta-monitoring + dead-man's-switch (firebrick) =========
    # tiny meta VM scrapes the central stack from its own account/VPC
    meta_vm >> Edge(label="scrape central /metrics", color=META, style="bold") >> vmselect
    meta_vm >> Edge(color=META, style="dashed") >> meta_alert
    meta_alert >> Edge(label="notify", color=META) >> meta_am
    # dead-man's-switch: Watchdog heartbeat -> EXTERNAL receiver (outside all VPCs)
    meta_am >> Edge(label="Watchdog heartbeat", color=META) >> heartbeat
