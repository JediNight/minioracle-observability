#!/usr/bin/env python3
"""Generate the MiniOracle local-observability design deck (.pptx).

Run: uv run --with python-pptx python3 docs/slides/gen_deck.py
Output: docs/slides/minioracle-local-observability.pptx
"""
import os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DIAGRAM = os.path.join(REPO, "docs/diagrams/architecture-local.png")
DIAGRAM_CONTEXT = os.path.join(REPO, "docs/diagrams/architecture-local-context.png")
DIAGRAM_SEQ = os.path.join(REPO, "docs/diagrams/architecture-local-sequence.png")
DIAGRAM_DEPLOY = os.path.join(REPO, "docs/diagrams/architecture-deploy-bootstrap.png")
OUT = os.path.join(HERE, "minioracle-local-observability.pptx")

# ---- palette ---------------------------------------------------------------
INK      = RGBColor(0x14, 0x1B, 0x2E)  # near-black navy
PAPER    = RGBColor(0xF6, 0xF8, 0xFB)  # off-white
CARD     = RGBColor(0xFF, 0xFF, 0xFF)
ACCENT   = RGBColor(0xE1, 0x2D, 0x39)  # VictoriaMetrics red
ACCENT2  = RGBColor(0x18, 0x8A, 0x8A)  # teal
MUTE     = RGBColor(0x5A, 0x66, 0x78)  # slate
LINE     = RGBColor(0xD8, 0xDE, 0xE7)
WHITE    = RGBColor(0xFF, 0xFF, 0xFF)
GREEN    = RGBColor(0x1E, 0x88, 0x4E)
ORANGE   = RGBColor(0xC7, 0x6A, 0x11)
PURPLE   = RGBColor(0x6B, 0x3F, 0xA0)

SW, SH = Inches(13.333), Inches(7.5)  # 16:9

prs = Presentation()
prs.slide_width = SW
prs.slide_height = SH
BLANK = prs.slide_layouts[6]


def bg(slide, color):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = color


def rect(slide, x, y, w, h, color, line=None):
    from pptx.enum.shapes import MSO_SHAPE
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
    sh.fill.solid(); sh.fill.fore_color.rgb = color
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line; sh.line.width = Pt(0.75)
    sh.shadow.inherit = False
    return sh


def txt(slide, x, y, w, h, runs, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
        space_after=6, line_spacing=1.06):
    """runs: list of paragraphs; each paragraph = list of (text, size, color, bold, italic)."""
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        p.line_spacing = line_spacing
        for (t, sz, col, bold, ital) in para:
            r = p.add_run(); r.text = t
            r.font.size = Pt(sz); r.font.color.rgb = col
            r.font.bold = bold; r.font.italic = ital
            r.font.name = "Calibri"
    return tb


def header(slide, kicker, title, num):
    """Standard content-slide header: accent bar, kicker, title, slide number."""
    rect(slide, 0, 0, SW, Inches(1.25), INK)
    rect(slide, Inches(0.55), Inches(0.30), Inches(0.09), Inches(0.62), ACCENT)
    txt(slide, Inches(0.8), Inches(0.20), Inches(11.6), Inches(0.35),
        [[(kicker, 12, RGBColor(0xC7,0xD0,0xDE), True, False)]])
    txt(slide, Inches(0.8), Inches(0.48), Inches(11.6), Inches(0.6),
        [[(title, 26, WHITE, True, False)]])
    txt(slide, Inches(12.4), Inches(0.5), Inches(0.7), Inches(0.4),
        [[(str(num), 12, RGBColor(0x8A,0x96,0xA8), False, False)]], align=PP_ALIGN.RIGHT)


