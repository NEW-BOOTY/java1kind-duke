# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Commercial platform: licensing, entitlements, metering (Part XXI).

License tokens are Ed25519-signed (pure-Python RFC 8032, crypto.py).
Plans: evaluation, professional, enterprise, oem. Entitlements are
checked against persisted usage meters. Billing is provider-neutral:
Stripe is NOT integrated live in this kernel (stub interface only,
no charges, no webhooks claimed).
"""
from __future__ import annotations

import json
import os
import time

from .crypto import b64u, b64u_decode, ed25519_sign, ed25519_verify
from .store import Store, new_id

PLANS = {
    "evaluation": {"max_tasks_per_month": 25, "max_workers": 1, "tenants": 1},
    "professional": {"max_tasks_per_month": 1000, "max_workers": 4, "tenants": 5},
    "enterprise": {"max_tasks_per_month": 100000, "max_workers": 64, "tenants": 1000},
    "oem": {"max_tasks_per_month": 1000000, "max_workers": 256, "tenants": 10000},
}


class LicenseManager:
    def __init__(self, store: Store, key_dir: str):
        self.store = store
        os.makedirs(key_dir, exist_ok=True)
        self.seed_path = os.path.join(key_dir, "license_seed.bin")
        self._seed = self._load_or_create_seed()

    def _load_or_create_seed(self) -> bytes:
        if os.path.exists(self.seed_path):
            with open(self.seed_path, "rb") as f:
                seed = f.read()
            if len(seed) == 32:
                return seed
        seed = os.urandom(32)
        with open(self.seed_path, "wb") as f:
            f.write(seed)
        try:
            os.chmod(self.seed_path, 0o600)
        except OSError:
            pass
        return seed

    def public_key_hex(self) -> str:
        from .crypto import ed25519_public_key
        return ed25519_public_key(self._seed).hex()

    def issue(self, tenant_id: str, plan: str, days: int = 365) -> dict:
        if plan not in PLANS:
            raise ValueError(f"unknown plan: {plan}")
        now = time.time()
        payload = {"tenant_id": tenant_id, "plan": plan, "issued_at": now,
                   "expires_at": now + days * 86400 if days else None,
                   "entitlements": PLANS[plan], "license_id": new_id("lic")}
        body = json.dumps(payload, sort_keys=True).encode()
        sig = ed25519_sign(self._seed, body)
        token = b64u(body) + "." + b64u(sig)
        self.store.execute(
            "INSERT INTO licenses(id,tenant_id,token,plan,issued_at,expires_at,status)"
            " VALUES(?,?,?,?,?,?, 'active')",
            (payload["license_id"], tenant_id, token, plan, now, payload["expires_at"]))
        return {"license_id": payload["license_id"], "token": token, "plan": plan,
                "payload": payload}

    def verify(self, token: str) -> dict:
        try:
            body_b64, sig_b64 = token.split(".")
            body = b64u_decode(body_b64)
            sig = b64u_decode(sig_b64)
            from .crypto import ed25519_public_key
            ok = ed25519_verify(ed25519_public_key(self._seed), body, sig)
            if not ok:
                return {"valid": False, "reason": "signature invalid"}
            payload = json.loads(body)
            if payload.get("expires_at") and payload["expires_at"] < time.time():
                return {"valid": False, "reason": "expired", "payload": payload}
            return {"valid": True, "payload": payload}
        except Exception as e:
            return {"valid": False, "reason": f"{type(e).__name__}: {e}"}

    def check_entitlement(self, tenant_id: str, plan: str, meter: str = "tasks_month") -> dict:
        limits = PLANS.get(plan)
        if not limits:
            return {"allowed": False, "reason": f"unknown plan {plan}"}
        used = self.store.meter_get(tenant_id, meter)
        limit = limits["max_tasks_per_month"]
        return {"allowed": used < limit, "used": used, "limit": limit,
                "meter": meter, "plan": plan}


class BillingProvider:
    """Provider-neutral billing interface. No live provider configured."""

    name = "none"

    def status(self) -> dict:
        return {"provider": None, "live": False,
                "note": "no billing provider configured; no charges possible"}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
