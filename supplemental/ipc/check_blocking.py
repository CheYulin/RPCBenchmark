#!/usr/bin/env python3
"""Compatibility entry for the shared real-process IPC lifecycle suite."""
from pathlib import Path
import runpy
import sys

if __name__ == '__main__':
    sys.argv += ['--strategy', 'blocking']
    runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tests/integration/ipc/wait_lifecycle.py'), run_name='__main__')
