# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Planning engine (Part VI 6.3).

Before modifying a project, DUKE produces a plan containing: desired
outcome, files/systems affected, implementation sequence, required
permissions, expected dependencies, risk classification, test strategy,
rollback strategy, completion criteria. The plan digest binds approvals
to exactly this plan — any change invalidates prior approvals.
"""
from __future__ import annotations

import json

from .crypto import sha256_hex
from .policy import Policy

OP_FOR_ACTION = {
    "file.create": "file.create",
    "file.modify": "file.modify",
    "file.delete": "file.delete",
    "build.run": "build.run",
    "test.run": "test.run",
    "command.run": "build.run",
}

RISK_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def build_plan(task: dict, disc: dict | None, policy: Policy | None = None) -> dict:
    policy = policy or Policy()
    scope = task["scope"] if isinstance(task["scope"], dict) else json.loads(task["scope"] or "{}")
    actions = scope.get("actions", [])
    steps = []
    permissions: set[str] = set()
    files_affected: set[str] = set()
    max_risk = "low"
    for i, a in enumerate(actions):
        op = OP_FOR_ACTION.get(a.get("op", ""), "build.run")
        decision, risk = policy.decision_for(op)
        permissions.add(f"{op}:{decision}")
        if RISK_RANK[risk] > RISK_RANK[max_risk]:
            max_risk = risk
        if a.get("path"):
            files_affected.add(a["path"])
        steps.append({"seq": i + 1, "action": a, "operation": op,
                      "authorization": decision, "risk": risk})
    criteria = task["acceptance_criteria"]
    if not isinstance(criteria, list):
        criteria = json.loads(criteria or "[]")
    plan = {
        "task_id": task["id"],
        "objective": task["objective"],
        "desired_outcome": task["objective"],
        "root": scope.get("root", ""),
        "steps": steps,
        "files_affected": sorted(files_affected),
        "required_permissions": sorted(permissions),
        "expected_dependencies": (disc or {}).get("dependencies", []),
        "risk_classification": max_risk,
        "test_strategy": "run acceptance criteria + discovered test suites in VERIFYING state",
        "rollback_strategy": task.get("recovery_strategy") or "rollback_to_last_verified_state",
        "completion_criteria": criteria,
        "requires_approval": any(s["authorization"] == "approval" for s in steps),
        "has_prohibited": any(s["authorization"] == "prohibited" for s in steps),
    }
    plan["digest"] = sha256_hex(
        json.dumps({k: v for k, v in plan.items() if k != "digest"},
                   sort_keys=True).encode())
    return plan
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
