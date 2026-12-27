# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 3 — multi-agent coordination.

- Delegation: a coordinated objective is a set of subtasks, each bound to
  a capable agent (capability match against AGENT_CONTRACTS).
- Dependency-aware scheduling: subtasks form a DAG; execution follows a
  topological order; cycles are rejected before anything runs.
- Shared context + structured messaging: every delegation, result and
  conflict is recorded in coord_messages.
- Conflict detection: two subtasks that write the same target file are a
  conflict — they are serialized in dependency order if one depends on
  the other, otherwise the objective is BLOCKED (never silently raced).
- Failed-agent recovery: if an agent's lease is held by a dead task or
  the agent reports failure, the subtask is reassigned to another agent
  declaring the same capability; if none exists, the subtask fails
  honestly.
- Authorization is unchanged: coordination never grants permissions;
  file actions still pass through the Supervisor via the engine.
"""
from __future__ import annotations

import json
import time

from .agents import AGENT_CONTRACTS
from .store import Store


def capable_agents(capability: str) -> list[str]:
    return [aid for aid, c in AGENT_CONTRACTS.items()
            if capability in c["capabilities"]]


def topo_order(subtasks: list[dict]) -> list[dict]:
    by_id = {s["id"]: s for s in subtasks}
    for s in subtasks:
        for dep in s.get("depends_on", []):
            if dep not in by_id:
                raise ValueError(f"subtask {s['id']} depends on unknown {dep}")
    ordered, done, visiting = [], set(), set()

    def visit(s):
        if s["id"] in visiting:
            raise ValueError(f"dependency cycle at subtask {s['id']}")
        if s["id"] in done:
            return
        visiting.add(s["id"])
        for dep in s.get("depends_on", []):
            visit(by_id[dep])
        visiting.discard(s["id"])
        done.add(s["id"])
        ordered.append(s)

    for s in subtasks:
        visit(s)
    return ordered


def detect_conflicts(subtasks: list[dict]) -> list[dict]:
    conflicts = []
    writers: dict[str, str] = {}
    for s in subtasks:
        for target in s.get("writes", []):
            if target in writers and writers[target] != s["id"]:
                other = writers[target]
                dependent = other in s.get("depends_on", []) or \
                    s["id"] in next((x.get("depends_on", []) for x in subtasks
                                     if x["id"] == other), [])
                conflicts.append({"target": target, "subtasks": [other, s["id"]],
                                  "resolvable_by_order": bool(dependent)})
            writers[target] = s["id"]
    return conflicts


class Coordinator:
    def __init__(self, store: Store):
        self.store = store

    def _msg(self, tenant_id, task_id, frm, to, kind, payload):
        self.store.execute(
            "INSERT INTO coord_messages(tenant_id,task_id,from_agent,to_agent,"
            "kind,payload,ts) VALUES(?,?,?,?,?,?,?)",
            (tenant_id, task_id, frm, to, kind, json.dumps(payload), time.time()))

    def messages(self, tenant_id: str, task_id: str) -> list[dict]:
        return self.store.query(
            "SELECT * FROM coord_messages WHERE tenant_id=? AND task_id=?"
            " ORDER BY id", (tenant_id, task_id))

    def plan_objective(self, tenant_id: str, task_id: str,
                       subtasks: list[dict]) -> dict:
        ordered = topo_order(subtasks)
        conflicts = detect_conflicts(subtasks)
        blocking = [c for c in conflicts if not c["resolvable_by_order"]]
        assignments = {}
        for s in ordered:
            agents = capable_agents(s["capability"])
            if not agents:
                return {"status": "BLOCKED",
                        "reason": f"no agent capable of {s['capability']}",
                        "subtask": s["id"]}
            assignments[s["id"]] = agents[0]
            self._msg(tenant_id, task_id, "coordinator", agents[0],
                      "delegate", {"subtask": s["id"], "capability": s["capability"]})
        if blocking:
            self._msg(tenant_id, task_id, "coordinator", None, "conflict", blocking)
            return {"status": "BLOCKED", "conflicts": blocking,
                    "assignments": assignments}
        return {"status": "PLANNED", "order": [s["id"] for s in ordered],
                "assignments": assignments, "conflicts": conflicts}

    def reassign(self, tenant_id: str, task_id: str, subtask: dict,
                 failed_agent: str) -> str | None:
        candidates = [a for a in capable_agents(subtask["capability"])
                      if a != failed_agent]
        if not candidates:
            self._msg(tenant_id, task_id, "coordinator", None, "recovery_failed",
                      {"subtask": subtask["id"], "failed_agent": failed_agent})
            return None
        self._msg(tenant_id, task_id, "coordinator", candidates[0], "reassign",
                  {"subtask": subtask["id"], "from": failed_agent})
        return candidates[0]
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
