"""Load data/seed.cypher into a fresh Relate store: python tools/load_cypher.py [store_path]"""
import re, sys, shutil, relate
path = sys.argv[1] if len(sys.argv) > 1 else "data/seed-graph"
shutil.rmtree(path, ignore_errors=True)
conn = relate.connect(path)
cur = conn.cursor()
text = "\n".join(l for l in open("data/seed.cypher").read().splitlines() if not l.lstrip().startswith("//"))
n = 0
for stmt in re.split(r";\s*(?://[^\n]*)?\n", text + "\n"):
    if stmt.strip():
        cur.execute(stmt); n += 1
cur.execute("MATCH (p:Product) RETURN count(p) AS products")
print(n, "statements;", cur.fetchall())
