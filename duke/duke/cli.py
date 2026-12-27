# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""DUKE command-line interface.

Usage:
  duke init
  duke discover <root>
  duke architecture <root>
  duke security <root>
  duke sbom <root>
  duke task create --objective "..." --root <path> --actions actions.json --criteria criteria.json
  duke task run <task_id> [--approval operation=approval_id ...]
  duke task list
  duke task show <task_id>
  duke approve request <task_id> <plan_digest> <operation> <target> <risk>
  duke approve grant <approval_id>
  duke approve deny <approval_id>
  duke memory search "<query>" [--category c]
  duke memory list
  duke agents
  duke audit verify
  duke license issue <plan>
  duke license verify <token>
  duke license pubkey
  duke capabilities
  duke analyze <file>            (static analysis / archive inspection)
  duke serve [--port 8785]
  duke demo                      (end-to-end bounded task on examples/sample_project)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .core import discovery as discovery_mod
from .core.agents import AgentRegistry
from .core.analysis import identify_format, inspect_archive
from .core.architecture import reconstruct
from .core.dashboard import serve
from .core.engine import DukeEngine
from .core.licensing import LicenseManager
from .core.memory import Memory
from .core.security_scan import assess, build_sbom
from .core.store import Store, default_db_path
from .core.supervisor import Supervisor
from .core.tasks import TaskManager

TENANT = os.environ.get("DUKE_TENANT", "default")

CAPABILITIES = {
    "task_state_machine": "VERIFIED",
    "repository_discovery": "VERIFIED",
    "architecture_reconstruction": "VERIFIED",
    "planning_engine": "VERIFIED",
    "supervisor_authorization": "VERIFIED",
    "approval_workflow_plan_bound_single_use": "VERIFIED",
    "secure_terminal_execution": "VERIFIED",
    "verification_engine": "VERIFIED",
    "persistent_cognitive_memory": "VERIFIED",
    "multi_agent_registry_and_leasing": "VERIFIED",
    "deterministic_agents": "VERIFIED",
    "llm_code_generation": "MISSING — no LLM is integrated; agents are deterministic",
    "model_router_local_sovereign": "VERIFIED",
    "external_model_providers": "BLOCKED — disabled unless explicitly configured and authorized",
    "recovery_engine": "VERIFIED — classification/recording/circuit breaker + live fault-injection remediation (kill -> restart -> verified healthy)",
    "file_backup_and_rollback": "VERIFIED — pre-execution snapshots, rollback on failed verification when scope.rollback is set",
    "repository_indexing_context_retrieval": "VERIFIED — Phase 2",
    "interrupted_task_resume": "VERIFIED — checkpointed steps resume across process restarts from persistent state",
    "multi_agent_coordination": "VERIFIED — delegation, DAG scheduling, conflict detection, reassignment",
    "protocol_weaving_rest_json": "VERIFIED",
    "protocol_weaving_graphql_grpc_kafka_etc": "MISSING",
    "reverse_engineering_static": "VERIFIED",
    "reverse_engineering_dynamic": "MISSING — unknown binaries are never executed",
    "security_secret_scan": "VERIFIED",
    "sbom_generation": "VERIFIED",
    "external_security_scanners": "MISSING — trivy/cosign/opa not installed on this host",
    "ed25519_signing_pure_python": "VERIFIED — RFC 8032 test vector passes",
    "enterprise_auth_local": "VERIFIED — PBKDF2 users, expiring sessions, revocable API keys; OIDC/SSO NOT implemented",
    "java1kind_integration_discovery": "VERIFIED — candidates inspected on disk; INTEGRATED claims require contract tests (none claimed yet)",
    "licensing_entitlements_metering": "VERIFIED",
    "tenant_management": "VERIFIED",
    "billing_webhook_signed_idempotent": "VERIFIED — HMAC-verified, idempotent, reconciles subscription state",
    "billing_stripe_live": "BLOCKED — no live provider configured; requires Devin's authorization + webhook secret",
    "dashboard_local": "VERIFIED",
    "command_center_react_next": "PARTIAL — stdlib local command center (tasks/agents/jobs/workers/services/evidence/tenants/improvements/integrations APIs)",
    "distributed_runtime": "VERIFIED (local multi-process profile) — durable queue, leases, heartbeats, idempotency; not a clustered HA control plane",
    "self_improvement_controlled": "VERIFIED — propose/experiment/review/approve/promote/rollback; governance targets prohibited",
    "qualification_evidence_package": "VERIFIED — benchmarks + DR drill + gate evaluation; verdict is NOT_CERTIFIED by design",
    "postgres_pgvector_neo4j_redis": "MISSING — SQLite by design for Profile A",
    "deployment": "MISSING — local only, not deployed",
    "production_qualification": "BLOCKED — no independent assessment; not production-ready",
}


