#!/usr/bin/env python3
"""Single entry: catalog, plan, run, report. See docs/benchmark/README.md."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "python"))
from rpcbench.benchmark.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
