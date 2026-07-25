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
from docx.enum.section import WD_SECTION, WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DIAGRAM_CONTEXT = os.path.join(REPO, "docs/diagrams/architecture-local-context.png")
DIAGRAM = os.path.join(REPO, "docs/diagrams/architecture-local.png")
DIAGRAM_SEQ1 = os.path.join(REPO, "docs/diagrams/architecture-sequence-round.png")
DIAGRAM_SEQ2 = os.path.join(REPO, "docs/diagrams/architecture-sequence-observability.png")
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
        ["Author", "Tokio Fawibe"],
        ["Created", "2026-07-24"],
        ["Reviewers", "Platform, SRE, Application teams"],
        ["Repository", "github.com/JediNight/minioracle-observability (working proof-of-concept, runs via `task up`)"],
    ],
    widths=[1.6, 5.0],
)

add_toc()

# ---- Abstract
doc.add_heading("Abstract", level=1)
rich([
    ("This RFC proposes a ", False, False, None),
    ("complete, self-contained observability pipeline", True, False, None),
    (" (metrics, logs, and traces) that runs entirely on a developer's local "
     "machine on Kubernetes. It is ", False, False, None),
    ("VictoriaMetrics-forward", True, False, ACCENT),
    (": VictoriaMetrics, VictoriaLogs, and Grafana Tempo replace a Prometheus-centred "
     "Grafana stack while preserving the interfaces teams already depend on: the "
     "Prometheus scrape model, PromQL, remote-write, and dashboards-as-code. A working "
     "proof-of-concept is reproducible from a single command; this document "
     "describes its design, the decisions behind it, and how we would adopt it.", False, False, None),
])
rich([
    ("Decision requested: ", True, False, ACCENT),
    ("approval to adopt this stack as the standard local observability platform, land the "
     "reference repository, and run a pilot with one application team. A follow-on "
     "RFC will cover the production deployment.", False, False, None),
])

# ===========================================================================
# 1. MOTIVATION
# ===========================================================================
doc.add_heading("1. Motivation", level=1)
para("Engineers need a trustworthy way to develop and validate observability locally: "
     "instrument a service, watch its telemetry end-to-end, and exercise alerting, without "
     "depending on a shared staging backend or a cloud bill. Today that loop is either "
     "missing or approximated with a partial stack that behaves differently from production.")
rich([
    ("Separately, we are evaluating a move off our Prometheus-centred Grafana stack. The pain "
     "is the ", False, False, None),
    ("operational sprawl and footprint", True, False, None),
    (" of the Thanos/Cortex machinery needed to scale and retain data, not Prometheus itself. "
     "VictoriaMetrics keeps the Prometheus interface (scrape, PromQL, remote-write) at a "
     "fraction of that footprint, and a local reference stack lets teams try it with zero "
     "migration risk.", False, False, None),
])

# ===========================================================================
# 2. GOALS / NON-GOALS
# ===========================================================================
# ===========================================================================
# 2. REQUIREMENTS
# ===========================================================================
doc.add_heading("2. Requirements", level=1)
para("The platform must give engineers a local, production-shaped observability loop, prove "
     "the VictoriaMetrics-forward stack a credible replacement for the Prometheus-centred "
     "Grafana stack, and demonstrate real operability — reproducibly, from one command. Those "
     "aims become the testable requirements below.")
