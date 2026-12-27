# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 5 — enterprise identity for DUKE's own API surface.

- Users with PBKDF2-HMAC-SHA256 password hashing (stdlib hashlib,
  per-user salt, 200k iterations), roles: admin / operator / viewer.
- Sessions: random tokens, only the SHA-256 hash is stored, expiring.
- API keys: random, hash-stored, revocable, tenant-scoped.
This is local identity for Profile A/B. OIDC/SSO federation is NOT
implemented and is not claimed.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time

from .crypto import sha256_hex
from .store import Store, new_id

ROLES = {"admin", "operator", "viewer"}
ITERATIONS = 200_000
SESSION_TTL = 8 * 3600


def _hash_password(password: str, salt: bytes) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2${ITERATIONS}${salt.hex()}${dk.hex()}"


def _check_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt_hex, dk_hex = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


class AuthManager:
    def __init__(self, store: Store):
        self.store = store

    def create_user(self, tenant_id: str, username: str, password: str,
                    role: str = "operator") -> dict:
        if role not in ROLES:
            raise ValueError(f"unknown role: {role}")
        if len(password) < 10:
            raise ValueError("password must be at least 10 characters")
        uid = new_id("user")
        self.store.execute(
            "INSERT INTO users(id,tenant_id,username,pw_hash,role,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (uid, tenant_id, username, _hash_password(password, os.urandom(16)),
             role, time.time()))
        return {"id": uid, "username": username, "role": role}

    def authenticate(self, tenant_id: str, username: str, password: str) -> dict | None:
        row = self.store.query_one(
            "SELECT * FROM users WHERE tenant_id=? AND username=?",
            (tenant_id, username))
        if not row or not _check_password(password, row["pw_hash"]):
            return None
        token = secrets.token_urlsafe(32)
        self.store.execute(
            "INSERT INTO sessions(token_hash,user_id,tenant_id,created_at,expires_at)"
            " VALUES(?,?,?,?,?)",
            (sha256_hex(token.encode()), row["id"], tenant_id, time.time(),
             time.time() + SESSION_TTL))
        return {"token": token, "user_id": row["id"], "role": row["role"]}

    def validate_session(self, token: str) -> dict | None:
        row = self.store.query_one(
            "SELECT * FROM sessions WHERE token_hash=?",
            (sha256_hex(token.encode()),))
        if not row or row["expires_at"] <= time.time():
            return None
        user = self.store.query_one("SELECT * FROM users WHERE id=?",
                                    (row["user_id"],))
        if not user:
            return None
        return {"user_id": user["id"], "tenant_id": row["tenant_id"],
                "username": user["username"], "role": user["role"]}

    def issue_api_key(self, tenant_id: str, label: str) -> dict:
        key = "duke_" + secrets.token_urlsafe(24)
        self.store.execute(
            "INSERT INTO api_keys(key_hash,tenant_id,label,created_at,revoked)"
            " VALUES(?,?,?,?,0)",
            (sha256_hex(key.encode()), tenant_id, label, time.time()))
        return {"key": key, "label": label}  # shown once; only hash stored

    def validate_api_key(self, key: str) -> dict | None:
        row = self.store.query_one(
            "SELECT * FROM api_keys WHERE key_hash=? AND revoked=0",
            (sha256_hex(key.encode()),))
        if not row:
            return None
        return {"tenant_id": row["tenant_id"], "label": row["label"]}

    def revoke_api_key(self, tenant_id: str, label: str) -> None:
        self.store.execute(
            "UPDATE api_keys SET revoked=1 WHERE tenant_id=? AND label=?",
            (tenant_id, label))
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
