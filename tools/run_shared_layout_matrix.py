#!/usr/bin/env python3
"""Run the shared-memory layout matrix serially and preserve per-process evidence."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
LAYOUTS = {"boost-rows", "boost-columns", "arrow", "flatbuffers"}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--cpu", required=True, type=int, help="Linux CPU for producer and consumer")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=ROOT / "experiments/shared-memory-layouts.json")
    parser.add_argument("--host", default=platform.node())
    parser.add_argument("--dependencies", type=Path, help="Build/dependency receipt to archive with the run")
    return parser.parse_args()


def load_config(path):
    config = json.loads(path.read_text())
    allowed = {"schema_version", "layouts", "rows", "max_payloads", "operations", "repeats"}
    if set(config) != allowed or config["schema_version"] != 1:
        raise ValueError("Unexpected layout experiment schema")
    layouts = config["layouts"]
    if not layouts or set(layouts) - LAYOUTS or len(layouts) != len(set(layouts)):
        raise ValueError("Choose a nonempty, unique list of supported layouts")
    for name, low, high in [("rows", 1, 131072), ("max_payloads", 0, 256)]:
        values = config[name]
        if not values or any(type(value) is not int or not low <= value <= high for value in values):
            raise ValueError(f"Invalid {name}")
        if len(values) != len(set(values)):
            raise ValueError(f"Duplicate {name}")
    for name, high in [("operations", 1_000_000), ("repeats", 50)]:
        if type(config[name]) is not int or not 1 <= config[name] <= high:
            raise ValueError(f"Invalid {name}")
    return config


def run_case(args, folder, layout, rows, payload, operations):
    folder.mkdir()
    command = ["taskset", "-c", str(args.cpu), str(args.binary), layout, str(rows), str(payload), str(operations)]
    started = now()
    with (folder / "stdout.json").open("wb") as stdout, (folder / "stderr.log").open("wb") as stderr:
        try:
            result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            write(folder / "receipt.json", {"argv": command, "started_utc": started, "finished_utc": now(),
                                            "status": "timeout"})
            raise
    write(folder / "receipt.json", {"argv": command, "started_utc": started, "finished_utc": now(),
                                    "exit_code": result.returncode, "stdout_sha256": sha(folder / "stdout.json")})
    result.check_returncode()
    row = json.loads((folder / "stdout.json").read_bytes())
    identity = (row["layout"], row["rows"], row["max_payload"], row["operations"])
    if identity != (layout, rows, payload, operations) or row["verified_rows"] != rows or not row["independent_mapping"]:
        raise ValueError(f"Unverified layout result in {folder}")
    if (row["growth"] is not None) != (layout.startswith("boost-") and payload > 0):
        raise ValueError(f"Unexpected growth contract in {folder}")
    return row


def summarize(records):
    groups = {}
    for row in records:
        groups.setdefault((row["layout"], row["rows"], row["max_payload"]), []).append(row)
    result = []
    for (layout, rows, payload), samples in groups.items():
        entry = {"layout": layout, "rows": rows, "max_payload": payload, "repeats": len(samples)}
        for name in ["logical_bytes", "image_bytes", "build_ns", "checked_open_ns", "materialize_ns", "scan_ns"]:
            entry[name] = statistics.median(row[name] for row in samples)
        entry["image_over_logical"] = entry["image_bytes"] / entry["logical_bytes"]
        entry["scan_ns_per_row"] = statistics.median(row["scan_ns"] / (row["scan_repeats"] * rows) for row in samples)
        entry["clock_p50_ns"] = statistics.median(row["clock"]["p50_ns"] for row in samples)
        for operation in ("first_lookup", "lookup", "update"):
            for metric in ("p50_ns", "p99_ns", "p999_ns", "minor_faults"):
                entry[f"{operation}_{metric}"] = statistics.median(row[operation][metric] for row in samples)
            entry[f"{operation}_cpu_ns_per_op"] = statistics.median(
                row[operation]["cpu_ns"] / row["operations"] for row in samples
            )
        for name in ("wall_ns", "moved_bytes", "rewritten_offsets"):
            entry[f"growth_{name}"] = None if samples[0]["growth"] is None else statistics.median(
                row["growth"][name] for row in samples
            )
        result.append(entry)
    return result


def main():
    args = options()
    args.binary = args.binary.resolve(strict=True)
    if args.cpu not in os.sched_getaffinity(0):
        raise ValueError("Requested CPU is not permitted by this process affinity")
    config = load_config(args.config)
    args.out.mkdir(parents=True, exist_ok=False)
    write(args.out / "config.json", config)
    if args.dependencies:
        (args.out / "dependencies.json").write_bytes(args.dependencies.read_bytes())
    manifest = {
        "run_id": uuid.uuid4().hex,
        "status": "running",
        "started_utc": now(),
        "host": args.host,
        "kernel": platform.release(),
        "cpu": args.cpu,
        "git_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "git_status": subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip(),
        "binary": str(args.binary),
        "binary_sha256": sha(args.binary),
        "config_sha256": sha(args.out / "config.json"),
        "dependency_receipt_sha256": sha(args.out / "dependencies.json") if args.dependencies else None,
        "cases": [],
    }
    write(args.out / "manifest.json", manifest)
    records = []
    try:
        layouts = config["layouts"]
        for rows, payload in product(config["rows"], config["max_payloads"]):
            for repeat in range(config["repeats"]):
                rotation = repeat % len(layouts)
                for layout in layouts[rotation:] + layouts[:rotation]:
                    case = f"{rows}-{payload}-{repeat + 1}-{layout}"
                    row = run_case(args, args.out / case, layout, rows, payload, config["operations"])
                    records.append(row)
                    manifest["cases"].append({"id": case, "sha256": sha(args.out / case / "stdout.json")})
                    print(case, flush=True)
        if sha(args.binary) != manifest["binary_sha256"]:
            raise ValueError("Benchmark binary changed during run")
        summary = summarize(records)
        write(args.out / "summary.json", summary)
        with (args.out / "summary.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
            writer.writeheader()
            writer.writerows(summary)
        manifest["status"] = "complete"
    except KeyboardInterrupt:
        manifest["status"] = "interrupted"
        raise
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        manifest.update(status="failed", error=str(error))
        raise
    finally:
        manifest["finished_utc"] = now()
        write(args.out / "manifest.json", manifest)


if __name__ == "__main__":
    main()
