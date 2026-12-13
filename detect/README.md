# detect/ - Savant call and schema validation

The only module allowed to make network calls. `client.py` (not yet written) is
the single egress point; it emits `model_calls` and `http_attempts` into the
ledger, so the counters cannot be assembled after the fact.

## Contracts

| File | Written by | Purpose |
| --- | --- | --- |
| `graph.schema.json` | model response | claims + contradiction edges for one case (schema 1.1.0) |
| `run.schema.json` | harness | one ledger entry per run |
| `validate_graph.py` | us | semantic checks JSON Schema cannot express |

Offsets in both schemas are **Unicode code-point indices** into the normalized
UTF-8/LF document text, not bytes. The same rule applies to `clause_id`
(`doc_sha8:start-end`), so a clause ID is reproducible across machines.

Graph schema 1.1.0 drops `claim.doc_id` (derived from `clause_id` through the
clause index) and `edge.evidence` (the two claims' spans are the evidence).
`claim.span` stays mandatory: citation accuracy is scored on it. The validator
also accepts archived 1.0.0 graphs, which still carry both fields.

The model never emits hashes or counts it cannot compute: `text_sha256` is
resolved from the clause index by the harness, and coverage is computed by the
validator rather than trusted from the response.

## What the validator checks

- every `claim.clause_id` resolves in the parsed clause index
- `claim.doc_id` matches the clause's document, and the span sits inside it
- claim IDs and edge IDs are unique
- edges reference existing claims, never themselves, and are canonically
  ordered (`a_claim < b_claim`)
- `evidence[0]` matches claim A's clause and span; `evidence[1]` matches B's
- no duplicate edges (same unordered pair + type)
- no duplicate claims (same clause, span, subject, predicate)
- per-document coverage: no parsed document is silently dropped

## Usage

```bash
python3 detect/validate_graph.py \
  --graph detect/fixtures/dev-001/graph.valid.json \
  --clauses detect/fixtures/dev-001/clauses.jsonl
```

Exit codes: 0 valid, 1 invalid, 2 usage or IO error.

`check_schemas.py` is the JSON Schema layer (meta-validation plus fixtures
against their schemas). It needs the third-party `jsonschema` package:

```bash
python3 detect/check_schemas.py
```

## Known gaps

- `check_schemas.py` has not been run. The first attempt hit the approval gate
  and timed out with no consent, so the schema files are syntax-linted only.
  One approved run closes this.

## Archived graphs against an expanded index

The archived 31-clause smoke graph must still resolve every claim after the
index grows to 150 clauses. It must not be required to cover documents that
didn't exist when it ran. `--no-coverage` skips only the per-document coverage
gate; every referential, span, uniqueness and evidence check still runs.
Coverage rows are still printed so the gap is visible, not silently omitted.
The default is strict coverage for every new run.

```bash
python3 detect/validate_graph.py \
  --graph detect/out/dev-001.full_context.graph.json \
  --clauses corpus/dev/clauses.jsonl --no-coverage
```

## Legacy artifacts

`detect/out/dev-001.full_context.1.0.0.graph.json` predates the run-id naming
and keeps its path as a recorded exception. The `--no-coverage` regression
command is pinned to it. Every new graph is `detect/out/{run_id}.graph.json`,
so ledger and graph are a bijection.

## Ledger card

The card renders `case: {split}/{case_id}` from `run.schema.json` fields, so the
dev/demo label cannot drift from the ledger it is generated from.
