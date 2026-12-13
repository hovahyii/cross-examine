#!/usr/bin/env python3
"""Render the README's data-driven sections from table/ and audit its digits.

Every number in README.md must be generated from table/ or ledger/ (or carry
an explicit source citation). The generated regions are delimited by

    <!-- BEGIN GENERATED: <name> -->
    ...
    <!-- END GENERATED: <name> -->

and are rewritten from table/summary.json, table/by_stratum.json and
table/manifest.json. Outside those regions a line containing a digit is only
allowed when it cites a source that exists in the repository:

    <!-- digits: <repo-relative path> -->

Code fences are exempt (commands, JSON, URLs).

Usage:
  python3 scripts/render_readme.py            # rewrite the generated regions
  python3 scripts/render_readme.py --check    # verify regions + digit audit
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
TABLE = ROOT / "table"
SCALE_TABLE = TABLE / "scale"

REGION = re.compile(
    r"<!-- BEGIN GENERATED: ([a-z_]+) -->\n(.*?)<!-- END GENERATED: \1 -->",
    re.S)
BEGIN = re.compile(r"^<!-- BEGIN GENERATED: ([a-z_]+) -->$")
END = re.compile(r"^<!-- END GENERATED: ([a-z_]+) -->$")
DIGIT_SOURCE = re.compile(r"<!--\s*digits:\s*([^>\s]+)\s*-->")
FENCE = re.compile(r"^\s*```")


def load_table(table_dir=TABLE):
    summary = json.loads((table_dir / "summary.json").read_text(encoding="utf-8"))
    strata = json.loads((table_dir / "by_stratum.json").read_text(encoding="utf-8"))
    manifest = json.loads((table_dir / "manifest.json").read_text(encoding="utf-8"))
    return summary, strata, manifest


def metric(value):
    """Round for display; the exact values stay in table/."""
    return "n/a" if value is None else f"{value:.3f}"


def number(value):
    return f"{value:,}"


def render_facts(manifest, table_rel="table"):
    case = ", ".join(manifest["case_ids"])
    model = manifest["model"]["name"]
    commit = (manifest.get("code_commit") or "unknown")[:12]
    return (f"**Frozen table** (`{table_rel}/manifest.json`): split `{manifest['split']}` · "
            f"case `{case}` · model `{model}` · conditions {len(manifest['conditions'])} · "
            f"code commit `{commit}` · frozen {manifest['date']}.")


def render_results(summary, strata, manifest, table_rel="table"):
    conditions = manifest["conditions"]
    lines = [
        "| condition | pair recall | adjudicated precision | citation accuracy "
        "| hard-neg specificity | model calls | tokens in / out | latency |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for cond in conditions:
        row = summary["conditions"][cond]
        lines.append(
            f"| `{cond}` | {metric(row['pair_recall'])} | {metric(row['adjudicated_precision'])} "
            f"| {metric(row['citation_accuracy'])} | {metric(row['hard_negative_specificity'])} "
            f"| {number(row['model_calls'])} | {number(row['tokens_in'])} / {number(row['tokens_out'])} "
            f"| {number(row['latency_ms'])} ms |")

    pairs = {"contradiction": 0, "precedence_only": 0, "hard_negative": 0}
    for entry in strata[conditions[0]].values():
        pairs[entry["class"]] += entry["pairs"]
    keyed = sum(pairs.values())
    lines.append("")
    lines.append(
        f"Key: {keyed} keyed pairs ({pairs['contradiction']} contradiction, "
        f"{pairs['precedence_only']} precedence-only, {pairs['hard_negative']} hard negative); "
        f"values rounded to three decimals, exact values in `{table_rel}/summary.json` and "
        f"`{table_rel}/by_stratum.json`.")
    return "\n".join(lines)


def render_strata(strata, manifest):
    conditions = manifest["conditions"]
    names = sorted(
        {name for cond in conditions for name, entry in strata[cond].items()
         if entry["class"] != "hard_negative"},
        key=lambda name: (0 if name.startswith("trap") else 1, name))
    header = "| stratum | class | " + " | ".join(f"`{c}`" for c in conditions) + " |"
    sep = "| --- | --- | " + " | ".join("---" for _ in conditions) + " |"
    lines = [header, sep]
    for name in names:
        cls = strata[conditions[0]][name]["class"]
        cells = [metric(strata[cond].get(name, {}).get("pair_recall")) for cond in conditions]
        lines.append(f"| `{name}` | {cls} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_warnings(summary, manifest):
    conditions = manifest["conditions"]
    lines = []
    for warning in manifest.get("warnings", []):
        cond, _, message = warning.partition(":")
        cond = cond.strip()
        row = summary["conditions"].get(cond, {})
        suffix = ""
        if row.get("validation_valid") is False:
            suffix = ", kept and scored, not deleted (`table/manifest.json` warning)"
        lines.append(f"- `{cond}`: {message.strip()}{suffix}.")
    for cond in conditions:
        row = summary["conditions"][cond]
        if row["adjudicated_precision"] is None and row["predicted_edges"] == 0:
            lines.append(
                f"- `{cond}`: returned no edges, so adjudicated precision and citation "
                "accuracy are undefined (`n/a`), not zero.")
    multi = [cond for cond in conditions if summary["conditions"][cond]["model_calls"] > 1]
    if multi:
        calls = ", ".join(
            f"`{cond}` {summary['conditions'][cond]['model_calls']}" for cond in multi)
        lines.append(f"- Multi-call condition(s): {calls}; every other condition made one call.")
    return "\n".join(lines)


def render_all():
    summary, strata, manifest = load_table(TABLE)
    rendered = {
        "facts": render_facts(manifest, "table"),
        "results": render_results(summary, strata, manifest, "table"),
        "strata": render_strata(strata, manifest),
        "warnings": render_warnings(summary, manifest),
    }
    if (SCALE_TABLE / "manifest.json").is_file():
        s_summary, s_strata, s_manifest = load_table(SCALE_TABLE)
        s_warnings = render_warnings(s_summary, s_manifest)
        if not s_warnings:
            s_warnings = "- All conditions passed schema validation."
        rendered.update({
            "scale_facts": render_facts(s_manifest, "table/scale"),
            "scale_results": render_results(s_summary, s_strata, s_manifest, "table/scale"),
            "scale_strata": render_strata(s_strata, s_manifest),
            "scale_warnings": s_warnings,
        })
    return rendered


def replace_regions(text, rendered):
    seen = []

    def sub(match):
        name = match.group(1)
        seen.append(name)
        if name not in rendered:
            raise SystemExit(f"render: no renderer for region {name!r}")
        return (f"<!-- BEGIN GENERATED: {name} -->\n{rendered[name].rstrip()}\n"
                f"<!-- END GENERATED: {name} -->")

    new_text = REGION.sub(sub, text)
    if sorted(seen) != sorted(rendered):
        missing = sorted(set(rendered) - set(seen))
        raise SystemExit(f"render: README is missing generated regions: {missing}")
    if len(seen) != len(set(seen)):
        raise SystemExit("render: duplicate generated region in README")
    return new_text


def audit(text):
    """Digits outside code fences must be generated or source-cited."""
    errors = []
    in_fence = False
    region = None
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = BEGIN.match(stripped)
        if match:
            if region is not None:
                errors.append(f"README.md:{lineno}: nested generated region {match.group(1)!r}")
            region = match.group(1)
            continue
        match = END.match(stripped)
        if match:
            if region != match.group(1):
                errors.append(f"README.md:{lineno}: unmatched END for region {match.group(1)!r}")
            region = None
            continue
        visible = re.sub(r"<!--.*?-->", "", line)
        if not re.search(r"\d", visible):
            continue
        if region is not None:
            continue
        cited = DIGIT_SOURCE.search(line)
        if not cited:
            errors.append(
                f"README.md:{lineno}: digit outside a generated region without a source "
                f"citation: {stripped!r}")
            continue
        source = cited.group(1)
        if not (ROOT / source).exists():
            errors.append(f"README.md:{lineno}: cited source does not exist: {source}")
    if in_fence:
        errors.append("README.md: unclosed code fence")
    if region is not None:
        errors.append(f"README.md: unclosed generated region {region!r}")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="verify README.md is up to date and free of hand-typed digits")
    args = ap.parse_args()

    text = README.read_text(encoding="utf-8")
    rendered = render_all()
    new_text = replace_regions(text, rendered)

    if not args.check:
        README.write_text(new_text, encoding="utf-8", newline="\n")
        print("README_RENDER OK: generated regions rewritten from table/")
        return 0

    errors = []
    if new_text != text:
        errors.append("README.md is stale: run python3 scripts/render_readme.py")
    errors.extend(audit(text))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        print("README_CHECK FAILED")
        return 1
    print("README_CHECK OK: regions current, no hand-typed digits outside code fences")
    return 0


if __name__ == "__main__":
    sys.exit(main())
