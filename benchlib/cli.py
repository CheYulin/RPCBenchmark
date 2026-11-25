import argparse,json,sys,uuid
from pathlib import Path
from .config import load,RUNNERS,ConfigError
from .engine import execute,plan,stamp
from .report import report
from .history import history

def main(argv=None):
 p=argparse.ArgumentParser(description='Configuration → plan → existing Linux runners → evidence + standalone HTML')
 sub=p.add_subparsers(dest='command',required=True);sub.add_parser('catalog')
 for cmd in ['plan','run']:
  q=sub.add_parser(cmd);q.add_argument('config',type=Path);q.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1]);q.add_argument('--out',type=Path);q.add_argument('--python',default='python3')
 q=sub.add_parser('report');q.add_argument('output',type=Path)
 q=sub.add_parser('history');q.add_argument('runs',type=Path,nargs='+');q.add_argument('--out',type=Path,required=True)
 a=p.parse_args(argv)
 try:
  if a.command=='catalog':
   print(json.dumps({k:{'description':v['description'],'script':v['script'],'defaults':v['defaults']} for k,v in RUNNERS.items()},ensure_ascii=False,indent=2));return 0
  if a.command=='report':print(report(a.output));return 0
  if a.command=='history':print(history(a.runs,a.out));return 0
  config=load(a.config);repo=a.repo.resolve();suffix='PLAN' if a.command=='plan' else stamp().replace(':','-')+'-'+uuid.uuid4().hex[:8];out=a.out or repo/'results'/(config['name']+'-'+suffix)
  if a.command=='plan':print(json.dumps(plan(config,repo,out,a.python),ensure_ascii=False,indent=2));return 0
  result=execute(config,repo,out,a.python);print('REPORT '+str(result/'index.html'));return 0
 except KeyboardInterrupt:
  print('Interrupted; inspect manifest and raw logs for cleanup/status.',file=sys.stderr);return 130
 except (ConfigError,ValueError,RuntimeError,OSError) as e:
  print(f'ERROR: {e}',file=sys.stderr);return 1
