// Copyright © 2026 Devin B. Royal. All Rights Reserved.
import assert from "node:assert";
import { analyze, rankEntries, tokenize, validateEntry, hashPassword, CATEGORIES } from "./worker.js";

let n = 0; const ok = (name, fn) => { fn(); n++; console.log("ok -", name); };
const entries = [
  { id: 1, title: "Deployment rollback runbook", category: "operational", tags: ["deploy", "rollback"], content: "To roll back a deployment, redeploy the previous worker version, verify the health endpoint, then watch error rates for fifteen minutes." },
  { id: 2, title: "Database backup policy", category: "operational", tags: ["backup", "d1"], content: "Backups run nightly. Restore drills happen monthly and backup integrity is checked with checksums before any restore." },
  { id: 3, title: "Pricing decision 2026", category: "decision", tags: ["pricing"], content: "We decided to keep the founding price flat for early clients and revisit pricing after the first ten paying customers." },
  { id: 4, title: "Old rollback note (superseded)", category: "operational", tags: ["rollback"], content: "Rollback rollback rollback old procedure.", invalidated: true },
];

ok("tokenize drops stopwords and punctuation", () => {
  assert.deepEqual(tokenize("How do we roll back a deployment?"), ["roll", "back", "deployment"]);
});
ok("rankEntries ranks the rollback runbook first with citation", () => {
  const r = rankEntries(entries, "how do we roll back a deployment");
  assert.equal(r[0].entryId, 1);
  assert.match(r[0].citation, /Entry #1/);
  assert.ok(r[0].matchedTerms.includes("deployment"));
  assert.ok(r[0].score > 0);
  assert.match(r[0].snippet.toLowerCase(), /roll back|deployment/);
});
ok("invalidated entries are excluded", () => {
  const r = rankEntries(entries, "rollback");
  assert.ok(!r.some(x => x.entryId === 4));
});
ok("category filter restricts pool", () => {
  const r = rankEntries(entries, "pricing customers", { category: "operational" });
  assert.equal(r.length, 0);
  const r2 = rankEntries(entries, "pricing customers", { category: "decision" });
  assert.equal(r2[0].entryId, 3);
});
ok("no-match query returns empty, honestly", () => {
  const out = analyze({ query: "quantum entanglement photosynthesis", entries });
  assert.equal(out.results.length, 0);
  assert.match(out.summary, /No entries/);
  assert.match(out.method, /No LLM/);
});
ok("analyze returns citations + findings", () => {
  const out = analyze({ query: "backup restore checksums", entries });
  assert.equal(out.results[0].entryId, 2);
  assert.ok(out.findings[0].title.includes("Entry #2"));
});
ok("empty/stopword-only query throws", () => {
  assert.throws(() => analyze({ query: "the and of", entries }), /required/);
  assert.throws(() => analyze({ query: "", entries }), /required/);
});
ok("tenant isolation logic: only supplied (own) entries can rank", () => {
  // Worker only ever passes entries fetched WHERE user_id = caller; ranking
  // over client B's empty set can never surface client A's entries.
  assert.equal(rankEntries([], "rollback deployment").length, 0);
  const bOnly = [{ id: 99, title: "B note", category: "semantic", tags: [], content: "B private rollback deployment secret note." }];
  const r = rankEntries(bOnly, "rollback deployment");
  assert.deepEqual(r.map(x => x.entryId), [99]);
});
ok("validateEntry accepts DUKE categories, rejects bad input", () => {
  assert.ok(CATEGORIES.includes("provenance") && CATEGORIES.length === 10);
  const e = validateEntry({ title: "T note", content: "long enough content here", category: "decision", tags: "a, b" });
  assert.deepEqual(e.tags, ["a", "b"]);
  assert.throws(() => validateEntry({ title: "x", content: "long enough content" }), /title/);
  assert.throws(() => validateEntry({ title: "ok title", content: "short" }), /content/);
  assert.throws(() => validateEntry({ title: "ok title", content: "long enough content", category: "nope" }), /Invalid category/);
});
ok("title/tag weighting beats body-only mention", () => {
  const pool = [
    { id: 10, title: "Unrelated memo", category: "semantic", tags: [], content: "This long memo mentions kubernetes once among many other words about cooking gardening travel music history geography weather sports finance cooking gardening travel." },
    { id: 11, title: "Kubernetes operations", category: "operational", tags: ["kubernetes"], content: "Cluster notes." },
  ];
  assert.equal(rankEntries(pool, "kubernetes")[0].entryId, 11);
});

// Auth hashing (async)
const { salt, hash } = await hashPassword("correct horse battery");
assert.ok(salt && hash && hash !== "correct horse battery");
assert.equal((await hashPassword("correct horse battery", salt)).hash, hash);
assert.notEqual((await hashPassword("wrong password here", salt)).hash, hash);
n++; console.log("ok - PBKDF2 hashPassword round-trip, wrong password differs");
console.log(`\n${n}/${n} tests passed`);
// Copyright © 2026 Devin B. Royal. All Rights Reserved.