rich([
    ("Requirement levels follow ", False, True, MUTE),
    ("RFC 2119", False, True, MUTE),
    (" — MUST is a hard requirement; SHOULD is a strong recommendation. All rows below are "
     "MUST unless noted.", False, True, MUTE),
], after=4)
doc.add_heading("2.1 Functional requirements", level=2)
table(
    ["ID", "Requirement (MUST unless noted)", "How this design satisfies it"],
    [
        ["FR-1", "Run on a local Kubernetes environment", "KIND cluster, Terraform-provisioned, ArgoCD-managed (GitOps)."],
        ["FR-2", "Receive telemetry via OTLP", "OpenTelemetry Collector gateway: OTLP gRPC/HTTP front door."],
        ["FR-3", "Support Prometheus-style metrics scraping (pull)", "vmagent service-discovers and scrapes /metrics, remote-writes to VM."],
        ["FR-4", "Provide three independent pipelines (metrics, logs, traces)", "Distinct pipelines with both push and pull ingestion (§3.1)."],
        ["FR-5", "Emit operability signals (health, alerts, dashboards, logs)", "Probes, vmalert rules, 7 dashboards, email + dead-man's-switch (§4)."],
        ["FR-6", "Provide context + sequence dataflow diagrams", "Context (Fig 1), sequence (Fig 3), and deployment (Fig 4) diagrams embedded in §3.1."],
        ["FR-7", "SHOULD ship a working proof-of-concept", "Full working stack + a fused CDC analytics path (§3.4–3.5)."],
    ],
    widths=[0.7, 2.9, 3.0],
)
doc.add_heading("2.2 Non-functional requirements", level=2)
table(
    ["ID", "Requirement", "Target / how satisfied"],
    [
        ["NFR-1", "Persist telemetry via Kubernetes PersistentVolumes", "Every stateful store on a PV (local-path); survives pod restart — proven by proof-persistence.sh."],
        ["NFR-2", "Reproducible from zero", "One command (task up) from bare Docker to a healthy stack; pinned tool/chart versions."],
        ["NFR-3", "Self-healing after bring-up", "ArgoCD continuously reconciles desired state; drift is reverted."],
        ["NFR-4", "Runnable on a developer laptop", "task up PROFILE=core (~6–8 GB, default); PROFILE=full adds the datalake CDC tier (~12–16 GB)."],
        ["NFR-5", "Verifiable end-to-end", "task verify asserts all five telemetry planes plus the CDC path."],
    ],
    widths=[0.7, 2.9, 3.0],
)
doc.add_heading("2.3 Out of scope", level=2)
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
doc.add_heading("3. Proposed Design", level=1)

doc.add_heading("3.1 Overview", level=2)
para("The entire system runs on a single Cilium-native KIND cluster, provisioned from zero "
     "with one command (task up) and self-healing thereafter. Workloads are organised into "
     "three namespaces: the sample applications (minioracle), the observability stack "
     "(observability), and the analytics data pipeline (datalake).")
rich([("The design rests on the ", False, False, None),
      ("GitOps Bridge", True, False, ACCENT),
      (" pattern", True, False, None),
      (". Terraform owns only the imperative seam — it creates the cluster, seeds the Cilium "
       "CNI (a CNI-less cluster cannot schedule ArgoCD), and installs ArgoCD — then hands off "
       "to declarative GitOps. From that handoff on, a single ", False, False, None),
      ("App-of-ApplicationSets", True, False, None),
      (" reconciles every component from Git in dependency-ordered sync waves, and drift is "
       "reverted automatically. The payoff: the imperative surface stays tiny and auditable "
       "(cluster + CNI + ArgoCD itself), while everything above the platform — apps, "
       "observability, the data pipeline — is version-controlled, reviewable, and self-healing. "
       "One command bootstraps it; Git is the source of truth for the rest.", False, False, None)])
para("The choices that define the platform, and the reasoning behind each:")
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
para("The stack runs three independent telemetry pipelines — one each for metrics, logs, and "
     "traces — and accepts both OTLP push and Prometheus-style pull:")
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
para("Two sequence diagrams trace how telemetry flows for a single oracle round. Part 1 is the "
     "request path that produces a signed answer; Part 2 is what happens to the answer and its "
     "telemetry — both ingestion planes, the fused CDC branch, the operability loop, and Grafana "
     "as the single pane of glass.")
# The wide 12-participant sequence needs more than the 6.8in portrait width or it
# renders too small to read; put it on its own landscape page (~9.3in usable).
def _orient(sec, landscape):
    sec.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
    w, h = sec.page_width, sec.page_height
    long_, short_ = max(w, h), min(w, h)
    sec.page_width, sec.page_height = (long_, short_) if landscape else (short_, long_)
    m = Inches(0.5) if landscape else Inches(1.0)
    sec.left_margin = sec.right_margin = m
    sec.top_margin = sec.bottom_margin = Inches(0.6 if landscape else 1.0)

