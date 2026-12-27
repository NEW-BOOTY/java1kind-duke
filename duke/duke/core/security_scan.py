# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Security assessment + supply-chain evidence (Part XVI).

- Secret-pattern scan (patterns only; matched values are NEVER recorded).
- Dependency inventory and SBOM (CycloneDX-shaped JSON) from discovery.
- Every finding: id, severity, component, evidence, reproduction,
  remediation, verification status.
Missing scanners are reported NOT_AVAILABLE, never PASS.
"""
from __future__ import annotations

import hashlib
import json
import os
import re

SECRET_PATTERNS = [
    ("SEC-SECRET-AWS", re.compile(r"AKIA[0-9A-Z]{16}"), "high"),
    ("SEC-SECRET-GENERIC", re.compile(r"(?i)(api[_-]?key|secret|passwd|password)\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"), "medium"),
    ("SEC-SECRET-PRIVKEY", re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"), "critical"),
    ("SEC-SECRET-GITHUB", re.compile(r"ghp_[A-Za-z0-9]{30,}"), "high"),
]
TEXT_EXT = {".py", ".js", ".ts", ".java", ".go", ".rs", ".rb", ".php", ".sh",
            ".yml", ".yaml", ".toml", ".json", ".cfg", ".ini", ".txt", ".md"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def scan_secrets(root: str, max_files: int = 5000) -> list[dict]:
    findings = []
    n = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if os.path.splitext(fn)[1].lower() not in TEXT_EXT:
                continue
            n += 1
            if n > max_files:
                return findings
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, root)
            try:
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            for fid, pat, sev in SECRET_PATTERNS:
                for m in pat.finditer(text):
                    line = text[:m.start()].count("\n") + 1
                    findings.append({
                        "id": fid, "severity": sev, "component": rel,
                        "evidence": f"pattern match at line {line} (value redacted)",
                        "reproduction": f"scan {rel} with pattern {fid}",
                        "remediation": "remove secret from source; rotate it; use a secret manager / env vars",
                        "verification_status": "UNVERIFIED",
                    })
    return findings


def build_sbom(root: str, disc: dict) -> dict:
    components = []
    for dep in disc.get("dependencies", []):
        components.append({"type": "library", "name": dep,
                           "bom-ref": "pkg:generic/" + dep})
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            try:
                with open(p, "rb") as fh:
                    h = hashlib.sha256(fh.read()).hexdigest()
            except OSError:
                continue
            components.append({"type": "file", "name": os.path.relpath(p, root),
                               "hashes": [{"alg": "SHA-256", "content": h}]})
            if len(components) > 10000:
                break
    return {"bomFormat": "CycloneDX", "specVersion": "1.5",
            "metadata": {"component": {"type": "application", "name": os.path.basename(root)}},
            "components": components}


def assess(root: str, disc: dict) -> dict:
    findings = scan_secrets(root)
    if disc.get("security_sensitive_files"):
        findings.append({
            "id": "SEC-SENSITIVE-FILES", "severity": "medium",
            "component": ", ".join(disc["security_sensitive_files"][:10]),
            "evidence": "security-sensitive filenames discovered in tree",
            "reproduction": "repository discovery",
            "remediation": "confirm no real secrets are committed; add to .gitignore",
            "verification_status": "UNVERIFIED"})
    external_scanners = {"trivy": "NOT_AVAILABLE", "cosign": "NOT_AVAILABLE",
                         "opa": "NOT_AVAILABLE"}
    return {"findings": findings, "finding_count": len(findings),
            "external_scanners": external_scanners,
            "sbom_component_count": len(build_sbom(root, disc)["components"])}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
