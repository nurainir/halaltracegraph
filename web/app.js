// HalalTrace Graph: UI WASM. Engine Relate berjalan di tab browser ini (tanpa server).
// Sumber tunggal (seed, tool Cypher, template tracer) dibaca dari data.json, hasil `python halaltrace.py export`.
import init, { RelateDb } from "./vendor/relate.js";

const $ = (s) => document.querySelector(s);
const DAY = 86_400_000;
const HEWANI = new Set();
let D, db;
const state = { product: null, node: null, graph: null, hints: new Map(), cypherLog: [], busy: false };
const SESSIONS = {
  parser: ["s-parser", "ingredient-parser"],
  auditor: ["s-auditor", "supplier-auditor"],
  judge: ["s-judge", "verdict-agent"],
};

// ---------- util DOM ----------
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
const fmtDate = (ms) => new Date(ms).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const fmtShort = (ms) => new Date(ms).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "2-digit", timeZone: "UTC" });
const fmtTime = (ms) => new Date(ms).toLocaleTimeString("id-ID", { hour12: false });
const asOfStr = () => $("#asof").value;
const asOfMs = () => Date.parse(asOfStr() + "T00:00:00Z");
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), 5200);
}
const STATUS_LABEL = { halal: "✓ Halal", syubhat: "! Syubhat", haram: "✕ Haram", none: "Belum dinilai" };
const chip = (status, text) => h("span", { class: `chip ${status || "none"}` }, text ?? STATUS_LABEL[status] ?? STATUS_LABEL.none);

// ---------- engine ----------
function exec(query, params) {
  const r = JSON.parse(db.execute(query, params ? JSON.stringify(params) : null));
  if (r.error) throw new Error(r.error);
  return r.rows;
}

