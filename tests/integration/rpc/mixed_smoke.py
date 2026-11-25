#!/usr/bin/env python3
"""Check two mixed payload classes against the same phase and drain boundary."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "tests")]
from rpcbench.validation.native import validate_stats
from support.rpc_process import client, server


def main(binary):
    with server(binary, ["--mixed"]) as port:
        result = client(binary, port, "--pipeline", "1", "--mixed")
    result.check_returncode()
    metadata, tiny, bulk = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    assert metadata["record"] == "mixed" and metadata["connections"] == 32
    assert metadata["peak_native"] == [1] * 32
    assert metadata["phase_start_ns"] < metadata["phase_end_ns"] <= metadata["common_drain_end_ns"]
    validate_stats(tiny, 24, 4096)
    validate_stats(bulk, 8, 1048576)
    assert tiny["elapsed_s"] == bulk["elapsed_s"]
    print("mixed tiny/bulk: payload, counts, depth and common timebase passed")


if __name__ == "__main__":
    main(str(Path(sys.argv[1]).resolve()))
