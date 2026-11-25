"""Linux CPU accounting and readiness shared by IPC drivers."""
from pathlib import Path
import selectors


def process_resources(pid):
    status = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
    rollup = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines() if ":" in line)
    return {"rss_kib": int(status["VmRSS"].split()[0]), "pss_kib": int(rollup["Pss"].split()[0]),
            "threads": int(status["Threads"]), "fds": len(list(Path(f"/proc/{pid}/fd").iterdir())),
            "sample_window": "after warmup; point sample, not peak"}


def cpu(group):
    return int(dict(line.split() for line in (group / "cpu.stat").read_text().splitlines())["usage_usec"])


def command(group, cpus, args):
    # Pass values as positional arguments, never interpolate into shell source.
    return ["sh", "-c", 'echo $$ > "$1/cgroup.procs"; shift; exec taskset -c "$@"',
            "ipc-harness", str(group), cpus, *args]


def ready(proc):
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        if not selector.select(30) or proc.stdout.readline().strip() != "READY":
            raise RuntimeError("server did not become ready")
