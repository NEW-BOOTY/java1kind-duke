# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""DUKE Phase 0/1 test suite (stdlib unittest). Run:
    python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from duke.core import discovery as discovery_mod
from duke.core.agents import AgentRegistry
from duke.core.analysis import identify_format, inspect_archive
from duke.core.architecture import reconstruct
from duke.core.crypto import (b64u_decode, ed25519_public_key, ed25519_sign,
                              ed25519_verify, sha256_hex)
from duke.core.dashboard import make_handler
from duke.core.engine import DukeEngine
from duke.core.execution import ExecutionError, SecureExecutor
from duke.core.licensing import LicenseManager
from duke.core.memory import Memory
from duke.core.model_router import LocalDeterministicProvider, ModelRouter
from duke.core.planning import build_plan
from duke.core.policy import Policy
from duke.core.recovery import RecoveryEngine
from duke.core.security_scan import assess, build_sbom, scan_secrets
from duke.core.state_machine import TransitionError, validate_transition
from duke.core.store import Store
from duke.core.supervisor import Supervisor
from duke.core.tasks import TaskManager
from duke.core.verification import Verifier
from duke.core.weaving import RestAdapter, validate_schema
from http.server import ThreadingHTTPServer


def make_store(test) -> Store:
    d = tempfile.mkdtemp(prefix="duke-test-")
    test.addCleanup(shutil.rmtree, d, True)
    return Store(os.path.join(d, "test.db"))


def make_project(test) -> str:
    d = tempfile.mkdtemp(prefix="duke-proj-")
    test.addCleanup(shutil.rmtree, d, True)
    with open(os.path.join(d, "app.py"), "w") as f:
        f.write("from flask import Flask\napp = Flask(__name__)\n\n"
                "@app.get('/health')\ndef health():\n    return {'status': 'ok'}\n")
    with open(os.path.join(d, "requirements.txt"), "w") as f:
        f.write("flask==3.0.0\npytest==8.0.0\n")
    with open(os.path.join(d, "test_app.py"), "w") as f:
        f.write("def test_ok():\n    assert True\n")
    return d


