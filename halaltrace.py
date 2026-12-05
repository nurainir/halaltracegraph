#!/usr/bin/env python3
"""HalalTrace Graph: pelacak asal-usul kehalalan produk (bahan -> pemasok -> sertifikat)
dengan jejak audit tool-call, terinspirasi cookbook "tool-call provenance" Relate.

Pakai:
    pip install relate-db
    python halaltrace.py setup            # skema + data sintetis ke halaltrace.relate
    python halaltrace.py demo             # skenario demo lengkap + self-check
    python halaltrace.py export           # tulis web/data.json untuk UI WASM
    python halaltrace.py judge "Wafer Cokelat X"
    python halaltrace.py impact SYN-HAL-0101
    python halaltrace.py find "mono- dan digliserida asam lemak"
    python halaltrace.py audit "Wafer Cokelat X"

SEMUA DATA ADALAH SINTETIS. Verdict di sini adalah alat bantu audit berbasis aturan,
bukan penetapan halal. Otoritas akhir tetap BPJPH / lembaga berwenang.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from datetime import datetime, timezone

import relate

DB_PATH = "halaltrace.relate"
DEFAULT_AS_OF = "2026-12-04"  # tanggal "hari ini" untuk demo yang deterministik
ROW_LIMIT = 20
HEWANI = {"sapi", "unggas", "babi", "serangga"}


def to_ms(date_str: str) -> int:
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def now_ms() -> int:
    return int(time.time() * 1000)


# --------------------------------------------------------------------------- #
# 1. Skema
# --------------------------------------------------------------------------- #
SCHEMA = [
    "CREATE CONSTRAINT product_name IF NOT EXISTS FOR (p:Product) REQUIRE p.name IS UNIQUE",
    "CREATE CONSTRAINT ingredient_key IF NOT EXISTS FOR (i:Ingredient) REQUIRE i.key IS UNIQUE",
    "CREATE CONSTRAINT supplier_name IF NOT EXISTS FOR (s:Supplier) REQUIRE s.name IS UNIQUE",
    "CREATE CONSTRAINT facility_name IF NOT EXISTS FOR (f:Facility) REQUIRE f.name IS UNIQUE",
    "CREATE CONSTRAINT cert_no IF NOT EXISTS FOR (c:Certificate) REQUIRE c.no IS UNIQUE",
    "CREATE CONSTRAINT origin_name IF NOT EXISTS FOR (o:Origin) REQUIRE o.name IS UNIQUE",
    "CREATE CONSTRAINT session_id IF NOT EXISTS FOR (s:Session) REQUIRE s.id IS UNIQUE",
    # sama seperti cookbook: satu ToolCall per (session, seq)
    "CREATE CONSTRAINT call_key IF NOT EXISTS FOR (c:ToolCall) REQUIRE (c.session, c.seq) IS NODE KEY",
]

# --------------------------------------------------------------------------- #
# 2. Data sintetis
# --------------------------------------------------------------------------- #
ORIGINS = [
    {"name": "nabati", "risk": "low"},
    {"name": "mikrobial", "risk": "low"},
    {"name": "sintetik", "risk": "low"},
    {"name": "mineral", "risk": "low"},
    {"name": "sapi", "risk": "needs_halal_slaughter"},
    {"name": "unggas", "risk": "needs_halal_slaughter"},
    {"name": "serangga", "risk": "syubhat"},
    {"name": "babi", "risk": "haram"},
]

# (supplier, facility, cert_no, issuer, valid_until)  -- cert None = tanpa sertifikat
SUPPLY_CHAIN = [
    ("PT Gelindo Prima", "Pabrik Gelindo Cikarang", "SYN-HAL-0101", "BPJPH", "2026-10-31"),  # KEDALUWARSA
    ("CV Emulsi Nusantara", "Pabrik Emulsi Bekasi", "SYN-HAL-0102", "BPJPH", "2027-08-15"),
    ("PT Agro Sawit Lestari", "Refinery Sawit Dumai", "SYN-HAL-0103", "BPJPH", "2027-03-01"),
    ("PT Susu Segar Raya", "Dairy Plant Pasuruan", "SYN-HAL-0104", "BPJPH", "2027-01-20"),
    ("Aroma Cipta Boga", "Lab Perisa Tangerang", "SYN-HAL-0105", "BPJPH", "2027-06-30"),
    ("BioEnzim Asia", "BioPlant Singapore", "SYN-HAL-0106", "Lembaga LN (diakui)", "2026-12-20"),  # segera habis
    ("Lemak Nusantara Impor", "Gudang Lemak Tanjung Priok", None, None, None),  # tanpa sertifikat
]

# key, nama, alias, kritis, origin, pemasok, turunan_dari
INGREDIENTS = [
    ("terigu", "Tepung terigu", "gandum wheat flour", False, "nabati", None, None),
    ("gula", "Gula", "sukrosa sugar", False, "nabati", None, None),
    ("garam", "Garam", "sodium chloride", False, "mineral", None, None),
    ("minyak-sawit", "Minyak sawit", "palm oil cpo", False, "nabati", "PT Agro Sawit Lestari", None),
    ("lesitin", "Lesitin kedelai", "E322 emulsifier soy lecithin", True, "nabati", "PT Agro Sawit Lestari", None),
    ("e471", "Emulsifier E471", "mono dan digliserida asam lemak mono diglycerides of fatty acids", True,
     None, "CV Emulsi Nusantara", None),  # asal-usul TIDAK diketahui
    ("gelatin", "Gelatin sapi", "gelatin gelling agent bovine", True, "sapi", "PT Gelindo Prima", None),
    ("karmin", "Pewarna karmin", "E120 carmine cochineal pewarna merah", True, "serangga", "Aroma Cipta Boga", None),
    ("vanila", "Perisa vanila", "vanilla flavour pelarut etanol ethanol", True, "sintetik", "Aroma Cipta Boga", None),
    ("susu-bubuk", "Susu bubuk", "skim milk powder susu", True, "sapi", "PT Susu Segar Raya", None),
    ("whey", "Protein susu", "whey protein konsentrat", True, "sapi", "PT Susu Segar Raya", "susu-bubuk"),
    ("rennet", "Rennet mikrobial", "enzim pengental keju microbial rennet chymosin", True, "mikrobial",
     "BioEnzim Asia", None),
    ("l-sistein", "L-sistein", "E920 l-cysteine pelembut adonan dough conditioner", True, "unggas",
     "BioEnzim Asia", None),
    ("lard", "Shortening lemak babi", "lard shortening lemak hewani", True, "babi", "Lemak Nusantara Impor", None),
    ("bumbu-soto", "Bumbu soto bubuk", "rempah soto seasoning", False, "nabati", None, None),
]

PRODUCTS = {
    "Wafer Cokelat X": ["terigu", "gula", "minyak-sawit", "lesitin", "e471", "vanila", "susu-bubuk"],
    "Permen Jeli Buah": ["gula", "gelatin", "karmin", "vanila"],
    "Biskuit Krim Vanila": ["terigu", "gula", "minyak-sawit", "lesitin", "vanila", "l-sistein", "susu-bubuk"],
    "Es Krim Stroberi": ["susu-bubuk", "gula", "gelatin", "karmin", "vanila"],
    "Keju Slice Olahan": ["susu-bubuk", "whey", "rennet", "garam"],
    "Mi Instan Soto": ["terigu", "minyak-sawit", "garam", "bumbu-soto", "lesitin"],
    "Pia Kacang Impor": ["terigu", "gula", "lard"],
}


# --------------------------------------------------------------------------- #
# 3. Embedding ringan untuk vector search (tanpa model eksternal)
#    Hash trigram karakter -> vektor 96 dimensi ter-normalisasi.
#    Di produksi: ganti dengan embedding model sungguhan; query-nya tidak berubah.
# --------------------------------------------------------------------------- #
DIM = 96


def fnv1a(s: str) -> int:
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


def embed(text: str) -> list[float]:
    t = " " + re.sub(r"[^a-z0-9 ]+", " ", text.lower()) + " "
    t = re.sub(r"\s+", " ", t)
    v = [0.0] * DIM
    for i in range(len(t) - 2):
        v[fnv1a(t[i:i + 3]) % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 6) for x in v]


# --------------------------------------------------------------------------- #
# 4. Setup & seed
# --------------------------------------------------------------------------- #
def seed_statements() -> list[tuple[str, dict]]:
    """Semua statement seed (cypher, params). Dipakai Python dan diekspor ke UI WASM."""
    out: list[tuple[str, dict]] = [(stmt, {}) for stmt in SCHEMA]
    out.append(("UNWIND $rows AS r MERGE (o:Origin {name: r.name}) SET o.risk = r.risk", {"rows": ORIGINS}))

    certs = [
        {"sup": s, "fac": f, "no": no, "issuer": iss, "until": to_ms(u) if u else None}
        for s, f, no, iss, u in SUPPLY_CHAIN
    ]
    out.append((
        """
        UNWIND $rows AS r
        MERGE (s:Supplier {name: r.sup})
        MERGE (f:Facility {name: r.fac})
        MERGE (s)-[:OPERATES]->(f)
        FOREACH (_ IN CASE WHEN r.no IS NULL THEN [] ELSE [1] END |
            MERGE (c:Certificate {no: r.no}) SET c.issuer = r.issuer, c.valid_until = r.until
            MERGE (f)-[:HOLDS]->(c))
        """,
        {"rows": certs},
    ))

    ing_rows = [
        {"key": k, "name": n, "aliases": a, "critical": crit, "emb": embed(f"{n} {a}"),
         "origin": o, "sup": s, "from": d}
        for k, n, a, crit, o, s, d in INGREDIENTS
    ]
    out.append((
        """
        UNWIND $rows AS r
        MERGE (i:Ingredient {key: r.key})
        SET i.name = r.name, i.aliases = r.aliases, i.critical = r.critical, i.emb = r.emb
        """,
        {"rows": ing_rows},
    ))
    out.append((
        """
        UNWIND $rows AS r
        MATCH (i:Ingredient {key: r.key})
        FOREACH (_ IN CASE WHEN r.origin IS NULL THEN [] ELSE [1] END |
            MERGE (o:Origin {name: r.origin}) MERGE (i)-[:HAS_ORIGIN]->(o))
        FOREACH (_ IN CASE WHEN r.sup IS NULL THEN [] ELSE [1] END |
            MERGE (s:Supplier {name: r.sup}) MERGE (i)-[:SUPPLIED_BY]->(s))
        FOREACH (_ IN CASE WHEN r.from IS NULL THEN [] ELSE [1] END |
            MERGE (d:Ingredient {key: r.from}) MERGE (i)-[:DERIVED_FROM]->(d))
        """,
        {"rows": ing_rows},
    ))

    prod_rows = [{"name": p, "keys": ks} for p, ks in PRODUCTS.items()]
    out.append((
        """
        UNWIND $rows AS r
        MERGE (p:Product {name: r.name})
        WITH p, r
        UNWIND r.keys AS k
        MATCH (i:Ingredient {key: k})
        MERGE (p)-[:CONTAINS]->(i)
        """,
        {"rows": prod_rows},
    ))
    return out


def setup(conn, reset: bool = True) -> None:
    cur = conn.cursor()
    if reset:
        cur.execute("MATCH (n) DETACH DELETE n")
    for q, p in seed_statements():
        cur.execute(q, p)


def open_session(conn, session_id: str, agent: str) -> None:
    conn.cursor().execute(
        "MERGE (s:Session {id: $id}) ON CREATE SET s.agent = $agent, s.started = $ts, s.n = 0",
        {"id": session_id, "agent": agent, "ts": now_ms()},
    )


# --------------------------------------------------------------------------- #
# 5. Tool Cypher (setiap body mengembalikan `answer` untuk agen & `touched` untuk audit)
# --------------------------------------------------------------------------- #
TOOLS = {
    # Vector search: cocokkan teks label bebas ke bahan kanonik
    "find_ingredient": ("read", """
        MATCH (i:Ingredient)
        WITH i, vector.similarity.cosine(i.emb, $q) AS score
        WHERE score >= $min_score
        ORDER BY score DESC LIMIT $tc_lim
        RETURN {key: i.key, name: i.name, critical: i.critical,
                score: round(score * 1000) / 1000} AS answer, [i] AS touched
    """),
    # Temuan per bahan (termasuk bahan turunan sampai 3 tingkat)
    "collect_findings": ("read", """
        MATCH (p:Product {name: $product})-[:CONTAINS]->(top:Ingredient)
        MATCH (top)-[:DERIVED_FROM*0..3]->(i:Ingredient)
        OPTIONAL MATCH (i)-[:HAS_ORIGIN]->(o:Origin)
        OPTIONAL MATCH (i)-[:SUPPLIED_BY]->(s:Supplier)
        OPTIONAL MATCH (s)-[:OPERATES]->(:Facility)-[:HOLDS]->(c:Certificate)
        WITH top, i, o, s, collect(c.valid_until) AS untils, collect(c.no) AS nos, collect(c) AS cs
        ORDER BY top.key, i.key LIMIT $tc_lim
        RETURN {ingredient: i.name, via: top.name, critical: i.critical, origin: o.name,
                supplier: s.name, certs: nos,
                cert_until: CASE WHEN size(untils) = 0 THEN null
                                 ELSE reduce(m = 0, x IN untils | CASE WHEN x > m THEN x ELSE m END) END
               } AS answer, [i] + cs AS touched
    """),
    # Dampak jika sebuah sertifikat bermasalah
    "impact_of_cert": ("read", """
        MATCH (c:Certificate {no: $cert})<-[:HOLDS]-(:Facility)<-[:OPERATES]-(s:Supplier)
        MATCH (i:Ingredient)-[:SUPPLIED_BY]->(s)
        MATCH (p:Product)-[:CONTAINS]->(:Ingredient)-[:DERIVED_FROM*0..3]->(i)
        WITH DISTINCT p, i, s, c
        ORDER BY p.name LIMIT $tc_lim
        RETURN {product: p.name, ingredient: i.name, supplier: s.name, cert: c.no} AS answer,
               [p, i, c] AS touched
    """),
    # Tulis verdict baru; yang lama ditandai current=false; hubungkan ke ToolCall bukti
    "record_verdict": ("write", """
        MATCH (p:Product {name: $product})
        OPTIONAL MATCH (p)-[:HAS_VERDICT]->(old:Verdict {current: true})
        SET old.current = false
        CREATE (p)-[:HAS_VERDICT]->(v:Verdict {status: $status, reasons: $reasons, warnings: $warnings,
                                                as_of: $as_of, current: true})
        WITH p, v, old
        OPTIONAL MATCH (e:ToolCall {session: $session, seq: $evidence_seq})
        FOREACH (_ IN CASE WHEN e IS NULL THEN [] ELSE [1] END | CREATE (v)-[:BASED_ON]->(e))
        RETURN {product: p.name, status: v.status, reasons: v.reasons} AS answer, [p, v, old] AS touched
    """),
    "add_ingredient": ("write", """
        CREATE (i:Ingredient {key: $key, name: $ing_name, aliases: $aliases, critical: $critical, emb: $emb})
        RETURN {key: i.key, name: i.name} AS answer, [i] AS touched
    """),
    # Simulasi perubahan sertifikat (cabut / perpanjang)
    "update_certificate": ("write", """
        MATCH (c:Certificate {no: $cert})
        SET c.valid_until = $valid_until
        RETURN {cert: c.no, valid_until: c.valid_until} AS answer, [c] AS touched
    """),
}


# --------------------------------------------------------------------------- #
# 6. Tracer: satu statement = tool Cypher + ToolCall + edge TOUCHED (atomik)
# --------------------------------------------------------------------------- #
TRACE_TEMPLATE = """
CALL () {{ {body} }}
WITH collect(answer) AS answers, collect(touched) AS touched
MATCH (s:Session {{id: $tc_sid}})
SET s.n = coalesce(s.n, 0) + 1
CREATE (s)-[:HAS_CALL {{ts: $tc_ts}}]->(c:ToolCall {{session: $tc_sid, seq: s.n, name: $tc_name, ask: $tc_ask,
        agent: s.agent, status: $tc_status, rows: size(answers)}})
