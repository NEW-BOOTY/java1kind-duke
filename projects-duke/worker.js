// Copyright © 2026 Devin B. Royal. All Rights Reserved.
// DUKE — Dynamic Universal Knowledge Engine: tenant knowledge workspace.
// Deterministic TF-IDF/keyword retrieval over the signed-in client's OWN
// entries only, with citations. No LLM is integrated; no generated answers
// are claimed. Grounded in ~/workspace/duke (v0.2.0, local, not production
// qualified) — notably duke/core/memory.py categories and hybrid retrieval.
const CONFIG = {
  slug: "duke", name: "DUKE",
  tagline: "Your private knowledge workspace: add entries, query them, and get ranked retrieval with citations to your own entries — nothing else.",
  status: "Functional client platform built from the audited DUKE v0.2.0 source (Phases 0–10, 50/50 local tests re-run 2026-12-12). The underlying DUKE platform is a local build: NOT production-ready, NOT externally certified, and this hosted workspace is a retrieval slice of it, not the full autonomous engineering platform.",
  limitations: "Retrieval is deterministic TF-IDF/keyword ranking — there is no LLM, no generated answer, and no external model provider. Results come only from entries you add to your own workspace. No live billing, no clustered/HA runtime, no independent security assessment.",
  accent: "#d4a72c", variant: 7,
};
export const CATEGORIES = ["semantic","repository","architecture","dependency","execution","failure","decision","operational","preference","provenance"];
const STOP = new Set("the a an and or of to in for on with is are was were be by at from as it its this that these those i we you they he she our your their my me us them him her what which who when where why how do does did can could should would will shall may might not no yes if then than so such into over under about".split(" "));
export function tokenize(text) {
  return (String(text || "").toLowerCase().match(/[a-z0-9][a-z0-9_-]{1,}/g) || []).filter(t => !STOP.has(t));
}
function snippet(content, terms) {
  const text = String(content || "");
  const lower = text.toLowerCase();
  let pos = -1;
  for (const t of terms) { const i = lower.indexOf(t); if (i >= 0 && (pos < 0 || i < pos)) pos = i; }
  if (pos < 0) return text.slice(0, 240);
  const start = Math.max(0, pos - 90), end = Math.min(text.length, pos + 170);
  return (start > 0 ? "…" : "") + text.slice(start, end).trim() + (end < text.length ? "…" : "");
}
// entries: [{id,title,content,category,tags,created_at,invalidated}]
export function rankEntries(entries, query, opts = {}) {
  const qTerms = [...new Set(tokenize(query))];
  if (!qTerms.length) throw new Error("Query is required: enter at least one meaningful keyword.");
  const pool = (entries || []).filter(e => e && !e.invalidated && (!opts.category || e.category === opts.category));
  const docs = pool.map(e => {
    const titleT = tokenize(e.title), tagT = tokenize((e.tags || []).join(" ")), bodyT = tokenize(e.content);
    const counts = new Map();
    for (const t of bodyT) counts.set(t, (counts.get(t) || 0) + 1);
    for (const t of tagT) counts.set(t, (counts.get(t) || 0) + 2);
    for (const t of titleT) counts.set(t, (counts.get(t) || 0) + 3);
    return { e, counts, len: Math.max(1, bodyT.length + tagT.length * 2 + titleT.length * 3) };
  });
  const df = new Map(qTerms.map(t => [t, docs.filter(d => d.counts.has(t)).length]));
  const N = Math.max(1, docs.length);
  const results = [];
  for (const d of docs) {
    let score = 0; const matched = [];
    for (const t of qTerms) {
      const c = d.counts.get(t) || 0;
      if (!c) continue;
      matched.push(t);
      const tf = c / Math.sqrt(d.len);
      const idf = Math.log((N + 1) / ((df.get(t) || 0) + 1)) + 1;
      score += tf * idf;
    }
    if (matched.length) {
      // Coverage bonus: matching more distinct query terms ranks higher.
      score *= (0.6 + 0.4 * (matched.length / qTerms.length));
      results.push({
        entryId: d.e.id, title: d.e.title, category: d.e.category,
        tags: d.e.tags || [], created_at: d.e.created_at || null,
        score: Math.round(score * 10000) / 10000,
        matchedTerms: matched,
        citation: `[Entry #${d.e.id} · ${d.e.title}]`,
        snippet: snippet(d.e.content, matched),
      });
    }
  }
  results.sort((a, b) => b.score - a.score || a.entryId - b.entryId);
  return results.slice(0, Math.min(20, opts.limit || 10));
}
export function analyze(input) {
  const query = String(input?.query || input?.text || "").trim();
  if (query.length < 2) throw new Error("Query is required: enter at least one meaningful keyword.");
  const entries = Array.isArray(input?.entries) ? input.entries : [];
  const results = rankEntries(entries, query, { category: input?.category || null });
  return {
    summary: results.length
      ? `Retrieved ${results.length} of your ${entries.filter(e => !e.invalidated).length} entries for "${query.slice(0, 80)}" (deterministic TF-IDF ranking, citations below).`
      : `No entries in your workspace match "${query.slice(0, 80)}". Add knowledge entries or try different keywords.`,
    method: "Deterministic TF-IDF/keyword retrieval over your own entries only. No LLM; no generated answer.",
    query, results,
    findings: results.map(r => ({ level: "info", title: r.citation, detail: `score ${r.score}; matched: ${r.matchedTerms.join(", ")} — ${r.snippet}` })),
    output: results.map((r, i) => `${i + 1}. ${r.citation} (score ${r.score})\n   ${r.snippet}`).join("\n") || "No matching entries.",
  };
}
export function validateEntry(body) {
  const title = String(body?.title || "").trim();
  const content = String(body?.content || "").trim();
  const category = String(body?.category || "semantic").trim().toLowerCase();
  const tags = Array.isArray(body?.tags) ? body.tags.map(t => String(t).trim().slice(0, 40)).filter(Boolean).slice(0, 12)
    : String(body?.tags || "").split(",").map(t => t.trim().slice(0, 40)).filter(Boolean).slice(0, 12);
  if (title.length < 2) throw new Error("Entry title is required (at least 2 characters).");
  if (content.length < 10) throw new Error("Entry content is required (at least 10 characters).");
  if (!CATEGORIES.includes(category)) throw new Error(`Invalid category. Use one of: ${CATEGORIES.join(", ")}.`);
  return { title: title.slice(0, 200), content: content.slice(0, 20000), category, tags };
}
const enc = new TextEncoder();
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = (s) => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function sha256(s) { return b64(await crypto.subtle.digest("SHA-256", enc.encode(s))); }
export async function hashPassword(pw, saltB64) {
  const salt = saltB64 ? unb64(saltB64) : crypto.getRandomValues(new Uint8Array(16));
  const key = await crypto.subtle.importKey("raw", enc.encode(pw), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", salt, iterations: 100000, hash: "SHA-256" }, key, 256);
  return { salt: b64(salt.buffer), hash: b64(bits) };
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const json = (o, status = 200, extra = {}) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra } });
function cookie(req, name) { const m = (req.headers.get("Cookie") || "").match(new RegExp(name + "=([^;]+)")); return m ? decodeURIComponent(m[1]) : null; }
async function audit(db, userId, action, detail) { try { await db.prepare("INSERT INTO audit_log(user_id,action,detail,created_at) VALUES(?,?,?,?)").bind(userId || null, action, String(detail || "").slice(0, 500), new Date().toISOString()).run(); } catch {} }
async function currentUser(req, db) {
  const tok = cookie(req, "session"); if (!tok) return null;
  const th = await sha256(tok);
  const row = await db.prepare("SELECT u.id,u.email,u.name,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?").bind(th, new Date().toISOString()).first();
  return row || null;
}
async function userEntries(db, userId) {
  const r = await db.prepare("SELECT id,title,input,result,created_at FROM records WHERE user_id=? ORDER BY id DESC LIMIT 500").bind(userId).all();
  const entries = [], queries = [];
  for (const row of r.results) {
    let inp = {}, res = {};
    try { inp = JSON.parse(row.input || "{}"); } catch {}
    try { res = JSON.parse(row.result || "{}"); } catch {}
    if (inp.kind === "entry") entries.push({ id: row.id, title: res.title || row.title, content: res.content || "", category: res.category || "semantic", tags: res.tags || [], created_at: row.created_at, invalidated: !!res.invalidated });
    else if (inp.kind === "query") queries.push({ id: row.id, title: row.title, query: inp.query, result: res, created_at: row.created_at });
  }
  return { entries, queries };
}
function heroSvg() {
  // Original artwork: crown over a knowledge graph, black/gold/silver + red.
  const nodes = [[140,300],[250,210],[360,300],[470,190],[580,290],[660,180],[400,120],[200,120]];
  const edges = [[0,1],[1,2],[2,3],[3,4],[4,5],[1,6],[3,6],[1,7],[6,7],[2,4]];
  return `<svg viewBox="0 0 800 420" role="img" aria-label="DUKE crown and knowledge graph artwork"><defs><radialGradient id="g" cx=".5" cy=".35" r=".9"><stop offset="0" stop-color="#2a2210"/><stop offset=".55" stop-color="#14120c"/><stop offset="1" stop-color="#070708"/></radialGradient></defs><rect width="800" height="420" fill="url(#g)"/>`
    + edges.map(([a,b]) => `<line x1="${nodes[a][0]}" y1="${nodes[a][1]}" x2="${nodes[b][0]}" y2="${nodes[b][1]}" stroke="#8a8a94" stroke-width="1.6" opacity=".55"/>`).join("")
    + nodes.map(([x,y],i) => `<circle cx="${x}" cy="${y}" r="${i===3?17:11}" fill="#0b0b0e" stroke="${i===3?"#c0272d":"#d4a72c"}" stroke-width="3"/><circle cx="${x}" cy="${y}" r="3.5" fill="#e8e8ec"/>`).join("")
    + `<path d="M310 78 L345 38 L385 72 L400 30 L415 72 L455 38 L490 78 L482 98 L318 98 Z" fill="none" stroke="#d4a72c" stroke-width="4" stroke-linejoin="round"/><circle cx="400" cy="26" r="6" fill="#c0272d"/>`
    + `<text x="48" y="382" fill="#f5e7bd" font-family="Georgia,serif" font-size="34">DUKE</text><text x="150" y="382" fill="#c9c9d1" font-family="system-ui" font-size="17">Dynamic Universal Knowledge Engine</text></svg>`;
}
function page() {
  const catOptions = CATEGORIES.map(c => `<option value="${c}">${c}</option>`).join("");
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DUKE — JAVA1KIND™ Knowledge Workspace</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#08080a;color:#ececf1}
a{color:#e9c766}header{display:flex;justify-content:space-between;align-items:center;padding:16px 28px;border-bottom:1px solid #2b2718;position:sticky;top:0;background:#08080ae8;backdrop-filter:blur(6px)}
.brand{font-weight:800;letter-spacing:.14em}.brand span{color:#d4a72c}main{max-width:1160px;margin:auto;padding:26px}
.hero{display:grid;grid-template-columns:.92fr 1.08fr;gap:30px;align-items:center;padding:18px 0 8px}.hero svg{width:100%;height:auto;border:1px solid #3a331d;border-radius:20px}
h1{font-family:Georgia,serif;font-size:clamp(44px,6vw,72px);letter-spacing:.06em;line-height:1;margin:.15em 0}.tag{font-size:19px;color:#d6d6de;line-height:1.55}
.card{background:#121216;border:1px solid #2e2a1c;border-radius:16px;padding:22px;margin:16px 0}.grid{display:grid;grid-template-columns:1fr 1.25fr;gap:18px}
input,textarea,select{width:100%;padding:11px;margin:6px 0 12px;background:#0b0b0e;color:#fff;border:1px solid #444;border-radius:9px}
button{background:#d4a72c;color:#111;border:0;padding:11px 17px;border-radius:9px;font-weight:750;cursor:pointer}button.secondary{background:#26262e;color:#fff;border:1px solid #555}button.danger{background:#3a1416;color:#ffb3b8;border:1px solid #c0272d;padding:6px 10px}
.badge{display:inline-block;border:1px solid #c0272d;color:#ffb3b8;border-radius:999px;padding:4px 11px;font-size:13px}
pre{white-space:pre-wrap;background:#0b0b0e;padding:14px;border-radius:10px;overflow:auto}.muted{color:#aaaab5}.err{color:#ff9aa2}.ok{color:#9fe8b1}
.cite{border-left:3px solid #d4a72c;padding:8px 14px;margin:12px 0;background:#0e0d09;border-radius:0 10px 10px 0}.cite b{color:#f5e7bd}.score{color:#c0272d;font-weight:700}
.entry{border:1px solid #2e2a1c;border-radius:12px;padding:12px 14px;margin:10px 0}.pill{display:inline-block;border:1px solid #555;border-radius:999px;padding:1px 8px;font-size:12px;color:#cfcfd8;margin-right:5px}
footer{padding:28px;text-align:center;color:#999;border-top:1px solid #2b2718}@media(max-width:860px){.hero,.grid{grid-template-columns:1fr}}
</style></head><body>
<header><div class="brand">DUKE <span>· JAVA1KIND™</span></div><nav><a href="#workspace">Workspace</a> · <a href="#query">Query</a> · <a href="mailto:Java1kind@programmer.net">Contact</a></nav></header>
<main>
<section class="hero"><div><span class="badge">Functional client platform — honest retrieval, no fake AI</span><h1>DUKE</h1><p class="tag">${esc(CONFIG.tagline)}</p>
<p>${esc(CONFIG.status)}</p><p class="muted"><strong>Limitations:</strong> ${esc(CONFIG.limitations)}</p>
<p class="muted">How it works: 1) create your account, 2) add knowledge entries (title, category, tags, content), 3) query — DUKE ranks <em>your</em> entries by TF-IDF and cites each result back to its entry. Query history is saved in your workspace.</p>
<p><a href="#workspace"><button>Open your knowledge workspace</button></a></p></div><div>${heroSvg()}</div></section>
<section id="workspace" class="grid">
<div class="card"><h2>Account</h2><div id="who" class="muted">Not signed in.</div>
<label>Name<input id="name" autocomplete="name"></label><label>Email<input id="email" type="email" autocomplete="email"></label>
<label>Password (10+ characters)<input id="password" type="password" autocomplete="current-password"></label>
<button id="register">Create account</button> <button id="login" class="secondary">Sign in</button> <button id="logout" class="secondary">Sign out</button>
<p id="authmsg"></p>
<h3>Add a knowledge entry</h3>
<label>Title<input id="etitle" placeholder="e.g. Deployment runbook — rollback steps"></label>
<label>Category<select id="ecategory">${catOptions}</select></label>
<label>Tags (comma-separated)<input id="etags" placeholder="deploy, rollback, cloudflare"></label>
<label>Content<textarea id="econtent" rows="7" placeholder="Write the knowledge itself — procedures, decisions, facts. Retrieval searches this text."></textarea></label>
<button id="addentry">Add entry to my workspace</button><p id="entrymsg"></p></div>
<div>
<div class="card" id="query"><h2>Query your knowledge</h2>
<label>Question / keywords<input id="q" placeholder="e.g. how do we roll back a deployment?"></label>
<label>Restrict to category (optional)<select id="qcategory"><option value="">all categories</option>${catOptions}</select></label>
<button id="runquery">Retrieve with citations</button><p id="querymsg"></p>
<div id="results"><p class="muted">Ranked results with citations to your own entries will appear here. This is deterministic TF-IDF retrieval — not a generated AI answer.</p></div></div>
<div class="card"><h2>My knowledge entries</h2><button id="refresh" class="secondary">Refresh</button><div id="entries" class="muted">Sign in to see your entries.</div></div>
</div></section>
<section class="card"><h2>Saved query history</h2><div id="history" class="muted">Sign in to see your saved queries.</div></section>
<section class="card"><h2>Audit trail</h2><div id="audit" class="muted">Sign in to see your audit trail.</div></section>
</main><footer>Copyright © 2026 Devin B. Royal. All Rights Reserved.<br>Support: <a href="mailto:Java1kind@programmer.net">Java1kind@programmer.net</a></footer>
<script>
let csrf=null;const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(path,opts={}){opts.headers={...(opts.headers||{}),"Content-Type":"application/json"};if(csrf&&opts.method&&opts.method!=="GET")opts.headers["X-CSRF"]=csrf;const r=await fetch(path,opts);const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||("HTTP "+r.status));return d}
function msg(id,t,ok){$(id).textContent=t;$(id).className=ok?"ok":"err"}
async function me(){try{const d=await api("/api/me");csrf=d.csrf;$("who").textContent="Signed in as "+d.user.email;await refresh()}catch{csrf=null;$("who").textContent="Not signed in."}}
async function auth(kind){try{const d=await api("/api/"+kind,{method:"POST",body:JSON.stringify({name:$("name").value,email:$("email").value,password:$("password").value})});csrf=d.csrf;msg("authmsg","Signed in as "+d.user.email,true);await me()}catch(e){msg("authmsg",e.message)}}
$("register").onclick=()=>auth("register");$("login").onclick=()=>auth("login");
$("logout").onclick=async()=>{try{await api("/api/logout",{method:"POST",body:"{}"});csrf=null;msg("authmsg","Signed out.",true);await me()}catch(e){msg("authmsg",e.message)}};
$("addentry").onclick=async()=>{try{const d=await api("/api/entries",{method:"POST",body:JSON.stringify({title:$("etitle").value,category:$("ecategory").value,tags:$("etags").value,content:$("econtent").value})});msg("entrymsg","Entry #"+d.entry.id+" saved: "+d.entry.title,true);$("etitle").value="";$("etags").value="";$("econtent").value="";await refresh()}catch(e){msg("entrymsg",e.message)}};
function renderResults(d){const r=d.result;$("results").innerHTML="<p>"+esc(r.summary)+"</p><p class=muted>"+esc(r.method)+"</p>"+(r.results.length?r.results.map((x,i)=>'<div class="cite"><b>'+(i+1)+". "+esc(x.citation)+'</b> <span class="score">score '+x.score+'</span><br><span class="pill">'+esc(x.category)+"</span>"+(x.tags||[]).map(t=>'<span class="pill">'+esc(t)+"</span>").join("")+"<p>"+esc(x.snippet)+'</p><p class="muted">Matched: '+esc(x.matchedTerms.join(", "))+"</p></div>").join(""):"<p>No matching entries in your workspace.</p>")}
$("runquery").onclick=async()=>{try{const d=await api("/api/query",{method:"POST",body:JSON.stringify({query:$("q").value,category:$("qcategory").value||null})});renderResults(d);msg("querymsg","Query saved to your history.",true);await refresh()}catch(e){msg("querymsg",e.message)}};
async function refresh(){try{
const d=await api("/api/entries");const live=d.entries.filter(e=>!e.invalidated);
$("entries").innerHTML=live.length?live.map(e=>'<div class="entry"><b>#'+e.id+" "+esc(e.title)+'</b> <span class="pill">'+esc(e.category)+"</span>"+(e.tags||[]).map(t=>'<span class="pill">'+esc(t)+"</span>").join("")+"<p class=muted>"+esc(String(e.content).slice(0,220))+'</p><button class="danger" data-invalidate="'+e.id+'">Invalidate</button></div>').join(""):"No entries yet — add your first knowledge entry.";
document.querySelectorAll("[data-invalidate]").forEach(b=>b.onclick=async()=>{try{await api("/api/entries/invalidate",{method:"POST",body:JSON.stringify({id:Number(b.dataset.invalidate)})});await refresh()}catch(e){msg("entrymsg",e.message)}});
const h=await api("/api/records");const qs=h.records.filter(r=>{try{return JSON.parse(r.input).kind==="query"}catch{return false}});
$("history").innerHTML=qs.length?qs.map(r=>"<p><strong>"+new Date(r.created_at).toLocaleString()+"</strong> — "+esc(r.title)+"</p>").join(""):"No saved queries yet.";
const a=await api("/api/audit");$("audit").innerHTML=a.events.map(e=>"<p>"+new Date(e.created_at).toLocaleString()+" — "+esc(e.action)+" "+esc(e.detail||"")+"</p>").join("")||"No events yet.";
}catch(e){$("entries").textContent=e.message}}
$("refresh").onclick=refresh;me();
</script></body></html>`;
}
export default {
  async fetch(req, env) {
    const url = new URL(req.url), db = env.DB;
    const sec = { "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY" };
    try {
      if (url.pathname === "/health") { await db.prepare("SELECT 1").first(); return json({ status: "ok", service: CONFIG.slug, platform: CONFIG.name, workflow: "tenant knowledge retrieval (deterministic TF-IDF, citations, no LLM)", time: new Date().toISOString() }, 200, sec); }
      if (url.pathname === "/" && req.method === "GET") return new Response(page(), { headers: { "Content-Type": "text/html; charset=utf-8", ...sec } });
      if (!url.pathname.startsWith("/api/")) return json({ error: "Not found" }, 404, sec);
      let body = {}; if (req.method === "POST") { const t = await req.text(); if (t.length > 200000) return json({ error: "Request too large" }, 413, sec); body = t ? JSON.parse(t) : {}; }
      if (url.pathname === "/api/register" || url.pathname === "/api/login") {
        const email = String(body.email || "").trim().toLowerCase(), pw = String(body.password || "");
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || pw.length < 10) return json({ error: "Use a valid email and a password of at least 10 characters." }, 400, sec);
        let user;
        if (url.pathname.endsWith("register")) {
          const ex = await db.prepare("SELECT id FROM users WHERE email=?").bind(email).first();
          if (ex) return json({ error: "Account already exists. Sign in instead." }, 409, sec);
          const { salt, hash } = await hashPassword(pw);
          const r = await db.prepare("INSERT INTO users(email,name,salt,pass_hash,created_at) VALUES(?,?,?,?,?)").bind(email, String(body.name || "").slice(0, 120), salt, hash, new Date().toISOString()).run();
          user = { id: r.meta.last_row_id, email };
          await audit(db, user.id, "register", email);
        } else {
          const row = await db.prepare("SELECT * FROM users WHERE email=?").bind(email).first();
          const recent = row ? await db.prepare("SELECT COUNT(*) c FROM audit_log WHERE user_id=? AND action='login_failed' AND created_at>?").bind(row.id, new Date(Date.now() - 900000).toISOString()).first() : null;
          if (recent && recent.c >= 8) return json({ error: "Too many failed sign-ins. Try again in 15 minutes." }, 429, sec);
          const ok = row && (await hashPassword(pw, row.salt)).hash === row.pass_hash;
          if (!ok) { if (row) await audit(db, row.id, "login_failed", email); return json({ error: "Invalid email or password." }, 401, sec); }
          user = { id: row.id, email: row.email };
          await audit(db, user.id, "login", email);
        }
        const token = b64(crypto.getRandomValues(new Uint8Array(32)).buffer).replaceAll("+", "-").replaceAll("/", "_");
        const csrf = b64(crypto.getRandomValues(new Uint8Array(24)).buffer).replaceAll("+", "-").replaceAll("/", "_");
        await db.prepare("INSERT INTO sessions(user_id,token_hash,csrf,expires_at,created_at) VALUES(?,?,?,?,?)").bind(user.id, await sha256(token), csrf, new Date(Date.now() + 7 * 864e5).toISOString(), new Date().toISOString()).run();
        return json({ user, csrf }, 200, { ...sec, "Set-Cookie": `session=${encodeURIComponent(token)}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=604800` });
      }
      const user = await currentUser(req, db);
      if (!user) return json({ error: "Sign in required." }, 401, sec);
      if (req.method === "POST" && req.headers.get("X-CSRF") !== user.csrf) return json({ error: "CSRF check failed. Refresh and sign in again." }, 403, sec);
      if (url.pathname === "/api/me") return json({ user: { id: user.id, email: user.email, name: user.name }, csrf: user.csrf }, 200, sec);
      if (url.pathname === "/api/logout") { await db.prepare("DELETE FROM sessions WHERE token_hash=?").bind(await sha256(cookie(req, "session"))).run(); await audit(db, user.id, "logout", ""); return json({ ok: true }, 200, { ...sec, "Set-Cookie": "session=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0" }); }
      if (url.pathname === "/api/entries" && req.method === "GET") {
        const { entries } = await userEntries(db, user.id);
        return json({ entries }, 200, sec);
      }
      if (url.pathname === "/api/entries" && req.method === "POST") {
        const entry = validateEntry(body);
        const r = await db.prepare("INSERT INTO records(user_id,title,input,result,created_at) VALUES(?,?,?,?,?)")
          .bind(user.id, entry.title, JSON.stringify({ kind: "entry" }), JSON.stringify(entry).slice(0, 100000), new Date().toISOString()).run();
        await audit(db, user.id, "entry_added", `#${r.meta.last_row_id} ${entry.title}`);
        return json({ entry: { id: r.meta.last_row_id, ...entry } }, 201, sec);
      }
      if (url.pathname === "/api/entries/invalidate" && req.method === "POST") {
        const id = Number(body.id);
        if (!Number.isInteger(id)) return json({ error: "Entry id is required." }, 400, sec);
        const row = await db.prepare("SELECT id,input,result FROM records WHERE id=? AND user_id=?").bind(id, user.id).first();
        if (!row) return json({ error: "Entry not found in your workspace." }, 404, sec);
        let inp = {}, res = {}; try { inp = JSON.parse(row.input || "{}"); res = JSON.parse(row.result || "{}"); } catch {}
        if (inp.kind !== "entry") return json({ error: "That record is not a knowledge entry." }, 400, sec);
        res.invalidated = true;
        await db.prepare("UPDATE records SET result=? WHERE id=? AND user_id=?").bind(JSON.stringify(res), id, user.id).run();
        await audit(db, user.id, "entry_invalidated", `#${id}`);
        return json({ ok: true, id }, 200, sec);
      }
      if ((url.pathname === "/api/query" || url.pathname === "/api/run") && req.method === "POST") {
        const { entries } = await userEntries(db, user.id);
        const result = analyze({ query: body.query || body.text, category: body.category || null, entries });
        const title = `Query: ${result.query.slice(0, 120)} → ${result.results.length} citation(s)`;
        const r = await db.prepare("INSERT INTO records(user_id,title,input,result,created_at) VALUES(?,?,?,?,?)")
          .bind(user.id, title.slice(0, 160), JSON.stringify({ kind: "query", query: result.query, category: body.category || null }).slice(0, 50000), JSON.stringify(result).slice(0, 100000), new Date().toISOString()).run();
        await audit(db, user.id, "query_run", title);
        return json({ id: r.meta.last_row_id, result }, 200, sec);
      }
      if (url.pathname === "/api/records" && req.method === "GET") {
        const r = await db.prepare("SELECT id,title,input,result,created_at FROM records WHERE user_id=? ORDER BY id DESC LIMIT 50").bind(user.id).all();
        return json({ records: r.results }, 200, sec);
      }
      if (url.pathname === "/api/audit") {
        const r = await db.prepare("SELECT action,detail,created_at FROM audit_log WHERE user_id=? ORDER BY id DESC LIMIT 50").bind(user.id).all();
        return json({ events: r.results }, 200, sec);
      }
      return json({ error: "Not found" }, 404, sec);
    } catch (e) {
      const status = /required|invalid|too short|missing/i.test(e.message) ? 400 : 500;
      return json({ error: status === 400 ? e.message : "Server error. Your saved work was not changed." }, status, sec);
    }
  }
};
// Copyright © 2026 Devin B. Royal. All Rights Reserved.
