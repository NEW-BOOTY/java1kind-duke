# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 6 — distributed runtime fabric (local multi-process profile).

- Durable job queue in SQLite: states queued/leased/completed/failed,
  lease expiration, attempts, idempotency keys with a uniqueness
  constraint — enqueueing the same key returns the existing job and a
  committed operation is never duplicated by the queue.
- Worker nodes: independent HTTP processes executing bounded job kinds
  (command via the SecureExecutor inside the worker's own authorized
  root; file.create inside that root). Workers remember processed
  idempotency keys and replay the cached result instead of re-executing.
- Scheduler: claims jobs, dispatches to healthy workers, completes or
  requeues on failure. A dead worker's lease expires and its job is
  reclaimed by another worker.
Honest scope: workers run as separate processes (tested on localhost);
this is not a clustered HA control plane.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .execution import SecureExecutor
from .store import Store, new_id

MAX_ATTEMPTS = 3


class JobQueue:
    def __init__(self, store: Store):
        self.store = store

    def enqueue(self, tenant_id: str, kind: str, payload: dict,
                idempotency_key: str) -> dict:
        existing = self.store.query_one(
            "SELECT * FROM jobs WHERE tenant_id=? AND idempotency_key=?",
            (tenant_id, idempotency_key))
        if existing:
            return {"job": existing, "duplicate": True}
        jid = new_id("job")
        now = time.time()
        self.store.execute(
            "INSERT INTO jobs(id,tenant_id,kind,payload,idempotency_key,state,"
            "attempts,created_at,updated_at) VALUES(?,?,?,?,?,'queued',0,?,?)",
            (jid, tenant_id, kind, json.dumps(payload), idempotency_key, now, now))
        return {"job": self.store.query_one("SELECT * FROM jobs WHERE id=?", (jid,)),
                "duplicate": False}

    def claim(self, tenant_id: str, worker_id: str,
              lease_seconds: int = 30) -> dict | None:
        now = time.time()
        row = self.store.query_one(
            "SELECT * FROM jobs WHERE tenant_id=? AND "
            "(state='queued' OR (state='leased' AND lease_expires<?)) "
            "ORDER BY created_at LIMIT 1", (tenant_id, now))
        if not row:
            return None
        self.store.execute(
            "UPDATE jobs SET state='leased', worker_id=?, lease_expires=?,"
            " attempts=attempts+1, updated_at=? WHERE id=?",
            (worker_id, now + lease_seconds, now, row["id"]))
        return self.store.query_one("SELECT * FROM jobs WHERE id=?", (row["id"],))

    def complete(self, job_id: str, worker_id: str, result: dict) -> bool:
        row = self.store.query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
        if not row or row["state"] != "leased" or row["worker_id"] != worker_id:
            return False
        self.store.execute(
            "UPDATE jobs SET state='completed', result=?, updated_at=? WHERE id=?",
            (json.dumps(result), time.time(), job_id))
        return True

    def fail(self, job_id: str, worker_id: str) -> str:
        row = self.store.query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
        if not row:
            return "missing"
        if int(row["attempts"]) >= MAX_ATTEMPTS:
            self.store.execute(
                "UPDATE jobs SET state='failed', updated_at=? WHERE id=?",
                (time.time(), job_id))
            return "failed"
        self.store.execute(
            "UPDATE jobs SET state='queued', worker_id=NULL, lease_expires=NULL,"
            " updated_at=? WHERE id=?", (time.time(), job_id))
        return "requeued"

    def get(self, job_id: str) -> dict | None:
        return self.store.query_one("SELECT * FROM jobs WHERE id=?", (job_id,))

    def list(self, tenant_id: str) -> list[dict]:
        return self.store.query("SELECT * FROM jobs WHERE tenant_id=? ORDER BY created_at",
                                (tenant_id,))


