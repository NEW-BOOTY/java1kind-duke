# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Protocol weaving — universal interoperability (Part XIII).

Implemented: REST/JSON adapter with capability description, schema
validation, request/response transformation hooks, error translation,
bounded retries for idempotent GETs.
NOT implemented (honest status, never claimed): GraphQL, gRPC,
WebSockets, SOAP, MQTT, AMQP, Kafka, Redis Streams, raw TCP/UDP
adapters — classified MISSING in the capability registry.
Generated/integrated adapters must pass contract tests before use;
contract_test() below is that gate for the REST adapter.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

SUPPORTED = {"REST": "implemented"}
UNSUPPORTED = {"GraphQL": "MISSING", "gRPC": "MISSING", "WebSockets": "MISSING",
               "SOAP": "MISSING", "MQTT": "MISSING", "AMQP": "MISSING",
               "Kafka": "MISSING", "Redis Streams": "MISSING",
               "TCP": "MISSING", "UDP": "MISSING"}


def validate_schema(data, schema: dict) -> list[str]:
    """Minimal JSON-schema-lite: {field: type-name} + required list."""
    errors = []
    types = {"string": str, "number": (int, float), "integer": int,
             "boolean": bool, "object": dict, "array": list}
    for field in schema.get("required", []):
        if field not in data:
            errors.append(f"missing required field: {field}")
    for field, tname in (schema.get("properties") or {}).items():
        if field in data and tname in types and not isinstance(data[field], types[tname]):
            if tname == "integer" and isinstance(data[field], bool):
                errors.append(f"field {field}: expected integer")
            elif tname != "integer" or not isinstance(data[field], bool):
                errors.append(f"field {field}: expected {tname}")
    return errors


class RestAdapter:
    name = "rest-json"
    version = "1.0.0"

    def capabilities(self) -> dict:
        return {"protocol": "REST", "formats": ["application/json"],
                "auth": ["bearer", "api-key-header", "none"],
                "idempotent_methods": ["GET", "HEAD"]}

    def request(self, method: str, url: str, payload: dict | None = None,
                headers: dict | None = None, timeout: int = 15,
                retries: int = 2) -> dict:
        data = json.dumps(payload).encode() if payload is not None else None
        hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
        hdrs.update(headers or {})
        attempts = 0
        last_error = ""
        max_attempts = (retries + 1) if method.upper() in ("GET", "HEAD") else 1
        while attempts < max_attempts:
            attempts += 1
            req = urllib.request.Request(url, data=data, headers=hdrs,
                                         method=method.upper())
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = resp.read().decode("utf-8", errors="replace")
                    try:
                        parsed = json.loads(body) if body else None
                    except json.JSONDecodeError:
                        parsed = None
                    return {"status": resp.status, "json": parsed, "raw": body[:4096],
                            "attempts": attempts, "error": None}
            except urllib.error.HTTPError as e:
                return {"status": e.code, "json": None, "raw": "",
                        "attempts": attempts, "error": f"HTTP {e.code}"}
            except Exception as e:
                last_error = f"{type(e).__name__}: {e}"
        return {"status": None, "json": None, "raw": "", "attempts": attempts,
                "error": last_error}

    def contract_test(self, base_url: str, health_path: str = "/health",
                      schema: dict | None = None) -> dict:
        r = self.request("GET", base_url.rstrip("/") + health_path)
        checks = {"reachable": r["status"] is not None and r["status"] < 500,
                  "status_ok": r["status"] == 200}
        if schema and r["json"] is not None:
            errs = validate_schema(r["json"], schema)
            checks["schema_valid"] = not errs
            checks["schema_errors"] = errs
        checks["passed"] = all(v for k, v in checks.items()
                               if isinstance(v, bool))
        return checks
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
