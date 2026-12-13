#!/usr/bin/env python3
"""Semantic validator for Cross-Examine graph output.

JSON Schema (graph.schema.json) checks shape. This script checks what a schema
cannot express:

  - every claim.clause_id resolves in the parsed clause index
  - claim spans sit inside their clause (and claim.doc_id, when a 1.0.0 graph
    still carries it, matches the clause's document)
  - claim IDs and edge IDs are unique
  - edges reference existing claims, are not self-edges, and are canonically
    ordered (a_claim < b_claim, zero-padded IDs make lexicographic order stable)
  - evidence entries, when present (1.0.0 graphs), match the claims they cite
  - no duplicate edges (same unordered claim pair + type)
  - no duplicate claims (same clause, span, subject, predicate)
  - per-document coverage: no parsed document is silently dropped

Both schema versions are accepted: 1.1.0 drops claim.doc_id and edge.evidence,
1.0.0 graphs stay valid for archived runs.

Exit codes: 0 valid, 1 invalid, 2 usage or IO error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

CLAIM_ID_RE = r"c-\d{4,6}"
EDGE_ID_RE = r"e-\d{4,6}"
SUPPORTED_VERSIONS = ("1.0.0", "1.1.0")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def load_clauses(path: Path) -> tuple[dict[str, dict], list[str]]:
    """Load the parsed clause index (JSONL) into clause_id -> clause."""
    clauses: dict[str, dict] = {}
    errors: list[str] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for line_no, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"clauses line {line_no}: invalid JSON: {exc}")
                continue
            if not isinstance(record, dict):
                errors.append(f"clauses line {line_no}: not an object")
                continue
            clause_id = record.get("clause_id")
            doc_id = record.get("doc_id")
            span = record.get("span") or {}
            start, end = span.get("start"), span.get("end")
            if not isinstance(clause_id, str) or not clause_id:
                errors.append(f"clauses line {line_no}: missing clause_id")
                continue
            if clause_id in clauses:
                errors.append(f"clauses line {line_no}: duplicate clause_id {clause_id}")
                continue
            if not isinstance(doc_id, str) or not doc_id:
                errors.append(f"clauses line {line_no} ({clause_id}): missing doc_id")
                continue
            if not (_is_int(start) and _is_int(end) and 0 <= start < end):
                errors.append(f"clauses line {line_no} ({clause_id}): invalid span {span!r}")
                continue
            clauses[clause_id] = {
                "clause_id": clause_id,
                "doc_id": doc_id,
                "start": start,
                "end": end,
            }
    return clauses, errors


def validate(
    graph: dict, clauses: dict[str, dict], check_coverage: bool = True
) -> tuple[list[str], list[tuple]]:
    errors: list[str] = []

    version = graph.get("schema_version")
    if version not in SUPPORTED_VERSIONS:
        errors.append(
            f"schema_version must be one of {SUPPORTED_VERSIONS}, found {version!r}"
        )
    case_id = graph.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        errors.append("case_id missing or not a string")

    claims = graph.get("claims")
    edges = graph.get("edges")
    if not isinstance(claims, list):
        errors.append("claims must be an array")
        claims = []
    if not isinstance(edges, list):
        errors.append("edges must be an array")
        edges = []

    claim_by_id: dict[str, dict] = {}
    claim_signatures: Counter = Counter()

    for index, claim in enumerate(claims):
        where = f"claims[{index}]"
        if not isinstance(claim, dict):
            errors.append(f"{where}: not an object")
            continue
        claim_id = claim.get("claim_id")
        if not isinstance(claim_id, str) or not re.fullmatch(CLAIM_ID_RE, claim_id):
            errors.append(f"{where}: invalid claim_id {claim_id!r}")
            continue
        if claim_id in claim_by_id:
            errors.append(f"{where}: duplicate claim_id {claim_id}")
        else:
            claim_by_id[claim_id] = claim

        clause_id = claim.get("clause_id")
        clause = clauses.get(clause_id)
        span = claim.get("span") or {}
        start, end = span.get("start"), span.get("end")

        if clause is None:
            errors.append(f"{where} ({claim_id}): clause_id {clause_id!r} not in clause index")
        else:
            claim_doc = claim.get("doc_id")
            if claim_doc is not None and claim_doc != clause["doc_id"]:
                errors.append(
                    f"{where} ({claim_id}): doc_id {claim_doc!r} "
                    f"!= clause document {clause['doc_id']!r}"
                )
            if not (_is_int(start) and _is_int(end) and 0 <= start < end):
                errors.append(f"{where} ({claim_id}): invalid span {span!r}")
            elif not (clause["start"] <= start and end <= clause["end"]):
                errors.append(
                    f"{where} ({claim_id}): span {start}-{end} outside "
                    f"clause {clause['start']}-{clause['end']}"
                )

        signature = (
            clause_id,
            start,
            end,
            str(claim.get("subject", "")).strip().lower(),
            str(claim.get("predicate", "")).strip().lower(),
        )
        claim_signatures[signature] += 1

    for signature, count in sorted(claim_signatures.items(), key=lambda item: str(item[0])):
        if count > 1:
            errors.append(f"duplicate claim signature {signature} x{count}")

    edge_by_id: dict[str, dict] = {}
    edge_keys: Counter = Counter()

    for index, edge in enumerate(edges):
        where = f"edges[{index}]"
        if not isinstance(edge, dict):
            errors.append(f"{where}: not an object")
            continue
        edge_id = edge.get("edge_id")
        if not isinstance(edge_id, str) or not re.fullmatch(EDGE_ID_RE, edge_id):
            errors.append(f"{where}: invalid edge_id {edge_id!r}")
            continue
        if edge_id in edge_by_id:
            errors.append(f"{where}: duplicate edge_id {edge_id}")
        else:
            edge_by_id[edge_id] = edge

        a_id, b_id = edge.get("a_claim"), edge.get("b_claim")
        claim_a, claim_b = claim_by_id.get(a_id), claim_by_id.get(b_id)
        if claim_a is None:
            errors.append(f"{where} ({edge_id}): a_claim {a_id!r} does not exist")
        if claim_b is None:
            errors.append(f"{where} ({edge_id}): b_claim {b_id!r} does not exist")
        if isinstance(a_id, str) and a_id == b_id:
            errors.append(f"{where} ({edge_id}): self-edge on {a_id}")
        elif isinstance(a_id, str) and isinstance(b_id, str) and a_id > b_id:
            errors.append(f"{where} ({edge_id}): non-canonical order {a_id} > {b_id}")

        evidence = edge.get("evidence")
        if evidence is not None:
            if not isinstance(evidence, list) or len(evidence) != 2:
                errors.append(f"{where} ({edge_id}): evidence must have exactly 2 entries")
            else:
                for position, (entry, claim) in enumerate(zip(evidence, (claim_a, claim_b))):
                    if claim is None:
                        continue
                    if not isinstance(entry, dict):
                        errors.append(f"{where} ({edge_id}): evidence[{position}] is not an object")
                        continue
                    if entry.get("clause_id") != claim.get("clause_id"):
                        errors.append(
                            f"{where} ({edge_id}): evidence[{position}].clause_id "
                            f"{entry.get('clause_id')!r} != claim clause {claim.get('clause_id')!r}"
                        )
                    entry_span = entry.get("span") or {}
                    claim_span = claim.get("span") or {}
                    if (
                        entry_span.get("start") != claim_span.get("start")
                        or entry_span.get("end") != claim_span.get("end")
                    ):
                        errors.append(
                            f"{where} ({edge_id}): evidence[{position}].span "
                            f"{entry_span!r} != claim span {claim_span!r}"
                        )

        if isinstance(a_id, str) and isinstance(b_id, str) and a_id != b_id:
            edge_keys[(min(a_id, b_id), max(a_id, b_id), edge.get("type"))] += 1

    for key, count in sorted(edge_keys.items(), key=lambda item: str(item[0])):
        if count > 1:
            errors.append(f"duplicate edge {key} x{count}")

    document_clauses = Counter(clause["doc_id"] for clause in clauses.values())
    document_claims = Counter(
        clauses[claim["clause_id"]]["doc_id"]
        for claim in claims
        if isinstance(claim.get("clause_id"), str) and claim["clause_id"] in clauses
    )
    coverage = []
    for doc_id in sorted(document_clauses):
        claims_returned = document_claims.get(doc_id, 0)
        complete = claims_returned > 0
        coverage.append((doc_id, document_clauses[doc_id], claims_returned, complete))
        if not complete and check_coverage:
            errors.append(
                f"coverage: document {doc_id!r} has {document_clauses[doc_id]} "
                f"clauses and 0 claims"
            )

    return errors, coverage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a Cross-Examine graph against its clause index.")
    parser.add_argument("--graph", required=True, type=Path)
    parser.add_argument("--clauses", required=True, type=Path)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument(
        "--no-coverage",
        action="store_true",
        help="Skip the per-document coverage gate (for archived graphs checked against an expanded index).",
    )
    args = parser.parse_args(argv)

    try:
        clauses, clause_errors = load_clauses(args.clauses)
    except OSError as exc:
        print(f"error: cannot read clauses: {exc}", file=sys.stderr)
        return 2
    try:
        graph = json.loads(args.graph.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"error: cannot read graph: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: graph is not valid JSON: {exc}", file=sys.stderr)
        return 1

    if not isinstance(graph, dict):
        print("error: graph must be a JSON object", file=sys.stderr)
        return 1

    errors, coverage = validate(graph, clauses, check_coverage=not args.no_coverage)
    errors = clause_errors + errors

    if not args.quiet:
        print(
            f"graph: {graph.get('case_id', '<missing>')}  "
            f"version={graph.get('schema_version', '<missing>')}  "
            f"claims={len(graph.get('claims') or [])}  edges={len(graph.get('edges') or [])}"
        )
        for doc_id, clauses_parsed, claims_returned, complete in coverage:
            status = "ok" if complete else "MISSING"
            print(f"  {doc_id}: {clauses_parsed} clauses, {claims_returned} claims  {status}")

    if errors:
        print(f"INVALID: {len(errors)} error(s)")
        for error in errors:
            print(f"  ERROR: {error}")
        return 1

    print("VALID")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
