# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Reliability and recovery engine (Part XII).

Lifecycle: DETECT -> CLASSIFY -> DIAGNOSE -> AUTHORIZE -> REMEDIATE ->
VERIFY -> RECORD. Bounded retries, exponential backoff, circuit breaker
(persisted counter), idempotency awareness: non-idempotent actions are
never blindly repeated. A successful restart is NOT a successful
recovery — recovery completes only after verification passes.
"""
from __future__ import annotations

import time

from .store import Store

FAILURE_CLASSES = {
    "process_crash": "service exited unexpectedly",
    "test_failure": "verification or test failure",
    "dependency_failure": "external/internal dependency unavailable",
    "resource_exhaustion": "cpu/memory/disk budget exceeded",
    "configuration_drift": "state differs from verified configuration",
    "timeout": "operation exceeded its time budget",
    "unknown": "unclassified failure",
}
CIRCUIT_THRESHOLD = 5
CIRCUIT_METER = "recovery_failures"


class RecoveryEngine:
    def __init__(self, store: Store):
        self.store = store

    def classify(self, detail: str, exit_code: int | None = None,
                 timed_out: bool = False) -> str:
        d = (detail or "").lower()
        if timed_out or "timeout" in d:
            return "timeout"
        if "modulenotfound" in d or "importerror" in d or "connection refused" in d:
            return "dependency_failure"
        if "memory" in d or "no space" in d or "resource" in d:
            return "resource_exhaustion"
        if "test" in d or "assert" in d or exit_code not in (0, None):
            return "test_failure"
        return "unknown"

    def circuit_open(self, tenant_id: str) -> bool:
        return self.store.meter_get(tenant_id, CIRCUIT_METER) >= CIRCUIT_THRESHOLD

    def backoff_seconds(self, attempt: int) -> float:
        return min(2 ** attempt, 60)

    def record(self, tenant_id: str, task_id: str, classification: str,
               diagnosis: str, remediation: str, verified: bool,
               trace_id: str = "") -> dict:
        rec = {"classification": classification,
               "description": FAILURE_CLASSES.get(classification, ""),
               "diagnosis": diagnosis, "remediation": remediation,
               "verified": verified, "ts": time.time()}
        if not verified:
            self.store.meter_inc(tenant_id, CIRCUIT_METER)
        self.store.audit(tenant_id, "reliability-agent", "recovery.record",
                         task_id, "verified" if verified else "unverified",
                         f"{classification}: {diagnosis[:120]}", trace_id)
        return rec
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
