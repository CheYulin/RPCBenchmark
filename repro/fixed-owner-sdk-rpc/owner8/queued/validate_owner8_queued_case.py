"""Compatibility import for the modular SDK implementation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "python"))
from rpcbench.validation.sdk.queued_case import (
    main,
    validate_case,
)


if __name__ == "__main__":
    raise SystemExit(main())
