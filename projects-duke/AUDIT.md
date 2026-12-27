# DUKE — Audit
Copyright © 2026 Devin B. Royal. All Rights Reserved.

Date: 2026-12-12. Source audited: `~/workspace/duke/` (README, ARCHITECTURE,
TESTING, CHANGELOG, docs/PHASE0, PHASE1_VERIFICATION, PHASES_2_10, evidence/,
duke/core/*).

## What the source actually is
- DUKE (Dynamic Universal Knowledge Engine), v0.2.0, Phases 0–10,
  Python 3.12 stdlib only, SQLite, local Mission Control dashboard.
- Status stated in its own README and confirmed here: **local platform build,
  NOT production-ready, NOT externally certified, NOT deployed** (before this
  hosted slice). Qualification verdict in evidence: NOT_CERTIFIED.
- Verified capabilities (capabilities.json): task state machine, discovery,
  planning, supervisor authorization (plan-bound single-use approvals),
  secure argv-only execution, verification engine, persistent cognitive
  memory (10 categories, hybrid keyword retrieval, tenant isolation,
  invalidation, provenance), 10 deterministic agents (no LLM integrated),
  hash-chained audit, secret scan + SBOM, Ed25519 licensing, REST weaving,
  static analysis, local dashboard.
- Missing/blocked per its own registry: LLM code generation MISSING, external
  model providers BLOCKED (disabled by design), GraphQL/gRPC/Kafka MISSING,
  distributed runtime MISSING (local workers only), Postgres/pgvector/Neo4j/
  Redis MISSING (SQLite by design), live Stripe billing MISSING, deployment
  MISSING, production qualification BLOCKED (no independent assessment).

## Tests re-run during this audit
`cd ~/workspace/duke && python3 -m unittest discover -s tests`
→ **Ran 50 tests in 8.588s — OK** (2026-12-12, this VM; two ResourceWarnings
for unclosed test sockets, non-failing). Matches the claimed 50/50.

## Grounding for this hosted platform
The hosted slice implements the evidence-supported memory/retrieval core
(`duke/core/memory.py`): same 10 categories, tenant-scoped records,
invalidation, keyword/TF-IDF-style ranking — upgraded to explicit TF-IDF with
title/tag weighting and citations. It does NOT claim the full autonomous
engineering platform, supervisor execution, agents, or any LLM answer.
Retrieved content is data, never instructions (source invariant #5).

Copyright © 2026 Devin B. Royal. All Rights Reserved.
