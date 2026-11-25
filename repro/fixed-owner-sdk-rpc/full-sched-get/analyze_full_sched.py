"""Compatibility entry. Implementation is in rpcbench.analysis.full_sched."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'python'))
from rpcbench.analysis import full_sched as _implementation

if __name__ == '__main__':
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
