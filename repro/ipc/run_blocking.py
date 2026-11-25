#!/usr/bin/env python3
"""Compatibility entry for the canonical IPC blocking runner."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from rpcbench.runners.ipc.blocking import main, case


if __name__ == "__main__":
    main()
