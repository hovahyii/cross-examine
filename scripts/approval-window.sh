#!/usr/bin/env bash
# Approval window for the first commit of the Contextmaxxing entry.
#
# Run from anywhere:  bash scripts/approval-window.sh
#
# Order: identity gate -> build -> abort -> validate -> abort unless ^VALID
#        -> check_schemas (exit 2 = SKIP, recorded verbatim) -> schema gate
#        -> status snapshot -> commit -> receipt.
#
# Exit codes: 0 = committed; 1 = aborted (identity, build, validation, schema).
# Nothing is staged or committed unless every gate passes.

set -o pipefail

cd "$(dirname "$0")/.." || exit 1

# --- Gate 0: public identity ------------------------------------------------
# The repo is public until winners are announced. Never commit with a
# personal address (the host global identity is hovahyii@gmail.com).
# Expected identity comes from $CX_COMMIT_EMAIL, else the first line of
# .git-identity. Either choice passes; a personal address always aborts.
local_name=$(git config --local --get user.name || true)
local_email=$(git config --local --get user.email || true)
global_email=$(git config --global --get user.email || true)
expected_email=${CX_COMMIT_EMAIL:-}
if [ -z "$expected_email" ] && [ -f .git-identity ]; then
  expected_email=$(head -n 1 .git-identity)
fi

if [ -z "$local_name" ] || [ -z "$local_email" ]; then
  echo "ABORT_IDENTITY: repo-local user.name and user.email must be set."
  exit 1
fi
if [ "$local_email" = "$global_email" ]; then
  echo "ABORT_IDENTITY: repo-local user.email equals the global personal address (${global_email})."
  exit 1
fi
if [ -z "$expected_email" ]; then
  echo "ABORT_IDENTITY: no expected identity. Set CX_COMMIT_EMAIL or create .git-identity."
  exit 1
fi
if [ "$local_email" != "$expected_email" ]; then
  echo "ABORT_IDENTITY: user.email is '${local_email}', expected '${expected_email}'."
  exit 1
fi
echo "identity: ${local_name} <${local_email}>"

# --- Schema gate, with a pre-flight so the abort path is exercised every run -
schema_gate() {
  case "$1" in
    0|2) return 0 ;;
    *) echo "ABORT_SCHEMA: check_schemas exit $1"; return 1 ;;
  esac
}

# Pre-flight: the gate must accept 0 and 2, and reject 1.
if ! { schema_gate 0 && schema_gate 2 && ! schema_gate 1 >/dev/null 2>&1; }; then
  echo ABORT_GATE_SELFTEST
  exit 1
fi

mkdir -p .git/cx

echo "== build_index =="
python3 corpus/dev/build_index.py | tee .git/cx/build.txt || { echo "ABORT_BUILD"; exit 1; }

echo "== validate_key =="
python3 corpus/validate_key.py --split dev | tee .git/cx/valid.txt || { echo "ABORT_VALIDATE"; exit 1; }
grep -q '^VALID' .git/cx/valid.txt || { echo "ABORT_NOT_VALID"; exit 1; }

echo "== check_schemas (exit 2 = SKIP, recorded) =="
python3 detect/check_schemas.py 2>&1 | tee .git/cx/schemas.txt
schema_status=${PIPESTATUS[0]}
echo "check_schemas exit: ${schema_status}" | tee -a .git/cx/schemas.txt
schema_gate "$schema_status" || exit 1

git status --porcelain > .git/cx/status.txt

{
  cat .git/cx/valid.txt
  echo
  cat corpus/dev/commitment.txt
  echo
  cat .git/cx/schemas.txt
  echo
  echo "== approval-window.sh sha256 =="
  sha256sum scripts/approval-window.sh
  echo
  echo "== git status --porcelain (pre-add) =="
  cat .git/cx/status.txt
} > .git/cx/commit-msg.txt

git add -A
git commit -F .git/cx/commit-msg.txt || exit 1

echo "== receipt =="
git rev-parse HEAD