// embedding identik dengan halaltrace.py (hash trigram FNV-1a, 96 dimensi)
function fnv1a(str) {
  let x = 0x811c9dc5;
  for (const b of new TextEncoder().encode(str)) x = Math.imul(x ^ b, 0x01000193) >>> 0;
  return x;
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

// ---------- tracer (port dari halaltrace.py) ----------
function hintFor(msg) {
  if (msg.includes("ConstraintValidationFailed")) return "Constraint dilanggar: pastikan properti kunci (mis. session+seq, no sertifikat, key bahan) lengkap dan unik.";
  if (/syntax/i.test(msg)) return "Sintaks Cypher salah: periksa tanda kurung, nama label, dan parameter ($...) yang dipakai.";
  if (msg.includes("by zero")) return "Pembagian dengan nol: tambahkan guard CASE WHEN x = 0 THEN null ELSE ... END.";
  if (/parameter/i.test(msg)) return "Parameter hilang: kirim semua parameter yang dipakai query.";
  return "Periksa nama tool dan parameter. Gunakan find_ingredient untuk mencari key bahan yang valid.";
}
function logCypher(name, query, params) {
  const shown = JSON.stringify(params, (k, v) => (Array.isArray(v) && v.length > 8 && typeof v[0] === "number" ? `[vektor ${v.length} dimensi]` : v), 2);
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
  if (!tool) return fail(sid, name, ask, `ValueError: Tool tidak dikenal: ${name}`, `Tool yang tersedia: ${Object.keys(D.tools).sort().join(", ")}`);
  const p = { min_score: 0, ...params, tc_lim: limit + 1, tc_sid: sid, tc_ts: Date.now(), tc_name: name, tc_ask: ask, tc_status: tool.kind === "read" ? "read" : "committed" };
  const query = D.trace_template.replace("%BODY%", tool.body);
  logCypher(name, tool.body, params);
  let row;
  try { row = exec(query, p)[0]; }
  catch (e) { return fail(sid, name, ask, e.message, hintFor(e.message)); }
  const truncated = row.answers.length > limit;
  const out = { ok: true, seq: row.seq, rows: row.answers.slice(0, limit), truncated };
  if (truncated) out.note = `Hasil dipotong ${limit} baris. Persempit filter atau naikkan limit.`;
  return out;
}

// ---------- aturan verdict (sama dengan decide() di Python) ----------
function assess(f, asOf) {
  const out = [];
  const ing = f.ingredient;
  if (f.origin === "babi") return [{ sev: "haram", msg: `${ing}: asal babi` }];
  if (f.origin === "serangga") out.push({ sev: "syubhat", msg: `${ing}: asal serangga, perlu kajian kehalalan` });
  if (f.critical && !f.origin) out.push({ sev: "syubhat", msg: `${ing}: asal-usul bahan kritis tidak diketahui` });
  if (f.critical || HEWANI.has(f.origin)) {
    if (!f.supplier) out.push({ sev: "syubhat", msg: `${ing}: tidak ada pemasok tercatat` });
    else if (f.cert_until == null) out.push({ sev: "syubhat", msg: `${ing}: pemasok ${f.supplier} tidak punya sertifikat` });
    else if (f.cert_until < asOf) out.push({ sev: "syubhat", msg: `${ing}: sertifikat ${f.certs[0]} (${f.supplier}) kedaluwarsa` });
    else {
      const days = Math.floor((f.cert_until - asOf) / DAY);
      if (days <= 30) out.push({ sev: "warn", msg: `${ing}: sertifikat ${f.certs[0]} habis dalam ${days} hari` });
    }
  }
  return out;
}
function decide(findings, asOf) {
  const rank = { halal: 0, syubhat: 1, haram: 2 };
  let status = "halal"; const reasons = [], warnings = [];
  for (const f of findings) for (const a of assess(f, asOf)) {
    if (a.sev === "warn") { warnings.push(a.msg); continue; }
    if (rank[a.sev] > rank[status]) status = a.sev;
    reasons.push(a.msg);
  }
  return { status, reasons, warnings };
}
function judgeProduct(product) {
  const ev = call("judge", "collect_findings", `kumpulkan temuan ${product}`, { product }, 100);
  if (!ev.ok) return ev;
  const v = decide(ev.rows, asOfMs());
  const res = call("judge", "record_verdict", `simpan verdict ${product}`, {
    product, status: v.status, reasons: v.reasons, warnings: v.warnings,
    as_of: asOfStr(), session: SESSIONS.judge[0], evidence_seq: ev.seq,
  });
  return { ...res, verdict: v };
}

// ---------- query tampilan (tidak dicatat sebagai tool call) ----------
const qProducts = () => exec(`MATCH (p:Product) OPTIONAL MATCH (p)-[:HAS_VERDICT]->(v:Verdict {current: true})
  RETURN p.name AS name, v.status AS status, v.reasons AS reasons, v.warnings AS warnings, v.as_of AS as_of ORDER BY p.name`);
const qSubgraph = (product) => exec(`MATCH (p:Product {name: $p})-[:CONTAINS]->(top:Ingredient)-[:DERIVED_FROM*0..3]->(i:Ingredient)
  OPTIONAL MATCH (i)-[:HAS_ORIGIN]->(o:Origin)
  OPTIONAL MATCH (i)-[:SUPPLIED_BY]->(s:Supplier)
  OPTIONAL MATCH (s)-[:OPERATES]->(f:Facility)
  OPTIONAL MATCH (f)-[:HOLDS]->(c:Certificate)
  RETURN DISTINCT top.key AS top, i.key AS key, i.name AS ingredient, i.aliases AS aliases, i.critical AS critical,
         o.name AS origin, s.name AS supplier, f.name AS facility, c.no AS cert, c.issuer AS issuer, c.valid_until AS cert_until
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
const qTouched = (label, key, val) => exec(`MATCH (n:${label} {${key}: $v})<-[:TOUCHED]-(c:ToolCall)
  RETURN c.agent AS agent, c.name AS name, c.status AS status, c.seq AS seq, c.session AS session ORDER BY seq DESC LIMIT 8`, { v: val });
const qUsedIn = (key) => exec(`MATCH (p:Product)-[:CONTAINS]->(:Ingredient)-[:DERIVED_FROM*0..3]->(i:Ingredient {key: $k}) RETURN DISTINCT p.name AS name ORDER BY name`, { k: key }).map((r) => r.name);

// ---------- graf ----------
const COL_W = { product: 120, ing: 150, origin: 120, sup: 160, cert: 170 }, GAP = 32, X0 = 4;
const COL = {}; { let x = X0; for (const [k, w] of Object.entries(COL_W)) { COL[k] = [x, w]; x += w + GAP; } }
const GRAPH_W = Object.values(COL_W).reduce((a, b) => a + b, 0) + GAP * 4 + X0 * 2;
const wrap = (t, n) => { const out = []; let cur = ""; for (const w of t.split(" ")) { if ((cur + " " + w).trim().length > n && cur) { out.push(cur); cur = w; } else cur = (cur + " " + w).trim(); } if (cur) out.push(cur); return out.slice(0, 2).map((l) => clip(l, n)); };
const ROW = 66, TOP = 34, NH = 44;
const STATE_GLYPH = { ok: "✓", watch: "▲", warn: "!", bad: "✕", unknown: "?" };

function certState(until, asOf) {
  if (until == null) return { level: "bad", sub: "tanpa sertifikat" };
  if (until < asOf) return { level: "bad", sub: `kedaluwarsa ${fmtShort(until)}` };
  const d = Math.floor((until - asOf) / DAY);
  if (d <= 30) return { level: "watch", sub: `habis dalam ${d} hari` };
  return { level: "ok", sub: `berlaku s.d. ${fmtShort(until)}` };
}
function ingLevel(f, asOf) {
  const a = assess(f, asOf);
  if (a.some((x) => x.sev === "haram")) return "bad";
  if (a.some((x) => x.sev === "syubhat")) return "warn";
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
  nodes.push({ id: "p", type: "product", level: "ok", title: product, sub: "produk", col: "product", y: TOP + ((order.length - 1) * ROW) / 2 });
  const supRows = new Map();
  order.forEach((key, i) => {
    const r = ings.get(key);
    const f = { ...r, certs: r.cert ? [r.cert] : [] };
    const lvl = ingLevel(f, asOf);
    nodes.push({ id: `i:${key}`, type: "ingredient", key, level: lvl, title: r.ingredient, sub: r.critical ? "bahan kritis" : "bahan biasa", col: "ing", y: y(i), data: f });
    if (tops.includes(key)) edges.push({ from: "p", to: `i:${key}` });
    const oLvl = r.origin === "babi" ? "bad" : r.origin === "serangga" ? "warn" : r.origin ? "ok" : (r.critical ? "unknown" : "unknown");
    nodes.push({ id: `o:${key}`, type: "origin", level: oLvl, title: r.origin ?? "tak diketahui", sub: "asal bahan", col: "origin", y: y(i), data: { origin: r.origin } });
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
      nodes.push({ id: `s:${name}`, type: "supplier", level: cs.level, title: name, sub: v.r.facility ?? "", col: "sup", y: sy, data: v.r });
      nodes.push({ id: `c:${name}`, type: "cert", level: cs.level, title: v.r.cert ?? "Tanpa sertifikat", sub: cs.sub, col: "cert", y: sy, data: { ...v.r, state: cs } });
      edges.push({ from: `s:${name}`, to: `c:${name}` });
    });
  const maxY = Math.max(...nodes.map((n) => n.y)) + NH + 14;
  return { nodes, edges, height: maxY, product };
}

function renderGraph() {
  const box = $("#graph");
  const g = state.graph;
  box.replaceChildren();
  if (!g) { box.append(h("p", { class: "empty" }, "Pilih produk di kiri untuk melihat rantai bahan, pemasok, dan sertifikatnya.")); return; }
  const W = GRAPH_W;
  const svg = s("svg", { viewBox: `0 0 ${W} ${g.height + 8}`, role: "group", "aria-label": `Graf rantai kehalalan ${g.product}` });
  for (const [name, [x, w]] of [["Produk", COL.product], ["Bahan", COL.ing], ["Asal", COL.origin], ["Pemasok", COL.sup], ["Sertifikat", COL.cert]])
    svg.append(s("text", { x: x + w / 2, y: 12, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)", "letter-spacing": ".06em" }, name.toUpperCase()));
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  const pos = (n) => ({ l: COL[n.col][0], r: COL[n.col][0] + COL[n.col][1], cy: n.y + NH / 2 });
  const eg = s("g");
  for (const e of g.edges) {
    const a = pos(byId.get(e.from)), b = pos(byId.get(e.to));
    const fromNode = byId.get(e.from), toNode = byId.get(e.to);
    let d;
    if (e.derived) { const x = a.l - 8; d = `M${a.l},${a.cy} C${x - 40},${a.cy} ${x - 40},${b.cy} ${b.l},${b.cy}`; }
    else { const mx = (a.r + b.l) / 2; d = `M${a.r},${a.cy} C${mx},${a.cy} ${mx},${b.cy} ${b.l},${b.cy}`; }
    eg.append(s("path", { d, class: `edge${e.derived ? " derived" : ""}`, "data-from": e.from, "data-to": e.to }));
  }
  svg.append(eg);
  for (const n of g.nodes) {
    const [x, w] = COL[n.col];
    const sel = state.node === n.id;
    const grp = s("g", {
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
      s("title", {}, `${n.title} · ${n.sub}`));
    svg.append(grp);
  }
  box.append(svg);
}
const clip = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
function highlight(id) {
  const svg = $("#graph svg"); if (!svg) return;
  const hot = new Set();
  if (id) {
    // sorot jalur: semua leluhur dan keturunan dari node
    const edges = [...svg.querySelectorAll(".edge")];
    const walk = (start, dir) => { const q = [start]; while (q.length) { const x = q.pop(); hot.add(x); for (const e of edges) { const a = e.dataset.from, b = e.dataset.to; if (dir === "up" && b === x && !hot.has(a)) q.push(a); if (dir === "down" && a === x && !hot.has(b)) q.push(b); } } };
    walk(id, "up"); walk(id, "down");
  }
  svg.querySelectorAll(".node").forEach((n) => n.classList.toggle("dim", !!id && !hot.has(n.dataset.id)));
  svg.querySelectorAll(".edge").forEach((e) => { const on = id && hot.has(e.dataset.from) && hot.has(e.dataset.to); e.classList.toggle("hot", !!on); e.classList.toggle("dim", !!id && !on); });
}

// ---------- panel kanan ----------
function renderVerdict(p) {
  const c = $("#verdict-card"); c.replaceChildren(h("h2", {}, "Verdict"));
  if (!p) { c.append(h("p", { class: "muted" }, "Belum ada produk dipilih.")); return; }
  c.append(h("div", { class: "big" }, chip(p.status), h("strong", {}, p.name)));
  if (!p.status) { c.append(h("p", { class: "muted" }, "Klik “Nilai ulang semua produk”.")); return; }
  c.append(h("p", { class: "muted" }, `Dinilai dengan tanggal acuan ${fmtDate(Date.parse(p.as_of + "T00:00:00Z"))}`));
  if (p.reasons?.length) c.append(h("ul", { class: "plain" }, p.reasons.map((r) => h("li", {}, r))));
  else c.append(h("p", {}, "Tidak ada temuan bermasalah pada bahan kritis."));
  if (p.warnings?.length) c.append(h("p", { class: "muted", style: "margin-top:8px" }, "Peringatan"), h("ul", { class: "plain" }, p.warnings.map((r) => h("li", {}, r))));
}
function renderDetail() {
  const c = $("#detail-card"); c.replaceChildren(h("h2", {}, "Detail node"));
  const n = state.graph?.nodes.find((x) => x.id === state.node);
  if (!n) { c.append(h("p", { class: "muted" }, "Klik node pada graf untuk melihat detail dan siapa saja yang pernah menyentuhnya.")); return; }
  const d = n.data ?? {};
  const kv = [];
  const add = (k, v) => v != null && v !== "" && kv.push(h("dt", {}, k), h("dd", {}, String(v)));
  c.append(h("div", { class: "big", style: "display:flex;gap:8px;align-items:center;margin-bottom:4px" }, n.type === "product" ? null : chip(n.level, { ok: "✓ sesuai", watch: "▲ perhatian", warn: "! syubhat", bad: "✕ bermasalah", unknown: "? tidak diketahui" }[n.level]), h("strong", {}, n.title)));
  let touched = [];
  if (n.type === "ingredient") {
    add("Alias", d.aliases); add("Bahan kritis", d.critical ? "ya" : "tidak"); add("Asal", d.origin ?? "tidak diketahui"); add("Pemasok", d.supplier ?? "-");
    const msgs = assess(d, asOfMs());
    touched = qTouched("Ingredient", "key", n.key);
    c.append(h("dl", { class: "kv" }, kv));
    if (msgs.length) c.append(h("ul", { class: "plain" }, msgs.map((m) => h("li", {}, m.msg))));
    const used = qUsedIn(n.key);
    c.append(h("p", { class: "muted", style: "margin-top:6px" }, `Dipakai di ${used.length} produk: ${used.join(", ")}`));
  } else if (n.type === "supplier" || n.type === "cert") {
    add("Pemasok", d.supplier); add("Fasilitas", d.facility); add("Sertifikat", d.cert ?? "tidak ada"); add("Penerbit", d.issuer); add("Berlaku s.d.", d.cert_until ? fmtDate(d.cert_until) : null);
    c.append(h("dl", { class: "kv" }, kv));
    if (d.cert) {
      touched = qTouched("Certificate", "no", d.cert);
      c.append(h("button", { class: "btn", onclick: () => runImpact(d.cert) }, "Analisis dampak sertifikat"));
    }
  } else if (n.type === "origin") {
    add("Asal", d.origin ?? "tidak diketahui"); c.append(h("dl", { class: "kv" }, kv));
  } else { add("Produk", n.title); c.append(h("dl", { class: "kv" }, kv)); touched = qTouched("Product", "name", n.title); }
  if (touched.length) {
    c.append(h("p", { class: "muted", style: "margin-top:8px" }, "Disentuh tool call"),
      h("ul", { class: "plain" }, touched.map((t) => h("li", {}, h("code", {}, `${t.name} #${t.seq}`), " oleh ", t.agent, " ", chip(t.status, t.status)))));
  }
}
function renderAudit(name) {
  const c = $("#audit-card"); c.replaceChildren(h("h2", {}, "Jejak audit"));
  if (!name) { c.append(h("p", { class: "muted" }, "Pilih produk.")); return; }
  const rows = qAudit(name);
  if (!rows.length) { c.append(h("p", { class: "muted" }, "Belum ada verdict untuk produk ini.")); return; }
  c.append(h("p", { class: "muted" }, "Verdict → tool call bukti → node yang disentuh bukti itu."),
    h("ul", { class: "trail" }, rows.map((r) => h("li", { class: r.current ? "current" : "" },
      h("div", {}, chip(r.status), " ", r.current ? "(saat ini)" : "(riwayat)", " · acuan ", r.as_of),
      h("div", { class: "muted" }, "berdasar ", h("code", {}, `${r.call} #${r.seq}`), ` (${r.session}) oleh ${r.agent}, menyentuh ${r.touched} node`),
      r.reasons?.length ? h("div", { class: "muted" }, r.reasons.join("; ")) : null))));
}