def _store() -> Store:
    return Store(os.environ.get("DUKE_DB") or None)


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 0
    cmd = argv[0]
    store = _store()

    if cmd == "init":
        AgentRegistry(store).register_all(TENANT)
        lm = LicenseManager(store, os.path.join(os.path.dirname(store.path), "keys"))
        _print({"db": store.path, "tenant": TENANT,
                "license_pubkey": lm.public_key_hex(),
                "agents_registered": len(AgentRegistry(store).list(TENANT))})
        return 0

    if cmd == "capabilities":
        _print(CAPABILITIES)
        return 0

    if cmd == "discover":
        _print(discovery_mod.discover(argv[1]))
        return 0

    if cmd == "architecture":
        disc = discovery_mod.discover(argv[1])
        _print(reconstruct(os.path.realpath(argv[1]), disc))
        return 0

    if cmd == "security":
        disc = discovery_mod.discover(argv[1])
        _print(assess(os.path.realpath(argv[1]), disc))
        return 0

    if cmd == "sbom":
        disc = discovery_mod.discover(argv[1])
        _print(build_sbom(os.path.realpath(argv[1]), disc))
        return 0

    if cmd == "analyze":
        path = argv[1]
        if path.endswith((".zip", ".tar", ".tar.gz", ".tgz", ".jar", ".war")):
            _print(inspect_archive(path))
        else:
            _print(identify_format(path))
        return 0

    if cmd == "agents":
        AgentRegistry(store).register_all(TENANT)
        _print(AgentRegistry(store).list(TENANT))
        return 0

    if cmd == "audit":
        _print({"audit_chain_valid": store.verify_audit_chain()})
        return 0

    if cmd == "memory":
        mem = Memory(store)
        if argv[1] == "search":
            cat = None
            if "--category" in argv:
                cat = argv[argv.index("--category") + 1]
            _print(mem.search(TENANT, argv[2], category=cat))
        else:
            _print(mem.list(TENANT))
        return 0

    if cmd == "license":
        lm = LicenseManager(store, os.path.join(os.path.dirname(store.path), "keys"))
        if argv[1] == "issue":
            _print(lm.issue(TENANT, argv[2]))
        elif argv[1] == "verify":
            _print(lm.verify(argv[2]))
        elif argv[1] == "pubkey":
            _print({"public_key_hex": lm.public_key_hex()})
        elif argv[1] == "check":
            _print(lm.check_entitlement(TENANT, argv[2]))
        return 0

    if cmd == "approve":
        sup = Supervisor(store)
        if argv[1] == "request":
            _print(sup.request_approval(TENANT, argv[2], argv[3], argv[4], argv[5], argv[6]))
        elif argv[1] == "grant":
            _print(sup.grant_approval(TENANT, argv[2], "operator"))
        elif argv[1] == "deny":
            _print(sup.deny_approval(TENANT, argv[2], "operator"))
        return 0

    if cmd == "serve":
        port = 8785
        if "--port" in argv:
            port = int(argv[argv.index("--port") + 1])
        serve(store, TENANT, port=port)
        return 0

    if cmd == "task":
        tm = TaskManager(store)
        if argv[1] == "create":
            p = argparse.ArgumentParser()
            p.add_argument("--objective", required=True)
            p.add_argument("--root", required=True)
            p.add_argument("--actions", default="")
            p.add_argument("--criteria", default="")
            args = p.parse_args(argv[2:])
            actions = json.load(open(args.actions)) if args.actions else []
            criteria = json.load(open(args.criteria)) if args.criteria else []
            t = tm.create(TENANT, args.objective,
                          scope={"root": os.path.realpath(args.root), "actions": actions},
                          acceptance_criteria=criteria)
            _print(t.to_dict())
            return 0
        if argv[1] == "list":
            _print([t.to_dict() for t in tm.list(TENANT)])
            return 0
        if argv[1] == "show":
            t = tm.get(TENANT, argv[2])
            _print(t.to_dict() if t else {"error": "not found"})
            return 0
        if argv[1] == "run":
            approvals: dict[str, str] = {}
            rest = argv[3:]
            i = 0
            while i < len(rest):
                if rest[i] == "--approval" and i + 1 < len(rest):
                    k, v = rest[i + 1].split("=", 1)
                    approvals[k] = v
                    i += 2
                else:
                    i += 1
            engine = DukeEngine(store)
            _print(engine.run_task(TENANT, argv[2], approvals))
            return 0
        if argv[1] == "resume":
            approvals = {}
            rest = argv[3:]
            i = 0
            while i < len(rest):
                if rest[i] == "--approval" and i + 1 < len(rest):
                    k, v = rest[i + 1].split("=", 1)
                    approvals[k] = v
                    i += 2
                else:
                    i += 1
            _print(DukeEngine(store).resume_task(TENANT, argv[2], approvals))
            return 0

    if cmd == "index":
        from .core.indexing import index_repository, retrieve_context
        mem = Memory(store)
        if argv[1] == "repo":
            _print(index_repository(mem, TENANT, argv[2]))
        elif argv[1] == "search":
            _print(retrieve_context(mem, TENANT, argv[2]))
        return 0

    if cmd == "coordinate":
        from .core.coordinator import Coordinator
        plan = json.load(open(argv[1]))
        t = TaskManager(store).create(TENANT, plan.get("objective", "coordinated objective"),
                                      scope={"root": plan.get("root", "."),
                                             "actions": []})
        _print(Coordinator(store).plan_objective(TENANT, t.id, plan["subtasks"]))
        return 0

    if cmd == "services":
        from .core.reliability import HealthMonitor
        hm = HealthMonitor(store)
        if argv[1] == "register":
            _print(hm.register(TENANT, argv[2], argv[3]))
        elif argv[1] == "check":
            _print([hm.check(TENANT, s["id"]) for s in hm.list(TENANT)])
        else:
            _print(hm.list(TENANT))
        return 0

    if cmd == "jobs":
        from .core.workers import JobQueue, Scheduler, WorkerRegistry
        q = JobQueue(store)
        if argv[1] == "enqueue":
            payload = json.loads(argv[4]) if len(argv) > 4 else {}
            _print(q.enqueue(TENANT, argv[2], payload, argv[3]))
        elif argv[1] == "list":
            _print(q.list(TENANT))
        elif argv[1] == "workers":
            _print(WorkerRegistry(store).list(TENANT))
        elif argv[1] == "dispatch":
            _print(Scheduler(store).dispatch_once(TENANT, argv[2], argv[3]))
        return 0

    if cmd == "tenants":
        from .core.billing import TenantManager
        mgr = TenantManager(store)
        if argv[1] == "create":
            _print(mgr.create(argv[2], argv[3] if len(argv) > 3 else "evaluation"))
        else:
            _print(mgr.list())
        return 0

    if cmd == "users":
        from .core.auth import AuthManager
        am = AuthManager(store)
        if argv[1] == "create":
            _print(am.create_user(TENANT, argv[2], argv[3],
                                  argv[4] if len(argv) > 4 else "operator"))
        elif argv[1] == "apikey":
            _print(am.issue_api_key(TENANT, argv[2]))
        return 0

    if cmd == "integrations":
        from .core.integrations import discover_integrations
        ws = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        _print(discover_integrations(ws))
        return 0

    if cmd == "improve":
        from .core.improvement import ImprovementEngine
        sup = Supervisor(store)
        eng = ImprovementEngine(store, sup)
        if argv[1] == "propose":
            _print(eng.propose(TENANT, argv[2], argv[3], json.loads(argv[4])))
        elif argv[1] == "list":
            _print(store.query("SELECT id,title,target,state FROM improvements"
                               " WHERE tenant_id=?", (TENANT,)))
        elif argv[1] == "config":
            _print(eng.active_config(TENANT, argv[2]))
        elif argv[1] == "rollback-config":
            _print(eng.rollback_config(TENANT, argv[2]))
        return 0

    if cmd == "qualify":
        from .core.qualification import (benchmark_discovery, benchmark_memory,
                                         disaster_recovery_drill, gate_evaluation)
        out = {"benchmarks": {
                   "discovery_duke_repo": benchmark_discovery(
                       os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))),
                   "memory_search": benchmark_memory(store, TENANT)},
               "disaster_recovery": disaster_recovery_drill(
                   store.path, os.path.join(os.path.dirname(store.path), "drill")),
               "gates": gate_evaluation({})}
        _print(out)
        return 0

    if cmd == "demo":
        return _demo(store)

    print(f"unknown command: {cmd}\n{__doc__}")
    return 2


