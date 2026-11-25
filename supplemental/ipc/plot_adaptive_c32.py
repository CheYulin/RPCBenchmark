import json,argparse
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=argparse.ArgumentParser();p.add_argument('summary',type=Path);p.add_argument('out',type=Path);a=p.parse_args();d=json.loads(a.summary.read_text());assert d['cases']==72 and d['errors']==0
fig,axes=plt.subplots(1,3,figsize=(13,5),layout='constrained');scenes=[(f,c) for f in ['boost','iox'] for c in [32]]
for ax,key,title in zip(axes,['cores','p99_us','p999_us'],['CPU cores (both endpoints)','RTT P99 (µs)','RTT P999 (µs)']):
 for i,(variant,color,label) in enumerate([('poll','#568b3b','Pure polling'),('spin20-sleep1','#d65b34','Both: 20 µs spin / 1 µs sleep / slack 1 ns'),('server-spin20-sleep1','#287cb5','Server only')]):
  ms=[next((r['metrics'][key] for r in d['rows'] if r['profile']=='paced' and (r['family'],r['concurrency'])==(f,c) and r['variant']==variant),{'median':float('nan'),'min':float('nan'),'max':float('nan')}) for f,c in scenes];xs=[j+(i-1)*.25 for j in range(2)]
  ax.bar(xs,[m['median'] for m in ms],width=.23,color=color,label=label);ax.errorbar(xs,[m['median'] for m in ms],yerr=[[m['median']-m['min'] for m in ms],[m['max']-m['median'] for m in ms]],fmt='none',ecolor='#444',capsize=3)
 ax.set_xticks(range(2),labels=[f'{f}\nC{c}' for f,c in scenes]);ax.set_title(title);ax.grid(axis='y',alpha=.25);ax.set_axisbelow(True)
 if key=='p99_us':ax.axhline(20,color='#555',linestyle='--',linewidth=1)
handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=3)
fig.suptitle('tiantiyun-80c128g · 64 B · 1000 Echo/s · 1 worker per endpoint\nMedian and min–max of 3 × 10 s runs; P99 dashed line = 20 µs')
a.out.mkdir(parents=True,exist_ok=True)
for ext in ['png','svg']:fig.savefig(a.out/f'adaptive-c32-comparison.{ext}',dpi=160)
p=a.out/'adaptive-c32-comparison.svg';p.write_text('\n'.join(s.rstrip() for s in p.read_text().splitlines())+'\n')