FOREACH (n IN reduce(ns = [], t IN touched | ns + [x IN t WHERE x IS NOT NULL]) |
         MERGE (c)-[:TOUCHED]->(n))
RETURN answers, c.seq AS seq
"""

FAIL_TEMPLATE = """
MATCH (s:Session {id: $tc_sid})
SET s.n = coalesce(s.n, 0) + 1
CREATE (s)-[:HAS_CALL {ts: $tc_ts}]->(c:ToolCall {session: $tc_sid, seq: s.n, name: $tc_name, ask: $tc_ask,
        agent: s.agent, status: 'rolled_back', rows: 0, error: $tc_error})
RETURN c.seq AS seq
"""


def hint_for(err: Exception) -> str:
    """Pesan error yang menjelaskan cara memperbaiki, untuk dibaca agen."""
    msg = str(err)
    if "ConstraintValidationFailed" in msg:
        return "Constraint dilanggar: pastikan properti kunci (mis. session+seq, no sertifikat, key bahan) lengkap dan unik."
    if "syntax" in msg.lower():
        return "Sintaks Cypher salah: periksa tanda kurung, nama label, dan parameter ($...) yang dipakai."
    if "by zero" in msg:
        return "Pembagian dengan nol: tambahkan guard CASE WHEN x = 0 THEN null ELSE ... END."
    if "Parameter" in msg or "parameter" in msg:
        return "Parameter hilang: kirim semua parameter yang dipakai query."
    return "Periksa nama tool dan parameter. Gunakan find_ingredient untuk mencari key bahan yang valid."


class Tracer:
    """Membungkus tool Cypher. Dipakai per-agen: satu koneksi + satu session."""

    def __init__(self, conn, session_id: str, agent: str):
        self.conn, self.sid, self.agent = conn, session_id, agent
        open_session(conn, session_id, agent)

    def call(self, name: str, ask: str, params: dict | None = None, limit: int = ROW_LIMIT) -> dict:
        if name not in TOOLS:
            return self._fail(name, ask, ValueError(f"Tool tidak dikenal: {name}"),
                              f"Tool yang tersedia: {', '.join(sorted(TOOLS))}")
        kind, body = TOOLS[name]
        status = "read" if kind == "read" else "committed"
        p = dict(params or {})
        p.update(tc_lim=limit + 1, tc_sid=self.sid, tc_ts=now_ms(), tc_name=name, tc_ask=ask, tc_status=status)
        p.setdefault("min_score", 0.0)
        cur = self.conn.cursor()
        try:
            self.conn.autocommit = False
            cur.execute(TRACE_TEMPLATE.format(body=body), p)
            row = cur.fetchone()
            self.conn.commit()
        except Exception as e:  # noqa: BLE001 - kita ingin semua error tercatat
            try:
                self.conn.rollback()
            finally:
                self.conn.autocommit = True
            return self._fail(name, ask, e, hint_for(e))
        finally:
            self.conn.autocommit = True
        rows = row["answers"]
        truncated = len(rows) > limit
        out = {"ok": True, "seq": row["seq"], "rows": rows[:limit], "truncated": truncated}
        if truncated:
            out["note"] = f"Hasil dipotong {limit} baris. Persempit filter atau naikkan limit."
        return out

    def _fail(self, name: str, ask: str, err: Exception, hint: str) -> dict:
        # catatan kegagalan ditulis terpisah (statement sendiri), tanpa edge TOUCHED
        text = f"{type(err).__name__}: {err}"
        cur = self.conn.cursor()
        row = cur.execute(FAIL_TEMPLATE, {"tc_sid": self.sid, "tc_ts": now_ms(), "tc_name": name,
                                          "tc_ask": ask, "tc_error": text}).fetchone()
        return {"ok": False, "seq": row["seq"] if row else None, "error": text, "hint": hint}


# --------------------------------------------------------------------------- #
# 7. Aturan verdict (deterministik; titik sambung untuk agen LLM)
# --------------------------------------------------------------------------- #
def decide(findings: list[dict], as_of: str) -> tuple[str, list[str], list[str]]:
    as_of_ms = to_ms(as_of)
    rank = {"halal": 0, "syubhat": 1, "haram": 2}
    status, reasons, warnings = "halal", [], []

    def bump(new: str, msg: str):
        nonlocal status
        if rank[new] > rank[status]:
            status = new
        reasons.append(msg)

    for f in findings:
        ing, origin = f["ingredient"], f["origin"]
        if origin == "babi":
            bump("haram", f"{ing}: asal babi")
            continue
        if origin == "serangga":
            bump("syubhat", f"{ing}: asal serangga, perlu kajian kehalalan")
        if f["critical"] and origin is None:
            bump("syubhat", f"{ing}: asal-usul bahan kritis tidak diketahui")
        if f["critical"] or origin in HEWANI:
            if f["supplier"] is None:
                bump("syubhat", f"{ing}: tidak ada pemasok tercatat")
            elif f["cert_until"] is None:
                bump("syubhat", f"{ing}: pemasok {f['supplier']} tidak punya sertifikat")
            elif f["cert_until"] < as_of_ms:
                bump("syubhat", f"{ing}: sertifikat {f['certs'][0]} ({f['supplier']}) kedaluwarsa")
            else:
                days = (f["cert_until"] - as_of_ms) // 86_400_000
                if days <= 30:
                    warnings.append(f"{ing}: sertifikat {f['certs'][0]} habis dalam {days} hari")
    return status, reasons, warnings


def judge_product(tracer: Tracer, product: str, as_of: str = DEFAULT_AS_OF) -> dict:
    ev = tracer.call("collect_findings", f"kumpulkan temuan {product}", {"product": product}, limit=100)
    if not ev["ok"]:
        return ev
    if not ev["rows"]:
        return {"ok": False, "error": f"Produk '{product}' tidak ditemukan atau tanpa bahan",
                "hint": "Periksa ejaan nama produk persis seperti di graf."}
    status, reasons, warnings = decide(ev["rows"], as_of)
    res = tracer.call("record_verdict", f"simpan verdict {product}",
                      {"product": product, "status": status, "reasons": reasons, "warnings": warnings,
                       "as_of": as_of, "session": tracer.sid, "evidence_seq": ev["seq"]})
    if res["ok"]:
        res["verdict"] = {"product": product, "status": status, "reasons": reasons, "warnings": warnings,
                          "evidence_seq": ev["seq"]}
    return res


# --------------------------------------------------------------------------- #
# 8. Query audit
# --------------------------------------------------------------------------- #
def audit_trail(conn, product: str) -> list[dict]:
    """Verdict -> ToolCall bukti -> node yang disentuh bukti itu."""
    cur = conn.cursor()
    cur.execute(
        """
        MATCH (p:Product {name: $p})-[:HAS_VERDICT]->(v:Verdict)
        OPTIONAL MATCH (v)-[:BASED_ON]->(e:ToolCall)
        OPTIONAL MATCH (e)-[:TOUCHED]->(t)
        RETURN v.status AS status, v.current AS current, v.as_of AS as_of, v.reasons AS reasons,
               e.agent AS agent, e.name AS evidence_call, e.seq AS seq, count(t) AS nodes_touched
        ORDER BY seq
        """, {"p": product})
    return cur.fetchall()


def failed_calls(conn) -> list[dict]:
    cur = conn.cursor()
    cur.execute("MATCH (c:ToolCall {status: 'rolled_back'}) "
                "RETURN c.session AS session, c.seq AS seq, c.name AS name, c.error AS error ORDER BY c.session, c.seq")
    return cur.fetchall()


def who_read_ingredient(conn, key: str) -> list[dict]:
    cur = conn.cursor()
    cur.execute(
        """
        MATCH (i:Ingredient {key: $k})<-[:TOUCHED]-(c:ToolCall)
        RETURN c.agent AS agent, c.name AS call, c.status AS status, c.seq AS seq ORDER BY seq
        """, {"k": key})
    return cur.fetchall()


# --------------------------------------------------------------------------- #
# 9. Demo + self-check
# --------------------------------------------------------------------------- #
def show(title: str, obj) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str) if not isinstance(obj, str) else obj)


def demo(db_path: str = DB_PATH) -> None:
    conn = relate.connect(db_path)
    setup(conn)
    parser = Tracer(conn, "s-parser", "ingredient-parser")
    auditor = Tracer(conn, "s-auditor", "supplier-auditor")
    judge = Tracer(conn, "s-judge", "verdict-agent")

    # 1) Vector search: label bebas -> bahan kanonik
    r = parser.call("find_ingredient", "label: 'mono- dan digliserida asam lemak'",
                    {"q": embed("mono- dan digliserida asam lemak"), "min_score": 0.2}, limit=3)
    show("1. find_ingredient (vector search)", r["rows"])
    assert r["rows"][0]["key"] == "e471", "pencocokan fuzzy harus menemukan E471"

    # 2) Verdict semua produk
    verdicts = {}
    for p in PRODUCTS:
        res = judge_product(judge, p)
        assert res["ok"], res
        verdicts[p] = res["verdict"]
    show("2. verdict awal", {p: (v["status"], v["reasons"], v["warnings"]) for p, v in verdicts.items()})
    expect = {"Wafer Cokelat X": "syubhat", "Permen Jeli Buah": "syubhat", "Biskuit Krim Vanila": "halal",
              "Es Krim Stroberi": "syubhat", "Keju Slice Olahan": "halal", "Mi Instan Soto": "halal",
              "Pia Kacang Impor": "haram"}
    assert {p: v["status"] for p, v in verdicts.items()} == expect

    # 3) Dampak sertifikat
    imp = auditor.call("impact_of_cert", "produk terdampak sertifikat SYN-HAL-0101", {"cert": "SYN-HAL-0101"})
    show("3. impact_of_cert SYN-HAL-0101 (kedaluwarsa)", imp["rows"])
    assert {r["product"] for r in imp["rows"]} == {"Permen Jeli Buah", "Es Krim Stroberi"}

    # 4) Error yang menjelaskan cara memperbaiki
    bad = auditor.call("impact_of_cert", "tanpa parameter cert", {})
    show("4. error agent-ready", {k: bad.get(k) for k in ("ok", "error", "hint")})
    assert not bad["ok"] and bad["hint"]
    unknown = auditor.call("hapus_semua", "tool salah")
    assert not unknown["ok"] and "Tool yang tersedia" in unknown["hint"]

    # 5) Row limit
    lim = auditor.call("impact_of_cert", "uji row limit", {"cert": "SYN-HAL-0103"}, limit=2)
    show("5. row limit", {"rows": len(lim["rows"]), "truncated": lim["truncated"], "note": lim.get("note")})
    assert lim["truncated"] and len(lim["rows"]) == 2

    # 6) Skenario: sertifikat BioEnzim dicabut -> Keju Slice berubah
    auditor.call("update_certificate", "simulasi pencabutan SYN-HAL-0106",
                 {"cert": "SYN-HAL-0106", "valid_until": to_ms("2026-11-30")})
    after = judge_product(judge, "Keju Slice Olahan")
    show("6. Keju Slice setelah SYN-HAL-0106 dicabut", after["verdict"])
    assert after["verdict"]["status"] == "syubhat"
    trail = audit_trail(conn, "Keju Slice Olahan")
    show("   jejak audit Keju Slice (verdict -> tool call bukti)", trail)
    assert len(trail) == 2 and sum(1 for t in trail if t["current"]) == 1

    # 7) Banyak agen, satu graf: tiap agen = satu Session pada koneksi penulis yang sama.
    #    Relate = satu penulis per file & thread-affine, jadi penulisan diserialkan; transaksi
    #    menjamin tiap tool call atomik. Tiga agen bergantian menulis verdict tanpa saling menimpa.
    agents = [judge, Tracer(conn, "s-judge2", "verdict-agent-2"), Tracer(conn, "s-judge3", "verdict-agent-3")]
    for rnd in range(2):
        for i, p in enumerate(PRODUCTS):
            assert judge_product(agents[(i + rnd) % 3], p)["ok"]
    cur = conn.cursor()
    cur.execute("MATCH (p:Product) OPTIONAL MATCH (p)-[:HAS_VERDICT]->(v:Verdict {current: true}) "
                "RETURN p.name AS p, count(v) AS n")
    assert all(r["n"] == 1 for r in cur.fetchall()), "tiap produk harus tepat 1 verdict current"
    cur.execute("MATCH (c:ToolCall) RETURN c.session AS s, c.seq AS seq, count(*) AS n")
    assert all(r["n"] == 1 for r in cur.fetchall()), "(session, seq) harus unik"
    show("7. multi-agen satu graf", "3 agen x 14 verdict: tepat 1 verdict current per produk, seq unik")

    # 7b) Atomisitas: write yang melanggar constraint tidak meninggalkan sisa, kegagalan tercatat
    before = cur.execute("MATCH (i:Ingredient) RETURN count(i) AS n").fetchone()["n"]
    dup = parser.call("add_ingredient", "tambah bahan duplikat",
                      {"key": "gelatin", "ing_name": "Gelatin ganda", "aliases": "", "critical": True,
                       "emb": embed("gelatin ganda")})
    after_n = cur.execute("MATCH (i:Ingredient) RETURN count(i) AS n").fetchone()["n"]
    show("7b. atomisitas", {"ok": dup["ok"], "hint": dup.get("hint"), "bahan_sebelum": before, "bahan_sesudah": after_n})
    assert not dup["ok"] and before == after_n and "Constraint" in dup["hint"]

    # 7c) Pembaca read_only pada file yang sama (mis. dashboard / WASM export)
    conn.flush()
    try:
        ro = relate.connect(db_path, read_only=True)
        n = ro.cursor().execute("MATCH (v:Verdict {current: true}) RETURN count(v) AS n").fetchone()["n"]
        show("7c. read_only reader", f"{n} verdict current terbaca")
        ro.close()
    except Exception as e:  # noqa: BLE001
        show("7c. read_only reader", f"tidak bisa saat penulis terbuka: {e}")

    # 8) Audit: siapa saja yang menyentuh gelatin, dan kegagalan yang tercatat
    show("8. who_read_ingredient('gelatin')", who_read_ingredient(conn, "gelatin")[:6])
    show("   failed_calls", failed_calls(conn))
    final = audit_trail(conn, "Permen Jeli Buah")
    assert any(t["current"] and t["status"] == "syubhat" for t in final), "status di graf harus = hasil decide()"
    print("\nSEMUA SELF-CHECK LULUS")
    conn.close()


def export_web(path: str = "web/data.json") -> None:
    """Ekspor sumber tunggal (seed, tool Cypher, template tracer) untuk UI WASM."""
    import os
    tmpl = lambda t: t.replace("{body}", "%BODY%").replace("{{", "{").replace("}}", "}")  # noqa: E731
    data = {
        "as_of_default": DEFAULT_AS_OF,
        "dim": DIM,
        "hewani": sorted(HEWANI),
        "seed": [{"q": " ".join(q.split()), "p": p} for q, p in seed_statements()],
        "tools": {n: {"kind": k, "body": " ".join(b.split())} for n, (k, b) in TOOLS.items()},
        "trace_template": " ".join(tmpl(TRACE_TEMPLATE).split()),
        "fail_template": " ".join(tmpl(FAIL_TEMPLATE).split()),
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Ditulis {path} ({os.path.getsize(path) // 1024} KB)")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "demo"
    if cmd == "demo":
        return demo()
    if cmd == "export":
        return export_web(argv[2] if len(argv) > 2 else "web/data.json")
    conn = relate.connect(DB_PATH)
    if cmd == "setup":
        setup(conn)
        print(f"Graf dibuat di {DB_PATH}")
        return
    t = Tracer(conn, f"cli-{now_ms()}", "cli")
    arg = argv[2] if len(argv) > 2 else ""
    if cmd == "judge":
        out = judge_product(t, arg)
    elif cmd == "impact":
        out = t.call("impact_of_cert", f"cli impact {arg}", {"cert": arg})
    elif cmd == "find":
        out = t.call("find_ingredient", f"cli find {arg}", {"q": embed(arg), "min_score": 0.2}, limit=5)
    elif cmd == "audit":
        out = audit_trail(conn, arg)
    else:
        sys.exit(__doc__)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main(sys.argv)
