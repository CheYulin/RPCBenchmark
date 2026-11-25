import copy,json,tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from rpcbench.benchmark.config import load,validate,ConfigError
from rpcbench.benchmark.engine import plan,records
from rpcbench.benchmark.report import summarize,report
ROOT=Path(__file__).resolve().parents[1]

class BenchmarkToolTest(unittest.TestCase):
 def setUp(self):self.c=load(ROOT/'experiments/runner-smoke.json')
 def test_matrix_counts(self):
  self.assertEqual(plan(self.c,ROOT,ROOT/'results/test')['expected_cases'],6)
  self.assertEqual(plan(load(ROOT/'experiments/ipc-c32.json'),ROOT,ROOT/'results/test')['expected_cases'],72)
  self.assertEqual(plan(load(ROOT/'experiments/native-pipeline.json'),ROOT,ROOT/'results/test')['expected_cases'],36)
 def test_invalid_config(self):
  for mutation in [lambda c:c['host'].update(monitor_cpu=16),lambda c:c['experiments'][0]['parameters'].update(seconds=True),lambda c:c['experiments'][0]['parameters'].update(shell='whoami'),lambda c:c['experiments'].append(c['experiments'][0]),lambda c:c.update(schema_version=True)]:
   c=copy.deepcopy(self.c);mutation(c)
   with self.assertRaises(ConfigError):validate(c)
 def test_argv_not_shell(self):
  self.c['experiments'][0]['binary_dir']='a b;$(touch bad)'
  p=plan(validate(self.c),ROOT,ROOT/'results/test')
  self.assertIn(str(ROOT/'a b;$(touch bad)'),p['jobs'][0]['argv'])
  self.assertFalse((ROOT/'results/test').exists())
 def test_duplicate_json(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'x.json';f.write_text('{"name":1,"name":2}')
   with self.assertRaises(ConfigError):load(f)
 def test_yaml_equivalence(self):
  try:import yaml
  except ImportError:self.skipTest('optional PyYAML absent')
  self.assertEqual(load(ROOT/'experiments/ipc-c32.yaml'),load(ROOT/'experiments/ipc-c32.json'))
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'x.yaml';f.write_text('name: a\nname: b\n')
   with self.assertRaises(ConfigError):load(f)
 def test_result_validation_and_cpu(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d);raw=out/'raw';raw.mkdir();f=raw/'boost-c32-r1.json'
   r={'errors':0,'attempts':2,'success':2,'histogram':[[1,2]],'p99_us':1,'samples':2,'schedule':{'samples':0,'scheduled_p99_us':0},'cpu_us':{'server':1000000,'client':1000000}}
   job={'id':'x','runner':'ipc-blocking','raw_dir':str(raw),'expected_cases':1,'parameters':{},'cpu_window':'test'}
   f.write_text(json.dumps(r));self.assertIsNone(records(job,out)[0]['metrics']['cores']);self.assertEqual(records(job,out)[0]['metrics']['samples'],2);self.assertIsNone(records(job,out)[0]['metrics']['scheduled_p99_us'])
   r['cpu_window_s']=2;f.write_text(json.dumps(r));self.assertEqual(records(job,out)[0]['metrics']['cores'],1)
   r['histogram']=[[1,1]];f.write_text(json.dumps(r))
   with self.assertRaisesRegex(RuntimeError,'histogram'):records(job,out)
   job['expected_cases']=2
   with self.assertRaisesRegex(RuntimeError,'expected 2'):records(job,out)
 def test_grouping_missing_and_escaping(self):
  rows=[{'experiment':'x','runner':'x','dimensions':{'histogram_schema':s},'metrics':{'p99_us':n,'cores':None},'success':100,'raw_file':'a'} for s,n in [('old',2),('new',20),('old',4)]]
  d={'name':'</script><img src=x>','status':'failed','records':rows}
  s=summarize(d);self.assertEqual(len(s['groups']),2);self.assertEqual(s['groups'][0]['metrics']['p99_us']['median'],3);self.assertIsNone(s['groups'][0]['metrics']['cores'])
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);(p/'dataset.json').write_text(json.dumps(d));(p/'manifest.json').write_text('{}');report(p)
   page=(p/'index.html').read_text();self.assertNotIn('</script><img',page);self.assertIn('\\u003c/script',page)

