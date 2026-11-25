#!/usr/bin/env python3
import argparse,json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=argparse.ArgumentParser();p.add_argument('summary',type=Path);p.add_argument('out',type=Path);p.add_argument('--single',type=Path,required=True);a=p.parse_args();d=json.loads(a.summary.read_text());assert d['cases']==240 and d['errors']==0
single=json.loads(a.single.read_text());assert single['cases']==120 and single['errors']==0
d['rows'] += [{**r,'engine':r['engine']+'-1w'} for r in single['rows']]
engines=['boost-poll','boost-block','iox-poll','iox-block','boost-poll-1w','iox-poll-1w'];names=['Boost: 4T poll','Boost: 4T block','iceoryx2: 4T poll','iceoryx2: 4T block','Boost: 1T poll','iceoryx2: 1T poll'];colors=['#b7a310','#96710c','#568b3b','#287cb5','#d65b34','#8756a3']
fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
for ax,key in zip(axes,['cores','p99_us']):
 scenes=[('idle',128,'Idle\nC128'),('paced',1,'1000/s\nC1'),('paced',128,'1000/s\nC128'),('burst',128,'Burst\nC128')]
 if key!='cores':scenes=scenes[1:]
 for i,(engine,name,color) in enumerate(zip(engines,names,colors)):
  vals=[next(r['metrics'][key] for r in d['rows'] if r['engine']==engine and r['profile']==profile and r['concurrency']==c and r['payload']==64) for profile,c,_ in scenes]
  x=[j+(i-2.5)*.13 for j in range(len(scenes))]
  ax.bar(x,[m['median'] for m in vals],width=.12,label=name,color=color)
  ax.errorbar(x,[m['median'] for m in vals],yerr=[[m['median']-m['min'] for m in vals],[m['max']-m['median'] for m in vals]],fmt='none',ecolor='#454545',capsize=2,linewidth=.8)
 ax.set_xticks(range(len(scenes)),labels=[s[2] for s in scenes]);ax.set_yscale('log');ax.grid(axis='y',linestyle=':',alpha=.35);ax.set_axisbelow(True)
 ax.set_ylabel('Server + client CPU cores' if key=='cores' else 'Full-byte Echo P99 RTT (µs)')
 ax.set_title('CPU cost: idle, paced and burst' if key=='cores' else 'Tail latency at light and burst load')
handles,labels=axes[0].get_legend_handles_labels()
fig.legend(handles,labels,fontsize=8,loc='outside lower center',ncol=3)
fig.suptitle('Configurable polling vs blocking IPC · tiantiyun-80c128g\n64 B · 1T / 4T workers per endpoint (C1 uses 1) · median and range of 3 runs',fontsize=13)
a.out.mkdir(parents=True,exist_ok=True)
for ext in ('svg','png'):fig.savefig(a.out/('single-poll-comparison.'+ext),dpi=170)
p=a.out/'single-poll-comparison.svg';p.write_text('\n'.join(s.rstrip() for s in p.read_text().splitlines())+'\n')
