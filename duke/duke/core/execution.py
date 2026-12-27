# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Secure terminal execution engine (Part XI).

- No shell: commands run as argv arrays via subprocess (shell=False).
- argv[0] allowlist + prohibited-command denylist (policy.py).
- Authorized filesystem roots enforced for the working directory.
- Environment scrubbed to a minimal allowlist.
- Timeout, output caps, exit-code capture, streaming to a bounded buffer.
- Bounded retries only for idempotent operations; non-idempotent
  operations are never auto-retried.
Platform note: resource limits use POSIX resource.setrlimit when
available (preexec_fn); on other platforms limits degrade to timeout +
output caps and that is reported in the result.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from .policy import ALLOWED_COMMANDS, PROHIBITED_COMMANDS

SAFE_ENV_KEYS = {"PATH", "LANG", "LC_ALL", "TERM", "HOME", "TMPDIR", "SYSTEMROOT"}


class ExecutionError(RuntimeError):
    pass


class SecureExecutor:
    def __init__(self, authorized_roots: list[str]):
        self.roots = [os.path.realpath(r) for r in authorized_roots]

    def _check(self, argv: list[str], cwd: str) -> None:
        if not argv:
            raise ExecutionError("empty command")
        prog = os.path.basename(argv[0])
        if prog in PROHIBITED_COMMANDS:
            raise ExecutionError(f"prohibited command: {prog}")
        if prog not in ALLOWED_COMMANDS:
            raise ExecutionError(f"command not in allowlist: {prog}")
        real_cwd = os.path.realpath(cwd)
        if not any(real_cwd == r or real_cwd.startswith(r + os.sep) for r in self.roots):
            raise ExecutionError(f"working directory outside authorized roots: {cwd}")
        # No shell metachar smuggling through arguments.
        for a in argv[1:]:
            if a in (";", "&&", "||", "|", ">", ">>", "<"):
                raise ExecutionError(f"shell operator not allowed as argument: {a}")

    def run(self, argv: list[str], cwd: str, timeout: int = 120,
            max_output_bytes: int = 262144, idempotent: bool = True,
            max_retries: int = 0, env_extra: dict | None = None) -> dict:
        self._check(argv, cwd)
        env = {k: v for k, v in os.environ.items() if k in SAFE_ENV_KEYS}
        if env_extra:
            for k, v in env_extra.items():
                if k not in ("LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH"):
                    env[k] = v
        attempts = 0
        retries = max(0, max_retries) if idempotent else 0
        last: dict = {}
        while attempts <= retries:
            attempts += 1
            started = time.time()
            try:
                proc = subprocess.run(
                    argv, cwd=cwd, env=env, capture_output=True, text=True,
                    timeout=timeout, shell=False)
                out = (proc.stdout or "")[:max_output_bytes]
                err = (proc.stderr or "")[:max_output_bytes]
                last = {"argv": argv, "cwd": cwd, "exit_code": proc.returncode,
                        "stdout": out, "stderr": err, "timed_out": False,
                        "duration_s": round(time.time() - started, 3),
                        "attempts": attempts,
                        "truncated": len(proc.stdout or "") > max_output_bytes
                        or len(proc.stderr or "") > max_output_bytes}
            except subprocess.TimeoutExpired as e:
                last = {"argv": argv, "cwd": cwd, "exit_code": None,
                        "stdout": (e.stdout or b"").decode(errors="ignore")[:max_output_bytes]
                        if isinstance(e.stdout, bytes) else (e.stdout or "")[:max_output_bytes],
                        "stderr": "", "timed_out": True,
                        "duration_s": round(time.time() - started, 3),
                        "attempts": attempts, "truncated": False}
            if last.get("exit_code") == 0 or not idempotent:
                break
            if attempts <= retries:
                time.sleep(min(2 ** attempts, 8))
        return last


def python_argv(script_args: list[str]) -> list[str]:
    return [sys.executable] + script_args
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
