# Demo trap-pair selection (pre-registration)

Filled in **before** the first run of the demo case, then committed. The
commit timestamp is the evidence that the pair was chosen for legibility, not
because it worked.

- Pair (clause ids): `f64d492f:135-286` (d1 section 1.2) <-> `ab32f08a:219-290` (d2 section 2.4)
- Documents: d1 Master Services Agreement; d2 Service Level Schedule
- Shared keywords: _pending re-measurement_ (see Measurement log; the metric is
  defined in `corpus/dev/README.md`)
- Top-k retrieval returns both clauses: _pending retriever_ (measured across
  the embedding model set, must be never)
- Why a human sees it in ten seconds: ten business days is at least two weeks
  of notice before maintenance, while the schedule promises forty-eight hours
  for the same event. Same subject, opposite commitments, and the clauses use
  synonymous vocabulary (`planned maintenance` vs `routine upkeep`) rather than
  shared words.
- Chosen by / date: @probator, 2026-12-12

If the case fails schema validation on the first run, it stays the smoke case
and a fresh case is used for the video. This pair is not re-chosen after a run.

## Measurement log

- 2026-12-12, build 1: `shared_content_tokens = ["2"]`, jaccard 0.0417. The
  tokenizer did not strip section markers, so `1.2` and `2.4` counted as a
  shared keyword. Recorded, not discarded.
- 2026-12-12: section markers are structure, not content; `build_index.py` now
  strips `^\d+\.\d+\s*` before tokenizing.
- Pending: build 2 records the corrected value. Not run: the command hit the
  approval gate with no consent on this host, and the runtime's no-consent rule
  outranks the request. The clause ids above are unaffected; only the overlap
  field and the key/commitment hashes change.
