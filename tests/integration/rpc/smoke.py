#!/usr/bin/env python3
"""Adapter-level Echo integration; shared accounting and process fixtures."""
import json
import subprocess
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "tests"))
from rpcbench.validation.native import validate_stats
from support.rpc_process import server


def main(binary, server_flags):
    with server(binary, ["--handler-us", "10", *server_flags]) as port:
        result = subprocess.run(
            [binary, "client", "--port", port, "--workers", "4", "--concurrency", "4",
             "--payload", "256", "--warmup", "1", "--seconds", "1"],
            capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise RuntimeError(f"client failed: {result.stdout}\n{result.stderr}")
        assert "WARMUP_DONE" in result.stderr
        stats = json.loads(result.stdout)
        validate_stats(stats, 4, 256)
        print(f'{stats["framework"]}: {stats["success"]} valid replies')


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
