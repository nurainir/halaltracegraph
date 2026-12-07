"""Load data/seed.cypher (and data/verdicts.cypher) into a fresh Relate store.
Usage: python tools/load_cypher.py [store_path] [--seed-only]"""
import re, sys, shutil, os, relate
args = [a for a in sys.argv[1:] if not a.startswith("--")]
path = args[0] if args else "data/seed-graph"
files = ["data/seed.cypher"] + ([] if "--seed-only" in sys.argv or not os.path.exists("data/verdicts.cypher") else ["data/verdicts.cypher"])
shutil.rmtree(path, ignore_errors=True)
cur = relate.connect(path).cursor()
n = 0
for f in files:
    text = "\n".join(l for l in open(f).read().splitlines() if not l.lstrip().startswith("//"))
    for stmt in re.split(r";\s*(?://[^\n]*)?\n", text + "\n"):
        if stmt.strip():
            cur.execute(stmt); n += 1
cur.execute("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label")
print(n, "statements from", files); print(cur.fetchall())
