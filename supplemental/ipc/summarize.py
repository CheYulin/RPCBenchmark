#!/usr/bin/env python3
"""Summarize repeated C1 cases without pooling quantiles across runs."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

parser = argparse.ArgumentParser()
parser.add_argument("results", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
groups = defaultdict(list)
raw = args.results.read_text().splitlines() if args.results.is_file() else [
    path.read_text() for path in sorted(args.results.glob("*-*.json"))]
for record in raw:
    row = json.loads(record)
    if "engine" in row:
        assert row["errors"] == 0
        groups[row["payload"], row["engine"]].append(row)
counts = {len(rows) for rows in groups.values()}
assert len(counts) == 1 and groups, "missing or uneven case groups"
repeats = counts.pop()
lines = ["# tiantiyun-80c128g 单在途请求 Echo", "",
         f"{repeats} 次重复的各项指标中位数；P99 是各轮 P99 的中位数，不是合并直方图的 P99。", "",
         "每端相同 4 核亲和性预算；RPC workers=4，IPC 数据处理线程=1。", "",
         "| Payload | Engine | RPS median [min, max] | Mean µs | P50 µs | P99 µs | P99.9 µs | 两端 CPU µs/request（近似） |",
         "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
for (payload, engine), rows in sorted(groups.items()):
    rps = [r["rps"] for r in rows]
    p = [median(r[key] for r in rows) for key in ("p50_us", "p99_us", "p999_us")]
    mean = median(r["mean_us"] for r in rows)
    cpu = median(sum(r["cpu_us"].values()) / r["success"] for r in rows)
    lines.append(f"| {payload} B | {engine} | {median(rps):,.0f} [{min(rps):,.0f}, {max(rps):,.0f}] | {mean:.2f} | {p[0]:g} | {p[1]:g} | {p[2]:g} | {cpu:.2f} |")
lines += ["", f"有效 case：{sum(map(len, groups.values()))}；成功回显：{sum(r['success'] for rows in groups.values() for r in rows):,}；RPC/IPC 错误与数据不一致均为 0。", "",
          "CPU 采样包含预热结束后的 30 ms lead-in、排空、输出与退出。结果仅适用于当前单 lane、完整字节 Echo；没有测饱和并发，也没有测 iceoryx2 或纯 UDS。", ""]
lines += ["复用原有直方图：1024 µs 内为 1 µs 桶，此后为指数桶；长延迟分位数是桶上界，并受实测最大值向上取整限制。Mean 直接来自实测总耗时。", ""]
args.output.write_text("\n".join(lines))
print("\n".join(lines))
