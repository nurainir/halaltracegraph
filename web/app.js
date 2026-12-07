// HalalTrace Graph, WASM UI. The Relate engine runs inside this browser tab (no server).
// The single source of truth (seed, tool Cypher, tracer templates) is data.json, produced by `python halaltrace.py export`.
import init, { RelateDb } from "./vendor/relate.js";

const $ = (s) => document.querySelector(s);
const DAY = 86_400_000;
const ANIMAL = new Set();
let D, db;
const state = { product: null, node: null, graph: null, hints: new Map(), cypherLog: [], busy: false, filter: "" };
const SESSIONS = {
  parser: ["s-parser", "ingredient-parser"],
  auditor: ["s-auditor", "supplier-auditor"],
  judge: ["s-judge", "verdict-agent"],
};

// ---------- DOM helpers ----------
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
}
const NS = "http://www.w3.org/2000/svg";
function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
}
const fmtDate = (ms) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const fmtShort = (ms) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "2-digit", timeZone: "UTC" });
const fmtTime = (ms) => new Date(ms).toLocaleTimeString("en-GB", { hour12: false });
const asOfStr = () => $("#asof").value;
const asOfMs = () => Date.parse(asOfStr() + "T00:00:00Z");
function toast(msg, ms = 6500) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), ms);
}
const STATUS_LABEL = { halal: "✓ Halal", doubtful: "! Doubtful", haram: "✕ Haram", none: "Not evaluated" };
const chip = (status, text) => h("span", { class: `chip ${status || "none"}` }, text ?? STATUS_LABEL[status] ?? STATUS_LABEL.none);
const clip = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
const listOf = (arr, n = 6) => (arr.length > n ? arr.slice(0, n).join(", ") + ` and ${arr.length - n} more` : arr.join(", "));

// ---------- engine ----------
function exec(query, params) {
  const r = JSON.parse(db.execute(query, params ? JSON.stringify(params) : null));
  if (r.error) throw new Error(r.error);
  return r.rows;
}

// embedding identical to halaltrace.py (FNV-1a hashed character trigrams, 96 dims)
function fnv1a(str) {
  let x = 0x811c9dc5;
  for (const b of new TextEncoder().encode(str)) x = Math.imul(x ^ b, 0x01000193) >>> 0;
  return x;
}
// words only: safe for a full-text query (no ^, ~, quotes or operators)
function ftQuery(text) {
  return (text.toLowerCase().match(/[a-z0-9]+/g) || []).join(" ") || "zzzz";
}
function embed(text) {
  let t = " " + text.toLowerCase().replace(/[^a-z0-9 ]+/g, " ") + " ";
  t = t.replace(/\s+/g, " ");
  const v = new Array(D.dim).fill(0);
  for (let i = 0; i < t.length - 2; i++) v[fnv1a(t.slice(i, i + 3)) % D.dim] += 1;
  const n = Math.sqrt(v.reduce((a, b) => a + b * b, 0)) || 1;
  return v.map((x) => x / n);
}

function seed() {
  for (const st of D.seed) exec(st.q, st.p);
  for (const [sid, agent] of Object.values(SESSIONS))
    exec("MERGE (s:Session {id: $id}) ON CREATE SET s.agent = $agent, s.started = $ts, s.n = 0", { id: sid, agent, ts: Date.now() });
}