// ---------- panel bawah ----------
function renderLog() {
  const rows = qLog();
  $("#log-count").textContent = rows.length;
  const tb = h("tbody", {}, rows.map((r) => {
    const hint = state.hints.get(`${r.session}#${r.seq}`);
    return h("tr", {},
      h("td", { class: "mono" }, fmtTime(r.ts)), h("td", {}, r.agent, h("div", { class: "muted mono" }, `${r.session} #${r.seq}`)),
      h("td", { class: "mono" }, r.name), h("td", {}, chip(r.status, r.status)), h("td", {}, r.rows),
      h("td", r.error ? { class: "err" } : {}, r.error ? [r.error, hint ? h("div", { class: "muted" }, "Saran: " + hint) : null] : r.ask));
  }));
  $("#panel-log").replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, ["Waktu", "Agen", "Tool", "Status", "Baris", "Tujuan / error"].map((x) => h("th", {}, x)))), tb));
}
function renderCypher() {
  const p = $("#panel-cypher"); p.replaceChildren();
  if (!state.cypherLog.length) { p.append(h("p", { class: "muted" }, "Belum ada tool call.")); return; }
  p.append(h("p", { class: "muted" }, "Body Cypher tiap tool, dibungkus tracer dalam satu statement (CALL () { … } → CREATE ToolCall → FOREACH TOUCHED)."));
  for (const e of state.cypherLog) p.append(h("div", {}, h("strong", {}, `${e.name} · ${fmtTime(e.at)}`), h("pre", {}, e.query.replace(/ (MATCH|OPTIONAL MATCH|WITH|RETURN|WHERE|ORDER BY|CREATE|FOREACH|SET|UNWIND) /g, "\n$1 ").trim() + "\n\n// params\n" + e.params)));
}

