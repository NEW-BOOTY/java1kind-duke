# DUKE Security

Copyright © 2026 Devin B. Royal. All Rights Reserved.

## Implemented controls

- **Supervisor-enforced authorization** for every privileged action;
  agents cannot grant themselves privileges, modify policy/approvals/audit,
  or disable the supervisor (prohibited operations, enforced in code).
- **Execution sandboxing (Profile A):** argv-only subprocess (no shell),
  command allowlist + prohibited-command denylist, working-directory
  restriction to authorized roots, environment scrubbing (LD_PRELOAD /
  PYTHONPATH injection refused), timeouts, output caps, bounded retries
  for idempotent operations only.
- **Path-escape protection** on all file actions and verification paths
  (realpath containment checks).
- **Tamper-evident audit:** SHA-256 hash-chained audit log; tampering is
  detected by `verify_audit_chain` (covered by tests).
- **Secret hygiene:** secret-pattern scanner redacts matched values —
  findings record pattern id and line only.
- **Cryptography:** SHA-256/HMAC from hashlib; Ed25519 sign/verify is a
  pure-Python RFC 8032 implementation (test vector verified).

## Known limitations — do not overstate

- Pure-Python Ed25519 is **not constant-time** and not HSM-grade; suitable
  for local token signing/verification in Profile A only.
- The local dashboard has **no authentication** and binds to 127.0.0.1 by
  default. Never expose it beyond localhost without an authenticated
  reverse proxy.
- Execution isolation relies on allowlists + OS process boundaries, not
  namespaces/seccomp/cgroups/containers yet (Part XI mechanisms are
  Phase 6+ work).
- No TLS/mTLS, OIDC/SSO, RBAC UI, Vault integration, or external scanners
  (Trivy/Cosign/OPA report NOT_AVAILABLE, never PASS).
- **No independent security assessment has been performed.** Security
  qualification status: implemented controls are unit-tested; nothing is
  certified.

## Reporting

Findings are produced by `duke security <root>` in the Part XVI format:
id, severity, component, evidence, reproduction, remediation,
verification status.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
