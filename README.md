# Cross-Examine

Corpus in, contradiction graph out. Cross-Examine sends a whole document
corpus to SubQ Savant in one request and gets back a graph of claims whose
edges mark contradictions, precedence conflicts and duplicates - each edge
cited to two spans in two documents. No chunking, no retrieval, no search box
in the main path.

The repo also carries the ablation that keeps the claim honest: the same
task, same model, same prompt template and schema, with only the context
assembly changed (clause-level retrieval at top five and top twenty, plus an
agentic multi-hop variant), scored against a pre-registered key.

Public repo: https://github.com/hovahyii/cross-examine
Live interactive graph: https://hovahyii.github.io/cross-examine/

## How it uses SubQ Savant

- One SubQ API request per case, sent by `detect/client.py`, the single
  network egress point. The endpoint and model id live in that file.
- The full corpus prompt is built once by `prompt/build_prompt.py`: every
  clause goes into the request, in index order, with spans inline.
- The response is parsed and validated locally by `detect/validate_graph.py`;
  validation, scoring and graph rendering make no model calls.
- No silent retries: `model_calls` and `http_attempts` are counted at the
  egress point and written into the ledger entry (`detect/run.schema.json`),
  never assembled afterwards.
- The retrieval conditions in `eval/` exist only for the ablation; they reuse
  the same template and schema and change only which clauses are in the
  prompt.

## Results

Frozen from `table/` on the test split. Hashes, code commit and model id are
in `table/manifest.json`. Every number below is rendered by
`scripts/render_readme.py`, never typed by hand.

<!-- BEGIN GENERATED: facts -->
**Frozen table** (`table/manifest.json`): split `test` · case `test-001` · model `subq-savant-1.4` · conditions 4 · code commit `730402e8f87a` · frozen 2026-12-13.
<!-- END GENERATED: facts -->

<!-- BEGIN GENERATED: results -->
| condition | pair recall | adjudicated precision | citation accuracy | hard-neg specificity | model calls | tokens in / out | latency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `full_context` | 0.889 | 0.800 | 1.000 | 1.000 | 1 | 2,134 / 23,465 | 151,941 ms |
| `retrieval_top5` | 0.000 | n/a | n/a | 1.000 | 1 | 742 / 2,406 | 44,067 ms |
| `retrieval_top20` | 0.222 | 1.000 | 1.000 | 1.000 | 1 | 1,349 / 14,330 | 116,485 ms |
| `agentic` | 0.444 | 1.000 | 1.000 | 1.000 | 5 | 3,566 / 21,915 | 374,292 ms |

Key: 17 keyed pairs (7 contradiction, 2 precedence-only, 8 hard negative); values rounded to three decimals, exact values in `table/summary.json` and `table/by_stratum.json`.
<!-- END GENERATED: results -->

Trap strata - the keyed strata built to defeat keyword matching - pair recall
per condition:

<!-- BEGIN GENERATED: strata -->
| stratum | class | `full_context` | `retrieval_top5` | `retrieval_top20` | `agentic` |
| --- | --- | --- | --- | --- | --- |
| `trap_disjoint_vocab` | contradiction | 1.000 | 0.000 | 0.000 | 0.000 |
| `trap_shared_vocab` | contradiction | 1.000 | 0.000 | 0.000 | 0.000 |
| `numeric_mismatch` | contradiction | 0.500 | 0.000 | 0.000 | 0.000 |
| `obligation` | contradiction | 1.000 | 0.000 | 0.000 | 1.000 |
| `precedence` | precedence_only | 1.000 | 0.000 | 0.500 | 0.500 |
| `scope_entity` | contradiction | 1.000 | 0.000 | 1.000 | 1.000 |
| `temporal` | contradiction | 1.000 | 0.000 | 0.000 | 1.000 |
<!-- END GENERATED: strata -->

<!-- BEGIN GENERATED: warnings -->
- `retrieval_top20`: graph failed schema validation, kept and scored, not deleted (`table/manifest.json` warning).
- `retrieval_top5`: returned no edges, so adjudicated precision and citation accuracy are undefined (`n/a`), not zero.
- Multi-call condition(s): `agentic` 5; every other condition made one call.
<!-- END GENERATED: warnings -->

### Scale benchmark (real US Federal eCFR corpus)

Eight public-domain US Federal regulatory documents from `ecfr.gov` (HIPAA,
CMMC, Reg P, Reg S-P, FAR, FTC Safeguards) with pre-registered enterprise
compliance addenda embedded deep inside the statutory text (`corpus/scale/`).

<!-- BEGIN GENERATED: scale_facts -->
**Frozen table** (`table/scale/manifest.json`): split `scale` · case `scale-001` · model `subq-savant-1.4` · conditions 4 · code commit `302f27b622a9` · frozen 2026-12-13.
<!-- END GENERATED: scale_facts -->

