# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Specialized engineering agents (Part IX).

Every agent declares a contract: identity, role, capabilities, permissions,
resource budget, input/output schema, dependencies, timeout, failure
behavior, evidence obligations. Agents are deterministic analyzers /
executors in this kernel — no LLM code generation is claimed.
Agent voting may inform decisions but NEVER replaces authorization:
authorization lives only in the Supervisor.
"""
from __future__ import annotations

import os
import time

from .execution import SecureExecutor
from .store import Store, new_id

AGENT_CONTRACTS: dict[str, dict] = {
    "planning-agent": {
        "role": "Planning Agent", "capabilities": ["plan.create"],
        "permissions": ["plan.create", "repo.read"],
        "resource_budget": {"wall_seconds": 60}, "timeout": 60,
        "failure_behavior": "fail_closed",
        "evidence_obligations": ["plan document with digest"]},
    "architecture-agent": {
        "role": "Architecture Agent", "capabilities": ["repo.discover", "architecture.reconstruct"],
        "permissions": ["repo.read"],
        "resource_budget": {"wall_seconds": 300}, "timeout": 300,
        "failure_behavior": "report_partial_with_confidence",
        "evidence_obligations": ["architecture report distinguishing observed vs inferred"]},
    "implementation-agent": {
        "role": "Implementation Agent", "capabilities": ["file.create", "file.modify"],
        "permissions": ["file.create", "file.modify"],
        "resource_budget": {"wall_seconds": 300}, "timeout": 300,
        "failure_behavior": "stop_on_first_failure",
        "evidence_obligations": ["list of files written with sha256"]},
    "testing-agent": {
        "role": "Testing Agent", "capabilities": ["test.run", "build.run"],
        "permissions": ["test.run", "build.run"],
        "resource_budget": {"wall_seconds": 600}, "timeout": 600,
        "failure_behavior": "report_failures_with_output",
        "evidence_obligations": ["execution result with exit code"]},
    "security-agent": {
        "role": "Security Assessment Agent", "capabilities": ["security.scan", "sbom.build"],
        "permissions": ["repo.read"],
        "resource_budget": {"wall_seconds": 300}, "timeout": 300,
        "failure_behavior": "report_findings_never_suppress",
        "evidence_obligations": ["findings with severity and remediation"]},
    "infrastructure-agent": {
        "role": "Infrastructure Agent", "capabilities": ["deploy.local"],
        "permissions": ["deploy.local"],
        "resource_budget": {"wall_seconds": 600}, "timeout": 600,
        "failure_behavior": "fail_closed_requires_approval",
        "evidence_obligations": ["deployment record"]},
    "documentation-agent": {
        "role": "Documentation Agent", "capabilities": ["file.create"],
        "permissions": ["file.create"],
        "resource_budget": {"wall_seconds": 120}, "timeout": 120,
        "failure_behavior": "report",
        "evidence_obligations": ["documents written"]},
    "reliability-agent": {
        "role": "Reliability Agent", "capabilities": ["recovery.execute"],
        "permissions": ["test.run", "build.run"],
        "resource_budget": {"wall_seconds": 600}, "timeout": 600,
        "failure_behavior": "bounded_retries_then_escalate",
        "evidence_obligations": ["recovery record with verification"]},
    "integration-agent": {
        "role": "Integration Agent", "capabilities": ["weaving.rest"],
        "permissions": ["repo.read"],
        "resource_budget": {"wall_seconds": 120}, "timeout": 120,
        "failure_behavior": "contract_test_failure_blocks",
        "evidence_obligations": ["contract test results"]},
    "verification-agent": {
        "role": "Verification Agent", "capabilities": ["verify.run"],
        "permissions": ["verify.run", "test.run"],
        "resource_budget": {"wall_seconds": 600}, "timeout": 600,
        "failure_behavior": "fail_if_any_criterion_fails",
        "evidence_obligations": ["verification report bound to evidence records"]},
}


class AgentRegistry:
    def __init__(self, store: Store):
        self.store = store

    def register_all(self, tenant_id: str) -> list[dict]:
        out = []
        for agent_id, contract in AGENT_CONTRACTS.items():
            existing = self.store.query_one(
                "SELECT * FROM agents WHERE id=? AND tenant_id=?", (agent_id, tenant_id))
            if not existing:
                import json
                self.store.execute(
                    "INSERT INTO agents(id,tenant_id,role,contract,state,lease_task_id,"
                    "lease_expires,updated_at) VALUES(?,?,?,?, 'idle', NULL, NULL, ?)",
                    (agent_id, tenant_id, contract["role"], json.dumps(contract), time.time()))
            out.append({"id": agent_id, **contract})
        return out

    def lease(self, tenant_id: str, agent_id: str, task_id: str,
              ttl_seconds: int = 600) -> bool:
        now = time.time()
        row = self.store.query_one(
            "SELECT * FROM agents WHERE id=? AND tenant_id=?", (agent_id, tenant_id))
        if not row:
            return False
        if row["lease_task_id"] and row["lease_expires"] and row["lease_expires"] > now \
                and row["lease_task_id"] != task_id:
            return False
        self.store.execute(
            "UPDATE agents SET state='leased', lease_task_id=?, lease_expires=?, updated_at=?"
            " WHERE id=? AND tenant_id=?",
            (task_id, now + ttl_seconds, now, agent_id, tenant_id))
        return True

    def release(self, tenant_id: str, agent_id: str, task_id: str) -> None:
        self.store.execute(
            "UPDATE agents SET state='idle', lease_task_id=NULL, lease_expires=NULL,"
            " updated_at=? WHERE id=? AND tenant_id=? AND lease_task_id=?",
            (time.time(), agent_id, tenant_id, task_id))

    def list(self, tenant_id: str) -> list[dict]:
        return self.store.query("SELECT * FROM agents WHERE tenant_id=?", (tenant_id,))


class ImplementationAgent:
    """Executes bounded file actions inside an authorized root.
    Every action is authorized by the Supervisor before it runs."""

    def __init__(self, store: Store, supervisor, executor: SecureExecutor):
        self.store = store
        self.supervisor = supervisor
        self.executor = executor

    def execute_action(self, tenant_id: str, task, root: str, action: dict,
                       plan_digest: str, approval_id: str | None,
                       trace_id: str) -> dict:
        from .crypto import sha256_hex
        op_map = {"file.create": "file.create", "file.modify": "file.modify",
                  "file.delete": "file.delete", "test.run": "test.run",
                  "build.run": "build.run", "command.run": "build.run"}
        op = op_map.get(action.get("op", ""), "build.run")
        target = os.path.join(root, action["path"]) if action.get("path") else root
        decision = self.supervisor.authorize(
            tenant_id, "implementation-agent", op, target=target,
            task_id=task.id, plan_digest=plan_digest, trace_id=trace_id,
            approval_id=approval_id)
        if not decision.allowed:
            return {"action": action, "status": "DENIED",
                    "decision": decision.to_dict()}
        if action["op"] in ("file.create", "file.modify"):
            real = os.path.realpath(target)
            real_root = os.path.realpath(root)
            if not (real == real_root or real.startswith(real_root + os.sep)):
                return {"action": action, "status": "DENIED",
                        "detail": "path escapes authorized root"}
            if action["op"] == "file.create" and os.path.exists(real):
                return {"action": action, "status": "FAILED",
                        "detail": "file already exists (file.create is create-only)"}
            os.makedirs(os.path.dirname(real) or real_root, exist_ok=True)
            content = action.get("content", "")
            with open(real, "w", encoding="utf-8") as f:
                f.write(content)
            return {"action": action, "status": "DONE",
                    "sha256": sha256_hex(content.encode()), "path": action["path"]}
        if action["op"] == "file.delete":
            os.remove(os.path.realpath(target))
            return {"action": action, "status": "DONE", "path": action["path"]}
        if action["op"] in ("test.run", "build.run", "command.run"):
            r = self.executor.run(action["argv"], cwd=root,
                                  timeout=int(action.get("timeout", 300)))
            return {"action": action,
                    "status": "DONE" if r["exit_code"] == 0 else "FAILED",
                    "execution": r}
        return {"action": action, "status": "FAILED",
                "detail": f"unknown action op: {action.get('op')}"}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