// ---------- tracer (port of halaltrace.py) ----------
function hintFor(msg) {
  if (msg.includes("ConstraintValidationFailed")) return "Constraint violated: make sure key properties (session+seq, certificate no, ingredient key) are complete and unique.";
  if (/syntax/i.test(msg)) return "Cypher syntax error: check parentheses, label names and the $parameters used.";
  if (msg.includes("by zero")) return "Division by zero: guard with CASE WHEN x = 0 THEN null ELSE ... END.";
  if (/parameter/i.test(msg)) return "Missing parameter: pass every parameter the query uses.";
  return "Check the tool name and parameters. Use find_ingredient to look up a valid ingredient key.";
}
function logCypher(name, query, params) {
  const shown = JSON.stringify(params, (k, v) => (Array.isArray(v) && v.length > 8 && typeof v[0] === "number" ? `[vector, ${v.length} dims]` : v), 2);
  state.cypherLog.unshift({ name, query, params: shown, at: Date.now() });
  state.cypherLog.length = Math.min(state.cypherLog.length, 8);
}
function fail(sid, name, ask, err, hint) {
  const rows = exec(D.fail_template, { tc_sid: sid, tc_ts: Date.now(), tc_name: name, tc_ask: ask, tc_error: err });
  const seq = rows[0]?.seq;
  state.hints.set(`${sid}#${seq}`, hint);
  return { ok: false, seq, error: err, hint };
}
function call(who, name, ask, params = {}, limit = 20) {
  const [sid] = SESSIONS[who];
  const tool = D.tools[name];
  if (!tool) return fail(sid, name, ask, `ValueError: Unknown tool: ${name}`, `Available tools: ${Object.keys(D.tools).sort().join(", ")}`);
  const p = { min_score: 0, ...params, tc_lim: limit + 1, tc_sid: sid, tc_ts: Date.now(), tc_name: name, tc_ask: ask, tc_status: tool.kind === "read" ? "read" : "committed" };
  const query = D.trace_template.replace("%BODY%", tool.body);
  logCypher(name, tool.body, params);
  let row;
  try { row = exec(query, p)[0]; }
  catch (e) { return fail(sid, name, ask, e.message, hintFor(e.message)); }
  const truncated = row.answers.length > limit;
  const out = { ok: true, seq: row.seq, rows: row.answers.slice(0, limit), truncated };
  if (truncated) out.note = `Result truncated to ${limit} rows. Narrow the filter or raise the limit.`;
  return out;
}

// ---------- verdict rules (same as assess()/decide() in Python) ----------
function assess(f, asOf) {
  const out = [];
  const ing = f.ingredient, o = f.origin;
  if (o === "pork") return [{ sev: "haram", msg: `${ing}: pork-derived` }];
  if (o === "insect") out.push({ sev: "doubtful", msg: `${ing}: insect-derived, needs a religious ruling` });
  if (f.critical && !o) out.push({ sev: "doubtful", msg: `${ing}: origin of a critical ingredient is unknown` });
  if (!f.supplier) { out.push({ sev: "doubtful", msg: `${ing}: no supplier recorded` }); return out; }
  const need = D.meat_source[o];
  if (need && f.supplier_kind !== need) out.push({ sev: "doubtful", msg: `${ing}: ${o} must come from a ${D.kind_label[need]}, but ${f.supplier} is not one` });
  if (f.critical || ANIMAL.has(o)) {
    if (f.cert_until == null) out.push({ sev: "doubtful", msg: `${ing}: supplier ${f.supplier} has no halal certificate` });
    else if (f.cert_until < asOf) out.push({ sev: "doubtful", msg: `${ing}: certificate ${f.certs[0]} (${f.supplier}) expired` });
    else {
      const days = Math.floor((f.cert_until - asOf) / DAY);
      if (days <= 30) out.push({ sev: "warn", msg: `${ing}: certificate ${f.certs[0]} expires in ${days} days` });
    }
  }
  return out;
}
function decide(findings, asOf) {
  const rank = { halal: 0, doubtful: 1, haram: 2 };
  let status = "halal"; const reasons = [], warnings = [];
  for (const f of findings) for (const a of assess(f, asOf)) {
    if (a.sev === "warn") { warnings.push(a.msg); continue; }
    if (rank[a.sev] > rank[status]) status = a.sev;
    reasons.push(a.msg);
  }
  return { status, reasons, warnings };
}
function judgeProduct(product) {
  const ev = call("judge", "collect_findings", `collect findings for ${product}`, { product }, 100);
  if (!ev.ok) return ev;
  const v = decide(ev.rows, asOfMs());
  const res = call("judge", "record_verdict", `save verdict for ${product}`, {
    product, status: v.status, reasons: v.reasons, warnings: v.warnings,
    as_of: asOfStr(), session: SESSIONS.judge[0], evidence_seq: ev.seq,
  });
  return { ...res, verdict: v };
}

// ---------- display queries (not logged as tool calls) ----------
const qProducts = () => exec(`MATCH (p:Product) OPTIONAL MATCH (p)-[:HAS_VERDICT]->(v:Verdict {current: true})
  RETURN p.name AS name, v.status AS status, v.reasons AS reasons, v.warnings AS warnings, v.as_of AS as_of ORDER BY p.name`);
