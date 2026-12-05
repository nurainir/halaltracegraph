# HalalTrace Graph

## Tagline
*Trace halal status from product to ingredient, slaughterhouse, supplier and certificate, with an audit trail for every conclusion.*

## Inspiration
Halal status isn't a label on the box. It's a chain: product → ingredient → derived ingredient → supplier → facility → certificate. Sugar, salt, flour and processed seasonings sit in almost every product. Chicken and beef must come from a certified slaughterhouse. Additives such as gelatin, E471, rennet, L-cysteine and carmine can each come from halal or questionable sources. The evidence lives in PDFs and spreadsheets, so a simple question like *"if this slaughterhouse's certificate lapses, which products are affected?"* takes hours.

The theme "Context, Connected" fits exactly: the answer lives in the relationships, not in any single record. We also borrowed a pattern from Relate's *tool-call provenance* cookbook: when an agent reaches a conclusion, the graph should show which tool call produced it and what evidence it touched.

## What it does
- **Models a 50-product catalog** (63 ingredients, 27 suppliers) as a graph: products, ingredients (including derived ones), origins, suppliers, facilities and certificates.
- **Enforces supply-chain rules in the data and the verdict engine:**
  - every ingredient has a supplier;
  - sugar, salt, flour and starches, and processed seasonings are *critical* ingredients whose supplier must hold a valid halal certificate;
  - **chicken must come from a certified poultry slaughterhouse (RPU) and beef from a certified abattoir (RPH)**. Meat from any other kind of supplier is flagged as doubtful, even if that supplier holds a certificate.
- **Matches messy label text to canonical ingredients** with vector similarity. English and Indonesian label wording both work: "mono and diglycerides of fatty acids" and "mono dan digliserida asam lemak" both resolve to E471.
- **Issues a rule-based verdict** (halal / doubtful (syubhat) / haram) with readable reasons, e.g. "Gelatin: certificate SYN-HAL-0109 expired". In the seeded catalog: 40 halal, 8 doubtful, 2 haram. All 17 chicken and beef products come from certified slaughterhouses.
- **Answers impact questions in one traversal.** Revoke one poultry slaughterhouse's certificate and three chicken products flip from halal to doubtful. Revoke an enzyme supplier's certificate and cheese, bread and biscuits flip. Certificates expiring within 30 days raise warnings before they become problems.
- **Keeps provenance.** Every verdict links to the tool call that gathered its evidence, the agent that ran it, and the nodes it touched. The old verdict stays as history. Failed calls are recorded as `rolled_back` with a hint on how to fix them.
- **Runs entirely in the browser** through Relate's WebAssembly build: interactive graph, audit panel, live tool-call log and the Cypher behind each call.

## How we built it
**Relate features used**
- Embedded Python package for the agent side and `@relate/relate-wasm` for the browser, with no server in either.
- Cypher with `NODE KEY (session, seq)` constraints, `CALL () { … }` subqueries, variable-length traversal for derived ingredients, and `vector.similarity.cosine`.
- **One statement per tool call:** the tool's Cypher, the `ToolCall` node and its `TOUCHED` edges commit together or not at all, following the cookbook pattern. A constraint violation leaves no partial write.
- A read-only connection to the same store for dashboards.

**Three agent roles** share one graph through separate sessions: an *Ingredient Parser* (vector search), a *Supplier Auditor* (certificate checks and impact analysis) and a *Verdict Agent* (rules, then a write linked to its evidence through `BASED_ON`).

**One source of truth.** The catalog, schema, tool Cypher and tracer template live in Python and are exported to JSON, so the browser app and the Python agents run identical queries. A validator checks the catalog rules, and a self-check script asserts expected verdicts, atomic rollback, unique `(session, seq)`, one current verdict per product, and the slaughterhouse rule itself.

## Challenges
- **Our own audit trail caught a bug.** A tracer parameter named `status` collided with a tool parameter, so verdicts were stored as `committed` instead of `halal` or `doubtful`. The in-memory result looked right, and only querying the provenance in the graph exposed it. We namespaced tracer parameters (`tc_*`) and added an assertion that graph state equals the computed verdict.
- **Modelling "who supplied the meat", not just "is it certified".** A certificate alone isn't enough: a certified trader is not a slaughterhouse. We gave suppliers a `kind` and made the rule compare the meat's origin with the supplier's kind.
- **Concurrency model.** Relate allows one writer per store and its connections are thread-affine. Instead of fighting that, we model multiple agents as separate sessions on one writer connection, with atomic statements and read-only readers alongside.
- **Offline-friendly vector search.** A lightweight character-trigram hash embedding, identical in Python and JavaScript, keeps the demo free of model downloads.

## Accomplishments
A complete loop from messy label text to an explainable verdict across 50 products, running with no backend. Every conclusion traces back to evidence, and every failure is recorded rather than hidden.

## What we learned
Provenance is most valuable when it's queryable in the same graph as the data. "Who read this ingredient, and what did they conclude?" is just another Cypher query.

## What's next
- Replace the toy embedding with a real multilingual model and a vector index.
- Let an LLM agent read label photos and handle ambiguous doubtful cases, with the rule engine as the guardrail.
- Persist graphs in the browser via OPFS and pull supplier subgraphs from Neo4j.
- Load real certificate registries instead of synthetic data.

## Important note
All data is **synthetic** (certificate numbers are prefixed `SYN-`, and companies are fictional). HalalTrace is an audit-support tool, **not** a halal determination. Final authority rests with the competent certification body (in Indonesia, BPJPH).

## Built with
Relate by Neo4j · Cypher · Python · WebAssembly (@relate/relate-wasm) · JavaScript (ES modules) · SVG

## Python
    pip install -r requirements.txt
    python catalog.py          # validate the catalog
    python halaltrace.py demo  # full scenario run with self-checks
    python halaltrace.py export

## Web (WASM)
    python -m http.server 8000 -d web

## Try it
- Code:  [Github URL](https://github.com/nurainir/halaltracegraph/)`
- Live demo: [Halal Trace Graph](https://nurainir.github.io/halaltracegraph/)
- [![Video](https://www.youtube.com/watch?v=oCFQ7eiGx0A)](https://www.youtube.com/watch?v=oCFQ7eiGx0A)

## By
[Nur Aini Rakhmawati](https://nurainir.github.io/) (Institut Teknologi Sepuluh Nopember (ITS)
  

