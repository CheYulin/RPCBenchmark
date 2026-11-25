#!/usr/bin/env python3
import argparse,json,hashlib,math
from pathlib import Path
from collections import defaultdict
from statistics import median
p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
env=json.loads((a.root/'environment.json').read_text());args=env['args'];variants=args['variants'].split(',');profiles=args['profiles'].split(',');cs=list(map(int,args['concurrencies'].split(',')));ns=list(map(int,args['payloads'].split(',')))
expected={(v,f,p,n,c,i) for v in variants for f in ['boost','iox'] for p in profiles for n in ns for c in cs for i in range(args['repeats'])};seen=set();groups=defaultdict(list);hashes={}
for path in a.root.glob('*/*-c*-*.json'):
 r=json.loads(path.read_text());key=(r['variant'],r['family'],r['profile'],r['payload'],r['concurrency'],r['repeat']);assert key not in seen;seen.add(key)
 assert r['errors']==0 and r['success']==r['attempts']==r['samples']==sum(n for _,n in r['histogram'])
 assert r['notify_delay_us']==0
 assert r['configured_workers']==1 and r['effective_workers']==1
 assert all(r['resources'][x]['threads']==2 for x in ['server','client'])
 assert all(0<=r['cpu_us'][x]/r['cpu_window_s']/1e6<1.25 for x in ['server','client'])
 if r['profile']=='paced':assert args['rate']*.95<=r['rps']<=args['rate']*1.01
 if r['profile']!='idle':assert 0<r['p50_us']<=r['p99_us']<=r['p999_us']<=math.ceil(r['max_us'])
 groups[key[:-1]].append(r);hashes[str(path.relative_to(a.root))]=hashlib.sha256(path.read_bytes()).hexdigest()
assert seen==expected,{'missing':sorted(expected-seen),'extra':sorted(seen-expected)}
def spread(xs):return {'median':median(xs),'min':min(xs),'max':max(xs)}
rows=[]
for key,rs in sorted(groups.items()):
 metrics={k:spread([r[k] for r in rs]) for k in ['rps','p50_us','p99_us','p999_us','max_us']}
 metrics['cores']=spread([sum(r['cpu_us'].values())/r['cpu_window_s']/1e6 for r in rs])
 for k in ['late_p99_us','late_p999_us','scheduled_p99_us','scheduled_p999_us']:metrics[k]=spread([r['schedule'][k] for r in rs])
 metrics['pss_mib']=spread([sum(r['resources'][x]['pss_kib'] for x in ['server','client'])/1024 for r in rs])
 rows.append(dict(zip(['variant','family','profile','payload','concurrency'],key),metrics=metrics,runs=len(rs),samples=sum(r['success'] for r in rs),min_samples=min(r['success'] for r in rs),tail_warning=rs[0]['profile']!='idle' and min(r['success'] for r in rs)<10000,backoff_log=rs[0]['backoff_log']))
s={'schema':'ipc-adaptive-v1','cases':len(seen),'success':sum(r['samples'] for r in rows),'errors':0,'rows':rows,'raw_sha256':hashes,'environment':env,'scope':'RTT from actual send; additional scheduled completion includes pacing lateness. Closed loop, 1 outstanding/lane. Default scheduling, no competing co-located workload guarantee.'}
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(s,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'cases':s['cases'],'success':s['success'],'errors':0}))