def _demo(store: Store) -> int:
    """End-to-end bounded task: DUKE adds a module + test to the sample
    project, verifies syntax, content and the full test suite."""
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "examples", "sample_project")
    work = os.path.join(base, "work")
    os.makedirs(work, exist_ok=True)
    # clean prior demo artifacts for repeatability
    for name in ("greeter.py", "test_greeter.py"):
        p = os.path.join(work, name)
        if os.path.exists(p):
            os.remove(p)
    tm = TaskManager(store)
    actions = [
        {"op": "file.create", "path": "greeter.py",
         "content": "# Copyright © 2026 Devin B. Royal. All Rights Reserved.\n"
                    "\"\"\"Greeting module added by a DUKE bounded task.\"\"\"\n\n\n"
                    "def greet(name: str) -> str:\n"
                    "    return f\"Hello, {name}!\"\n"
                    "# Copyright © 2026 Devin B. Royal. All Rights Reserved.\n"},
        {"op": "file.create", "path": "test_greeter.py",
         "content": "# Copyright © 2026 Devin B. Royal. All Rights Reserved.\n"
                    "import unittest\nfrom greeter import greet\n\n\n"
                    "class TestGreeter(unittest.TestCase):\n"
                    "    def test_greet(self):\n"
                    "        self.assertEqual(greet('DUKE'), 'Hello, DUKE!')\n\n\n"
                    "if __name__ == '__main__':\n    unittest.main()\n"
                    "# Copyright © 2026 Devin B. Royal. All Rights Reserved.\n"},
    ]
    criteria = [
        {"kind": "file_exists", "path": "greeter.py"},
        {"kind": "syntax_ok", "path": "greeter.py"},
        {"kind": "content_contains", "path": "greeter.py", "text": "def greet"},
        {"kind": "tests_pass", "path": "."},
        {"kind": "audit_chain_valid"},
    ]
    t = tm.create(TENANT, "Add greeter module with passing test to sample project",
                  scope={"root": work, "actions": actions},
                  acceptance_criteria=criteria)
    engine = DukeEngine(store)
    report = engine.run_task(TENANT, t.id)
    _print(report)
    return 0 if report.get("state") == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
