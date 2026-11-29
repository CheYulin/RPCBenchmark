#!/usr/bin/env python3
"""Validate complete matrix and export small, auditable chart data."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import median

parser = argparse.ArgumentParser()
parser.add_argument("results", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
groups = defaultdict(list)
cases = sorted(set([(p, 1) for p in (64, 256, 1024, 4096, 16384, 65536, 262144, 1048576)] +
                   [(p, c) for p in (64, 4096, 65536, 1048576) for c in (8, 32, 128)]))
expected = {(e, p, c, r) for e in ("brpc", "coro", "boost", "cpp", "iox") for p, c in cases for r in range(3)}
found = set()
manifest = {}
for path in sorted(args.results.glob("*-c*-*.json")):
    row = json.loads(path.read_text())
    key = row["engine"], row["payload"], row["concurrency"], row["repeat"]
    assert key not in found, key
    found.add(key)
    assert row["histogram_schema"] == "us1_then_log64_v2"
    assert row["errors"] == 0 and row["attempts"] == row["success"] == row["samples"] > 0
    assert row["active_lanes"] == row["concurrency"]
    assert sum(n for _, n in row["histogram"]) == row["samples"]
    assert 0 < row["p50_us"] <= row["p99_us"] <= row["p999_us"] <= math.ceil(row["max_us"])
    for role in ("server", "client"):
        assert row["cpu_us"][role] > 0 and row["resources"][role]["pss_kib"] > 0
        assert row["cpu_us"][role] / (row["cpu_window_s"] * 1e6) < 4.25
        assert row["teardown_cpu_us"][role] >= 0
    manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    groups[key[:3]].append(row)
assert found == expected, {"missing": sorted(expected - found), "extra": sorted(found - expected)}

def spread(values):
    return {"median": median(values), "min": min(values), "max": max(values)}

summary = []
for (engine, payload, concurrency), rows in sorted(groups.items()):
    metrics = {key: spread([r[key] for r in rows]) for key in
               ("rps", "mean_us", "p50_us", "p95_us", "p99_us", "p999_us", "max_us")}
    for role in ("server", "client"):
        metrics[role + "_cores"] = spread([r["cpu_us"][role] / (r["cpu_window_s"] * 1e6) for r in rows])
        for key in ("rss_kib", "pss_kib", "threads", "fds"):
            metrics[role + "_" + key] = spread([r["resources"][role][key] for r in rows])
    metrics["cpu_us_per_request"] = spread([sum(r["cpu_us"].values()) / r["success"] for r in rows])
    metrics["teardown_cpu_us_per_request"] = spread([sum(r["teardown_cpu_us"].values()) / r["success"] for r in rows])
    metrics["teardown_cpu_s"] = spread([sum(r["teardown_cpu_us"].values()) / 1e6 for r in rows])
    metrics["teardown_window_s"] = spread([r["teardown_window_s"] for r in rows])
    metrics["pss_mib"] = spread([sum(r["resources"][role]["pss_kib"] for role in ("server", "client")) / 1024 for r in rows])
    summary.append({"engine": engine, "payload": payload, "concurrency": concurrency,
                    "metrics": metrics, "runs": 3, "samples": sum(r["samples"] for r in rows),
                    "min_samples_per_run": min(r["samples"] for r in rows),
                    "tail_note": "P999 tail has <10 observations per run" if min(r["samples"] for r in rows) < 10000 else "",
                    "errors": 0})
result = {"schema": "ipc-rpc-matrix-v3", "date": "2026-11-11", "cases": len(found),
          "total_success": sum(r["samples"] for rows in groups.values() for r in rows),
          "errors": 0, "environment": json.loads((args.results / "environment.json").read_text()),
          "summary": summary, "raw_sha256": manifest,
          "scope": "Full-byte Echo RTT including copies and full comparison; native RPC vs fixed-worker polling IPC; 3 repeats, 1s warmup, 2s measurement; 4 physical CPU budget per endpoint",
          "histogram": "1 us up to 1024 us; 64 subdivisions per doubling above 1024 us; <=1.5625% relative bucket width"}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({"cases": result["cases"], "success": result["total_success"], "errors": 0}))