def bullet(text, sub=False, color=None, bold_lead=None):
    """Build a paragraph (list of runs) for a bullet line."""
    dot = "–  " if sub else "▸  "
    col = color or (MUTE if sub else INK)
    runs = [(dot, 13, ACCENT2 if not sub else MUTE, True, False)]
    if bold_lead:
        runs.append((bold_lead, 14 if not sub else 12.5, INK, True, False))
        runs.append((text, 14 if not sub else 12.5, col, False, False))
    else:
        runs.append((text, 14 if not sub else 12.5, col, False, False))
    return runs


def card(slide, x, y, w, h, title, title_col, lines):
    rect(slide, x, y, w, h, CARD, line=LINE)
    rect(slide, x, y, w, Inches(0.06), title_col)
    inner = []
    inner.append([(title, 13, title_col, True, False)])
    for ln in lines:
        inner.append(ln)
    txt(slide, x + Inches(0.18), y + Inches(0.16), w - Inches(0.36), h - Inches(0.3),
        inner, space_after=4)


# ===========================================================================
# 1 — TITLE
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, INK)
rect(s, 0, Inches(4.55), SW, Inches(0.06), ACCENT)
txt(s, Inches(0.9), Inches(1.5), Inches(11.5), Inches(0.4),
    [[("END-TO-END OBSERVABILITY PIPELINE  ·  METRICS · LOGS · TRACES", 14, ACCENT2, True, False)]])
txt(s, Inches(0.85), Inches(2.1), Inches(11.6), Inches(1.6),
    [[("MiniOracle", 60, WHITE, True, False)],
     [("A complete local observability pipeline", 30, RGBColor(0xC7,0xD0,0xDE), False, False)]],
    space_after=6)
txt(s, Inches(0.9), Inches(4.8), Inches(11.5), Inches(1.6),
    [[("Built VictoriaMetrics-forward — for a team evaluating a move off the "
       "Prometheus-centred Grafana stack.", 16, RGBColor(0xAE,0xB9,0xCA), False, False)],
     [("VictoriaMetrics · VictoriaLogs · Tempo · Grafana · OpenTelemetry · vmagent · "
       "Cilium/Hubble · Kafka/Debezium/Iceberg", 12.5, MUTE, False, True)]],
    space_after=10)
txt(s, Inches(0.9), Inches(6.7), Inches(11.5), Inches(0.4),
    [[("Runs entirely on a local machine — KIND · Terraform · ArgoCD GitOps · one command (task up)",
       12, RGBColor(0x8A,0x96,0xA8), False, False)]])

# ===========================================================================
# 2 — THE BRIEF & APPROACH
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "CONTEXT", "The brief, and the approach", 2)
txt(s, Inches(0.8), Inches(1.5), Inches(11.7), Inches(0.7),
    [[("Design a complete ", 15, INK, False, False),
      ("local", 15, ACCENT, True, False),
      (" observability pipeline that ingests and stores metrics, logs, and traces "
       "from applications — reflecting strong judgment in architecture, tooling, and "
       "operational best practices.", 15, INK, False, False)]])
y = Inches(2.5)
col_w = Inches(3.83); gap = Inches(0.2)
card(s, Inches(0.8), y, col_w, Inches(3.9), "WHAT THE BRIEF ASKS", ACCENT2, [
    bullet("Local Kubernetes environment", ),
    bullet("Data persisted via PersistentVolumes"),
    bullet("Receive telemetry via OTLP + Prometheus scraping"),
    bullet("Three logical pipelines: metrics, logs, traces"),
    bullet("Dataflow diagrams (context + sequence)"),
    bullet("Operability signals: health, alerting, dashboards, logs"),
    bullet("Bonus: a working proof-of-concept"),
])
card(s, Inches(0.8)+col_w+gap, y, col_w, Inches(3.9), "THE APPROACH", ACCENT, [
    bullet("", bold_lead="KIND cluster", ),
    bullet("provisioned by Terraform, managed by ArgoCD GitOps", sub=True),
    bullet("", bold_lead="VictoriaMetrics-forward", ),
    bullet("VM + VictoriaLogs + Tempo replace a Grafana/Prometheus stack", sub=True),
    bullet("", bold_lead="A realistic telemetry source", ),
    bullet("MiniOracle — a toy decentralized oracle network", sub=True),
    bullet("", bold_lead="Both ingestion paths", ),
    bullet("OTLP push AND Prometheus pull (vmagent)", sub=True),
])
card(s, Inches(0.8)+2*(col_w+gap), y, col_w, Inches(3.9), "THE MIGRATION THESIS", PURPLE, [
    bullet("Keep the interface —", bold_lead=""),
    bullet("Prometheus scrape model, PromQL, remote-write, dashboards-as-code", sub=True),
    bullet("Shed the cost —", bold_lead=""),
    bullet("a fraction of Prometheus's memory / disk footprint", sub=True),
    bullet("Gain scale —", bold_lead=""),
    bullet("clustered mode scales ingest / storage / query independently", sub=True),
    [( "", 6, INK, False, False)],
    [("“Same ergonomics, lighter, horizontally scalable.”", 12.5, PURPLE, False, True)],
])

