#!/usr/bin/env python3
"""Run one ablation condition for one case and record a run.schema.json ledger entry.

Conditions
----------
retrieval_top5 / retrieval_top20
    One Savant call. The context is the top-k clauses selected by
    eval/retrieval.py; the prompt is the same template as the main path
    (prompt/template.txt) rendered over that subset.
agentic
    Multi-call. The model may issue search queries against the clause index
    before answering. Queries are hard-capped at MAX_QUERIES = 10 in code and
    the ledger records the real model_calls count (one per HTTP call made).

Every call goes through detect/client.py:savant_request, the only egress
point; there is no retry path. The full_context main path stays in
detect/client.py.

The test split is refused unless corpus/test/commitment.txt matches the
committed key and clause index (the pre-registration check); a mismatch
aborts before any model call.

.env: when SUBQ_API_KEY is not already in the environment, D:\\Contextmaxxing\\.env
is loaded quietly if present. The value is never printed or logged.

Usage:
  python3 eval/run_condition.py --condition retrieval_top5 --split dev --score
  python3 eval/run_condition.py --condition retrieval_top20 --split dev --score
  python3 eval/run_condition.py --condition agentic --split dev --score
"""
import argparse
import json
import os
import sys
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
for _sub in ("detect", "prompt", "eval"):
    sys.path.insert(0, str(ROOT / _sub))

import build_prompt  # noqa: E402
import client  # noqa: E402
import retrieval  # noqa: E402
import score as scorer  # noqa: E402

MAX_QUERIES = 10   # hard cap for the agentic condition
QUERY_K = 5        # clauses returned per agentic query
MAX_CALLS = 12     # absolute cap on Savant calls for one agentic run


def load_env_file(path):
    """Set KEY=VALUE entries from .env for names not already in os.environ.

    Quiet on purpose: values are never printed, logged or written anywhere.
    Returns the number of variables set.
    """
    if not path.is_file():
        return 0
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and name not in os.environ:
            os.environ[name] = value
            count += 1
    return count


def new_counters():
    return {"model_calls": 0, "http_attempts": 0, "tokens_in": 0, "tokens_out": 0,
            "latency_ms": 0, "calls": []}


