"""Opt-in Linux observers. Importing a module never attaches probes."""

from pathlib import Path

BPF_SOURCE_ROOT = Path(__file__).resolve().parents[3] / "src" / "observe" / "bpf"
