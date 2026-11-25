#!/usr/bin/env python3
"""Native TCP matrix entry point, with imports kept for the historical bulk gate."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from rpcbench.runners import native_matrix


def __getattr__(name):
    return getattr(native_matrix, name)


if __name__ == "__main__":
    raise SystemExit(native_matrix.main())