const qSubgraph = (product) => exec(`MATCH (p:Product {name: $p})-[:CONTAINS]->(top:Ingredient)-[:DERIVED_FROM*0..3]->(i:Ingredient)
  OPTIONAL MATCH (i)-[:HAS_ORIGIN]->(o:Origin)
  OPTIONAL MATCH (i)-[:SUPPLIED_BY]->(s:Supplier)
  OPTIONAL MATCH (s)-[:OPERATES]->(f:Facility)
  OPTIONAL MATCH (f)-[:HOLDS]->(c:Certificate)
  RETURN DISTINCT top.key AS top, i.key AS key, i.name AS ingredient, i.aliases AS aliases, i.critical AS critical,
         o.name AS origin, s.name AS supplier, s.kind AS supplier_kind, f.name AS facility,
         c.no AS cert, c.issuer AS issuer, c.valid_until AS cert_until
  ORDER BY key`, { p: product });
const qAudit = (product) => exec(`MATCH (p:Product {name: $p})-[:HAS_VERDICT]->(v:Verdict)
  OPTIONAL MATCH (v)-[:BASED_ON]->(e:ToolCall)
  OPTIONAL MATCH (e)-[:TOUCHED]->(t)
  RETURN v.status AS status, v.current AS current, v.as_of AS as_of, v.reasons AS reasons,
         e.agent AS agent, e.name AS call, e.seq AS seq, e.session AS session, count(t) AS touched
  ORDER BY seq DESC`, { p: product });
const qLog = () => exec(`MATCH (:Session)-[h:HAS_CALL]->(c:ToolCall)
  RETURN h.ts AS ts, c.session AS session, c.seq AS seq, c.agent AS agent, c.name AS name, c.ask AS ask,
         c.status AS status, c.rows AS rows, c.error AS error ORDER BY ts DESC, seq DESC LIMIT 80`);
const qLogCount = () => exec("MATCH (c:ToolCall) RETURN count(c) AS n")[0].n;
const qTouched = (label, key, val) => exec(`MATCH (n:${label} {${key}: $v})<-[:TOUCHED]-(c:ToolCall)
  RETURN c.agent AS agent, c.name AS name, c.status AS status, c.seq AS seq, c.session AS session ORDER BY seq DESC LIMIT 8`, { v: val });
const qUsedIn = (key) => exec(`MATCH (p:Product)-[:CONTAINS]->(:Ingredient)-[:DERIVED_FROM*0..3]->(i:Ingredient {key: $k}) RETURN DISTINCT p.name AS name ORDER BY name`, { k: key }).map((r) => r.name);

// ---------- graph ----------
const COL_W = { product: 150, ing: 160, origin: 120, sup: 190, cert: 150 }, GAP = 32, X0 = 4;
const COL = {}; { let x = X0; for (const [k, w] of Object.entries(COL_W)) { COL[k] = [x, w]; x += w + GAP; } }
const GRAPH_W = Object.values(COL_W).reduce((a, b) => a + b, 0) + GAP * 4 + X0 * 2;
const ROW = 66, TOP = 34, NH = 44;
const STATE_GLYPH = { ok: "✓", watch: "▲", warn: "!", bad: "✕", unknown: "?" };
const KIND_SHORT = { abattoir: "RPH · abattoir", poultry_slaughterhouse: "RPU · poultry abattoir" };
const wrap = (t, n) => { const out = []; let cur = ""; for (const w of t.split(" ")) { if ((cur + " " + w).trim().length > n && cur) { out.push(cur); cur = w; } else cur = (cur + " " + w).trim(); } if (cur) out.push(cur); return out.slice(0, 2).map((l) => clip(l, n)); };

