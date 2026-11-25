"""Compatibility import for the modular SDK implementation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src"))
from rpcbench.workload.queued_campaign import (
    VALID,
    WindowDataError,
    decode_terminal,
    execute,
    planned_rows,
    summarize,
    validate_data,
)
