# DUKE Architecture

Copyright © 2026 Devin B. Royal. All Rights Reserved.

## Design stance

The DUKE 2.0 directive defines 10 logical layers. Per Part V, these are
logical boundaries — **not** one microservice per layer. Phase 1 implements
them as independently testable Python modules in a modular monolith
(Deployment Profile A — Sovereign Local), the simplest architecture that
enforces the required isolation: the Supervisor is a separate module with
its own policy and approval store, agents hold no authorization power, and
all privileged execution passes through it.

## Layer → module map

| Layer (Part V) | Module | Status |
|---|---|---|
| 1 Experience & Control | `duke/cli.py`, `duke/core/dashboard.py` | implemented (CLI + local dashboard) |
| 2 Cognitive Intelligence | `duke/core/discovery.py`, `architecture.py`, `planning.py`, `model_router.py` | implemented, deterministic (no LLM) |
| 3 Agent Orchestration | `duke/core/agents.py`, `state_machine.py`, `tasks.py` | implemented (registry, leases, lifecycle) |
| 4 Engineering Execution | `duke/core/execution.py`, `agents.ImplementationAgent` | implemented (bounded) |
| 5 Security & Governance | `duke/core/supervisor.py`, `policy.py`, `crypto.py` | implemented |
| 6 Knowledge & Memory | `duke/core/memory.py`, `store.py` | implemented (SQLite) |
| 7 Distributed Runtime | — | MISSING (local workers only; leases are the seam) |
| 8 Observability & Assurance | `duke/core/observability.py`, `verification.py`, audit chain in `store.py` | implemented |
| 9 Enterprise Commercial | `duke/core/licensing.py` | implemented (licensing/metering; billing stub) |
| 10 Integration | `duke/core/weaving.py`, `analysis.py` | REST/JSON only; rest MISSING |

## Core invariants

1. **Authorization before execution.** ImplementationAgent calls
   `Supervisor.authorize()` for every action. Prohibited operations
   (policy.modify, audit.modify, supervisor.disable, permission.self_grant)
   cannot be approved by anyone, including operators and agent majorities.
2. **Plan-bound approvals.** Approvals bind to (task, operation, target,
   plan digest), expire, and are single-use. Changing the plan invalidates
   them by digest mismatch.
3. **Fail closed.** Unknown operations default to approval-required;
   unknown verification criteria FAIL; missing evidence never becomes PASS.
4. **Evidence before claims.** Every stage writes a hashed evidence record;
   the audit log is hash-chained and verifiable (`duke audit verify`).
5. **Memory is data, never instructions.** Retrieved records are returned
   as content and are never executed or treated as policy.
6. **Sovereign default.** Model routing is local-deterministic; external
   inference is disabled unless explicitly configured and authorized, and
   sovereign/confidential data always routes local.

## Data model (SQLite)

tasks, task_events, memory_records, memory_links, evidence, audit_log
(hash-chained), agents (+leases), approvals, licenses, usage_meters.
Every row is tenant-scoped. Request-scoped connections throughout.

## Deployment profiles

- **A — Sovereign Local:** implemented. Single machine, `~/.duke/duke.db`
  (or `DUKE_DB`), dashboard on 127.0.0.1:8785.
- **B/C/D:** not implemented; see `docs/PHASE0.md` backlog.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
