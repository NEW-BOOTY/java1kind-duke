# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Enterprise Command Center — stdlib HTTP dashboard + REST API (Part XX).

Deployment Profile A (Sovereign Local) interface: Mission Control summary,
tasks, agents, approvals, memory, evidence, audit verification, health.
This is a local operational interface, NOT the React/Next.js frontend of
the full Part XX specification (classified PARTIAL in the registry).
Binds to 127.0.0.1 by default. No authentication in local profile —
documented limitation; do not expose beyond localhost without a
reverse proxy + auth (see SECURITY.md).
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .agents import AgentRegistry
from .store import Store
from .tasks import TaskManager

HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>DUKE — Mission Control</title>
<style>body{font-family:system-ui,sans-serif;background:#0b1020;color:#e6e9f5;margin:2rem}
h1{font-size:1.4rem}code{color:#8be9fd}.card{background:#141a30;border:1px solid #2a3355;
border-radius:8px;padding:1rem;margin:1rem 0}table{border-collapse:collapse}
td,th{border:1px solid #2a3355;padding:.3rem .6rem;text-align:left}</style></head>
<body><h1>DUKE — Mission Control</h1>
<p>Sovereign local profile. Live data: <a href="/api/status" style="color:#8be9fd">/api/status</a></p>
<div class="card" id="summary">Loading…</div>
<div class="card"><h2>Tasks</h2><div id="tasks"></div></div>
<div class="card"><h2>Agents</h2><div id="agents"></div></div>
<div class="card"><h2>Jobs &amp; Workers</h2><div id="jobs"></div></div>
<div class="card"><h2>Services</h2><div id="services"></div></div>
<div class="card"><h2>Evidence</h2><div id="evidence"></div></div>
<script>
fetch('/api/status').then(r=>r.json()).then(d=>{
 document.getElementById('summary').innerHTML =
  'Tasks: <b>'+d.task_count+'</b> · Completed: <b>'+d.completed+'</b> · '+
  'Audit chain valid: <b>'+d.audit_chain_valid+'</b> · Metrics: <code>'+
  JSON.stringify(d.meters)+'</code>';
 document.getElementById('tasks').innerHTML = '<table><tr><th>ID</th><th>State</th>'+
  '<th>Objective</th></tr>'+d.tasks.map(t=>'<tr><td>'+t.id+'</td><td>'+t.state+
  '</td><td>'+t.objective+'</td></tr>').join('')+'</table>';
 document.getElementById('agents').innerHTML = '<table><tr><th>Agent</th><th>State</th>'+
  '<th>Role</th></tr>'+d.agents.map(a=>'<tr><td>'+a.id+'</td><td>'+a.state+
  '</td><td>'+a.role+'</td></tr>').join('')+'</table>';
});
fetch('/api/jobs').then(r=>r.json()).then(j=>{
 document.getElementById('jobs').innerHTML = j.length ? '<table><tr><th>Job</th>'+
  '<th>Kind</th><th>State</th><th>Worker</th></tr>'+j.map(x=>'<tr><td>'+x.id+
  '</td><td>'+x.kind+'</td><td>'+x.state+'</td><td>'+(x.worker_id||'')+
  '</td></tr>').join('')+'</table>' : 'No jobs yet.';});
fetch('/api/services').then(r=>r.json()).then(s=>{
 document.getElementById('services').innerHTML = s.length ? '<table><tr><th>Service</th>'+
  '<th>State</th><th>Failures</th></tr>'+s.map(x=>'<tr><td>'+x.name+'</td><td>'+
  x.state+'</td><td>'+x.failures+'</td></tr>').join('')+'</table>' : 'No services registered.';});
fetch('/api/evidence').then(r=>r.json()).then(e=>{
 document.getElementById('evidence').innerHTML = e.length ? '<table><tr><th>ID</th>'+
  '<th>Kind</th><th>SHA-256</th></tr>'+e.slice(0,20).map(x=>'<tr><td>'+x.id+
  '</td><td>'+x.kind+'</td><td><code>'+x.sha256.slice(0,16)+'…</code></td></tr>').join('')+
  '</table>' : 'No evidence yet.';});
</script></body></html>"""


def make_handler(store: Store, tenant_id: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            tm = TaskManager(store)
            if self.path == "/health":
                self._json({"status": "ok", "service": "duke"})
            elif self.path == "/":
                body = HTML.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/status":
                tasks = [t.to_dict() for t in tm.list(tenant_id)]
                self._json({
                    "task_count": len(tasks),
                    "completed": sum(1 for t in tasks if t["state"] == "COMPLETED"),
                    "tasks": [{"id": t["id"], "state": t["state"],
                               "objective": t["objective"]} for t in tasks],
                    "agents": AgentRegistry(store).list(tenant_id),
                    "audit_chain_valid": store.verify_audit_chain(),
                    "meters": {"tasks_completed": store.meter_get(tenant_id, "tasks_completed"),
                               "tasks_month": store.meter_get(tenant_id, "tasks_month")},
                })
            elif self.path == "/api/tasks":
                self._json([t.to_dict() for t in tm.list(tenant_id)])
            elif self.path.startswith("/api/tasks/"):
                task_id = self.path.rsplit("/", 1)[-1]
                t = tm.get(tenant_id, task_id)
                if not t:
                    self._json({"error": "task not found"}, 404)
                else:
                    d = t.to_dict()
                    d["events"] = tm.events(task_id)
                    d["evidence"] = store.query(
                        "SELECT id,kind,sha256,created_at FROM evidence"
                        " WHERE task_id=? ORDER BY created_at", (task_id,))
                    self._json(d)
            elif self.path == "/api/agents":
                self._json(AgentRegistry(store).list(tenant_id))
            elif self.path == "/api/memory":
                from .memory import Memory
                self._json(Memory(store).list(tenant_id))
            elif self.path == "/api/evidence":
                self._json(store.query(
                    "SELECT id,task_id,kind,sha256,created_at,trace_id"
                    " FROM evidence WHERE tenant_id=? ORDER BY created_at DESC"
                    " LIMIT 200", (tenant_id,)))
            elif self.path == "/api/jobs":
                from .workers import JobQueue
                self._json(JobQueue(store).list(tenant_id))
            elif self.path == "/api/workers":
                from .workers import WorkerRegistry
                self._json(WorkerRegistry(store).list(tenant_id))
            elif self.path == "/api/services":
                from .reliability import HealthMonitor
                self._json(HealthMonitor(store).list(tenant_id))
            elif self.path == "/api/tenants":
                from .billing import TenantManager
                self._json(TenantManager(store).list())
            elif self.path == "/api/improvements":
                self._json(store.query(
                    "SELECT id,title,target,state,created_at FROM improvements"
                    " WHERE tenant_id=? ORDER BY created_at", (tenant_id,)))
            elif self.path == "/api/integrations":
                from .integrations import discover_integrations
                ws = os.path.abspath(os.path.join(
                    os.path.dirname(__file__), "..", "..", ".."))
                self._json(discover_integrations(ws))
            elif self.path == "/api/audit/verify":
                self._json({"valid": store.verify_audit_chain()})
            else:
                self._json({"error": "not found"}, 404)

    return Handler


def serve(store: Store, tenant_id: str = "default", host: str = "127.0.0.1",
          port: int = 8785) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(store, tenant_id))
    print(f"DUKE dashboard on http://{host}:{port}")
    server.serve_forever()
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
