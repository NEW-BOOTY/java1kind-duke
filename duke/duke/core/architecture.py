# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Architecture reconstruction (Part VI 6.2).

Produces component inventory, dependency graph, service topology, API
inventory, build graph and an architecture risk register from a discovery
report. Observed facts are marked as such; inferred relationships carry
confidence levels.
"""
from __future__ import annotations

import os
import re


def reconstruct(root: str, disc: dict) -> dict:
    components = []
    top_dirs: dict[str, int] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in
                       {".git", "node_modules", "__pycache__", ".venv", "venv"}]
        rel = os.path.relpath(dirpath, root)
        if rel != "." and os.sep not in rel:
            top_dirs[rel] = len(filenames)
    for name, count in sorted(top_dirs.items()):
        components.append({"name": name, "kind": "directory_component",
                           "files": count, "basis": "observed", "confidence": 1.0})

    # Python import dependency graph (observed imports, inferred resolution)
    dep_graph: dict[str, list[str]] = {}
    api_inventory: list[dict] = []
    py_files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in
                       {".git", "node_modules", "__pycache__", ".venv", "venv"}]
        for fn in filenames:
            if fn.endswith(".py"):
                py_files.append(os.path.join(dirpath, fn))
    import_re = re.compile(r"^\s*(?:from|import)\s+([a-zA-Z0-9_\.]+)", re.M)
    route_re = re.compile(r"@\w+\.(get|post|put|delete|patch)\(\s*[\"']([^\"']+)[\"']")
    for path in py_files[:2000]:
        rel = os.path.relpath(path, root)
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        mods = sorted(set(m.split(".")[0] for m in import_re.findall(text)))
        local = [m for m in mods if os.path.exists(os.path.join(root, m))
                 or os.path.exists(os.path.join(root, m + ".py"))]
        if local:
            dep_graph[rel] = local
        for method, route in route_re.findall(text):
            api_inventory.append({"method": method.upper(), "route": route,
                                  "file": rel, "basis": "observed", "confidence": 0.9})

    risks = []
    if disc["security_sensitive_files"]:
        risks.append({"risk": "security-sensitive files present in repository tree",
                      "severity": "high", "basis": "observed",
                      "files": disc["security_sensitive_files"][:20]})
    if disc["test_file_count"] == 0:
        risks.append({"risk": "no test files discovered", "severity": "medium",
                      "basis": "observed"})
    if disc["total_files"] > 5000:
        risks.append({"risk": "large repository; discovery truncated views may apply",
                      "severity": "low", "basis": "inferred", "confidence": 0.7})
    if not disc["git"].get("is_repo"):
        risks.append({"risk": "not a git repository; no version history available",
                      "severity": "medium", "basis": "observed"})

    return {
        "components": components,
        "dependency_graph": dep_graph,
        "service_topology": {
            "entry_points": disc["entry_points"],
            "deployment_files": disc["deployment_files"],
            "basis": "observed",
        },
        "api_inventory": api_inventory,
        "build_graph": {"build_systems": disc["build_systems"],
                        "dependencies": disc["dependencies"]},
        "security_boundary_map": {
            "sensitive_files": disc["security_sensitive_files"],
            "config_files": disc["config_files"][:50],
            "basis": "observed",
        },
        "risk_register": risks,
    }
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