# ===========================================================================
# 3 — MINIORACLE (the telemetry source)
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "THE TELEMETRY SOURCE", "MiniOracle — why an oracle network?", 3)
txt(s, Inches(0.8), Inches(1.5), Inches(11.7), Inches(1.1),
    [[("A toy ", 15, INK, False, False),
      ("decentralized oracle network (DON)", 15, ACCENT, True, False),
      (" — Chainlink-style. An ", 15, INK, False, False),
      ("aggregator", 15, INK, True, False),
      (" fans a price request out to three ", 15, INK, False, False),
      ("oracle-node", 15, INK, True, False),
      (" replicas; each calls a ", 15, INK, False, False),
      ("data-feed-adapter", 15, INK, True, False),
      (" that fetches a live crypto price (Alpaca); the aggregator medianizes the "
       "responses into a signed answer.", 15, INK, False, False)]])
rect(s, Inches(0.8), Inches(3.0), Inches(11.7), Inches(1.15), INK)
txt(s, Inches(1.0), Inches(3.05), Inches(11.3), Inches(1.05),
    [[("load  →  aggregator  →  oracle-node ×3  →  data-feed-adapter  →  Alpaca Crypto API",
       18, WHITE, True, False)],
     [("each round emits:  a distributed trace · business metrics · structured logs · "
       "network flows · a durable analytics row", 12.5, RGBColor(0xC7,0xD0,0xDE), False, True)]],
    anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
txt(s, Inches(0.8), Inches(4.55), Inches(11.7), Inches(2.4),
    [bullet("The point is not the oracle.", bold_lead=""),
     [("   It is that ", 14, MUTE, False, False),
      ("one oracle round exercises every observability plane at once", 14, ACCENT, True, False),
      (" — which makes the pipeline easy to demonstrate and easy to reason about.", 14, MUTE, False, False)],
     [("", 8, INK, False, False)],
     bullet("Domain-meaningful SLIs, not synthetic noise:", bold_lead=""),
     bullet("oracle_price · oracle_round_deviation_pct · oracle_nodes_responded · "
            "oracle_feed_staleness_seconds · adapter fetch latency/errors", sub=True),
     bullet("Real external dependency:", bold_lead=""),
     bullet("the Alpaca API call is an auto-instrumented child span — real vendor latency "
            "is observable; fault injection + graceful fallback are built in", sub=True)],
    space_after=5)

# ===========================================================================
# 4 — ARCHITECTURE (diagram)
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "ARCHITECTURE", "One Cilium-native KIND cluster", 4)
# landscape context diagram (aspect ~1.21): place large on the left, callouts right
img_h = Inches(5.35)
img_w = Emu(int(img_h * 1.21))
s.shapes.add_picture(DIAGRAM_CONTEXT, Inches(0.5), Inches(1.55), height=img_h)
txt(s, Inches(0.5), Inches(6.95), img_w, Inches(0.45),
    [[("Green = OTLP push · orange = Prometheus pull · gray = dashboards · "
       "firebrick = alerting · purple = CDC → MinIO", 9.5, MUTE, False, True)]])
