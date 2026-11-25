#!/usr/bin/env python3
"""Isolated configurable-backoff matrix; reuse measurement/cleanup harness."""
import argparse,json,os,hashlib,platform
from pathlib import Path
from types import SimpleNamespace
from .blocking import case
VARIANTS={
 'poll':('poll',0,1000,0),
 'yield':('yield',0,1000,0),
 'sleep1-default':('sleep',0,1000,0),
 'sleep1-tight':('sleep',0,1000,1),
 'spin20-sleep1':('sleep',20,1000,1),
 'park-tight':('park',0,1000,1),
 'hybrid20':('hybrid',20,1000,1),
 'server-spin20-sleep1':('sleep',20,1000,1),
}

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--ipc-bin',type=Path,required=True);p.add_argument('--variants',default=','.join(v for v in VARIANTS if v!='server-spin20-sleep1'));p.add_argument('--profiles',default='paced');p.add_argument('--concurrencies',default='1,128');p.add_argument('--payloads',default='64');p.add_argument('--seconds',type=int,default=3);p.add_argument('--repeats',type=int,default=1);p.add_argument('--rate',type=int,default=1000);p.add_argument('--server-cpus',default='16,18,20,22');p.add_argument('--client-cpus',default='24,26,28,30');a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    variants=a.variants.split(',');assert all(x in VARIANTS for x in variants)
    env={'args':vars(a),'platform':platform.platform(),'loadavg':Path('/proc/loadavg').read_text(),'variants':VARIANTS,'binaries':{f:hashlib.sha256((a.ipc_bin/f'ipc-{f}-adaptive').read_bytes()).hexdigest() for f in ('boost','iox')}}
    (a.output/'environment.json').write_text(json.dumps(env,indent=2,default=str)+'\n')
    for repeat in range(a.repeats):
     for profile in a.profiles.split(','):
      for payload in map(int,a.payloads.split(',')):
       for concurrency in map(int,a.concurrencies.split(',')):
        order=variants[repeat%len(variants):]+variants[:repeat%len(variants)]
        for variant in order:
         policy,spin,sleep,slack=VARIANTS[variant]
         os.environ.update(IPC_BACKOFF=policy,IPC_SPIN_US=str(spin),IPC_SLEEP_NS=str(sleep),IPC_TIMER_SLACK_NS=str(slack))
         out=a.output/variant;out.mkdir(exist_ok=True)
         args=SimpleNamespace(profile=profile,rate=a.rate,workers=1,server_cpus=a.server_cpus,client_cpus=a.client_cpus,seconds=a.seconds)
         if variant=='server-spin20-sleep1':args.client_env={'IPC_BACKOFF':'poll'}
         for family in ('boost','iox') if repeat%2==0 else ('iox','boost'):
          engine=family+'-poll'
          case(engine,a.ipc_bin/f'ipc-{family}-adaptive',payload,concurrency,repeat,args,out)
          stem=f'{profile}-{repeat}-{payload}-c{concurrency}-{engine}';path=out/(stem+'.json');r=json.loads(path.read_text())
          logs=(out/(stem+'.client.log')).read_text().splitlines()
          schedule=[line.split('SCHEDULE_STATS ',1)[1] for line in logs if line.startswith('SCHEDULE_STATS ')]
          assert len(schedule)==1
          r.update(variant=variant,backoff=policy,spin_us=spin,sleep_ns=sleep,requested_timer_slack_ns=slack,schedule=json.loads(schedule[0]))
          r['server_backoff_log']=next(line for line in (out/(stem+'.server.log')).read_text().splitlines() if line.startswith('BACKOFF '))
          r['backoff_log']=next(line for line in logs if line.startswith('BACKOFF '))
          if profile=='paced':assert r['schedule']['samples']>=r['success']
          assert all(r['resources'][role]['threads']==2 for role in ('server','client'))
          path.write_text(json.dumps(r)+'\n')
    print('MATRIX_COMPLETE',flush=True)


if __name__ == "__main__":
    main()