function certState(until, asOf) {
  if (until == null) return { level: "bad", sub: "no certificate" };
  if (until < asOf) return { level: "bad", sub: `expired ${fmtShort(until)}` };
  const d = Math.floor((until - asOf) / DAY);
  if (d <= 30) return { level: "watch", sub: `expires in ${d} days` };
  return { level: "ok", sub: `valid to ${fmtShort(until)}` };
}
function ingLevel(f, asOf) {
  const a = assess(f, asOf);
  if (a.some((x) => x.sev === "haram")) return "bad";
  if (a.some((x) => x.sev === "doubtful")) return "warn";
  if (a.some((x) => x.sev === "warn")) return "watch";
  return "ok";
}
function buildGraph(product, rows) {
  const asOf = asOfMs();
  const ings = new Map();
  for (const r of rows) if (!ings.has(r.key)) ings.set(r.key, r);
  const tops = [...new Set(rows.map((r) => r.top))];
  const order = [...ings.keys()].sort((a, b) => (tops.includes(a) ? 0 : 1) - (tops.includes(b) ? 0 : 1) || a.localeCompare(b));
  const nodes = [], edges = [];
  const y = (i) => TOP + i * ROW;
  nodes.push({ id: "p", type: "product", level: "ok", title: product, sub: "product", col: "product", y: TOP + ((order.length - 1) * ROW) / 2 });
  const supRows = new Map();
  order.forEach((key, i) => {
    const r = ings.get(key);
    const f = { ...r, certs: r.cert ? [r.cert] : [] };
    nodes.push({ id: `i:${key}`, type: "ingredient", key, level: ingLevel(f, asOf), title: r.ingredient, sub: r.critical ? "critical ingredient" : "regular ingredient", col: "ing", y: y(i), data: f });
    if (tops.includes(key)) edges.push({ from: "p", to: `i:${key}` });
    const oLvl = r.origin === "pork" ? "bad" : r.origin === "insect" ? "warn" : r.origin ? "ok" : "unknown";
    nodes.push({ id: `o:${key}`, type: "origin", level: oLvl, title: r.origin ?? "unknown", sub: "origin", col: "origin", y: y(i), data: { origin: r.origin } });
    edges.push({ from: `i:${key}`, to: `o:${key}` });
    if (r.top !== key) edges.push({ from: `i:${r.top}`, to: `i:${key}`, derived: true });
    if (r.supplier) {
      if (!supRows.has(r.supplier)) supRows.set(r.supplier, { rows: [], r });
      supRows.get(r.supplier).rows.push(i);
      edges.push({ from: `i:${key}`, to: `s:${r.supplier}` });
    }
  });
  let lastY = -Infinity;
  [...supRows.entries()].map(([name, v]) => ({ name, v, y: y(v.rows.reduce((a, b) => a + b, 0) / v.rows.length) }))
    .sort((a, b) => a.y - b.y).forEach(({ name, v, y: yy }) => {
      const sy = Math.max(yy, lastY + ROW); lastY = sy;
      const cs = certState(v.r.cert_until, asOf);
      const kindOk = (() => { const o = v.rows.map((ri) => ings.get(order[ri]).origin).find((x) => D.meat_source[x]); return !o || v.r.supplier_kind === D.meat_source[o]; })();
      nodes.push({ id: `s:${name}`, type: "supplier", level: kindOk ? cs.level : "warn", title: name, sub: KIND_SHORT[v.r.supplier_kind] ?? v.r.facility ?? "", col: "sup", y: sy, data: v.r });
      nodes.push({ id: `c:${name}`, type: "cert", level: cs.level, title: v.r.cert ?? "No certificate", sub: cs.sub, col: "cert", y: sy, data: { ...v.r, state: cs } });
      edges.push({ from: `s:${name}`, to: `c:${name}` });
    });
  return { nodes, edges, height: Math.max(...nodes.map((n) => n.y)) + NH + 14, product };
}

