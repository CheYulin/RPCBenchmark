#!/usr/bin/env python3
"""Additional blocking experiment with matched polling controls, idle and paced load."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import selectors
import subprocess
import time
import uuid


from .resources import cpu, command, ready, process_resources


def case(engine, binary, payload, concurrency, repeat, args, out):
    tag = "rpc_ipc_" + uuid.uuid4().hex
    root = Path("/sys/fs/cgroup") / tag
    root.mkdir()
    groups = {role: root / role for role in ("server", "client")}
    for group in groups.values():
        group.mkdir()
    family, mode = engine.split("-")
    child_env = dict(os.environ, IPC_WAIT_MODE=mode, IPC_PROFILE=args.profile, IPC_RATE=str(args.rate))
    workers = str(args.workers)
    prefix = [str(binary), tag, str(concurrency)]
    stem = f"{args.profile}-{repeat}-{payload}-c{concurrency}-{engine}"
    server = client = None
    try:
        with (out / (stem + ".server.log")).open("w") as log:
            server = subprocess.Popen(command(groups["server"], args.server_cpus,
                prefix + ["server", "--workers", workers]),
                stdout=subprocess.PIPE, stderr=log, text=True, env={**child_env, **getattr(args,"server_env",{})})
            ready(server)
            client = subprocess.Popen(command(groups["client"], args.client_cpus,
                prefix + ["client", "--workers", workers, "--concurrency", str(concurrency),
                          "--payload", str(payload), "--warmup", "1", "--seconds", str(args.seconds)]),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={**child_env, **getattr(args,"client_env",{})})
            # WARMUP_DONE precedes a 30 ms lead-in to measurement in lab.cpp.
            deadline = time.monotonic() + 30
            warmup_log = []
            with selectors.DefaultSelector() as selector:
                selector.register(client.stderr, selectors.EVENT_READ)
                while True:
                    if not selector.select(max(0, deadline - time.monotonic())):
                        raise RuntimeError("warmup deadline exceeded")
                    line = client.stderr.readline()
                    if not line:
                        (out / (stem + ".client.log")).write_text("".join(warmup_log))
                        raise RuntimeError("client exited before warmup: " + "".join(warmup_log))
                    warmup_log.append(line)
                    if "WARMUP_DONE" in line:
                        break
            cpu_started = time.monotonic()
            before = {role: cpu(group) for role, group in groups.items()}
            resources = {"server": process_resources(server.pid), "client": process_resources(client.pid)}
            # report() flushes one JSON line before endpoint destruction. Stop the
            # active CPU window here; communicate() would include teardown.
            with selectors.DefaultSelector() as selector:
                selector.register(client.stdout, selectors.EVENT_READ)
                if not selector.select(args.seconds + 15):
                    raise RuntimeError("measurement output deadline exceeded")
                stdout = client.stdout.readline()
            after = {role: cpu(group) for role, group in groups.items()}
            cpu_finished = time.monotonic()
            remaining, stderr = client.communicate(timeout=15)
            if remaining.strip():
                raise RuntimeError(f"unexpected client output: {remaining}")
            exit_cpu = {role: cpu(group) for role, group in groups.items()}
            exited = time.monotonic()
            (out / (stem + ".client.log")).write_text("".join(warmup_log) + stderr)
            if client.returncode:
                raise RuntimeError(f"client exit {client.returncode}: {stdout} {stderr}")
            stats = json.loads(stdout)
            idle = args.profile == "idle"
            valid_count = stats["success"] == 0 if idle else stats["success"] > 0
            if (stats["errors"] != 0 or stats["success"] != stats["attempts"]
                    or not valid_count or stats["active_lanes"] != (0 if idle else concurrency)
                    or stats["payload"] != payload
                    or stats["samples"] != stats["success"]
                    or stats["samples"] != sum(n for _, n in stats["histogram"])):
                raise RuntimeError(f"invalid result for {stem}: {stdout}")
            stats.update(engine=engine, repeat=repeat, resources=resources, server_pid=server.pid,
                         driver="aggregate_notification" if mode=="block" else "matched_poll_control",
                         notify_delay_us=int(os.environ.get("IPC_NOTIFY_DELAY_US","0")),
                         configured_workers=args.workers, effective_workers=min(args.workers,concurrency),
                         profile=args.profile, mode=mode, family=family, target_rate=args.rate if args.profile=="paced" else None,
                         server_cpus=args.server_cpus, client_cpus=args.client_cpus,
                         cpu_window="WARMUP_DONE to flushed report; excludes endpoint teardown, includes lead-in/reporting",
                         cpu_window_s=cpu_finished - cpu_started,
                         teardown_window_s=exited - cpu_finished,
                         teardown_cpu_us={role: exit_cpu[role] - after[role] for role in groups},
                         cpu_us={role: after[role] - before[role] for role in groups})
            (out / (stem + ".json")).write_text(json.dumps(stats) + "\n")
            print(f'{stem}: rps={stats["rps"]}, p50={stats["p50_us"]}, p99={stats["p99_us"]}, p999={stats["p999_us"]}', flush=True)
    finally:
        for proc in (client, server):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        with (out / (stem + ".cleanup.log")).open("w") as cleanup_log:
            subprocess.run(prefix + ["cleanup"], check=True, timeout=5,
                           stdout=cleanup_log, stderr=cleanup_log)
        # Both owned processes have exited. cpp-ipc caches per-prefix pools
        # beyond channel lifetime; remove only this UUID's backing objects.
        for path in Path("/dev/shm").glob("*" + tag + "*"):
            if path.is_file():
                path.unlink()
        for group in groups.values():
            group.rmdir()
        root.rmdir()
    if server.returncode:
        raise RuntimeError(f"server exit {server.returncode}; see {stem}.server.log")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rpc-bin", type=Path, default=Path("."))
    parser.add_argument("--ipc-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--server-cpus", default="16,18,20,22")
    parser.add_argument("--client-cpus", default="24,26,28,30")
    parser.add_argument("--workers", type=int, default=4, help="Workers per endpoint; actual count is min(workers, lanes)")
    parser.add_argument("--engines", default="boost-poll,boost-block,iox-poll,iox-block")
    parser.add_argument("--profile", choices=["full","idle","paced","burst"], default="full")
    parser.add_argument("--rate", type=float, default=1000)
    parser.add_argument("--payloads", default="64,4096,65536,1048576")
    parser.add_argument("--concurrencies", default="1,8,128")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.workers <= 128:
        parser.error("--workers must be between 1 and 128")
    args.output.mkdir(parents=True, exist_ok=False)
    binaries = {f"{family}-{mode}": args.ipc_bin / f"ipc-{family}-blocking"
                for family in ("boost","iox") for mode in ("poll","block")}
    binaries = {name: binaries[name] for name in args.engines.split(",")}
    (args.output / "environment.json").write_text(json.dumps({
        "platform": platform.platform(), "uname": list(platform.uname()),
        "lscpu": subprocess.check_output(["lscpu", "-e=CPU,CORE,SOCKET,NODE"], text=True),
        "loadavg": Path("/proc/loadavg").read_text(), "args": vars(args),
        "sha256": {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in binaries.items()},
        "ld_library_path": os.environ.get("LD_LIBRARY_PATH", ""),
    }, indent=2, default=str) + "\n")
    cases = [(p,c) for p in map(int,args.payloads.split(",")) for c in map(int,args.concurrencies.split(","))]
    if args.smoke:
        cases = [(64, 1), (64, 128), (1048576, 32), (1048576, 128)]
    engines = list(binaries)
    for repeat in range(args.repeats):
        for index, (payload, concurrency) in enumerate(cases):
            shift = (repeat + index) % len(engines)
            for engine in engines[shift:] + engines[:shift]:
                case(engine, binaries[engine], payload, concurrency, repeat, args, args.output)


if __name__ == "__main__":
    main()