lx = Inches(0.5) + img_w + Inches(0.3)
lw = SW - lx - Inches(0.45)
txt(s, lx, Inches(1.6), lw, Inches(5.6),
    [[("Three namespaces, GitOps-managed", 14, INK, True, False)],
     bullet("minioracle —", bold_lead=""),
     bullet("3 oracle apps (oracle-node a StatefulSet w/ stable identity)", sub=True),
     bullet("observability —", bold_lead=""),
     bullet("OTel Collector + log DaemonSet + vmagent; VM, VictoriaLogs, "
            "Tempo (PV-backed); Grafana, vmalert, Alertmanager, Mailpit", sub=True),
     bullet("datalake —", bold_lead=""),
     bullet("Postgres → Debezium/Kafka → Iceberg → MinIO", sub=True),
     [("", 5, INK, False, False)],
     [("Platform / CNI", 14, INK, True, False)],
     bullet("Cilium — CNI, sidecar-free L7 mesh, Gateway API, Hubble", sub=True),
     bullet("Terraform seeds Cilium → ArgoCD → App-of-ApplicationSets", sub=True),
     [("", 5, INK, False, False)],
     [("Full component-level detail:", 11, MUTE, True, True)],
     [("docs/diagrams/architecture-local.png", 10, ACCENT2, False, False)],
     ],
    space_after=3)

# ===========================================================================
# 5 — THREE PIPELINES
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "THE THREE LOGICAL PIPELINES", "Metrics, logs, traces — push and pull", 5)
y = Inches(1.55); h = Inches(1.65); x = Inches(0.8); w = Inches(11.7)
card(s, x, y, w, h, "METRICS", ACCENT, [
    [("PULL (primary): ", 12.5, ACCENT, True, False),
     ("vmagent service-discovers and scrapes /metrics from apps, Kafka & Postgres, then "
      "remote_writes to VictoriaMetrics — the drop-in Prometheus replacement, and the heart "
      "of the migration story.", 12.5, INK, False, False)],
    [("PUSH: ", 12.5, ACCENT2, True, False),
     ("app OTLP metrics via the OTel Collector are also accepted.", 12.5, MUTE, False, False)],
])
y = y + h + Inches(0.18)
card(s, x, y, w, h, "LOGS", ACCENT2, [
    [("PUSH: ", 12.5, ACCENT2, True, False),
     ("apps emit OTLP logs; an OTel log-agent DaemonSet tails every pod's stdout — both flow "
      "through the Collector gateway into VictoriaLogs.", 12.5, INK, False, False)],
    [("Correlation: ", 12.5, PURPLE, True, False),
     ("each log line carries the trace_id, so Grafana pivots trace → logs in one click.", 12.5, MUTE, False, False)],
])
y = y + h + Inches(0.18)
card(s, x, y, w, h, "TRACES", PURPLE, [
    [("PUSH: ", 12.5, PURPLE, True, False),
     ("apps emit OTLP spans → Collector → Tempo (local filesystem backend). A round is one "
      "distributed trace: aggregator → oracle-node → data-feed-adapter → Alpaca.", 12.5, INK, False, False)],
    [("Why both push and pull? ", 12.5, INK, True, False),
     ("pull gives central control of cardinality, relabeling & discovery (what a Prometheus shop "
      "runs); push suits event streams. Supporting both fits existing instrumentation without a rewrite.",
      12.5, MUTE, False, False)],
])

# ===========================================================================
# 6 — ONE ROUND, FIVE PLANES
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, INK)
rect(s, Inches(0.55), Inches(0.55), Inches(0.09), Inches(0.62), ACCENT)
txt(s, Inches(0.8), Inches(0.45), Inches(11.6), Inches(0.4),
    [[("THE PAYOFF", 12, RGBColor(0xC7,0xD0,0xDE), True, False)]])