_orient(doc.add_section(WD_SECTION.NEW_PAGE), landscape=True)
# Figure 3a/3b — sequence split into request-path + telemetry/operability so each half
# has fewer lifelines and reads large; both on the landscape page.
figure(DIAGRAM_SEQ1, 9.4, [
    ("Figure 3a — Sequence, Part 1 (the oracle round): trigger → aggregator fans out to three "
     "oracle-nodes → data-feed-adapter → Alpaca, medianized into a signed answer. A trace_id is "
     "created and propagated (W3C context) across every hop.", False, True, MUTE),
])
para("")
figure(DIAGRAM_SEQ2, 9.4, [
    ("Figure 3b — Sequence, Part 2 (telemetry + operability): PUSH plane = OTLP spans/logs/metrics "
     "(all carry trace_id); PULL plane = vmagent scrape → remote_write; the fused CDC branch; rule "
     "evaluation → Alertmanager → email (alert written back to VictoriaLogs); and Grafana querying "
     "all three stores.", False, True, MUTE),
])
_orient(doc.add_section(WD_SECTION.NEW_PAGE), landscape=False)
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

doc.add_heading("3.2 Platform, CNI, and GitOps", level=2)
rich([("Cilium", True, False, None),
      (" provides the CNI, a sidecar-free L7 service mesh, the Gateway API ingress "
       "(Envoy-based), and Hubble for eBPF network-flow visibility. ", False, False, None),
      ("ArgoCD", True, False, None),
      (" reconciles all workloads from Git; drift is reverted automatically. The GitOps Bridge "
       "seam (see 3.1) has one wrinkle to resolve — the CNI bootstrap paradox: a CNI-less "
       "cluster cannot schedule ArgoCD, so Cilium is seeded first, after which ArgoCD adopts "
       "and manages it as an early sync-wave.", False, False, None)])
rich([("What eBPF buys here is a network plane, not traces. ", True, False, None),
      ("vmagent scrapes Hubble's L7 HTTP metrics (hubble_http_requests_total and the "
       "request-duration histogram) for RED per workload with no app instrumentation, plus "
       "hubble_drop_total by reason and flow verdicts. A dedicated Hubble dashboard shows the "
       "L7 NetworkPolicy denial as a 403 and the adapter's injected faults as 503s at the "
       "network layer, which OTel alone cannot see. Distributed traces stay with OTel; "
       "exemplars link the Hubble latency histogram back to Tempo. This payoff is what "
       "justifies Cilium's extra bootstrap step; without an actionable network plane, a plain "
       "CNI with kube-proxy would be simpler to operate.", False, False, None)])

doc.add_heading("3.3 Data persistence", level=2)
para("Every stateful store is PersistentVolume-backed via local-path-provisioner: "
     "VictoriaMetrics, VictoriaLogs, Tempo, Alertmanager, MinIO, and Postgres. Telemetry "
     "history survives pod restarts; a script (proof-persistence.sh) demonstrates this by "
     "deleting the VictoriaMetrics pod and confirming historical data is intact after it "
     "restarts.")

doc.add_heading("3.4 Sample workload — MiniOracle", level=2)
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

doc.add_heading("3.5 Data pipeline (bonus: fused CDC path)", level=2)
para("Each oracle answer is written to Postgres; Debezium (in Kafka Connect) captures the change "
     "and publishes to Kafka; an Iceberg sink writes parquet rows to MinIO (S3-compatible), "
     "catalogued by an Iceberg REST catalog. This turns operational events into queryable "
     "analytics data and exercises a second class of observability signals — CDC replication-slot "
     "lag, consumer lag, and connector health.")

# ===========================================================================
# 5. KEY DECISIONS
# ===========================================================================
# ===========================================================================
# 5. OPERABILITY
# ===========================================================================
doc.add_heading("4. Operability", level=1)
doc.add_heading("4.1 Health checks", level=2)
para("Every service exposes liveness/readiness probes; ArgoCD reports sync/health per "
     "application. task verify asserts all five telemetry planes plus the CDC path end-to-end.")
doc.add_heading("4.2 Alert rules (vmalert)", level=2)
para("The alerts are symptom-based: they page on what a consumer of the oracle would feel, "
     "not on internal causes. That keeps the set small, actionable, and resistant to fatigue "
     "(Google SRE's golden signals; Rob Ewaschuk's rule that a page must be urgent, actionable, "
     "and user-visible). For an oracle the user-facing SLIs are freshness, quorum, and "
     "correctness. Those are the same properties a production data feed such as Chainlink "
     "defines health by: a heartbeat (maximum staleness) and a deviation threshold. Our rules "
     "encode exactly those.")
