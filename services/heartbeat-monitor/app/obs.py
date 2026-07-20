"""Structured JSON logging to stdout (mirrors the other MiniOracle services)."""

import json
import sys
import time


def log_json(**fields) -> None:
    record = {"ts": time.time(), **fields}
    print(json.dumps(record), file=sys.stdout, flush=True)
