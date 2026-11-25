#!/usr/bin/env python3
"""Verify bounded failure after killing an idle peer, then explicit cleanup/reuse."""
import argparse
import json
from pathlib import Path
import selectors
import subprocess
import time
import uuid


def start(binary, name):
    server = subprocess.Popen([binary, name, "server", "--workers", "1"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    with selectors.DefaultSelector() as selector:
        selector.register(server.stdout, selectors.EVENT_READ)
        if not selector.select(5) or server.stdout.readline().strip() != "READY":
            server.kill()
            server.wait()
            raise RuntimeError("server not ready")
    return server


def check(binary):
    name = "rpc_failure_" + uuid.uuid4().hex
    server = None
    try:
        server = start(binary, name)
        server.kill()
        server.wait()
        begin = time.monotonic()
        command = [binary, name, "client", "--workers", "1", "--payload", "64",
                   "--warmup", "1", "--seconds", "1", "--timeout-ms", "200"]
        failed = subprocess.run(command, capture_output=True, text=True, timeout=4)
        elapsed = time.monotonic() - begin
        assert failed.returncode != 0, failed.stdout
        subprocess.run([binary, name, "cleanup"], check=True, timeout=3)
        server = start(binary, name)
        recovered = subprocess.run(command, capture_output=True, text=True, timeout=6)
        assert recovered.returncode == 0, recovered.stderr
        assert json.loads(recovered.stdout)["errors"] == 0
        print(json.dumps({"binary": Path(binary).name, "idle_peer_sigkill": "bounded failure",
                          "failure_exit": failed.returncode, "failure_seconds": elapsed,
                          "diagnostic": failed.stderr.strip(), "explicit_cleanup_and_reuse": "passed"}), flush=True)
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(3)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        subprocess.run([binary, name, "cleanup"], check=True, timeout=3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binaries", nargs="+")
    args = parser.parse_args()
    for binary in args.binaries:
        check(str(Path(binary).resolve()))
