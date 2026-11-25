"""Compatibility import; maintained parser is rpcbench.analysis.perf."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from rpcbench.analysis.perf import symbol_name, summarize_script, record_metadata, warning_counts
