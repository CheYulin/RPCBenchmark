#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")" && pwd -P)
exec "${PYTHON:-python3}" "$repo/python/rpcbench/build/entry.py" "$@"
