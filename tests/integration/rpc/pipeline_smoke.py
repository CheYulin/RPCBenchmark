#!/usr/bin/env python3
"""Bounded native pipeline, full-byte mismatch, RPC-error and histogram checks."""
import json
import pathlib
import subprocess
import sys


from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "tests"))
from rpcbench.validation.native import parse_output, validate, counters
from support.rpc_process import server, client

def main(binary):
    verified = subprocess.run([binary, "verify"], capture_output=True, text=True, timeout=6, check=True)
    proof = json.loads(verified.stdout.splitlines()[-1])
    assert proof == {"verified": True, "requests": 100, "waves": 12}
    with server(binary) as port:
        normal = client(binary, port)
        assert normal.returncode == 0, (normal.stdout, normal.stderr)
        validate(*parse_output(normal.stdout), 8, 32, 4096)
        synchronous = client(binary, port, "--pipeline", "1", "--caller", "sync")
        assert synchronous.returncode == 0, (synchronous.stdout, synchronous.stderr)
        config, result = parse_output(synchronous.stdout)
        validate(config, result, 1, 32, 4096)
        assert config["caller"] == "sync"
    with server(binary, ["--corrupt-response", "1"]) as port:
        corrupted = client(binary, port)
        counted = counters(corrupted)
        assert corrupted.returncode != 0 and counted["mismatches"] > 0 and counted["rpc_errors"] == 0
    with server(binary, ["--handler-us", "10000"]) as port:
        timed_out = client(binary, port, "--timeout-ms", "1")
        assert timed_out.returncode != 0 and counters(timed_out)["rpc_errors"] > 0
    for depth in ("0", "3", "17"):
        invalid = subprocess.run([binary, "client", "--pipeline", depth], capture_output=True, timeout=2)
        assert invalid.returncode != 0
    print("native pipeline barrier/reverse responses, full bytes, errors and histograms: PASS")


if __name__ == "__main__":
    main(str(pathlib.Path(sys.argv[1]).resolve()))
