# DUKE Operations

Copyright © 2026 Devin B. Royal. All Rights Reserved.

- Health: `GET /health` → `{"status": "ok"}`; status: `GET /api/status`.
- Audit integrity: `python3 -m duke audit verify` → `audit_chain_valid`.
- Approvals: tasks needing approval park in `AWAITING_AUTHORIZATION`;
  inspect the plan digest from the run report, then
  `duke approve request|grant|deny`. Approvals expire in 1 hour and are
  single-use.
- Recovery: repeated unverified recoveries trip a circuit breaker at 5
  (meter `recovery_failures`); reset is an operator database action,
  never an agent action.
- Backups: copy the SQLite DB file and the `keys/` directory together —
  license verification depends on the seed in `keys/license_seed.bin`.
- Logs: structured JSON lines on stderr, correlated by `trace_id`.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
