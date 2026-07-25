#!/usr/bin/env python3
"""Generate the MULTI-CLUSTER (fleet aggregation) architecture diagram for MiniOracle,
rendered AWS/EKS-native.

Mirrors docs/design/multi-cluster-observability.md (sections 3, 3b, 6): thin
spokes -> regional hubs -> a global read layer, plus cross-region
meta-monitoring and an external dead-man's-switch -- now expressed on AWS:
every cluster is EKS (multi-AZ); ingest fronts an internal L4 NLB; query/UI
fronts an L7 ALB (TLS/WAF/OIDC); cross-region links ride a private Transit
Gateway; Route 53 does latency/failover to the query ALB; S3 backs Tempo blocks
+ VM long-term.

Run: uv run --with diagrams python3 docs/diagrams/gen_multicluster.py

Icon substitutions (no native diagrams icon exists for these VM/VL components;
each node carries a clear text label). Conventions reused from gen_production.py
/ gen_local.py:
  - vmagent / vminsert / vmselect : onprem.monitoring.PrometheusOperator
  - vmstorage / meta-monitor VM   : onprem.monitoring.Prometheus
  - vmalert                       : onprem.monitoring.Nagios
  - Alertmanager                  : saas.alerting.Opsgenie
  - external heartbeat (PagerDuty): saas.alerting.Pagerduty
  - VictoriaLogs (vlinsert/vlstorage/vlselect) : onprem.logging.Loki
  - Tempo                         : onprem.tracing.Tempo (native)
  - Grafana                       : onprem.monitoring.Grafana
  - vmauth (auth / LB / routing)  : onprem.network.Nginx
  - Promxy (migration-only bridge): onprem.network.Envoy
  - OTel / log agent (spoke)      : k8s.compute.DaemonSet
AWS-native nodes (all verified imports):
  - cluster wrapper               : aws.compute.EKS
  - ingest LB (L4, internal)      : aws.network.ElbNetworkLoadBalancer (NLB)
  - query/UI LB (L7)              : aws.network.ElbApplicationLoadBalancer (ALB)
  - cross-region fabric           : aws.network.TransitGateway
  - DNS latency/failover          : aws.network.Route53
  - object storage                : aws.storage.S3
Edge colour legend:
  - darkgreen = ingest (remote_write / OTLP, spoke -> NLB -> regional hub)
  - blue      = global query / federation (MetricsQL / logs / traces via ALB)
  - firebrick = meta-monitoring cross-watch + dead-man's-switch heartbeat
  - gray dash = object storage / durable writes
Cross-region blue/firebrick edges pass VISIBLY through the Transit Gateway
(private) -- never the public internet.
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.onprem.monitoring import Prometheus, PrometheusOperator, Grafana, Nagios
from diagrams.onprem.logging import Loki
from diagrams.onprem.tracing import Tempo
from diagrams.onprem.network import Nginx, Envoy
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
    "nodesep": "0.45",
    "ranksep": "1.1",
    "splines": "spline",
    "bgcolor": "white",
    "compound": "true",
}

# edge colours
IN = "darkgreen"     # ingest
Q = "blue"           # global query / federation
META = "firebrick"   # meta-monitoring + heartbeat
STO = "gray"         # object storage / durable

ALB_LBL = "ALB (L7, TLS/WAF/OIDC)"
NLB_LBL = "NLB (L4, internal)"

with Diagram(
    "Multi-Cluster Observability on AWS - EKS + Victoria Stack + Tempo",
    filename="docs/diagrams/architecture-multicluster",
    show=False,
    direction="TB",
    graph_attr=graph_attr,
    outformat="png",
):
    # ---- shared / external AWS nodes (outside any VPC/cluster) ----
    route53 = Route53("Route 53\n(latency/failover)")
    tgw = TransitGateway("Transit Gateway\n(private, hub-and-spoke VPC mesh)")
    s3 = S3("Object storage (S3)\nTempo blocks + VM long-term")
    heartbeat = Pagerduty("External heartbeat\n(PagerDuty / healthchecks.io)\ndead-man's-switch receiver")

    def make_region(name):
        """Build one region (EKS spokes + stateful EKS regional hub, all
        multi-AZ), fronted by an internal ingest NLB and a query ALB. Returns
        the nodes the global layer, TGW fabric and meta-monitoring wire up."""
        with Cluster(f"{name} (VPC)"):

            # per-region AWS load balancers (provisioned by AWS LB Controller)
            ingest_nlb = NLB(f"ingest {NLB_LBL}")
            query_alb = ALB(f"query {ALB_LBL}")

            with Cluster("Spokes - workload EKS clusters (thin, stateless)"):
                spoke_agents = []
                for i in (1, 2):
                    with Cluster(f"Workload cluster {i} (EKS, multi-AZ)"):
                        eks_spoke = EKS(f"EKS {i}")
                        vmagent = PrometheusOperator(f"vmagent {i}\n(scrape->remote_write)")
                        otel = DaemonSet(f"OTel / log agent {i}\n(traces + logs, OTLP)")
                        spoke_agents.append((vmagent, otel))

            with Cluster("Regional hub - EKS (stateful tier, multi-AZ)"):
                eks_hub = EKS("EKS hub")
                vmauth_in = Nginx("vmauth\n(app-layer auth / tenant routing)")
                vminsert = PrometheusOperator("vminsert x N\n(stateless)")
                vmstore1 = Prometheus("vmstorage 1\n(sharded, RF>=2, 1/AZ)")
                vmstore2 = Prometheus("vmstorage 2\n(sharded, RF>=2, 1/AZ)")
                vmselect = PrometheusOperator("vmselect\n(regional, MetricsQL)")

                vlinsert = Loki("VictoriaLogs\nvlinsert")
                vlstorage = Loki("VictoriaLogs\nvlstorage")
                vlselect = Loki("VictoriaLogs\nvlselect")

                tempo = Tempo("Tempo\n(distributors/ingester)")

                vmalert = Nagios("vmalert\n(regional)")
                alertmgr = Opsgenie("Alertmanager\n(regional)")

            with Cluster("Meta-monitor EKS (separate acct/VPC, own creds)"):
                eks_meta = EKS("EKS meta")
                meta_vm = Prometheus("meta VM\n(single-node)")
                meta_alert = Nagios("meta vmalert")
                meta_am = Opsgenie("meta Alertmanager")

        # --- spoke -> internal ingest NLB -> regional hub (ingest = green) ---
        for vmagent, otel in spoke_agents:
            vmagent >> Edge(label="remote_write", color=IN) >> ingest_nlb
            otel >> Edge(label="OTLP gRPC", color=IN) >> ingest_nlb
        ingest_nlb >> Edge(label="metrics/logs", color=IN) >> vmauth_in
        ingest_nlb >> Edge(label="traces", color=IN) >> tempo

        # --- hub internals: metrics ---
        vmauth_in >> Edge(color=IN) >> vminsert
        vminsert >> Edge(color="black") >> vmstore1
        vminsert >> Edge(color="black") >> vmstore2
        vmselect >> Edge(color="black") >> vmstore1
        vmselect >> Edge(color="black") >> vmstore2
        # --- hub internals: logs ---
        vmauth_in >> Edge(color=IN) >> vlinsert
        vlinsert >> Edge(color="black") >> vlstorage
        vlselect >> Edge(color="black") >> vlstorage
        # --- hub internals: traces -> S3 (durable = gray dash) ---
        tempo >> Edge(label="trace blocks", color=STO, style="dashed") >> s3
        vmstore1 >> Edge(label="LTS (IRSA)", color=STO, style="dashed") >> s3
        # --- regional alerting ---
        vmalert >> Edge(label="read rules", color="orange", style="dashed") >> vmselect
        vmalert >> Edge(label="notify", color="orange") >> alertmgr

        # --- meta-monitor internal ---
        meta_vm >> Edge(color=META, style="dashed") >> meta_alert
        meta_alert >> Edge(label="notify", color=META) >> meta_am

        return {
            "vmselect": vmselect,
            "vlselect": vlselect,
            "tempo": tempo,
            "query_alb": query_alb,
            "hub_target": vmselect,   # what the OTHER region's meta-monitor watches
            "meta_vm": meta_vm,
            "meta_am": meta_am,
        }

    # ---- global read layer (its own EKS cluster) ----
    with Cluster("Global read layer - EKS (own cluster) - single pane"):
        eks_global = EKS("EKS global")
        user = Users("Operators")
        grafana = Grafana("Global Grafana (HA)")
        g_vmauth = Nginx("global vmauth\n(metrics query routing)")
        top_vmselect = PrometheusOperator("top-level vmselect\n(multi-level, dedup, MetricsQL)")
        vl_vmauth = Nginx("VL multilevel vmauth\n(logs query routing)")
        g_vlselect = Loki("global vlselect")
        promxy = Envoy("Promxy\n(migration-only bridge, PromQL)\nSUNSET after VM migration")

    # global query/UI ALBs (L7) fronting the single pane
    ui_alb = ALB(f"UI {ALB_LBL}")
    q_alb = ALB(f"metrics/logs query {ALB_LBL}")

    # ---- build the two representative regions ----
    region_a = make_region("Region A")
    region_b = make_region("Region B")

    # ---- user / UI path: Route 53 -> ALB -> Grafana (query = blue) ----
    user >> Edge(color="black") >> route53
    route53 >> Edge(label="latency/failover", color=Q) >> ui_alb
    ui_alb >> Edge(label="OIDC/SSO", color=Q) >> grafana

    # ---- global query fan-in behind the L7 query ALB (query = blue) ----
    grafana >> Edge(label="metrics", color=Q) >> q_alb
    grafana >> Edge(label="logs", color=Q) >> q_alb
    q_alb >> Edge(color=Q) >> g_vmauth
    q_alb >> Edge(color=Q) >> vl_vmauth
    g_vmauth >> Edge(color=Q) >> top_vmselect
    vl_vmauth >> Edge(color=Q) >> g_vlselect

    # ---- Grafana -> regional traces via each region's query ALB (blue) ----
    grafana >> Edge(label="traces (per-region DS)", color=Q, style="dashed") >> region_a["query_alb"]
    grafana >> Edge(label="traces (per-region DS)", color=Q, style="dashed") >> region_b["query_alb"]
    region_a["query_alb"] >> Edge(color=Q, style="dashed") >> region_a["tempo"]
    region_b["query_alb"] >> Edge(color=Q, style="dashed") >> region_b["tempo"]

    # ---- cross-region federation via Transit Gateway (private, blue) ----
    # metrics: top-level vmselect -> TGW -> each region's cluster vmselect
    top_vmselect >> Edge(label="federate (private)", color=Q) >> tgw
    tgw >> Edge(color=Q) >> region_a["vmselect"]
    tgw >> Edge(color=Q) >> region_b["vmselect"]
    # logs: global vlselect -> TGW -> each region's vlselect
    g_vlselect >> Edge(label="VL multilevel (private)", color=Q) >> tgw
    tgw >> Edge(color=Q) >> region_a["vlselect"]
    tgw >> Edge(color=Q) >> region_b["vlselect"]

    # promxy: off to the side, migration-only, NOT in the main query path
    promxy >> Edge(label="transitional only", color=STO, style="dotted") >> top_vmselect

    # ---- meta-monitoring: cross-region watch (via TGW) + external DMS ----
    region_a["meta_vm"] >> Edge(label="cross-watch B's hub (private)", color=META, style="bold") >> tgw
    region_b["meta_vm"] >> Edge(label="cross-watch A's hub (private)", color=META, style="bold") >> tgw
    tgw >> Edge(color=META, style="bold") >> region_b["hub_target"]
    tgw >> Edge(color=META, style="bold") >> region_a["hub_target"]
    # dead-man's-switch: heartbeat to EXTERNAL receiver (outside all VPCs)
    region_a["meta_am"] >> Edge(label="Watchdog heartbeat", color=META) >> heartbeat
    region_b["meta_am"] >> Edge(label="Watchdog heartbeat", color=META) >> heartbeat
