# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""DUKE Phases 2-10 test suite (stdlib unittest)."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from duke.core.auth import AuthManager
from duke.core.billing import BillingEngine, TenantManager, sign_payload
from duke.core.coordinator import Coordinator, detect_conflicts, topo_order
from duke.core.dashboard import make_handler
from duke.core.engine import DukeEngine
from duke.core.improvement import ImprovementEngine, ImprovementError
from duke.core.indexing import index_repository, retrieve_context
from duke.core.integrations import discover_integrations
from duke.core.memory import Memory
from duke.core.planning import build_plan
from duke.core.policy import Policy
from duke.core.qualification import (benchmark_discovery, disaster_recovery_drill,
                                     gate_evaluation)
from duke.core.recovery import RecoveryEngine
from duke.core.reliability import (HealthMonitor, ManagedService,
                                   demo_service_argv, remediate_service)
from duke.core.store import Store
from duke.core.supervisor import Supervisor
from duke.core.tasks import TaskManager
from duke.core.workers import JobQueue, Scheduler, WorkerRegistry, serve_worker


def make_store(test) -> Store:
    d = tempfile.mkdtemp(prefix="duke-p-")
    test.addCleanup(shutil.rmtree, d, True)
    return Store(os.path.join(d, "test.db"))


def make_project(test) -> str:
    d = tempfile.mkdtemp(prefix="duke-proj-")
    test.addCleanup(shutil.rmtree, d, True)
    with open(os.path.join(d, "app.py"), "w") as f:
        f.write("VALUE = 1\n")
    return d


def free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestPhase2IndexingResume(unittest.TestCase):
    def test_index_and_retrieve(self):
        store = make_store(self)
        root = make_project(self)
        with open(os.path.join(root, "billing.py"), "w") as f:
            f.write("def charge_invoice(amount):\n    return amount * 2\n")
        mem = Memory(store)
        res = index_repository(mem, "t1", root)
        self.assertGreaterEqual(res["files_indexed"], 2)
        hits = retrieve_context(mem, "t1", "charge_invoice billing")
        self.assertTrue(any("charge_invoice" in h["content"] for h in hits))

    def test_resume_from_checkpoint_new_store_instance(self):
        # Build a task, simulate a crash after step 1 (state EXECUTING,
        # progress=1, step-1 file already written), then resume using a
        # NEW Store instance on the same DB file (process restart).
        d = tempfile.mkdtemp(prefix="duke-resume-")
        self.addCleanup(shutil.rmtree, d, True)
        db = os.path.join(d, "duke.db")
        root = make_project(self)
        store = Store(db)
        tm = TaskManager(store)
        actions = [{"op": "file.create", "path": "a.py", "content": "A=1\n"},
                   {"op": "file.create", "path": "b.py", "content": "B=2\n"}]
        t = tm.create("t1", "two files", scope={"root": root, "actions": actions},
                      acceptance_criteria=[{"kind": "file_exists", "path": "a.py"},
                                           {"kind": "file_exists", "path": "b.py"}])
        engine = DukeEngine(store)
        plan = build_plan(t.to_dict(), {})
        engine._evidence("t1", t.id, "plan", plan, t.row["trace_id"])
        for s in ("DISCOVERING", "ANALYZING", "PLANNING", "EXECUTING"):
            t.transition(s, "setup")
        with open(os.path.join(root, "a.py"), "w") as f:
            f.write("A=1\n")
        engine._set_progress(t.id, plan["digest"], 1)
        # "restart": brand-new objects, same DB file
        store2 = Store(db)
        report = DukeEngine(store2).resume_task("t1", t.id)
        self.assertEqual(report["state"], "COMPLETED")
        self.assertEqual(report["resumed_from_step"], 1)
        steps = report["stages"]["execution"]["steps"]
        self.assertEqual(steps[0]["status"], "SKIPPED_CHECKPOINT")
        self.assertEqual(steps[1]["status"], "DONE")
        self.assertTrue(os.path.exists(os.path.join(root, "b.py")))


