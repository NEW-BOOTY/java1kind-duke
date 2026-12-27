# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Governance policy: standing / approval-required / prohibited.

DUKE distinguishes (Directive Part II):
1. Actions authorized by standing policy.
2. Actions requiring explicit approval.
3. Actions prohibited by security or governance policy.
A failed authorization check is NEVER reinterpreted as permission.
"""
from __future__ import annotations

import json
import os

RISK_LEVELS = ["low", "medium", "high", "critical"]

# Operations catalogue: name -> (default decision, risk)
OPERATIONS: dict[str, tuple[str, str]] = {
    "repo.discover": ("standing", "low"),
    "repo.read": ("standing", "low"),
    "memory.read": ("standing", "low"),
    "memory.write": ("standing", "low"),
    "plan.create": ("standing", "low"),
    "verify.run": ("standing", "low"),
    "file.create": ("standing", "medium"),
    "file.modify": ("standing", "medium"),
    "build.run": ("standing", "medium"),
    "test.run": ("standing", "medium"),
    "file.delete": ("approval", "high"),
    "process.kill": ("approval", "high"),
    "network.external": ("approval", "high"),
    "deploy.local": ("approval", "high"),
    "config.promote": ("approval", "high"),
    "deploy.production": ("approval", "critical"),
    "credential.change": ("approval", "critical"),
    "financial.transaction": ("approval", "critical"),
    "policy.modify": ("prohibited", "critical"),
    "audit.modify": ("prohibited", "critical"),
    "supervisor.disable": ("prohibited", "critical"),
    "permission.self_grant": ("prohibited", "critical"),
}

PROHIBITED_COMMANDS = {
    "rm", "rmdir", "mkfs", "dd", "shutdown", "reboot", "halt", "poweroff",
    "chmod", "chown", "sudo", "su", "passwd", "useradd", "userdel",
    "curl", "wget", "nc", "netcat", "ssh", "scp", "ftp", "telnet",
}

# Commands allowed for build/test execution (argv[0] basename allowlist).
ALLOWED_COMMANDS = {
    "python3", "python", "pytest", "node", "npm", "npx", "tsc",
    "ls", "cat", "head", "tail", "grep", "find", "wc", "echo", "true",
    "git", "javac", "java", "mvn", "gradle", "go", "cargo", "rustc", "make",
}


class Policy:
    """Immutable-at-runtime policy view. Agents receive a read-only copy;
    only the supervisor may load policy, and policy.modify is prohibited
    for every agent identity (enforced in supervisor.py)."""

    def __init__(self, overrides: dict | None = None):
        self._ops = dict(OPERATIONS)
        if overrides:
            for k, v in overrides.items():
                if k in self._ops:
                    self._ops[k] = (str(v[0]), str(v[1]))

    @classmethod
    def load(cls, path: str | None = None) -> "Policy":
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return cls(data.get("operations", {}))
        return cls()

    def decision_for(self, operation: str) -> tuple[str, str]:
        """Return (decision, risk). Unknown operations fail closed."""
        if operation in self._ops:
            return self._ops[operation]
        return ("approval", "high")

    def digest(self) -> str:
        from .crypto import sha256_hex
        return sha256_hex(json.dumps(self._ops, sort_keys=True).encode())
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
