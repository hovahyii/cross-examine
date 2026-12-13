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
import os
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


def savant_request(prompt, api_key, api_url=API_URL, timeout=600,
                   reasoning_effort="high", max_output_tokens=None):
    """One Savant HTTP attempt, counted here. Never retried.

    Returns raw_bytes, http_status, model_calls, http_attempts, failed,
    latency_ms, started_at and finished_at. ``model_calls`` only counts a
    received response; ``http_attempts`` counts every attempt. A caller that
    retries must add both counters and disclose the retry in the ledger.
    """
    payload = {"model": MODEL, "input": prompt,
               "reasoning": {"effort": reasoning_effort}}
    if max_output_tokens is not None:
        payload["max_output_tokens"] = max_output_tokens
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(api_url, data=body, method="POST", headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })

    started_at = now_iso()
    t0 = time.monotonic()
    model_calls = 0
    http_attempts = 0
    http_status = 0
    raw_bytes = b""
    failed = None
    error_kind = None
    try:
        http_attempts += 1
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            http_status = resp.status
            raw_bytes = resp.read()
        model_calls += 1
    except urllib.error.HTTPError as exc:
        http_status = exc.code
        raw_bytes = exc.read()
        failed = f"HTTP_ERROR {exc.code}: {raw_bytes[:400].decode('utf-8', 'replace')}"
        error_kind = "http_error"
    except Exception as exc:  # network failure or timeout: no retry
        failed = f"HTTP_FAILURE: {exc}"
        error_kind = "timeout" if "timed out" in str(exc).lower() else "network_error"
    return {
        "raw_bytes": raw_bytes,
        "http_status": http_status,
        "model_calls": model_calls,
        "http_attempts": http_attempts,
        "failed": failed,
        "error_kind": error_kind,
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "started_at": started_at,
        "finished_at": now_iso(),
    }


def run_id_for(case, condition, started_at):
    return f"run-{started_at.replace(':', '').replace('-', '')}-{case}-{condition}"


def write_json_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def write_raw_response(run_id, raw_bytes, call_index=None):
    raw_dir = ROOT / "ledger" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    name = (f"{run_id}.response.json" if call_index is None
            else f"{run_id}.call{call_index}.response.json")
    path = raw_dir / name
    path.write_bytes(raw_bytes)
    return path


def validate_graph_file(graph_path, clauses_path, check_coverage=True):
    """Run detect/validate_graph.py on one graph.

    Returns (valid, error lines). ``check_coverage=False`` is for ablation
    runs whose context is a retrieved subset: referential, span, uniqueness
    and ordering checks still run, per-document coverage against the full
    corpus does not.
    """
    cmd = [sys.executable, str(ROOT / "detect" / "validate_graph.py"),
           "--graph", str(graph_path), "--clauses", str(clauses_path)]
    if not check_coverage:
        cmd.append("--no-coverage")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    valid = proc.returncode == 0
    lines = (proc.stdout + proc.stderr).splitlines()
    errors = [] if valid else [line for line in lines if line.strip()]
    return valid, errors


def coverage_rows(claims, clauses):
    clause_doc = {c["clause_id"]: c["doc_id"] for c in clauses}
    rows = []
    for doc_id in sorted({c["doc_id"] for c in clauses}):
        returned = sum(1 for claim in claims
                       if clause_doc.get(claim.get("clause_id")) == doc_id)
        rows.append({
            "doc_id": doc_id,
            "clauses_parsed": sum(1 for c in clauses if c["doc_id"] == doc_id),
            "claims_returned": returned,
            "complete": returned > 0,
        })
    return rows


def ledger_record(*, run_id, case, split, condition, model_name, counters, tokens,
                  prompt_template_sha, corpus_sha, prompt_sha, response_sha,
                  started_at, finished_at, latency_ms, http_status, timeout_s,
                  reasoning_effort="high", max_output_tokens=None,
                  response_status=None, incomplete_details=None,
                  validation_valid, errors, coverage, graph_file):
    """One run.schema.json entry. Counters come from the egress module."""
    return {
        "schema_version": "1.0.0",
        "run_id": run_id,
        "case_id": case,
        "split": split,
        "condition": condition,
        "model": {"provider": "subq", "name": model_name},
        "counters": counters,
        "tokens": tokens,
        "prompt_template_sha": prompt_template_sha,
        "corpus_sha": corpus_sha,
        "prompt_sha": prompt_sha,
        "response_sha": response_sha,
        "started_at": started_at,
        "finished_at": finished_at,
        "latency_ms": latency_ms,
        "http_status": http_status,
        "timeout_s": timeout_s,
        "reasoning_effort": reasoning_effort,
        "max_output_tokens": max_output_tokens,
        "response_status": response_status,
        "incomplete_details": incomplete_details,
        "validation": {"valid": validation_valid, "errors": errors},
        "coverage": coverage,
        "graph_file": graph_file,
    }


