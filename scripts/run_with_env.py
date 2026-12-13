#!/usr/bin/env python3
"""Run a command with D:\\Contextmaxxing\\.env loaded into its environment.

The API key lives in .env (gitignored). This wrapper parses KEY=VALUE entries
quietly, never prints or logs a value, and lets an existing environment
variable win. Used for commands that do not load .env themselves, notably the
full_context main path in detect/client.py.

Usage:
  python3 scripts/run_with_env.py python3 detect/client.py \
      --case test-001 --split test --condition full_context
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env_file(path):
    """Set KEY=VALUE entries from .env for names not already in os.environ."""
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


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: run_with_env.py <command> [args...]", file=sys.stderr)
        sys.exit(2)
    load_env_file(ROOT / ".env")
    sys.exit(subprocess.call(sys.argv[1:]))
