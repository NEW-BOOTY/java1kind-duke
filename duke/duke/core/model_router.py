# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Model-independent inference abstraction (Part VIII).

Providers are interchangeable behind this interface. The sovereign
default is the local deterministic provider (no external calls, no cost,
engineering data never leaves the machine). External providers are
DISABLED unless explicitly configured AND authorized; data classified
sensitive/sovereign is always routed local.
Performance records track actual task outcomes, not fluency.
"""
from __future__ import annotations

import time


class Provider:
    name = "abstract"
    local = False

    def capabilities(self) -> dict:
        return {"context_window": 0, "tasks": []}

    def health(self) -> bool:
        return False

    def estimate_cost(self, tokens: int) -> float:
        return 0.0


class LocalDeterministicProvider(Provider):
    name = "local-deterministic"
    local = True

    def capabilities(self) -> dict:
        return {"context_window": 200000,
                "tasks": ["discovery", "planning", "classification",
                          "verification", "summarization"]}

    def health(self) -> bool:
        return True

    def estimate_cost(self, tokens: int) -> float:
        return 0.0


class ExternalProviderStub(Provider):
    """Represents a configured commercial API provider. Ships disabled;
    enabling requires explicit operator configuration + authorization."""

    def __init__(self, name: str, enabled: bool = False):
        self.name = name
        self.enabled = enabled
        self.local = False

    def capabilities(self) -> dict:
        return {"context_window": 0, "tasks": [], "enabled": self.enabled}

    def health(self) -> bool:
        return False  # never probed without authorization

    def estimate_cost(self, tokens: int) -> float:
        return 0.0  # unknown pricing is not fabricated


class ModelRouter:
    def __init__(self, providers: list[Provider] | None = None,
                 external_authorized: bool = False):
        self.providers = providers or [LocalDeterministicProvider()]
        self.external_authorized = external_authorized
        self.performance: dict[str, dict] = {}

    def route(self, task_kind: str, sensitivity: str = "internal",
              context_tokens: int = 0, cost_limit: float | None = None) -> dict:
        started = time.time()
        # Sovereign / sensitive data: local only, unconditionally.
        if sensitivity in ("sovereign", "confidential", "secret"):
            p = self._local()
            return self._decision(p, "sensitivity requires local sovereign routing",
                                  started)
        if not self.external_authorized:
            p = self._local()
            return self._decision(p, "external inference not authorized; local default",
                                  started)
        # External authorized: still prefer a healthy provider that fits.
        for p in self.providers:
            if p.health() and p.capabilities()["context_window"] >= context_tokens:
                if cost_limit is None or p.estimate_cost(context_tokens) <= cost_limit:
                    return self._decision(p, "first healthy provider within budget", started)
        return self._decision(self._local(), "fallback to local provider", started)

    def _local(self) -> Provider:
        for p in self.providers:
            if p.local:
                return p
        lp = LocalDeterministicProvider()
        self.providers.append(lp)
        return lp

    def _decision(self, provider: Provider, reason: str, started: float) -> dict:
        return {"provider": provider.name, "local": provider.local,
                "reason": reason,
                "latency_ms": round((time.time() - started) * 1000, 2),
                "estimated_cost": provider.estimate_cost(0)}

    def record_outcome(self, provider: str, task_kind: str, success: bool) -> None:
        rec = self.performance.setdefault(provider, {"tasks": 0, "successes": 0})
        rec["tasks"] += 1
        rec["successes"] += 1 if success else 0
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
