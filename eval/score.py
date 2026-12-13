#!/usr/bin/env python3
"""Score one graph JSON against one key (the corpus/<split>/dev_key.json format).

Pre-registered metrics (docs/DECISIONS.md, eval/README.md):

pair recall
    Order-insensitive clause-id set match: a keyed positive pair
    (contradiction or precedence_only) is recalled when any predicted edge
    connects its two clauses, whatever the predicted type. Reported overall
    and per class and per keyed stratum. hard_negative pairs have nothing to
    recall; they are reported as specificity (1 - false-positive rate).

adjudicated precision
    Every predicted edge is adjudicated against the key: accepted only when
    its clause pair is keyed and the key's expected edge type equals the
    predicted type. Unkeyed edges and edges on hard-negative pairs are
    rejected. precision = accepted / predicted.

citation accuracy
    Every predicted edge whose two claims cite clause ids that exist in the
    clause index and whose spans equal the indexed clause spans is accurate.
    accuracy = accurate / predicted.

Usage:
  python3 eval/score.py --graph detect/out/dev-001.retrieval_top5.graph.json \
      --key corpus/dev/dev_key.json
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def pair_of(a, b):
    return tuple(sorted((a, b)))


def load_clauses(path):
    clauses = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        clauses[record["clause_id"]] = record
    return clauses


def ratio(num, den):
    return round(num / den, 6) if den else None


def score_graph(graph, key, clauses, graph_path=None, key_path=None):
    claims = {}
    for claim in graph.get("claims") or []:
        if isinstance(claim, dict) and isinstance(claim.get("claim_id"), str):
            claims[claim["claim_id"]] = claim
    edges = [e for e in (graph.get("edges") or []) if isinstance(e, dict)]

    predicted = []
    for edge in edges:
        claim_a = claims.get(edge.get("a_claim"))
        claim_b = claims.get(edge.get("b_claim"))
        clause_a = claim_a.get("clause_id") if claim_a else None
        clause_b = claim_b.get("clause_id") if claim_b else None
        predicted.append({
            "edge_id": edge.get("edge_id"),
            "type": edge.get("type"),
            "pair": pair_of(clause_a, clause_b) if clause_a and clause_b else None,
            "claim_a": claim_a,
            "claim_b": claim_b,
        })

    predicted_pairs = {p["pair"] for p in predicted if p["pair"]}
    keyed_pairs = {
        pair_of(p["a"]["clause_id"], p["b"]["clause_id"]): p for p in key["pairs"]
    }

    positives = [p for p in key["pairs"] if p["expected_edge"] != "none"]
    negatives = [p for p in key["pairs"] if p["expected_edge"] == "none"]

    recalled = [p for p in positives
                if pair_of(p["a"]["clause_id"], p["b"]["clause_id"]) in predicted_pairs]
    type_matched = [
        p for p in positives
        if any(pred["pair"] == pair_of(p["a"]["clause_id"], p["b"]["clause_id"])
               and pred["type"] == p["expected_edge"] for pred in predicted)
    ]
    false_positives = [p for p in negatives
                       if pair_of(p["a"]["clause_id"], p["b"]["clause_id"]) in predicted_pairs]

    accepted = [p for p in predicted
                if p["pair"] in keyed_pairs
                and keyed_pairs[p["pair"]]["expected_edge"] == p["type"]]
    rejected = [p for p in predicted if p not in accepted]

    accurate = []
    for pred in predicted:
        ok = True
        for claim in (pred["claim_a"], pred["claim_b"]):
            if not claim:
                ok = False
                break
            clause = clauses.get(claim.get("clause_id"))
            span = claim.get("span") or {}
            if clause is None:
                ok = False
                break
            indexed = clause.get("span") or {}
            if span.get("start") != indexed.get("start") \
                    or span.get("end") != indexed.get("end"):
                ok = False
                break
        if ok:
            accurate.append(pred)

    def group(pairs):
        matched = [p for p in pairs
                   if pair_of(p["a"]["clause_id"], p["b"]["clause_id"]) in predicted_pairs]
        return {
            "pairs": len(pairs),
            "recalled": len(matched),
            "pair_recall": ratio(len(matched), len(pairs)),
            "misses": [p["pair_id"] for p in pairs if p not in matched],
        }

    def class_stats(members):
        if members[0]["class"] == "hard_negative":
            fp = [p for p in members
                  if pair_of(p["a"]["clause_id"], p["b"]["clause_id"]) in predicted_pairs]
            return {
                "pairs": len(members),
                "false_positives": len(fp),
                "specificity": ratio(len(members) - len(fp), len(members)),
                "false_positive_ids": [p["pair_id"] for p in fp],
            }
        return group(members)

    by_class = {
        cls: class_stats([p for p in key["pairs"] if p["class"] == cls])
        for cls in sorted({p["class"] for p in key["pairs"]})
    }

    by_stratum = {}
    for stratum in sorted({p["stratum"] for p in key["pairs"]}):
        members = [p for p in key["pairs"] if p["stratum"] == stratum]
        by_stratum[stratum] = {"class": members[0]["class"], **class_stats(members)}

    return {
        "graph": str(graph_path) if graph_path else None,
        "key": str(key_path) if key_path else None,
        "split": key.get("split"),
        "counts": {
            "claims": len(claims),
            "predicted_edges": len(predicted),
            "keyed_pairs": len(key["pairs"]),
            "positive_pairs": len(positives),
            "hard_negative_pairs": len(negatives),
        },
        "overall": {
            "pair_recall": ratio(len(recalled), len(positives)),
            "pair_recall_type_matched": ratio(len(type_matched), len(positives)),
            "adjudicated_precision": ratio(len(accepted), len(predicted)),
            "citation_accuracy": ratio(len(accurate), len(predicted)),
            "hard_negative_specificity": ratio(len(negatives) - len(false_positives),
                                              len(negatives)),
        },
        "by_class": by_class,
        "by_stratum": by_stratum,
        "misses": [p["pair_id"] for p in positives if p not in recalled],
        "false_positive_pairs": [p["pair_id"] for p in false_positives],
        "accepted_edges": [p["edge_id"] for p in accepted],
        "rejected_edges": [p["edge_id"] for p in rejected],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score a Cross-Examine graph against its key.")
    ap.add_argument("--graph", required=True, type=Path)
    ap.add_argument("--key", required=True, type=Path)
    ap.add_argument("--clauses", type=Path,
                    help="clause index (default: corpus/<split>/clauses.jsonl next to the key)")
    ap.add_argument("--out", type=Path, help="also write the score JSON here")
    args = ap.parse_args(argv)

    try:
        graph = json.loads(args.graph.read_text(encoding="utf-8"))
        key = json.loads(args.key.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON: {exc}", file=sys.stderr)
        return 1

    clauses_path = args.clauses or (args.key.parent / "clauses.jsonl")
    try:
        clauses = load_clauses(clauses_path)
    except OSError as exc:
        print(f"error: cannot read clauses: {exc}", file=sys.stderr)
        return 2

    result = score_graph(graph, key, clauses, args.graph, args.key)
    result["clauses"] = str(clauses_path)
    text = json.dumps(result, indent=2, sort_keys=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