function renderGraph() {
  const box = $("#graph");
  const g = state.graph;
  box.replaceChildren();
  if (!g) { box.append(h("p", { class: "empty" }, "Select a product on the left to see its ingredient, supplier and certificate chain.")); return; }
  const svg = s("svg", { viewBox: `0 0 ${GRAPH_W} ${g.height + 8}`, role: "group", "aria-label": `Halal supply chain graph for ${g.product}` });
  for (const [name, [x, w]] of [["Product", COL.product], ["Ingredient", COL.ing], ["Origin", COL.origin], ["Supplier", COL.sup], ["Certificate", COL.cert]])
    svg.append(s("text", { x: x + w / 2, y: 12, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)", "letter-spacing": ".06em" }, name.toUpperCase()));
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  const pos = (n) => ({ l: COL[n.col][0], r: COL[n.col][0] + COL[n.col][1], cy: n.y + NH / 2 });
  const eg = s("g");
  for (const e of g.edges) {
    const a = pos(byId.get(e.from)), b = pos(byId.get(e.to));
    let d;
    if (e.derived) { const x = a.l - 8; d = `M${a.l},${a.cy} C${x - 40},${a.cy} ${x - 40},${b.cy} ${b.l},${b.cy}`; }
    else { const mx = (a.r + b.l) / 2; d = `M${a.r},${a.cy} C${mx},${a.cy} ${mx},${b.cy} ${b.l},${b.cy}`; }
    eg.append(s("path", { d, class: `edge${e.derived ? " derived" : ""}`, "data-from": e.from, "data-to": e.to }));
  }
  svg.append(eg);
  for (const n of g.nodes) {
    const [x, w] = COL[n.col];
    const sel = state.node === n.id;
    svg.append(s("g", {
      class: `node ${n.type === "product" ? "product ok" : n.level}${sel ? " selected" : ""}`,
      tabindex: 0, role: "button", "data-id": n.id,
      "aria-label": `${n.title}, ${n.sub}`, transform: `translate(${x},${n.y})`,
      onclick: () => selectNode(n.id),
      onkeydown: (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); selectNode(n.id); } },
      onmouseenter: () => highlight(n.id), onmouseleave: () => highlight(null), onfocus: () => highlight(n.id), onblur: () => highlight(null),
    },
      s("rect", { width: w, height: NH, rx: 9 }),
      s("text", { class: "g", x: 11, y: 27 }, n.type === "product" ? "◆" : STATE_GLYPH[n.level]),
      ...(n.type === "product"
        ? wrap(n.title, Math.floor((w - 38) / 6.8)).map((l, i, arr) => s("text", { class: "t", x: 30, y: arr.length === 1 ? 26 : 19 + i * 14 }, l))
        : [s("text", { class: "t", x: 30, y: 19 }, clip(n.title, Math.floor((w - 38) / 6.9))),
           s("text", { class: "s", x: 30, y: 34 }, clip(n.sub, Math.floor((w - 38) / 5.8)))]),
      s("title", {}, `${n.title} · ${n.sub}`)));
  }
  box.append(svg);
}
function highlight(id) {
  const svg = $("#graph svg"); if (!svg) return;
  const hot = new Set();
  if (id) {
    const edges = [...svg.querySelectorAll(".edge")];
    const walk = (start, dir) => { const q = [start]; while (q.length) { const x = q.pop(); hot.add(x); for (const e of edges) { const a = e.dataset.from, b = e.dataset.to; if (dir === "up" && b === x && !hot.has(a)) q.push(a); if (dir === "down" && a === x && !hot.has(b)) q.push(b); } } };
    walk(id, "up"); walk(id, "down");
  }
  svg.querySelectorAll(".node").forEach((n) => n.classList.toggle("dim", !!id && !hot.has(n.dataset.id)));
  svg.querySelectorAll(".edge").forEach((e) => { const on = id && hot.has(e.dataset.from) && hot.has(e.dataset.to); e.classList.toggle("hot", !!on); e.classList.toggle("dim", !!id && !on); });
}

