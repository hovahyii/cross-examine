#!/usr/bin/env python3
"""Build the demo manifest: every on-screen number with its source.

`build_manifest()` returns {"demo": {...}, "test": {...}, "provenance": {...}}.
Nothing is typed by hand: each value is read or computed from a frozen input
under table/, ledger/, detect/out/ or corpus/<split>/ and the provenance block
records the file and JSON pointer it came from.

demo.*  is the dev case shown in the video (demo README namespace rule).
test.*  is the test set shown in the post, alt text and pitch.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo" / "out"

sys.path.insert(0, str(ROOT))
from eval import retrieval, score  # noqa: E402

CONDITIONS = ("full_context", "retrieval_top5", "retrieval_top20", "agentic")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def latest_run(condition, case="dev-001"):
    runs = sorted(ROOT.glob(f"ledger/run-*-{case}-{condition}.json"))
    if not runs:
        raise SystemExit(f"no ledger run for {case}/{condition}")
    return runs[-1]


def humanize(number):
    """4000000 -> '4M', 2134 -> '2.1K', 742 -> '742'."""
    if number < 1000:
        return str(number)
    for unit, size in (("M", 1_000_000), ("K", 1_000)):
        if number >= size:
            text = f"{number / size:.1f}".rstrip("0").rstrip(".")
            return f"{text}{unit}"
    return str(number)


def score_dev():
    key = read_json(ROOT / "corpus/dev/dev_key.json")
    clauses = score.load_clauses(ROOT / "corpus/dev/clauses.jsonl")
    out = {}
    for condition in CONDITIONS:
        graph_path = ROOT / f"detect/out/dev-001.{condition}.graph.json"
        out[condition] = score.score_graph(
            read_json(graph_path), key, clauses,
            graph_path=graph_path, key_path=ROOT / "corpus/dev/dev_key.json")
    return out, clauses


def clause_text(clause):
    """The clause text: slice the source document by the indexed span.

    The index stores only text_sha256, so the slice is verified against it.
    """
    import hashlib
    sources = {}
    for path in sorted((ROOT / "corpus/dev/source").glob("*.txt")):
        doc_id = path.name.split("_", 1)[0]
        sources[doc_id] = path.read_text(encoding="utf-8")
    text = sources[clause["doc_id"]][clause["span"]["start"]:clause["span"]["end"]]
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if digest != clause["text_sha256"]:
        raise SystemExit(f"clause {clause['clause_id']}: span slice does not match text_sha256")
    return text


def trap_overlap(clauses):
    """Shared content tokens of the pre-registered demo trap pair T1."""
    key = read_json(ROOT / "corpus/dev/dev_key.json")
    pair = next(p for p in key["pairs"] if p["pair_id"] == "T1")
    a_text = clause_text(clauses[pair["a"]["clause_id"]])
    b_text = clause_text(clauses[pair["b"]["clause_id"]])
    a = set(retrieval.content_tokens(a_text))
    b = set(retrieval.content_tokens(b_text))
    return sorted(a & b), pair


def best_retrieval(scores, model_calls):
    """Highest recalled positives; ties go to the fewest model calls."""
    ranked = sorted(
        (c for c in CONDITIONS if c != "full_context"),
        key=lambda c: (-(scores[c]["by_class"]["contradiction"]["recalled"]
                         or 0), model_calls[c], c))
    return ranked[0]


def repo_url():
    """origin URL from .git/config (no subprocess: process spawns are gated here)."""
    import configparser
    config = configparser.ConfigParser()
    config.read(ROOT / ".git" / "config", encoding="utf-8")
    url = config.get('remote "origin"', "url")
    return re.sub(r"\.git$", "", url).strip()


def build_manifest():
    prov = {}

    def entry(namespace, name, value, source, pointer, derivation=None):
        key = f"{namespace}.{name}"
        prov[key] = {
            "value": value,
            "source": rel(source) if source else None,
            "pointer": pointer,
        }
        if derivation:
            prov[key]["derivation"] = derivation
        return value

    dev_key = read_json(ROOT / "corpus/dev/dev_key.json")
    dev_scores, dev_clauses = score_dev()
    dev_ledger_path = latest_run("full_context")
    dev_ledger = read_json(dev_ledger_path)

    model_calls = {}
    for condition in CONDITIONS:
        ledger = dev_ledger if condition == "full_context" else read_json(latest_run(condition))
        model_calls[condition] = ledger["counters"]["model_calls"]

    top5_run_id = read_json(latest_run("retrieval_top5"))["run_id"]
    match = re.search(r"retrieval_top(\d+)", top5_run_id)
    if not match:
        raise SystemExit(f"cannot read top-k from run id {top5_run_id!r}")
    top_k = int(match.group(1))
    overlap_tokens, trap_pair = trap_overlap(dev_clauses)

    demo = {}
    demo["doc_count"] = entry(
        "demo", "doc_count", len(dev_key["docs"]),
        ROOT / "corpus/dev/dev_key.json", "docs", "length")
    demo["clause_count"] = entry(
        "demo", "clause_count", sum(d["clauses"] for d in dev_key["docs"]),
        ROOT / "corpus/dev/dev_key.json", "docs[*].clauses", "sum")
    demo["tokens"] = entry(
        "demo", "tokens", dev_ledger["tokens"]["in"],
        dev_ledger_path, "tokens.in")
    demo["case_label"] = entry(
        "demo", "case_label", f"{dev_ledger['split']}/{dev_ledger['case_id']}",
        dev_ledger_path, "split + case_id", "f'{split}/{case_id}'")
    demo["latency_s"] = entry(
        "demo", "latency_s", round(dev_ledger["latency_ms"] / 1000, 1),
        dev_ledger_path, "latency_ms", "round(ms/1000, 1)")
    demo["found"] = entry(
        "demo", "found", dev_scores["full_context"]["by_class"]["contradiction"]["recalled"],
        ROOT / "detect/out/dev-001.full_context.graph.json",
        "by_class.contradiction.recalled (eval/score.py)")
    demo["keyed"] = entry(
        "demo", "keyed", dev_scores["full_context"]["by_class"]["contradiction"]["pairs"],
        ROOT / "corpus/dev/dev_key.json",
        "by_class.contradiction.pairs (eval/score.py)")
    best = best_retrieval(dev_scores, model_calls)
    demo["retrieval_found"] = entry(
        "demo", "retrieval_found",
        dev_scores[best]["by_class"]["contradiction"]["recalled"],
        ROOT / f"detect/out/dev-001.{best}.graph.json",
        "by_class.contradiction.recalled (eval/score.py)",
        f"best retrieval condition = {best} (ties: fewest model calls)")
    demo["trap_overlap"] = entry(
        "demo", "trap_overlap", len(overlap_tokens),
        ROOT / "corpus/dev/dev_key.json",
        f"pairs[{trap_pair['pair_id']}].a/b clause text, content-token intersection",
        f"shared tokens = {overlap_tokens}")
    demo["top_k"] = entry(
        "demo", "top_k", top_k, latest_run("retrieval_top5"),
        "run_id: retrieval_top<k>", "parsed from the run id")
    demo["name"] = entry(
        "demo", "name", (ROOT / "demo/name.txt").read_text(encoding="utf-8").strip(),
        ROOT / "demo/name.txt", "whole file")
    url = repo_url()
    demo["repo_url"] = entry("demo", "repo_url", url, ROOT / ".git/config",
                             "remote.origin.url", "git remote get-url origin")

    summary = read_json(ROOT / "table/summary.json")
    table_manifest = read_json(ROOT / "table/manifest.json")
    full_ledger_path = ROOT / "ledger" / (table_manifest["runs"]["full_context"] + ".json")
    full_ledger = read_json(full_ledger_path)
    full_score_path = ROOT / "table/scores/full_context.json"
    full_score = read_json(full_score_path)["score"]

    test = {}
    test["doc_count"] = entry(
        "test", "doc_count", len(full_ledger["coverage"]),
        full_ledger_path, "coverage", "length")
    test["tokens"] = entry(
        "test", "tokens", full_ledger["tokens"]["in"],
        full_ledger_path, "tokens.in")
    test["tokens_human"] = entry(
        "test", "tokens_human", humanize(full_ledger["tokens"]["in"]),
        full_ledger_path, "tokens.in", "humanize()")
    test["case_label"] = entry(
        "test", "case_label", f"{full_ledger['split']}/{full_ledger['case_id']}",
        full_ledger_path, "split + case_id", "f'{split}/{case_id}'")
    test["found"] = entry(
        "test", "found", full_score["by_class"]["contradiction"]["recalled"],
        full_score_path, "score.by_class.contradiction.recalled")
    test["keyed"] = entry(
        "test", "keyed", full_score["by_class"]["contradiction"]["pairs"],
        full_score_path, "score.by_class.contradiction.pairs")
    test_best = sorted(
        (c for c in CONDITIONS if c != "full_context"),
        key=lambda c: (-(read_json(ROOT / f"table/scores/{c}.json")
                         ["score"]["by_class"]["contradiction"]["recalled"] or 0),
                       summary["conditions"][c]["model_calls"], c))[0]
    test["retrieval_found"] = entry(
        "test", "retrieval_found",
        read_json(ROOT / f"table/scores/{test_best}.json")
        ["score"]["by_class"]["contradiction"]["recalled"],
        ROOT / f"table/scores/{test_best}.json",
        "score.by_class.contradiction.recalled",
        f"best retrieval condition = {test_best} (ties: fewest model calls)")
    test["repo_url"] = entry(
        "test", "repo_url", url, ROOT / ".git/config", "remote.origin.url",
        "git remote get-url origin")

    return {
        "meta": {
            "generated_by": "demo/build_manifest.py",
            "project": "Cross-Examine",
            "namespace_rule": "demo.* = dev case (video); test.* = test set (post/alt/pitch)",
        },
        "demo": demo,
        "test": test,
        "provenance": prov,
    }


def main():
    manifest = build_manifest()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    for namespace in ("demo", "test"):
        print(f"[{namespace}]")
        for name, value in manifest[namespace].items():
            print(f"  {name:<18} {value!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
