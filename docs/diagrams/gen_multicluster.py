#!/usr/bin/env python3
"""Generate the MULTI-CLUSTER (fleet aggregation) architecture diagram for MiniOracle.

Mirrors docs/design/multi-cluster-observability.md: thin spokes -> regional hubs
-> a global read layer, plus cross-region meta-monitoring and an external
dead-man's-switch.

Run: uv run --with diagrams python3 docs/diagrams/gen_multicluster.py

Icon substitutions (no native diagrams icon exists for these components; each
node carries a clear text label). Conventions reused from gen_production.py /
gen_local.py:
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
  - object storage (S3)           : aws.storage.S3
Edge colour legend:
  - darkgreen = ingest (remote_write / OTLP, spoke -> regional hub)
  - blue      = global query / federation (MetricsQL / logs / traces)
  - firebrick = meta-monitoring cross-watch + dead-man's-switch heartbeat
  - gray dash = object storage / durable writes
"""
from diagrams import Diagram, Cluster, Edge
from diagrams.onprem.monitoring import Prometheus, PrometheusOperator, Grafana, Nagios
from diagrams.onprem.logging import Loki
from diagrams.onprem.tracing import Tempo
from diagrams.onprem.network import Nginx, Envoy
from diagrams.onprem.client import Users
from diagrams.saas.alerting import Opsgenie, Pagerduty
from diagrams.k8s.compute import DaemonSet
from diagrams.aws.storage import S3

graph_attr = {
    "fontsize": "24",
    "labelloc": "t",
    "pad": "0.7",
    "nodesep": "0.45",
    "ranksep": "1.0",
    "splines": "spline",
    "bgcolor": "white",
    "compound": "true",
}

# edge colours
IN = "darkgreen"     # ingest
Q = "blue"           # global query / federation
META = "firebrick"   # meta-monitoring + heartbeat
STO = "gray"         # object storage / durable

with Diagram(
    "Multi-Cluster Observability - Victoria Stack + Tempo (fleet aggregation)",
    filename="docs/diagrams/architecture-multicluster",
    show=False,
    direction="TB",
    graph_attr=graph_attr,
    outformat="png",
):
    # ---- shared / external nodes ----
    s3 = S3("Object storage (S3/GCS)\nTempo blocks + VM long-term")
    heartbeat = Pagerduty("External heartbeat\n(PagerDuty / healthchecks.io)\ndead-man's-switch receiver")

    def make_region(name):
        """Build one region (thin spokes + stateful regional hub). Returns the
        nodes the global layer and meta-monitoring need to wire up."""
        with Cluster(f"{name} (cluster / region)"):

            with Cluster("Spokes - workload clusters (thin, stateless)"):
                spoke_agents = []
                for i in (1, 2):
                    with Cluster(f"Workload cluster {i}"):
                        vmagent = PrometheusOperator(f"vmagent {i}\n(scrape->remote_write)")
                        otel = DaemonSet(f"OTel / log agent {i}\n(traces + logs, OTLP)")
                        spoke_agents.append((vmagent, otel))

            with Cluster("Regional hub (stateful tier)"):
                vmauth_in = Nginx("vmauth\n(ingest LB / auth)")
                vminsert = PrometheusOperator("vminsert x N\n(stateless)")
                vmstore1 = Prometheus("vmstorage 1\n(sharded, RF>=2)")
                vmstore2 = Prometheus("vmstorage 2\n(sharded, RF>=2)")
                vmselect = PrometheusOperator("vmselect\n(regional, MetricsQL)")

                vlinsert = Loki("VictoriaLogs\nvlinsert")
                vlstorage = Loki("VictoriaLogs\nvlstorage")
                vlselect = Loki("VictoriaLogs\nvlselect")

                tempo = Tempo("Tempo\n(distributors/ingester)")

                vmalert = Nagios("vmalert\n(regional)")
                alertmgr = Opsgenie("Alertmanager\n(regional)")

            with Cluster("Meta-monitor (independent, separate creds)"):
                meta_vm = Prometheus("meta VM\n(single-node)")
                meta_alert = Nagios("meta vmalert")
                meta_am = Opsgenie("meta Alertmanager")

        # --- spoke -> regional hub ingest ---
        for vmagent, otel in spoke_agents:
            vmagent >> Edge(label="remote_write", color=IN) >> vmauth_in
            otel >> Edge(label="OTLP", color=IN) >> vmauth_in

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
        # --- hub internals: traces ---
        vmauth_in >> Edge(color=IN) >> tempo
        tempo >> Edge(label="trace blocks", color=STO, style="dashed") >> s3
        vmstore1 >> Edge(label="LTS", color=STO, style="dashed") >> s3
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
            "hub_target": vmselect,   # what the OTHER region's meta-monitor watches
            "meta_vm": meta_vm,
            "meta_am": meta_am,
        }

    # ---- global read layer (its own cluster) ----
    with Cluster("Global read layer (own cluster) - single pane"):
        user = Users("Operators")
        grafana = Grafana("Global Grafana")
        g_vmauth = Nginx("global vmauth\n(metrics query LB)")
        top_vmselect = PrometheusOperator("top-level vmselect\n(multi-level, dedup, MetricsQL)")
        vl_vmauth = Nginx("VL multilevel vmauth\n(logs query LB)")
        g_vlselect = Loki("global vlselect")
        promxy = Envoy("Promxy\n(migration-only bridge, PromQL)\nSUNSET after VM migration")

    # ---- build the two representative regions ----
    region_a = make_region("Region A")
    region_b = make_region("Region B")

    # ---- global federation wiring (query = blue) ----
    user >> Edge(color="black") >> grafana
    grafana >> Edge(label="metrics", color=Q) >> g_vmauth
    g_vmauth >> Edge(color=Q) >> top_vmselect
    top_vmselect >> Edge(label="federate", color=Q) >> region_a["vmselect"]
    top_vmselect >> Edge(label="federate", color=Q) >> region_b["vmselect"]

    grafana >> Edge(label="logs", color=Q) >> vl_vmauth
    vl_vmauth >> Edge(color=Q) >> g_vlselect
    g_vlselect >> Edge(color=Q) >> region_a["vlselect"]
    g_vlselect >> Edge(color=Q) >> region_b["vlselect"]

    # traces: Grafana per-region Tempo datasource (no cross-cluster federation)
    grafana >> Edge(label="traces (per-region DS)", color=Q, style="dashed") >> region_a["tempo"]
    grafana >> Edge(label="traces (per-region DS)", color=Q, style="dashed") >> region_b["tempo"]

    # promxy: off to the side, migration-only, NOT in the main query path
    promxy >> Edge(label="transitional only", color=STO, style="dotted") >> top_vmselect

    # ---- meta-monitoring: cross-region watch + external dead-man's-switch ----
    region_a["meta_vm"] >> Edge(label="cross-watch B's hub", color=META, style="bold") >> region_b["hub_target"]
    region_b["meta_vm"] >> Edge(label="cross-watch A's hub", color=META, style="bold") >> region_a["hub_target"]
    region_a["meta_am"] >> Edge(label="Watchdog heartbeat", color=META) >> heartbeat
    region_b["meta_am"] >> Edge(label="Watchdog heartbeat", color=META) >> heartbeat