// ---------- right panels ----------
function renderVerdict(p) {
  const c = $("#verdict-card"); c.replaceChildren(h("h2", {}, "Verdict"));
  if (!p) { c.append(h("p", { class: "muted" }, "No product selected.")); return; }
  c.append(h("div", { class: "big" }, chip(p.status), h("strong", {}, p.name)));
  if (!p.status) { c.append(h("p", { class: "muted" }, "Click “Re-evaluate all products”.")); return; }
  c.append(h("p", { class: "muted" }, `Evaluated with reference date ${fmtDate(Date.parse(p.as_of + "T00:00:00Z"))}`));
  if (p.reasons?.length) c.append(h("ul", { class: "plain" }, p.reasons.map((r) => h("li", {}, r))));
  else c.append(h("p", {}, "No findings on critical ingredients."));
  if (p.warnings?.length) c.append(h("p", { class: "muted", style: "margin-top:8px" }, "Warnings"), h("ul", { class: "plain" }, p.warnings.map((r) => h("li", {}, r))));
}
function renderDetail() {
  const c = $("#detail-card"); c.replaceChildren(h("h2", {}, "Node detail"));
  const n = state.graph?.nodes.find((x) => x.id === state.node);
  if (!n) { c.append(h("p", { class: "muted" }, "Click a node in the graph to see its details and which tool calls have touched it.")); return; }
  const d = n.data ?? {};
  const kv = [];
  const add = (k, v) => v != null && v !== "" && kv.push(h("dt", {}, k), h("dd", {}, String(v)));
  const LV = { ok: "✓ compliant", watch: "▲ expiring soon", warn: "! doubtful", bad: "✕ problem", unknown: "? unknown" };
  c.append(h("div", { style: "display:flex;gap:8px;align-items:center;margin-bottom:4px" }, n.type === "product" ? null : chip(n.level, LV[n.level]), h("strong", {}, n.title)));
  let touched = [];
  if (n.type === "ingredient") {
    add("Aliases", d.aliases); add("Critical ingredient", d.critical ? "yes" : "no"); add("Origin", d.origin ?? "unknown"); add("Supplier", d.supplier ?? "none");
    add("Supplier type", D.kind_label[d.supplier_kind]);
    const msgs = assess(d, asOfMs());
    touched = qTouched("Ingredient", "key", n.key);
    c.append(h("dl", { class: "kv" }, kv));
    if (msgs.length) c.append(h("ul", { class: "plain" }, msgs.map((m) => h("li", {}, m.msg))));
    const used = qUsedIn(n.key);
    c.append(h("p", { class: "muted", style: "margin-top:6px" }, `Used in ${used.length} products: ${listOf(used)}`));
  } else if (n.type === "supplier" || n.type === "cert") {
    add("Supplier", d.supplier); add("Type", D.kind_label[d.supplier_kind]); add("Facility", d.facility); add("Certificate", d.cert ?? "none"); add("Issuer", d.issuer); add("Valid until", d.cert_until ? fmtDate(d.cert_until) : null);
    c.append(h("dl", { class: "kv" }, kv));
    if (d.cert) {
      touched = qTouched("Certificate", "no", d.cert);
      c.append(h("button", { class: "btn", onclick: () => runImpact(d.cert) }, "Analyse certificate impact"));
    }
  } else if (n.type === "origin") {
    add("Origin", d.origin ?? "unknown"); c.append(h("dl", { class: "kv" }, kv));
  } else { add("Product", n.title); c.append(h("dl", { class: "kv" }, kv)); touched = qTouched("Product", "name", n.title); }
  if (touched.length) {
    c.append(h("p", { class: "muted", style: "margin-top:8px" }, "Touched by tool calls"),
      h("ul", { class: "plain" }, touched.map((t) => h("li", {}, h("code", {}, `${t.name} #${t.seq}`), " by ", t.agent, " ", chip(t.status, t.status)))));
  }
}
function renderAudit(name) {
  const c = $("#audit-card"); c.replaceChildren(h("h2", {}, "Audit trail"));
  if (!name) { c.append(h("p", { class: "muted" }, "Select a product.")); return; }
  const rows = qAudit(name);
  if (!rows.length) { c.append(h("p", { class: "muted" }, "No verdict for this product yet.")); return; }
  c.append(h("p", { class: "muted" }, "Verdict → evidence tool call → nodes that call touched."),
    h("ul", { class: "trail" }, rows.map((r) => h("li", { class: r.current ? "current" : "" },
      h("div", {}, chip(r.status), " ", r.current ? "(current)" : "(history)", " · reference date ", r.as_of),
      h("div", { class: "muted" }, "based on ", h("code", {}, `${r.call} #${r.seq}`), ` (${r.session}) by ${r.agent}, touched ${r.touched} nodes`),
      r.reasons?.length ? h("div", { class: "muted" }, r.reasons.join("; ")) : null))));
}

