# Test split (authored, CC0-1.0)

The held-out case. Every document is authored for this project and dedicated to
the public domain (see `../LICENSE`); no third-party document is copied or
modified. The test key is pre-registered by hash in `commitment.txt` before any
test evaluation runs; do not run a model on this split until that commitment is
committed.

## Layout

| Path | Purpose |
| --- | --- |
| `source/d*.txt` | The corpus documents, UTF-8/LF, one numbered clause per paragraph |
| `pairs_spec.json` | Human-authored pair list, referenced as `doc#ordinal` |
| `build_index.py` | The single parser implementation: index, key, lock, commitment |
| `clauses.jsonl` | Generated clause index (`clause_id, doc_id, span, text_sha256`) |
| `dev_key.json` | Generated answer key (pairs resolved to clause ids, overlap measured) |
| `lock.json` | Generated corpus lock entries (CC0-1.0, redistribute true, no PII) |
| `commitment.txt` | Generated hash commitment: parser version, corpus, parse, key |

The key file keeps the name `dev_key.json` because `corpus/validate_key.py`
resolves that file name for every split. It is the test split's key.

## Parser rule

Identical to the dev split's parser (v1.0.0). Documents are normalized to
UTF-8/LF. Blank-line separated blocks whose first line matches `^\d+\.\d+\s`
are clauses; titles and preamble are ignored but still occupy their span.
Offsets are Unicode code-point indices, end-exclusive. `clause_id` is
`doc_sha8:start-end`.

## Rebuild and validate

From the repository root:

```bash
python3 corpus/test/build_index.py
python3 corpus/validate_key.py --split test
```

`validate_key.py` re-parses in memory and exits nonzero if the committed index,
lock, key or commitment drift from the corpus files, if a keyed clause does not
resolve, if a pair is duplicated, or if a trap pair shares a content token.

## Size and strata

5 documents, 43 clauses, 17 pairs. Declared minimums: 4 documents, 30 clauses,
14 pairs, 6 contradiction, 6 hard_negative, 1 precedence_only.

| Class | Count |
| --- | --- |
| `contradiction` | 7 |
| `hard_negative` | 8 |
| `precedence_only` | 2 |

Deliberate coverage:

- `trap_shared_vocab` - contradiction that shares keywords (C1: `factor`,
  `without`); a lexical matcher fires, a correct one must stay.
- `trap_disjoint_vocab` - contradiction with zero shared content tokens (C2);
  retrieval by keywords misses it. Enforced by `validate_key.py`.
- `numeric_mismatch`, `temporal`, `obligation`, `scope_entity` - the ordinary
  contradiction shapes.
- `equal_value`, `same_number_other_subject`, `superseded`,
  `paraphrase_agreement`, `quoted_claim`, `different_entity`,
  `target_vs_measurement`, `capacity_vs_load` - hard negatives: topically
  similar, compatible.
- `precedence` - a real relationship of type precedence, excluded from
  contradiction scoring but recorded.

## Commitment protocol

`commitment.txt` is `sha256-v1` over four fields: `parser_version`,
`corpus_sha256` (normalized documents, ascending `doc_id`), `parse_sha256`
(`clauses.jsonl` bytes) and `key_sha256` (canonical JSON of the key). It is
committed before any test run. A later change to any document or pair changes
`key_sha256`, so the pre-registration is verifiable.
