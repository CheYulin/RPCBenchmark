#!/usr/bin/env python3
"""Aggregate only the new notification experiment; preserve the old matrix."""
import argparse,hashlib,json,math
from pathlib import Path
from collections import defaultdict
from statistics import median
p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('output',type=Path);p.add_argument('--workers',type=int,default=4);p.add_argument('--engines',default='boost-poll,boost-block,iox-poll,iox-block');a=p.parse_args()
engines=a.engines.split(',')
configs={'full':[(n,c) for n in (64,4096,65536,1048576) for c in (1,8,32,128)],'idle':[(64,128)],'paced':[(64,1),(64,128)],'burst':[(64,128)]}
expected={(profile,engine,n,c,r) for profile,points in configs.items() for n,c in points for engine in engines for r in range(3)}
seen=set();groups=defaultdict(list);hashes={};environments={}
for profile in configs:
 root=a.root/('blocking-'+profile);environments[profile]=json.loads((root/'environment.json').read_text())
 for path in root.glob('*-c*-*.json'):
  r=json.loads(path.read_text());key=(r['profile'],r['engine'],r['payload'],r['concurrency'],r['repeat'])
  assert key not in seen;seen.add(key)
  assert r['errors']==0 and r['attempts']==r['success']==r['samples']
  assert r['notify_delay_us']==0
  assert r.get('configured_workers',4)==a.workers
  assert r.get('effective_workers',min(4,r['concurrency']))==min(a.workers,r['concurrency'])
  if profile=='paced':assert 950<=r['rps']<=1010, (key,r['rps'])
  assert sum(n for _,n in r['histogram'])==r['samples']
  assert r['histogram_schema']=='us1_then_log64_v2'
  assert r['active_lanes']==(0 if profile=='idle' else r['concurrency'])
  if profile!='idle':assert r['samples']>0 and 0<r['p50_us']<=r['p99_us']<=r['p999_us']<=math.ceil(r['max_us'])
  for role in ('server','client'):
   assert 0<=r['cpu_us'][role]/r['cpu_window_s']/1e6<a.workers+0.25
  groups[key[:4]].append(r);hashes[f'{root.name}/{path.name}']=hashlib.sha256(path.read_bytes()).hexdigest()
assert seen==expected,{'missing':sorted(expected-seen),'extra':sorted(seen-expected)}
def spread(v):return {'median':median(v),'min':min(v),'max':max(v)}
rows=[]
for (profile,engine,n,c),runs in sorted(groups.items()):
 metrics={k:spread([r[k] for r in runs]) for k in ('rps','mean_us','p50_us','p99_us','p999_us','max_us','teardown_window_s')}
 for role in ('server','client'):
  metrics[role+'_cores']=spread([r['cpu_us'][role]/r['cpu_window_s']/1e6 for r in runs])
  for k in ('pss_kib','rss_kib','threads','fds'):metrics[role+'_'+k]=spread([r['resources'][role][k] for r in runs])
 metrics['cores']=spread([sum(r['cpu_us'].values())/r['cpu_window_s']/1e6 for r in runs])
 metrics['pss_mib']=spread([sum(r['resources'][role]['pss_kib'] for role in ('server','client'))/1024 for r in runs])
 metrics['cpu_us_per_request']=spread([sum(r['cpu_us'].values())/r['success'] for r in runs]) if profile!='idle' else None
 rows.append({'workers':a.workers,'profile':profile,'engine':engine,'payload':n,'concurrency':c,'metrics':metrics,'samples':sum(r['samples'] for r in runs),'min_samples':min(r['samples'] for r in runs),'tail_warning':profile!='idle' and min(r['samples'] for r in runs)<10000,'runs':3})
result={'schema':'ipc-blocking-v1','cases':len(seen),'errors':0,'success':sum(r['samples'] for r in rows),'date':'2026-11-11','rows':rows,'environments':environments,'raw_sha256':hashes,'scope':'New notification implementation with matched polling controls; original five-library matrix unchanged. Idle/full/paced-closed-loop/10ms-on-90ms-off burst. CPU sampled before endpoint destruction.'}
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'cases':len(seen),'success':result['success'],'errors':0}))
