# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Phase 8 — commercial platform: tenants, billing events, reconciliation.

Provider-neutral. The webhook handler verifies an HMAC-SHA256 signature
over the raw body (the pattern Stripe uses with its signing secret),
processes events idempotently (an event_id is applied at most once),
and synchronizes entitlements/subscription state. NO live billing
provider is configured and no charge can be made from this code —
connecting Stripe live requires Devin's separate authorization plus a
webhook secret supplied through secure storage.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time

from .licensing import PLANS
from .store import Store, new_id


class TenantManager:
    def __init__(self, store: Store):
        self.store = store

    def create(self, name: str, plan: str = "evaluation") -> dict:
        if plan not in PLANS:
            raise ValueError(f"unknown plan: {plan}")
        tid = new_id("tenant")
        self.store.execute(
            "INSERT INTO tenants(id,name,plan,status,created_at)"
            " VALUES(?,?,?,'active',?)", (tid, name, plan, time.time()))
        self.store.execute(
            "INSERT INTO subscriptions(tenant_id,plan,status,updated_at)"
            " VALUES(?,?, 'active', ?)", (tid, plan, time.time()))
        return {"id": tid, "name": name, "plan": plan, "status": "active"}

    def list(self) -> list[dict]:
        return self.store.query("SELECT * FROM tenants ORDER BY created_at")

    def set_status(self, tenant_id: str, status: str) -> None:
        if status not in ("active", "suspended", "closed"):
            raise ValueError(f"unknown tenant status: {status}")
        self.store.execute("UPDATE tenants SET status=? WHERE id=?",
                           (status, tenant_id))


def sign_payload(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class BillingEngine:
    def __init__(self, store: Store, webhook_secret: str):
        self.store = store
        self.webhook_secret = webhook_secret

    def handle_webhook(self, raw_body: bytes, signature: str) -> dict:
        expected = sign_payload(self.webhook_secret, raw_body)
        if not hmac.compare_digest(expected, signature or ""):
            return {"accepted": False, "reason": "signature invalid"}
        try:
            event = json.loads(raw_body)
        except Exception:
            return {"accepted": False, "reason": "invalid JSON"}
        event_id = event.get("id")
        etype = event.get("type")
        tenant_id = (event.get("data") or {}).get("tenant_id")
        if not event_id or not etype or not tenant_id:
            return {"accepted": False, "reason": "missing id/type/tenant_id"}
        existing = self.store.query_one(
            "SELECT * FROM billing_events WHERE event_id=?", (event_id,))
        if existing:
            return {"accepted": True, "duplicate": True,
                    "reason": "event already processed (idempotent)"}
        self.store.execute(
            "INSERT INTO billing_events(event_id,tenant_id,type,payload,processed_at)"
            " VALUES(?,?,?,?,?)",
            (event_id, tenant_id, etype, json.dumps(event), time.time()))
        applied = self._apply(tenant_id, etype, event.get("data") or {})
        return {"accepted": True, "duplicate": False, "applied": applied}

    def _apply(self, tenant_id: str, etype: str, data: dict) -> str:
        if etype == "subscription.created" or etype == "subscription.updated":
            plan = data.get("plan", "evaluation")
            if plan not in PLANS:
                return f"ignored: unknown plan {plan}"
            self.store.execute(
                "INSERT INTO subscriptions(tenant_id,plan,status,current_period_end,"
                "updated_at) VALUES(?,?, 'active', ?, ?)"
                " ON CONFLICT(tenant_id) DO UPDATE SET plan=excluded.plan,"
                " status='active', current_period_end=excluded.current_period_end,"
                " updated_at=excluded.updated_at",
                (tenant_id, plan, data.get("current_period_end"), time.time()))
            return f"subscription set to {plan}/active"
        if etype == "subscription.deleted":
            self.store.execute(
                "UPDATE subscriptions SET status='cancelled', updated_at=?"
                " WHERE tenant_id=?", (time.time(), tenant_id))
            return "subscription cancelled"
        if etype == "invoice.payment_failed":
            self.store.execute(
                "UPDATE subscriptions SET status='past_due', updated_at=?"
                " WHERE tenant_id=?", (time.time(), tenant_id))
            return "subscription marked past_due"
        return f"recorded only: {etype}"

    def reconcile(self, tenant_id: str) -> dict:
        sub = self.store.query_one(
            "SELECT * FROM subscriptions WHERE tenant_id=?", (tenant_id,))
        tenant = self.store.query_one(
            "SELECT * FROM tenants WHERE id=?", (tenant_id,))
        events = self.store.query(
            "SELECT COUNT(*) AS n FROM billing_events WHERE tenant_id=?",
            (tenant_id,))
        consistent = bool(sub and tenant and sub["plan"] == tenant["plan"]) \
            or bool(sub and not tenant)
        return {"tenant_id": tenant_id, "subscription": sub,
                "tenant": tenant, "billing_events": events[0]["n"],
                "plan_consistent": consistent}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