class WorkerRegistry:
    def __init__(self, store: Store):
        self.store = store

    def register(self, tenant_id: str, worker_id: str, url: str,
                 capabilities: list[str]) -> None:
        now = time.time()
        self.store.execute(
            "INSERT INTO workers(id,tenant_id,url,capabilities,state,last_heartbeat,"
            "registered_at) VALUES(?,?,?,?,'up',?,?)"
            " ON CONFLICT(id) DO UPDATE SET url=excluded.url,"
            " capabilities=excluded.capabilities, state='up',"
            " last_heartbeat=excluded.last_heartbeat",
            (worker_id, tenant_id, url, json.dumps(capabilities), now, now))

    def heartbeat(self, worker_id: str) -> None:
        self.store.execute(
            "UPDATE workers SET last_heartbeat=?, state='up' WHERE id=?",
            (time.time(), worker_id))

    def healthy(self, tenant_id: str, stale_after: int = 30) -> list[dict]:
        cutoff = time.time() - stale_after
        return self.store.query(
            "SELECT * FROM workers WHERE tenant_id=? AND last_heartbeat>=?",
            (tenant_id, cutoff))

    def list(self, tenant_id: str) -> list[dict]:
        return self.store.query("SELECT * FROM workers WHERE tenant_id=?",
                                (tenant_id,))


def make_worker_handler(worker_id: str, root: str):
    executor = SecureExecutor([root])
    processed: dict[str, dict] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self._json({"status": "ok", "worker": worker_id})
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            if self.path != "/execute":
                self._json({"error": "not found"}, 404)
                return
            length = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(length) or b"{}")
            key = req.get("idempotency_key", "")
            if key in processed:
                self._json({"worker": worker_id, "duplicate": True,
                            "result": processed[key]})
                return
            kind = req.get("kind")
            payload = req.get("payload", {})
            try:
                if kind == "command":
                    result = executor.run(payload["argv"], cwd=root,
                                          timeout=int(payload.get("timeout", 60)))
                    ok = result["exit_code"] == 0
                elif kind == "file.create":
                    real = os.path.realpath(os.path.join(root, payload["path"]))
                    if not real.startswith(os.path.realpath(root) + os.sep):
                        raise ValueError("path escapes worker root")
                    if os.path.exists(real):
                        result = {"path": payload["path"], "already_exists": True}
                    else:
                        os.makedirs(os.path.dirname(real), exist_ok=True)
                        with open(real, "w", encoding="utf-8") as f:
                            f.write(payload.get("content", ""))
                        result = {"path": payload["path"], "written": True}
                    ok = True
                else:
                    self._json({"error": f"unknown job kind: {kind}"}, 400)
                    return
            except Exception as e:
                self._json({"worker": worker_id, "ok": False,
                            "error": f"{type(e).__name__}: {e}"}, 200)
                return
            processed[key] = result
            self._json({"worker": worker_id, "duplicate": False, "ok": ok,
                        "result": result})

    return Handler


def serve_worker(worker_id: str, root: str, host: str = "127.0.0.1",
                 port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_worker_handler(worker_id, root))
    return server


class Scheduler:
    def __init__(self, store: Store):
        self.queue = JobQueue(store)
        self.registry = WorkerRegistry(store)

    def dispatch_once(self, tenant_id: str, worker_id: str, worker_url: str,
                      lease_seconds: int = 30) -> dict:
        job = self.queue.claim(tenant_id, worker_id, lease_seconds)
        if not job:
            return {"dispatched": False, "reason": "no queued jobs"}
        payload = {"kind": job["kind"], "payload": json.loads(job["payload"]),
                   "idempotency_key": job["idempotency_key"]}
        req = urllib.request.Request(
            worker_url.rstrip("/") + "/execute",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode())
        except Exception as e:
            state = self.queue.fail(job["id"], worker_id)
            return {"dispatched": True, "job_id": job["id"], "outcome": state,
                    "error": f"{type(e).__name__}: {e}"}
        if body.get("ok") or body.get("duplicate"):
            self.queue.complete(job["id"], worker_id, body.get("result", {}))
            return {"dispatched": True, "job_id": job["id"], "outcome": "completed",
                    "worker_response": body}
        state = self.queue.fail(job["id"], worker_id)
        return {"dispatched": True, "job_id": job["id"], "outcome": state,
                "worker_response": body}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
