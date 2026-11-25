"""Compatibility entry. Implementation is in rpcbench.observe.pod."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'python'))
from rpcbench.observe import pod as _implementation

sys.modules[__name__] = _implementation
