# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Task model and lifecycle management."""
from __future__ import annotations

import json
import time

from .observability import new_trace_id
from .state_machine import validate_transition
from .store import Store, new_id

DEFAULT_BUDGET = {"cpu_seconds": 120, "memory_mb": 1024, "wall_seconds": 600,
                  "max_output_bytes": 262144}


class Task:
    def __init__(self, store: Store, row: dict):
        self.store = store
        self.row = row

    @property
    def id(self) -> str:
        return self.row["id"]

    @property
    def state(self) -> str:
        return self.row["state"]

    def transition(self, to_state: str, reason: str = "") -> None:
        validate_transition(self.row["state"], to_state)
        now = time.time()
        self.store.execute(
            "UPDATE tasks SET state=?, updated_at=? WHERE id=?",
            (to_state, now, self.id))
        self.store.execute(
            "INSERT INTO task_events(task_id,from_state,to_state,reason,ts,trace_id)"
            " VALUES(?,?,?,?,?,?)",
            (self.id, self.row["state"], to_state, reason, now, self.row["trace_id"]))
        self.row["state"] = to_state
        self.row["updated_at"] = now

    def set_result(self, result: dict) -> None:
        self.store.execute("UPDATE tasks SET result=? WHERE id=?",
                           (json.dumps(result), self.id))
        self.row["result"] = json.dumps(result)

    def add_evidence_ref(self, evidence_id: str) -> None:
        refs = json.loads(self.row["evidence_refs"] or "[]")
        refs.append(evidence_id)
        self.store.execute("UPDATE tasks SET evidence_refs=? WHERE id=?",
                           (json.dumps(refs), self.id))
        self.row["evidence_refs"] = json.dumps(refs)

    def to_dict(self) -> dict:
        d = dict(self.row)
        for k in ("scope", "authorized_capabilities", "environment", "resource_budget",
                  "acceptance_criteria", "verification_requirements", "evidence_refs"):
            try:
                d[k] = json.loads(d[k]) if d.get(k) else d.get(k)
            except Exception:
                pass
        if d.get("result"):
            try:
                d["result"] = json.loads(d["result"])
            except Exception:
                pass
        return d


class TaskManager:
    def __init__(self, store: Store):
        self.store = store

    def create(self, tenant_id: str, objective: str, scope: dict,
               acceptance_criteria: list | None = None,
               authorized_capabilities: list | None = None,
               environment: dict | None = None,
               resource_budget: dict | None = None,
               verification_requirements: list | None = None,
               recovery_strategy: str = "rollback_to_last_verified_state") -> Task:
        tid = new_id("task")
        trace = new_trace_id()
        now = time.time()
        row = {
            "id": tid, "tenant_id": tenant_id, "objective": objective,
            "scope": json.dumps(scope), "state": "RECEIVED", "trace_id": trace,
            "authorized_capabilities": json.dumps(authorized_capabilities or []),
            "environment": json.dumps(environment or {"type": "local"}),
            "resource_budget": json.dumps(resource_budget or DEFAULT_BUDGET),
            "acceptance_criteria": json.dumps(acceptance_criteria or []),
            "verification_requirements": json.dumps(verification_requirements or []),
            "evidence_refs": json.dumps([]), "recovery_strategy": recovery_strategy,
            "plan_id": None, "created_at": now, "updated_at": now, "result": None,
        }
        self.store.execute(
            "INSERT INTO tasks(id,tenant_id,objective,scope,state,trace_id,"
            "authorized_capabilities,environment,resource_budget,acceptance_criteria,"
            "verification_requirements,evidence_refs,recovery_strategy,plan_id,"
            "created_at,updated_at,result) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            tuple(row[k] for k in ("id", "tenant_id", "objective", "scope", "state",
                                   "trace_id", "authorized_capabilities", "environment",
                                   "resource_budget", "acceptance_criteria",
                                   "verification_requirements", "evidence_refs",
                                   "recovery_strategy", "plan_id", "created_at",
                                   "updated_at", "result")))
        self.store.execute(
            "INSERT INTO task_events(task_id,from_state,to_state,reason,ts,trace_id)"
            " VALUES(?,?,?,?,?,?)", (tid, None, "RECEIVED", "created", now, trace))
        self.store.audit(tenant_id, "operator", "task.create", tid, "allowed",
                         objective[:120], trace)
        return Task(self.store, row)

    def get(self, tenant_id: str, task_id: str) -> Task | None:
        row = self.store.query_one(
            "SELECT * FROM tasks WHERE id=? AND tenant_id=?", (task_id, tenant_id))
        return Task(self.store, row) if row else None

    def list(self, tenant_id: str) -> list[Task]:
        rows = self.store.query(
            "SELECT * FROM tasks WHERE tenant_id=? ORDER BY created_at", (tenant_id,))
        return [Task(self.store, r) for r in rows]

    def events(self, task_id: str) -> list[dict]:
        return self.store.query(
            "SELECT * FROM task_events WHERE task_id=? ORDER BY id", (task_id,))
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
