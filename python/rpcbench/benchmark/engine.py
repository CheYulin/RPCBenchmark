import fcntl,json,os,platform,shlex,signal,subprocess,sys,tempfile,time,uuid
from pathlib import Path
from .config import RUNNERS, acceptance
from .identity import digest, git_info, host_environment, sha, stamp
from .results import VALIDATION_VERSION, records

IPC_RUNNER_ROOT = 'python/rpcbench/runners/ipc'
IPC_BLOCKING_DEPENDENCIES = (
    'python/rpcbench/__init__.py',
    'python/rpcbench/runners/__init__.py',
    *(f'{IPC_RUNNER_ROOT}/{name}.py' for name in ('__init__', 'blocking', 'resources')),
)
RUNNER_DEPENDENCIES = {
    'ipc-blocking': IPC_BLOCKING_DEPENDENCIES,
    'ipc-adaptive': (*IPC_BLOCKING_DEPENDENCIES, f'{IPC_RUNNER_ROOT}/adaptive.py'),
    'rpc-matrix': ('python/rpcbench/__init__.py', 'python/rpcbench/runners/__init__.py',
                   'python/rpcbench/runners/native_matrix.py'),
    'native-pipeline': ('python/rpcbench/__init__.py', 'python/rpcbench/runners/__init__.py',
                        'python/rpcbench/runners/native_pipeline.py', 'python/rpcbench/runners/native_matrix.py',
                        'python/rpcbench/validation/__init__.py', 'python/rpcbench/validation/native.py'),
}


def write(path,obj):
 path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n');tmp.replace(path)
def resolved(repo,value):return str((repo/Path(value)).resolve())
def csv(xs):return ','.join(map(str,xs))

def plan(config,repo,out,python='python3'):
 repo=Path(repo).resolve();out=Path(out).resolve();jobs=[]
 for exp in config['experiments']:
  kind=exp['runner'];p=exp['parameters'];script=repo/RUNNERS[kind]['script'];raw=out/exp['id']/'raw'
  cmd=[python,str(script)];binaries=[];h=config['host'];common=['--server-cpus',csv(h['server_cpus']),'--client-cpus',csv(h['client_cpus'])]
  if kind.startswith('ipc-'):
   binary_dir=resolved(repo,exp['binary_dir']);cmd+=['--ipc-bin',binary_dir,'--output',str(raw),*common,'--seconds',str(p['seconds']),'--repeats',str(p['repeats']),'--rate',str(p['rate']),'--payloads',csv(p['payloads']),'--concurrencies',csv(p['concurrencies'])]
   if kind=='ipc-adaptive':
    cmd+=['--variants',csv(p['variants']),'--profiles',csv(p['profiles'])];count=2*len(p['variants'])*len(p['profiles']);binaries=[str(Path(binary_dir)/f'ipc-{f}-adaptive') for f in ['boost','iox']]
   else:
    cmd+=['--engines',csv(p['engines']),'--profile',p['profile'],'--workers',str(p['workers'])];count=len(p['engines']);binaries=[str(Path(binary_dir)/f'ipc-{e.split("-")[0]}-blocking') for e in p['engines']]
   count*=len(p['payloads'])*len(p['concurrencies'])*p['repeats']
  else:
   cmd+=['--out',str(raw),*common,'--monitor-cpu',str(h['monitor_cpu']),'--seconds',str(p['seconds']),'--rounds',str(p['repeats']),'--warmup',str(p['warmup']),'--timeout-ms',str(p['timeout_ms']),'--require-cgroup']
   if kind=='rpc-matrix':
    binary_dir=resolved(repo,exp['binary_dir']);cmd+=['--build',binary_dir]
    for key,flag in [('engines','--engine'),('cases','--case')]:
     for value in p[key]:cmd += [flag,str(value)]
    count=len(p['engines'])*len(p['cases'])*p['repeats'];binaries=[str(Path(binary_dir)/f'rpc_{e}') for e in p['engines']]
   else:
    binary=resolved(repo,exp['binary']);cmd+=['--binary',binary];binaries=[binary]
    for key,flag in [('depths','--depth'),('callers','--caller'),('concurrencies','--concurrency'),('payloads','--payload')]:
     for value in p[key]:cmd += [flag,str(value)]
    count=sum(1 for caller in p['callers'] for depth in p['depths'] if caller!='sync' or depth==1)*len(p['concurrencies'])*len(p['payloads'])*p['repeats']
  files=[str(script),*sorted(set(binaries))];missing=[x for x in files if not Path(x).is_file()]
  dependencies=[str(repo / file) for file in RUNNER_DEPENDENCIES.get(kind, ())]
  missing += [file for file in dependencies if not Path(file).is_file()]
  unknown_builds = exp.get('builds', {}).keys() - {Path(binary).name for binary in binaries}
  if unknown_builds:
   raise ValueError(f"{exp['id']}: builds contain unplanned binaries: {sorted(unknown_builds)}")
  jobs.append({'id':exp['id'],'runner':kind,'parameters':p,'raw_dir':str(raw),'argv':cmd,'command':shlex.join(cmd),'expected_cases':count,'files':files,'runner_dependencies':dependencies,'missing_files':missing,'minimum_phase_seconds':count*(p['seconds']+p.get('warmup',1)),'host':h,'builds':exp.get('builds', {}),'baseline':exp.get('baseline'),'comparison_set':exp.get('comparison_set', exp['id']),'cpu_window':'warmup_marker_to_report_flush' if kind.startswith('ipc-') else 'warmup_marker_to_process_exit'})
 return {'schema_version':config['schema_version'],'acceptance':acceptance(config.get('acceptance', {})),'validation_version':VALIDATION_VERSION,'name':config['name'],'repo':str(repo),'output':str(out),'jobs':jobs,'expected_cases':sum(j['expected_cases'] for j in jobs),'minimum_phase_seconds':sum(j['minimum_phase_seconds'] for j in jobs),'note':'Phases only; setup, teardown and checks add wall time. Commands execute sequentially.'}