class TestCrypto(unittest.TestCase):
    def test_rfc8032_vector(self):
        seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        pk = ed25519_public_key(seed)
        self.assertEqual(pk.hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = ed25519_sign(seed, b"")
        self.assertTrue(ed25519_verify(pk, b"", sig))
        self.assertFalse(ed25519_verify(pk, b"tampered", sig))

    def test_sha(self):
        self.assertEqual(sha256_hex(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")


class TestStateMachine(unittest.TestCase):
    def test_legal(self):
        validate_transition("RECEIVED", "DISCOVERING")
        validate_transition("VERIFYING", "COMPLETED")

    def test_illegal(self):
        with self.assertRaises(TransitionError):
            validate_transition("RECEIVED", "COMPLETED")
        with self.assertRaises(TransitionError):
            validate_transition("COMPLETED", "EXECUTING")


class TestStoreAudit(unittest.TestCase):
    def test_chain_valid_and_tamper_detected(self):
        s = make_store(self)
        s.audit("t1", "op", "a", "x")
        s.audit("t1", "op", "b", "y")
        self.assertTrue(s.verify_audit_chain())
        s.execute("UPDATE audit_log SET detail='tampered' WHERE id=1")
        self.assertFalse(s.verify_audit_chain())

    def test_meters(self):
        s = make_store(self)
        self.assertEqual(s.meter_inc("t1", "m"), 1)
        self.assertEqual(s.meter_inc("t1", "m", 4), 5)
        self.assertEqual(s.meter_get("t2", "m"), 0)


class TestMemory(unittest.TestCase):
    def test_put_search_invalidate_isolation(self):
        s = make_store(self)
        m = Memory(s)
        r = m.put("t1", "repository", "the billing service uses postgres and redis",
                  source="discovery", project="billing")
        m.put("t1", "failure", "redis connection timeout during deploy",
              source="execution", project="billing")
        hits = m.search("t1", "redis timeout")
        self.assertTrue(hits)
        self.assertEqual(m.search("t2", "redis"), [])
        m.invalidate("t1", r["id"])
        self.assertEqual(m.search("t1", "postgres redis"), [
            h for h in m.search("t1", "postgres redis") if h["id"] != r["id"]])

    def test_bad_category(self):
        m = Memory(make_store(self))
        with self.assertRaises(ValueError):
            m.put("t1", "bogus", "x", source="s")


class TestDiscoveryArchitecture(unittest.TestCase):
    def test_discover(self):
        root = make_project(self)
        d = discovery_mod.discover(root)
        self.assertEqual(d["languages"].get("Python"), 2)
        self.assertIn("flask", " ".join(d["dependencies"]))
        self.assertEqual(d["test_file_count"], 1)
        self.assertEqual(d["entry_points"], ["app.py"])

    def test_reconstruct(self):
        root = make_project(self)
        d = discovery_mod.discover(root)
        a = reconstruct(root, d)
        self.assertTrue(any(r["route"] == "/health" for r in a["api_inventory"]))
        self.assertIn("build_graph", a)


class TestSupervisor(unittest.TestCase):
    def setUp(self):
        self.store = make_store(self)
        self.root = make_project(self)
        self.sup = Supervisor(self.store, Policy(), authorized_roots=[self.root])

    def test_standing_allowed(self):
        d = self.sup.authorize("t1", "planning-agent", "repo.discover", target=self.root)
        self.assertTrue(d.allowed)

    def test_prohibited_absolute(self):
        d = self.sup.authorize("t1", "implementation-agent", "policy.modify")
        self.assertFalse(d.allowed)
        self.assertEqual(d.decision, "prohibited")
        d2 = self.sup.authorize("t1", "operator", "supervisor.disable")
        self.assertFalse(d2.allowed)

    def test_scope_denied(self):
        d = self.sup.authorize("t1", "implementation-agent", "file.create",
                               target="/etc/passwd")
        self.assertFalse(d.allowed)

    def test_approval_flow_single_use_plan_bound(self):
        ap = self.sup.request_approval("t1", "task-1", "digestX", "file.delete",
                                       os.path.join(self.root, "app.py"), "high")
        d = self.sup.authorize("t1", "implementation-agent", "file.delete",
                               target=os.path.join(self.root, "app.py"),
                               task_id="task-1", plan_digest="digestX",
                               approval_id=ap["id"])
        self.assertFalse(d.allowed)  # still pending
        self.sup.grant_approval("t1", ap["id"], "operator")
        d = self.sup.authorize("t1", "implementation-agent", "file.delete",
                               target=os.path.join(self.root, "app.py"),
                               task_id="task-1", plan_digest="digestX",
                               approval_id=ap["id"])
        self.assertTrue(d.allowed)
        # second use must fail (single-use)
        d = self.sup.authorize("t1", "implementation-agent", "file.delete",
                               target=os.path.join(self.root, "app.py"),
                               task_id="task-1", plan_digest="digestX",
                               approval_id=ap["id"])
        self.assertFalse(d.allowed)
        # wrong plan digest must fail with a fresh approval
        ap2 = self.sup.request_approval("t1", "task-1", "digestX", "file.delete",
                                        os.path.join(self.root, "app.py"), "high")
        self.sup.grant_approval("t1", ap2["id"], "operator")
        d = self.sup.authorize("t1", "implementation-agent", "file.delete",
                               target=os.path.join(self.root, "app.py"),
                               task_id="task-1", plan_digest="OTHER",
                               approval_id=ap2["id"])
        self.assertFalse(d.allowed)


class TestExecutor(unittest.TestCase):
    def setUp(self):
        self.root = make_project(self)
        self.ex = SecureExecutor([self.root])

    def test_run_ok(self):
        r = self.ex.run(["python3", "-c", "print('hi')"], cwd=self.root)
        self.assertEqual(r["exit_code"], 0)
        self.assertIn("hi", r["stdout"])

    def test_prohibited_and_unlisted(self):
        with self.assertRaises(ExecutionError):
            self.ex.run(["rm", "-rf", "."], cwd=self.root)
        with self.assertRaises(ExecutionError):
            self.ex.run(["curl", "http://example.com"], cwd=self.root)
        with self.assertRaises(ExecutionError):
            self.ex.run(["python3", "-c", "x"], cwd="/tmp")

    def test_timeout(self):
        r = self.ex.run(["python3", "-c", "import time; time.sleep(5)"],
                        cwd=self.root, timeout=1)
        self.assertTrue(r["timed_out"])


class TestPlanningVerification(unittest.TestCase):
    def test_plan_digest_binds_content(self):
        task = {"id": "task-1", "objective": "x", "recovery_strategy": "rb",
                "scope": json.dumps({"root": "/r", "actions": [{"op": "file.create", "path": "a.py"}]}),
                "acceptance_criteria": json.dumps([])}
        p1 = build_plan(task, {})
        task2 = dict(task)
        task2["scope"] = json.dumps({"root": "/r", "actions": [{"op": "file.create", "path": "b.py"}]})
        p2 = build_plan(task2, {})
        self.assertNotEqual(p1["digest"], p2["digest"])
        self.assertFalse(p1["requires_approval"])

    def test_delete_requires_approval(self):
        task = {"id": "task-1", "objective": "x", "recovery_strategy": "rb",
                "scope": json.dumps({"root": "/r", "actions": [{"op": "file.delete", "path": "a.py"}]}),
                "acceptance_criteria": json.dumps([])}
        self.assertTrue(build_plan(task, {})["requires_approval"])

    def test_verifier(self):
        store = make_store(self)
        root = make_project(self)
        v = Verifier(store, SecureExecutor([root]), root)
        res = v.verify([{"kind": "file_exists", "path": "app.py"},
                        {"kind": "syntax_ok", "path": "app.py"},
                        {"kind": "file_exists", "path": "nope.py"},
                        {"kind": "bogus_kind"}])
        self.assertEqual(res["overall"], "FAIL")
        self.assertEqual(res["passed"], 2)
        res2 = v.verify([{"kind": "file_exists", "path": "app.py"}])
        self.assertEqual(res2["overall"], "PASS")
        res3 = v.verify([])
        self.assertEqual(res3["overall"], "FAIL")  # no criteria, no completion claim


class TestEngineE2E(unittest.TestCase):
    def test_standing_task_completes(self):
        store = make_store(self)
        root = make_project(self)
        tm = TaskManager(store)
        t = tm.create("t1", "create module",
                      scope={"root": root, "actions": [
                          {"op": "file.create", "path": "newmod.py",
                           "content": "VALUE = 42\n"}]},
                      acceptance_criteria=[
                          {"kind": "file_exists", "path": "newmod.py"},
                          {"kind": "syntax_ok", "path": "newmod.py"}])
        report = DukeEngine(store).run_task("t1", t.id)
        self.assertEqual(report["state"], "COMPLETED")
        self.assertTrue(os.path.exists(os.path.join(root, "newmod.py")))
        self.assertEqual(store.meter_get("t1", "tasks_completed"), 1)
        self.assertTrue(store.verify_audit_chain())

    def test_approval_gated_delete_flow(self):
        store = make_store(self)
        root = make_project(self)
        tm = TaskManager(store)
        t = tm.create("t1", "delete app",
                      scope={"root": root, "actions": [
                          {"op": "file.delete", "path": "app.py"}]},
                      acceptance_criteria=[
                          {"kind": "command_succeeds",
                           "argv": ["python3", "-c",
                                    "import os,sys; sys.exit(0 if not os.path.exists('app.py') else 1)"]}])
        engine = DukeEngine(store)
        r1 = engine.run_task("t1", t.id)
        self.assertEqual(r1["state"], "AWAITING_AUTHORIZATION")
        self.assertTrue(os.path.exists(os.path.join(root, "app.py")))
        sup = Supervisor(store, Policy(), authorized_roots=[root])
        ap = sup.request_approval("t1", t.id, r1["plan_digest"], "file.delete",
                                  os.path.join(root, "app.py"), "high")
        sup.grant_approval("t1", ap["id"], "operator")
        r2 = engine.run_task("t1", t.id, {"file.delete": ap["id"]})
        self.assertEqual(r2["state"], "COMPLETED")
        self.assertFalse(os.path.exists(os.path.join(root, "app.py")))

    def test_verification_failure_marks_failed(self):
        store = make_store(self)
        root = make_project(self)
        tm = TaskManager(store)
        t = tm.create("t1", "create module bad criteria",
                      scope={"root": root, "actions": [
                          {"op": "file.create", "path": "m.py", "content": "X=1\n"}]},
                      acceptance_criteria=[{"kind": "file_exists", "path": "missing.py"}])
        report = DukeEngine(store).run_task("t1", t.id)
        self.assertEqual(report["state"], "FAILED")


class TestLicensing(unittest.TestCase):
    def test_issue_verify_tamper_entitlement(self):
        store = make_store(self)
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        lm = LicenseManager(store, d)
        issued = lm.issue("t1", "evaluation")
        v = lm.verify(issued["token"])
        self.assertTrue(v["valid"])
        self.assertEqual(v["payload"]["plan"], "evaluation")
        body, sig = issued["token"].split(".")
        tampered = body + "." + ("A" * len(sig))
        self.assertFalse(lm.verify(tampered)["valid"])
        chk = lm.check_entitlement("t1", "evaluation")
        self.assertTrue(chk["allowed"])
        self.assertEqual(chk["limit"], 25)


class TestSecurityScan(unittest.TestCase):
    def test_secret_detected_value_not_recorded(self):
        root = make_project(self)
        with open(os.path.join(root, "bad.py"), "w") as f:
            f.write('aws = "AKIAIOSFODNN7EXAMPLE"\n')
        findings = scan_secrets(root)
        self.assertTrue(any(x["id"] == "SEC-SECRET-AWS" for x in findings))
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", json.dumps(findings))

    def test_sbom(self):
        root = make_project(self)
        sbom = build_sbom(root, discovery_mod.discover(root))
        self.assertEqual(sbom["bomFormat"], "CycloneDX")
        self.assertTrue(sbom["components"])


class TestAgentsRecoveryRouterWeavingAnalysis(unittest.TestCase):
    def test_lease_conflict(self):
        store = make_store(self)
        reg = AgentRegistry(store)
        reg.register_all("t1")
        self.assertTrue(reg.lease("t1", "planning-agent", "task-1"))
        self.assertFalse(reg.lease("t1", "planning-agent", "task-2"))
        reg.release("t1", "planning-agent", "task-1")
        self.assertTrue(reg.lease("t1", "planning-agent", "task-2"))

    def test_recovery_classify_and_circuit(self):
        store = make_store(self)
        rec = RecoveryEngine(store)
        self.assertEqual(rec.classify("ModuleNotFoundError: x"), "dependency_failure")
        self.assertEqual(rec.classify("", timed_out=True), "timeout")
        for _ in range(5):
            rec.record("t1", "task-x", "unknown", "d", "r", False)
        self.assertTrue(rec.circuit_open("t1"))

    def test_router_sovereign_always_local(self):
        r = ModelRouter([LocalDeterministicProvider()], external_authorized=False)
        d = r.route("planning", sensitivity="sovereign")
        self.assertTrue(d["local"])

    def test_schema_validation(self):
        errs = validate_schema({"a": 1}, {"required": ["a", "b"],
                                          "properties": {"a": "integer"}})
        self.assertEqual(errs, ["missing required field: b"])
        self.assertEqual(validate_schema({"a": 1, "b": "x"},
                                         {"required": ["a", "b"],
                                          "properties": {"a": "integer", "b": "string"}}), [])

    def test_weaving_contract_against_dashboard(self):
        store = make_store(self)
        AgentRegistry(store).register_all("t1")
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, "t1"))
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            adapter = RestAdapter()
            res = adapter.contract_test(f"http://127.0.0.1:{port}", "/health",
                                        {"required": ["status"],
                                         "properties": {"status": "string"}})
            self.assertTrue(res["passed"])
        finally:
            server.shutdown()

    def test_analysis_formats(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "x.zip")
        import zipfile as zf
        with zf.ZipFile(p, "w") as z:
            z.writestr("a.txt", "hello")
        info = inspect_archive(p)
        self.assertTrue(info["archive"])
        self.assertEqual(info["entries"], ["a.txt"])
        self.assertFalse(info["executed"])


if __name__ == "__main__":
    unittest.main()
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