class LeaderboardTest(unittest.TestCase):
 def setUp(self):
  from unittest.mock import patch
  from rpcbench.benchmark.engine import IPC_BLOCKING_DEPENDENCIES
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  self.repo=Path(self.tmp.name)
  self.config=load(ROOT/'experiments/ipc-leaderboard.json')
  self.config['experiments'][0]['parameters'].update(engines=['boost-poll','iox-block'],payloads=[64,4096],
                                                    concurrencies=[32],seconds=1)
  self.script=self.repo/'tools/run_ipc_blocking.py'
  self.script.parent.mkdir(parents=True)
  self.script.write_text(FAKE_RUNNER)
  for relative in IPC_BLOCKING_DEPENDENCIES:
   source = self.repo / relative
   source.parent.mkdir(parents=True, exist_ok=True)
   source.write_text('# Source identity fixture for the runner plan.\n')
  self.build=self.repo/'build-concurrent'
  self.build.mkdir()
  for family in ['boost','iox']:(self.build/f'ipc-{family}-blocking').write_text(family)
  patcher=patch('rpcbench.benchmark.engine.runtime_check')  # CPU/cgroup preflight requires Linux and real root.
  patcher.start()
  self.addCleanup(patcher.stop)

 def run_fixture(self,name):
  from rpcbench.benchmark.engine import execute
  out=self.repo/name
  execute(validate(self.config),self.repo,out,sys.executable)
  return out

 def test_normalized_matrix_through_report_and_provenance(self):
  from rpcbench.benchmark.identity import sha
  self.config['experiments'][0]['builds']={
   'ipc-boost-blocking':{'binary_sha256':sha(self.build/'ipc-boost-blocking'),'revision':'example-a',
                         'dependencies':{'boost':'1.87.0'},'compiler':'fixture', 'flags':['-O3']},
  }
  out=self.run_fixture('out')
  path=out/'leaderboard.json'
  before=path.read_bytes()
  board=json.loads(before)
  self.assertEqual(len(board['cohorts']),2)
  self.assertEqual(board['exclusions'],[])
  for cohort in board['cohorts']:
   boost,iox=cohort['candidates']
   self.assertEqual(boost['build']['revision'],'example-a')
   self.assertEqual(boost['metrics']['p99_us']['rank'],1)
   self.assertEqual(iox['metrics']['p99_us']['rank'],2)
   self.assertEqual(iox['metrics']['cores']['rank'],1)
   self.assertIn('p99_slo_exceeded',iox['metrics']['cores_at_p99_slo']['reasons'])
   self.assertEqual(len(cohort['pareto']),2)
  matrix=board['matrices'][0]['metrics']['p99_us']
  self.assertEqual(matrix[1]['valid_cases'],2)
  self.assertAlmostEqual(matrix[1]['geometric_mean_factor'],0.4)
  report(out)
  self.assertEqual(path.read_bytes(),before)
  raw=out/board['cohorts'][0]['candidates'][0]['runs'][0]['raw_file']
  raw.write_text(raw.read_text()+' ')
  report(out)
  new=json.loads(path.read_text())
  self.assertEqual(new['cohorts'],[])
  self.assertIn('evidence_hash_mismatch',new['exclusions'][0]['reason'])

 def test_missing_input_and_conflicting_rounds_cannot_win(self):
  self.config['experiments'][0]['parameters']['engines']=['boost-poll']
  second=copy.deepcopy(self.config['experiments'][0])
  second.update(id='second')
  second['parameters'].update(engines=['iox-block'],payloads=[64])
  self.config['experiments'].append(second)
  out=self.run_fixture('missing')
  board=json.loads((out/'leaderboard.json').read_text())
  row=board['matrices'][0]['metrics']['p99_us'][1]
  self.assertEqual((row['valid_cases'],row['planned_cases']), (1,2))
  self.assertIsNone(row['geometric_mean_factor'])

  import shutil
  shutil.copytree(self.build,self.repo/'second-build')
  second.update(binary_dir='second-build')
  second['parameters'].update(engines=['boost-poll'],payloads=[64,4096])
  out=self.run_fixture('duplicate')
  board=json.loads((out/'leaderboard.json').read_text())
  self.assertTrue(board['exclusions'])
  for cohort in board['cohorts']:
   self.assertIsNone(cohort['candidates'][0]['metrics']['p99_us']['rank'])

 def test_version_history_and_distinct_environments(self):
  from rpcbench.benchmark.history import collect
  from rpcbench.benchmark.identity import sha
  self.config['experiments'][0]['parameters'].update(engines=['boost-poll'])
  first=self.run_fixture('first')
  binary=self.build/'ipc-boost-blocking'
  binary.write_text('new build')
  self.config['experiments'][0]['builds']={binary.name:{
   'binary_sha256':sha(binary),'revision':'example-b','dependencies':{},'compiler':'fixture','flags':[],
  }}
  second=self.run_fixture('second')
  history=collect([first,second])
  self.assertEqual(len(history['trends']),2)
  self.assertTrue(all(len(series['observations'])==2 for series in history['trends']))
  self.assertEqual(history['trends'][0]['observations'][-1]['build']['revision'],'example-b')
  self.config['host']['server_cpus']=[20,22]
  third=self.run_fixture('third')
  self.assertEqual(len(collect([first,second,third])['trends']),4)
  with self.assertRaisesRegex(ValueError,'Duplicate archived'):collect([first,first])

 def test_incomplete_run_cannot_rank(self):
  self.config['experiments'][0]['parameters']['repeats']=1
  out=self.run_fixture('one-repeat')
  board=json.loads((out/'leaderboard.json').read_text())
  result=board['cohorts'][0]['candidates'][0]['metrics']['p99_us']
  self.assertIsNone(result['rank'])
  self.assertIn('repeats_insufficient',result['reasons'])
  manifest=json.loads((out/'manifest.json').read_text())
  manifest['status']='failed'
  (out/'manifest.json').write_text(json.dumps(manifest))
  report(out)
  self.assertEqual(json.loads((out/'leaderboard.json').read_text())['exclusions'],[{'reason':'run_incomplete'}])

 def test_count_alone_cannot_accept_wrong_case(self):
  p=plan(self.config,self.repo,self.repo/'error')
  out=self.run_fixture('valid')
  job=p['jobs'][0]
  job['raw_dir']=str(out/'blocking/raw')
  raw=Path(job['raw_dir'])
  path=next(raw.glob('boost-*.json'))
  row=json.loads(path.read_text())
  row['repeat']=99
  path.write_text(json.dumps(row))
  with self.assertRaisesRegex(RuntimeError,'repeat outside planned range'):
   records(job,out)

 def test_ipc_plan_tracks_canonical_runner_dependencies(self):
  source=(self.repo/'python/rpcbench/runners/ipc/resources.py').resolve()
  source.unlink()
  job=plan(self.config,self.repo,self.repo/'run')['jobs'][0]
  self.assertIn(str(source),job['runner_dependencies'])
  self.assertIn(str(source),job['missing_files'])

 def test_presets_match_legacy_runner(self):
  from rpcbench.runners.native_matrix import CASES
  from rpcbench.benchmark.results import RPC_PRESETS
  self.assertEqual(RPC_PRESETS,CASES)


