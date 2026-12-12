# Dev split (authored, CC0-1.0)

The dev case used for the smoke run and the demo. Every document is authored
for this project and dedicated to the public domain (see `../LICENSE`); no
third-party document is copied or modified, so there is no derivative-work or
PII question. Real public documents, if ever added, go through the lock-file
fields for `license`, `redistribute`, `modified` and `pii`.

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

## Parser rule (v1.0.0)

Documents are normalized to UTF-8/LF. Blank-line separated blocks whose first
line matches `^\d+\.\d+\s` are clauses; titles and preamble are ignored but
still occupy their span. Offsets are Unicode code-point indices, end-exclusive.
`clause_id` is `doc_sha8:start-end`.

## Rebuild and validate

From the repository root:

```bash
python3 corpus/dev/build_index.py
python3 corpus/validate_key.py --split dev
```

`validate_key.py` re-parses in memory and exits nonzero if the committed index,
lock, key or commitment drift from the corpus files, if a keyed clause does not
resolve, if a pair is duplicated, or if a trap pair shares a content token.
On this host the run is approval-gated; do not trust the artifacts until it
prints `VALID`.

## Overlap metric

`lexical_overlap` in the key measures content-word overlap between two clauses:

- lowercase, then tokenize to runs of `[a-z0-9]+`;
- strip the leading section marker (`^\d+\.\d+\s*`) first, because `1.2` and `2.4`
  are structure, not content;
- drop the stopwords listed in `build_index.py`;
- `shared_content_tokens` is the sorted intersection, `jaccard` is
  `|A and B| / |A or B|`.

A trap pair is valid only when `shared_content_tokens` is empty.

## Measurement log

- 2026-12-12, build 1: trap pair T1 reported one shared token, `2`, from the
  section numbers `1.2` and `2.4`. The metric did not yet strip markers.
- 2026-12-12: marker stripping added to `build_index.py`. The corrected value
  is recorded by the next build, which has not run (approval-gated on this
  host).

## Key classes

- `contradiction` - keyed true pair; `expected_edge: contradiction`.
- `hard_negative` - looks contradictory, is not; `expected_edge: none`.
  These are what make recall mean something.
- `precedence_only` - a real relationship of type `precedence`, excluded from
  contradiction scoring but recorded.

## Split policy

The dev key is public. The test split's key is committed only as a hash
(`commitment.txt`) before any test run, and released after winners are
announced. `commitment.txt` for dev is a rehearsal of that protocol.

## Status (2026-12-12)

Index and lock are generated from the final text. `dev_key.json` was generated
before the tokenizer fix that stops section numbers (`1.2` vs `2.4`) counting as
shared keywords; the key and `commitment.txt` need one regeneration and a
`VALID` run before they are trusted. See the measurement log above.
