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
import signal
import statistics
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[3]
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
    parser.add_argument("--dependencies", type=Path, help="Matching build receipt to validate and archive with the run")
    return parser.parse_args()


def load_config(path):
    config = json.loads(path.read_text())
    required = {"schema_version", "layouts", "operations", "repeats"}
    input_fields = set(config) - required
    if not required <= set(config) or config["schema_version"] != 1 or input_fields not in (
        {"rows", "max_payloads"}, {"inputs"}
    ):
        raise ValueError("Unexpected layout experiment schema")
    layouts = config["layouts"]
    if not layouts or set(layouts) - LAYOUTS or len(layouts) != len(set(layouts)):
        raise ValueError("Choose a nonempty, unique list of supported layouts")
    for name, high in [("operations", 1_000_000), ("repeats", 50)]:
        if type(config[name]) is not int or not 1 <= config[name] <= high:
            raise ValueError(f"Invalid {name}")
    return config


def shapes(config):
    if "inputs" in config:
        points = []
        for item in config["inputs"]:
            if set(item) != {"rows", "max_payload", "max_image_bytes"}:
                raise ValueError("Each input requires rows, max_payload and max_image_bytes")
            limit = item["max_image_bytes"]
            if type(limit) is not int or limit <= 0:
                raise ValueError("Invalid image budget")
            points.append((item["rows"], item["max_payload"], limit))
    else:
        points = [(rows, payload, None) for rows, payload in product(config["rows"], config["max_payloads"])]
    keys = set()
    for rows, payload, _ in points:
        if type(rows) is not int or not 1 <= rows <= 131072 or type(payload) is not int or not 0 <= payload <= 1024:
            raise ValueError("Invalid rows or max_payload")
        if (rows, payload) in keys:
            raise ValueError("Duplicate input")
        keys.add((rows, payload))
    if not points:
        raise ValueError("At least one benchmark input is required")
    return points


def validate_build_receipt(data, source_revision, source_status, binary_sha256, *, target="rpc_shared_layout"):
    receipt = json.loads(data)
    if receipt["status"] != "passed" or receipt["source_revision"] != source_revision:
        raise ValueError("Build receipt must describe a successful build of this checkout")
    if source_status or receipt["source_status"]:
        raise ValueError("Verified source provenance requires clean build and runner checkouts")
    binary = receipt["binaries"].get(target)
    if binary is None or binary["sha256"] != binary_sha256:
        raise ValueError("Build receipt does not match the shared layout binary")
    return source_revision


def run_process(command, stdout, stderr, timeout):
    with subprocess.Popen(command, stdout=stdout, stderr=stderr, start_new_session=True) as process:
        try:
            return subprocess.CompletedProcess(command, process.wait(timeout=timeout))
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise


def run_case(args, folder, layout, rows, payload, operations, image_limit):
    folder.mkdir()
    command = ["taskset", "-c", str(args.cpu), str(args.binary), layout, str(rows), str(payload), str(operations)]
    started = now()
    with (folder / "stdout.json").open("wb") as stdout, (folder / "stderr.log").open("wb") as stderr:
        try:
            result = run_process(command, stdout, stderr, timeout=60)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            status = "timeout" if isinstance(error, subprocess.TimeoutExpired) else "interrupted"
            write(folder / "receipt.json", {"argv": command, "started_utc": started, "finished_utc": now(),
                                            "status": status})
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
    if image_limit is not None and row["image_bytes"] > image_limit:
        raise ValueError(f"Shared image exceeds {image_limit} bytes in {folder}")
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
        entry["checked_reopen_ns_per_image"] = statistics.median(
            row["reopen_ns"] / row["reopen_repeats"] for row in samples
        )
        entry["clock_p50_ns"] = statistics.median(row["clock"]["p50_ns"] for row in samples)
        for operation in ("initial_lookup", "lookup", "update"):
            for metric in ("p50_ns", "p99_ns", "p999_ns", "minor_faults"):
                entry[f"{operation}_{metric}"] = statistics.median(row[operation][metric] for row in samples)
            entry[f"{operation}_cpu_ns_per_op"] = statistics.median(
                row[operation]["cpu_ns"] / row["operations"] for row in samples
            )
            if operation != "initial_lookup":
                entry[f"{operation}_batch_cpu_ns_per_op"] = statistics.median(
                    row[operation]["batch_cpu_ns"] / row["operations"] for row in samples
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
    points = shapes(config)
    source_revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    source_status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
    binary_sha256 = sha(args.binary)
    dependency_data = args.dependencies.read_bytes() if args.dependencies else None
    binary_source_revision = (
        validate_build_receipt(dependency_data, source_revision, source_status, binary_sha256)
        if dependency_data is not None else None
    )
    args.out.mkdir(parents=True, exist_ok=False)
    write(args.out / "config.json", config)
    if dependency_data is not None:
        (args.out / "dependencies.json").write_bytes(dependency_data)
    manifest = {
        "run_id": uuid.uuid4().hex,
        "status": "running",
        "started_utc": now(),
        "host": args.host,
        "kernel": platform.release(),
        "cpu": args.cpu,
        "git_sha": source_revision,
        "git_status": source_status,
        "binary_source_revision": binary_source_revision,
        "binary": str(args.binary),
        "binary_sha256": binary_sha256,
        "config_sha256": sha(args.out / "config.json"),
        "dependency_receipt_sha256": sha(args.out / "dependencies.json") if args.dependencies else None,
        "cases": [],
    }
    write(args.out / "manifest.json", manifest)
    records = []
    try:
        layouts = config["layouts"]
        for rows, payload, image_limit in points:
            for repeat in range(config["repeats"]):
                rotation = repeat % len(layouts)
                for layout in layouts[rotation:] + layouts[:rotation]:
                    case = f"{rows}-{payload}-{repeat + 1}-{layout}"
                    row = run_case(args, args.out / case, layout, rows, payload, config["operations"], image_limit)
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
