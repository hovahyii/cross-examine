# Scale split (real US Federal eCFR corpus + embedded enterprise addenda)

The `scale` split tests **Cross-Examine** at true long-context scale (~300K+ tokens in one single Savant HTTP request) across 8 public-domain US Federal regulatory documents from `ecfr.gov` (17 U.S.C. § 105):

- `d1`: 45 CFR Part 164 (HIPAA Security & Privacy)
- `d2`: 32 CFR Part 170 (DoD CMMC Cybersecurity)
- `d3`: 12 CFR Part 1016 (CFPB Regulation P Financial Privacy)
- `d4`: 17 CFR Part 248 (SEC Regulation S-P / S-ID)
- `d5`: 48 CFR Part 15 (FAR Part 15 Contracting by Negotiation)
- `d6`: 48 CFR Part 27 (FAR Part 27 Patents, Data & Copyrights)
- `d7`: 16 CFR Part 314 (FTC Safeguards Rule)
- `d8`: 48 CFR Part 31 (FAR Part 31 Contract Cost Principles)

## Keyed Pairs (12 pairs / 24 addendum clauses)

Embedded at ~20%, 50%, and 80% positions inside the real statutory clauses (separated by tens to hundreds of thousands of tokens):

- **3 `trap_disjoint_vocab` contradictions (`T1`–`T3`)**: 0 shared content tokens.
- **3 standard contradictions (`C4`–`C6`)**: `numeric_mismatch`, `temporal`, `obligation`.
- **4 hard negatives (`HN1`–`HN4`)**: `different_entity`, `superseded`, `equal_value`, `target_vs_measurement`.
- **2 precedence-only (`P1`–`P2`)**: explicit cross-document precedence overrides.

## Pre-registration

`commitment.txt` is generated and committed **before** any `scale-001` Savant API call.

```bash
python3 corpus/scale/fetch_corpus.py
python3 corpus/scale/build_index.py
python3 corpus/validate_key.py --split scale
```
