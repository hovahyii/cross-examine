#!/usr/bin/env python3
"""Freeze the test-split ablation table from ledger/ + eval/.

Every number in table/ is derived from committed ledger entries, the graph
files they name and the pre-registered key; nothing is typed by hand. The
script refuses to freeze when a condition is missing, duplicated, has no
matching case, or when the key commitment no longer matches the corpus.

Files written under table/:

  scores/<condition>.json   full score result per condition, with the
                            ledger/graph hashes it was computed from
  summary.json              headline metrics per condition
  summary.csv               the same rows as CSV
  by_stratum.json           per-keyed-stratum metrics per condition
  by_stratum.csv            the same rows as CSV
  manifest.json             conditions, case ids, file hashes, code commit,
                            model id, run date, failures and warnings

`--check` regenerates the table in a temporary directory from ledger/ alone and
compares every hash against the committed manifest, and re-hashes the files on
disk against it; it exits nonzero on any mismatch.

Usage:
  python3 eval/freeze.py            # write table/
  python3 eval/freeze.py --check    # verify the frozen table
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

import score as scorer  # noqa: E402

CONDITIONS = ["full_context", "retrieval_top5", "retrieval_top20", "agentic"]
STATIC_CONDITIONS = {"full_context", "retrieval_top5", "retrieval_top20"}
CODE_FILES = [
    "eval/freeze.py",
    "eval/run_condition.py",
    "eval/score.py",
    "eval/retrieval.py",
    "eval/prompts/agentic_control.txt",
    "detect/client.py",
    "prompt/build_prompt.py",
    "prompt/template.txt",
    "scripts/run_with_env.py",
]

SUMMARY_COLUMNS = [
    "condition", "case_id", "run_id", "model_calls", "http_attempts",
    "tokens_in", "tokens_out", "latency_ms", "validation_valid", "claims",
    "predicted_edges", "pair_recall", "pair_recall_type_matched",
    "adjudicated_precision", "citation_accuracy", "hard_negative_specificity",
]
STRATUM_COLUMNS = [
    "condition", "stratum", "class", "pairs", "recalled", "pair_recall",
    "false_positives", "specificity",
]


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def rel(path):
    """Stable POSIX-style path relative to the repository root."""
    return str(Path(path).resolve().relative_to(ROOT)).replace("\\", "/")


def dump_json(obj):
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if any(ch in text for ch in ',"\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def csv_text(columns, rows):
    lines = [",".join(columns)]
    lines.extend(",".join(csv_cell(row.get(column)) for column in columns) for row in rows)
    return "\n".join(lines) + "\n"


def commitment_state(split="test"):
    """Provenance for the pre-registered key (sha256-v1 protocol)."""
    split_dir = ROOT / "corpus" / split
    commitment_path = split_dir / "commitment.txt"
    state = {
        "commitment_file": rel(commitment_path),
        "commitment_file_sha256": sha256_file(commitment_path),
        "key_file": rel(split_dir / "dev_key.json"),
        "key_sha256": None,
        "committed_key_sha256": None,
        "key_matches": False,
        "index_matches": False,
    }
    if not commitment_path.is_file():
        return state
    commitment = dict(
        line.split(": ", 1)
        for line in commitment_path.read_text(encoding="utf-8").splitlines()
        if ": " in line
    )
    key = json.loads((split_dir / "dev_key.json").read_text(encoding="utf-8"))
    canonical = json.dumps(key, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")
    state["key_sha256"] = sha256_bytes(canonical)
    state["committed_key_sha256"] = commitment.get("key_sha256")
    state["key_matches"] = state["key_sha256"] == state["committed_key_sha256"]
    state["index_matches"] = (
        sha256_file(split_dir / "clauses.jsonl") == commitment.get("parse_sha256"))
    return state


def collect_runs(split="test"):
    """Successful split ledger entries grouped by condition, plus failures."""
    runs = {}
    for path in sorted((ROOT / "ledger").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("split") != split:
            continue
        runs.setdefault(record.get("condition"), []).append((path, record))

    failures = []
    failed_dir = ROOT / "ledger" / "failed"
    if failed_dir.is_dir():
        for path in sorted(failed_dir.glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("split") != split:
                continue
            failures.append({
                "file": rel(path),
                "run_id": record.get("run_id"),
                "condition": record.get("condition"),
                "error": record.get("error"),
            })
    return runs, failures


def check_runs(runs):
    """Return (problems, case_ids). Every condition once, on the same case."""
    problems = []
    case_ids = set()
    for condition in CONDITIONS:
        entries = runs.get(condition, [])
        if not entries:
            problems.append(f"missing condition in ledger/: {condition}")
        elif len(entries) > 1:
            problems.append(
                f"duplicate ledger entries for {condition}: "
                + ", ".join(rel(path) for path, _ in entries))
        else:
            case_ids.add(entries[0][1].get("case_id"))
    extra = sorted(set(runs) - set(CONDITIONS))
    if extra:
        problems.append(f"unexpected conditions in ledger/: {extra}")
    if len(case_ids) != 1:
        problems.append(f"expected exactly one test case id, found {sorted(case_ids)}")
    return problems, sorted(case_ids)


def score_run(path, record):
    graph_path = ROOT / record["graph_file"]
    if not graph_path.is_file():
        raise SystemExit(f"missing graph file for {record['run_id']}: {record['graph_file']}")
    split_dir = ROOT / "corpus" / record["split"]
    clauses = scorer.load_clauses(split_dir / "clauses.jsonl")
    key = json.loads((split_dir / "dev_key.json").read_text(encoding="utf-8"))
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    result = scorer.score_graph(
        graph, key, clauses,
        graph_path=rel(graph_path),
        key_path=rel(split_dir / "dev_key.json"),
    )
    return graph_path, result


def build_table_data(code_commit=None, split="test"):
    """Compute every table file's text from ledger/ alone; return {relpath: text}."""
    runs, failures = collect_runs(split)
    problems, case_ids = check_runs(runs)
    commitment = commitment_state(split)
    if not commitment["key_matches"]:
        problems.append(
            f"{split} key does not match commitment.txt "
            f"(committed={commitment['committed_key_sha256']} "
            f"recomputed={commitment['key_sha256']})")
    if not commitment["index_matches"]:
        problems.append(f"corpus/{split}/clauses.jsonl does not match commitment.txt parse_sha256")
    if problems:
        raise SystemExit("FREEZE_REFUSED:\n- " + "\n- ".join(problems))

    outputs = {}
    summary_rows = []
    stratum_rows = []
    stratum_all = {}
    run_ids = {}
    model = None
    finished_at = []
    ledger_files = {}
    warnings = []

    for condition in CONDITIONS:
        path, record = runs[condition][0]
        run_ids[condition] = record["run_id"]
        ledger_files[rel(path)] = sha256_file(path)
        model_record = record.get("model") or {}
        if model is None:
            model = model_record
        elif model_record != model:
            warnings.append(f"model differs for {condition}: {model_record} vs {model}")
        finished_at.append(record.get("finished_at") or "")
        counters = record.get("counters") or {}
        if counters.get("model_calls", 0) < 1:
            warnings.append(f"{condition}: ledger records no model call")
        if condition in STATIC_CONDITIONS and counters.get("model_calls") != 1:
            warnings.append(
                f"{condition}: model_calls={counters.get('model_calls')} (expected 1; "
                "a retry must be disclosed)")
        if record.get("http_status") != 200:
            warnings.append(f"{condition}: http_status={record.get('http_status')}")
        if not (record.get("validation") or {}).get("valid"):
            warnings.append(f"{condition}: graph failed schema validation")

        graph_path, result = score_run(path, record)
        score_record = {
            "run_id": record["run_id"],
            "condition": condition,
            "split": record["split"],
            "case_id": record["case_id"],
            "ledger": rel(path),
            "ledger_sha256": sha256_file(path),
            "graph": rel(graph_path),
            "graph_sha256": sha256_file(graph_path),
            "model": model_record,
            "counters": {
                "model_calls": counters.get("model_calls"),
                "http_attempts": counters.get("http_attempts"),
            },
            "tokens": record.get("tokens"),
            "latency_ms": record.get("latency_ms"),
            "http_status": record.get("http_status"),
            "validation": record.get("validation"),
            "score": result,
        }
        outputs[f"scores/{condition}.json"] = dump_json(score_record)

        overall = result["overall"]
        summary_rows.append({
            "condition": condition,
            "case_id": record["case_id"],
            "run_id": record["run_id"],
            "model_calls": counters.get("model_calls"),
            "http_attempts": counters.get("http_attempts"),
            "tokens_in": (record.get("tokens") or {}).get("in"),
            "tokens_out": (record.get("tokens") or {}).get("out"),
            "latency_ms": record.get("latency_ms"),
            "validation_valid": (record.get("validation") or {}).get("valid"),
            "claims": (result.get("counts") or {}).get("claims"),
            "predicted_edges": (result.get("counts") or {}).get("predicted_edges"),
            "pair_recall": overall.get("pair_recall"),
            "pair_recall_type_matched": overall.get("pair_recall_type_matched"),
            "adjudicated_precision": overall.get("adjudicated_precision"),
            "citation_accuracy": overall.get("citation_accuracy"),
            "hard_negative_specificity": overall.get("hard_negative_specificity"),
        })
        stratum_all[condition] = result.get("by_stratum") or {}
        for stratum, stats in sorted(stratum_all[condition].items()):
            stratum_rows.append({"condition": condition, "stratum": stratum, **stats})

    outputs["summary.json"] = dump_json({
        "split": split,
        "case_ids": case_ids,
        "conditions": {row["condition"]: row for row in summary_rows},
    })
    outputs["summary.csv"] = csv_text(SUMMARY_COLUMNS, summary_rows)
    outputs["by_stratum.json"] = dump_json(stratum_all)
    outputs["by_stratum.csv"] = csv_text(STRATUM_COLUMNS, stratum_rows)

    if code_commit is None:
        code_commit = "unknown"
        try:
            proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                  capture_output=True, text=True)
            if proc.returncode == 0:
                code_commit = proc.stdout.strip()
            else:
                warnings.append(f"git rev-parse failed: {proc.stderr.strip()}")
        except OSError as exc:
            warnings.append(f"git unavailable: {exc}")

    manifest = {
        "schema_version": "1.0.0",
        "split": split,
        "case_ids": case_ids,
        "conditions": CONDITIONS,
        "model": model,
        "date": max(finished_at)[:10],
        "latest_run_finished_at": max(finished_at),
        "runs": run_ids,
        "ledger_files": ledger_files,
        "commitment": commitment,
        "code_commit": code_commit,
        "code_files": {name: sha256_file(ROOT / name)
                       for name in CODE_FILES if (ROOT / name).is_file()},
        "failures": failures,
        "warnings": warnings,
        "files": {name: sha256_bytes(text.encode("utf-8"))
                  for name, text in outputs.items()},
    }
    return outputs, manifest