table(
    ["Alert", "Condition", "Signal / why this metric", "Severity"],
    [
        ["FeedStale", "no completed round in 60s",
         "Freshness SLI — the feed heartbeat. A stale price is more dangerous than a wrong one: "
         "consumers act on data they believe is live. Directly user-facing, so it pages.", "critical"],
        ["TooFewNodes", "responding nodes < quorum",
         "Redundancy / saturation of the consensus set. Below quorum the median is untrustworthy; "
         "this leads FeedStale, giving an operator time before the symptom lands.", "warning"],
        ["PriceDeviationSpike", "round deviation > 5%",
         "Correctness SLI — the feed deviation threshold. Wide inter-node disagreement flags a bad "
         "or manipulated source. The 5% band mirrors how a real feed decides to update.", "warning"],
        ["AdapterErrorRateHigh", "fetch error ratio > 0.2 over 2m",
         "Errors golden signal (RED) on the upstream dependency. Rising adapter errors predict "
         "staleness, so this catches the cause before FeedStale becomes the symptom.", "warning"],
        ["AppDown", "up{ns=minioracle} == 0 for 2m",
         "Availability floor — a scraped app pod is unreachable or crash-looping. The most basic "
         "'is it running?' signal, and user-facing (no aggregator, no answers).", "critical"],
        ["OracleMetricsAbsent", "absent(oracle_feed_staleness_seconds) for 2m",
         "Guards the FeedStale blind spot: if the aggregator dies, its metrics vanish and a "
         "max()/ratio rule can no longer fire — absent() catches exactly that.", "critical"],
        ["TargetDown", "up{ns in app/obs/datalake} == 0 for 5m",
         "Catch-all for any workload scrape target down that a named rule below does not cover. "
         "Warning — a leading indicator, not always directly user-facing.", "warning"],
        ["PostgresDown", "pg_up == 0 for 2m",
         "CDC source down — postgres_exporter cannot reach Postgres, so the fused CDC pipeline "
         "has no source.", "critical"],
        ["KafkaDown", "up{job=kafka} == 0 for 3m",
         "CDC backbone down — the Strimzi broker is unreachable; streaming and CDC halt.", "critical"],
        ["KafkaConnectDown", "up{job=kafka-connect} == 0 for 3m",
         "Debezium + Iceberg sink down — CDC capture/sink stalls even if Kafka is healthy.", "critical"],
        ["Watchdog", "always firing — vector(1)",
         "Meta-monitoring heartbeat. Its presence proves rule-eval to Alertmanager works; its "
         "absence is what the dead-man's-switch detects (4.4).", "meta"],
    ],
    widths=[1.3, 1.5, 3.1, 0.8],
)
para("The availability rules are the floor beneath the domain rules. The domain rules assume the "
     "apps are up and exporting; up == 0 and absent(...) catch when they are not — including the "
     "blind spot where a crashed aggregator's series disappear, so a max()/ratio rule silently "
     "stops evaluating (a no-data result never fires). The datalake rules (Postgres, Kafka, Kafka "
     "Connect) key off up/pg_up, so they are profile-safe: in the core profile the tier is not "
     "deployed, those series are absent, and the rules stay quiet rather than false-firing.")
para("Two rules keep the set trustworthy. Every alert has a hold-down window (vmalert's for:, "
     "2m to 5m for availability) so a single scrape blip cannot page — the condition has to "
     "persist. Severity is tiered by user impact: FeedStale and AppDown are critical because the "
     "product is broken, while the leading indicators (quorum, deviation, upstream errors, other "
     "targets) are warnings that buy time to act. Latency and traffic are deliberately left on "
     "dashboards, not pages: they are diagnostic, not independently actionable, and paging on "
     "them is a classic source of alert fatigue.")
