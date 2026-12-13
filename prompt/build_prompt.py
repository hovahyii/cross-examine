#!/usr/bin/env python3
"""Build the single-request prompt for one case.

Stdlib only. Reads the clause index and the normalized source documents,
renders prompt/template.txt, and writes:

  prompt/out/<case>.input.txt     the exact request input
  prompt/out/<case>.manifest.json hashes and an estimated token count

The prompt is a deterministic serialization: clauses in index order, spans
inline, no timestamps. Same inputs -> same prompt_sha.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "corpus" / "dev"
TEMPLATE = Path(__file__).resolve().parent / "template.txt"

SCHEMA = """{
  "schema_version": "1.1.0",
  "case_id": "<case id>",
  "claims": [{
    "claim_id": "c-0001", "clause_id": "<copied>",
    "span": {"start": 0, "end": 1},
    "subject": "...", "predicate": "...", "value": "...",
    "polarity": "affirmative|negative|conditional",
    "modality": "shall|shall_not|must|must_not|may|should|should_not|none"
  }],
  "edges": [{
    "edge_id": "e-0001", "a_claim": "c-0001", "b_claim": "c-0002",
    "type": "contradiction|precedence|duplicate",
    "severity": "high|medium|low", "confidence": 0.0,
    "rationale": "..."
  }]
}"""


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_docs(source_dir):
    docs = {}
    for path in sorted(source_dir.glob("*.txt")):
        doc_id = path.name.split("_")[0]
        docs[doc_id] = path.read_text(encoding="utf-8")
    return docs


def load_split(split: str):
    """Clause index and normalized source documents for one split."""
    split_dir = ROOT / "corpus" / split
    clauses = [json.loads(line) for line in
               (split_dir / "clauses.jsonl").read_text(encoding="utf-8").splitlines() if line]
    return clauses, load_docs(split_dir / "source")


def clause_texts(clauses, docs):
    """Exact clause texts, each checked against the index's text_sha256."""
    texts = []
    mismatches = []
    for clause in clauses:
        text = docs[clause["doc_id"]][clause["span"]["start"]:clause["span"]["end"]]
        if sha256(text) != clause["text_sha256"]:
            mismatches.append(clause["clause_id"])
        texts.append(text)
    if mismatches:
        raise ValueError(f"MISMATCH clause text vs text_sha256: {mismatches}")
    return texts


def render_prompt(clauses, docs, template):
    """Render the one prompt template for any subset of the clause index.

    Used by prompt/build_prompt.py (full split) and by the ablation runners
    (retrieved subsets), so every condition shares the same template and the
    same clause-entry format. ``doc_count`` counts the documents represented
    in the rendered clauses.
    """
    texts = clause_texts(clauses, docs)
    entries = [
        f'{c["clause_id"]} | {c["doc_id"]} | {c["span"]["start"]}-{c["span"]["end"]}\n{text}'
        for c, text in zip(clauses, texts)
    ]
    return template.format(
        clause_count=len(clauses),
        doc_count=len({c["doc_id"] for c in clauses}),
        schema=SCHEMA,
        clauses="\n\n".join(entries),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="dev-001")
    ap.add_argument("--split", default="dev", choices=["dev", "test", "scale"])
    ap.add_argument("--template", default=str(TEMPLATE))
    args = ap.parse_args()

    clauses, docs = load_split(args.split)
    template = Path(args.template).read_text(encoding="utf-8")
    try:
        prompt = render_prompt(clauses, docs, template)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1

    out_dir = Path(__file__).resolve().parent / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    input_path = out_dir / f"{args.case}.input.txt"
    input_path.write_text(prompt, encoding="utf-8", newline="\n")

    manifest = {
        "case_id": args.case,
        "split": args.split,
        "prompt_template_sha": sha256(template),
        "corpus_sha": sha256((ROOT / "corpus" / args.split / "clauses.jsonl")
                            .read_text(encoding="utf-8")),
        "prompt_sha": sha256(prompt),
        "chars": len(prompt),
        "est_tokens_in": (len(prompt) + 3) // 4,
        "doc_count": len(docs),
        "clause_count": len(clauses),
        "input_file": str(input_path.relative_to(ROOT)).replace("\\", "/"),
    }
    (out_dir / f"{args.case}.manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
