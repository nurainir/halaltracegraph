# HalalTrace Graph
Trace a product's halal status through its ingredients, suppliers, slaughterhouses and certificates, with an audit trail for every verdict.

## Use case
Checking whether a product is halal means following a chain: product → ingredient → origin → supplier → halal certificate. A single revoked or expired certificate can silently change the status of many products. HalalTrace Graph models that chain as a graph so the impact of a change can be traced, and every verdict is stored with the evidence behind it.

The relationships that matter:
- `Product -[:CONTAINS]-> Ingredient` and `Ingredient -[:DERIVED_FROM]-> Ingredient` (sub-ingredients)
- `Ingredient -[:HAS_ORIGIN]-> Origin` (plant, mineral, chicken, beef, pork, insect, unknown)
- `Ingredient -[:SUPPLIED_BY]-> Supplier`, `Supplier -[:OPERATES]-> Facility`, `Supplier -[:HOLDS]-> Certificate`
- `Product -[:HAS_VERDICT]-> Verdict -[:BASED_ON]-> ToolCall -[:TOUCHED]-> (nodes read or changed)`

Rules enforced by the data and the verdict engine:
- Every ingredient has a supplier.
- Sugar, salt, flour/starches and processed seasonings are critical ingredients; their supplier needs a valid halal certificate.
- Chicken must come from a certified poultry slaughterhouse (RPU), beef from a certified abattoir (RPH).
- Pork is haram. Insect-derived (e.g. carmine) and unknown-origin critical ingredients, a missing or expired certificate, or meat from the wrong supplier type make a product doubtful (syubhat). A certificate expiring within 30 days raises a warning.

All data is synthetic: this is audit support, not a halal determination. The seed covers 50 products, 63 ingredients and 27 suppliers.

## How it uses Relate
- Mode: directory for the Python engine (`data/graph/`); in memory for the browser (WASM) UI
- Why this mode: the Python engine uses a directory store because it needs a graph that survives between runs, so the audit trail can be queried later and a read-only connection can inspect it while a writer is open. The browser build has nothing to install and no persistence requirement, so it rebuilds the graph in memory on load (with a Reset button).
- What the graph models: products, ingredients, origins, suppliers, facilities, certificates, verdicts, agent sessions and tool calls. Each tool call is one statement that does its work, records a `ToolCall` node and links it to the nodes it touched (the tool-call provenance pattern). Failed calls are recorded as `rolled_back`. Verdicts link to the tool calls they are based on. Vector search over ingredient names uses `vector.similarity.cosine`. Graph analytics (degree, Jaccard similarity, shortest path) are written in plain Cypher; see below.

## Setup and run
Prerequisites: Python 3.10+ (for the engine) and any modern browser (for the UI).

Python engine:

    pip install -r requirements.txt   # installs relate-db
    python catalog.py                 # validate the synthetic catalog
    python halaltrace.py setup        # create the graph from the seed data
    python halaltrace.py demo         # full scenario run with self-checks (first result)
    python halaltrace.py export       # write web/data.json for the UI

Other commands: `judge`, `impact`, `find`, `audit`, `analytics`.

## Graph analytics
Relate is an embedded Cypher engine and does not ship the Neo4j Graph Data Science (GDS) library (`CALL gds.*` returns `ProcedureNotFound`). The equivalent measures are computed in Cypher:

| Measure | Function | Cypher building blocks |
|---|---|---|
| Degree centrality (in, out, total) | `degree_centrality` | `count { (n)--() }` |
| Supplier concentration (single points of failure) | `supplier_concentration` | `count(DISTINCT ...)` over `SUPPLIED_BY` and `CONTAINS` |
| Node similarity (Jaccard on shared ingredients) | `jaccard_similar_products` | shared count / (A + B - shared) |
| Shortest path product → certificate | `supply_chain_path` | `shortestPath()` |
| Text similarity | `find_ingredient` | `vector.similarity.cosine` |

Run `python halaltrace.py analytics "Frozen Chicken Nuggets"`. Algorithms that need iteration (PageRank, community detection) would have to be run outside the database, for example by pulling the subgraph into Python.

Web UI (WASM, nothing to install beyond Python's static server):

    python -m http.server 8000 -d web

Then open http://localhost:8000. Live demo: https://nurainir.github.io/halaltracegraph/

## Where the data lives
- **Saved graph for judges: `data/graph/`** (a Relate directory store with `manifest.json`, `nodes/`, `relationships/` and `wal/`). It is committed to this repo and holds the 50 products, 63 ingredients, 27 suppliers and the full tool-call audit trail from the demo run (sessions, tool calls, verdicts, one rolled-back call). The demo ends with both scenario certificates revoked, so the saved verdicts are 34 halal, 14 doubtful and 2 haram (the baseline before the scenarios is 40 / 8 / 2).
- Open it without changing it:

      python - <<'EOF'
      import relate
      cur = relate.connect("data/graph", read_only=True).cursor()
      cur.execute("MATCH (v:Verdict {current: true}) RETURN v.status AS status, count(*) AS n ORDER BY status")
      print(cur.fetchall())
      EOF

- Rebuild it: `python halaltrace.py demo` recreates `data/graph/` from scratch; `python halaltrace.py setup` creates the seed graph without the demo audit trail. Delete the folder to start over.
- Plain Cypher seed: `data/seed.cypher` has every `CREATE` for the 50 products, 63 ingredients, 27 suppliers and their relationships (435 statements). Load it into a fresh store with `python tools/load_cypher.py` (generated by `tools/make_cypher.py`).
- Seed data: `catalog.py` (the single source of truth); `web/data.json` is exported from it.
- Browser graph: in memory only, rebuilt from `web/data.json` on each page load, so it is not saved. The demo video shows it live.

## AI assistance disclosure
The code in this repository (Python engine, synthetic catalog, WASM web UI and demo-video tooling) was written with the help of [Claude](https://claude.ai) by Anthropic, working under the direction of the developer, Nur Aini Rakhmawati. Claude also ran the self-checks and UI tests in its own sandbox. All data is synthetic.
