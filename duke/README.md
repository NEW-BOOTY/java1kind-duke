# DUKE — Dynamic Universal Knowledge Engine

**Copyright © 2026 Devin B. Royal. All Rights Reserved.**

DUKE is a sovereign autonomous engineering intelligence platform in the
JAVA1KIND™ technology ecosystem. It transforms authorized human objectives
into verified engineering outcomes:

**DISCOVER → UNDERSTAND → MODEL → PLAN → AUTHORIZE → EXECUTE → VERIFY → RECORD**

## Status — read this first

- **Release:** Phases 0–10, v0.2.0 (Phase 1 kernel + Phases 2–10 systems)
- **Qualification:** Local platform build. **NOT production-ready, NOT
  externally certified, NOT deployed.** See `docs/PHASE1_VERIFICATION.md`
  and `docs/PHASES_2_10.md` for gate-by-gate evidence and
  `duke capabilities` for the honest capability registry
  (VERIFIED / PARTIAL / MISSING / BLOCKED per item).
- **Runtime:** Python 3.12 standard library only. Zero third-party
  dependencies. SQLite persistence. No-Docker start path (Docker is
  optional, never required).

## Quick start (no Docker)

```sh
./start.sh              # end-to-end demo: DUKE completes a bounded task
./start.sh serve        # local Mission Control dashboard on :8785
./start.sh capabilities # honest capability registry
python3 -m unittest discover -s tests -v   # 32-test suite
```

## What works today (verified)

- Task lifecycle state machine with validated transitions and full event log
- Repository discovery + architecture reconstruction (observed vs inferred)
- Planning engine with digest-bound plans
- Independent Supervisor: standing / approval / prohibited decisions,
  plan-bound single-use expiring approvals, scope enforcement, fail-closed
- Secure terminal execution: argv-only, command allowlist, env scrubbing,
  authorized roots, timeouts, output caps, bounded idempotent retries
- Verification engine: a task completes only when every acceptance
  criterion passes with evidence; unknown criteria FAIL
- Persistent cognitive memory (10 categories, hybrid retrieval, tenant
  isolation, invalidation, provenance, confidence)
- 10 deterministic specialized agents with contracts and execution leases
  (no LLM is integrated — no LLM code generation is claimed)
- Hash-chained tamper-evident audit log
- Secret-pattern scan (values never recorded) + CycloneDX-shaped SBOM
- Pure-Python Ed25519 (RFC 8032 test vector passes) for signed license
  tokens, entitlements and usage metering
- REST/JSON protocol weaving adapter with contract-test gate
- Static software analysis (archive inspection; binaries never executed)
- Local Mission Control dashboard + REST API (stdlib HTTP, localhost)

## What does not exist yet (do not claim otherwise)

No Postgres/pgvector/Neo4j/Redis (SQLite by design), no GraphQL/gRPC/Kafka
weaving, no React/Next.js command center (stdlib local UI), no live Stripe
billing (signed webhook engine only, no provider configured), no external
model providers (disabled by design), no dynamic reverse engineering,
no clustered HA control plane (local multi-process workers), no
independent security assessment, no production qualification.

## Layout

```
duke/core/   kernel subsystems (one module per directive part)
duke/cli.py  command-line interface
tests/       unittest suite
examples/    sample project used by the demo
docs/        Phase 0 package + verification reports
evidence/    captured run evidence
```

## License

Proprietary. Copyright © 2026 Devin B. Royal. All Rights Reserved.
See `LICENSE`.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
