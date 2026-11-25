import json,re
from pathlib import Path
from .results import RPC_PRESETS, is_number

class ConfigError(ValueError):pass

def unique(pairs):
 d={}
 for k,v in pairs:
  if not isinstance(k,str):raise ConfigError('mapping keys must be strings')
  if k in d:raise ConfigError(f'duplicate key: {k}')
  d[k]=v
 return d

def load(path):
 text=Path(path).read_text()
 if len(text)>1_000_000:raise ConfigError('config exceeds 1 MB')
 if Path(path).suffix.lower() in ('.yaml','.yml'):
  try:import yaml
  except ImportError:raise ConfigError('YAML requires PyYAML; JSON works with the Python standard library') from None
  class Loader(yaml.SafeLoader):pass
  def mapping(loader,node):
   return unique([(loader.construct_object(k,deep=True),loader.construct_object(v,deep=True)) for k,v in node.value])
  Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,mapping)
  try:data=yaml.load(text,Loader=Loader)
  except yaml.YAMLError as e:raise ConfigError('Invalid YAML: '+str(e)) from e
 else:
  data=json.loads(text,object_pairs_hook=unique,parse_constant=lambda x:(_ for _ in ()).throw(ConfigError('non-finite number: '+x)))
 return validate(data)

def keys(value,allowed,required,where):
 if not isinstance(value,dict):raise ConfigError(where+' must be an object')
 if not all(isinstance(k,str) for k in value):raise ConfigError(where+' keys must be strings')
 extra=set(value)-set(allowed);missing=set(required)-set(value)
 if extra or missing:raise ConfigError(f'{where}: unknown={sorted(extra)}, missing={sorted(missing)}')

def integer(x,lo,hi,name):
 if type(x)!=int or not lo<=x<=hi:raise ConfigError(f'{name} must be an integer in [{lo},{hi}]')
 return x

def array(xs,name,lo=1,hi=128,choices=None):
 if not isinstance(xs,list) or not xs or len(xs)>128:raise ConfigError(name+' must be a nonempty list (max 128)')
 for x in xs:
  if choices is not None:
   if not isinstance(x,(str,int)) or isinstance(x,bool) or x not in choices:raise ConfigError(f'{name}: unsupported value {x!r}')
  else:integer(x,lo,hi,name)
 if len(set(xs))!=len(xs):raise ConfigError(name+' has duplicate values')
 return xs

VARIANTS=['poll','yield','sleep1-default','sleep1-tight','spin20-sleep1','park-tight','hybrid20','server-spin20-sleep1']
RPC_CASES=list(RPC_PRESETS)
RUNNERS={
 'ipc-adaptive':{'script':'supplemental/ipc/run_adaptive.py','description':'Boost/iceoryx2 backoff, 1 worker/endpoint; both libraries','defaults':{'variants':['poll','spin20-sleep1'],'profiles':['paced'],'payloads':[64],'concurrencies':[32],'seconds':10,'repeats':3,'rate':1000}},
 'ipc-blocking':{'script':'supplemental/ipc/run_blocking.py','description':'Boost/iceoryx2 blocking and matched polling, configurable workers','defaults':{'engines':['boost-poll','boost-block','iox-poll','iox-block'],'profile':'full','payloads':[64],'concurrencies':[32],'workers':4,'seconds':3,'repeats':3,'rate':1000}},
 'rpc-matrix':{'script':'tools/run_matrix.py','description':'Native bRPC/coro_rpc preset matrix (TCP)','defaults':{'engines':['brpc','coro'],'cases':['64B-c1','64B-c32'],'seconds':3,'repeats':3,'warmup':1,'timeout_ms':1000}},
 'native-pipeline':{'script':'supplemental/run-native-pipeline.py','description':'Native coro pipeline / synchronous callers, opt-in target on origin/master','defaults':{'depths':[1,8],'concurrencies':[32],'payloads':[64],'callers':['coroutine'],'seconds':3,'repeats':3,'warmup':1,'timeout_ms':1000}},
}

def acceptance(value):
    defaults = {'min_repeats': 3, 'min_p99_samples': 1000, 'min_p999_samples': 10000,
                'tie_fraction': 0.01, 'p99_slo_us': 20}
    keys(value, defaults, [], 'acceptance')
    policy = {**defaults, **value}
    for field, minimum, maximum in [('min_repeats', 2, 100), ('min_p99_samples', 1000, 10**9),
                                     ('min_p999_samples', 10000, 10**9)]:
        integer(policy[field], minimum, maximum, field)
    tie = policy['tie_fraction']
    limit = policy['p99_slo_us']
    if not is_number(tie) or not 0 <= tie <= 0.1:
        raise ConfigError('tie_fraction must be between 0 and 0.1')
    if not is_number(limit) or not 0 < limit <= 10**7:
        raise ConfigError('p99_slo_us must be positive and at most 10000000')
    return policy


