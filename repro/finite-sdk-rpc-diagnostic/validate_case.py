"""Compatibility import for the modular SDK implementation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from rpcbench.validation.sdk.finite_case import (
    load,
    need,
    quantile,
    validate_metric,
)
