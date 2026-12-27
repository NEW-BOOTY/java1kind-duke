# DUKE Threat Model (Phase 0)

Copyright © 2026 Devin B. Royal. All Rights Reserved.

## Assets
License signing seed, audit log integrity, approval records, tenant data,
authorized repository contents, host filesystem outside authorized roots.

## Adversaries / misuse cases
1. **Rogue or compromised agent** attempting privilege escalation,
   policy modification, audit tampering, or approval forgery.
   → Prohibited operations are absolute in the Supervisor; approvals are
   server-side records checked for status/expiry/single-use/plan digest;
   audit is hash-chained (tamper-evident).
2. **Prompt/content injection** via repository files, retrieved documents
   or memory records attempting to direct execution.
   → Memory and retrieved content are data-only; execution comes only from
   operator-created task scopes; discovery is read-only.
3. **Command injection / shell escape** via task actions.
   → argv-only execution, allowlist, shell-operator arguments rejected,
   environment scrubbed, cwd confined to authorized roots.
4. **Path traversal** writing outside the target repository.
   → realpath containment on every file action and verification path.
5. **Secret leakage** through findings, logs, or evidence.
   → Secret scanner redacts values; evidence payloads carry hashes and
   metadata; matched secret values are never persisted.
6. **Approval replay / plan substitution.**
   → Single-use approvals bound to the exact plan digest; any plan change
   produces a new digest and invalidates prior approvals.
7. **Cross-tenant access.**
   → tenant_id on every table; all queries filter by tenant (tested).
8. **Denial of service via runaway execution.**
   → Timeouts, output caps, resource budgets on tasks, bounded retries,
   recovery circuit breaker after repeated failures.

## Out of scope for Profile A (accepted, documented risks)
Network adversaries against the dashboard (localhost-only, no auth yet),
side-channel timing on pure-Python Ed25519, multi-host attacks (no
distributed runtime yet), malicious operator (operator is the root of
trust in Profile A — approvals are operator actions).

Copyright © 2026 Devin B. Royal. All Rights Reserved.
