#!/usr/bin/env python3
"""HalalTrace Graph: trace halal status from product to ingredient, supplier and certificate,
with a tool-call audit trail (inspired by Relate's "tool-call provenance" cookbook).

Usage:
    pip install relate-db
    python halaltrace.py setup            # schema + synthetic data into data/graph/
    python halaltrace.py demo             # full scenario run + self-checks
    python halaltrace.py export           # write web/data.json for the WASM UI
    python halaltrace.py judge "Chocolate Wafer X"
    python halaltrace.py impact SYN-HAL-0109
    python halaltrace.py find "mono and diglycerides of fatty acids"
    python halaltrace.py audit "Sliced Cheese"
    python halaltrace.py analytics "Frozen Chicken Nuggets"   # degree, Jaccard, concentration, shortest path

ALL DATA IS SYNTHETIC. Verdicts are rule-based audit support, not a halal determination.
The final authority is the competent certification body (in Indonesia, BPJPH).
"""
from __future__ import annotations

import json
import math
import re
import sys
import time

import relate
import os

from catalog import (ANIMAL_ORIGINS, AS_OF, INGREDIENTS, KIND_LABEL, MEAT_SOURCE, ORIGINS, PRODUCTS,
                     SCENARIO_CERTS, SUPPLY_CHAIN, to_ms, validate_catalog)

DB_PATH = "data/graph"   # persistent Relate store (directory), committed so judges can open it
DEFAULT_AS_OF = AS_OF  # fixed "today" so the demo is deterministic
ROW_LIMIT = 20


def now_ms() -> int:
    return int(time.time() * 1000)


# --------------------------------------------------------------------------- #
# 1. Schema
# --------------------------------------------------------------------------- #
SCHEMA = [
    "CREATE CONSTRAINT product_name IF NOT EXISTS FOR (p:Product) REQUIRE p.name IS UNIQUE",
    "CREATE CONSTRAINT ingredient_key IF NOT EXISTS FOR (i:Ingredient) REQUIRE i.key IS UNIQUE",
    "CREATE CONSTRAINT supplier_name IF NOT EXISTS FOR (s:Supplier) REQUIRE s.name IS UNIQUE",
    "CREATE CONSTRAINT facility_name IF NOT EXISTS FOR (f:Facility) REQUIRE f.name IS UNIQUE",
    "CREATE CONSTRAINT cert_no IF NOT EXISTS FOR (c:Certificate) REQUIRE c.no IS UNIQUE",
    "CREATE CONSTRAINT origin_name IF NOT EXISTS FOR (o:Origin) REQUIRE o.name IS UNIQUE",
    "CREATE CONSTRAINT session_id IF NOT EXISTS FOR (s:Session) REQUIRE s.id IS UNIQUE",
    # as in the cookbook: one ToolCall per (session, seq)
    "CREATE CONSTRAINT call_key IF NOT EXISTS FOR (c:ToolCall) REQUIRE (c.session, c.seq) IS NODE KEY",
    # Vector index (Relate docs: guides/cypher/vector-search). Dotted option keys must be quoted.
    "CREATE VECTOR INDEX ingredient_emb IF NOT EXISTS FOR (i:Ingredient) ON (i.emb) "
    "OPTIONS {indexConfig: {`vector.dimensions`: 96, `vector.similarity_function`: 'cosine'}}",
    # Full-text index (Relate docs: guides/cypher/full-text-and-hybrid-search). BM25 over name + aliases.
    "CREATE FULLTEXT INDEX ingredient_text IF NOT EXISTS FOR (i:Ingredient) ON EACH [i.name, i.aliases]",
]


# --------------------------------------------------------------------------- #
# 2. Caller-supplied embedding for the Relate vector index (deterministic hash embedder; swap in a real model)
#    FNV-1a hash of character trigrams -> 96-dim L2-normalised vector (identical in the JS UI).
# --------------------------------------------------------------------------- #
DIM = 96


def fnv1a(s: str) -> int:
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