// ---------- bottom panels ----------
function renderLog() {
  const rows = qLog();
  $("#log-count").textContent = qLogCount();
  const tb = h("tbody", {}, rows.map((r) => {
    const hint = state.hints.get(`${r.session}#${r.seq}`);
    return h("tr", {},
      h("td", { class: "mono" }, fmtTime(r.ts)), h("td", {}, r.agent, h("div", { class: "muted mono" }, `${r.session} #${r.seq}`)),
      h("td", { class: "mono" }, r.name), h("td", {}, chip(r.status, r.status)), h("td", {}, r.rows),
      h("td", r.error ? { class: "err" } : {}, r.error ? [r.error, hint ? h("div", { class: "muted" }, "Hint: " + hint) : null] : r.ask));
  }));
  $("#panel-log").replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, ["Time", "Agent", "Tool", "Status", "Rows", "Purpose / error"].map((x) => h("th", {}, x)))), tb));
}
function renderCypher() {
  const p = $("#panel-cypher"); p.replaceChildren();
  if (!state.cypherLog.length) { p.append(h("p", { class: "muted" }, "No tool calls yet.")); return; }
  p.append(h("p", { class: "muted" }, "Cypher body of each tool, wrapped by the tracer in one statement (CALL () { … } → CREATE ToolCall → FOREACH TOUCHED)."));
  for (const e of state.cypherLog) p.append(h("div", {}, h("strong", {}, `${e.name} · ${fmtTime(e.at)}`), h("pre", {}, e.query.replace(/ (MATCH|OPTIONAL MATCH|WITH|RETURN|WHERE|ORDER BY|CREATE|FOREACH|SET|UNWIND) /g, "\n$1 ").trim() + "\n\n// params\n" + e.params)));
}

// ---------- flow ----------
function renderProductList(prods) {
  const q = state.filter.trim().toLowerCase();
  const ul = $("#products"); ul.replaceChildren();
  const shown = prods.filter((p) => !q || p.name.toLowerCase().includes(q) || (p.status ?? "").includes(q));
  for (const p of shown) ul.append(h("li", { role: "option", tabindex: 0, "aria-selected": String(p.name === state.product), onclick: () => selectProduct(p.name),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectProduct(p.name); } } }, h("span", {}, p.name), chip(p.status)));
  if (!shown.length) ul.append(h("li", { class: "muted" }, "No matching products."));
  const n = (st) => prods.filter((p) => p.status === st).length;
  $("#summary").textContent = `${prods.length} products · ${n("halal")} halal · ${n("doubtful")} doubtful · ${n("haram")} haram`;
}
function refresh({ keepGraph = false } = {}) {
  const prods = qProducts();
  renderProductList(prods);
  const cur = prods.find((p) => p.name === state.product);
  if (!keepGraph) {
    state.graph = state.product ? buildGraph(state.product, qSubgraph(state.product)) : null;
    $("#graph-title").textContent = state.product ?? "Select a product";
  }
  renderGraph(); renderVerdict(cur ?? null); renderDetail(); renderAudit(state.product); renderLog(); renderCypher();
  const stale = cur?.as_of && cur.as_of !== asOfStr();
  const hint = $("#asof-hint"); hint.hidden = !stale;
  if (stale) hint.textContent = `Verdict was computed for ${cur.as_of}. Click “Re-evaluate” for this date.`;
}
function selectProduct(name) { state.product = name; state.node = null; refresh(); }
function selectNode(id) { state.node = id; renderGraph(); renderDetail(); highlight(null); }

function busy(fn) {
  return async (...a) => {
    if (state.busy) return; state.busy = true;
    document.querySelectorAll(".btn").forEach((b) => (b.disabled = true));
    await new Promise((r) => setTimeout(r, 30));
    try { await fn(...a); } catch (e) { toast("Something went wrong: " + e.message); console.error(e); }
    finally { state.busy = false; document.querySelectorAll(".btn").forEach((b) => (b.disabled = false)); }
  };
}
const snapshot = () => new Map(qProducts().map((p) => [p.name, p.status]));
function diffText(before, after) {
  const ch = [...after].filter(([n, st]) => before.get(n) !== st).map(([n, st]) => `${n}: ${STATUS_LABEL[before.get(n)] ?? "not evaluated"} → ${STATUS_LABEL[st]}`);
  return ch.length ? `${ch.length} verdict${ch.length > 1 ? "s" : ""} changed. ` + listOf(ch, 4) : "No verdict changed.";
}
function judgeAll() {
  for (const p of qProducts()) { const r = judgeProduct(p.name); if (!r.ok) throw new Error(r.error); }
}
function runImpact(cert) {
  const r = call("auditor", "impact_of_cert", `products affected by ${cert}`, { cert }, 100);
  refresh({ keepGraph: true });
  if (r.ok) toast(`Certificate ${cert} is used by: ${listOf([...new Set(r.rows.map((x) => x.product))]) || "no products"}`);
  return r;
}
function revoke(cert, label) {
  const before = snapshot();
  const up = call("auditor", "update_certificate", `simulate revocation of ${cert}`, { cert, valid_until: Date.parse("2026-11-30T00:00:00Z") });
  if (!up.ok) throw new Error(up.error);
  const imp = call("auditor", "impact_of_cert", `products affected by ${cert}`, { cert }, 100);
  for (const name of new Set(imp.rows.map((r) => r.product))) judgeProduct(name);
  refresh(); toast(`${label} certificate revoked. ` + diffText(before, snapshot()), 9000);
}

