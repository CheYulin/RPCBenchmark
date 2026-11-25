"""Compatibility import for the modular SDK implementation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from rpcbench.validation.sdk.bounded32 import (
    ADMISSION_PROFILE,
    decide_backend_comparison,
    decide_calibration,
    nearest_rank_sensitivity_ns,
    validate_arrivals,
    validate_rpc_rows,
)
