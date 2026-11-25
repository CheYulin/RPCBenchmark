"""Compatibility entry. Implementation is in rpcbench.observe.owned_sched8."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'python'))
from rpcbench.observe import owned_sched8 as _implementation

if __name__ == '__main__':
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
