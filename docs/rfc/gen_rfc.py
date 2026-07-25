#!/usr/bin/env python3
"""Generate the local-observability RFC as a Word document.

Run: uv run --with python-docx python3 docs/rfc/gen_rfc.py
Output: docs/rfc/RFC-local-observability.docx
"""
import os
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DIAGRAM_CONTEXT = os.path.join(REPO, "docs/diagrams/architecture-local-context.png")
DIAGRAM = os.path.join(REPO, "docs/diagrams/architecture-local.png")
DIAGRAM_SEQ = os.path.join(REPO, "docs/diagrams/architecture-local-sequence.png")
DIAGRAM_DEPLOY = os.path.join(REPO, "docs/diagrams/architecture-deploy-bootstrap.png")
OUT = os.path.join(HERE, "RFC-local-observability.docx")

INK   = RGBColor(0x1A, 0x22, 0x38)
ACCENT= RGBColor(0xC0, 0x28, 0x33)   # VM red
TEAL  = RGBColor(0x12, 0x6E, 0x6E)
MUTE  = RGBColor(0x55, 0x5F, 0x70)

doc = Document()

# ---- base styles -----------------------------------------------------------
normal = doc.styles["Normal"]
normal.font.name = "Calibri"; normal.font.size = Pt(10.5)
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.line_spacing = 1.12

for lvl, sz, col in [("Heading 1", 15, ACCENT), ("Heading 2", 12.5, INK), ("Heading 3", 11, TEAL)]:
    st = doc.styles[lvl]
    st.font.name = "Calibri"; st.font.size = Pt(sz); st.font.bold = True
    st.font.color.rgb = col
    st.paragraph_format.space_before = Pt(12 if lvl == "Heading 1" else 8)
    st.paragraph_format.space_after = Pt(4)


def set_cell_bg(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), hexcolor)
    tcPr.append(shd)


def para(text="", bold=False, italic=False, color=None, size=None, after=6, align=None):
    p = doc.add_paragraph()
    if align: p.alignment = align
    p.paragraph_format.space_after = Pt(after)
    r = p.add_run(text)
    r.bold = bold; r.italic = italic
    if color: r.font.color.rgb = color
    if size: r.font.size = Pt(size)
    return p


def rich(parts, after=6, style=None):
    """parts: list of (text, bold, italic, color)."""
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = Pt(after)
    for (t, b, i, c) in parts:
        r = p.add_run(t); r.bold = b; r.italic = i
        if c: r.font.color.rgb = c
    return p


