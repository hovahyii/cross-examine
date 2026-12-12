#!/usr/bin/env python3
"""Meta-validate detect/*.schema.json and check fixtures against them.

This is the JSON Schema layer that validate_graph.py deliberately omits.
Requires the third-party `jsonschema` package; exits 2 if it is unavailable.

Exit codes: 0 all checks pass, 1 a schema or fixture failed, 2 dependency
missing or IO error.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    import jsonschema
except ImportError:
    print("SKIP: jsonschema is not installed", file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures" / "dev-001"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    failures = 0
    graph_schema = load(ROOT / "graph.schema.json")
    run_schema = load(ROOT / "run.schema.json")

    for name, schema in (("graph", graph_schema), ("run", run_schema)):
        try:
            jsonschema.Draft202012Validator.check_schema(schema)
            print(f"schema {name}: meta-valid")
        except jsonschema.SchemaError as exc:
            failures += 1
            print(f"schema {name}: INVALID: {exc.message}")

    checks = [
        ("graph.valid.json", graph_schema),
        ("run.valid.json", run_schema),
    ]
    for filename, schema in checks:
        errors = list(
            jsonschema.Draft202012Validator(schema).iter_errors(load(FIXTURES / filename))
        )
        if errors:
            failures += 1
            print(f"fixture {filename}: {len(errors)} schema error(s)")
            for error in errors:
                print(f"  - {error.message}")
        else:
            print(f"fixture {filename}: schema-valid")

    invalid_errors = list(
        jsonschema.Draft202012Validator(graph_schema).iter_errors(
            load(FIXTURES / "graph.invalid.json")
        )
    )
    print(f"fixture graph.invalid.json: {len(invalid_errors)} schema error(s) (expected > 0)")
    if not invalid_errors:
        failures += 1
        print("  expected the invalid fixture to violate the schema")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