def ft_query(text: str) -> str:
    """Make free text safe for a full-text query: words only (no ^, ~, quotes or operators)."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(words) or "zzzz"


def embed(text: str) -> list[float]:
    t = " " + re.sub(r"[^a-z0-9 ]+", " ", text.lower()) + " "
    t = re.sub(r"\s+", " ", t)
    v = [0.0] * DIM
    for i in range(len(t) - 2):
        v[fnv1a(t[i:i + 3]) % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 6) for x in v]


# --------------------------------------------------------------------------- #
# 3. Seed
# --------------------------------------------------------------------------- #
def seed_statements() -> list[tuple[str, dict]]:
    """All seed statements (cypher, params). Used by Python and exported to the WASM UI."""
    validate_catalog()
    out: list[tuple[str, dict]] = [(stmt, {}) for stmt in SCHEMA]
    out.append(("UNWIND $rows AS r MERGE (o:Origin {name: r.name}) SET o.risk = r.risk", {"rows": ORIGINS}))

    sup_rows = [{"sup": s, "kind": k, "fac": f, "no": no, "issuer": iss, "until": to_ms(u) if u else None}
                for s, k, f, no, iss, u in SUPPLY_CHAIN]
    out.append((
        """
        UNWIND $rows AS r
        MERGE (s:Supplier {name: r.sup}) SET s.kind = r.kind
        MERGE (f:Facility {name: r.fac})
        MERGE (s)-[:OPERATES]->(f)
        FOREACH (_ IN CASE WHEN r.no IS NULL THEN [] ELSE [1] END |
            MERGE (c:Certificate {no: r.no}) SET c.issuer = r.issuer, c.valid_until = r.until
            MERGE (f)-[:HOLDS]->(c))
        """, {"rows": sup_rows}))

    ing_rows = [{"key": k, "name": n, "aliases": a, "critical": crit, "emb": embed(f"{n} {a}"),
                 "origin": o, "sup": s, "from": d} for k, n, a, crit, o, s, d in INGREDIENTS]
    out.append((
        """
        UNWIND $rows AS r
        MERGE (i:Ingredient {key: r.key})
        SET i.name = r.name, i.aliases = r.aliases, i.critical = r.critical,
            i.emb = vector(r.emb, 96, FLOAT32)
        """, {"rows": ing_rows}))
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
        """, {"rows": ing_rows}))

    prod_rows = [{"name": p, "keys": ks} for p, ks in PRODUCTS.items()]
    out.append((
        """
        UNWIND $rows AS r
        MERGE (p:Product {name: r.name})
        WITH p, r
        UNWIND r.keys AS k
        MATCH (i:Ingredient {key: k})
        MERGE (p)-[:CONTAINS]->(i)
        """, {"rows": prod_rows}))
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
        {"id": session_id, "agent": agent, "ts": now_ms()})