def builds(value):
    if not isinstance(value, dict):
        raise ConfigError('builds must be an object keyed by binary filename')
    for name, build in value.items():
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', name) or name in ('.', '..'):
            raise ConfigError(f'invalid binary filename in builds: {name!r}')
        fields = ['binary_sha256', 'revision', 'dependencies', 'compiler', 'flags']
        keys(build, fields, fields, f'builds.{name}')
        if not isinstance(build['binary_sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', build['binary_sha256']):
            raise ConfigError(f'builds.{name}.binary_sha256 must be a lowercase SHA256')
        for field in ('revision', 'compiler'):
            if not isinstance(build[field], str) or not build[field].strip():
                raise ConfigError(f'builds.{name}.{field} must be a nonempty string')
        if not isinstance(build['flags'], list) or not all(isinstance(flag, str) for flag in build['flags']):
            raise ConfigError(f'builds.{name}.flags must be a list of strings')
        deps = build['dependencies']
        if not isinstance(deps, dict) or not all(
                isinstance(k, str) and k and isinstance(v, str) and v.strip() for k, v in deps.items()):
            raise ConfigError(f'builds.{name}.dependencies must map names to version or digest strings')
    return value


def validate(data):
 required=['schema_version','name','host','experiments']
 keys(data,[*required,'acceptance'],required,'config')
 version=data['schema_version']
 if type(version)!=int or version not in (1,2):raise ConfigError('schema_version must be 1 or 2')
 if version==1 and 'acceptance' in data:raise ConfigError('acceptance requires schema_version 2')
 if not isinstance(data['name'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',data['name']):raise ConfigError('invalid name')
 h=data['host'];keys(h,['server_cpus','client_cpus','monitor_cpu'],['server_cpus','client_cpus','monitor_cpu'],'host')
 chosen=[]
 for role in ['server_cpus','client_cpus']:chosen+=array(h[role],role,0,4095)
 chosen.append(integer(h['monitor_cpu'],0,4095,'monitor_cpu'))
 if len(set(chosen))!=len(chosen):raise ConfigError('CPU sets/monitor must be disjoint')
 jobs=data['experiments']
 if not isinstance(jobs,list) or not 1<=len(jobs)<=64:raise ConfigError('experiments must contain 1..64 jobs')
 ids=set();normalized=[]
 for job in jobs:
  fields=['id','runner','binary_dir','binary','parameters']
  keys(job,fields+(['builds','baseline','comparison_set'] if version==2 else []),['id','runner','parameters'],'experiment')
  if 'builds' in job:builds(job['builds'])
  if 'baseline' in job and (not isinstance(job['baseline'],str) or
                           not re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_-]+(?:@[0-9a-f]{64})?',job['baseline'])):
   raise ConfigError('baseline must be implementation/variant or implementation/variant@binary_sha256')
  name=job['id']
  if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',name) or name in ids:raise ConfigError('invalid/duplicate experiment id')
  comparison_set=job.get('comparison_set', name)
  if not isinstance(comparison_set,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',comparison_set):raise ConfigError('invalid comparison_set')
  ids.add(name);runner=job['runner']
  if not isinstance(runner,str) or runner not in RUNNERS:raise ConfigError('unsupported runner')
  pathkey='binary' if runner=='native-pipeline' else 'binary_dir'
  if pathkey not in job or not isinstance(job[pathkey],str) or not job[pathkey] or '\x00' in job[pathkey]:raise ConfigError(pathkey+' required')
  if ('binary_dir' if pathkey=='binary' else 'binary') in job:raise ConfigError('wrong binary path field for runner')
  defaults=RUNNERS[runner]['defaults'];keys(job['parameters'],defaults,[],'parameters');params={**defaults,**job['parameters']}
  for k in ['seconds','repeats','warmup','timeout_ms','workers','rate']:
   if k in params:integer(params[k],1,{'seconds':600,'repeats':100,'warmup':600,'timeout_ms':60000,'workers':128,'rate':1000000000}[k],k)
  if 'payloads' in params:array(params['payloads'],'payloads',16,1048576,choices=[4,64,4096] if runner=='native-pipeline' else None)
  if 'concurrencies' in params:array(params['concurrencies'],'concurrencies',1,128,choices=[32,128,256] if runner=='native-pipeline' else None)
  if runner=='ipc-adaptive':array(params['variants'],'variants',choices=VARIANTS);array(params['profiles'],'profiles',choices=['idle','paced','full','burst'])
  elif runner=='ipc-blocking':
   array(params['engines'],'engines',choices=RUNNERS[runner]['defaults']['engines'])
   if params['profile'] not in ['idle','paced','full','burst']:raise ConfigError('invalid profile')
  elif runner=='rpc-matrix':
   array(params['engines'],'engines',choices=['brpc','coro']);array(params['cases'],'cases',choices=RPC_CASES)
   needed=8 if '64B-c32-8workers' in params['cases'] else 4
   if min(len(h['server_cpus']),len(h['client_cpus']))<needed:raise ConfigError(f'RPC cases need {needed} CPUs per role')
  else:
   array(params['depths'],'depths',choices=[1,8,16]);array(params['callers'],'callers',choices=['coroutine','sync'])
   if 'sync' in params['callers'] and 1 not in params['depths']:raise ConfigError('sync caller requires depth 1')
   if len(h['server_cpus'])!=4 or len(h['client_cpus'])!=4:raise ConfigError('native-pipeline requires exactly 4 CPUs per role')
  normalized.append({**job,'parameters':params})
 result={**data,'experiments':normalized}
 if version==2:result['acceptance']=acceptance(data.get('acceptance', {}))
 return result
