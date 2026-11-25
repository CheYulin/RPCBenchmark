"""Compatibility import for the frozen POD selector."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'python'))
from rpcbench.analysis.selection import selected_seed17_mod64 as selected
