# eval/ - retrieval ablations and scoring

The ablation harness for the Cross-Examine entry. It answers one question:
with the same model, the same prompt template and the same output schema,
what does changing only the context assembly do to trap-stratum pair recall,
adjudicated precision and citation accuracy?

The `full_context` main path is still `detect/client.py`; this directory adds
the three ablation conditions and the scorer.

## Files

| File | Purpose |
| --- | --- |
| `retrieval.py` | Clause-level chunks with 10% overlap, BM25 first stage, pair reranker, top-k selection, agentic query interface |
| `score.py` | Scoring library + CLI: graph JSON against a key |
| `run_condition.py` | Runs `retrieval_top5`, `retrieval_top20` or `agentic` for one case and writes a ledger entry |
| `prompts/agentic_control.txt` | Control prompt for the agentic search turns (the final graph turn uses `prompt/template.txt`) |
| `test_eval.py` | Offline tests: prompt identity, retrieval, scoring, agentic cap |
| `out/` | Run traces and score JSONs (generated) |

## Metrics (pre-registered)

Defined once in `score.py` and reported overall, per class and per keyed
stratum.

- **pair recall** - order-insensitive clause-id set match: a keyed positive
  pair (`contradiction` or `precedence_only`) is recalled when any predicted
  edge connects its two clauses, whatever the predicted type. The key's own
  strata (`trap_disjoint_vocab`, `numeric_mismatch`, ...) are reported
  separately. `hard_negative` pairs have nothing to recall; they are reported
  as **specificity** (1 - false-positive rate).
- **adjudicated precision** - every predicted edge is adjudicated against the
  key: accepted only when its clause pair is keyed and the key's
  `expected_edge` type equals the predicted type. Unkeyed edges and edges on
  hard-negative pairs are rejected. `accepted / predicted`.
- **citation accuracy** - a predicted edge is accurate when both claims cite
  clause ids that exist in the clause index and both spans equal the indexed
  clause spans. `accurate / predicted`.
- `pair_recall_type_matched` is reported as a secondary signal only; the
  pre-registered recall is the set match above.

## Retrieval design (best-effort, not a strawman)

Same model (Savant through `detect/client.py`), same template, same schema;
only the clauses in the prompt change.

- **Chunks** are clause-level: one chunk per clause. The scoring text is the
  clause extended by 10% of its length on each side (clamped to the document),
  so adjacent chunks overlap. The prompt always renders the exact clause text
  and span, never the overlap margin.
- **First stage**: Okapi BM25 (`k1=1.5`, `b=0.75`) over chunk texts, one query
  per chunk, leave-one-out.
- **Reranker**: for every candidate pair, a second lexical stage combining
  symmetric normalised BM25 with an idf-weighted token cosine.
- **top-k** selects exactly k clauses: a clause's score is its best reranked
  pair score, ties broken by summed BM25 then index order. `top5` and `top20`
  are reported as separate conditions.
- **agentic** is the multi-hop variant: the model issues its own queries
  against the same retriever and sees 5 clauses per query. Queries are
  hard-capped at **10** in code (`MAX_QUERIES`), Savant calls at **12**
  (`MAX_CALLS`), and every call is counted in the ledger.

## Commands

All commands run from the repository root. The runners load
`D:\Contextmaxxing\.env` when `SUBQ_API_KEY` is not already in the
environment; the value is never printed or logged.

Score a graph against the dev key:

```bash
python3 eval/score.py \
  --graph detect/out/dev-001.retrieval_top5.graph.json \
  --key corpus/dev/dev_key.json
```

Run each ablation condition on the dev dry-run split (`--score` also writes
the score JSON next to the trace):

```bash
python3 eval/run_condition.py --condition retrieval_top5  --split dev --score
python3 eval/run_condition.py --condition retrieval_top20 --split dev --score
python3 eval/run_condition.py --condition agentic        --split dev --score
```

Offline tests (no network, no API key):

```bash
python3 eval/test_eval.py
```

The test split is refused by `run_condition.py` unless
`corpus/test/commitment.txt` matches the committed key and clause index
(pre-registration check). A mismatch aborts before any model call:

```bash
python3 eval/run_condition.py --condition retrieval_top5 --split test
# ABORT_TEST_GATED: key_sha256 mismatch: ... (exit 2)
```

## Outputs per run

- `ledger/<run_id>.json` - one `detect/run.schema.json` entry. `counters`
  come from the egress module: `model_calls` is the number of Savant calls
  actually made (1 for retrieval conditions, 1..12 for agentic),
  `http_attempts` the number of HTTP attempts. There is no retry path.
- `ledger/raw/<run_id>*.response.json` - raw responses (gitignored).
- `detect/out/<case>.<condition>.graph.json` - the parsed graph.
- `eval/out/<run_id>.trace.json` - retrieval selection or agentic query log,
  per-call hashes, counters.
- `eval/out/<run_id>.score.json` - metrics when `--score` is passed.

Ablation graphs are validated with `--no-coverage`: the context is a
retrieved subset, so per-document coverage against the full corpus is not
applicable. Referential integrity, spans, uniqueness, ordering and duplicate
checks all still run.

## Dev dry-run results

Generated by the three commands above on the dev split, scored against
`corpus/dev/dev_key.json` (14 keyed pairs: 6 contradiction, 1 precedence,
7 hard negative). Numbers live in `eval/out/*.score.json`; the table below is
copied from them.

| condition | pair recall | adjudicated precision | citation accuracy | hard-neg specificity | model calls |
| --- | --- | --- | --- | --- | --- |
| retrieval_top5 | 0.0 | n/a (no edges) | n/a (no edges) | 1.0 | 1 |
| retrieval_top20 | 0.428571 | 1.0 | 1.0 | 1.0 | 1 |
| agentic | 0.428571 | 1.0 | 1.0 | 1.0 | 4 (10 queries) |

The agentic dry run issued exactly 10 queries - the hard cap - across 3 control
turns and 1 graph turn, so the ledger's `model_calls: 4` is the real call count,
not an estimate. `retrieval_top5` returned no edges at all, which is why its
precision and citation accuracy are undefined (`null`) rather than zero.

For reference, the existing `full_context` run
(`detect/out/dev-001.full_context.graph.json`) scores pair recall 1.0,
adjudicated precision 0.7, citation accuracy 1.0, hard-negative specificity
0.571 on the same key.