txt(s, Inches(0.8), Inches(0.72), Inches(11.6), Inches(0.6),
    [[("One oracle round, observed five ways", 26, WHITE, True, False)]])
planes = [
    ("TRACE", "Tempo", "aggregator → oracle-node → data-feed-adapter, with the Alpaca call as a child span", ACCENT),
    ("METRICS", "VictoriaMetrics", "the round's oracle_price and SLIs, scraped by vmagent", ACCENT2),
    ("LOGS", "VictoriaLogs", "a structured round log carrying the trace_id", PURPLE),
    ("NETWORK", "Hubble / eBPF", "L3–L7 flows between the services — no app instrumentation", GREEN),
    ("ANALYTICS", "Iceberg on MinIO", "the answer becomes a durable parquet row via CDC", ORANGE),
]
cw = Inches(2.28); gap = Inches(0.09); x0 = Inches(0.8); yy = Inches(1.8); ch = Inches(3.1)
for i,(tag,store,desc,col) in enumerate(planes):
    cx = x0 + i*(cw+gap)
    rect(s, cx, yy, cw, ch, RGBColor(0x1E,0x27,0x3D), line=RGBColor(0x2C,0x37,0x52))
    rect(s, cx, yy, cw, Inches(0.5), col)
    txt(s, cx, yy+Inches(0.02), cw, Inches(0.46), [[(tag,13,WHITE,True,False)]],
        align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    txt(s, cx+Inches(0.15), yy+Inches(0.65), cw-Inches(0.3), ch-Inches(0.8),
        [[(store,15,WHITE,True,False)],[("",6,WHITE,False,False)],
         [(desc,12,RGBColor(0xC0,0xC9,0xDA),False,False)]], space_after=4)
rect(s, Inches(0.8), Inches(5.35), Inches(11.7), Inches(1.15), RGBColor(0x2A,0x12,0x14))
txt(s, Inches(1.0), Inches(5.42), Inches(11.3), Inches(1.0),
    [[("And when a price deviates too far…", 14, RGBColor(0xF0,0xB4,0xB8), True, False)],
     [("PriceDeviationSpike fires  vmalert → Alertmanager → email (Mailpit) + webhook — and the "
       "alert is itself queryable back in VictoriaLogs.", 13.5, WHITE, False, False)]],
    anchor=MSO_ANCHOR.MIDDLE)

# ===========================================================================
# 7 — RATIONALE
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "DESIGN RATIONALE", "Why these tools", 7)
y=Inches(1.5); cw=Inches(5.75); ch=Inches(2.6); gx=Inches(0.8); gap=Inches(0.2)
card(s, gx, y, cw, ch, "VICTORIAMETRICS OVER PROMETHEUS", ACCENT, [
    bullet("Keeps the scrape model, PromQL, and remote-write — but ~a fraction of the "
           "memory and disk footprint."),
    bullet("Clustered mode scales ingest, storage, and query independently (production)."),
    bullet("MetricsQL is a PromQL superset — existing queries and dashboards keep working."),
])
card(s, gx+cw+gap, y, cw, ch, "VICTORIALOGS & TEMPO", ACCENT2, [
    bullet("VictoriaLogs pairs naturally with VM (same ops model, LogsQL beside PromQL); "
           "far lighter than ELK."),
    bullet("Tempo: cheap object-storage backend, trace→logs correlation via trace_id, "
           "no sampling infra at demo scale."),
])
y=y+ch+gap
card(s, gx, y, cw, ch, "CILIUM / HUBBLE — 2ND PLANE", PURPLE, [
    bullet("OTel gives application truth; Hubble's eBPF flow logs give network truth."),
    bullet("Together they answer the question responders actually ask:"),
    bullet("“is it the app or the network?” — without hand-instrumenting the network.", sub=True),
])
card(s, gx+cw+gap, y, cw, ch, "EVERYTHING AS CODE", GREEN, [
    bullet("Dashboards via the Terraform grafana provider — version-controlled, reviewable."),
    bullet("Alert rules in vmalert; state written back to VM (survives restarts); "
           "alert events land in VictoriaLogs — actionable and auditable."),
])

