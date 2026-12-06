# HalalTrace Graph

## Tagline
*Trace halal status from product to ingredient, slaughterhouse, supplier and certificate, with an audit trail for every conclusion.*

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
- Mode: single file (a persistent Relate store on disk) for the Python engine; in memory for the browser (WASM) UI
- Why this mode: the Python engine needs a graph that survives between runs, so the audit trail can be queried later and a read-only connection can inspect it while a writer is open. The browser build has nothing to install and no persistence requirement, so it rebuilds the graph in memory on load (with a Reset button).
- What the graph models: products, ingredients, origins, suppliers, facilities, certificates, verdicts, agent sessions and tool calls. Each tool call is one statement that does its work, records a `ToolCall` node and links it to the nodes it touched (the tool-call provenance pattern). Failed calls are recorded as `rolled_back`. Verdicts link to the tool calls they are based on. Vector search over ingredient names uses `vector.similarity.cosine`.

## Setup and run
Prerequisites: Python 3.10+ (for the engine) and any modern browser (for the UI).

Python engine:

    pip install -r requirements.txt   # installs relate-db
    python catalog.py                 # validate the synthetic catalog
    python halaltrace.py setup        # create the graph from the seed data
    python halaltrace.py demo         # full scenario run with self-checks (first result)
    python halaltrace.py export       # write web/data.json for the UI

Other commands: `judge`, `impact`, `find`, `audit` (see `python halaltrace.py --help`).

Web UI (WASM, nothing to install beyond Python's static server):

    python -m http.server 8000 -d web

Then open http://localhost:8000. Live demo: https://nurainir.github.io/halaltracegraph/

## Where the data lives
- Persistent store: `halaltrace.relate` in the repo root, created by `python halaltrace.py setup` (and used by `demo`). It is generated, so it is not committed; delete it to start over.
- Seed data: `catalog.py` (the single source of truth); `web/data.json` is exported from it.
- Browser graph: in memory only, rebuilt from `web/data.json` on each page load.

## AI assistance disclosure
The code in this repository (Python engine, synthetic catalog, WASM web UI and demo-video tooling) was written with the help of [Claude](https://claude.ai) by Anthropic, working under the direction of the developer, Nur Aini Rakhmawati. Claude also ran the self-checks and UI tests in its own sandbox. All data is synthetic.

## Try it
- Code:  [Github URL](https://github.com/nurainir/halaltracegraph/)`
- Live demo: [Halal Trace Graph](https://nurainir.github.io/halaltracegraph/)
- [![Video](https://www.youtube.com/watch?v=oCFQ7eiGx0A)](https://www.youtube.com/watch?v=oCFQ7eiGx0A)

## AI assistance disclosure
The code in this repository (Python engine, synthetic catalog, WASM web UI and demo-video tooling) was written with the
help of [Claude](https://claude.ai) by Anthropic, working under the direction of the developer, [Nur Aini Rakhmawati](https://nurainir.github.io/)
Claude also ran the self-checks and UI tests described above in its own sandbox. All data is synthetic.
  

