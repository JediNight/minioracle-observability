"""Structured JSON logging to stdout, enriched with the active OTel trace id."""

import json
import sys
import time

from opentelemetry import trace


def current_trace_id() -> str:
    """32-hex trace id of the current span, or "" when not in a recording span."""
    ctx = trace.get_current_span().get_span_context()
    if ctx and ctx.trace_id:
        return format(ctx.trace_id, "032x")
    return ""


def log_json(**fields) -> None:
    record = {"ts": time.time(), "trace_id": current_trace_id(), **fields}
    print(json.dumps(record), file=sys.stdout, flush=True)
