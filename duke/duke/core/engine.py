# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""DUKE engine: drives the full engineering lifecycle for one task.

DISCOVER -> UNDERSTAND -> MODEL -> PLAN -> AUTHORIZE -> EXECUTE ->
VERIFY -> (RECOVER) -> COMPLETE, with structured artifacts and
machine-readable evidence at every stage. Fail-closed: any denied
authorization, failed step, or failed verification prevents COMPLETED.
"""
from __future__ import annotations

import json
import os
import time

from . import discovery as discovery_mod
from .agents import AgentRegistry, ImplementationAgent
from .architecture import reconstruct
from .execution import SecureExecutor
from .memory import Memory
from .observability import LOG, METRICS
from .planning import build_plan
from .policy import Policy
from .recovery import RecoveryEngine
from .security_scan import assess, build_sbom
from .store import Store, new_id
from .supervisor import Supervisor
from .tasks import TaskManager
from .verification import Verifier


class DukeEngine:
    def __init__(self, store: Store, policy: Policy | None = None):
        self.store = store
        self.policy = policy or Policy()
        self.tasks = TaskManager(store)
        self.memory = Memory(store)
        self.agents = AgentRegistry(store)
        self.recovery = RecoveryEngine(store)

    # -- evidence --
    def _evidence(self, tenant_id: str, task_id: str, kind: str,
                  payload: dict, trace_id: str) -> str:
        from .crypto import sha256_hex
        eid = new_id("ev")
        body = json.dumps(payload, sort_keys=True, default=str)
        self.store.execute(
            "INSERT INTO evidence(id,tenant_id,task_id,kind,payload,sha256,created_at,trace_id)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (eid, tenant_id, task_id, kind, body, sha256_hex(body.encode()),
             time.time(), trace_id))
        return eid

    def run_task(self, tenant_id: str, task_id: str,
                 approval_ids: dict[str, str] | None = None) -> dict:
        """approval_ids: map operation -> approval_id for approval-gated steps."""
        approval_ids = approval_ids or {}
        task = self.tasks.get(tenant_id, task_id)
        if not task:
            raise ValueError(f"task not found: {task_id}")
        trace = task.row["trace_id"]
        scope = task.to_dict()["scope"]
        root = os.path.realpath(scope.get("root", ""))
        if not root or not os.path.isdir(root):
            task.transition("BLOCKED", "scope root missing or not a directory")
            return {"task_id": task_id, "state": "BLOCKED",
                    "reason": "scope root missing"}
        supervisor = Supervisor(self.store, self.policy, authorized_roots=[root])
        executor = SecureExecutor(authorized_roots=[root])
        impl = ImplementationAgent(self.store, supervisor, executor)
        self.agents.register_all(tenant_id)
        report: dict = {"task_id": task_id, "trace_id": trace, "stages": {}}

        # RESUME: a task parked in AWAITING_AUTHORIZATION re-enters at the
        # authorization stage using its stored, digest-bound plan evidence.
        if task.state == "AWAITING_AUTHORIZATION":
            rows = self.store.query(
                "SELECT payload FROM evidence WHERE task_id=? AND kind='plan'"
                " ORDER BY created_at DESC LIMIT 1", (task_id,))
            if not rows:
                return {"task_id": task_id, "state": "AWAITING_AUTHORIZATION",
                        "reason": "no stored plan evidence to resume from"}
            plan = json.loads(rows[0]["payload"])
            report["stages"]["plan"] = {"digest": plan["digest"], "resumed": True}
            return self._execute_and_verify(tenant_id, task, root, supervisor,
                                            executor, impl, plan, approval_ids,
                                            trace, report)

        # DISCOVER
        task.transition("DISCOVERING", "repository discovery")
        disc = discovery_mod.discover(root)
        ev = self._evidence(tenant_id, task_id, "discovery", disc, trace)
        task.add_evidence_ref(ev)
        report["stages"]["discovery"] = {"evidence": ev, "files": disc["total_files"],
                                         "languages": disc["languages"]}
        self.memory.put(tenant_id, "repository",
                        f"Discovery of {root}: {disc['total_files']} files, "
                        f"languages={disc['languages']}, builds={disc['build_systems']}",
                        source="discovery", project=os.path.basename(root),
                        trust="observed", confidence=1.0)

        # ANALYZE (architecture reconstruction + security assessment)
        task.transition("ANALYZING", "architecture reconstruction and security scan")
        arch = reconstruct(root, disc)
        sec = assess(root, disc)
        sbom = build_sbom(root, disc)
        ev_arch = self._evidence(tenant_id, task_id, "architecture", arch, trace)
        ev_sec = self._evidence(tenant_id, task_id, "security", sec, trace)
        ev_sbom = self._evidence(tenant_id, task_id, "sbom", sbom, trace)
        for e in (ev_arch, ev_sec, ev_sbom):
            task.add_evidence_ref(e)
        report["stages"]["analysis"] = {
            "architecture_evidence": ev_arch, "security_evidence": ev_sec,
            "sbom_evidence": ev_sbom, "findings": sec["finding_count"],
            "risks": len(arch["risk_register"])}

        # PLAN
        task.transition("PLANNING", "execution plan")
        plan = build_plan(task.to_dict(), disc, self.policy)
        ev_plan = self._evidence(tenant_id, task_id, "plan", plan, trace)
        task.add_evidence_ref(ev_plan)
        report["stages"]["plan"] = {"evidence": ev_plan, "digest": plan["digest"],
                                    "risk": plan["risk_classification"],
                                    "requires_approval": plan["requires_approval"],
                                    "steps": len(plan["steps"])}
        if plan["has_prohibited"]:
            task.transition("BLOCKED", "plan contains prohibited operation")
            report["state"] = "BLOCKED"
            report["reason"] = "prohibited operation in plan"
            return report

        return self._execute_and_verify(tenant_id, task, root, supervisor,
                                        executor, impl, plan, approval_ids,
                                        trace, report)

    def _execute_and_verify(self, tenant_id, task, root, supervisor, executor,
                            impl, plan, approval_ids, trace, report):
        # AUTHORIZE + EXECUTE
        if plan["requires_approval"]:
            if task.state == "PLANNING":
                task.transition("AWAITING_AUTHORIZATION",
                                "plan contains approval-gated operations")
            missing = [s["operation"] for s in plan["steps"]
                       if s["authorization"] == "approval"
                       and s["operation"] not in approval_ids]
            if missing:
                report["state"] = "AWAITING_AUTHORIZATION"
                report["reason"] = f"approvals required for: {sorted(set(missing))}"
                report["plan_digest"] = plan["digest"]
                return report
            task.transition("EXECUTING", "approvals supplied")
        else:
            task.transition("EXECUTING", "standing-policy execution")

        return self._run_steps(tenant_id, task, root, executor, impl, plan,
                               approval_ids, trace, report, start_step=0)

    # -- Phase 2/4: checkpointed steps, file backups, rollback, resume --
    def _snapshot(self, task_id: str, root: str, action: dict) -> None:
        if action.get("op") not in ("file.create", "file.modify", "file.delete"):
            return
        if not action.get("path"):
            return
        from .crypto import sha256_hex
        real = os.path.realpath(os.path.join(root, action["path"]))
        existed = os.path.isfile(real)
        content = None
        if existed:
            with open(real, "rb") as fh:
                content = fh.read()
        self.store.execute(
            "INSERT INTO file_backups(task_id,path,existed,content,sha256,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (task_id, action["path"], 1 if existed else 0, content,
             sha256_hex(content) if content is not None else None, time.time()))

    def _set_progress(self, task_id: str, plan_digest: str, next_step: int) -> None:
        self.store.execute(
            "INSERT INTO task_progress(task_id,plan_digest,next_step,updated_at)"
            " VALUES(?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET"
            " plan_digest=excluded.plan_digest, next_step=excluded.next_step,"
            " updated_at=excluded.updated_at",
            (task_id, plan_digest, next_step, time.time()))

    def _progress(self, task_id: str) -> int:
        row = self.store.query_one(
            "SELECT next_step FROM task_progress WHERE task_id=?", (task_id,))
        return int(row["next_step"]) if row else 0

    def rollback(self, tenant_id: str, task, root: str) -> dict:
        rows = self.store.query(
            "SELECT * FROM file_backups WHERE task_id=? ORDER BY id DESC",
            (task.id,))
        restored = []
        for b in rows:
            real = os.path.realpath(os.path.join(root, b["path"]))
            if b["existed"]:
                os.makedirs(os.path.dirname(real) or root, exist_ok=True)
                with open(real, "wb") as f:
                    f.write(b["content"])
            elif os.path.exists(real):
                os.remove(real)
            restored.append(b["path"])
        self.store.audit(tenant_id, "reliability-agent", "rollback", task.id,
                         "restored", f"{len(restored)} files")
        return {"restored": restored}

    def resume_task(self, tenant_id: str, task_id: str,
                    approval_ids: dict | None = None) -> dict:
        """Resume an interrupted task from verified persistent state
        (Phase 2 exit gate). Works across process restarts: all state is
        read back from the store, never from process memory."""
        approval_ids = approval_ids or {}
        task = self.tasks.get(tenant_id, task_id)
        if not task:
            raise ValueError(f"task not found: {task_id}")
        if task.state == "AWAITING_AUTHORIZATION":
            return self.run_task(tenant_id, task_id, approval_ids)
        if task.state not in ("EXECUTING", "PAUSED", "RECOVERING", "FAILED"):
            return {"task_id": task_id, "state": task.state,
                    "reason": f"state {task.state} is not resumable"}
        scope = task.to_dict()["scope"]
        root = os.path.realpath(scope.get("root", ""))
        rows = self.store.query(
            "SELECT payload FROM evidence WHERE task_id=? AND kind='plan'"
            " ORDER BY created_at DESC LIMIT 1", (task_id,))
        if not rows:
            return {"task_id": task_id, "state": task.state,
                    "reason": "no stored plan evidence"}
        plan = json.loads(rows[0]["payload"])
        start = self._progress(task_id)
        trace = task.row["trace_id"]
        if task.state == "FAILED":
            task.transition("RECOVERING", "resume from persistent checkpoint")
        if task.state in ("EXECUTING",):
            task.transition("RECOVERING", "interrupted execution detected")
        if task.state == "RECOVERING":
            task.transition("EXECUTING", "resuming at checkpoint")
        elif task.state == "PAUSED":
            task.transition("EXECUTING", "resuming from pause")
        supervisor = Supervisor(self.store, self.policy, authorized_roots=[root])
        executor = SecureExecutor(authorized_roots=[root])
        impl = ImplementationAgent(self.store, supervisor, executor)
        report = {"task_id": task_id, "trace_id": trace,
                  "resumed_from_step": start, "stages": {}}
        return self._run_steps(tenant_id, task, root, executor, impl, plan,
                               approval_ids, trace, report, start_step=start)

    def _run_steps(self, tenant_id, task, root, executor, impl, plan,
                   approval_ids, trace, report, start_step=0):
        self.agents.lease(tenant_id, "implementation-agent", task.id)
        step_results = []
        failed = False
        for idx, step in enumerate(plan["steps"]):
            if idx < start_step:
                step_results.append({"action": step["action"],
                                     "status": "SKIPPED_CHECKPOINT"})
                continue
            action = step["action"]
            self._snapshot(task.id, root, action)
            appr = approval_ids.get(step["operation"])
            r = impl.execute_action(tenant_id, task, root, action,
                                    plan["digest"], appr, trace)
            step_results.append(r)
            if r["status"] in ("DENIED", "FAILED"):
                failed = True
                break
            self._set_progress(task.id, plan["digest"], idx + 1)
        self.agents.release(tenant_id, "implementation-agent", task.id)
        ev_exec = self._evidence(tenant_id, task.id, "execution",
                                 {"steps": step_results}, trace)
        task.add_evidence_ref(ev_exec)
        report["stages"]["execution"] = {"evidence": ev_exec, "steps": step_results}
        METRICS.inc("tasks_executed")

        if failed:
            task.transition("FAILED", "execution step failed or denied")
            cls = self.recovery.classify(json.dumps(step_results)[:500])
            rec = self.recovery.record(tenant_id, task.id, cls,
                                       "execution step failed; see execution evidence",
                                       "no automatic remediation for failed file/command steps",
                                       False, trace)
            report["state"] = "FAILED"
            report["recovery"] = rec
            return report

        # VERIFY
        task.transition("VERIFYING", "acceptance criteria verification")
        verifier = Verifier(self.store, executor, root)
        criteria = task.to_dict()["acceptance_criteria"]
        vres = verifier.verify(criteria)
        ev_ver = self._evidence(tenant_id, task.id, "verification", vres, trace)
        task.add_evidence_ref(ev_ver)
        report["stages"]["verification"] = {"evidence": ev_ver,
                                            "overall": vres["overall"],
                                            "passed": vres["passed"],
                                            "total": vres["total"]}
        if vres["overall"] != "PASS":
            scope_now = task.to_dict()["scope"]
            if scope_now.get("rollback"):
                rb = self.rollback(tenant_id, task, root)
                task.transition("ROLLED_BACK",
                                "verification failed; file backups restored")
                rec = self.recovery.record(
                    tenant_id, task.id, "test_failure",
                    "acceptance criteria not satisfied; rollback executed",
                    f"restored {len(rb['restored'])} file(s) from pre-execution backups",
                    True, trace)
                report["state"] = "ROLLED_BACK"
                report["rollback"] = rb
                report["recovery"] = rec
                return report
            task.transition("FAILED", "verification failed")
            rec = self.recovery.record(tenant_id, task.id, "test_failure",
                                       "acceptance criteria not satisfied",
                                       "fix implementation and re-run; bounded by operator",
                                       False, trace)
            report["state"] = "FAILED"
            report["recovery"] = rec
            return report

        task.transition("COMPLETED", "all acceptance criteria verified")
        self.store.meter_inc(tenant_id, "tasks_month")
        self.store.meter_inc(tenant_id, "tasks_completed")
        self.memory.put(tenant_id, "execution",
                        f"Task {task.id} completed: {task.row['objective']}",
                        source="engine", trust="verified", confidence=1.0,
                        tags=["completed", plan["digest"]])
        task.set_result({"plan_digest": plan["digest"], "verification": vres["overall"],
                         "evidence_refs": json.loads(task.row["evidence_refs"])})
        report["state"] = "COMPLETED"
        LOG.log("task.completed", trace, task_id=task.id, tenant_id=tenant_id)
        return report
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