def runtime_check(config,p):
 if sys.platform!='linux':raise RuntimeError('Execution requires Linux; plan/report work without running benchmarks')
 missing=[f for j in p['jobs'] for f in j['missing_files']]
 if missing:raise RuntimeError('Missing runner/binary files: '+', '.join(missing))
 chosen=config['host']['server_cpus']+config['host']['client_cpus']+[config['host']['monitor_cpu']]
 if not set(chosen)<=os.sched_getaffinity(0):raise RuntimeError('Configured CPUs are outside allowed affinity')
 siblings=[]
 for cpu in chosen:
  path=Path(f'/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list')
  if path.exists():siblings.append(path.read_text().strip())
 if len(set(siblings))!=len(siblings):raise RuntimeError('Configured CPUs reuse physical SMT siblings')
 if not Path('/sys/fs/cgroup/cgroup.controllers').exists():raise RuntimeError('cgroup v2 is required')
 if any(j['runner'].startswith('ipc-') for j in p['jobs']) and not os.access('/sys/fs/cgroup',os.W_OK):raise RuntimeError('Existing IPC runners require writable /sys/fs/cgroup (normally root)')


def terminate(proc):
 for sig,seconds in [(signal.SIGINT,10),(signal.SIGTERM,5),(signal.SIGKILL,5)]:
  if proc.poll() is not None:return
  try:os.killpg(proc.pid,sig)
  except ProcessLookupError:return
  try:proc.wait(timeout=seconds);return
  except subprocess.TimeoutExpired:pass


