#!/usr/bin/env bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
export PYTHONPATH="$repo/python${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python3}" -B -m rpcbench.verification "$@"
