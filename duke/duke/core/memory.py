# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Persistent cognitive memory (Part VII).

Categories: semantic, repository, architecture, dependency, execution,
failure, decision, operational, preference, provenance.
Hybrid retrieval: keyword token index + tag/category/project filters.
Every record carries source, creation time, project, source version,
trust classification, access scope, confidence, invalidation state.
Retrieved content is DATA, never instructions: records are returned as
plain content and are never executed or treated as policy.
"""
from __future__ import annotations

import json
import math
import re
import time

from .store import Store, new_id

CATEGORIES = ["semantic", "repository", "architecture", "dependency",
              "execution", "failure", "decision", "operational",
              "preference", "provenance"]
TRUST_LEVELS = ["verified", "observed", "inferred", "untrusted"]

_TOKEN = re.compile(r"[a-z0-9_]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class Memory:
    def __init__(self, store: Store):
        self.store = store

    def put(self, tenant_id: str, category: str, content: str, source: str,
            project: str = "", source_version: str = "", trust: str = "observed",
            access_scope: str = "tenant", confidence: float = 0.8,
            tags: list[str] | None = None, expires_at: float | None = None) -> dict:
        if category not in CATEGORIES:
            raise ValueError(f"unknown memory category: {category}")
        if trust not in TRUST_LEVELS:
            raise ValueError(f"unknown trust level: {trust}")
        rid = new_id("mem")
        now = time.time()
        self.store.execute(
            "INSERT INTO memory_records(id,tenant_id,category,project,content,source,"
            "source_version,trust,access_scope,confidence,tags,created_at,invalidated,expires_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0,?)",
            (rid, tenant_id, category, project, content, source, source_version,
             trust, access_scope, float(confidence), json.dumps(tags or []), now, expires_at))
        return {"id": rid, "category": category, "created_at": now}

    def link(self, src_id: str, dst_id: str, relation: str) -> None:
        self.store.execute(
            "INSERT INTO memory_links(src_id,dst_id,relation) VALUES(?,?,?)",
            (src_id, dst_id, relation))

    def links_for(self, record_id: str) -> list[dict]:
        return self.store.query(
            "SELECT * FROM memory_links WHERE src_id=? OR dst_id=?",
            (record_id, record_id))

    def invalidate(self, tenant_id: str, record_id: str, reason: str = "") -> None:
        self.store.execute(
            "UPDATE memory_records SET invalidated=1 WHERE id=? AND tenant_id=?",
            (record_id, tenant_id))
        self.store.audit(tenant_id, "memory", "memory.invalidate", record_id, "", reason)

    def get(self, tenant_id: str, record_id: str) -> dict | None:
        return self.store.query_one(
            "SELECT * FROM memory_records WHERE id=? AND tenant_id=?",
            (record_id, tenant_id))

    def search(self, tenant_id: str, query: str, category: str | None = None,
               project: str | None = None, limit: int = 10,
               include_invalidated: bool = False) -> list[dict]:
        sql = "SELECT * FROM memory_records WHERE tenant_id=?"
        params: list = [tenant_id]
        if not include_invalidated:
            sql += " AND invalidated=0"
        if category:
            sql += " AND category=?"
            params.append(category)
        if project:
            sql += " AND project=?"
            params.append(project)
        rows = self.store.query(sql, tuple(params))
        now = time.time()
        rows = [r for r in rows if r["expires_at"] is None or r["expires_at"] > now]
        q = _tokens(query)
        if not q:
            return rows[:limit]
        qset = set(q)
        scored = []
        for r in rows:
            doc = _tokens(r["content"] + " " + " ".join(json.loads(r["tags"] or "[]")))
            if not doc:
                continue
            overlap = sum(1 for t in doc if t in qset)
            if overlap == 0:
                continue
            # TF-IDF-lite: overlap scaled by doc length, weighted by confidence.
            score = (overlap / math.sqrt(len(doc))) * float(r["confidence"])
            scored.append((score, r))
        scored.sort(key=lambda x: -x[0])
        out = []
        for score, r in scored[:limit]:
            d = dict(r)
            d["score"] = round(score, 4)
            out.append(d)
        return out

    def list(self, tenant_id: str, category: str | None = None) -> list[dict]:
        if category:
            return self.store.query(
                "SELECT * FROM memory_records WHERE tenant_id=? AND category=? ORDER BY created_at",
                (tenant_id, category))
        return self.store.query(
            "SELECT * FROM memory_records WHERE tenant_id=? ORDER BY created_at",
            (tenant_id,))
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
