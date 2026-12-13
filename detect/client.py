#!/usr/bin/env python3
"""The single network egress point for the Contextmaxxing entry.

Stdlib only. One Savant request per run, no silent retries: every HTTP
attempt and every model call is counted where it happens and written into
the ledger entry by this module, never assembled afterwards.

Usage:
  python3 detect/client.py --case dev-001 --split dev --condition full_context
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_URL = "https://api.subq.ai/v1/responses"
MODEL = "subq-savant-1.4"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def extract_text(response):
    parts = []
    for item in response.get("output", []):
        for content in item.get("content", []):
            if content.get("type") == "output_text":
                parts.append(content.get("text", ""))
    return "".join(parts)


def parse_graph(text):
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
    return json.loads(cleaned)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="dev-001")
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--condition", default="full_context",
                    choices=["full_context", "retrieval_top5", "retrieval_top20", "agentic"])
    ap.add_argument("--timeout", type=int, default=600,
                    help="HTTP timeout in seconds (one attempt, no retries)")
    ap.add_argument("--api-url", default=API_URL,
                    help="override the endpoint (failure-path tests only)")
    args = ap.parse_args()

    prompt_path = ROOT / "prompt" / "out" / f"{args.case}.input.txt"
    manifest = json.loads(
        (ROOT / "prompt" / "out" / f"{args.case}.manifest.json").read_text(encoding="utf-8"))
    clauses_path = ROOT / "corpus" / args.split / "clauses.jsonl"
    clauses = [json.loads(line) for line in
               clauses_path.read_text(encoding="utf-8").splitlines() if line]

    prompt = prompt_path.read_text(encoding="utf-8")
    if sha256_bytes(prompt.encode("utf-8")) != manifest["prompt_sha"]:
        print("ABORT_PROMPT_SHA: prompt does not match its manifest", file=sys.stderr)
        return 1

    api_key = __import__("os").environ.get("SUBQ_API_KEY")
    if not api_key:
        print("ABORT_KEY: SUBQ_API_KEY is not set in the environment", file=sys.stderr)
        return 1

    body = json.dumps({"model": MODEL, "input": prompt}).encode("utf-8")
    req = urllib.request.Request(args.api_url, data=body, method="POST", headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })

    started_at = now_iso()
    t0 = time.monotonic()
    model_calls = 0
    http_attempts = 0
    http_status = 0
    raw_bytes = b""
    run_id = f"run-{started_at.replace(':', '').replace('-', '')}-{args.case}-{args.condition}"
    failed = None
    try:
        http_attempts += 1
        with urllib.request.urlopen(req, timeout=args.timeout) as resp:
            http_status = resp.status
            raw_bytes = resp.read()
        model_calls += 1
    except urllib.error.HTTPError as exc:
        http_status = exc.code
        raw_bytes = exc.read()
        failed = f"HTTP_ERROR {exc.code}: {raw_bytes[:400].decode('utf-8', 'replace')}"
    except Exception as exc:  # network failure or timeout: no retry
        failed = f"HTTP_FAILURE: {exc}"
    latency_ms = int((time.monotonic() - t0) * 1000)

    if failed:
        record = {
            "run_id": run_id,
            "status": "failed",
            "error": failed,
            "timeout_s": args.timeout,
            "case_id": args.case,
            "split": args.split,
            "condition": args.condition,
            "model": {"provider": "subq", "name": MODEL},
            "counters": {"model_calls": model_calls, "http_attempts": http_attempts},
            "http_status": http_status or None,
            "prompt_template_sha": manifest["prompt_template_sha"],
            "corpus_sha": manifest["corpus_sha"],
            "prompt_sha": manifest["prompt_sha"],
            "started_at": started_at,
            "finished_at": now_iso(),
            "latency_ms": latency_ms,
        }
        failed_dir = ROOT / "ledger" / "failed"
        failed_dir.mkdir(parents=True, exist_ok=True)
        failed_path = failed_dir / f"{run_id}.json"
        failed_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8", newline="\n")
        print(f"{failed}\nFAILED_RUN_RECORD {failed_path.relative_to(ROOT)}", file=sys.stderr)
        return 1

    response = json.loads(raw_bytes)
    text = extract_text(response)
    if not text:
        print("ABORT_EMPTY: no output_text in the response", file=sys.stderr)
        return 1

    raw_dir = ROOT / "ledger" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{run_id}.response.json").write_bytes(raw_bytes)

    graph_path = ROOT / "detect" / "out" / f"{args.case}.{args.condition}.graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)

    errors = []
    graph = None
    try:
        graph = parse_graph(text)
        graph_path.write_text(json.dumps(graph, indent=2, sort_keys=False) + "\n",
                              encoding="utf-8", newline="\n")
    except json.JSONDecodeError as exc:
        errors.append(f"JSON_PARSE: {exc}")
        graph_path.write_text(text, encoding="utf-8", newline="\n")

    validation_valid = False
    if graph is not None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "detect" / "validate_graph.py"),
             "--graph", str(graph_path), "--clauses", str(clauses_path)],
            capture_output=True, text=True)
        validation_valid = proc.returncode == 0
        lines = (proc.stdout + proc.stderr).splitlines()
        if not validation_valid:
            errors.extend(line for line in lines if line.strip())

    claims = graph.get("claims", []) if isinstance(graph, dict) else []
    clause_doc = {c["clause_id"]: c["doc_id"] for c in clauses}
    coverage = []
    for doc_id in sorted({c["doc_id"] for c in clauses}):
        returned = sum(1 for claim in claims
                       if clause_doc.get(claim.get("clause_id")) == doc_id)
        coverage.append({
            "doc_id": doc_id,
            "clauses_parsed": sum(1 for c in clauses if c["doc_id"] == doc_id),
            "claims_returned": returned,
            "complete": returned > 0,
        })

    usage = response.get("usage") or {}
    tokens = {
        "in": usage.get("input_tokens", manifest["est_tokens_in"]),
        "out": usage.get("output_tokens", (len(text) + 3) // 4),
    }

    ledger = {
        "schema_version": "1.0.0",
        "run_id": run_id,
        "case_id": args.case,
        "split": args.split,
        "condition": args.condition,
        "model": {"provider": "subq", "name": response.get("model", MODEL)},
        "counters": {"model_calls": max(model_calls, 1), "http_attempts": http_attempts},
        "tokens": tokens,
        "prompt_template_sha": manifest["prompt_template_sha"],
        "corpus_sha": manifest["corpus_sha"],
        "prompt_sha": manifest["prompt_sha"],
        "response_sha": sha256_bytes(raw_bytes),
        "started_at": started_at,
        "finished_at": now_iso(),
        "latency_ms": latency_ms,
        "http_status": http_status,
        "timeout_s": args.timeout,
        "validation": {"valid": validation_valid, "errors": errors},
        "coverage": coverage,
        "graph_file": str(graph_path.relative_to(ROOT)).replace("\\", "/"),
    }
    ledger_path = ROOT / "ledger" / f"{run_id}.json"
    ledger_path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8", newline="\n")

    print(json.dumps({
        "run_id": run_id,
        "http_status": http_status,
        "model_calls": ledger["counters"]["model_calls"],
        "tokens": tokens,
        "validation_valid": validation_valid,
        "errors": errors[:5],
        "coverage": coverage,
        "ledger": str(ledger_path.relative_to(ROOT)).replace("\\", "/"),
    }, indent=2))
    return 0 if validation_valid else 1


if __name__ == "__main__":
    sys.exit(main())
