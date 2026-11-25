"""Evidence shared by benchmark execution and reporting."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import socket
import subprocess


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def sha(path):
    with Path(path).open('rb') as source:
        result = hashlib.sha256()
        for block in iter(lambda: source.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def git_info(repo):
    def get(*args):
        command = subprocess.run(['git', '-C', str(repo), *args], capture_output=True)
        return command.stdout if command.returncode == 0 else None

    def value(*args):
        output = get(*args)
        return output.decode(errors='replace').strip() if output is not None else None

    status = value('status', '--porcelain', '--untracked-files=normal')
    patch = get('diff', '--binary', 'HEAD', '--')
    return {
        'head': value('rev-parse', 'HEAD'),
        'branch': value('branch', '--show-current'),
        'status': status,
        'dirty': bool(status) if status is not None else None,
        'tracked_patch_sha256': hashlib.sha256(patch).hexdigest() if patch is not None else None,
    }


def host_environment(host):
    def read(path):
        try:
            return Path(path).read_text().strip()
        except OSError:
            return None

    cpus = sorted(set(host['server_cpus'] + host['client_cpus'] + [host['monitor_cpu']]))
    cpuinfo = read('/proc/cpuinfo') or ''
    model = next((line.split(':', 1)[1].strip() for line in cpuinfo.splitlines()
                  if line.startswith(('model name', 'Hardware')) and ':' in line), None)
    topology = {}
    for cpu in cpus:
        path = Path('/sys/devices/system/cpu') / f'cpu{cpu}'
        topology[str(cpu)] = {
            'package': read(path / 'topology/physical_package_id'),
            'core': read(path / 'topology/core_id'),
            'thread_siblings': read(path / 'topology/thread_siblings_list'),
            'numa_nodes': sorted(node.name for node in path.glob('node[0-9]*')),
            'governor': read(path / 'cpufreq/scaling_governor'),
        }
    cgroup = next((line[3:] for line in (read('/proc/self/cgroup') or '').splitlines()
                   if line.startswith('0::')), '/')
    root = Path('/sys/fs/cgroup')
    cgroups = {}
    current = root / cgroup.lstrip('/')
    for scope in [current, *current.parents]:
        if not scope.is_relative_to(root):
            break
        cgroups[str(scope.relative_to(root))] = {
            key: read(scope / key) for key in ('cpu.max', 'cpuset.cpus.effective', 'cpuset.mems.effective')
        }
    return {
        'host': socket.gethostname(),
        'kernel': platform.release(),
        'arch': platform.machine(),
        'cpu_model': model,
        'topology': topology,
        'cgroup_limits': cgroups,
        'runner_environment': {key: os.environ.get(key) for key in ('LD_LIBRARY_PATH', 'LD_PRELOAD', 'LD_AUDIT')},
    }


def artifact(out, file_name):
    """Resolve an evidence link within its run directory."""
    path = (out / file_name).resolve()
    if Path(file_name).is_absolute() or not path.is_relative_to(out.resolve()):
        raise ValueError(f'Evidence path must be relative to the run: {file_name}')
    return path
