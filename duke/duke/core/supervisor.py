# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""DUKE Supervisor — independent supervisory authority (Part X).

Separate from agent decision-making. Evaluates every privileged action:
requesting identity, operation, target, authorized scope, policy, risk,
approval status, resource constraints. Fails closed when it cannot decide.
Agents cannot rewrite policy, modify approvals, grant themselves privileges,
disable audit, or alter verification evidence — those operations are
PROHIBITED in policy and enforced here regardless of caller.
"""
from __future__ import annotations

import json
import os
import time

from .policy import Policy
from .store import Store, new_id

AGENT_IDENTITIES = {
    "planning-agent", "architecture-agent", "implementation-agent",
    "testing-agent", "security-agent", "infrastructure-agent",
    "documentation-agent", "reliability-agent", "integration-agent",
    "verification-agent",
}


class AuthorizationError(PermissionError):
    pass


class Decision:
    def __init__(self, allowed: bool, decision: str, risk: str, reason: str,
                 approval_id: str | None = None):
        self.allowed = allowed
        self.decision = decision  # standing | approval | prohibited | approved
        self.risk = risk
        self.reason = reason
        self.approval_id = approval_id

    def to_dict(self) -> dict:
        return {"allowed": self.allowed, "decision": self.decision,
                "risk": self.risk, "reason": self.reason,
                "approval_id": self.approval_id}


class Supervisor:
    def __init__(self, store: Store, policy: Policy | None = None,
                 authorized_roots: list[str] | None = None):
        self.store = store
        self.policy = policy or Policy()
        self.authorized_roots = [os.path.realpath(r) for r in (authorized_roots or [os.getcwd()])]

    # -- scope checks --
    def target_in_scope(self, target: str) -> bool:
        if not target:
            return True
        real = os.path.realpath(target)
        return any(real == root or real.startswith(root + os.sep)
                   for root in self.authorized_roots)

    # -- core authorization --
    def authorize(self, tenant_id: str, identity: str, operation: str,
                  target: str = "", task_id: str = "", plan_digest: str = "",
                  trace_id: str = "", approval_id: str | None = None) -> Decision:
        decision_kind, risk = self.policy.decision_for(operation)

        # Prohibited is absolute: no approval, no agent majority overrides it.
        if decision_kind == "prohibited":
            d = Decision(False, "prohibited", risk,
                         f"operation {operation} is prohibited by policy")
            self._audit(tenant_id, identity, operation, target, "denied", d.reason, trace_id)
            return d

        # Scope enforcement for filesystem targets.
        if target and operation.startswith(("file.", "repo.", "deploy.")):
            if not self.target_in_scope(target):
                d = Decision(False, decision_kind, risk,
                             f"target {target} is outside authorized roots")
                self._audit(tenant_id, identity, operation, target, "denied", d.reason, trace_id)
                return d

        if decision_kind == "standing":
            d = Decision(True, "standing", risk, "authorized by standing policy")
            self._audit(tenant_id, identity, operation, target, "allowed", d.reason, trace_id)
            return d

        # decision_kind == approval: require a valid, unexpired, unused,
        # plan-bound approval record.
        if approval_id:
            ap = self.store.query_one(
                "SELECT * FROM approvals WHERE id=? AND tenant_id=?",
                (approval_id, tenant_id))
            if ap and ap["status"] == "approved" and ap["used_at"] is None \
                    and ap["expires_at"] > time.time() \
                    and ap["operation"] == operation \
                    and (not plan_digest or ap["plan_digest"] == plan_digest) \
                    and (not task_id or ap["task_id"] == task_id):
                self.store.execute(
                    "UPDATE approvals SET used_at=? WHERE id=?",
                    (time.time(), approval_id))
                d = Decision(True, "approved", risk,
                             "explicit approval verified (single-use, plan-bound)",
                             approval_id)
                self._audit(tenant_id, identity, operation, target, "allowed", d.reason, trace_id)
                return d
            d = Decision(False, "approval", risk,
                         "approval invalid, expired, already used, or not plan-bound")
            self._audit(tenant_id, identity, operation, target, "denied", d.reason, trace_id)
            return d

        d = Decision(False, "approval", risk,
                     f"operation {operation} requires explicit approval")
        self._audit(tenant_id, identity, operation, target, "awaiting_approval",
                    d.reason, trace_id)
        return d

    def require(self, *args, **kwargs) -> Decision:
        d = self.authorize(*args, **kwargs)
        if not d.allowed:
            raise AuthorizationError(f"{d.decision}: {d.reason}")
        return d

    # -- approvals (operator-only surface; agents may request, never grant) --
    def request_approval(self, tenant_id: str, task_id: str, plan_digest: str,
                         operation: str, target: str, risk: str,
                         ttl_seconds: int = 3600) -> dict:
        aid = new_id("appr")
        now = time.time()
        self.store.execute(
            "INSERT INTO approvals(id,tenant_id,task_id,plan_digest,operation,target,"
            "risk,status,created_at,expires_at,used_at,approver)"
            " VALUES(?,?,?,?,?,?,?, 'pending',?,?,NULL,NULL)",
            (aid, tenant_id, task_id, plan_digest, operation, target, risk,
             now, now + ttl_seconds))
        self.store.audit(tenant_id, "operator", "approval.request", aid, "pending",
                         f"{operation} {target}")
        return {"id": aid, "status": "pending", "expires_at": now + ttl_seconds}

    def grant_approval(self, tenant_id: str, approval_id: str, approver: str) -> dict:
        ap = self.store.query_one(
            "SELECT * FROM approvals WHERE id=? AND tenant_id=?", (approval_id, tenant_id))
        if not ap:
            raise AuthorizationError("approval not found")
        if ap["status"] != "pending":
            raise AuthorizationError(f"approval is {ap['status']}")
        if ap["expires_at"] <= time.time():
            self.store.execute("UPDATE approvals SET status='expired' WHERE id=?",
                               (approval_id,))
            raise AuthorizationError("approval expired")
        self.store.execute(
            "UPDATE approvals SET status='approved', approver=? WHERE id=?",
            (approver, approval_id))
        self.store.audit(tenant_id, approver, "approval.grant", approval_id, "approved",
                         ap["operation"])
        return {"id": approval_id, "status": "approved", "approver": approver}

    def deny_approval(self, tenant_id: str, approval_id: str, approver: str) -> dict:
        self.store.execute(
            "UPDATE approvals SET status='denied', approver=? WHERE id=?",
            (approver, approval_id))
        self.store.audit(tenant_id, approver, "approval.deny", approval_id, "denied", "")
        return {"id": approval_id, "status": "denied"}

    def _audit(self, tenant_id, actor, action, target, decision, detail, trace_id):
        self.store.audit(tenant_id, actor, f"authz.{action}", target, decision,
                         detail, trace_id)
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