# ===========================================================================
# 8 — OPERABILITY
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "OPERABILITY SIGNALS", "Health · alerts · dashboards · logs", 8)
y=Inches(1.5)
card(s, Inches(0.8), y, Inches(5.75), Inches(2.75), "ALERT RULES  (vmalert · group minioracle)", ACCENT, [
    [("FeedStale", 12.5, INK, True, False), ("  — no completed round in 60s", 12.5, MUTE, False, False),
     ("   critical", 11, ACCENT, True, False)],
    [("TooFewNodes", 12.5, INK, True, False), ("  — responding nodes < quorum", 12.5, MUTE, False, False),
     ("   warning", 11, ORANGE, True, False)],
    [("PriceDeviationSpike", 12.5, INK, True, False), ("  — round deviation > 5%", 12.5, MUTE, False, False),
     ("   warning", 11, ORANGE, True, False)],
    [("AdapterErrorRateHigh", 12.5, INK, True, False), ("  — fetch error ratio > 0.2 / 2m", 12.5, MUTE, False, False),
     ("   warning", 11, ORANGE, True, False)],
    [("Watchdog", 12.5, INK, True, False), ("  — always firing (dead-man's-switch)", 12.5, MUTE, False, False),
     ("   meta", 11, PURPLE, True, False)],
])
card(s, Inches(0.8)+Inches(5.95), y, Inches(5.75), Inches(2.75), "DASHBOARDS  (provisioned as code)", ACCENT2, [
    bullet("Platform & Network Health", bold_lead=""),
    bullet("Hubble flows/drops, scrape targets up, pod memory", sub=True),
    bullet("Gateway Ingress", bold_lead=""),
    bullet("request/latency/status by backend + Hubble L7 HTTP", sub=True),
    bullet("Kafka Broker · Kafka Connect/CDC · Postgres/CDC", bold_lead=""),
    bullet("controller health, consumer lag, replication-slot lag (the CDC SLI)", sub=True),
])
y=y+Inches(2.95)
card(s, Inches(0.8), y, Inches(11.7), Inches(1.85), "HEALTH & VERIFICATION", GREEN, [
    [("Every service exposes liveness/readiness probes; ArgoCD reports sync/health per app. ",
      13, INK, False, False),
     ("task verify", 13, GREEN, True, False),
     (" asserts all five planes plus the CDC path end-to-end; ", 13, INK, False, False),
     ("proof-persistence.sh", 13, GREEN, True, False),
     (" kills the VictoriaMetrics pod to prove PersistentVolume-backed history survives.",
      13, INK, False, False)],
    [("Service logs: ", 12.5, MUTE, True, False),
     ("all component stdout is shipped into VictoriaLogs, queryable in Grafana and correlated "
      "to traces by trace_id.", 12.5, MUTE, False, False)],
])

