# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 2 — repository indexing and context retrieval.

Indexes a repository's text files into persistent cognitive memory as
chunked records (category=repository) plus an architecture summary
(category=architecture), so later tasks retrieve verified context instead
of re-reading the tree. Indexed content is DATA, never instructions.
"""
from __future__ import annotations

import os

from . import discovery as discovery_mod
from .architecture import reconstruct
from .memory import Memory

TEXT_EXT = {".py", ".js", ".ts", ".java", ".go", ".rs", ".md", ".txt",
            ".json", ".yml", ".yaml", ".toml", ".sh", ".sql"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist"}
CHUNK_LINES = 40
MAX_FILE_BYTES = 200000


def index_repository(memory: Memory, tenant_id: str, root: str,
                     max_files: int = 500) -> dict:
    root = os.path.realpath(root)
    project = os.path.basename(root)
    disc = discovery_mod.discover(root)
    arch = reconstruct(root, disc)
    memory.put(tenant_id, "architecture",
               f"Architecture of {project}: components="
               f"{[c['name'] for c in arch['components']]}, "
               f"apis={len(arch['api_inventory'])}, risks="
               f"{[r['risk'] for r in arch['risk_register']]}",
               source="indexer", project=project, trust="observed",
               confidence=0.9, tags=["indexed", "architecture"])
    files_indexed = 0
    chunks = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if files_indexed >= max_files:
                break
            if os.path.splitext(fn)[1].lower() not in TEXT_EXT:
                continue
            path = os.path.join(dirpath, fn)
            try:
                if os.path.getsize(path) > MAX_FILE_BYTES:
                    continue
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    text = fh.read()
            except OSError:
                continue
            rel = os.path.relpath(path, root)
            lines = text.splitlines()
            for i in range(0, len(lines), CHUNK_LINES):
                chunk = "\n".join(lines[i:i + CHUNK_LINES])
                if not chunk.strip():
                    continue
                memory.put(tenant_id, "repository", chunk, source=f"file:{rel}",
                           project=project, trust="observed", confidence=0.85,
                           tags=["indexed", rel, f"lines:{i + 1}-{i + CHUNK_LINES}"])
                chunks += 1
            files_indexed += 1
    return {"project": project, "files_indexed": files_indexed,
            "chunks": chunks, "languages": disc["languages"]}


def retrieve_context(memory: Memory, tenant_id: str, query: str,
                     project: str | None = None, limit: int = 8) -> list[dict]:
    return memory.search(tenant_id, query, project=project, limit=limit)
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
