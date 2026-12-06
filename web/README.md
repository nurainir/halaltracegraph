# HalalTrace Graph, WASM UI

The Relate engine (`@relate/relate-wasm` 1.5.0, Apache-2.0) runs inside the browser tab. No server, no network during queries.

## Run
    python halaltrace.py export          # optional: regenerate web/data.json from the Python source
    python -m http.server 8000 -d web    # then open http://localhost:8000

It must be served over HTTP (not file://) because the browser fetches `relate_bg.wasm` and `data.json`.

## ITS logo
Save the logo as `web/assets/its-logo.png` (see `web/assets/README.md`). A text badge shows until then.

## Contents
- `data.json`  seed, schema, tool Cypher and tracer templates, exported from `halaltrace.py` (single source of truth).
- `app.js`     tracer port, verdict rules, queries, SVG graph, audit panels.
- `vendor/`    local copy of the WASM package.

## Notes
- In-memory database; "Reset data" calls `db.reset()`. Durable OPFS storage needs a dedicated worker and is not used yet.
- All data is synthetic. Verdicts are rule-based audit support, not a halal determination.

## AI assistance
This UI was developed with the help of Claude (Anthropic) under the developer's direction. See the top-level README.
