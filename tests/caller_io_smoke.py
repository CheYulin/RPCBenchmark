#!/usr/bin/env python3
"""Compatibility entry; canonical test lives in integration/rpc/caller_io_smoke.py."""
from pathlib import Path
import runpy
globals().update(runpy.run_path(str(Path(__file__).parent / "integration/rpc/caller_io_smoke.py"), run_name=__name__))
