#!/usr/bin/env python3
"""Compatibility entry for the canonical IPC concurrency runner."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from rpcbench.runners.ipc.concurrency import main, case


if __name__ == "__main__":
    main()