# Deterministic transport-free process fixture: exercises CLI runner argv and
# on-disk evidence without claiming a hardware or performance measurement.
FAKE_RUNNER=r"""
import argparse,json
from pathlib import Path
p=argparse.ArgumentParser()
for key in ['ipc-bin','output','server-cpus','client-cpus','seconds','repeats','rate',
            'payloads','concurrencies','engines','profile','workers']:p.add_argument('--'+key,required=True)
args=p.parse_args()
out=Path(args.output);out.mkdir()
for repeat in range(int(args.repeats)):
 for payload in map(int,args.payloads.split(',')):
  for concurrency in map(int,args.concurrencies.split(',')):
   for engine in args.engines.split(','):
    family,mode=engine.split('-')
    latency=10 if family=='boost' else 25
    success=12000
    row=dict(engine=engine,family=family,mode=mode,repeat=repeat,payload=payload,concurrency=concurrency,
             profile=args.profile,workers=1,effective_workers=1,configured_workers=1,active_lanes=concurrency,
             server_cpus=args.server_cpus,client_cpus=args.client_cpus,notify_delay_us=0,errors=0,rpc_errors=0,
             mismatches=0,success=success,attempts=success,samples=success,elapsed_s=1,rps=success,
             p50_us=latency,p95_us=latency,p99_us=latency,p999_us=latency,max_us=latency,
             histogram=[[latency,success]],histogram_schema='us1_then_log64_v2',cpu_window_s=1,
             cpu_us={'server':400000 if family=='boost' else 250000,'client':300000},
             resources={role:{'rss_kib':51200,'pss_kib':40960} for role in ('server','client')})
    (out/f'{engine}-c{concurrency}-{payload}-{repeat}.json').write_text(json.dumps(row))
"""

if __name__=='__main__':unittest.main()
