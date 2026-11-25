#!/usr/bin/env bash
set -euo pipefail
REPO_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
readonly REPO_DIR
exec "${PYTHON:-python3}" "${REPO_DIR}/python/rpcbench/build/entry.py" "$@"
