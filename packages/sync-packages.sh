#!/bin/bash
# Find installed packages missing from the categorised Brewfiles.
#
# The implementation is sync-packages.py; this wrapper stays because the path
# `packages/sync-packages.sh` is what the READMEs, docs/ and the closing hint in
# install-packages.sh all tell you to run.
#
#   ./packages/sync-packages.sh                Report drift by suggested category
#   ./packages/sync-packages.sh --apply        Write the suggestions in
#   ./packages/sync-packages.sh --show-deps    Include the dependency bucket
#   ./packages/sync-packages.sh --json         Machine-readable output
#   ./packages/sync-packages.sh --help         Full help

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 is required by sync-packages.py" >&2
  exit 1
fi

exec python3 "${SCRIPT_DIR}/sync-packages.py" "$@"