def call_model(prompt, api_key, api_url, timeout, counters, label, reasoning_effort="high"):
    """One call through the single egress point; counters are updated here."""
    result = client.savant_request(prompt, api_key, api_url, timeout,
                                   reasoning_effort=reasoning_effort)
    counters["http_attempts"] += result["http_attempts"]
    counters["model_calls"] += result["model_calls"]
    counters["latency_ms"] += result["latency_ms"]
    call = {
        "label": label,
        "prompt_sha": client.sha256_bytes(prompt.encode("utf-8")),
        "http_status": result["http_status"],
        "model_calls": result["model_calls"],
        "http_attempts": result["http_attempts"],
        "latency_ms": result["latency_ms"],
        "started_at": result["started_at"],
        "finished_at": result["finished_at"],
    }
    counters["calls"].append(call)
    if result["failed"]:
        call["error"] = result["failed"]
        return result, None, None
    response = json.loads(result["raw_bytes"])
    text = client.extract_text(response)
    usage = response.get("usage") or {}
    tokens_in = usage.get("input_tokens", (len(prompt) + 3) // 4)
    tokens_out = usage.get("output_tokens", (len(text) + 3) // 4)
    counters["tokens_in"] += tokens_in
    counters["tokens_out"] += tokens_out
    call.update({
        "response_sha": client.sha256_bytes(result["raw_bytes"]),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "model": response.get("model"),
    })
    return result, response, text


def test_commitment_problem(split_dir=None):
    """None when corpus/test/commitment.txt matches the key and clause index.

    The test key is pre-registered by hash before any test run; a drifted key
    or index means the pre-registration is broken and the run must not happen.
    ``split_dir`` is overridable for offline tests.
    """
    split_dir = Path(split_dir) if split_dir else ROOT / "corpus" / "test"
    commitment_path = split_dir / "commitment.txt"
    if not commitment_path.is_file():
        return "corpus/test/commitment.txt is missing"
    commitment = dict(
        line.split(": ", 1)
        for line in commitment_path.read_text(encoding="utf-8").splitlines()
        if ": " in line
    )
    key = json.loads((split_dir / "dev_key.json").read_text(encoding="utf-8"))
    canonical = json.dumps(key, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")
    key_sha = client.sha256_bytes(canonical)
    if key_sha != commitment.get("key_sha256"):
        return (f"key_sha256 mismatch: committed={commitment.get('key_sha256')} "
                f"recomputed={key_sha}")
    index_sha = client.sha256_bytes((split_dir / "clauses.jsonl").read_bytes())
    if index_sha != commitment.get("parse_sha256"):
        return (f"parse_sha256 mismatch: committed={commitment.get('parse_sha256')} "
                f"recomputed={index_sha}")
    return None


def require_key():
    api_key = os.environ.get("SUBQ_API_KEY")
    if not api_key:
        print("ABORT_KEY: SUBQ_API_KEY is not set (and .env did not provide it)",
              file=sys.stderr)
    return api_key


def write_graph_and_validate(graph_text, graph_path, clauses_path):
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    graph = None
    try:
        graph = client.parse_graph(graph_text)
        graph_path.write_text(json.dumps(graph, indent=2, sort_keys=False) + "\n",
                              encoding="utf-8", newline="\n")
    except json.JSONDecodeError as exc:
        errors.append(f"JSON_PARSE: {exc}")
        graph_path.write_text(graph_text, encoding="utf-8", newline="\n")

    valid = False
    if graph is not None:
        # Ablation context is a subset of the corpus: coverage is measured
        # against what was retrieved, so the full-corpus coverage gate is off.
        valid, validation_errors = client.validate_graph_file(
            graph_path, clauses_path, check_coverage=False)
        errors.extend(validation_errors)
    return graph, valid, errors


def write_failed(run_id, args, counters, result, prompt_template_sha, corpus_sha, prompt_sha):
    record = client.failed_record(
        run_id=run_id,
        error=result["failed"],
        error_kind=result.get("error_kind"),
        timeout_s=args.timeout,
        case=args.case,
        split=args.split,
        condition=args.condition,
        model_name=client.MODEL,
        counters={"model_calls": counters["model_calls"],
                  "http_attempts": counters["http_attempts"]},
        http_status=result["http_status"],
        prompt_template_sha=prompt_template_sha,
        corpus_sha=corpus_sha,
        prompt_sha=prompt_sha,
        started_at=counters["calls"][0]["started_at"],
        finished_at=result["finished_at"],
        latency_ms=counters["latency_ms"],
    )
    path = client.write_json_record(ROOT / "ledger" / "failed" / f"{run_id}.json", record)
    print(f"{result['failed']}\nFAILED_RUN_RECORD {path.relative_to(ROOT)}", file=sys.stderr)
    return 1


def finalize(args, run_id, counters, graph, valid, errors, clauses, graph_path,
             last_result, prompt_sha, prompt_template_sha, corpus_sha, response_sha,
             trace):
    """Write the trace, the ledger entry and (optionally) the score."""
    coverage = client.coverage_rows((graph or {}).get("claims", []), clauses)
    ledger = client.ledger_record(
        run_id=run_id,
        case=args.case,
        split=args.split,
        condition=args.condition,
        model_name=client.MODEL,
        counters={"model_calls": max(counters["model_calls"], 1),
                  "http_attempts": counters["http_attempts"]},
        tokens={"in": counters["tokens_in"], "out": counters["tokens_out"]},
        prompt_template_sha=prompt_template_sha,
        corpus_sha=corpus_sha,
        prompt_sha=prompt_sha,
        response_sha=response_sha,
        started_at=counters["calls"][0]["started_at"],
        finished_at=last_result["finished_at"],
        latency_ms=counters["latency_ms"],
        http_status=last_result["http_status"],
        timeout_s=args.timeout,
        reasoning_effort=getattr(args, "reasoning_effort", "high"),
        validation_valid=valid,
        errors=errors,
        coverage=coverage,
        graph_file=str(graph_path.relative_to(ROOT)).replace("\\", "/"),
    )
    ledger_path = client.write_json_record(ROOT / "ledger" / f"{run_id}.json", ledger)
    trace.update({
        "validation": {"valid": valid, "errors": errors},
        "counters": {k: v for k, v in counters.items() if k != "calls"},
        "calls": counters["calls"],
        "ledger": str(ledger_path.relative_to(ROOT)).replace("\\", "/"),
        "graph_file": ledger["graph_file"],
    })
    trace_path = client.write_json_record(ROOT / "eval" / "out" / f"{run_id}.trace.json", trace)

    print(json.dumps({
        "run_id": run_id,
        "condition": args.condition,
        "model_calls": ledger["counters"]["model_calls"],
        "http_attempts": ledger["counters"]["http_attempts"],
        "tokens": ledger["tokens"],
        "validation_valid": valid,
        "errors": errors[:5],
        "graph_file": ledger["graph_file"],
        "ledger": str(ledger_path.relative_to(ROOT)).replace("\\", "/"),
        "trace": str(trace_path.relative_to(ROOT)).replace("\\", "/"),
    }, indent=2))

    if args.score:
        maybe_score(run_id, graph_path, args.split)
    return 0 if valid else 1


def maybe_score(run_id, graph_path, split):
    key_path = ROOT / "corpus" / split / "dev_key.json"
    if not key_path.is_file():
        print(f"score skipped: no key at {key_path}", file=sys.stderr)
        return None
    clauses_path = ROOT / "corpus" / split / "clauses.jsonl"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    key = json.loads(key_path.read_text(encoding="utf-8"))
    result = scorer.score_graph(graph, key, scorer.load_clauses(clauses_path),
                                graph_path, key_path)
    out = ROOT / "eval" / "out" / f"{run_id}.score.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result["overall"], indent=2))
    return out


def run_static(args, clauses, docs, api_key, clauses_path):
    k = 5 if args.condition == "retrieval_top5" else 20
    selected, selection = retrieval.select_top_k(clauses, docs, k)
    subset = [clauses[i] for i in sorted(selected)]
    template = Path(args.template).read_text(encoding="utf-8")
    prompt = build_prompt.render_prompt(subset, docs, template)
    prompt_sha = client.sha256_bytes(prompt.encode("utf-8"))
    prompt_template_sha = client.sha256_bytes(template.encode("utf-8"))
    corpus_sha = client.sha256_bytes(clauses_path.read_bytes())

    counters = new_counters()
    result, _response, text = call_model(prompt, api_key, args.api_url, args.timeout,
                                        counters, "graph", args.reasoning_effort)
    run_id = client.run_id_for(args.case, args.condition, result["started_at"])
    if result["failed"]:
        return write_failed(run_id, args, counters, result, prompt_template_sha,
                            corpus_sha, prompt_sha)

    client.write_raw_response(run_id, result["raw_bytes"])
    graph_path = ROOT / "detect" / "out" / f"{run_id}.graph.json"
    if text is None:
        text = ""
    graph, valid, errors = write_graph_and_validate(text, graph_path, clauses_path)

    trace = {
        "condition": args.condition,
        "split": args.split,
        "case_id": args.case,
        "top_k": k,
        "selected_clauses": selection,
        "prompt_clause_ids": [c["clause_id"] for c in subset],
        "prompt_sha": prompt_sha,
        "prompt_template_sha": prompt_template_sha,
    }
    return finalize(args, run_id, counters, graph, valid, errors, clauses, graph_path,
                    result, prompt_sha, prompt_template_sha, corpus_sha,
                    client.sha256_bytes(result["raw_bytes"]), trace)


def parse_action(text):
    """Parse the agentic control reply: search queries or an answer signal."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
    obj = None
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                obj = None
    if isinstance(obj, dict) and obj.get("action") == "search":
        raw_queries = obj.get("queries")
        queries = ([q.strip() for q in raw_queries
                    if isinstance(q, str) and q.strip()]
                   if isinstance(raw_queries, list) else [])
        return {"action": "search", "queries": queries, "parsed": True}
    return {"action": "answer", "queries": [], "parsed": obj is not None}


def plan_queries(requested, used, cap=MAX_QUERIES):
    """The executable subset of requested queries under the hard cap."""
    remaining = max(0, cap - used)
    return requested[:remaining]


def run_agentic(args, clauses, docs, api_key, clauses_path):
    retriever = retrieval.Retriever(clauses, docs)
    by_id = {c["clause_id"]: c for c in clauses}
    control_template = (ROOT / "eval" / "prompts" / "agentic_control.txt").read_text(
        encoding="utf-8")
    final_template = Path(args.template).read_text(encoding="utf-8")
    prompt_template_sha = client.sha256_bytes(final_template.encode("utf-8"))
    corpus_sha = client.sha256_bytes(clauses_path.read_bytes())

    counters = new_counters()
    transcript = []
    retrieved = {}          # clause_id -> order first retrieved
    query_log = []          # {"round", "query", "hits"}
    raw_by_call = []
    run_id = None
    last_result = None
    turn = 0

    while counters["model_calls"] < MAX_CALLS - 1:
        remaining = MAX_QUERIES - len(query_log)
        control = Template(control_template).substitute(
            cap=MAX_QUERIES, remaining=remaining, used=len(query_log),
            query_k=QUERY_K, doc_count=len(docs), clause_count=len(clauses),
            doc_ids=", ".join(sorted(docs)),
            transcript="\n\n".join(transcript) if transcript else "(no searches yet)",
        )
        turn += 1
        result, _response, text = call_model(control, api_key, args.api_url, args.timeout,
                                            counters, f"control-{turn}", args.reasoning_effort)
        last_result = result
        if run_id is None:
            run_id = client.run_id_for(args.case, "agentic", result["started_at"])
        raw_by_call.append(result["raw_bytes"])
        if result["failed"]:
            for index, raw in enumerate(raw_by_call, 1):
                if raw:
                    client.write_raw_response(run_id, raw, index)
            return write_failed(run_id, args, counters, result, prompt_template_sha,
                                corpus_sha, counters["calls"][-1]["prompt_sha"])

        action = parse_action(text)
        if action["action"] != "search" or not action["queries"] or remaining <= 0:
            break

        round_no = len({q["round"] for q in query_log}) + 1
        to_run = plan_queries(action["queries"], len(query_log))
        if len(query_log) + len(to_run) > MAX_QUERIES:
            raise RuntimeError("agentic query cap violated")  # invariant, cannot happen
        lines = [
            f"SEARCH ROUND {round_no}: {len(action['queries'])} requested, "
            f"{len(to_run)} executed (cap {MAX_QUERIES}, used {len(query_log)}/{MAX_QUERIES})"
        ]
        for query in to_run:
            hits = retriever.query(query, QUERY_K)
            query_log.append({"round": round_no, "query": query,
                              "hits": [h["clause_id"] for h in hits]})
            lines.append(f'QUERY: "{query}"')
            for hit in hits:
                clause_id = hit["clause_id"]
                clause = by_id[clause_id]
                if clause_id in retrieved:
                    lines.append(f"  {clause_id} (already shown)")
                    continue
                retrieved[clause_id] = len(retrieved)
                text_clause = build_prompt.clause_texts([clause], docs)[0]
                lines.append(
                    f'  {clause_id} | {clause["doc_id"]} | '
                    f'{clause["span"]["start"]}-{clause["span"]["end"]}')
                lines.extend(f"    {line}" for line in text_clause.splitlines())
        transcript.append("\n".join(lines))
        if len(query_log) >= MAX_QUERIES:
            break

    final_subset = [c for c in clauses if c["clause_id"] in retrieved]
    final_prompt = build_prompt.render_prompt(final_subset, docs, final_template)
    final_prompt_sha = client.sha256_bytes(final_prompt.encode("utf-8"))
    result, _response, text = call_model(final_prompt, api_key, args.api_url, args.timeout,
                                        counters, "graph", args.reasoning_effort)
    last_result = result
    raw_by_call.append(result["raw_bytes"])
    if result["failed"]:
        for index, raw in enumerate(raw_by_call, 1):
            if raw:
                client.write_raw_response(run_id, raw, index)
        return write_failed(run_id, args, counters, result, prompt_template_sha,
                            corpus_sha, final_prompt_sha)

    for index, raw in enumerate(raw_by_call, 1):
        if raw:
            client.write_raw_response(run_id, raw, index)

    graph_path = ROOT / "detect" / "out" / f"{run_id}.graph.json"
    graph, valid, errors = write_graph_and_validate(text or "", graph_path, clauses_path)

    trace = {
        "condition": "agentic",
        "split": args.split,
        "case_id": args.case,
        "max_queries": MAX_QUERIES,
        "queries_used": len(query_log),
        "query_k": QUERY_K,
        "max_calls": MAX_CALLS,
        "queries": query_log,
        "retrieved_clause_ids": list(retrieved),
        "prompt_clause_ids": [c["clause_id"] for c in final_subset],
        "prompt_sha": final_prompt_sha,
        "prompt_template_sha": prompt_template_sha,
    }
    return finalize(args, run_id, counters, graph, valid, errors, clauses, graph_path,
                    last_result, final_prompt_sha, prompt_template_sha, corpus_sha,
                    client.sha256_bytes(result["raw_bytes"]), trace)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Run one ablation condition (retrieval_top5/20 or agentic).")
    ap.add_argument("--condition", required=True,
                    choices=["retrieval_top5", "retrieval_top20", "agentic"])
    ap.add_argument("--case", default="dev-001")
    ap.add_argument("--split", default="dev", choices=["dev", "test", "scale"])
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--api-url", default=client.API_URL)
    ap.add_argument("--template", default=str(ROOT / "prompt" / "template.txt"))
    ap.add_argument("--reasoning-effort", default="high", choices=["low", "high", "max"])
    ap.add_argument("--score", action="store_true",
                    help="score the graph against corpus/<split>/dev_key.json")
    args = ap.parse_args(argv)

    if args.split in ("test", "scale"):
        problem = test_commitment_problem(ROOT / "corpus" / args.split)
        if problem:
            print(f"ABORT_TEST_GATED: {problem}", file=sys.stderr)
            return 2

    load_env_file(ROOT / ".env")
    api_key = require_key()
    if not api_key:
        return 1

    clauses, docs = build_prompt.load_split(args.split)
    if not clauses:
        print(f"ABORT_EMPTY_SPLIT: no clauses in corpus/{args.split}", file=sys.stderr)
        return 2
    clauses_path = ROOT / "corpus" / args.split / "clauses.jsonl"

    if args.condition == "agentic":
        return run_agentic(args, clauses, docs, api_key, clauses_path)
    return run_static(args, clauses, docs, api_key, clauses_path)


if __name__ == "__main__":
    sys.exit(main())