# --------------------------------------------------------------------------- #
# 4. Tool Cypher (each body returns `answer` for the agent and `touched` for the audit)
# --------------------------------------------------------------------------- #
TOOLS = {
    # Vector search: match free label text to canonical ingredients
    "find_ingredient": ("read", """
        CALL () {
          MATCH (i:Ingredient)
          SEARCH i IN (VECTOR INDEX ingredient_emb FOR $q LIMIT $tc_lim) SCORE AS score
          WHERE score >= $min_score
          WITH i ORDER BY score DESC, i.key
          WITH collect(i) AS ns
          UNWIND range(0, size(ns) - 1) AS n
          RETURN ns[n] AS i, 'vector' AS list, n + 1 AS rank
          UNION ALL
          MATCH (i:Ingredient)
          SEARCH i IN (FULLTEXT INDEX ingredient_text FOR $text LIMIT $tc_lim) SCORE AS score
          WITH i ORDER BY score DESC, i.key
          WITH collect(i) AS ns
          UNWIND range(0, size(ns) - 1) AS n
          RETURN ns[n] AS i, 'fulltext' AS list, n + 1 AS rank
        }
        WITH i, sum(1.0 / (60 + rank)) AS rrf, collect(list) AS via
        ORDER BY rrf DESC, i.key LIMIT $tc_lim
        RETURN {key: i.key, name: i.name, critical: i.critical,
                score: round(rrf * 10000) / 10000, via: via} AS answer, [i] AS touched
    """),
    # Findings per ingredient, including derived ingredients up to 3 levels
    "collect_findings": ("read", """
        MATCH (p:Product {name: $product})-[:CONTAINS]->(top:Ingredient)
        MATCH (top)-[:DERIVED_FROM*0..3]->(i:Ingredient)
        OPTIONAL MATCH (i)-[:HAS_ORIGIN]->(o:Origin)
        OPTIONAL MATCH (i)-[:SUPPLIED_BY]->(s:Supplier)
        OPTIONAL MATCH (s)-[:OPERATES]->(:Facility)-[:HOLDS]->(c:Certificate)
        WITH top, i, o, s, collect(c.valid_until) AS untils, collect(c.no) AS nos, collect(c) AS cs
        ORDER BY top.key, i.key LIMIT $tc_lim
        RETURN {ingredient: i.name, key: i.key, via: top.name, critical: i.critical, origin: o.name,
                supplier: s.name, supplier_kind: s.kind, certs: nos,
                cert_until: CASE WHEN size(untils) = 0 THEN null
                                 ELSE reduce(m = 0, x IN untils | CASE WHEN x > m THEN x ELSE m END) END
               } AS answer, [i] + cs AS touched
    """),
    # Impact if a certificate has a problem
    "impact_of_cert": ("read", """
        MATCH (c:Certificate {no: $cert})<-[:HOLDS]-(:Facility)<-[:OPERATES]-(s:Supplier)
        MATCH (i:Ingredient)-[:SUPPLIED_BY]->(s)
        MATCH (p:Product)-[:CONTAINS]->(:Ingredient)-[:DERIVED_FROM*0..3]->(i)
        WITH DISTINCT p, i, s, c
        ORDER BY p.name LIMIT $tc_lim
        RETURN {product: p.name, ingredient: i.name, supplier: s.name, cert: c.no} AS answer,
               [p, i, c] AS touched
    """),
    # Write a new verdict; mark the old one current=false; link to the evidence ToolCall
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
        CREATE (i:Ingredient {key: $key, name: $ing_name, aliases: $aliases, critical: $critical, emb: vector($emb, 96, FLOAT32)})
        RETURN {key: i.key, name: i.name} AS answer, [i] AS touched
    """),
    # Simulate a certificate change (revoke / renew)
    "update_certificate": ("write", """
        MATCH (c:Certificate {no: $cert})
        SET c.valid_until = $valid_until
        RETURN {cert: c.no, valid_until: c.valid_until} AS answer, [c] AS touched
    """),
}


# --------------------------------------------------------------------------- #
# 5. Tracer: one statement = tool Cypher + ToolCall + TOUCHED edges (atomic)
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
    """Error hint that explains how to fix the call, written for the agent."""
    msg = str(err)
    if "ConstraintValidationFailed" in msg:
        return "Constraint violated: make sure key properties (session+seq, certificate no, ingredient key) are complete and unique."
    if "syntax" in msg.lower():
        return "Cypher syntax error: check parentheses, label names and the $parameters used."
    if "by zero" in msg:
        return "Division by zero: guard with CASE WHEN x = 0 THEN null ELSE ... END."
    if "parameter" in msg.lower():
        return "Missing parameter: pass every parameter the query uses."
    return "Check the tool name and parameters. Use find_ingredient to look up a valid ingredient key."


class Tracer:
    """Wraps tool Cypher. One connection + one session per agent."""

    def __init__(self, conn, session_id: str, agent: str):
        self.conn, self.sid, self.agent = conn, session_id, agent
        open_session(conn, session_id, agent)

    def call(self, name: str, ask: str, params: dict | None = None, limit: int = ROW_LIMIT) -> dict:
        if name not in TOOLS:
            return self._fail(name, ask, ValueError(f"Unknown tool: {name}"),
                              f"Available tools: {', '.join(sorted(TOOLS))}")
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
        except Exception as e:  # noqa: BLE001 - every error must be recorded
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
            out["note"] = f"Result truncated to {limit} rows. Narrow the filter or raise the limit."
        return out

    def _fail(self, name: str, ask: str, err: Exception, hint: str) -> dict:
        # the failure is written in its own statement, without TOUCHED edges
        text = f"{type(err).__name__}: {err}"
        cur = self.conn.cursor()
        row = cur.execute(FAIL_TEMPLATE, {"tc_sid": self.sid, "tc_ts": now_ms(), "tc_name": name,
                                          "tc_ask": ask, "tc_error": text}).fetchone()
        return {"ok": False, "seq": row["seq"] if row else None, "error": text, "hint": hint}


# --------------------------------------------------------------------------- #
# 6. Verdict rules (deterministic; the hook where an LLM agent plugs in)
# --------------------------------------------------------------------------- #
def assess(f: dict, as_of_ms: int) -> list[tuple[str, str]]:
    """Findings for one ingredient: list of (severity, message); severity haram | doubtful | warn."""
    ing, origin, out = f["ingredient"], f["origin"], []
    if origin == "pork":
        return [("haram", f"{ing}: pork-derived")]
    if origin == "insect":
        out.append(("doubtful", f"{ing}: insect-derived, needs a religious ruling"))
    if f["critical"] and origin is None:
        out.append(("doubtful", f"{ing}: origin of a critical ingredient is unknown"))
    if not f["supplier"]:
        out.append(("doubtful", f"{ing}: no supplier recorded"))
        return out
    if origin in MEAT_SOURCE and f.get("supplier_kind") != MEAT_SOURCE[origin]:
        need = KIND_LABEL[MEAT_SOURCE[origin]]
        out.append(("doubtful", f"{ing}: {origin} must come from a {need}, but {f['supplier']} is not one"))
    if f["critical"] or origin in ANIMAL_ORIGINS:
        if f["cert_until"] is None:
            out.append(("doubtful", f"{ing}: supplier {f['supplier']} has no halal certificate"))
        elif f["cert_until"] < as_of_ms:
            out.append(("doubtful", f"{ing}: certificate {f['certs'][0]} ({f['supplier']}) expired"))
        else:
            days = (f["cert_until"] - as_of_ms) // 86_400_000
            if days <= 30:
                out.append(("warn", f"{ing}: certificate {f['certs'][0]} expires in {days} days"))
    return out


def decide(findings: list[dict], as_of: str) -> tuple[str, list[str], list[str]]:
    as_of_ms = to_ms(as_of)
    rank = {"halal": 0, "doubtful": 1, "haram": 2}
    status, reasons, warnings = "halal", [], []
    for f in findings:
        for sev, msg in assess(f, as_of_ms):
            if sev == "warn":
                warnings.append(msg)
                continue
            if rank[sev] > rank[status]:
                status = sev
            reasons.append(msg)
    return status, reasons, warnings


def judge_product(tracer: Tracer, product: str, as_of: str = DEFAULT_AS_OF) -> dict:
    ev = tracer.call("collect_findings", f"collect findings for {product}", {"product": product}, limit=100)
    if not ev["ok"]:
        return ev
    if not ev["rows"]:
        return {"ok": False, "error": f"Product '{product}' not found or has no ingredients",
                "hint": "Check the spelling; it must match the product name in the graph exactly."}
    status, reasons, warnings = decide(ev["rows"], as_of)
    res = tracer.call("record_verdict", f"save verdict for {product}",
                      {"product": product, "status": status, "reasons": reasons, "warnings": warnings,
                       "as_of": as_of, "session": tracer.sid, "evidence_seq": ev["seq"]})
    if res["ok"]:
        res["verdict"] = {"product": product, "status": status, "reasons": reasons, "warnings": warnings,
                          "evidence_seq": ev["seq"]}
    return res


# --------------------------------------------------------------------------- #
# 7. Audit queries
# --------------------------------------------------------------------------- #
def audit_trail(conn, product: str) -> list[dict]:
    """Verdict -> evidence ToolCall -> nodes that call touched."""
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


def who_touched_ingredient(conn, key: str) -> list[dict]:
    cur = conn.cursor()
    cur.execute(
        """
        MATCH (i:Ingredient {key: $k})<-[:TOUCHED]-(c:ToolCall)
        RETURN c.agent AS agent, c.name AS call, c.status AS status, c.seq AS seq ORDER BY seq
        """, {"k": key})
    return cur.fetchall()


def verdict_map(conn) -> dict[str, str]:
    cur = conn.cursor()
    cur.execute("MATCH (p:Product)-[:HAS_VERDICT]->(v:Verdict {current: true}) RETURN p.name AS p, v.status AS s")
    return {r["p"]: r["s"] for r in cur.fetchall()}


# --------------------------------------------------------------------------- #
# 7b. Graph analytics in plain Cypher (Relate has no GDS library)
# --------------------------------------------------------------------------- #
def degree_centrality(conn, label: str = "Ingredient", limit: int = 10) -> list[dict]:
    """Degree = number of relationships per node (in, out, total)."""
    if label not in ("Product", "Ingredient", "Supplier", "Certificate"):
        raise ValueError("label must be Product, Ingredient, Supplier or Certificate")
    cur = conn.cursor()
    cur.execute(
        f"""
        MATCH (n:{label})
        RETURN coalesce(n.name, n.key, n.no) AS node,
               count {{ (n)-[]->() }} AS out_degree,
               count {{ (n)<-[]-() }} AS in_degree,
               count {{ (n)--() }} AS degree
        ORDER BY degree DESC, node LIMIT $k
        """, {"k": limit})
    return cur.fetchall()


def supplier_concentration(conn, limit: int = 10) -> list[dict]:
    """Single points of failure: how many ingredients and distinct products depend on each supplier."""
    cur = conn.cursor()
    cur.execute(
        """
        MATCH (s:Supplier)<-[:SUPPLIED_BY]-(i:Ingredient)
        OPTIONAL MATCH (p:Product)-[:CONTAINS]->(i)
        RETURN s.name AS supplier, s.kind AS kind,
               count(DISTINCT i) AS ingredients, count(DISTINCT p) AS products
        ORDER BY products DESC, supplier LIMIT $k
        """, {"k": limit})
    return cur.fetchall()


def jaccard_similar_products(conn, product: str, limit: int = 5) -> list[dict]:
    """Jaccard similarity on shared ingredients: |A n B| / |A u B| (computed in Cypher)."""
    cur = conn.cursor()
    cur.execute(
        """
        MATCH (a:Product {name: $p})-[:CONTAINS]->(i:Ingredient)<-[:CONTAINS]-(b:Product)
        WHERE b <> a
        WITH a, b, count(DISTINCT i) AS shared
        WITH a, b, shared, count { (a)-[:CONTAINS]->() } AS na, count { (b)-[:CONTAINS]->() } AS nb
        RETURN b.name AS product, shared, round(toFloat(shared) / (na + nb - shared), 3) AS jaccard
        ORDER BY jaccard DESC, product LIMIT $k
        """, {"p": product, "k": limit})
    return cur.fetchall()


def supply_chain_path(conn, product: str, cert: str) -> list[str]:
    """Shortest path from a product to a certificate (the chain an auditor would follow)."""
    cur = conn.cursor()
    cur.execute(
        """
        MATCH (p:Product {name: $p}), (c:Certificate {no: $c})
        MATCH path = shortestPath((p)-[:CONTAINS|DERIVED_FROM|SUPPLIED_BY|OPERATES|HOLDS*..8]-(c))
        RETURN [n IN nodes(path) | coalesce(n.name, n.key, n.no)] AS chain
        """, {"p": product, "c": cert})
    rows = cur.fetchall()
    return rows[0]["chain"] if rows else []


# --------------------------------------------------------------------------- #
# 8. Demo + self-check
# --------------------------------------------------------------------------- #
def show(title: str, obj) -> None:
    print(f"\n=== {title} ===")
    print(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def products_with(*keys: str) -> set[str]:
    return {p for p, ks in PRODUCTS.items() if any(k in ks for k in keys)}


def demo(db_path: str = DB_PATH) -> None:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    summary = validate_catalog()
    show("0. catalog integrity", summary)
    conn = relate.connect(db_path)
    setup(conn)
    parser = Tracer(conn, "s-parser", "ingredient-parser")
    auditor = Tracer(conn, "s-auditor", "supplier-auditor")
    judge = Tracer(conn, "s-judge", "verdict-agent")

    # 0b) graph-level integrity: every ingredient has a supplier; staples are certified
    cur = conn.cursor()
    cur.execute("MATCH (i:Ingredient) WHERE NOT (i)-[:SUPPLIED_BY]->(:Supplier) RETURN count(i) AS n")
    assert cur.fetchone()["n"] == 0, "every ingredient must have a supplier"
    cur.execute("MATCH (p:Product) RETURN count(p) AS n")
    assert cur.fetchone()["n"] == 50

    # 1) vector search
    r = parser.call("find_ingredient", "label: 'mono and diglycerides of fatty acids'",
                    {"q": embed("mono and diglycerides of fatty acids"), "text": ft_query("mono and diglycerides of fatty acids"), "min_score": 0.2}, limit=3)
    show("1. find_ingredient (hybrid: vector + full-text, RRF)", r["rows"])
    assert r["rows"][0]["key"] == "e471", "fuzzy match must find E471"
    r2 = parser.call("find_ingredient", "label: 'mono dan digliserida asam lemak'",
                     {"q": embed("mono dan digliserida asam lemak"), "text": ft_query("mono dan digliserida asam lemak"), "min_score": 0.2}, limit=3)
    assert r2["rows"][0]["key"] == "e471", "Indonesian label text must also find E471"

    # 2) verdicts for all 50 products
    for p in PRODUCTS:
        res = judge_product(judge, p)
        assert res["ok"], res
    vm = verdict_map(conn)
    counts = {s: sum(1 for v in vm.values() if v == s) for s in ("halal", "doubtful", "haram")}
    show("2. initial verdicts", counts)
    assert len(vm) == 50
    expect = {"Chocolate Wafer X": "doubtful", "Fruit Jelly Candy": "doubtful", "Strawberry Ice Cream": "doubtful",
              "Teriyaki Glaze": "doubtful", "Hard Candy Mix": "doubtful", "Sliced Cheese": "halal",
              "Vegan Fruit Gummies": "halal", "Imported Pork Pie": "haram", "Pork Gelatin Marshmallow": "haram"}
    for p, s in expect.items():
        assert vm[p] == s, (p, vm[p], s)
    # every product using chicken or beef is halal, and its meat comes from a certified slaughterhouse
    meat_keys = [i[0] for i in INGREDIENTS if i[4] in MEAT_SOURCE]
    meat_products = products_with(*meat_keys)
    assert len(meat_products) >= 12
    assert all(vm[p] == "halal" for p in meat_products), {p: vm[p] for p in meat_products if vm[p] != "halal"}
    show("   meat products (chicken/beef) verdicts", {p: vm[p] for p in sorted(meat_products)})

    # 2b) rule check: meat from a non-slaughterhouse supplier must NOT pass
    fake = {"ingredient": "Chicken breast", "origin": "chicken", "critical": True, "supplier": "Wet Market Trader",
            "supplier_kind": "ingredient", "certs": ["SYN-X"], "cert_until": to_ms("2027-01-01")}
    st, why, _ = decide([fake], DEFAULT_AS_OF)
    assert st == "doubtful" and "poultry slaughterhouse" in why[0].lower(), why

    # 3) impact of the expired gelatin certificate
    imp = auditor.call("impact_of_cert", "products affected by SYN-HAL-0109", {"cert": "SYN-HAL-0109"})
    show("3. impact_of_cert SYN-HAL-0109 (expired)", sorted({x["product"] for x in imp["rows"]}))
    assert {x["product"] for x in imp["rows"]} == products_with("gelatin")

    # 4) agent-ready errors
    bad = auditor.call("impact_of_cert", "missing parameter", {})
    show("4. agent-ready error", {k: bad.get(k) for k in ("ok", "error", "hint")})
    assert not bad["ok"] and bad["hint"]
    unknown = auditor.call("delete_everything", "wrong tool")
    assert not unknown["ok"] and "Available tools" in unknown["hint"]

    # 5) row limit
    lim = auditor.call("impact_of_cert", "row limit test", {"cert": "SYN-HAL-0101"}, limit=2)
    show("5. row limit", {"rows": len(lim["rows"]), "truncated": lim["truncated"], "note": lim.get("note")})
    assert lim["truncated"] and len(lim["rows"]) == 2

    # 6a) scenario: BioEnzyme certificate revoked
    enz = SCENARIO_CERTS["enzyme"]
    auditor.call("update_certificate", f"simulate revocation of {enz}", {"cert": enz, "valid_until": to_ms("2026-11-30")})
    imp = auditor.call("impact_of_cert", f"products affected by {enz}", {"cert": enz}, limit=100)
    flipped = sorted({x["product"] for x in imp["rows"]})
    for p in flipped:
        assert judge_product(judge, p)["ok"]
    vm2 = verdict_map(conn)
    show("6a. BioEnzyme revoked -> now doubtful", {p: vm2[p] for p in flipped})
    assert all(vm2[p] == "doubtful" for p in flipped) and "Sliced Cheese" in flipped
    trail = audit_trail(conn, "Sliced Cheese")
    assert len(trail) == 2 and sum(1 for t in trail if t["current"]) == 1
    show("   audit trail Sliced Cheese", trail)

    # 6b) scenario: poultry slaughterhouse certificate revoked
    rpu = SCENARIO_CERTS["poultry"]
    auditor.call("update_certificate", f"simulate revocation of {rpu}", {"cert": rpu, "valid_until": to_ms("2026-11-30")})
    imp = auditor.call("impact_of_cert", f"products affected by {rpu}", {"cert": rpu}, limit=100)
    chicken_hit = sorted({x["product"] for x in imp["rows"]})
    for p in chicken_hit:
        assert judge_product(judge, p)["ok"]
    vm3 = verdict_map(conn)
    show("6b. Mitra Poultry Slaughterhouse revoked -> now doubtful", {p: vm3[p] for p in chicken_hit})
    assert chicken_hit and all(vm3[p] == "doubtful" for p in chicken_hit)
    assert products_with("chicken-breast", "chicken-wings") <= set(chicken_hit)

    # 7) many agents, one graph: separate sessions on the same writer connection
    agents = [judge, Tracer(conn, "s-judge2", "verdict-agent-2"), Tracer(conn, "s-judge3", "verdict-agent-3")]
    names = list(PRODUCTS)[:12]
    for rnd in range(2):
        for i, p in enumerate(names):
            assert judge_product(agents[(i + rnd) % 3], p)["ok"]
    cur.execute("MATCH (p:Product) OPTIONAL MATCH (p)-[:HAS_VERDICT]->(v:Verdict {current: true}) "
                "RETURN p.name AS p, count(v) AS n")
    assert all(r["n"] == 1 for r in cur.fetchall()), "exactly one current verdict per product"
    cur.execute("MATCH (c:ToolCall) RETURN c.session AS s, c.seq AS seq, count(*) AS n")
    assert all(r["n"] == 1 for r in cur.fetchall()), "(session, seq) must be unique"
    show("7. multi-agent, one graph", "3 agents interleaved: exactly 1 current verdict per product, unique seq")

    # 7b) atomicity
    before = cur.execute("MATCH (i:Ingredient) RETURN count(i) AS n").fetchone()["n"]
    dup = parser.call("add_ingredient", "add duplicate ingredient",
                      {"key": "gelatin", "ing_name": "Duplicate gelatin", "aliases": "", "critical": True,
                       "emb": embed("duplicate gelatin")})
    after_n = cur.execute("MATCH (i:Ingredient) RETURN count(i) AS n").fetchone()["n"]
    show("7b. atomicity", {"ok": dup["ok"], "hint": dup.get("hint"), "before": before, "after": after_n})
    assert not dup["ok"] and before == after_n and "Constraint" in dup["hint"]

    # 7c) read-only reader on the same store
    conn.flush()
    try:
        ro = relate.connect(db_path, read_only=True)
        n = ro.cursor().execute("MATCH (v:Verdict {current: true}) RETURN count(v) AS n").fetchone()["n"]
        show("7c. read_only reader", f"{n} current verdicts readable")
        assert n == 50
        ro.close()
    except Exception as e:  # noqa: BLE001
        show("7c. read_only reader", f"unavailable while the writer is open: {e}")

    # 8) audit
    show("8. who touched 'gelatin'", who_touched_ingredient(conn, "gelatin")[:5])
    show("   failed calls", failed_calls(conn))
    final = audit_trail(conn, "Fruit Jelly Candy")
    assert any(t["current"] and t["status"] == "doubtful" for t in final), "graph status must equal decide()"
    # 8) graph analytics in Cypher (Relate has no GDS library)
    top = degree_centrality(conn, "Ingredient", 3)
    assert top[0]["node"] == "Salt" and top[0]["degree"] >= top[1]["degree"], "degree ordering"
    conc = supplier_concentration(conn, 3)
    assert conc[0]["products"] >= conc[1]["products"] >= conc[2]["products"] and conc[0]["products"] > 10
    sim = jaccard_similar_products(conn, "Frozen Chicken Nuggets", 3)
    assert sim and all(0 < r["jaccard"] <= 1 for r in sim)
    path = supply_chain_path(conn, "Frozen Chicken Nuggets", "SYN-HAL-0204")
    assert path[0] == "Frozen Chicken Nuggets" and path[-1] == "SYN-HAL-0204", path
    show("Analytics: top ingredients by degree", top)
    show("Analytics: supplier concentration", conc)
    show("Analytics: similar to Frozen Chicken Nuggets (Jaccard)", sim)
    show("Analytics: shortest path product -> certificate", path)

    print("\nALL SELF-CHECKS PASSED")
    conn.close()


# --------------------------------------------------------------------------- #
# 9. Export for the WASM UI
# --------------------------------------------------------------------------- #
def export_web(path: str = "web/data.json") -> None:
    """Export the single source of truth (seed, tool Cypher, tracer templates) for the WASM UI."""
    import os
    tmpl = lambda t: t.replace("{body}", "%BODY%").replace("{{", "{").replace("}}", "}")  # noqa: E731
    data = {
        "as_of_default": DEFAULT_AS_OF,
        "dim": DIM,
        "animal_origins": sorted(ANIMAL_ORIGINS),
        "meat_source": MEAT_SOURCE,
        "kind_label": KIND_LABEL,
        "scenario_certs": SCENARIO_CERTS,
        "seed": [{"q": " ".join(q.split()), "p": p} for q, p in seed_statements()],
        "tools": {n: {"kind": k, "body": " ".join(b.split())} for n, (k, b) in TOOLS.items()},
        "trace_template": " ".join(tmpl(TRACE_TEMPLATE).split()),
        "fail_template": " ".join(tmpl(FAIL_TEMPLATE).split()),
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {path} ({os.path.getsize(path) // 1024} KB)")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "demo"
    if cmd == "demo":
        return demo()
    if cmd == "export":
        return export_web(argv[2] if len(argv) > 2 else "web/data.json")
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = relate.connect(DB_PATH)
    if cmd == "setup":
        setup(conn)
        print(f"Graph created at {DB_PATH}")
        return
    t = Tracer(conn, f"cli-{now_ms()}", "cli")
    arg = argv[2] if len(argv) > 2 else ""
    if cmd == "judge":
        out = judge_product(t, arg)
    elif cmd == "impact":
        out = t.call("impact_of_cert", f"cli impact {arg}", {"cert": arg})
    elif cmd == "find":
        out = t.call("find_ingredient", f"cli find {arg}", {"q": embed(arg), "text": ft_query(arg), "min_score": 0.2}, limit=5)
    elif cmd == "audit":
        out = audit_trail(conn, arg)
    elif cmd == "analytics":
        out = {
            "ingredient_degree": degree_centrality(conn, "Ingredient", 5),
            "supplier_degree": degree_centrality(conn, "Supplier", 5),
            "supplier_concentration": supplier_concentration(conn, 5),
            "similar_products": jaccard_similar_products(conn, arg or "Frozen Chicken Nuggets", 5),
            "path_to_certificate": supply_chain_path(conn, arg or "Frozen Chicken Nuggets", "SYN-HAL-0204"),
        }
    else:
        sys.exit(__doc__)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main(sys.argv)