# ===========================================================================
# 9 — ALERTING DEEP DIVE (email + dead-man's-switch)
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "ALERTING — CLOSING THE LOOP", "Notifications, and watching the watcher", 9)
y=Inches(1.5)
card(s, Inches(0.8), y, Inches(5.75), Inches(2.35), "EMAIL NOTIFICATIONS  (Mailpit)", ACCENT2, [
    bullet("Alertmanager's SMTP smarthost points at Mailpit — a local SMTP catcher + web UI."),
    bullet("Real alerts fan out to BOTH the webhook sink AND email; every firing/resolved "
           "alert lands as a browsable message."),
    bullet("A realistic, inspectable notification path — with no external mail provider.", sub=True),
])
card(s, Inches(0.8)+Inches(5.95), y, Inches(5.75), Inches(2.35), "DEAD-MAN'S-SWITCH", ACCENT, [
    bullet("An always-firing Watchdog alert heartbeats an independent heartbeat-monitor "
           "(its own pod — not part of vmalert/Alertmanager)."),
    bullet("If the heartbeat stops for >90s, the switch trips: a loud log, a distinct "
           "email, and deadmanswitch_tripped = 1."),
    bullet("The only thing that catches a dead alerting pipeline — because a dead pipeline "
           "produces silence, invisible to threshold alerts.", sub=True),
])
y=y+Inches(2.55)
rect(s, Inches(0.8), y, Inches(11.7), Inches(1.7), INK)
txt(s, Inches(1.0), y+Inches(0.14), Inches(11.3), Inches(1.5),
    [[("The cardinal rule of meta-monitoring", 14, RGBColor(0xF3,0xC6,0xC9), True, False)],
     [("The monitor of the observability stack must not depend on the stack it monitors. ",
       13.5, WHITE, False, False),
      ("Live demo: delete Alertmanager for >90s → the dead-man's-switch fires an email to your "
       "inbox and flips the metric — proving the failure of the alerting pipeline is itself alerted.",
       13.5, RGBColor(0xC7,0xD0,0xDE), False, False)]],
    anchor=MSO_ANCHOR.MIDDLE)

# ===========================================================================
# 10 — RELIABILITY / REPEATABILITY / OPERABILITY
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "RELIABILITY · REPEATABILITY · OPERABILITY", "Reproducible from zero, self-healing after", 10)
y=Inches(1.55); cw=Inches(3.83); ch=Inches(4.0); gx=Inches(0.8); gap=Inches(0.2)
card(s, gx, y, cw, ch, "REPEATABLE", ACCENT2, [
    bullet("task up", bold_lead=""),
    bullet("kind create → Terraform (Cilium seed → ArgoCD) → build/load images → GitOps sync",
           sub=True),
    bullet("The CNI bootstrap paradox is handled:", bold_lead=""),
    bullet("a CNI-less cluster can't schedule ArgoCD, so Cilium is seeded first, then ArgoCD "
           "adopts it as an early sync-wave", sub=True),
    bullet("Pinned tool + chart versions; one command from bare Docker to a running stack."),
])
card(s, gx+cw+gap, y, cw, ch, "RELIABLE", ACCENT, [
    bullet("GitOps self-healing:", bold_lead=""),
    bullet("ArgoCD continuously reconciles desired state; drift is reverted", sub=True),
    bullet("PersistentVolume-backed:", bold_lead=""),
    bullet("VictoriaMetrics, VictoriaLogs, Tempo, Alertmanager, MinIO, Postgres — history "
           "survives pod restarts", sub=True),
    bullet("Proven, not claimed:", bold_lead=""),
    bullet("proof-persistence.sh kills the VM pod and shows the data survived", sub=True),
])
card(s, gx+2*(cw+gap), y, cw, ch, "OPERABLE", GREEN, [
    bullet("Single pane:", bold_lead=""),
    bullet("Grafana over VM/VL/Tempo/Hubble via the Cilium Gateway", sub=True),
    bullet("Two observability planes:", bold_lead=""),
    bullet("application (OTel) + network (Hubble/eBPF)", sub=True),
    bullet("Meta-monitored:", bold_lead=""),
    bullet("the stack scrapes itself; a dead-man's-switch guards the alerting path", sub=True),
    bullet("task verify — one command asserts the whole system end-to-end."),
])

# ===========================================================================
# 11 — DATAFLOW SEQUENCE
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "DATAFLOW — SEQUENCE", "One oracle round, end to end", 11)
img_h = Inches(5.15)
img_w = Emu(int(img_h * (2352 / 1284)))
s.shapes.add_picture(DIAGRAM_SEQ, Emu(int((SW - img_w) / 2)), Inches(1.5), height=img_h)
txt(s, Inches(0.6), Inches(6.85), SW - Inches(1.2), Inches(0.5),
    [[("PUSH = OTLP spans/logs/metrics (all carry trace_id) · PULL = vmagent scrape → remote_write · "
       "rule eval → Alertmanager → email (alert written back to VictoriaLogs) · Grafana = single pane.",
       10.5, MUTE, False, True)]], align=PP_ALIGN.CENTER)