class TestPhase3Coordination(unittest.TestCase):
    def test_topo_and_cycle(self):
        subs = [{"id": "b", "depends_on": ["a"]}, {"id": "a", "depends_on": []}]
        self.assertEqual([s["id"] for s in topo_order(subs)], ["a", "b"])
        with self.assertRaises(ValueError):
            topo_order([{"id": "a", "depends_on": ["b"]},
                        {"id": "b", "depends_on": ["a"]}])

    def test_conflicts(self):
        subs = [{"id": "a", "capability": "file.create", "writes": ["x.py"]},
                {"id": "b", "capability": "file.create", "writes": ["x.py"]}]
        conflicts = detect_conflicts(subs)
        self.assertEqual(len(conflicts), 1)
        self.assertFalse(conflicts[0]["resolvable_by_order"])
        subs[1]["depends_on"] = ["a"]
        self.assertTrue(detect_conflicts(subs)[0]["resolvable_by_order"])

    def test_plan_and_reassign(self):
        store = make_store(self)
        coord = Coordinator(store)
        subs = [{"id": "s1", "capability": "plan.create", "writes": []},
                {"id": "s2", "capability": "verify.run", "depends_on": ["s1"],
                 "writes": []}]
        plan = coord.plan_objective("t1", "task-x", subs)
        self.assertEqual(plan["status"], "PLANNED")
        self.assertEqual(plan["order"], ["s1", "s2"])
        # file.create is also declared by documentation-agent -> reassignment
        self.assertEqual(coord.reassign("t1", "task-x",
                                        {"id": "z", "capability": "file.create"},
                                        "implementation-agent"),
                         "documentation-agent")
        # a capability nobody declares -> no reassignment possible
        self.assertIsNone(coord.reassign("t1", "task-x",
                                         {"id": "z", "capability": "deploy.production"},
                                         "infrastructure-agent"))
        # test.run is declared only by testing-agent -> no fallback exists
        self.assertIsNone(coord.reassign("t1", "task-x",
                                         {"id": "z", "capability": "test.run"},
                                         "testing-agent"))


class TestPhase4Reliability(unittest.TestCase):
    def test_fault_injection_recovery(self):
        store = make_store(self)
        port = free_port()
        svc = ManagedService("demo", demo_service_argv(port), os.getcwd(),
                             f"http://127.0.0.1:{port}/health")
        svc.start()
        try:
            self.assertTrue(svc.wait_healthy(10))
            svc.kill_hard()
            self.assertFalse(svc.healthy())
            result = remediate_service(store, "t1", svc, RecoveryEngine(store))
            self.assertTrue(result["recovered"])
            self.assertTrue(svc.healthy())
        finally:
            svc.stop()

    def test_health_monitor(self):
        store = make_store(self)
        port = free_port()
        svc = ManagedService("demo2", demo_service_argv(port), os.getcwd(),
                             f"http://127.0.0.1:{port}/health")
        svc.start()
        try:
            self.assertTrue(svc.wait_healthy(10))
            hm = HealthMonitor(store)
            reg = hm.register("t1", "demo2", f"http://127.0.0.1:{port}/health")
            res = hm.check("t1", reg["id"])
            self.assertEqual(res["state"], "up")
        finally:
            svc.stop()
        res = hm.check("t1", reg["id"])
        self.assertEqual(res["state"], "down")

    def test_rollback_on_failed_verification(self):
        store = make_store(self)
        root = make_project(self)
        tm = TaskManager(store)
        t = tm.create("t1", "modify then fail",
                      scope={"root": root, "rollback": True, "actions": [
                          {"op": "file.modify", "path": "app.py",
                           "content": "VALUE = 999\n"},
                          {"op": "file.create", "path": "extra.py",
                           "content": "X=1\n"}]},
                      acceptance_criteria=[{"kind": "file_exists",
                                            "path": "missing.py"}])
        report = DukeEngine(store).run_task("t1", t.id)
        self.assertEqual(report["state"], "ROLLED_BACK")
        with open(os.path.join(root, "app.py")) as f:
            self.assertEqual(f.read(), "VALUE = 1\n")
        self.assertFalse(os.path.exists(os.path.join(root, "extra.py")))


