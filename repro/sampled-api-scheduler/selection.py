"""Compatibility import for the scheduler phase selector."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from rpcbench.analysis.selection import MASK, mix, selected_scheduler_phase as selected
