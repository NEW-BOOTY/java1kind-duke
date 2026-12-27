# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 4 — autonomous reliability: health monitoring, failure
detection, bounded remediation, recovery verification.

A successful restart is NOT a successful recovery: remediation completes
only when the health check passes again, and the whole cycle is recorded
through the RecoveryEngine (DETECT -> CLASSIFY -> DIAGNOSE -> AUTHORIZE
-> REMEDIATE -> VERIFY -> RECORD).
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request

from .recovery import RecoveryEngine
from .store import Store, new_id


class HealthMonitor:
    def __init__(self, store: Store):
        self.store = store

    def register(self, tenant_id: str, name: str, health_url: str) -> dict:
        sid = new_id("svc")
        self.store.execute(
            "INSERT INTO services(id,tenant_id,name,health_url,state,failures)"
            " VALUES(?,?,?,?,'unknown',0)", (sid, tenant_id, name, health_url))
        return {"id": sid, "name": name, "health_url": health_url}

    def check(self, tenant_id: str, service_id: str, timeout: int = 3) -> dict:
        svc = self.store.query_one(
            "SELECT * FROM services WHERE id=? AND tenant_id=?",
            (service_id, tenant_id))
        if not svc:
            raise ValueError("service not found")
        ok = False
        detail = ""
        try:
            with urllib.request.urlopen(svc["health_url"], timeout=timeout) as r:
                ok = r.status == 200
                detail = f"HTTP {r.status}"
        except Exception as e:
            detail = f"{type(e).__name__}: {e}"
        state = "up" if ok else "down"
        failures = 0 if ok else int(svc["failures"]) + 1
        self.store.execute(
            "UPDATE services SET state=?, last_check=?, last_result=?, failures=?"
            " WHERE id=?", (state, time.time(), detail, failures, service_id))
        return {"service": svc["name"], "state": state, "detail": detail,
                "consecutive_failures": failures}

    def list(self, tenant_id: str) -> list[dict]:
        return self.store.query("SELECT * FROM services WHERE tenant_id=?",
                                (tenant_id,))


class ManagedService:
    """A locally managed process with a health endpoint."""

    def __init__(self, name: str, argv: list[str], cwd: str, health_url: str):
        self.name = name
        self.argv = argv
        self.cwd = cwd
        self.health_url = health_url
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        if self.proc and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen(
            self.argv, cwd=self.cwd, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def kill_hard(self) -> None:
        """Fault injection: SIGKILL, no cleanup."""
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def healthy(self, timeout: int = 3) -> bool:
        try:
            with urllib.request.urlopen(self.health_url, timeout=timeout) as r:
                return r.status == 200
        except Exception:
            return False

    def wait_healthy(self, seconds: float = 10.0) -> bool:
        deadline = time.time() + seconds
        while time.time() < deadline:
            if self.healthy():
                return True
            time.sleep(0.25)
        return False


def remediate_service(store: Store, tenant_id: str, svc: ManagedService,
                      recovery: RecoveryEngine, max_attempts: int = 3,
                      trace_id: str = "") -> dict:
    """Bounded remediation loop with verification and circuit breaker."""
    if recovery.circuit_open(tenant_id):
        return {"service": svc.name, "recovered": False,
                "reason": "circuit breaker open"}
    detected = not svc.healthy()
    if not detected:
        return {"service": svc.name, "recovered": True, "reason": "already healthy",
                "attempts": 0}
    attempts = 0
    verified = False
    while attempts < max_attempts and not verified:
        attempts += 1
        svc.stop()
        svc.start()
        verified = svc.wait_healthy(10)
        if not verified:
            time.sleep(recovery.backoff_seconds(attempts))
    rec = recovery.record(
        tenant_id, svc.name, "process_crash",
        "health check failed; process restarted by reliability engine",
        f"restart x{attempts}", verified, trace_id)
    return {"service": svc.name, "recovered": verified, "attempts": attempts,
            "record": rec}


def demo_service_argv(port: int) -> list[str]:
    code = (
        "import json\n"
        "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
        "class H(BaseHTTPRequestHandler):\n"
        "    def log_message(self, *a): pass\n"
        "    def do_GET(self):\n"
        "        body = json.dumps({'status': 'ok'}).encode()\n"
        "        self.send_response(200)\n"
        "        self.send_header('Content-Length', str(len(body)))\n"
        "        self.end_headers()\n"
        "        self.wfile.write(body)\n"
        f"HTTPServer(('127.0.0.1', {port}), H).serve_forever()\n"
    )
    return [sys.executable, "-c", code]
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