class TestPhase5AuthIntegrations(unittest.TestCase):
    def test_users_sessions_keys(self):
        store = make_store(self)
        am = AuthManager(store)
        am.create_user("t1", "devin", "long-password-123", "admin")
        self.assertIsNone(am.authenticate("t1", "devin", "wrong-password"))
        sess = am.authenticate("t1", "devin", "long-password-123")
        self.assertIsNotNone(sess)
        who = am.validate_session(sess["token"])
        self.assertEqual(who["username"], "devin")
        self.assertEqual(who["role"], "admin")
        key = am.issue_api_key("t1", "ci")
        self.assertEqual(am.validate_api_key(key["key"])["label"], "ci")
        am.revoke_api_key("t1", "ci")
        self.assertIsNone(am.validate_api_key(key["key"]))

    def test_integration_discovery(self):
        ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ws, True)
        os.makedirs(os.path.join(ws, "java1kind-aegis"))
        with open(os.path.join(ws, "java1kind-aegis", "start.sh"), "w") as f:
            f.write("#!/bin/sh\n")
        results = {r["name"]: r for r in discover_integrations(ws)}
        self.assertEqual(results["AEGIS"]["status"], "DISCOVERED")
        self.assertFalse(results["AEGIS"]["integrated"])
        self.assertEqual(results["MECC"]["status"], "NOT_PRESENT")


class TestPhase6Workers(unittest.TestCase):
    def test_queue_idempotency_and_lease_reclaim(self):
        store = make_store(self)
        q = JobQueue(store)
        r1 = q.enqueue("t1", "command", {"argv": ["python3", "-c", "pass"]}, "key-1")
        r2 = q.enqueue("t1", "command", {"argv": ["python3", "-c", "pass"]}, "key-1")
        self.assertFalse(r1["duplicate"])
        self.assertTrue(r2["duplicate"])
        self.assertEqual(r1["job"]["id"], r2["job"]["id"])
        job = q.claim("t1", "worker-A", lease_seconds=-1)
        self.assertEqual(job["worker_id"], "worker-A")
        reclaimed = q.claim("t1", "worker-B", lease_seconds=30)
        self.assertEqual(reclaimed["id"], job["id"])
        self.assertEqual(reclaimed["worker_id"], "worker-B")
        self.assertTrue(q.complete(job["id"], "worker-B", {"ok": True}))
        self.assertFalse(q.complete(job["id"], "worker-A", {"ok": True}))

    def test_dispatch_to_real_worker_and_failure_requeue(self):
        store = make_store(self)
        root = make_project(self)
        server = serve_worker("w1", root)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            reg = WorkerRegistry(store)
            reg.register("t1", "w1", f"http://127.0.0.1:{port}", ["command"])
            q = JobQueue(store)
            q.enqueue("t1", "command",
                      {"argv": ["python3", "-c", "print('job-ok')"]}, "job-key-1")
            sched = Scheduler(store)
            out = sched.dispatch_once("t1", "w1", f"http://127.0.0.1:{port}")
            self.assertEqual(out["outcome"], "completed")
            q.enqueue("t1", "file.create",
                      {"path": "made.py", "content": "M=1\n"}, "job-key-2")
            out = sched.dispatch_once("t1", "w1", f"http://127.0.0.1:{port}")
            self.assertEqual(out["outcome"], "completed")
            self.assertTrue(os.path.exists(os.path.join(root, "made.py")))
            # dead worker -> requeue
            q.enqueue("t1", "command", {"argv": ["python3", "-c", "pass"]}, "job-key-3")
            out = sched.dispatch_once("t1", "w-dead", "http://127.0.0.1:1")
            self.assertEqual(out["outcome"], "requeued")
        finally:
            server.shutdown()


class TestPhase7Dashboard(unittest.TestCase):
    def test_new_endpoints(self):
        store = make_store(self)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, "t1"))
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            for path in ("/api/jobs", "/api/workers", "/api/services",
                         "/api/evidence", "/api/tenants", "/api/improvements",
                         "/api/integrations", "/api/agents", "/api/memory"):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}",
                                            timeout=5) as r:
                    data = json.loads(r.read().decode())
                    self.assertIsInstance(data, list, path)
        finally:
            server.shutdown()


class TestPhase8Billing(unittest.TestCase):
    def test_tenants_and_webhook_idempotent(self):
        store = make_store(self)
        tenants = TenantManager(store)
        t = tenants.create("Acme", "professional")
        be = BillingEngine(store, "whsec_test")
        event = {"id": "evt_1", "type": "subscription.updated",
                 "data": {"tenant_id": t["id"], "plan": "enterprise",
                          "current_period_end": 9999999999}}
        body = json.dumps(event).encode()
        sig = sign_payload("whsec_test", body)
        r = be.handle_webhook(body, sig)
        self.assertTrue(r["accepted"])
        self.assertFalse(r["duplicate"])
        rec = be.reconcile(t["id"])
        # tenant plan field stays 'professional' (created), subscription
        # plan is enterprise -> reconcile reports the sub state directly
        self.assertEqual(rec["subscription"]["plan"], "enterprise")
        r2 = be.handle_webhook(body, sig)
        self.assertTrue(r2["duplicate"])
        self.assertEqual(be.reconcile(t["id"])["billing_events"], 1)
        self.assertFalse(be.handle_webhook(body, "bad-sig")["accepted"])
        fail_event = {"id": "evt_2", "type": "invoice.payment_failed",
                      "data": {"tenant_id": t["id"]}}
        fb = json.dumps(fail_event).encode()
        be.handle_webhook(fb, sign_payload("whsec_test", fb))
        self.assertEqual(be.reconcile(t["id"])["subscription"]["status"], "past_due")


