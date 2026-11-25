#!/usr/bin/env python3
"""Run the native_pipeline benchmark worker from a source checkout."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from rpcbench.runners.native_pipeline import main

if __name__ == "__main__":
    raise SystemExit(main())