<!-- BEGIN GENERATED: scale_results -->
| condition | pair recall | adjudicated precision | citation accuracy | hard-neg specificity | model calls | tokens in / out | latency |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `full_context` | 1.000 | 0.889 | 1.000 | 0.750 | 1 | 263,320 / 11,663 | 151,699 ms |
| `retrieval_top5` | 0.000 | 0.000 | 1.000 | 1.000 | 1 | 15,773 / 6,932 | 60,887 ms |
| `retrieval_top20` | 0.000 | 0.000 | 1.000 | 1.000 | 1 | 48,434 / 18,594 | 318,001 ms |
| `agentic` | 0.250 | 1.000 | 1.000 | 1.000 | 5 | 71,623 / 9,940 | 82,845 ms |

Key: 12 keyed pairs (6 contradiction, 2 precedence-only, 4 hard negative); values rounded to three decimals, exact values in `table/scale/summary.json` and `table/scale/by_stratum.json`.
<!-- END GENERATED: scale_results -->

Scale trap strata (`trap_disjoint_vocab` shares zero content keywords across
documents separated by tens to hundreds of thousands of tokens):

<!-- BEGIN GENERATED: scale_strata -->
| stratum | class | `full_context` | `retrieval_top5` | `retrieval_top20` | `agentic` |
| --- | --- | --- | --- | --- | --- |
| `trap_disjoint_vocab` | contradiction | 1.000 | 0.000 | 0.000 | 0.000 |
| `numeric_mismatch` | contradiction | 1.000 | 0.000 | 0.000 | 0.000 |
| `obligation` | contradiction | 1.000 | 0.000 | 0.000 | 0.000 |
| `precedence` | precedence_only | 1.000 | 0.000 | 0.000 | 1.000 |
| `temporal` | contradiction | 1.000 | 0.000 | 0.000 | 0.000 |
<!-- END GENERATED: scale_strata -->

<!-- BEGIN GENERATED: scale_warnings -->
- Multi-call condition(s): `agentic` 5; every other condition made one call.
<!-- END GENERATED: scale_warnings -->

## Quickstart

Run from the repository root with a SubQ API key in `.env` (`SUBQ_API_KEY`;
the file is gitignored and never printed).

```bash
# Build the single-request prompt for a case
python3 prompt/build_prompt.py --case dev-001 --split dev

# Main path: one Savant call, full context
python3 scripts/run_with_env.py python3 detect/client.py \
    --case dev-001 --split dev --condition full_context

# Validate the returned graph
python3 detect/validate_graph.py \
    --graph detect/out/dev-001.full_context.graph.json \
    --clauses corpus/dev/clauses.jsonl

# Score it against the dev key
python3 eval/score.py \
    --graph detect/out/dev-001.full_context.graph.json \
    --key corpus/dev/dev_key.json

# Ablation conditions (same template, different context assembly)
python3 eval/run_condition.py --condition retrieval_top5  --split dev --score
python3 eval/run_condition.py --condition retrieval_top20 --split dev --score
python3 eval/run_condition.py --condition agentic        --split dev --score

# Graph viewer: no build step, no dependencies
python3 graph/build-data.py
python3 -m http.server 8791
# then open http://127.0.0.1:8791/graph/index.html
```

Offline checks (no network, no API key):

```bash
python3 eval/test_eval.py
python3 eval/freeze.py --check
python3 scripts/render_readme.py --check
python3 scripts/check_third_party.py
python3 corpus/validate_key.py --split test
```

`detect/check_schemas.py` is the optional JSON Schema layer; it needs
`jsonschema` from `requirements-dev.txt` and prints `SKIP` when it is absent.

## Layout

| Directory | Responsibility |
| --- | --- |
| `corpus/` | authored documents, clause index, keys, lock files, public-domain dedication |
| `prompt/` | single-request builder, template and token estimate |
| `detect/` | Savant call, schemas, semantic graph validation |
| `graph/` | client-only graph viewer (plain HTML/CSS/JS) |
| `eval/` | scoring, retrieval ablations, offline tests, table freezing |
| `ledger/` | one JSON entry per model run |
| `table/` | frozen results table, per-condition scores, manifest |
| `demo/` | pitch, beats and post templates |
| `scripts/` | env wrapper, README renderer, dependency checker |
| `submission/` | rules checklist and ceremony notes |
| `docs/` | decision log |

## Data, licenses and provenance

- Corpus text: authored by Hovah Yii and dedicated to the public domain
  (CC0-1.0, see `corpus/LICENSE`). <!-- digits: corpus/LICENSE -->
- Per-document `redistribute` flags live in `corpus/dev/lock.json`,
  `corpus/test/lock.json`, and `corpus/scale/lock.json`;
  `scripts/check_third_party.py` verifies each flag against the committed
  files and their content hashes.
- Code: MIT, see `LICENSE`. Dependency inventory and notices:
  `THIRD_PARTY.md`.
- Decisions: `docs/DECISIONS.md`. Eval details: `eval/README.md`.

## Status

The full pipeline runs end to end on the dev and test splits, the test table
is frozen and reproducible, and the graph viewer has a DOM self-test. UI
polish, video and Story mode remain speculative.
