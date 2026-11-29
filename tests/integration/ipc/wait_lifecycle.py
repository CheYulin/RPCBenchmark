#!/usr/bin/env python3
"""Real-process IPC wakeup, graceful shutdown, namespace reuse and peer timeout."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time
import uuid


def wait_marker(path, marker, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists() and marker in path.read_text():
            return
        time.sleep(0.005)
    raise RuntimeError(f"{path}: missing {marker}")


def stop(process, *, resume=False):
    if process.poll() is None:
        if resume:
            process.send_signal(signal.SIGCONT)
        process.terminate()
    try:
        return process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise


@contextmanager
def server(prefix, workers, env, output, stem):
    errors = output / f"{stem}.server.log"
    ready = output / f"{stem}.server.out"
    with errors.open("w") as err, ready.open("w") as out:
        process = subprocess.Popen([*prefix, "server", "--workers", workers], env=env, stdout=out, stderr=err)
    try:
        wait_marker(ready, "READY", 30)
        yield process, errors
    finally:
        try:
            stop(process, resume=True)
        finally:
            log = output / f"{stem}.cleanup.log"
            with log.open("w") as handle:
                subprocess.run([*prefix, "cleanup"], check=True, timeout=5, stdout=handle, stderr=handle)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_legacy_cleanup(binary):
    name = "rpc_ipc_" + uuid.uuid4().hex
    shm = Path("/dev/shm")
    # Unlinking Linux Boost MQ objects depends only on their POSIX names.
    queue_names = [f"{i}_{kind}" for i in range(2) for kind in ("req", "rep")]
    queue_names += ["w0_wake_req", "w0_wake_rep"]
    queues = [shm / f"{name}_{suffix}" for suffix in queue_names]
    neighbor = shm / f"{name}0_0_req"
    try:
        for path in [*queues, neighbor]:
            path.touch(exist_ok=False)
        for _ in range(2):
            subprocess.run([binary, name, "2", "cleanup"], check=True, timeout=5)
            require(not any(path.exists() for path in queues), "legacy cleanup left queue names behind")
            require(neighbor.exists(), "legacy cleanup removed a neighboring namespace")
    finally:
        for path in [*queues, neighbor]:
            path.unlink(missing_ok=True)


def check(bin_dir, output, strategy):
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    env = dict(os.environ, IPC_WAIT_MODE="block", IPC_PROFILE="paced", IPC_RATE="1000",
               IPC_NOTIFY_DELAY_US="0")
    workers = "4"
    binary_strategy = strategy
    if strategy in ("adaptive", "hybrid"):
        binary_strategy = "adaptive"
        backoff = "hybrid" if strategy == "hybrid" else "sleep"
        env.update(IPC_WAIT_MODE="poll", IPC_BACKOFF=backoff, IPC_SPIN_US="20",
                   IPC_SLEEP_NS="1000", IPC_TIMER_SLACK_NS="1")
        workers = "1"
    for family in ("boost", "iox"):
        binary = (bin_dir / f"ipc-{family}-{binary_strategy}").resolve()
        prefix = [str(binary), "rpc_ipc_" + uuid.uuid4().hex, "128"]
        if family == "boost":
            check_legacy_cleanup(binary)
        for attempt in range(2):
            with server(prefix, workers, env, output, f"{family}-{attempt}") as (proc, log):
                time.sleep(0.2)
                started = time.monotonic()
                proc.terminate()
                wait_marker(log, "SERVER_WORKERS_STOPPED", 1)
                wakeup = time.monotonic() - started
                code = proc.wait(timeout=5)
                require(code == 0 and wakeup < 1, f"{family}: idle shutdown failed")
                rows.append({"engine": family, "test": "idle graceful shutdown and namespace reuse",
                             "attempt": attempt, "worker_wakeup_s": wakeup,
                             "shutdown_s": time.monotonic() - started, "exit": code})

        with server(prefix, workers, env, output, f"{family}-timeout") as (proc, _):
            errors = output / f"{family}-timeout.client.log"
            argv = [*prefix, "client", "--workers", workers, "--concurrency", "128",
                    "--payload", "64", "--warmup", "1", "--seconds", "4", "--timeout-ms", "300"]
            with errors.open("w") as err:
                client = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=err)
            try:
                wait_marker(errors, "WARMUP_DONE", 30)
                time.sleep(0.005)
                # Freeze the owned peer after all warmup requests completed.
                proc.send_signal(signal.SIGSTOP)
                started = time.monotonic()
                with selectors.DefaultSelector() as selector:
                    selector.register(client.stdout, selectors.EVENT_READ)
                    require(selector.select(2), f"{family}: no timeout result")
                    raw = client.stdout.readline()
                report_s = time.monotonic() - started
                (output / f"{family}-timeout.client.json").write_bytes(raw)
                client.communicate(timeout=6)
                stats = json.loads(raw)
                require(client.returncode == 2 and report_s < 1,
                        f"{family}: timeout or exit contract failed")
                require(stats["rpc_errors"] == stats["active_lanes"] == int(prefix[2])
                        and stats["mismatches"] == 0 and stats["attempts"] == stats["success"] + stats["rpc_errors"],
                        f"{family}: incomplete per-lane timeout accounting: {stats}")
                rows.append({"engine": family, "test": "idle stopped-peer request timeout", "exit": client.returncode,
                             "result_s": report_s, "exit_s": time.monotonic()-started, "rpc_errors": stats["rpc_errors"]})
            finally:
                stop(client)
    (output / "checks.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(json.dumps(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin_dir", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--strategy", choices=["blocking", "adaptive", "hybrid"], default="blocking")
    args = parser.parse_args()
    output = args.output or (Path.cwd() / "st-results" / f"{args.strategy}-{uuid.uuid4().hex}")
    check(args.bin_dir, output, args.strategy)


if __name__ == "__main__":
    main()