def bullet(parts, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(2)
    if isinstance(parts, str):
        parts = [(parts, False, False, None)]
    for (t, b, i, c) in parts:
        r = p.add_run(t); r.bold = b; r.italic = i
        if c: r.font.color.rgb = c
    return p


def code(text):
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.left_indent = Inches(0.2)
    r = p.add_run(text); r.font.name = "Consolas"; r.font.size = Pt(9.5)
    r.font.color.rgb = INK
    # light shading via a bottom border-ish look is overkill; keep monospace
    return p


def table(headers, rows, widths=None, header_bg="1A2238"):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        set_cell_bg(hdr[i], header_bg)
        pr = hdr[i].paragraphs[0]; pr.paragraph_format.space_after = Pt(2)
        r = pr.add_run(h); r.bold = True; r.font.color.rgb = RGBColor(0xFF,0xFF,0xFF)
        r.font.size = Pt(9.5)
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            c = cells[i]
            c.paragraphs[0].paragraph_format.space_after = Pt(2)
            r = c.paragraphs[0].add_run(val); r.font.size = Pt(9.5)
            if i == 0: r.bold = True
    if widths:
        for i, w in enumerate(widths):
            for row in t.rows:
                row.cells[i].width = Inches(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def add_toc():
    """Insert a Word field-based Table of Contents (updates on open / F9)."""
    doc.add_heading("Contents", level=1)
    p = doc.add_paragraph()
    run = p.add_run()
    fldBegin = OxmlElement("w:fldChar"); fldBegin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve")
    instr.text = 'TOC \\o "1-2" \\h \\z \\u'
    fldSep = OxmlElement("w:fldChar"); fldSep.set(qn("w:fldCharType"), "separate")
    t = OxmlElement("w:t"); t.text = "Right-click → Update Field to build the table of contents."
    fldEnd = OxmlElement("w:fldChar"); fldEnd.set(qn("w:fldCharType"), "end")
    for el in (fldBegin, instr, fldSep, t, fldEnd):
        run._r.append(el)


def hr():
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(4)
    pPr = p._p.get_or_add_pPr(); b = OxmlElement("w:pBdr")
    bot = OxmlElement("w:bottom")
    bot.set(qn("w:val"), "single"); bot.set(qn("w:sz"), "6")
    bot.set(qn("w:space"), "1"); bot.set(qn("w:color"), "C0C8D2")
    b.append(bot); pPr.append(b)


# ===========================================================================
# TITLE BLOCK
# ===========================================================================
tp = doc.add_paragraph(); tp.paragraph_format.space_after = Pt(2)
r = tp.add_run("RFC: A Local Observability Platform for Application Telemetry")
r.bold = True; r.font.size = Pt(20); r.font.color.rgb = INK
sub = doc.add_paragraph(); sub.paragraph_format.space_after = Pt(10)
rs = sub.add_run("Metrics, Logs, and Traces — VictoriaMetrics-forward, on local Kubernetes")
rs.italic = True; rs.font.size = Pt(12); rs.font.color.rgb = MUTE

table(
    ["Field", "Value"],
    [
        ["RFC", "OBS-001"],
        ["Title", "Local Observability Platform (Metrics · Logs · Traces)"],
        ["Status", "Proposed / Draft for review"],
        ["Author", "Platform / SRE"],
        ["Created", "2026-07-24"],
        ["Reviewers", "Platform, SRE, Application teams"],
        ["Reference impl", "minioracle-observability (working proof-of-concept, runs via `task up`)"],
    ],
    widths=[1.6, 5.0],
)

add_toc()

# ---- Abstract
doc.add_heading("Abstract", level=1)
rich([
    ("This RFC proposes a ", False, False, None),
    ("complete, self-contained observability pipeline", True, False, None),
    (" — metrics, logs, and traces — that runs entirely on a developer's local "
     "machine on Kubernetes. It is deliberately ", False, False, None),
    ("VictoriaMetrics-forward", True, False, ACCENT),
    (": VictoriaMetrics, VictoriaLogs, and Grafana Tempo replace a Prometheus-centred "
     "Grafana stack while preserving the interfaces teams already depend on — the "
     "Prometheus scrape model, PromQL, remote-write, and dashboards-as-code. A working "
     "proof-of-concept exists and is reproducible from a single command; this document "
     "describes its design, the decisions behind it, and how we would adopt it.", False, False, None),
])
rich([
    ("Decision requested: ", True, False, ACCENT),
    ("approval to adopt this stack as the standard local observability platform, land the "
     "reference repository, and run a pilot with one application team (see §11). A follow-on "
     "RFC will cover the production deployment.", False, False, None),
])

# ===========================================================================
# 1. MOTIVATION
# ===========================================================================
doc.add_heading("1. Motivation", level=1)
para("Engineers need a trustworthy way to develop and validate observability locally — "
     "to instrument a service, see its telemetry end-to-end, and exercise alerting — "
     "without depending on a shared staging backend or a cloud bill. Today that loop is "
     "either missing or approximated with a partial stack that behaves differently from "
     "production.")
rich([
    ("Separately, we are evaluating a migration off our Prometheus-centred Grafana stack. "
     "The pain is rarely Prometheus alone; it is the ", False, False, None),
    ("operational sprawl and footprint", True, False, None),
    (" — memory pressure, and the Thanos/Cortex machinery needed to scale and retain data. "
     "VictoriaMetrics keeps the Prometheus interface (scrape, PromQL via MetricsQL, "
     "remote-write) at a fraction of the footprint, with a clustered mode that scales "
     "ingest, storage, and query independently. A local reference stack lets teams try the "
     "target tools with zero migration risk.", False, False, None),
])
rich([("Quantified impact (estimates — replace bracketed values with our measured numbers): ",
       True, True, MUTE)], after=2)
for s in [
    "Footprint: VictoriaMetrics reports roughly 7–10× lower RAM and ~0.4 bytes/sample on disk "
    "versus Prometheus for comparable workloads (vendor benchmarks). Against our current "
    "~[X] GB Prometheus memory / ~[Y] TB retained, that is a material infra saving to validate.",
    "Operational surface: the status quo runs [N] moving parts (Prometheus + Thanos/Cortex "
    "components + Loki + …); the target consolidates to a single-vendor operational model.",
    "Local dev gap: engineers currently [have no / share a] backend to validate instrumentation "
    "locally, adding ~[Z] hours/week of round-trips through staging — this platform removes them.",
]:
    bullet([(s, False, False, None)])

# ===========================================================================
# 2. GOALS / NON-GOALS
# ===========================================================================
doc.add_heading("2. Goals and Non-Goals", level=1)
doc.add_heading("2.1 Goals", level=2)
for g in [
    "Run a complete metrics + logs + traces pipeline on local Kubernetes.",
    "Accept telemetry via OTLP push AND Prometheus-style scraping (pull).",
    "Persist all telemetry via Kubernetes PersistentVolumes.",
    "Be reproducible from zero with one command, and self-healing thereafter.",
    "Demonstrate real operability: health checks, dashboards, an alerting chain with "
    "notifications, and monitoring of the monitoring system itself.",
    "Validate the VictoriaMetrics-forward stack as a credible replacement for the "
    "Grafana/Prometheus stack.",
]:
    bullet(g)
doc.add_heading("2.2 Non-Goals", level=2)
for g in [
    "This is a local reference platform, not the production deployment. Production sizing "
    "(clustered VM, managed data services, multi-AZ) is a separate RFC.",
    "Not a replacement for existing production dashboards on day one; it is the tool teams "
    "use to build and validate them.",
    "Not prescribing application code changes beyond standard OpenTelemetry instrumentation.",
]:
    bullet(g)

# ===========================================================================
# 3. REQUIREMENTS
# ===========================================================================
doc.add_heading("3. Requirements", level=1)
rich([
    ("Requirement levels follow ", False, True, MUTE),
    ("RFC 2119", False, True, MUTE),
    (" — MUST is a hard requirement; SHOULD is a strong recommendation. All rows below are "
     "MUST unless noted.", False, True, MUTE),
], after=4)
doc.add_heading("3.1 Functional requirements", level=2)
table(
    ["ID", "Requirement (MUST unless noted)", "How this design satisfies it"],
    [
        ["FR-1", "Run on a local Kubernetes environment", "KIND cluster, Terraform-provisioned, ArgoCD-managed (GitOps)."],
        ["FR-2", "Receive telemetry via OTLP", "OpenTelemetry Collector gateway: OTLP gRPC/HTTP front door."],
        ["FR-3", "Support Prometheus-style metrics scraping (pull)", "vmagent service-discovers and scrapes /metrics, remote-writes to VM."],
        ["FR-4", "Provide three independent pipelines (metrics, logs, traces)", "Distinct pipelines with both push and pull ingestion (§4.3)."],
        ["FR-5", "Emit operability signals (health, alerts, dashboards, logs)", "Probes, vmalert rules, 5 dashboards, email + dead-man's-switch (§6)."],
        ["FR-6", "Provide context + sequence dataflow diagrams", "Architecture diagram (§4.1); context/sequence in the reference-impl design doc."],
        ["FR-7", "SHOULD ship a working proof-of-concept", "Full working stack + a fused CDC analytics path (§4.5–4.6)."],
    ],
    widths=[0.7, 2.9, 3.0],
)
doc.add_heading("3.2 Non-functional requirements", level=2)
table(
    ["ID", "Requirement", "Target / how satisfied"],
    [
        ["NFR-1", "Persist telemetry via Kubernetes PersistentVolumes", "Every stateful store on a PV (local-path); survives pod restart — proven by proof-persistence.sh."],
        ["NFR-2", "Reproducible from zero", "One command (task up) from bare Docker to a healthy stack; pinned tool/chart versions."],
        ["NFR-3", "Self-healing after bring-up", "ArgoCD continuously reconciles desired state; drift is reverted."],
        ["NFR-4", "Runnable on a developer laptop", "~12–16 GB Docker allocation for the full stack; CDC layer optional for a lighter footprint."],
        ["NFR-5", "Verifiable end-to-end", "task verify asserts all five telemetry planes plus the CDC path."],
    ],
    widths=[0.7, 2.9, 3.0],
)
doc.add_heading("3.3 Out of scope", level=2)
for s in [
    "Production sizing (clustered VictoriaMetrics, managed data services, multi-AZ, HA) — a separate RFC.",
    "Replacing existing production dashboards on day one; this is the tool teams use to build and validate them.",
    "Application code changes beyond standard OpenTelemetry instrumentation.",
    "Long-term retention and cardinality budgets for a shared/production tier.",
]:
    bullet(s)

# ===========================================================================
# 4. PROPOSED DESIGN
# ===========================================================================
doc.add_heading("4. Proposed Design", level=1)

doc.add_heading("4.1 Overview", level=2)
para("The entire system runs on a single Cilium-native KIND cluster, provisioned from zero "
     "with one command (task up) and self-healing thereafter through GitOps. Terraform seeds "
     "the CNI and installs ArgoCD; an App-of-ApplicationSets then manages every component in "
     "dependency-ordered sync waves. Workloads are organised into three namespaces: the sample "
     "applications (minioracle), the observability stack (observability), and the analytics "
     "data pipeline (datalake).")
def figure(path, width_in, caption):
    try:
        doc.add_picture(path, width=Inches(width_in))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap = doc.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for (t, b, i, c) in caption:
            r = cap.add_run(t); r.bold = b; r.italic = i
            r.font.size = Pt(9); r.font.color.rgb = c or MUTE
    except Exception as e:
        para(f"[diagram omitted: {e}]", italic=True, color=MUTE)

# Figure 1 — high-level context (landscape, easy to read)
figure(DIAGRAM_CONTEXT, 6.6, [
    ("Figure 1 — Context: the three telemetry pipelines and the fused CDC path. ", False, True, MUTE),
    ("Green = OTLP push (traces/logs) · orange = Prometheus pull (metrics, vmagent) · "
     "gray = dashboards · firebrick = alerting · purple = CDC → MinIO · blue = external feed.",
     False, True, MUTE),
])
para("")
para("The component-level view below shows every service and namespace in detail.")
# Figure 2 — full detail (portrait, large so labels are legible)
figure(DIAGRAM, 5.4, [
    ("Figure 2 — Full component detail across the minioracle, observability, and datalake "
     "namespaces (same colour legend as Figure 1).", False, True, MUTE),
])
para("")
para("The sequence below traces how telemetry flows through the system for a single "
     "oracle round — the request path, both ingestion planes, the fused CDC branch, and "
     "the operability loop that feeds Grafana.")
# Figure 3 — sequence (dataflow), required by the brief alongside the context diagram
figure(DIAGRAM_SEQ, 6.8, [
    ("Figure 3 — Sequence: one oracle round. PUSH plane = OTLP spans/logs/metrics "
     "(all carry trace_id); PULL plane = vmagent scrape → remote_write; then rule "
     "evaluation → Alertmanager → email, with the alert written back to VictoriaLogs.",
     False, True, MUTE),
])
para("")
para("Deployment is reproducible from zero and self-healing thereafter. Terraform "
     "handles the imperative bootstrap (the CNI paradox: a CNI-less cluster cannot "
     "schedule ArgoCD), then ArgoCD converges everything in ordered sync waves.")
# Figure 4 — deployment / bootstrap (sync waves grounded in real annotations)
figure(DIAGRAM_DEPLOY, 6.8, [
    ("Figure 4 — Deployment & bootstrap: task up → Terraform seeds the cluster "
     "(kind → Cilium → ArgoCD → root App-of-ApplicationSets) → ArgoCD reconciles by "
     "sync-wave (−10 Cilium adopted, −5 Gateway, 0 object store, 1 observability, "
     "2 ingress, 3 Kafka/Postgres, 4 Connect + apps) → task verify.", False, True, MUTE),
])

doc.add_heading("4.2 Platform, CNI, and GitOps", level=2)
rich([("Cilium", True, False, None),
      (" provides the CNI, a sidecar-free L7 service mesh, the Gateway API ingress "
       "(Envoy-based), and Hubble for eBPF network-flow visibility. ", False, False, None),
      ("ArgoCD", True, False, None),
      (" reconciles all workloads from Git; drift is reverted automatically. A notable "
       "detail is the CNI bootstrap sequence: a CNI-less cluster cannot schedule ArgoCD, so "
       "Cilium is seeded imperatively first, after which ArgoCD adopts and manages it as an "
       "early sync-wave — a clean, reproducible bootstrap.", False, False, None)])

doc.add_heading("4.3 The three telemetry pipelines", level=2)
rich([("Metrics — ", True, False, ACCENT),
      ("pull is primary. vmagent service-discovers and scrapes /metrics from the apps, Kafka, "
       "and Postgres, then remote-writes to VictoriaMetrics — the drop-in Prometheus replacement. "
       "App OTLP metrics via the Collector are also accepted (push).", False, False, None)])
rich([("Logs — ", True, False, TEAL),
      ("apps emit OTLP logs and an OTel log-agent DaemonSet tails every pod's stdout; both flow "
       "through the Collector gateway into VictoriaLogs. Each line carries the trace_id for "
       "correlation.", False, False, None)])
rich([("Traces — ", True, False, RGBColor(0x6B,0x3F,0xA0)),
      ("apps emit OTLP spans through the Collector into Tempo. Grafana links a span to its logs "
       "on trace_id, giving one-click trace→logs pivoting.", False, False, None)])
rich([("Why both push and pull: ", True, False, None),
      ("pull gives central control of cardinality, relabeling, and target discovery — exactly "
       "what a Prometheus shop already operates — while push suits event streams (traces, logs). "
       "Supporting both means existing instrumentation fits without a rewrite.", False, False, None)])

doc.add_heading("4.4 Data persistence", level=2)
para("Every stateful store is PersistentVolume-backed via local-path-provisioner: "
     "VictoriaMetrics, VictoriaLogs, Tempo, Alertmanager, MinIO, and Postgres. Telemetry "
     "history survives pod restarts; a script (proof-persistence.sh) demonstrates this by "
     "deleting the VictoriaMetrics pod and confirming historical data is intact after it "
     "restarts.")

doc.add_heading("4.5 Sample workload — MiniOracle", level=2)
rich([("To generate realistic, always-busy telemetry we run ", False, False, None),
      ("MiniOracle", True, False, None),
      (", a toy decentralized oracle network. An aggregator fans a price request out to three "
       "oracle-node replicas (a StatefulSet, so each node has a stable identity); each node calls "
       "a data-feed-adapter that fetches a live crypto price; the aggregator medianizes the "
       "responses. The value is that ", False, False, None),
      ("one oracle round exercises every observability plane at once", True, False, ACCENT),
      (": a distributed trace (Tempo), business metrics (VictoriaMetrics), a structured log "
       "(VictoriaLogs), network flows (Hubble), and — after the answer is written — a durable "
       "analytics row. When deviation exceeds a threshold, an alert fires through the whole chain.",
       False, False, None)])

doc.add_heading("4.6 Data pipeline (bonus: fused CDC path)", level=2)
para("Each oracle answer is written to Postgres; Debezium (in Kafka Connect) captures the change "
     "and publishes to Kafka; an Iceberg sink writes parquet rows to MinIO (S3-compatible), "
     "catalogued by an Iceberg REST catalog. This turns operational events into queryable "
     "analytics data and exercises a second class of observability signals — CDC replication-slot "
     "lag, consumer lag, and connector health.")

# ===========================================================================
# 5. KEY DECISIONS
# ===========================================================================
doc.add_heading("5. Key Design Decisions", level=1)
table(
    ["Decision", "Choice", "Rationale"],
    [
        ["Metrics store", "VictoriaMetrics", "Prometheus-compatible; far lighter; MetricsQL ⊇ PromQL; clusters in prod."],
        ["Logs store", "VictoriaLogs", "Same operational model as VM; LogsQL; lighter than ELK."],
        ["Traces store", "Grafana Tempo", "Cheap object-storage backend; trace→logs correlation; no sampling infra."],
        ["Collection", "OTel Collector + vmagent", "One OTLP front door (push) + Prometheus-style scraping (pull)."],
        ["Networking", "Cilium + Hubble", "CNI + L7 mesh + a second (network) observability plane via eBPF."],
        ["Platform", "KIND + Terraform + ArgoCD", "Reproducible from zero; GitOps self-healing."],
        ["Dashboards", "Terraform grafana provider", "Dashboards-as-code: version-controlled and reviewable."],
        ["Alerting", "vmalert + Alertmanager", "Prometheus-style rules; state persisted; notifications via email."],
    ],
    widths=[1.6, 2.0, 3.0],
)

# ===========================================================================
# 6. OPERABILITY
# ===========================================================================
doc.add_heading("6. Operability", level=1)
doc.add_heading("6.1 Health checks", level=2)
para("Every service exposes liveness/readiness probes; ArgoCD reports sync/health per "
     "application. task verify asserts all five telemetry planes plus the CDC path end-to-end.")
doc.add_heading("6.2 Alert rules (vmalert)", level=2)
table(
    ["Alert", "Condition", "Severity"],
    [
        ["FeedStale", "no completed round in 60s", "critical"],
        ["TooFewNodes", "responding nodes < quorum", "warning"],
        ["PriceDeviationSpike", "round deviation > 5%", "warning"],
        ["AdapterErrorRateHigh", "fetch error ratio > 0.2 over 2m", "warning"],
        ["Watchdog", "always firing (dead-man's-switch heartbeat)", "meta"],
    ],
    widths=[1.9, 3.3, 1.4],
)
doc.add_heading("6.3 Dashboards (provisioned as code)", level=2)
for d in [
    "Platform & Network Health — Hubble flows/drops, scrape targets up, pod memory.",
    "Gateway Ingress — request rate/latency/status by backend, plus Hubble L7 HTTP.",
    "Kafka Broker — controller, under-replicated/offline partitions, throughput.",
    "Kafka Connect / CDC — task status, sink/source rates, consumer lag.",
    "Postgres / CDC Source — including replication-slot lag, the primary CDC SLI.",
]:
    bullet(d)
doc.add_heading("6.4 Notifications and the dead-man's-switch", level=2)
rich([("Notifications: ", True, False, None),
      ("Alertmanager routes real alerts to a webhook and to email via a local SMTP catcher "
       "(Mailpit) with a browsable inbox — a realistic notification path with no external mail "
       "provider. (In production this smarthost points at a real relay or paging integration.)",
       False, False, None)])
rich([("Dead-man's-switch: ", True, False, None),
      ("an always-firing Watchdog alert heartbeats an independent heartbeat-monitor (its own pod, "
       "outside vmalert/Alertmanager). If the heartbeat stops for >90s the switch trips — a loud "
       "log, a distinct email, and a metric flip. This is the only mechanism that catches a dead "
       "alerting pipeline, because a dead pipeline produces silence, which threshold alerts cannot "
       "see. It embodies the cardinal rule of meta-monitoring: ", False, False, None),
      ("the monitor of the observability stack must not depend on the stack it monitors.",
       False, True, None)])

# ===========================================================================
# 7. RELIABILITY / REPEATABILITY / OPERABILITY
# ===========================================================================
doc.add_heading("7. Reliability, Repeatability, Operability", level=1)
bullet([("Repeatable — ", True, False, None),
        ("one command (task up) goes from bare Docker to a running stack; tool and chart "
         "versions are pinned; the CNI bootstrap paradox is handled deterministically.", False, False, None)])
bullet([("Reliable — ", True, False, None),
        ("ArgoCD continuously reconciles desired state; every stateful store is PV-backed and "
         "survives restarts (proven, not asserted).", False, False, None)])
bullet([("Operable — ", True, False, None),
        ("a single Grafana pane over VM/VL/Tempo/Hubble; two observability planes (application "
         "via OTel, network via eBPF); the stack scrapes itself and a dead-man's-switch guards "
         "the alerting path; task verify asserts the whole system.", False, False, None)])

# ===========================================================================
# 8. ALTERNATIVES CONSIDERED
# ===========================================================================
doc.add_heading("8. Alternatives Considered", level=1)
table(
    ["Alternative", "Why not (for this local platform)"],
    [
        ["Prometheus + Thanos + Loki (status quo)",
         "Higher footprint and operational sprawl locally; the very thing we are evaluating a move away from."],
        ["Grafana Mimir",
         "Capable, but heavier to run and operate at local/demo scale than single-node VictoriaMetrics."],
        ["Single OTel Collector for everything (no vmagent)",
         "Loses the Prometheus-native pull ergonomics (relabeling, SD) central to the migration story."],
        ["Managed/cloud backend for local dev",
         "Defeats the goal: cost, external dependency, and behaviour that differs from a self-hosted target."],
        ["cert-manager for local TLS",
         "Dropped as YAGNI: no TLS ingress locally; Cilium mesh mTLS uses SPIRE, not cert-manager."],
    ],
    widths=[2.5, 4.1],
)

# ===========================================================================
# 9. DRAWBACKS, RISKS & MITIGATIONS
# ===========================================================================
doc.add_heading("9. Drawbacks, Risks, and Mitigations", level=1)
table(
    ["Risk / drawback", "Likelihood", "Impact", "Mitigation"],
    [
        ["Resource footprint — the full stack is heavy for a laptop.", "Medium", "Medium",
         "~12–16 GB Docker allocation; the CDC/analytics layer is optional for a lighter footprint."],
        ["Vendor concentration — metrics + logs on the VictoriaMetrics ecosystem.", "Low", "Medium",
         "Open-source, permissive licence, Prometheus-compatible; exit cost is low (PromQL + instrumentation are portable)."],
        ["Local ≠ production — behaviour can differ from a clustered deployment.", "Medium", "Low",
         "Design maps 1:1 to managed/clustered equivalents; a follow-on production RFC covers the deltas."],
        ["Trace/log volume at scale — no sampling configured locally.", "Low", "Medium",
         "Acceptable at demo scale; sampling is an explicit production open question (§13)."],
        ["Learning curve — Cilium/eBPF, GitOps, VM ecosystem are new to some teams.", "Medium", "Low",
         "One-command bring-up; dashboards/alerts as a shared library; piloted rollout (§11)."],
    ],
    widths=[2.5, 0.9, 0.7, 2.5])

# ===========================================================================
# 10. SECURITY CONSIDERATIONS
# ===========================================================================
doc.add_heading("10. Security Considerations", level=1)
for s in [
    "Network policy: a Cilium L7 policy restricts the data-feed-adapter — only oracle-node may "
    "call it, and only GET /price; unauthorized verbs are rejected at L7 and unlabeled pods are "
    "dropped at L3. This demonstrates the sidecar-free mesh as an enforcement point.",
    "Secrets: external API credentials are Kubernetes Secrets referenced via secretKeyRef, never "
    "baked into images or committed. Production would use a secrets manager + External Secrets.",
    "Blast radius: this is a local platform; there is no ingress to the public internet beyond the "
    "outbound market-data API call. UIs are reached through the Cilium Gateway (host-mapped) or "
    "port-forward.",
    "Meta-monitoring isolation: the dead-man's-switch monitor is independent of the alerting stack, "
    "so a compromised or broken component cannot silently blind it.",
]:
    bullet(s)

# ===========================================================================
# 11. ROLLOUT / ADOPTION
# ===========================================================================
doc.add_heading("11. Rollout and Adoption", level=1)
for i, s in enumerate([
    "Land the reference repository and CI that renders diagrams/dashboards from code.",
    "Pilot with one application team: instrument a service with OpenTelemetry, run task up, and "
    "validate the trace→metrics→logs→alert loop locally.",
    "Fold the standard dashboards and alert rules into a shared, versioned library.",
    "Gather feedback on footprint and ergonomics vs. the current Prometheus stack.",
    "Author a follow-on production RFC (clustered VictoriaMetrics, managed data services, "
    "multi-AZ, HA) once the local model is accepted.",
], 1):
    bullet(f"{i}. {s}")
rich([("Rollout strategy: ", True, False, None),
      ("opt-in and additive. Teams adopt the local platform alongside their current tooling; "
       "nothing production-facing changes during the pilot, so blast radius is a developer's laptop.",
       False, False, None)])
rich([("Rollback plan: ", True, False, None),
      ("because adoption is additive and local, rollback is simply ", False, False, None),
      ("task down", False, False, None),
      (" (tears down the KIND cluster) and reverting the reference repo — there is no data "
       "migration and no change to any shared/production system to undo. If the pilot is "
       "inconclusive, teams continue on the existing Prometheus stack unaffected.", False, False, None)])

# ===========================================================================
# 12. SUCCESS CRITERIA (DEFINITION OF DONE)
# ===========================================================================
doc.add_heading("12. Success Criteria (Definition of Done)", level=1)
para("Adoption of this RFC is considered successful when:")
for s in [
    "task up brings the full stack to healthy from a clean machine, and task verify passes "
    "(all five telemetry planes plus the CDC path asserted end-to-end).",
    "An application team can instrument a service, run it locally, and observe its metrics, "
    "logs, and a distributed trace — pivoting trace→logs in Grafana — without touching a "
    "shared backend.",
    "An alert fires through the full chain (rule → Alertmanager → email), and the "
    "dead-man's-switch trips when the alerting pipeline is taken down.",
    "PersistentVolume-backed history survives a pod restart (demonstrated by "
    "proof-persistence.sh).",
    "The standard dashboards and alert rules exist as a shared, version-controlled library.",
]:
    bullet(s)
doc.add_heading("12.1 Measurable outcomes (fill targets with our numbers)", level=2)
table(
    ["Metric", "Baseline", "Target", "Measurement"],
    [
        ["Time for a new engineer to a running trace→metrics→logs loop", "[current]", "< 30 min", "Onboarding stopwatch during pilot"],
        ["Local telemetry validation without shared staging", "0%", "100% of pilot flows", "Pilot team survey / task audit"],
        ["Metrics-tier memory footprint vs. current Prometheus", "[X] GB", "≥ 50% lower (validate vs. vendor 7–10×)", "kubectl top / node exporter on comparable load"],
        ["Alert-chain correctness (rule→notify→dead-man's-switch)", "n/a", "100% pass", "task verify + DMS drill"],
        ["Teams adopting the shared dashboard/alert library", "0", "[N] pilot teams", "Repo usage / PR adoption"],
    ],
    widths=[3.0, 1.0, 1.5, 1.5],
)

# ===========================================================================
# 13. OPEN QUESTIONS
# ===========================================================================
doc.add_heading("13. Open Questions", level=1)
for q in [
    "Retention & cardinality budgets for the shared/production tier (out of scope here, but "
    "should be decided before production).",
    "Notification integration: which paging/on-call system replaces the local Mailpit smarthost "
    "in production.",
    "Whether VictoriaLogs fully replaces our current logging backend, or runs alongside during a "
    "transition.",
    "Trace sampling strategy at production volume (Tempo tail-sampling vs. head-sampling).",
]:
    bullet(q)

# ===========================================================================
# APPENDIX
# ===========================================================================
doc.add_heading("Appendix A — Reference Implementation", level=1)
para("A complete working proof-of-concept exists and is reproducible locally:")
code("task up          # kind + Terraform (Cilium→ArgoCD) + GitOps sync")
code("task dashboards  # apply Grafana dashboards-as-code")
code("task verify      # assert all five telemetry planes + the CDC path")
code("task ui          # print UI endpoints (Grafana, Alertmanager, Mailpit, Hubble)")
para("Component versions (reference impl): VictoriaMetrics 1.147, VictoriaLogs 1.52, "
     "Tempo 2.9, OpenTelemetry Collector 0.156 (contrib), Cilium 1.19.6, ArgoCD (chart 10.1.4), "
     "Grafana 12.3, Strimzi Kafka 3.8, Debezium 2.5.",
     italic=True, color=MUTE, size=9.5)

doc.save(OUT)
print("WROTE", OUT)