// ---------- alur ----------
function refresh({ keepGraph = false } = {}) {
  const prods = qProducts();
  const ul = $("#products"); ul.replaceChildren();
  for (const p of prods) ul.append(h("li", { role: "option", tabindex: 0, "aria-selected": String(p.name === state.product), onclick: () => selectProduct(p.name),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectProduct(p.name); } } }, h("span", {}, p.name), chip(p.status)));
  const cur = prods.find((p) => p.name === state.product);
  if (!keepGraph) {
    state.graph = state.product ? buildGraph(state.product, qSubgraph(state.product)) : null;
    $("#graph-title").textContent = state.product ?? "Pilih produk";
  }
  renderGraph(); renderVerdict(cur ?? null); renderDetail(); renderAudit(state.product); renderLog(); renderCypher();
  const stale = cur?.as_of && cur.as_of !== asOfStr();
  const hint = $("#asof-hint"); hint.hidden = !stale;
  if (stale) hint.textContent = `Verdict dihitung untuk ${cur.as_of}. Klik “Nilai ulang” untuk tanggal ini.`;
}
function selectProduct(name) { state.product = name; state.node = null; refresh(); }
function selectNode(id) { state.node = id; renderGraph(); renderDetail(); highlight(null); }

function busy(fn) {
  return async (...a) => {
    if (state.busy) return; state.busy = true;
    document.querySelectorAll(".btn").forEach((b) => (b.disabled = true));
    await new Promise((r) => setTimeout(r, 30));
    try { await fn(...a); } catch (e) { toast("Terjadi kesalahan: " + e.message); console.error(e); }
    finally { state.busy = false; document.querySelectorAll(".btn").forEach((b) => (b.disabled = false)); }
  };
}
const snapshot = () => new Map(qProducts().map((p) => [p.name, p.status]));
function diffText(before, after) {
  const ch = [...after].filter(([n, s]) => before.get(n) !== s).map(([n, s]) => `${n}: ${STATUS_LABEL[before.get(n)] ?? "belum dinilai"} → ${STATUS_LABEL[s]}`);
  return ch.length ? ch.join(" · ") : "Tidak ada perubahan verdict.";
}
function judgeAll() {
  for (const p of qProducts()) { const r = judgeProduct(p.name); if (!r.ok) throw new Error(r.error); }
}
function runImpact(cert) {
  const r = call("auditor", "impact_of_cert", `produk terdampak sertifikat ${cert}`, { cert });
  refresh({ keepGraph: true });
  if (r.ok) toast(`Sertifikat ${cert} dipakai oleh: ${[...new Set(r.rows.map((x) => x.product))].join(", ") || "tidak ada produk"}`);
  return r;
}

