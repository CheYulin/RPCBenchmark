#!/usr/bin/env python3
"""Compatibility entry; canonical test lives in integration/rpc/pipeline_smoke.py."""
from pathlib import Path
import runpy
globals().update(runpy.run_path(str(Path(__file__).parent / "integration/rpc/pipeline_smoke.py"), run_name=__name__))