def failed_record(*, run_id, error, error_kind="network_error", timeout_s, case, split, condition, model_name,
                  counters, http_status, prompt_template_sha, corpus_sha, prompt_sha,
                  started_at, finished_at, latency_ms):
    """The ledger/failed/<run_id>.json entry (not a run.schema.json record)."""
    return {
        "schema_version": "1.0.0",
        "run_id": run_id,
        "status": "failed",
        "error_kind": error_kind,
        "error": error,
        "timeout_s": timeout_s,
        "case_id": case,
        "split": split,
        "condition": condition,
        "model": {"provider": "subq", "name": model_name},
        "counters": counters,
        "http_status": http_status or None,
        "prompt_template_sha": prompt_template_sha,
        "corpus_sha": corpus_sha,
        "prompt_sha": prompt_sha,
        "started_at": started_at,
        "finished_at": finished_at,
        "latency_ms": latency_ms,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="dev-001")
    ap.add_argument("--split", default="dev", choices=["dev", "test", "scale"])
    ap.add_argument("--condition", default="full_context",
                    choices=["full_context", "retrieval_top5", "retrieval_top20", "agentic"])
    ap.add_argument("--timeout", type=int, default=600,
                    help="HTTP timeout in seconds (one attempt, no retries)")
    ap.add_argument("--api-url", default=API_URL,
                    help="override the endpoint (failure-path tests only)")
    ap.add_argument("--reasoning-effort", default="high", choices=["low", "high", "max"])
    ap.add_argument("--max-output-tokens", type=int, default=None,
                    help="explicit output cap; omitted = endpoint default")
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

    api_key = os.environ.get("SUBQ_API_KEY")
    if not api_key:
        print("ABORT_KEY: SUBQ_API_KEY is not set in the environment", file=sys.stderr)
        return 1

    result = savant_request(prompt, api_key, args.api_url, args.timeout,
                            args.reasoning_effort, args.max_output_tokens)
    run_id = run_id_for(args.case, args.condition, result["started_at"])

    if result["failed"]:
        record = failed_record(
            run_id=run_id,
            error=result["failed"],
            error_kind=result["error_kind"],
            timeout_s=args.timeout,
            case=args.case,
            split=args.split,
            condition=args.condition,
            model_name=MODEL,
            counters={"model_calls": result["model_calls"],
                      "http_attempts": result["http_attempts"]},
            http_status=result["http_status"],
            prompt_template_sha=manifest["prompt_template_sha"],
            corpus_sha=manifest["corpus_sha"],
            prompt_sha=manifest["prompt_sha"],
            started_at=result["started_at"],
            finished_at=result["finished_at"],
            latency_ms=result["latency_ms"],
        )
        failed_path = write_json_record(ROOT / "ledger" / "failed" / f"{run_id}.json", record)
        print(f"{result['failed']}\nFAILED_RUN_RECORD {failed_path.relative_to(ROOT)}",
              file=sys.stderr)
        return 1

    raw_bytes = result["raw_bytes"]
    response = json.loads(raw_bytes)
    response_status = response.get("status")
    incomplete_details = response.get("incomplete_details")
    text = extract_text(response)
    if not text:
        print("ABORT_EMPTY: no output_text in the response", file=sys.stderr)
        return 1

    write_raw_response(run_id, raw_bytes)

    graph_path = ROOT / "detect" / "out" / f"{run_id}.graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)

    errors = []
    if response_status and response_status != "completed":
        errors.append(f"output_truncated: status={response_status} "
                      f"incomplete_details={json.dumps(incomplete_details)}")
    graph = None
    try:
        graph = parse_graph(text)
        graph_path.write_text(json.dumps(graph, indent=2, sort_keys=False) + "\n",
                              encoding="utf-8", newline="\n")
    except json.JSONDecodeError as exc:
        if not any(e.startswith("output_truncated:") for e in errors):
            errors.append(f"JSON_PARSE: {exc}")
        graph_path.write_text(text, encoding="utf-8", newline="\n")

    validation_valid = False
    if graph is not None:
        validation_valid, validation_errors = validate_graph_file(graph_path, clauses_path)
        errors.extend(validation_errors)

    claims = graph.get("claims", []) if isinstance(graph, dict) else []
    coverage = coverage_rows(claims, clauses)

    usage = response.get("usage") or {}
    out_details = usage.get("output_tokens_details") or {}
    tokens = {
        "in": usage.get("input_tokens", manifest["est_tokens_in"]),
        "out": usage.get("output_tokens", (len(text) + 3) // 4),
    }
    if "reasoning_tokens" in out_details:
        tokens["reasoning"] = out_details["reasoning_tokens"]

    ledger = ledger_record(
        run_id=run_id,
        case=args.case,
        split=args.split,
        condition=args.condition,
        model_name=response.get("model", MODEL),
        counters={"model_calls": max(result["model_calls"], 1),
                  "http_attempts": result["http_attempts"]},
        tokens=tokens,
        prompt_template_sha=manifest["prompt_template_sha"],
        corpus_sha=manifest["corpus_sha"],
        prompt_sha=manifest["prompt_sha"],
        response_sha=sha256_bytes(raw_bytes),
        started_at=result["started_at"],
        finished_at=result["finished_at"],
        latency_ms=result["latency_ms"],
        http_status=result["http_status"],
        timeout_s=args.timeout,
        reasoning_effort=args.reasoning_effort,
        max_output_tokens=args.max_output_tokens,
        response_status=response_status,
        incomplete_details=incomplete_details,
        validation_valid=validation_valid,
        errors=errors,
        coverage=coverage,
        graph_file=str(graph_path.relative_to(ROOT)).replace("\\", "/"),
    )
    ledger_path = write_json_record(ROOT / "ledger" / f"{run_id}.json", ledger)

    print(json.dumps({
        "run_id": run_id,
        "http_status": result["http_status"],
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
