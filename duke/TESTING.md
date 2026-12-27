# DUKE Testing

Copyright © 2026 Devin B. Royal. All Rights Reserved.

- Suite: `tests/test_duke.py` (32) + `tests/test_phases.py` (18),
  stdlib `unittest`, **50 tests, all passing**.
- Coverage areas: Ed25519 RFC 8032 vector, state-machine legality,
  audit-chain tamper detection, memory isolation/invalidation, discovery,
  architecture reconstruction, supervisor standing/prohibited/scope/
  approval-single-use/plan-binding, executor allowlist/timeout,
  plan digest binding, verifier semantics (unknown criteria FAIL,
  empty criteria FAIL), engine end-to-end (standing task, approval-gated
  delete with resume, verification failure), licensing issue/verify/
  tamper/entitlement, secret scan redaction, SBOM, agent leasing,
  recovery classification/circuit breaker, model-router sovereignty,
  schema validation, REST contract test against the live dashboard,
  static archive analysis.
- End-to-end demo: `python3 -m duke demo` must end `COMPLETED` with
  verification 5/5 PASS.
- Latest results: `docs/PHASE1_VERIFICATION.md`.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
