#!/usr/bin/env python3
"""Validate and summarize a completed full-load IPC blocking campaign."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from rpcbench.validation.native import validate_stats


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(evidence):
    raw = evidence / "benchmark-blocking"
    environment = json.loads((raw / "environment.json").read_text())
    args = environment["args"]
    if args["profile"] != "full" or args["smoke"] or (evidence / "benchmark-exit.txt").read_text().strip() != "0":
        raise ValueError("An uninterrupted full-load campaign is required")

    engines = args["engines"].split(",")
    payloads = [int(x) for x in args["payloads"].split(",")]
    concurrencies = [int(x) for x in args["concurrencies"].split(",")]
    expected = set(itertools.product(engines, payloads, concurrencies, range(args["repeats"])))
    seen = {}
    for path in sorted(raw.glob("full-*.json")):
        row = json.loads(path.read_text())
        engine, payload, concurrency, repeat = key = tuple(row[k] for k in ("engine", "payload", "concurrency", "repeat"))
        if key not in expected or key in seen:
            raise ValueError(f"Unexpected or duplicate case: {path.name}")
        validate_stats(row, concurrency, payload)
        if (row["histogram_schema"] != "us1_then_log64_v2"
                or row["effective_workers"] != min(args["workers"], concurrency)
                or row["notify_delay_us"] != 0 or row["elapsed_s"] < args["seconds"]
                or row["cpu_window_s"] <= 0
                or any(row[k] != args[k] for k in ("server_cpus", "client_cpus"))):
            raise ValueError(f"Unexpected measurement contract: {path.name}")
        cpu_us = sum(row["cpu_us"][role] for role in ("server", "client"))
        cores = cpu_us / row["cpu_window_s"] / 1e6
        if not (0 <= cores <= 2 * (args["workers"] + 0.25)):
            raise ValueError(f"CPU window or worker budget violated: {path.name}")
        seen[key] = {
            "repeat": repeat, "file": path.name, "sha256": sha256(path),
            "samples": row["samples"], "cpu_window_s": row["cpu_window_s"],
            "metrics": {
                "p99_us": row["p99_us"], "p999_us": row["p999_us"], "rps": row["rps"],
                "cores": cores, "cpu_us_per_request": cpu_us / row["success"],
                "pss_mib": sum(row["resources"][role]["pss_kib"] for role in ("server", "client")) / 1024,
            },
        }
    if seen.keys() != expected:
        raise ValueError(f"Missing cases: {sorted(expected - seen.keys())}")

    groups = []
    for engine, payload, concurrency in itertools.product(engines, payloads, concurrencies):
        rounds = [seen[(engine, payload, concurrency, r)] for r in range(args["repeats"])]
        metrics = {}
        for metric in rounds[0]["metrics"]:
            values = [round_["metrics"][metric] for round_ in rounds]
            metrics[metric] = {"median": statistics.median(values), "min": min(values), "max": max(values)}
        groups.append({
            "engine": engine, "payload": payload, "concurrency": concurrency, "metrics": metrics,
            "min_samples_per_round": min(r["samples"] for r in rounds), "rounds": rounds,
        })
    return {
        "started_utc": (evidence / "benchmark-started-utc.txt").read_text().strip(),
        "finished_utc": (evidence / "benchmark-finished-utc.txt").read_text().strip(),
        "runner_exit": 0, "case_count": len(seen), "environment": environment, "groups": groups,
        "min_samples_per_round": min(r["samples"] for r in seen.values()),
        "raw_evidence_archive_sha256": sha256(evidence / "evidence.tar.gz"),
        "cpu_window": "warmup marker to flushed report, excludes process teardown",
        "memory": "server+client PSS after warmup, point sample",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(summarize(args.evidence), ensure_ascii=False, indent=2, allow_nan=False) + "\n")
