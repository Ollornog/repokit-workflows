#!/usr/bin/env bash
# Repository test suite (CI and pre-push): unit and structure tests, then actionlint with shellcheck.
# Requires Python 3, bash, jq, yq and Docker. A missing tool aborts the run; nothing is skipped.
set -euo pipefail

cd "$(dirname "$0")/.."

# Text-only changes (decided by the kit's scripts/_nur_text.sh) run only the hygiene suite, which includes the text
# checks.
if grund="$(scripts/_nur_text.sh)"; then
  echo "$grund"
  python3 tests/test_repo.py
  exit 0
fi
echo "$grund"

for tool in python3 bash jq yq docker; do
  command -v "$tool" >/dev/null || { echo "✗ $tool not found" >&2; exit 1; }
done

python3 tests/run_all.py

# actionlint from the pinned image (tools/actionlint.Dockerfile); it runs shellcheck on every run block.
# Except auto-merge.yml: actionlint writes a run script into shellcheck's stdin BEFORE it starts the process
# (rhysd/actionlint#763), so a script larger than the pipe buffer (64 KiB on Linux) hangs it forever. The `check` step
# of auto-merge.yml is larger; its file is linted without shellcheck, and tests/test_decide.py runs shellcheck over
# every run block of it. tests/test_workflows.py keeps every other run block below the limit.
image="repokit-workflows-actionlint:local"
docker build --quiet -t "$image" -f tools/actionlint.Dockerfile tools >/dev/null
others=()
for f in .github/workflows/*.yml; do
  [ "$f" = .github/workflows/auto-merge.yml ] || others+=("$f")
done
docker run --rm --network none -v "$PWD:/repo:ro" -w /repo "$image" "${others[@]}"
docker run --rm --network none -v "$PWD:/repo:ro" -w /repo "$image" -shellcheck= .github/workflows/auto-merge.yml
echo "✓ actionlint"

# The grype pin of the weekly rebuild check must resolve: Dependabot raises it, and this run verifies the raise.
grype="$(sed -nE 's/^FROM (anchore\/grype:v[0-9.]+@sha256:[0-9a-f]{64})[[:space:]]*$/\1/p' grype.Dockerfile)"
[ -n "$grype" ] || { echo "✗ grype.Dockerfile has no pinned FROM line" >&2; exit 1; }
docker run --rm "$grype" version | grep -E '^Version:'
echo "✓ grype pin resolves"