def write_table(out_dir, code_commit=None, split="test"):
    outputs, manifest = build_table_data(code_commit, split=split)
    for name, text in outputs.items():
        path = Path(out_dir) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    manifest_path = Path(out_dir) / "manifest.json"
    manifest_path.write_text(dump_json(manifest), encoding="utf-8", newline="\n")
    return manifest


def check_table(table_dir=None, split="test"):
    table_dir = Path(table_dir) if table_dir else ROOT / "table"
    manifest_path = table_dir / "manifest.json"
    if not manifest_path.is_file():
        print(f"TABLE_CHECK FAILED: {table_dir}/manifest.json is missing")
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = manifest.get("files") or {}

    ok = True
    for name, expected_sha in sorted(expected.items()):
        path = table_dir / name
        if not path.is_file():
            print(f"MISSING {name}")
            ok = False
            continue
        actual = sha256_file(path)
        if actual != expected_sha:
            print(f"ON_DISK_MISMATCH {name}: manifest={expected_sha} actual={actual}")
            ok = False
    on_disk = {
        rel_from(table_dir, path)
        for path in table_dir.rglob("*")
        if path.is_file()
        and (split != "test" or not rel_from(table_dir, path).startswith("scale/"))
    }
    extra = sorted(on_disk - set(expected) - {"manifest.json"})
    if extra:
        print(f"UNEXPECTED_FILES {extra}")
        ok = False

    with tempfile.TemporaryDirectory(prefix="table-check-") as tmp:
        regenerated = write_table(tmp, split=split)
        for name in sorted(set(expected) | set(regenerated["files"])):
            want = expected.get(name)
            got = regenerated["files"].get(name)
            if want != got:
                print(f"NOT_REPRODUCIBLE {name}: manifest={want} regenerated={got}")
                ok = False

    print("TABLE_CHECK OK" if ok else "TABLE_CHECK FAILED")
    return 0 if ok else 1


def rel_from(base, path):
    return str(Path(path).resolve().relative_to(Path(base).resolve())).replace("\\", "/")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Freeze an ablation table from ledger/ + eval/.")
    ap.add_argument("--check", action="store_true",
                    help="verify table against ledger/ by regeneration")
    ap.add_argument("--split", default="test", choices=["test", "scale"])
    ap.add_argument("--out-dir", default="table",
                    help="output directory relative to repo root (default: table)")
    ap.add_argument("--code-commit",
                    help="commit hash to record in the manifest (default: git rev-parse HEAD)")
    args = ap.parse_args(argv)
    out_dir = ROOT / args.out_dir
    if args.check:
        return check_table(out_dir, split=args.split)
    manifest = write_table(out_dir, args.code_commit, split=args.split)
    print(json.dumps({
        "table": args.out_dir.rstrip("/") + "/",
        "conditions": manifest["conditions"],
        "case_ids": manifest["case_ids"],
        "date": manifest["date"],
        "failures": len(manifest["failures"]),
        "warnings": manifest["warnings"],
        "files": manifest["files"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