# ===========================================================================
# 12 — DEPLOYMENT / BOOTSTRAP
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, PAPER)
header(s, "DEPLOYMENT — REPRODUCIBLE FROM ZERO", "Terraform seed → ArgoCD sync waves", 12)
img_h = Inches(5.4)
img_w = Emu(int(img_h * (2352 / 2325)))
s.shapes.add_picture(DIAGRAM_DEPLOY, Inches(0.5), Inches(1.5), height=img_h)
lx = Inches(0.5) + img_w + Inches(0.35)
lw = SW - lx - Inches(0.45)
txt(s, lx, Inches(1.6), lw, Inches(5.6),
    [[("Bootstrap solves the CNI paradox", 14, INK, True, False)],
     bullet("A CNI-less cluster can't schedule ArgoCD — Terraform seeds Cilium imperatively first", sub=True),
     bullet("ArgoCD then installs and adopts that Cilium release at wave -10", sub=True),
     [("", 6, INK, False, False)],
     [("Then GitOps converges in ordered waves", 14, INK, True, False)],
     bullet("-5 Gateway API → 0 object store → 1 observability stack", sub=True),
     bullet("2 ingress routes → 3 Kafka / Postgres → 4 Kafka Connect + apps", sub=True),
     [("", 6, INK, False, False)],
     [("Self-healing & verifiable", 14, INK, True, False)],
     bullet("ArgoCD reconciles drift continuously; task verify asserts all five planes", sub=True),
     ],
    space_after=3)

# ===========================================================================
# 13 — CLOSING
# ===========================================================================
s = prs.slides.add_slide(BLANK); bg(s, INK)
rect(s, 0, Inches(2.35), SW, Inches(0.06), ACCENT)
txt(s, Inches(0.9), Inches(1.2), Inches(11.5), Inches(1.1),
    [[("What it demonstrates", 40, WHITE, True, False)]])
txt(s, Inches(0.9), Inches(2.75), Inches(11.5), Inches(4.2),
    [bullet_ := [("▸  ", 16, ACCENT2, True, False),
      ("A complete, local, three-signal pipeline", 17, WHITE, True, False),
      (" — metrics, logs, traces — with both OTLP push and Prometheus pull.", 16, RGBColor(0xC7,0xD0,0xDE), False, False)],
     [("▸  ", 16, ACCENT2, True, False),
      ("Strong architectural judgment", 17, WHITE, True, False),
      (" — VictoriaMetrics-forward, GitOps-managed, everything-as-code, honest trade-offs.", 16, RGBColor(0xC7,0xD0,0xDE), False, False)],
     [("▸  ", 16, ACCENT2, True, False),
      ("Real operability", 17, WHITE, True, False),
      (" — health checks, dashboards, an email-notifying alert chain, and a dead-man's-switch.", 16, RGBColor(0xC7,0xD0,0xDE), False, False)],
     [("▸  ", 16, ACCENT2, True, False),
      ("A memorable through-line", 17, WHITE, True, False),
      (" — one oracle round, observed five ways, persisted as analytics data.", 16, RGBColor(0xC7,0xD0,0xDE), False, False)],
     [("", 10, WHITE, False, False)],
     [("Reliability · Repeatability · Operability — reproducible from  ", 14, MUTE, False, True),
      ("task up", 14, ACCENT2, True, False),
      (", verified by  ", 14, MUTE, False, True),
      ("task verify", 14, ACCENT2, True, False),
      (".", 14, MUTE, False, True)]],
    space_after=13)

prs.save(OUT)
print("WROTE", OUT, "|", len(prs.slides.__iter__.__self__._sldIdLst), "slides")