doc.add_heading("4.3 Dashboards (provisioned as code)", level=2)
for d in [
    "MiniOracle — Oracle SLIs & Alert Signals — one panel per domain/availability alert "
    "(FeedStale, TooFewNodes, PriceDeviationSpike, AdapterErrorRateHigh, AppDown) with its "
    "threshold line, round latency, source live-vs-fallback, the dead-man's-switch, and a "
    "firing-alerts table. The investigate-here view when an alert pages.",
    "Platform & Network Health — Hubble flows/drops, scrape targets up, pod memory.",
    "Hubble — eBPF Network & L7 — L7 HTTP RED per workload, error ratio, drops by reason, and "
    "flow verdicts; surfaces the policy 403 and injected 503s at the network layer.",
    "Gateway Ingress — request rate/latency/status by backend, plus Hubble L7 HTTP.",
    "Kafka Broker — controller, under-replicated/offline partitions, throughput.",
    "Kafka Connect / CDC — task status, sink/source rates, consumer lag.",
    "Postgres / CDC Source — including replication-slot lag, the primary CDC SLI.",
]:
    bullet(d)
doc.add_heading("4.4 Notifications and the dead-man's-switch", level=2)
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
# 7. ALTERNATIVES CONSIDERED
# ===========================================================================
doc.add_heading("5. Alternatives Considered", level=1)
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
doc.add_heading("6. Drawbacks, Risks, and Mitigations", level=1)
table(
    ["Risk / drawback", "Likelihood", "Impact", "Mitigation"],
    [
        ["Resource footprint — the full stack is heavy for a laptop.", "Medium", "Medium",
         "A profile toggle gates the heavy datalake tier: task up PROFILE=core (default, ~6–8 GB) "
         "runs only observability + apps; PROFILE=full adds the CDC/analytics tier (~12–16 GB)."],
        ["Vendor concentration — metrics + logs on the VictoriaMetrics ecosystem.", "Low", "Medium",
         "Open-source, permissive licence, Prometheus-compatible; exit cost is low (PromQL + instrumentation are portable)."],
        ["Local ≠ production — behaviour can differ from a clustered deployment.", "Medium", "Low",
         "Design maps 1:1 to managed/clustered equivalents; a follow-on production RFC covers the deltas."],
        ["Trace/log volume at scale — no sampling configured locally.", "Low", "Medium",
         "Acceptable at demo scale; sampling is an explicit production open question (§9)."],
        ["Learning curve — Cilium/eBPF, GitOps, VM ecosystem are new to some teams.", "Medium", "Low",
         "One-command bring-up; dashboards/alerts as a shared library; piloted, additive adoption."],
    ],
    widths=[2.5, 0.9, 0.7, 2.5])

# ===========================================================================
# 10. SECURITY CONSIDERATIONS
# ===========================================================================
doc.add_heading("7. Security Considerations", level=1)
for s in [
    "Network policy: a Cilium L7 policy restricts the data-feed-adapter — only oracle-node may "
    "call it, and only GET /price; unauthorized verbs are rejected at L7 and unlabeled pods are "
    "dropped at L3. This demonstrates the sidecar-free mesh as an enforcement point.",
    "Secrets: external API credentials are encrypted at rest in git with sops/age and decrypted in "
    "the ArgoCD sync loop via KSOPS (a kustomize exec plugin in the repo-server) — plaintext never "
    "touches the repo, images, or logs. The age private key is the out-of-band secret zero (never "
    "committed); a clone without it deploys a placeholder and the app degrades gracefully, since the "
    "adapter's secretKeyRef is marked optional. So the secret pipeline is reproducible without the "
    "real credentials being reproducible.",
    "Blast radius: this is a local platform; there is no ingress to the public internet beyond the "
    "outbound market-data API call. UIs are reached through the Cilium Gateway (host-mapped) or "
    "port-forward.",
    "Meta-monitoring isolation: the dead-man's-switch monitor is independent of the alerting stack, "
    "so a compromised or broken component cannot silently blind it.",
]:
    bullet(s)

# ===========================================================================
# 10. SUCCESS CRITERIA (DEFINITION OF DONE)
# ===========================================================================
doc.add_heading("8. Success Criteria (Definition of Done)", level=1)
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
# ===========================================================================
# 13. OPEN QUESTIONS
# ===========================================================================
doc.add_heading("9. Open Questions", level=1)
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
