# DUKE — Tenant Knowledge Workspace
Copyright © 2026 Devin B. Royal. All Rights Reserved.

Live: https://duke.java1kind.xyz/

DUKE (Dynamic Universal Knowledge Engine) client platform: create an account,
add knowledge entries (title, one of DUKE's 10 memory categories, tags,
content), then query your workspace and get **ranked retrieval with citations
to your own entries only**. Ranking is deterministic TF-IDF/keyword scoring
(title ×3, tags ×2) implemented in `worker.js`. There is no LLM and no
generated answer — results are your entries, cited. Query history, entries,
and an audit trail persist per client (tenant isolation by user_id on every
query). Entries can be invalidated (excluded from retrieval, kept in audit).

Truthful status: built from audited DUKE v0.2.0 source (50/50 local tests,
re-run 2026-12-12). The underlying DUKE platform is a local build — NOT
production-ready, NOT externally certified; this is its retrieval slice, not
the full autonomous engineering platform. No live billing.

## API
- `GET /health`
- `POST /api/register|login|logout`, `GET /api/me`
- `GET/POST /api/entries`, `POST /api/entries/invalidate`
- `POST /api/query` (also `/api/run`) — `{query, category?}` → ranked citations, saved
- `GET /api/records` (saved history), `GET /api/audit`
Auth: PBKDF2 hashing, hashed session tokens, HttpOnly Secure SameSite=Lax
cookie, CSRF header on mutations, login throttling.

## Run locally (no Docker required)
```sh
node tests.mjs          # plain-node tests, 11/11
./start.sh              # npx wrangler dev with local D1
```
Docker is optional, never required.

Contact: Java1kind@programmer.net

Copyright © 2026 Devin B. Royal. All Rights Reserved.