def source_hashes(repo, planned):
    root = Path(repo)
    paths = {Path(file) for job in planned['jobs'] for file in job['files']}
    paths.update(Path(file) for job in planned['jobs'] for file in job['runner_dependencies'])
    paths.update(root / name for name in (
        'bench.py', 'CMakeLists.txt', 'BUILD.bazel', 'MODULE.bazel', 'MODULE.bazel.lock', '.bazelversion',
    ))
    for folder in ('src', 'python', 'tools'):
        paths.update(path for path in (root / folder).rglob('*')
                     if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc')
    return {str(path): sha(path) for path in sorted(paths) if path.is_file()}


def build_identities(job, hashes):
    builds = {}
    for file in job['files'][1:]:
        name = Path(file).name
        build = job['builds'].get(name)
        if build and build['binary_sha256'] != hashes[file]:
            raise ValueError(f"{job['id']}: declared build hash does not match {file}")
        builds[name] = {**(build or {}), 'binary_sha256': hashes[file],
                        'provenance': 'declared-hash-verified' if build else 'binary-hash-only'}
    return builds


def attach_evidence(rows, entry, manifest, job):
    for row in rows:
        case = row['case']
        build = entry['binaries'][case['binary']]
        row['evidence'] = {
            'run_id': manifest['run_id'],
            'batch_id': manifest['batch_id'],
            'started_utc': row['observed_started_utc'] or entry['started_utc'],
            'finished_utc': entry['finished_utc'],
            'time_scope': 'case-start/job-finish' if row['observed_started_utc'] else 'job',
            'config_sha256': manifest['config_sha256'],
            'environment_sha256': manifest['environment_sha256'],
            'checkout_sha': manifest['git']['head'],
            'checkout_dirty': manifest['git']['dirty'],
            'source_sha256': manifest['source_sha256'],
            'runner_sha256': entry['runner_sha256'],
            'validation_version': VALIDATION_VERSION,
            'build': build,
            'baseline': job['baseline'],
            'comparison_set': job['comparison_set'],
        }
        row['result_id'] = digest({'run_id': manifest['run_id'], 'raw_sha256': row['raw_sha256'],
                                   'raw_file': row['raw_file']})


def execute(config, repo, out, python='python3'):
    from .report import report

    repo = Path(repo).resolve()
    out = Path(out).resolve()
    planned = plan(config, repo, out, python)
    runtime_check(config, planned)
    lock = Path(tempfile.gettempdir()) / f'rpcbenchmark-{os.getuid()}.lock'
    with lock.open('a') as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another benchmark-tool run holds the host/user lock') from None
        hashes = source_hashes(repo, planned)
        builds = {job['id']: build_identities(job, hashes) for job in planned['jobs']}
        environment = host_environment(config['host'])
        out.mkdir(parents=True, exist_ok=False)
        write(out / 'config.resolved.json', config)
        write(out / 'plan.json', planned)
        started = time.monotonic()
        run_id = uuid.uuid4().hex
        manifest = {
            'schema_version': 2, 'run_id': run_id, 'batch_id': run_id, 'status': 'running',
            'started_utc': stamp(), 'host': environment['host'], 'platform': platform.platform(),
            'environment': environment, 'environment_sha256': digest(environment), 'git': git_info(repo),
            'config_sha256': sha(out / 'config.resolved.json'), 'plan_sha256': sha(out / 'plan.json'),
            'source_sha256': digest(hashes), 'file_sha256_before': hashes, 'jobs': [],
            'acceptance': planned['acceptance'], 'acceptance_sha256': digest(planned['acceptance']),
            'validation_version': VALIDATION_VERSION,
            'exclusive_scope': 'Only other bench.py runs by this Unix user; external jobs are not excluded.',
        }
        dataset = {'schema_version': 2, 'name': config['name'], 'status': 'running',
                   'run_id': run_id, 'records': []}
        write(out / 'manifest.json', manifest)
        write(out / 'dataset.json', dataset)
        try:
            for job in planned['jobs']:
                runner_files = [job['files'][0], *job['runner_dependencies']]
                runner_hashes = {Path(file).relative_to(repo).as_posix(): hashes[file] for file in runner_files}
                entry = {
                    'id': job['id'], 'status': 'running', 'started_utc': stamp(),
                    'binaries': builds[job['id']], 'runner_sha256': digest(runner_hashes),
                    'runner_file_sha256': runner_hashes,
                    'expected_cases': job['expected_cases'], 'argv': job['argv'],
                }
                manifest['jobs'].append(entry)
                write(out / 'manifest.json', manifest)
                run_job(job, repo, out, entry, manifest, dataset)
                write(out / 'manifest.json', manifest)
                write(out / 'dataset.json', dataset)
            after = source_hashes(repo, planned)
            changed = sorted(path for path in hashes.keys() | after.keys() if hashes.get(path) != after.get(path))
            if changed:
                raise RuntimeError('Source/binary changed during execution: ' + ', '.join(changed))
            manifest['status'] = dataset['status'] = 'complete'
        except BaseException as error:
            manifest['status'] = dataset['status'] = 'failed'
            manifest['error'] = str(error) or type(error).__name__
            raise
        finally:
            manifest['finished_utc'] = stamp()
            manifest['elapsed_s'] = time.monotonic() - started
            write(out / 'dataset.json', dataset)
            manifest['dataset_sha256'] = sha(out / 'dataset.json')
            write(out / 'manifest.json', manifest)
            report(out)
    return out


def run_job(job, repo, out, entry, manifest, dataset):
    jobdir = Path(job['raw_dir']).parent
    jobdir.mkdir()
    entry['log'] = str((jobdir / 'runner.log').relative_to(out))
    scope, proc = None, None
    started = time.monotonic()
    env = {key: value for key, value in os.environ.items()
           if not key.startswith('IPC_') and key != 'PYTHONOPTIMIZE'}
    try:
        preexec = None
        if job['runner'] in ('rpc-matrix', 'native-pipeline'):
            line = next(line for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
            base = Path('/sys/fs/cgroup') / line.split('::', 1)[1].lstrip('/')
            scope = base / ('rpcbench-' + uuid.uuid4().hex)
            scope.mkdir()

            def preexec():
                (scope / 'cgroup.procs').write_text(str(os.getpid()))

        print(f"RUN {job['id']}: {job['expected_cases']} cases; log={jobdir / 'runner.log'}", flush=True)
        with (jobdir / 'runner.log').open('wb') as log:
            proc = subprocess.Popen(job['argv'], cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True, preexec_fn=preexec)
            timeout = job['minimum_phase_seconds'] + 40 * job['expected_cases'] + 60
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired as error:
                raise RuntimeError(f"{job['id']}: timed out after {timeout}s; see runner.log") from error
        if code:
            raise RuntimeError(f"{job['id']}: runner exited {code}; see runner.log")
        rows = records(job, out)
        entry.update(status='complete', cases=len(rows), finished_utc=stamp())
        attach_evidence(rows, entry, manifest, job)
        dataset['records'].extend(rows)
    except BaseException as error:
        entry.update(status='failed', error=str(error), finished_utc=stamp())
        raise
    finally:
        if proc is not None:
            terminate(proc)
            entry['exit_code'] = proc.poll()
        entry['elapsed_s'] = time.monotonic() - started
        if scope and scope.is_dir():
            try:
                for child in sorted(scope.rglob('*'), key=lambda path: len(path.parts), reverse=True):
                    if child.is_dir():
                        child.rmdir()
                scope.rmdir()
            except OSError as error:
                entry['cleanup_error'] = str(error)
                if entry.get('status') == 'complete':
                    entry['status'] = 'failed'
                    raise RuntimeError('Owned cgroup cleanup failed: ' + str(error)) from error
