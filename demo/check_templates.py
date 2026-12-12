#!/usr/bin/env python3
"""Template checks for the demo lane. See demo/README.md for the rules.

Checks:
  * no literal digits in beats.yaml, post.template.txt, alt.template.txt, pitch.yaml
  * beats.yaml references demo.* only; post, alt and pitch reference test.* only
  * every placeholder resolves against fixtures/manifest.worst.json
  * the pitch fits the form limit at every drop rung (worst-case values)
  * invariant pitch clauses survive every rung
  * the post fits X's weighted length at the strict bound
  * the project name fits the form cap
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"

PITCH_LIMIT = 500
NAME_LIMIT = 100
POST_LIMIT_STRICT = 280
URL_WEIGHT = 23

DIGIT = re.compile(r"[0-9]")
PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+)\}")
URL = re.compile(r"https?://\S+")
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")

errors = []


def fail(msg):
    errors.append(msg)


def read(path):
    return path.read_text(encoding="utf-8")


def scan(path, allowed_prefix):
    text = read(path)
    for lineno, line in enumerate(text.splitlines(), 1):
        for match in DIGIT.finditer(line):
            fail(f"{path.name}:{lineno}: literal digit {match.group(0)!r} in a template")
    for match in PLACEHOLDER.finditer(text):
        key = match.group(1)
        if not key.startswith(allowed_prefix + "."):
            fail(f"{path.name}: placeholder {{{key}}} is not in the {allowed_prefix}.* namespace")


def resolve(key, manifest):
    node = manifest
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(key)
        node = node[part]
    return str(node)


def render(text, manifest, where):
    def sub(match):
        try:
            return resolve(match.group(1), manifest)
        except KeyError:
            fail(f"{where}: unresolved placeholder {{{match.group(1)}}}")
            return match.group(0)

    return PLACEHOLDER.sub(sub, text)


def parse_pitch(path):
    drop_order = None
    clauses = []
    current = None
    for lineno, line in enumerate(read(path).splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"drop_order:\s*\[(.*)\]", line)
        if match:
            drop_order = [item.strip() for item in match.group(1).split(",") if item.strip()]
            continue
        if line == "clauses:":
            continue
        match = re.fullmatch(r"  - id:\s*([a-z_]+)", line)
        if match:
            current = {"id": match.group(1), "invariant": False, "text": ""}
            clauses.append(current)
            continue
        match = re.fullmatch(r"    invariant:\s*(true|false)", line)
        if match and current is not None:
            current["invariant"] = match.group(1) == "true"
            continue
        match = re.fullmatch(r'    text:\s*"(.*)"', line)
        if match and current is not None:
            current["text"] = match.group(1)
            continue
        fail(f"{path.name}:{lineno}: line outside the supported pitch subset: {line!r}")
    if drop_order is None:
        fail("pitch.yaml: missing drop_order")
        drop_order = []
    if not clauses:
        fail("pitch.yaml: no clauses parsed")
    return clauses, drop_order


def segment_weight(text):
    return sum(2 if CJK.match(ch) else 1 for ch in text)


def weighted_len(text):
    total = 0
    position = 0
    for match in URL.finditer(text):
        total += segment_weight(text[position:match.start()])
        total += URL_WEIGHT
        position = match.end()
    total += segment_weight(text[position:])
    return total


def main():
    manifest = json.loads(read(FIXTURES / "manifest.worst.json"))

    scan(ROOT / "beats.yaml", "demo")
    scan(ROOT / "post.template.txt", "test")
    scan(ROOT / "alt.template.txt", "test")
    scan(ROOT / "pitch.yaml", "test")

    name = read(ROOT / "name.txt").strip()
    if len(name) > NAME_LIMIT:
        fail(f"name.txt: {len(name)} characters > {NAME_LIMIT}")

    clauses, drop_order = parse_pitch(ROOT / "pitch.yaml")
    ids = [clause["id"] for clause in clauses]
    non_invariant = [clause["id"] for clause in clauses if not clause["invariant"]]
    for clause_id in drop_order:
        if clause_id not in ids:
            fail(f"drop_order: unknown clause id {clause_id}")
    if sorted(drop_order) != sorted(non_invariant):
        fail("drop_order must list exactly the non-invariant clause ids")

    update = "--update-golden" in sys.argv
    for rung in range(len(drop_order) + 1):
        dropped = set(drop_order[:rung])
        parts = [clause["text"] for clause in clauses if clause["id"] not in dropped]
        rendered = " ".join(parts)
        rendered = re.sub(r" +", " ", render(rendered, manifest, f"pitch rung {rung}")).strip()
        if len(rendered) > PITCH_LIMIT:
            fail(f"pitch rung {rung}: {len(rendered)} characters > {PITCH_LIMIT}")
        if "{" in rendered:
            fail(f"pitch rung {rung}: unresolved placeholder survived: {rendered}")
        for clause in clauses:
            if clause["invariant"] and clause["id"] in dropped:
                fail(f"pitch rung {rung}: invariant clause {clause['id']} dropped")
        golden = FIXTURES / f"pitch_golden_r{rung}.txt"
        if update:
            golden.write_text(rendered + "\n", encoding="utf-8")
        elif not golden.exists():
            fail(f"missing golden {golden.name}; run with --update-golden")
        elif read(golden).rstrip("\n") != rendered:
            fail(f"pitch rung {rung} drifted from {golden.name}")

    post = render(read(ROOT / "post.template.txt"), manifest, "post")
    post_weight = weighted_len(post)
    if post_weight > POST_LIMIT_STRICT:
        fail(f"post: weighted length {post_weight} > {POST_LIMIT_STRICT}")

    if errors:
        print(f"FAIL ({len(errors)} errors)")
        for error in errors:
            print(" -", error)
        return 1
    print("OK: digits, namespaces, pitch rungs and post length all pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
