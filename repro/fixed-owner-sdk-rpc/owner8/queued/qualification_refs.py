"""Compatibility import for the modular SDK implementation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "python"))
from rpcbench.validation.sdk.queued_refs import (
    ADMISSION_PROFILE,
    MAX_BYTES,
    _case,
    load_qualification,
    store_qualification,
)
