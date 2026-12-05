# HalalTrace Graph

## Tagline
*Trace halal status from product to ingredient, supplier, and certificate, with an audit trail for every conclusion.*

## Inspiration
Halal status isn't a label on the box. It's a chain: product → ingredient → derived ingredient → supplier → facility → certificate. Gelatin, E471, glycerin, rennet, L-cysteine and carmine can each come from halal or questionable sources, and the evidence is scattered across PDFs and spreadsheets. A question as simple as *"if this supplier's certificate expires, which products are affected?"* takes hours to answer by hand.

The theme "Context, Connected" fits this problem exactly: the answer lives in the relationships, not in any single record. We also borrowed a pattern from Relate's own *tool-call provenance* cookbook: if an agent reaches a conclusion, the graph should show which tool call produced it and what evidence it touched.

## What it does
- **Builds a graph of the supply chain:** products, ingredients (including derived ones), origins, suppliers, facilities and certificates.
- **Matches messy label text to canonical ingredients** with vector similarity (e.g. "mono- dan digliserida asam lemak" → E471, 90% match).
- **Issues a rule-based verdict** (halal / syubhat / haram) with human-readable reasons, such as "gelatin: certificate SYN-HAL-0101 expired".
- **Answers impact questions in one traversal:** revoke a supplier certificate and the affected products are re-judged immediately (in our demo, two products flip from halal to syubhat).
- **Keeps provenance:** every verdict links to the tool call that gathered its evidence, which agent ran it, and how many nodes it touched. Failed calls are recorded as `rolled_back`, with a hint on how to fix them.
- **Runs entirely in the browser** through Relate's WebAssembly build: interactive graph, audit panel, live tool-call log and the Cypher behind each call.

## How we built it
**Relate features used**
- Embedded Python package for the agent side and `@relate/relate-wasm` for the browser, with no server in either.
- Cypher with `NODE KEY (session, seq)` constraints, `CALL () { … }` subqueries and `vector.similarity.cosine`.
- **One statement per tool call:** the tool's Cypher, the `ToolCall` node and its `TOUCHED` edges commit together or not at all, following the cookbook pattern. We verified that a constraint violation leaves no partial write.
- Read-only connection to the same file for dashboards.

**Three agent roles** share one graph through separate sessions: an *Ingredient Parser* (vector search), a *Supplier Auditor* (certificate checks and impact analysis) and a *Verdict Agent* (rules, then a write linked to its evidence via `BASED_ON`).

**One source of truth:** the schema, seed data, tool Cypher and tracer template are defined once in Python and exported to JSON, so the browser app and the Python agents run identical queries. A self-check script asserts expected verdicts, atomic rollback, unique `(session, seq)` and one current verdict per product.

## Challenges
- **Our own audit trail caught a bug.** A tracer parameter named `status` collided with a tool parameter, so verdicts were stored as `committed` instead of `halal`/`syubhat`. The in-memory result looked right; only querying the graph's provenance revealed it. We fixed it by namespacing tracer parameters (`tc_*`) and added an assertion that graph state equals the computed verdict.
- **Concurrency model.** Relate allows one writer per file and its connections are thread-affine. Instead of fighting that, we model multiple agents as separate sessions on one writer connection, with atomic statements and read-only readers alongside.
- **Offline-friendly vector search.** We use a lightweight character-trigram hash embedding (identical in Python and JS) so the demo needs no model download.

## Accomplishments
A complete loop from messy label text to an explainable verdict, running with no backend, where every conclusion is traceable to evidence and every failure is recorded rather than hidden.

## What we learned
Provenance is most valuable when it's queryable in the same graph as the data. "Who read this ingredient, and what did they conclude?" is just another Cypher query.

## What's next
- Replace the toy embedding with a real multilingual model and a vector index.
- Let an LLM agent read label photos and handle ambiguous *syubhat* cases, with the rule engine as the guardrail.
- Persist graphs in the browser via OPFS and pull supplier subgraphs from Neo4j.
- Load real certificate registries instead of synthetic data.

## Important note
All data in this project is **synthetic** (certificate numbers are prefixed `SYN-`). HalalTrace is an audit-support tool, **not** a halal determination. Final authority rests with the competent certification body (in Indonesia, BPJPH).

## Built with
Relate by Neo4j · Cypher · Python · WebAssembly (`@relate/relate-wasm`) · JavaScript (ES modules) · SVG
