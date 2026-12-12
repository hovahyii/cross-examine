# Cross-Examine (working name)

A corpus-to-contradiction-graph tool built for The Contextmaxxing Competition
(Subquadratic, deadline Dec 15, 2026 11:59pm PT).

Drop a document corpus in. Savant reads the whole corpus in **one request** and
returns a graph of claims that contradict each other, each edge cited to two
spans in two documents. No chunking, no retrieval, no search box.

The repo also contains the ablation: the identical task under best-effort
retrieval (clause-level chunks, reranker, top-5/top-20, agentic multi-hop)
versus full context, scored on trap-pair recall, false-edge rate and citation
accuracy.

## Status

Pre-smoke skeleton. The first milestone is one end-to-end dev case:
corpus -> single Savant request -> schema-valid graph JSON -> ledger entry.
UI, video and Story mode are speculative until that smoke passes.

## Layout

| Directory | Responsibility |
| --- | --- |
| `corpus/` | fetch scripts, hashes, license lock file |
| `ingest/` | deterministic parser -> clause JSONL |
| `prompt/` | single-request builder + token counter |
| `detect/` | Savant call + schema validation |
| `graph/` | client-only graph rendering |
| `eval/` | scoring, adjudication CLI |
| `ledger/` | one JSON per run |
| `table/` | frozen results table + manifest |
| `demo/` | beats.yaml + renderer |
| `submission/` | rules checklist, frozen/receipt hashes |

Every number in this README must come from `table/` or `ledger/`, never from
prose.

## Open decisions

- Name: Cross-Examine vs Contradiction Map
- Corpus: authored CC0 core vs sourced public documents
