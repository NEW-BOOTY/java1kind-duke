# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 9 — controlled self-improvement.

Lifecycle: OBSERVE -> PROPOSE -> EXPERIMENT -> VERIFY -> REVIEW ->
AUTHORIZE -> RELEASE, with rollback. Experiments run in isolation
(a sandboxed config copy) and must show measured benefit without
regression before promotion is even requestable. Promotion requires a
Supervisor approval (operation config.promote) and writes a new active
config version; rollback re-activates the previous version.

Immutable governance boundary: an improvement whose target touches
policy, authorization, audit, tenant isolation, or evidence integrity
is PROHIBITED — it cannot be proposed, let alone promoted.
"""
from __future__ import annotations

import json
import time

from .store import Store, new_id
from .supervisor import Supervisor

PROHIBITED_TARGETS = ("policy", "authorization", "audit", "tenant",
                      "evidence", "supervisor", "security")
STATES = ["PROPOSED", "EXPERIMENTING", "VERIFIED", "REVIEWED",
          "AUTHORIZED", "RELEASED", "REJECTED", "ROLLED_BACK"]


class ImprovementError(ValueError):
    pass


class ImprovementEngine:
    def __init__(self, store: Store, supervisor: Supervisor):
        self.store = store
        self.supervisor = supervisor

    def propose(self, tenant_id: str, title: str, target: str,
                proposal: dict) -> dict:
        low = target.lower()
        if any(p in low for p in PROHIBITED_TARGETS):
            raise ImprovementError(
                f"target '{target}' touches the immutable governance boundary")
        iid = new_id("imp")
        now = time.time()
        self.store.execute(
            "INSERT INTO improvements(id,tenant_id,title,target,proposal,state,"
            "created_at,updated_at) VALUES(?,?,?,?,?,'PROPOSED',?,?)",
            (iid, tenant_id, title, target, json.dumps(proposal), now, now))
        self.store.audit(tenant_id, "improvement-engine", "improvement.propose",
                         iid, "", title)
        return {"id": iid, "state": "PROPOSED"}

    def _set_state(self, iid: str, state: str, experiment: dict | None = None):
        if experiment is not None:
            self.store.execute(
                "UPDATE improvements SET state=?, experiment=?, updated_at=?"
                " WHERE id=?", (state, json.dumps(experiment), time.time(), iid))
        else:
            self.store.execute(
                "UPDATE improvements SET state=?, updated_at=? WHERE id=?",
                (state, time.time(), iid))

    def get(self, tenant_id: str, iid: str) -> dict | None:
        return self.store.query_one(
            "SELECT * FROM improvements WHERE id=? AND tenant_id=?",
            (iid, tenant_id))

    def run_experiment(self, tenant_id: str, iid: str,
                       experiment_fn) -> dict:
        """experiment_fn() -> {'benefit': float, 'regression': float,
        'detail': str}. Runs the caller's isolated experiment; DUKE only
        records and gates on its measured outcome."""
        imp = self.get(tenant_id, iid)
        if not imp or imp["state"] != "PROPOSED":
            raise ImprovementError("improvement is not in PROPOSED state")
        self._set_state(iid, "EXPERIMENTING")
        result = experiment_fn()
        result["ran_at"] = time.time()
        passed = float(result.get("benefit", 0)) > 0 and \
            float(result.get("regression", 0)) <= 0
        self._set_state(iid, "VERIFIED" if passed else "REJECTED", result)
        return {"state": "VERIFIED" if passed else "REJECTED",
                "experiment": result}

    def review(self, tenant_id: str, iid: str, approve_review: bool) -> dict:
        imp = self.get(tenant_id, iid)
        if not imp or imp["state"] != "VERIFIED":
            raise ImprovementError("only VERIFIED improvements can be reviewed")
        self._set_state(iid, "REVIEWED" if approve_review else "REJECTED")
        return {"id": iid, "state": "REVIEWED" if approve_review else "REJECTED"}

    def promote(self, tenant_id: str, iid: str, approval_id: str) -> dict:
        imp = self.get(tenant_id, iid)
        if not imp or imp["state"] != "REVIEWED":
            raise ImprovementError("only REVIEWED improvements can be promoted")
        proposal = json.loads(imp["proposal"])
        key = proposal.get("config_key")
        value = proposal.get("config_value")
        if not key:
            raise ImprovementError("proposal has no config_key to promote")
        # Authorization through the Supervisor; config.promote is an
        # approval-gated operation registered in policy at runtime here.
        decision = self.supervisor.authorize(
            tenant_id, "improvement-engine", "config.promote",
            target=f"config:{key}", task_id=iid, approval_id=approval_id)
        if not decision.allowed:
            raise ImprovementError(f"promotion not authorized: {decision.reason}")
        self._set_state(iid, "AUTHORIZED")
        current = self.store.query_one(
            "SELECT MAX(version) AS v FROM config_versions"
            " WHERE tenant_id=? AND key=?", (tenant_id, key))
        version = (current["v"] or 0) + 1
        self.store.execute(
            "UPDATE config_versions SET active=0 WHERE tenant_id=? AND key=?",
            (tenant_id, key))
        self.store.execute(
            "INSERT INTO config_versions(tenant_id,key,value,version,created_at,"
            "active) VALUES(?,?,?,?,?,1)",
            (tenant_id, key, json.dumps(value), version, time.time()))
        self._set_state(iid, "RELEASED")
        return {"id": iid, "state": "RELEASED", "config_key": key,
                "version": version}

    def rollback_config(self, tenant_id: str, key: str) -> dict:
        rows = self.store.query(
            "SELECT * FROM config_versions WHERE tenant_id=? AND key=?"
            " ORDER BY version DESC", (tenant_id, key))
        if len(rows) < 2:
            raise ImprovementError("no previous config version to roll back to")
        current, previous = rows[0], rows[1]
        self.store.execute(
            "UPDATE config_versions SET active=0 WHERE id=?", (current["id"],))
        self.store.execute(
            "UPDATE config_versions SET active=1 WHERE id=?", (previous["id"],))
        return {"key": key, "rolled_back_from": current["version"],
                "active_version": previous["version"],
                "value": json.loads(previous["value"])}

    def active_config(self, tenant_id: str, key: str) -> dict | None:
        row = self.store.query_one(
            "SELECT * FROM config_versions WHERE tenant_id=? AND key=? AND active=1",
            (tenant_id, key))
        if not row:
            return None
        return {"key": key, "version": row["version"],
                "value": json.loads(row["value"])}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
