# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 5 — JAVA1KIND ecosystem integration discovery (Part XXII).

For each candidate integration: inspect the actual implementation,
identify exposed interfaces, verify compatibility, define the contract,
and record evidence. DUKE remains operable without any of them.
Status values are evidence-based: a workspace existing on disk is
DISCOVERED, not INTEGRATED. Nothing here assumes a component is
installed, compatible, secure, or production-ready.
"""
from __future__ import annotations

import os

CANDIDATES = {
    "JAVA1KIND Bridge": "java1kind-ai-bridge-build",
    "AEGIS": "java1kind-aegis",
    "MECC": "JAVA1KIND-MECC",
    "AURICORE": "auricore-enterprise",
    "Revenue Sentinel": "revenue-sentinel",
    "API-FACTORY / SPOS": "apif-first-revenue",
}
INTERFACE_HINTS = ["start.sh", "README.md", "ARCHITECTURE.md", "API_REFERENCE.md",
                   "CONNECTOR.md", "openapi.json", "openapi.yaml"]


def discover_integrations(workspace_root: str) -> list[dict]:
    out = []
    for name, dirname in CANDIDATES.items():
        path = os.path.join(workspace_root, dirname)
        if not os.path.isdir(path):
            out.append({"name": name, "status": "NOT_PRESENT",
                        "path": path, "interfaces": []})
            continue
        interfaces = [h for h in INTERFACE_HINTS
                      if os.path.exists(os.path.join(path, h))]
        has_start = "start.sh" in interfaces
        out.append({
            "name": name, "status": "DISCOVERED",
            "path": path, "interfaces": interfaces,
            "integration_contract": "REST/JSON adapter + contract test required "
                                    "before any INTEGRATED claim" if has_start else
                                    "no start.sh found; manual interface review required",
            "integrated": False,
        })
    return out
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
