#!/usr/bin/env python3
"""Compatibility entry; canonical test lives in unit/validation/pipeline_counters_test.py."""
from pathlib import Path
import runpy
globals().update(runpy.run_path(str(Path(__file__).parent / "unit/validation/pipeline_counters_test.py"), run_name=__name__))