async function main() {
  D = await (await fetch("data.json")).json();
  $("#asof").value = D.as_of_default;
  D.animal_origins.forEach((x) => ANIMAL.add(x));
  await init();
  db = new RelateDb();
  seed();
  $("#engine-badge").textContent = "Relate WASM · running in your browser";
  $("#engine-badge").classList.add("ok");
  judgeAll();
  state.product = "Chocolate Wafer X";
  refresh();

  $("#asof").addEventListener("change", () => refresh());
  $("#product-filter").addEventListener("input", (e) => { state.filter = e.target.value; renderProductList(qProducts()); });
  $("#btn-rejudge").addEventListener("click", busy(() => {
    const before = snapshot(); judgeAll(); refresh(); toast(diffText(before, snapshot()));
  }));
  $("#btn-revoke-enzyme").addEventListener("click", busy(() => revoke(D.scenario_certs.enzyme, "BioEnzyme Asia")));
  $("#btn-revoke-poultry").addEventListener("click", busy(() => revoke(D.scenario_certs.poultry, "Mitra Poultry Slaughterhouse")));
  $("#btn-error").addEventListener("click", busy(() => {
    const r = call("auditor", "impact_of_cert", "deliberately missing the cert parameter", {});
    refresh({ keepGraph: true }); toast(`Error recorded (rolled_back). Hint for the agent: ${r.hint}`);
  }));
  $("#btn-reset").addEventListener("click", busy(() => {
    db.reset(); seed(); state.hints.clear(); state.cypherLog = []; $("#asof").value = D.as_of_default;
    judgeAll(); state.node = null; refresh(); toast("Data restored to its initial state.");
  }));
  $("#find-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("#find-q").value.trim(); if (!text) return;
    const r = call("parser", "find_ingredient", `label: '${text}'`, { q: embed(text), text: ftQuery(text), min_score: 0.3 }, 5);
    const ul = $("#find-results"); ul.replaceChildren();
    if (!r.ok) ul.append(h("li", { class: "muted" }, r.error + " " + r.hint));
    else if (!r.rows.length) ul.append(h("li", { class: "muted" }, "No ingredient is similar enough. Try other keywords."));
    else for (const x of r.rows) {
      const used = qUsedIn(x.key);
      ul.append(h("li", { tabindex: 0, onclick: () => { if (used[0]) { selectProduct(used[0]); selectNode(`i:${x.key}`); } } },
        h("div", {}, h("strong", {}, x.name), " ", x.critical ? chip("watch", "critical") : null, h("small", {}, `  via ${x.via.join(" + ")}`)),
        h("div", { class: "bar" }, h("i", { style: `width:${Math.round((x.score / (2 / 61)) * 100)}%` })),
        h("small", {}, used.length ? `used in ${listOf(used, 3)}` : "not used by any product")));
    }
    refresh({ keepGraph: true });
  });
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => { x.setAttribute("aria-selected", String(x === b)); $("#" + x.getAttribute("aria-controls")).hidden = x !== b; });
  }));
  window.__halal = { call, judgeProduct, exec, state, embed }; // for debugging and tests
  document.body.dataset.ready = "1";
}
main().catch((e) => { $("#engine-badge").textContent = "Engine failed to load: " + e.message; console.error(e); });
