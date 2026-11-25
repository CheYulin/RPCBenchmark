"""Compatibility entry. Implementation is in rpcbench.analysis.intervals."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from rpcbench.analysis import intervals as _implementation

sys.modules[__name__] = _implementation
