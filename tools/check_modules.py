#!/usr/bin/env python3
"""Run the repository's test catalog CLI."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from rpcbench.suites.cli import main

if __name__ == '__main__':
    sys.exit(main())
