#!/usr/bin/env bash
set -euo pipefail
REPO_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
readonly REPO_DIR
export PYTHONPATH="${REPO_DIR}/python${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python3}" -B -m rpcbench.verification "$@"
