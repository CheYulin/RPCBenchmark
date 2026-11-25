"""Compatibility entry. Implementation is in rpcbench.observe.exact_profile."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from rpcbench.observe import exact_profile as _implementation

sys.modules[__name__] = _implementation
