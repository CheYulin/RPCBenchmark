#!/usr/bin/env python3
"""Export measured P99 curves with three-repeat ranges; no fitted data."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p = argparse.ArgumentParser()
p.add_argument('summary', type=Path)
p.add_argument('output', type=Path)
a = p.parse_args()
d = json.loads(a.summary.read_text())
assert d['cases'] == 300 and d['errors'] == 0
fig, axes = plt.subplots(1, 2, figsize=(15, 5.4), layout='constrained')
for eng, name, color, marker in zip(('brpc','coro','boost','cpp','iox'), ('bRPC','coro_rpc','Boost MQ (polling)','cpp-ipc (polling)','iceoryx2 C++ (polling)'), ('#7950a3','#287cb5','#b7a310','#cb6b24','#4b8c23'), ('o','D','s','^','P')):
    for ax, dim, select in ((axes[0], 'payload', lambda r:r['concurrency']==1), (axes[1], 'concurrency', lambda r:r['payload']==64)):
        rows = sorted((r for r in d['summary'] if r['engine']==eng and select(r)),key=lambda r:r[dim])
        x = [r[dim]/1024 if dim=='payload' else r[dim] for r in rows]
        v = [r['metrics']['p99_us'] for r in rows]
        ax.errorbar(x,[m['median'] for m in v], yerr=[[m['median']-m['min'] for m in v],[m['max']-m['median'] for m in v]],color=color,marker=marker,label=name,linewidth=1.8,capsize=3)
        ax.set_xscale('log',base=4 if dim=='payload' else 2)
        ax.set_yscale('log')
        ax.grid(True,which='major',linestyle=':',alpha=.35)
        ax.set_xlabel('Payload per direction (KiB)' if dim=='payload' else 'Concurrency (in-flight lanes)')
        ax.set_ylabel('Full-byte Echo RTT P99 (µs)')
axes[0].set_xticks([.0625,.25,1,4,16,64,256,1024],labels=['0.0625','0.25','1','4','16','64','256','1024'])
axes[0].set_title('Payload sweep · concurrency 1')
axes[1].set_title('Concurrency sweep · 64 B')
axes[1].set_xticks([1,8,32,128],labels=['1','8','32','128'])
axes[0].legend(fontsize=8,loc='upper left')
fig.suptitle('Local IPC / RPC comparison — tiantiyun-80c128g\nDual Xeon Gold 6138 · 4 physical CPUs per endpoint · median and range of 3 runs',fontsize=13)
a.output.mkdir(parents=True,exist_ok=True)
for ext in ('svg','png'):
    fig.savefig(a.output / ('comparison-p99.'+ext),dpi=180)

svg_path = a.output / "comparison-p99.svg"
svg_path.write_text("\n".join(line.rstrip() for line in svg_path.read_text().splitlines()) + "\n")
