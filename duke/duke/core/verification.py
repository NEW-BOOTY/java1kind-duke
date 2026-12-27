# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Verification engine (Part VI 6.5, Part XXV gates).

A task is complete only when its applicable acceptance criteria are
satisfied AND supported by evidence. Criteria kinds:
- file_exists {path}
- content_contains {path, text}
- syntax_ok {path}            (Python compile / JSON parse)
- command_succeeds {argv, cwd?}
- tests_pass {path}           (python -m unittest discover under root)
- audit_chain_valid {}
Missing/unknown criteria FAIL — they never pass by default.
"""
from __future__ import annotations

import json
import os
import py_compile

from .execution import SecureExecutor
from .store import Store


class Verifier:
    def __init__(self, store: Store, executor: SecureExecutor, root: str):
        self.store = store
        self.executor = executor
        self.root = os.path.realpath(root)

    def _abs(self, rel: str) -> str:
        p = os.path.realpath(os.path.join(self.root, rel))
        if not (p == self.root or p.startswith(self.root + os.sep)):
            raise ValueError(f"path escapes root: {rel}")
        return p

    def check(self, criterion: dict) -> dict:
        kind = criterion.get("kind", "")
        try:
            if kind == "file_exists":
                ok = os.path.isfile(self._abs(criterion["path"]))
                return {"criterion": criterion, "result": "PASS" if ok else "FAIL",
                        "detail": criterion["path"]}
            if kind == "content_contains":
                p = self._abs(criterion["path"])
                ok = os.path.isfile(p) and criterion["text"] in open(
                    p, encoding="utf-8", errors="ignore").read()
                return {"criterion": criterion, "result": "PASS" if ok else "FAIL",
                        "detail": criterion["path"]}
            if kind == "syntax_ok":
                p = self._abs(criterion["path"])
                if p.endswith(".py"):
                    py_compile.compile(p, doraise=True)
                elif p.endswith(".json"):
                    json.load(open(p, encoding="utf-8"))
                else:
                    return {"criterion": criterion, "result": "FAIL",
                            "detail": f"syntax check unsupported for {p}"}
                return {"criterion": criterion, "result": "PASS", "detail": criterion["path"]}
            if kind == "command_succeeds":
                r = self.executor.run(criterion["argv"], cwd=self.root)
                return {"criterion": criterion,
                        "result": "PASS" if r["exit_code"] == 0 else "FAIL",
                        "detail": f"exit={r['exit_code']}", "execution": r}
            if kind == "tests_pass":
                import sys
                r = self.executor.run(
                    [os.path.basename(sys.executable), "-m", "unittest", "discover",
                     "-s", criterion.get("path", "tests"), "-v"],
                    cwd=self.root, timeout=600)
                return {"criterion": criterion,
                        "result": "PASS" if r["exit_code"] == 0 else "FAIL",
                        "detail": f"unittest exit={r['exit_code']}", "execution": r}
            if kind == "audit_chain_valid":
                ok = self.store.verify_audit_chain()
                return {"criterion": criterion, "result": "PASS" if ok else "FAIL",
                        "detail": "audit hash chain"}
            return {"criterion": criterion, "result": "FAIL",
                    "detail": f"unknown criterion kind: {kind}"}
        except Exception as e:
            return {"criterion": criterion, "result": "FAIL",
                    "detail": f"{type(e).__name__}: {e}"}

    def verify(self, criteria: list[dict]) -> dict:
        results = [self.check(c) for c in criteria]
        passed = sum(1 for r in results if r["result"] == "PASS")
        overall = "PASS" if results and passed == len(results) else "FAIL"
        if not results:
            overall = "FAIL"  # no criteria -> cannot claim completion
        return {"overall": overall, "passed": passed, "total": len(results),
                "results": results}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
