#!/usr/bin/env python3
"""Read-only branch/worktree coverage audit; optional explicit fetch."""
import argparse,json,subprocess
from pathlib import Path

def audit(repo, main):
 def git(*args):return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()
 refs=[]
 for line in git('for-each-ref','--format=%(refname:short)|%(objectname)|%(symref)','refs/heads','refs/remotes').splitlines():
  name,sha,sym=line.split('|')
  if sym or name==main:continue
  missing=int(git('rev-list','--count',main+'..'+name))
  refs.append({'ref':name,'sha':sha,'is_ancestor':subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',name,main]).returncode==0,'commits_not_in_main':missing,'cherry':git('cherry',main,name).splitlines() if missing else []})
 worktrees=[]
 for line in git('worktree','list','--porcelain').splitlines():
  if line.startswith('worktree '):
   path=line[9:];worktrees.append({'path':path,'status':subprocess.check_output(['git','-C',path,'status','--porcelain'],text=True).splitlines()})
 return {'main':main,'main_sha':git('rev-parse',main),'current_sha':git('rev-parse','HEAD'),'current_branch':git('branch','--show-current'),'current_behind':int(git('rev-list','--count','HEAD..'+main)),'branches':refs,'worktrees':worktrees,'scope':'Local refs and configured remote-tracking refs; uncommitted/untracked files are not branch commits.'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,default=Path('.'));p.add_argument('--main',default='origin/master');p.add_argument('--fetch',action='store_true');p.add_argument('--output',type=Path);a=p.parse_args()
 if a.fetch:subprocess.run(['git','-C',str(a.repo),'fetch','--all','--prune'],check=True)
 result=json.dumps(audit(a.repo,a.main),ensure_ascii=False,indent=2)+'\n'
 if a.output:a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(result)
 else:print(result,end='')
