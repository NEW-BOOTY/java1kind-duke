# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Structured logging, metrics and trace correlation (stdlib only).

Every engineering task carries a trace id linking: user request -> plan ->
authorization -> agent execution -> terminal operations -> code changes ->
tests -> verification. Logs are JSON lines; metrics are in-process counters
persisted by the store layer.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import uuid


def new_trace_id() -> str:
    return "tr-" + uuid.uuid4().hex[:16]


class Logger:
    def __init__(self, sink=None):
        self._sink = sink  # optional callable(dict)
        self._lock = threading.Lock()

    def log(self, event: str, trace_id: str = "", **fields) -> dict:
        rec = {"ts": time.time(), "event": event, "trace_id": trace_id}
        rec.update(fields)
        line = json.dumps(rec, sort_keys=True, default=str)
        with self._lock:
            print(line, file=sys.stderr, flush=True)
            if self._sink:
                try:
                    self._sink(rec)
                except Exception:
                    pass
        return rec


class Metrics:
    def __init__(self):
        self._counters: dict[str, int] = {}
        self._lock = threading.Lock()

    def inc(self, name: str, n: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + n

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._counters)


LOG = Logger()
METRICS = Metrics()
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
