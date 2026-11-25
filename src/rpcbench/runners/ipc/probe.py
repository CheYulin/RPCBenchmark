#!/usr/bin/env python3
"""Two independent processes; functional probe, not the matched Linux matrix."""
import argparse
import json
import pathlib
import platform
import selectors
import subprocess
import uuid
from datetime import datetime, timezone


def run_case(binary, payload, repeat, out):
    name = "rpc_probe_" + uuid.uuid4().hex
    server = subprocess.Popen([binary, name, "server", "--workers", "1"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(server.stdout, selectors.EVENT_READ)
            if not selector.select(5) or server.stdout.readline().strip() != "READY":
                raise RuntimeError("server not ready")
        client = subprocess.run([binary, name, "client", "--workers", "1", "--payload", str(payload),
                                 "--warmup", "1", "--seconds", "1"],
                                capture_output=True, text=True, timeout=8)
        if client.returncode:
            raise RuntimeError(client.stdout + client.stderr)
        stats = json.loads(client.stdout)
        assert "WARMUP_DONE" in client.stderr
        assert stats["errors"] == 0 and stats["success"] == stats["attempts"] > 0
        assert stats["active_lanes"] == 1 and stats["payload"] == payload
        assert stats["samples"] == sum(n for _, n in stats["histogram"])
        assert 0 < stats["p50_us"] <= stats["p95_us"] <= stats["p99_us"] <= stats["p999_us"]
        stats.update(repeat=repeat, server_pid=server.pid, utc=datetime.now(timezone.utc).isoformat())
        out.write(json.dumps(stats) + "\n")
        out.flush()
        print(f'{payload} B repeat {repeat}: {stats["success"]} valid replies, p50={stats["p50_us"]} us')
    finally:
        server.terminate()
        try:
            server.wait(3)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        subprocess.run([binary, name, "cleanup"], check=True, timeout=3)
    if server.returncode:
        raise RuntimeError(f"server exit {server.returncode}: {server.stderr.read()}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    parser.add_argument("output", type=pathlib.Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "environment.json").write_text(json.dumps({
        "platform": platform.platform(), "machine": platform.machine(),
        "boost_version": "1.87.0", "scope": "single lane functional probe; no CPU affinity",
        "warmup_s": 1, "measurement_s": 1, "queue_capacity": 1,
        "max_message_bytes": 1048576,
    }, indent=2) + "\n")
    with (args.output / "boost-mq.jsonl").open("w") as out:
        for repeat in range(3):
            sizes = [0, 64, 4096, 65536, 1048576]
            for payload in sizes if repeat % 2 == 0 else reversed(sizes):
                run_case(str(pathlib.Path(args.binary).resolve()), payload, repeat, out)


if __name__ == "__main__":
    main()
