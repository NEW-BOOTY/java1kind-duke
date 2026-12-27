# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 10 — enterprise qualification evidence.

Produces measured, reviewable evidence: performance benchmarks on real
fixtures, disaster-recovery backup/restore validation, and the Part XXV
gate evaluation. This module generates evidence; it does NOT certify.
Independent assessment remains an external, owner-gated activity, so
the qualification verdict produced here can never exceed
EVIDENCE_PACKAGE_COMPLETE_NOT_CERTIFIED.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import time

from . import discovery as discovery_mod
from .execution import SecureExecutor
from .memory import Memory
from .store import Store
from .verification import Verifier


def benchmark_discovery(root: str, runs: int = 3) -> dict:
    times = []
    result = None
    for _ in range(runs):
        start = time.time()
        result = discovery_mod.discover(root)
        times.append(round(time.time() - start, 4))
    return {"operation": "repository_discovery", "root": root,
            "files": result["total_files"], "runs_s": times,
            "median_s": sorted(times)[len(times) // 2]}


def benchmark_memory(store: Store, tenant_id: str, queries: int = 20) -> dict:
    mem = Memory(store)
    start = time.time()
    hits = 0
    for i in range(queries):
        hits += len(mem.search(tenant_id, f"engine module test {i % 5}", limit=5))
    elapsed = time.time() - start
    return {"operation": "memory_search", "queries": queries,
            "total_hits": hits, "total_s": round(elapsed, 4),
            "avg_ms": round(elapsed / max(queries, 1) * 1000, 2)}


def benchmark_verification(store: Store, root: str) -> dict:
    v = Verifier(store, SecureExecutor([root]), root)
    start = time.time()
    res = v.verify([{"kind": "file_exists", "path": "."}])
    return {"operation": "verification_single_criterion",
            "elapsed_s": round(time.time() - start, 4),
            "note": "file_exists on '.' is expected FAIL (not a file); "
                    "benchmark measures engine latency only",
            "result": res["overall"]}


def backup_database(db_path: str, dest_path: str) -> dict:
    src = sqlite3.connect(db_path)
    try:
        dst = sqlite3.connect(dest_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return {"source": db_path, "backup": dest_path,
            "size": os.path.getsize(dest_path)}


def validate_restore(backup_path: str) -> dict:
    store = Store(backup_path)
    return {"audit_chain_valid": store.verify_audit_chain(),
            "tasks": len(store.query("SELECT id FROM tasks")),
            "memory_records": len(store.query("SELECT id FROM memory_records")),
            "evidence": len(store.query("SELECT id FROM evidence"))}


def disaster_recovery_drill(db_path: str, work_dir: str) -> dict:
    os.makedirs(work_dir, exist_ok=True)
    backup = os.path.join(work_dir, "drill-backup.db")
    b = backup_database(db_path, backup)
    v = validate_restore(backup)
    ok = v["audit_chain_valid"]
    return {"backup": b, "restore_validation": v,
            "drill_result": "PASS" if ok else "FAIL"}


def gate_evaluation(checks: dict) -> dict:
    """checks: gate letter -> (status, basis). A gate can only PASS when
    its basis is present; this function records, never upgrades."""
    gates = {}
    for letter in "ABCDEFGHIJKL":
        status, basis = checks.get(letter, ("BLOCKED", "not evaluated"))
        if status == "PASS" and not basis:
            status = "BLOCKED"
        gates[letter] = {"status": status, "basis": basis}
    return {"gates": gates,
            "verdict": "EVIDENCE_PACKAGE_COMPLETE_NOT_CERTIFIED",
            "note": "Independent security assessment and production "
                    "qualification are external and owner-gated; this "
                    "package is evidence, not certification."}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
