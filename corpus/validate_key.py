#!/usr/bin/env python3
"""Validate one split: clause index, key resolution and commitment.

Re-runs the split's build in memory (``build_index.py`` is the single parser
implementation) and compares the result with the committed artifacts.

Exit codes: 0 valid, 1 invalid, 2 usage or IO error.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parent


def load_build(split_dir: Path):
    path = split_dir / "build_index.py"
    spec = importlib.util.spec_from_file_location("build_index", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    args = ap.parse_args()
    split_dir = CORPUS_DIR / args.split
    if not split_dir.is_dir():
        print(f"no such split: {split_dir}", file=sys.stderr)
        return 2

    mod = load_build(split_dir)
    built = mod.build_all()
    errors: list[str] = []

    committed_index = (split_dir / "clauses.jsonl").read_bytes()
    if committed_index != built["clauses_jsonl"]:
        errors.append("clauses.jsonl does not match a fresh parse")

    committed_lock = json.loads((split_dir / "lock.json").read_text(encoding="utf-8"))
    if committed_lock != built["lock"]:
        errors.append("lock.json does not match the corpus files")

    committed_key = json.loads((split_dir / "dev_key.json").read_text(encoding="utf-8"))
    if mod.canonical_json(committed_key) != mod.canonical_json(built["key"]):
        errors.append("dev_key.json does not match the pairs spec resolution")

    commitment = dict(
        line.split(": ", 1)
        for line in (split_dir / "commitment.txt").read_text(encoding="utf-8").splitlines()
        if ": " in line
    )
    recomputed = dict(
        line.split(": ", 1) for line in built["commitment"].splitlines() if ": " in line
    )
    for field in ("parser_version", "corpus_sha256", "parse_sha256", "key_sha256"):
        if commitment.get(field) != recomputed.get(field):
            errors.append(
                f"commitment {field} mismatch: "
                f"committed={commitment.get(field)} recomputed={recomputed.get(field)}"
            )

    index = {
        json.loads(line)["clause_id"]
        for line in committed_index.decode("utf-8").splitlines()
        if line
    }
    seen: dict[tuple[str, str], str] = {}
    for p in committed_key["pairs"]:
        for side in ("a", "b"):
            ref = p[side]
            if ref["clause_id"] not in index:
                errors.append(f"{p['pair_id']}: {side} clause {ref['clause_id']} not in index")
        if p["a"]["clause_id"] == p["b"]["clause_id"]:
            errors.append(f"{p['pair_id']}: self pair")
        pair_key = tuple(sorted((p["a"]["clause_id"], p["b"]["clause_id"])))
        if pair_key in seen:
            errors.append(f"{p['pair_id']}: duplicate pair with {seen[pair_key]}")
        seen[pair_key] = p["pair_id"]
        expected = {
            "contradiction": "contradiction",
            "hard_negative": "none",
            "precedence_only": "precedence",
        }[p["class"]]
        if p["expected_edge"] != expected:
            errors.append(
                f"{p['pair_id']}: class {p['class']} requires expected_edge "
                f"{expected}, found {p['expected_edge']}"
            )
        if p["stratum"] == "trap_disjoint_vocab" and p["lexical_overlap"]["shared_content_tokens"]:
            errors.append(
                f"{p['pair_id']}: trap pair shares tokens "
                f"{p['lexical_overlap']['shared_content_tokens']}"
            )

    if errors:
        print("INVALID")
        for e in errors:
            print(f"- {e}")
        return 1
    print(
        f"VALID split={args.split} docs={len(committed_key['docs'])} "
        f"clauses={len(index)} pairs={len(committed_key['pairs'])} "
        f"summary={committed_key['summary']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
