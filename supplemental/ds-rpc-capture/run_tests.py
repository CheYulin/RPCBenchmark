#!/usr/bin/env python3
"""Compatibility entry for the capture ABI and DSO integration suite."""
from pathlib import Path
import runpy

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]
    runpy.run_path(str(root / 'tests/integration/capture/run_dso.py'), run_name='__main__')
