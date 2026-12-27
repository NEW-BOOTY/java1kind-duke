# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""SQLite persistence for DUKE (stdlib sqlite3).

Tables: tasks, task_events, memory_records, evidence, audit_log,
agents, approvals, licenses, usage_meters.
Tenant isolation: every row carries tenant_id; queries filter on it.
Request-scoped connections (no shared global connection).
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, objective TEXT NOT NULL,
  scope TEXT NOT NULL, state TEXT NOT NULL, trace_id TEXT NOT NULL,
  authorized_capabilities TEXT NOT NULL, environment TEXT NOT NULL,
  resource_budget TEXT NOT NULL, acceptance_criteria TEXT NOT NULL,
  verification_requirements TEXT NOT NULL, evidence_refs TEXT NOT NULL,
  recovery_strategy TEXT NOT NULL, plan_id TEXT, created_at REAL NOT NULL,
  updated_at REAL NOT NULL, result TEXT);
CREATE TABLE IF NOT EXISTS task_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  from_state TEXT, to_state TEXT NOT NULL, reason TEXT, ts REAL NOT NULL,
  trace_id TEXT);
CREATE TABLE IF NOT EXISTS memory_records(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, category TEXT NOT NULL,
  project TEXT, content TEXT NOT NULL, source TEXT NOT NULL,
  source_version TEXT, trust TEXT NOT NULL, access_scope TEXT NOT NULL,
  confidence REAL NOT NULL, tags TEXT NOT NULL, created_at REAL NOT NULL,
  invalidated INTEGER NOT NULL DEFAULT 0, expires_at REAL);
CREATE TABLE IF NOT EXISTS memory_links(
  id INTEGER PRIMARY KEY AUTOINCREMENT, src_id TEXT NOT NULL,
  dst_id TEXT NOT NULL, relation TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, task_id TEXT,
  kind TEXT NOT NULL, payload TEXT NOT NULL, sha256 TEXT NOT NULL,
  created_at REAL NOT NULL, trace_id TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL,
  actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT, decision TEXT,
  detail TEXT, ts REAL NOT NULL, trace_id TEXT, prev_hash TEXT, entry_hash TEXT);
CREATE TABLE IF NOT EXISTS agents(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, role TEXT NOT NULL,
  contract TEXT NOT NULL, state TEXT NOT NULL, lease_task_id TEXT,
  lease_expires REAL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS approvals(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, task_id TEXT NOT NULL,
  plan_digest TEXT NOT NULL, operation TEXT NOT NULL, target TEXT NOT NULL,
  risk TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL,
  expires_at REAL NOT NULL, used_at REAL, approver TEXT);
CREATE TABLE IF NOT EXISTS licenses(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, token TEXT NOT NULL,
  plan TEXT NOT NULL, issued_at REAL NOT NULL, expires_at REAL,
  status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage_meters(
  tenant_id TEXT NOT NULL, meter TEXT NOT NULL, value INTEGER NOT NULL,
  PRIMARY KEY(tenant_id, meter));
CREATE TABLE IF NOT EXISTS task_progress(
  task_id TEXT PRIMARY KEY, plan_digest TEXT, next_step INTEGER NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS file_backups(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  path TEXT NOT NULL, existed INTEGER NOT NULL, content BLOB, sha256 TEXT,
  created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS coord_messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL,
  task_id TEXT, from_agent TEXT NOT NULL, to_agent TEXT, kind TEXT NOT NULL,
  payload TEXT NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL,
  payload TEXT NOT NULL, idempotency_key TEXT NOT NULL, state TEXT NOT NULL,
  worker_id TEXT, lease_expires REAL, attempts INTEGER NOT NULL DEFAULT 0,
  result TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(tenant_id, idempotency_key));
CREATE TABLE IF NOT EXISTS workers(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, url TEXT NOT NULL,
  capabilities TEXT NOT NULL, state TEXT NOT NULL, last_heartbeat REAL NOT NULL,
  registered_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tenants(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL,
  status TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, username TEXT NOT NULL,
  pw_hash TEXT NOT NULL, role TEXT NOT NULL, created_at REAL NOT NULL,
  UNIQUE(tenant_id, username));
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, tenant_id TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS api_keys(
  key_hash TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, label TEXT NOT NULL,
  created_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS billing_events(
  event_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, type TEXT NOT NULL,
  payload TEXT NOT NULL, processed_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS subscriptions(
  tenant_id TEXT PRIMARY KEY, plan TEXT NOT NULL, status TEXT NOT NULL,
  current_period_end REAL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS improvements(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, title TEXT NOT NULL,
  target TEXT NOT NULL, proposal TEXT NOT NULL, state TEXT NOT NULL,
  experiment TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS config_versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL,
  key TEXT NOT NULL, value TEXT NOT NULL, version INTEGER NOT NULL,
  created_at REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS services(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL,
  health_url TEXT, state TEXT NOT NULL, last_check REAL, last_result TEXT,
  failures INTEGER NOT NULL DEFAULT 0);
"""


def default_db_path() -> str:
    base = os.environ.get("DUKE_HOME", os.path.join(os.path.expanduser("~"), ".duke"))
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "duke.db")


class Store:
    def __init__(self, path: str | None = None):
        self.path = path or default_db_path()
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # -- generic helpers --
    def execute(self, sql: str, params: tuple = ()) -> None:
        with self._conn() as c:
            c.execute(sql, params)

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # -- audit (hash-chained, tamper-evident) --
    def audit(self, tenant_id: str, actor: str, action: str, target: str = "",
              decision: str = "", detail: str = "", trace_id: str = "") -> dict:
        from .crypto import sha256_hex
        prev = self.query_one(
            "SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1")
        prev_hash = prev["entry_hash"] if prev else "GENESIS"
        ts = time.time()
        body = json.dumps([tenant_id, actor, action, target, decision, detail, ts, prev_hash],
                          sort_keys=True)
        entry_hash = sha256_hex(body.encode())
        with self._conn() as c:
            c.execute(
                "INSERT INTO audit_log(tenant_id,actor,action,target,decision,detail,ts,trace_id,prev_hash,entry_hash)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (tenant_id, actor, action, target, decision, detail, ts, trace_id, prev_hash, entry_hash))
        return {"ts": ts, "entry_hash": entry_hash, "prev_hash": prev_hash}

    def verify_audit_chain(self) -> bool:
        from .crypto import sha256_hex
        rows = self.query("SELECT * FROM audit_log ORDER BY id ASC")
        prev = "GENESIS"
        for r in rows:
            if r["prev_hash"] != prev:
                return False
            body = json.dumps([r["tenant_id"], r["actor"], r["action"], r["target"],
                               r["decision"], r["detail"], r["ts"], r["prev_hash"]],
                              sort_keys=True)
            if sha256_hex(body.encode()) != r["entry_hash"]:
                return False
            prev = r["entry_hash"]
        return True

    def meter_inc(self, tenant_id: str, meter: str, n: int = 1) -> int:
        with self._conn() as c:
            c.execute(
                "INSERT INTO usage_meters(tenant_id,meter,value) VALUES(?,?,?)"
                " ON CONFLICT(tenant_id,meter) DO UPDATE SET value=value+excluded.value",
                (tenant_id, meter, n))
            row = c.execute("SELECT value FROM usage_meters WHERE tenant_id=? AND meter=?",
                            (tenant_id, meter)).fetchone()
            return int(row[0])

    def meter_get(self, tenant_id: str, meter: str) -> int:
        row = self.query_one("SELECT value FROM usage_meters WHERE tenant_id=? AND meter=?",
                             (tenant_id, meter))
        return int(row["value"]) if row else 0


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
