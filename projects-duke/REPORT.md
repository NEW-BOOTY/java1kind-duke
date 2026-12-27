# DUKE — Build & Deploy Report
Copyright © 2026 Devin B. Royal. All Rights Reserved.

Date: 2026-12-12 · Live: https://duke.java1kind.xyz/ · Worker `j1k-duke` · D1 `j1k-duke` (909c6537-cd93-4f57-a452-060d9d43cefd) · Route `duke.java1kind.xyz/*`
$0 spent. No external sends. Main site not edited.

## Workflow (real)
Tenant knowledge workspace: client registers, adds knowledge entries
(title, one of DUKE's 10 audited memory categories, tags, content), queries
them, and receives deterministic TF-IDF/keyword-ranked retrieval (title ×3,
tags ×2, coverage bonus) with a citation `[Entry #id · title]`, score,
matched terms, and snippet per result — from their own entries only. Query
history, entries, and audit trail persist in D1; entries can be invalidated.
No LLM, no generated answers; labeled honestly in UI and API output.
API extends the template with `GET/POST /api/entries`,
`POST /api/entries/invalidate`, `POST /api/query` (auth/CSRF/isolation kept).

## Audit & tests
- Source `~/workspace/duke/`: v0.2.0, local, NOT production-qualified/deployed
  (stated truthfully on the landing page). See AUDIT.md.
- Source suite re-run 2026-12-12: `python3 -m unittest discover -s tests`
  → 50 tests, OK (8.588s).
- Platform tests: `node tests.mjs` → 11/11 passed (tokenize/stopwords,
  ranking + citation, invalidation exclusion, category filter, honest
  no-match, error cases, isolation logic, entry validation, title/tag
  weighting, PBKDF2 round-trip).

## Live verification (2026-12-12, curl client journey)
- `GET /health` → 200 `{status:"ok", service:"duke", …}`.
- Registered fresh client `duke-test-1797069285@example.com`; added 3 entries
  (ids 1–3: rollback runbook, backup policy, pricing decision) → 201 each.
- Query "how do we roll back a deployment?" → top citation
  `[Entry #1 · Deployment rollback runbook]`, score 1.9198, matched
  roll/back/deployment, snippet from the entry.
- Error cases: stopword-only query → 400; invalid entry → 400; mutation
  without CSRF → 403.
- Logout → login: entries 1–3 and the saved query persisted; audit shows
  register/entry_added×3/query_run/logout/login.
- Second client `duke-test2-1797069285@example.com`: entries `[]`, same query
  returned 0 results, invalidating client 1's entry → 404. Isolation holds.
- Landing page 200 (14,731 bytes) with unique crown/knowledge-graph SVG hero,
  truthful status/limitations, contact, copyright footer.
Note: a Python-urllib probe failed through the VM egress proxy; the same
journey via curl passed fully — proxy artifact, not a site failure.

## Package
ZIP: `~/workspace/functional-platforms-20261212/zips/duke.zip` (16K, 7 files:
worker.js, tests.mjs, README.md, start.sh, wrangler.toml, deploy-state.json,
AUDIT.md; `unzip -t` clean).
SHA-256: `85159da2daaeafab325e278d762712093881ce8ba8f1b0f319f7216c40102812`

## Limitations / blockers
- Retrieval slice only: the full DUKE autonomous platform (supervisor,
  agents, execution) is not hosted here and is not production-qualified.
- No LLM/external models, no live billing, no HA/clustered runtime, no
  independent security assessment — all stated on the site.
- Entry pool capped at 500 records fetched per query (records table scan);
  fine for this scale, would need a dedicated entries table/index to grow.
- No blockers. Test accounts above are disposable example.com accounts.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
