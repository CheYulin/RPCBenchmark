#!/usr/bin/env python3
"""Run producer/consumer shared-object workloads and preserve each run's receipt."""
import argparse
import csv
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from rpcbench.runners.shared_layout import run_process, sha, validate_build_receipt, write

LAYOUTS = ("vector", "list", "boost-rows", "boost-columns", "arrow", "flatbuffers",
           "sorted-map", "inline-hash", "dense-hash")
TIMING_SPLIT = ("publish", "request_handoff", "worker_wall", "response_handoff")
PHASES = {"encode", "end_to_end", "readback_verify", *TIMING_SPLIT}
MODES = ("combined", "direct", "owned")
CASES = (("empty", "combined"),) + tuple((layout, mode) for layout in LAYOUTS for mode in MODES)
SPACE_FIELDS = (
    "initial_bytes", "final_bytes", "shared_image_peak_bytes", "shared_mapping_bytes",
    "write_encoding_temporary_peak_bytes", "rebuild_encoding_temporary_peak_bytes",
    "shared_plus_encoding_peak_bound_bytes", "producer_peak_rss_kib", "worker_peak_rss_kib",
)


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--dependencies", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cpus", nargs=2, type=int, required=True, metavar=("PRODUCER", "WORKER"))
    parser.add_argument("--samples", type=int, default=50_000)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100_000 or not 1 <= args.rounds <= 20:
        parser.error("samples or rounds out of bounds")
    if not set(args.cpus) <= os.sched_getaffinity(0):
        parser.error("CPU unavailable to this process")
    return args


def validate_result(data, layout, mode, samples):
    expected = set(PHASES)
    if layout != "empty":
        expected.update(("open", "traverse"))
        if mode != "direct":
            expected.add("decode_owned")
        if mode != "combined":
            expected.add("read_complete")
        else:
            expected.add("update")
            if layout in ("vector", "list"):
                expected.add("append_reserved")
            if layout in LAYOUTS[:6]:
                expected.add("expand_append")
            else:
                expected.update(("lookup32", "insert_erase_32", "final_traverse"))
    count = (samples + 99) // 100
    tail = data["tail_sum_ns"]
    if (data["samples"] != samples or set(data["phases"]) != expected
            or not all(0 <= data[name] <= 1024 for name in ("initial_bytes", "final_bytes"))
            or (layout != "empty") != (data["initial_bytes"] > 0 and data["final_bytes"] > 0)
            or not max(data["initial_bytes"], data["final_bytes"]) <= data["shared_image_peak_bytes"] <= data["shared_mapping_bytes"]
            or min(data[k] for k in SPACE_FIELDS) < 0
            or not max(data[k] for k in ("shared_image_peak_bytes", "write_encoding_temporary_peak_bytes",
                                          "rebuild_encoding_temporary_peak_bytes")) <= data["shared_plus_encoding_peak_bound_bytes"]
            or any(data[f"{side}_cpu_ns"] <= 0 for side in ("producer", "worker"))
            or data["tail_samples"] != count or tail["end_to_end"] <= 0
            or sum(tail[k] for k in TIMING_SPLIT) != tail["end_to_end"]):
        raise ValueError(f"Invalid workload result for {layout} / {mode}")
    for quantiles in data["phases"].values():
        if not 0 < quantiles["p50"] <= quantiles["p99"] <= quantiles["p999"]:
            raise ValueError(f"Invalid quantiles for {layout} / {mode}")

def aggregate(records):
    groups = defaultdict(list)
    for layout, mode, result in records:
        groups[layout, mode].append(result)
    result = []
    for (layout, mode), runs in groups.items():
        for phase in runs[0]["phases"]:
            row = {"layout": layout, "mode": mode, "phase": phase}
            for q in ("p50", "p99", "p999"):
                values = [r["phases"][phase][q] for r in runs]
                row[f"{q}_ns"] = statistics.median(values)
                if q == "p99":
                    row.update(p99_min_ns=min(values), p99_max_ns=max(values))
            for field in SPACE_FIELDS:
                row[field] = max(r[field] for r in runs)
            for side in ("producer", "worker"):
                row[f"{side}_cpu_ns_per_op"] = statistics.median(
                    r[f"{side}_cpu_ns"] / r["samples"] for r in runs
                )
            row["total_cpu_ns_per_op"] = statistics.median(
                (r["producer_cpu_ns"] + r["worker_cpu_ns"]) / r["samples"] for r in runs
            )
            for part in TIMING_SPLIT:
                row[f"tail_{part}_share_pct"] = statistics.median(
                    100 * r["tail_sum_ns"][part] / r["tail_sum_ns"]["end_to_end"] for r in runs
                )
            row["tail_handoff_share_pct"] = statistics.median(
                100 * (r["tail_sum_ns"]["request_handoff"] + r["tail_sum_ns"]["response_handoff"])
                / r["tail_sum_ns"]["end_to_end"] for r in runs
            )
            result.append(row)
    return result


def main():
    args = options()
    binary = args.binary.resolve(strict=True)
    current_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
    binary_sha = sha(binary)
    dependency_data = args.dependencies.read_bytes()
    revision = validate_build_receipt(dependency_data, current_sha, status, binary_sha,
                                      target="rpc_shared_layout_workload")
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "build-receipt.json").write_bytes(dependency_data)
    manifest = {
        "run_id": uuid.uuid4().hex, "status": "running",
        "source_revision": revision, "binary_sha256": binary_sha,
        "build_receipt_sha256": hashlib.sha256(dependency_data).hexdigest(),
        "host": platform.node(), "kernel": platform.release(),
        "cpus": args.cpus, "samples": args.samples, "rounds": args.rounds, "planned_cases": len(CASES)*args.rounds,
        "started_utc": datetime.now(timezone.utc).isoformat(), "cases": [],
    }
    write(args.out / "manifest.json", manifest)
    records = []
    try:
        for round_index in range(args.rounds):
            rotated = CASES[round_index % len(CASES):] + CASES[:round_index % len(CASES)]
            for layout, mode in rotated:
                case = f"{round_index + 1}-{layout}-{mode}"
                folder = args.out / case
                folder.mkdir()
                command = [str(binary), layout, str(args.samples), *map(str, args.cpus), mode]
                write(folder / "command.json", command)
                with (folder / "stdout.json").open("wb") as stdout, (folder / "stderr.log").open("wb") as stderr:
                    result = run_process(command, stdout, stderr, timeout=90)
                write(folder / "exit.json", {"exit_code": result.returncode})
                result.check_returncode()
                data = json.loads((folder / "stdout.json").read_text())
                validate_result(data, layout, mode, args.samples)
                records.append((layout, mode, data))
                manifest["cases"].append({"id": case, "sha256": sha(folder / "stdout.json")})
                print(case, flush=True)
        if sha(binary) != binary_sha:
            raise ValueError("Benchmark binary changed during run")
        summary = aggregate(records)
        write(args.out / "summary.json", summary)
        with (args.out / "summary.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
            writer.writeheader()
            writer.writerows(summary)
        manifest["status"] = "complete"
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        manifest.update(status="failed", error=str(error))
        raise
    except KeyboardInterrupt:
        manifest["status"] = "interrupted"
        raise
    finally:
        manifest["finished_utc"] = datetime.now(timezone.utc).isoformat()
        write(args.out / "manifest.json", manifest)


if __name__ == "__main__":
    main()
