#!/usr/bin/env python3
"""Deterministic corpus build for the scale split: clause index, key, lock file, commitment.

Parser rule (PARSER_VERSION 1.0.0) matches corpus/dev and corpus/test verbatim.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

PARSER_VERSION = "1.0.0"
SPLIT_DIR = Path(__file__).resolve().parent
SPLIT_NAME = SPLIT_DIR.name
SOURCE_DIR = SPLIT_DIR / "source"
KEY_FILENAME = "dev_key.json"  # name required by corpus/validate_key.py
CLAUSE_RE = re.compile(r"^\d+\.\d+\s")
CLAUSE_MARK_RE = re.compile(r"^\d+\.\d+\s*")
BLOCK_RE = re.compile(r"[^\n]+(?:\n[^\n]+)*")
TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    "a an and any are as at be before by each every for from in into is it its "
    "may no not of on only or shall that the their this to under with within "
    "during after least".split()
)


def normalize(raw: bytes) -> str:
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    return text if text.endswith("\n") else text + "\n"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def content_tokens(text: str) -> set[str]:
    body = CLAUSE_MARK_RE.sub("", text)
    return {t for t in TOKEN_RE.findall(body.lower()) if t not in STOPWORDS}


def overlap(a: str, b: str) -> dict:
    ta, tb = content_tokens(a), content_tokens(b)
    union = ta | tb
    return {
        "shared_content_tokens": sorted(ta & tb),
        "jaccard": round(len(ta & tb) / len(union), 4) if union else 0.0,
    }


def load_docs() -> list[dict]:
    docs = []
    for path in sorted(SOURCE_DIR.glob("*.txt")):
        text = normalize(path.read_bytes())
        docs.append(
            {
                "doc_id": path.name.split("_")[0],
                "path": path,
                "text": text,
                "sha256": sha256_hex(text.encode("utf-8")),
            }
        )
    return docs


def parse_doc(doc: dict) -> list[dict]:
    clauses = []
    ordinal = 0
    for m in BLOCK_RE.finditer(doc["text"]):
        block = m.group(0)
        if not CLAUSE_RE.match(block):
            continue
        ordinal += 1
        clauses.append(
            {
                "clause_id": f"{doc['sha256'][:8]}:{m.start()}-{m.end()}",
                "doc_id": doc["doc_id"],
                "span": {"start": m.start(), "end": m.end()},
                "text_sha256": sha256_hex(block.encode("utf-8")),
                "text": block,
                "ordinal": ordinal,
            }
        )
    return clauses


def build_clauses_jsonl(clauses: list[dict]) -> bytes:
    lines = [
        json.dumps(
            {
                "clause_id": c["clause_id"],
                "doc_id": c["doc_id"],
                "span": c["span"],
                "text_sha256": c["text_sha256"],
            },
            ensure_ascii=False,
        )
        for c in clauses
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_lock(docs: list[dict]) -> list[dict]:
    meta_by_id = {
        entry["doc_id"]: entry
        for entry in json.loads((SPLIT_DIR / "fetch_meta.json").read_text(encoding="utf-8"))
    }
    return [
        {
            "doc_id": d["doc_id"],
            "source_url": meta_by_id[d["doc_id"]]["source_url"],
            "license": "Public-Domain-USGov",
            "redistribute": True,
            "modified": True,
            "pii": False,
            "sha256": d["sha256"],
            "fetched_at": meta_by_id[d["doc_id"]]["fetched_at"],
            "parser_version": PARSER_VERSION,
            "fetch_script": "corpus/scale/fetch_corpus.py",
            "notes": (
                "Official US eCFR statutory text (17 U.S.C. 105 public domain) "
                "with CC0-1.0 Apex Cloud compliance addendum clauses embedded."
            ),
        }
        for d in docs
    ]


def build_key(docs: list[dict], clauses: list[dict], spec: dict) -> dict:
    by_ordinal = {(c["doc_id"], c["ordinal"]): c for c in clauses}
    pairs = []
    for p in spec["pairs"]:
        da, oa = p["a"].split("#")
        db, ob = p["b"].split("#")
        a = by_ordinal.get((da, int(oa)))
        b = by_ordinal.get((db, int(ob)))
        if a is None or b is None:
            raise SystemExit(f"{p['pair_id']}: unresolved reference {p['a']} / {p['b']}")
        pairs.append(
            {
                "pair_id": p["pair_id"],
                "class": p["class"],
                "stratum": p["stratum"],
                "expected_edge": p["expected_edge"],
                "severity": p["severity"],
                "a": {
                    "doc_id": da,
                    "ordinal": int(oa),
                    "clause_id": a["clause_id"],
                    "text_sha256": a["text_sha256"],
                },
                "b": {
                    "doc_id": db,
                    "ordinal": int(ob),
                    "clause_id": b["clause_id"],
                    "text_sha256": b["text_sha256"],
                },
                "lexical_overlap": overlap(a["text"], b["text"]),
                "note": p["note"],
            }
        )
    pairs.sort(key=lambda x: x["pair_id"])
    summary: dict[str, int] = {}
    for p in pairs:
        summary[p["class"]] = summary.get(p["class"], 0) + 1
    return {
        "key_version": "1.0.0",
        "split": SPLIT_NAME,
        "parser_version": PARSER_VERSION,
        "docs": [
            {
                "doc_id": d["doc_id"],
                "sha256": d["sha256"],
                "clauses": sum(1 for c in clauses if c["doc_id"] == d["doc_id"]),
            }
            for d in docs
        ],
        "summary": summary,
        "pairs": pairs,
    }


def build_all() -> dict:
    docs = load_docs()
    clauses: list[dict] = []
    for d in docs:
        clauses.extend(parse_doc(d))
    spec = json.loads((SPLIT_DIR / "pairs_spec.json").read_text(encoding="utf-8"))
    key = build_key(docs, clauses, spec)
    clauses_jsonl = build_clauses_jsonl(clauses)
    corpus_sha = sha256_hex(
        "".join(d["text"] for d in sorted(docs, key=lambda x: x["doc_id"])).encode("utf-8")
    )
    commitment = (
        "protocol: sha256-v1\n"
        f"parser_version: {PARSER_VERSION}\n"
        f"corpus_sha256: {corpus_sha}\n"
        f"parse_sha256: {sha256_hex(clauses_jsonl)}\n"
        f"key_sha256: {sha256_hex(canonical_json(key))}\n"
    )
    return {
        "docs": docs,
        "clauses": clauses,
        "key": key,
        "clauses_jsonl": clauses_jsonl,
        "lock": build_lock(docs),
        "commitment": commitment,
    }


def main() -> int:
    built = build_all()
    (SPLIT_DIR / "clauses.jsonl").write_bytes(built["clauses_jsonl"])
    for name, obj in (("lock.json", built["lock"]), (KEY_FILENAME, built["key"])):
        (SPLIT_DIR / name).write_text(
            json.dumps(obj, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    (SPLIT_DIR / "commitment.txt").write_text(
        built["commitment"], encoding="utf-8", newline="\n"
    )
    print(
        f"docs={len(built['docs'])} clauses={len(built['clauses'])} "
        f"pairs={len(built['key']['pairs'])}"
    )
    for p in built["key"]["pairs"]:
        if p["stratum"] == "trap_disjoint_vocab":
            print(
                f"trap {p['pair_id']} shared={p['lexical_overlap']['shared_content_tokens']} "
                f"jaccard={p['lexical_overlap']['jaccard']}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
