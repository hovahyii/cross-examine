#!/usr/bin/env python3
"""Machine-check the dependency inventory and the corpus redistribution flags.

Checks performed:

  * every third-party import in tracked Python files is declared both in
    requirements-dev.txt and in THIRD_PARTY.md, and every declared package is
    actually used (no silent drift in either direction);
  * every corpus lock entry has the fields corpus/lock.schema.json requires,
    and its `redistribute` flag agrees with what is committed:
      true  -> the source document is in the repo and its SHA-256 matches,
      false -> no source document is committed and a fetch script/URL exists;
  * the graph viewer loads only local assets (no CDN scripts, styles or fonts).

Stdlib only. Exits 0 when everything agrees, 1 otherwise.
"""
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements-dev.txt"
THIRD_PARTY = ROOT / "THIRD_PARTY.md"

LOCK_REQUIRED = ["doc_id", "source_url", "license", "redistribute", "modified",
                 "pii", "sha256", "fetched_at", "parser_version"]
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DEPS_BLOCK = re.compile(r"<!-- deps:begin -->\n(.*?)<!-- deps:end -->", re.S)
HTML_ASSET = re.compile(r"<(?:script|link)\b[^>]*?\b(?:src|href)=\"([^\"]+)\"", re.I)
CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)")
CSS_IMPORT = re.compile(r"@import\s+(?:url\()?\s*['\"]?([^'\")\s;]+)")


def normalize(name):
    return name.strip().lower().replace("-", "_")


def tracked_files():
    """Git-tracked files; falls back to a directory walk when git is unavailable."""
    try:
        proc = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    except OSError:
        proc = None
    if proc is not None and proc.returncode == 0:
        names = [n for n in proc.stdout.decode("utf-8").split("\0") if n]
        return [ROOT / n for n in names]
    return sorted(p for p in ROOT.rglob("*")
                  if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts)


def imports_of(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def requirement_names():
    names = set()
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            match = re.match(r"[A-Za-z0-9_.\-]+", line)
            if match:
                names.add(normalize(match.group(0)))
    return names


def declared_dependencies():
    text = THIRD_PARTY.read_text(encoding="utf-8")
    match = DEPS_BLOCK.search(text)
    if not match:
        raise SystemExit("THIRD_PARTY.md: missing deps:begin/deps:end JSON block")
    raw = "\n".join(line for line in match.group(1).splitlines()
                   if not line.strip().startswith("```"))
    data = json.loads(raw)
    return {normalize(entry["name"]): entry for entry in data["dependencies"]}


def check_imports(errors):
    files = [p for p in tracked_files() if p.suffix == ".py" and p.is_file()]
    # Local modules: file stems, plus top-level package directories (e.g. `eval/`).
    local = {p.stem for p in files}
    local.update(p.relative_to(ROOT).parts[0] for p in files)
    third_party = {}
    for path in files:
        for name in imports_of(path):
            if name in sys.stdlib_module_names or name in local:
                continue
            third_party.setdefault(name, set()).add(
                str(path.relative_to(ROOT)).replace("\\", "/"))

    requirements = requirement_names()
    declared = declared_dependencies()
    for name, users in sorted(third_party.items()):
        if normalize(name) not in requirements:
            errors.append(f"third-party import {name!r} ({', '.join(sorted(users))}) "
                          "is not in requirements-dev.txt")
        if normalize(name) not in declared:
            errors.append(f"third-party import {name!r} ({', '.join(sorted(users))}) "
                          "is not declared in THIRD_PARTY.md")
    for name in sorted(requirements - set(third_party)):
        errors.append(f"requirements-dev.txt declares {name!r}, but nothing imports it")
    for name in sorted(set(declared) - requirements):
        errors.append(f"THIRD_PARTY.md declares {name!r}, but requirements-dev.txt does not")
    return len(files), third_party


def check_corpus(errors):
    locks = sorted((ROOT / "corpus").glob("*/lock.json"))
    if not locks:
        errors.append("no corpus/*/lock.json found")
    tracked = {p.resolve() for p in tracked_files()}
    total = redistributed = withheld = 0
    for lock_path in locks:
        split_dir = lock_path.parent
        entries = json.loads(lock_path.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or not entries:
            errors.append(f"{lock_path.name}: expected a non-empty list")
            continue
        for entry in entries:
            label = f"{lock_path.parent.name}/lock.json {entry.get('doc_id', '?')}"
            missing = [field for field in LOCK_REQUIRED if field not in entry]
            if missing:
                errors.append(f"{label}: missing fields {missing}")
                continue
            if not isinstance(entry["redistribute"], bool):
                errors.append(f"{label}: redistribute is not a boolean")
            if not SHA256.match(entry["sha256"]):
                errors.append(f"{label}: sha256 is not 64 lowercase hex chars")
            if not entry["license"]:
                errors.append(f"{label}: empty license")
            total += 1
            sources = []
            source_dir = split_dir / "source"
            if source_dir.is_dir():
                sources = sorted(p for p in source_dir.glob(f"{entry['doc_id']}_*")
                                 if p.is_file())
            if entry["redistribute"]:
                redistributed += 1
                if len(sources) != 1:
                    errors.append(f"{label}: redistribute=true but "
                                  f"{len(sources)} source files committed")
                    continue
                digest = hashlib.sha256(sources[0].read_bytes()).hexdigest()
                if digest != entry["sha256"]:
                    errors.append(f"{label}: sha256 mismatch for {sources[0].name}: "
                                  f"lock={entry['sha256']} file={digest}")
                if sources[0].resolve() not in tracked:
                    errors.append(f"{label}: {sources[0].name} is not tracked by git")
            else:
                withheld += 1
                if sources:
                    errors.append(f"{label}: redistribute=false but "
                                  f"{[p.name for p in sources]} committed")
                if not entry.get("fetch_script") and not entry.get("source_url"):
                    errors.append(f"{label}: redistribute=false without fetch_script "
                                  "or source_url")
    return total, redistributed, withheld


def check_frontend(errors):
    files = [p for p in tracked_files() if p.suffix in {".html", ".css"} and p.is_file()]
    assets = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        if path.suffix == ".html":
            candidates = HTML_ASSET.findall(text)
        else:
            candidates = CSS_URL.findall(text) + CSS_IMPORT.findall(text)
        for url in candidates:
            assets += 1
            if re.match(r"^(https?:)?//", url.strip()):
                errors.append(f"{rel}: external asset {url!r}")
    return assets


def main():
    errors = []
    py_files, third_party = check_imports(errors)
    docs, redistributed, withheld = check_corpus(errors)
    assets = check_frontend(errors)
    if errors:
        for error in errors:
            print(f"ERROR {error}", file=sys.stderr)
        print("DEP_CHECK FAILED")
        return 1
    names = ", ".join(sorted(third_party)) or "none"
    print(f"DEP_CHECK OK: python_files={py_files} third_party=[{names}] "
          f"corpus_docs={docs} redistribute_true={redistributed} "
          f"redistribute_false={withheld} frontend_assets={assets} (all local)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
