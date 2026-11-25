"""Compatibility import for the modular SDK implementation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from rpcbench.validation.sdk.strict32 import (
    CALLERS,
    LEAD_NS,
    MAX_LATENESS_NS,
    MAX_NS,
    RATE,
    SCOPE,
    _integer,
    _ratio,
    decide_backend_comparison,
    decide_calibration,
    nearest_rank_ns,
    validate_arrivals,
    validate_rpc_rows,
)