class TestPhase9Improvement(unittest.TestCase):
    def test_governance_boundary_and_promotion(self):
        store = make_store(self)
        sup = Supervisor(store, Policy(), authorized_roots=[os.getcwd()])
        eng = ImprovementEngine(store, sup)
        with self.assertRaises(ImprovementError):
            eng.propose("t1", "weaken policy", "policy.enforcement", {})
        imp = eng.propose("t1", "raise exec timeout", "executor.timeout",
                          {"config_key": "executor.timeout_s", "config_value": 180})
        out = eng.run_experiment("t1", imp["id"],
                                 lambda: {"benefit": 0.2, "regression": 0.0,
                                          "detail": "fewer timeouts in fixture runs"})
        self.assertEqual(out["state"], "VERIFIED")
        eng.review("t1", imp["id"], True)
        with self.assertRaises(ImprovementError):
            eng.promote("t1", imp["id"], "no-such-approval")
        ap = sup.request_approval("t1", imp["id"], "", "config.promote",
                                  "config:executor.timeout_s", "high")
        sup.grant_approval("t1", ap["id"], "operator")
        promoted = eng.promote("t1", imp["id"], ap["id"])
        self.assertEqual(promoted["state"], "RELEASED")
        cfg = eng.active_config("t1", "executor.timeout_s")
        self.assertEqual(cfg["value"], 180)
        self.assertEqual(cfg["version"], 1)
        # second promotion then rollback
        imp2 = eng.propose("t1", "raise again", "executor.timeout",
                           {"config_key": "executor.timeout_s", "config_value": 240})
        eng.run_experiment("t1", imp2["id"],
                           lambda: {"benefit": 0.1, "regression": 0.0, "detail": "ok"})
        eng.review("t1", imp2["id"], True)
        ap2 = sup.request_approval("t1", imp2["id"], "", "config.promote",
                                   "config:executor.timeout_s", "high")
        sup.grant_approval("t1", ap2["id"], "operator")
        eng.promote("t1", imp2["id"], ap2["id"])
        self.assertEqual(eng.active_config("t1", "executor.timeout_s")["value"], 240)
        rb = eng.rollback_config("t1", "executor.timeout_s")
        self.assertEqual(rb["value"], 180)

    def test_regression_rejects(self):
        store = make_store(self)
        eng = ImprovementEngine(store, Supervisor(store))
        imp = eng.propose("t1", "bad idea", "planner.heuristic",
                          {"config_key": "x", "config_value": 1})
        out = eng.run_experiment("t1", imp["id"],
                                 lambda: {"benefit": 0.3, "regression": 0.5,
                                          "detail": "regressed"})
        self.assertEqual(out["state"], "REJECTED")


class TestPhase10Qualification(unittest.TestCase):
    def test_benchmarks_and_dr_drill(self):
        store = make_store(self)
        root = make_project(self)
        bench = benchmark_discovery(root, runs=2)
        self.assertEqual(bench["files"], 1)
        self.assertEqual(len(bench["runs_s"]), 2)
        tm = TaskManager(store)
        tm.create("t1", "drill task", scope={"root": root, "actions": []})
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        drill = disaster_recovery_drill(store.path, d)
        self.assertEqual(drill["drill_result"], "PASS")
        self.assertEqual(drill["restore_validation"]["tasks"], 1)

    def test_gate_evaluation_never_upgrades(self):
        out = gate_evaluation({"A": ("PASS", ""), "B": ("PASS", "32/32 tests")})
        self.assertEqual(out["gates"]["A"]["status"], "BLOCKED")
        self.assertEqual(out["gates"]["B"]["status"], "PASS")
        self.assertEqual(out["verdict"], "EVIDENCE_PACKAGE_COMPLETE_NOT_CERTIFIED")


if __name__ == "__main__":
    unittest.main()
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