async function main() {
  D = await (await fetch("data.json")).json();
  $("#asof").value = D.as_of_default;
  D.hewani.forEach((x) => HEWANI.add(x));
  await init();
  db = new RelateDb();
  seed();
  $("#engine-badge").textContent = "Relate WASM · berjalan di browser";
  $("#engine-badge").classList.add("ok");
  judgeAll();
  state.product = qProducts()[0]?.name ?? null;
  refresh();

  $("#asof").addEventListener("change", () => refresh());
  $("#btn-rejudge").addEventListener("click", busy(() => {
    const before = snapshot(); judgeAll(); refresh(); toast(diffText(before, snapshot()));
  }));
  $("#btn-revoke").addEventListener("click", busy(() => {
    const before = snapshot();
    const up = call("auditor", "update_certificate", "simulasi pencabutan SYN-HAL-0106", { cert: "SYN-HAL-0106", valid_until: Date.parse("2026-11-30T00:00:00Z") });
    if (!up.ok) throw new Error(up.error);
    const imp = call("auditor", "impact_of_cert", "produk terdampak SYN-HAL-0106", { cert: "SYN-HAL-0106" });
    for (const name of new Set(imp.rows.map((r) => r.product))) judgeProduct(name);
    refresh(); toast("Sertifikat BioEnzim dicabut. " + diffText(before, snapshot()));
  }));
  $("#btn-error").addEventListener("click", busy(() => {
    const r = call("auditor", "impact_of_cert", "sengaja tanpa parameter cert", {});
    refresh({ keepGraph: true }); toast(`Error tercatat (rolled_back). Saran untuk agen: ${r.hint}`);
  }));
  $("#btn-reset").addEventListener("click", busy(() => {
    db.reset(); seed(); state.hints.clear(); state.cypherLog = []; $("#asof").value = D.as_of_default;
    judgeAll(); state.node = null; refresh(); toast("Data dipulihkan ke kondisi awal.");
  }));
  $("#find-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("#find-q").value.trim(); if (!text) return;
    const r = call("parser", "find_ingredient", `label: '${text}'`, { q: embed(text), min_score: 0.3 }, 5);
    const ul = $("#find-results"); ul.replaceChildren();
    if (!r.ok) ul.append(h("li", { class: "muted" }, r.error + " " + r.hint));
    else if (!r.rows.length) ul.append(h("li", { class: "muted" }, "Tidak ada bahan yang cukup mirip. Coba kata kunci lain."));
    else for (const x of r.rows) {
      const used = qUsedIn(x.key);
      ul.append(h("li", { tabindex: 0, onclick: () => { if (used[0]) { selectProduct(used[0]); selectNode(`i:${x.key}`); } } },
        h("div", {}, h("strong", {}, x.name), " ", x.critical ? chip("watch", "kritis") : null, h("small", {}, `  ${Math.round(x.score * 100)}%`)),
        h("div", { class: "bar" }, h("i", { style: `width:${Math.round(x.score * 100)}%` })),
        h("small", {}, used.length ? `dipakai di ${used.join(", ")}` : "belum dipakai produk")));
    }
    refresh({ keepGraph: true });
  });
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => { x.setAttribute("aria-selected", String(x === b)); $("#" + x.getAttribute("aria-controls")).hidden = x !== b; });
  }));
  window.__halal = { call, judgeProduct, exec, state, embed }; // untuk debug dan uji
  document.body.dataset.ready = "1";
}
main().catch((e) => { $("#engine-badge").textContent = "Gagal memuat engine: " + e.message; console.error(e); });
