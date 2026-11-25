#!/usr/bin/env python3
"""Catalog and isolated offline tests; never launches a benchmark or real SDK."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

from module_checks.registry import inventory, load
from module_checks.evidence import source_snapshot, changed_sources

ROOT = Path(__file__).resolve().parents[1]


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def run_suites(data, repo, modules, out, suite_ids=()):
    out.mkdir(parents=True, exist_ok=False)
    write(out / 'modules.json', data)
    report = {'repo': str(repo), 'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'status': 'running', 'manual_validation': 'not_run', 'suites': [], 'scope': 'Offline contracts only; no SDK, BPF attachment or performance acceptance.'}
    report['selection'] = {'modules': [module['id'] for module in modules], 'suites': sorted(suite_ids)}
    report['external_suites'] = [
        {'module': module['id'], **suite, 'status': 'not_run'}
        for module in modules for suite in module.get('external_suites', [])
    ]
    started = time.monotonic()
    report['source_sha256'] = source_snapshot(repo)
    report['runner_sha256'] = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in [Path(__file__), *Path(__file__).with_name('module_checks').glob('*.py')]}
    worker = Path(__file__).with_name('module_checks') / 'worker.py'
    interrupted = False
    try:
        for module in modules:
            if not module['offline_suites'] and not suite_ids:
                report['suites'].append({'module': module['id'], 'status': 'manual-only', 'tests': 0})
            for suite in module['offline_suites']:
                if suite_ids and suite['id'] not in suite_ids:
                    continue
                record = {'module': module['id'], 'id': suite['id'], 'status': 'running', 'tests': 0,
                          'purpose': suite.get('purpose'), 'expected_exit': 0,
                          'declared_expected_failures': suite.get('expected_failures', 0),
                          'level': suite.get('level', 'UT'),
                          'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}
                report['suites'].append(record)
                folder = repo / suite['path']
                missing = [cmd for cmd in suite['requires'] if not shutil.which(cmd)]
                if missing or not folder.is_dir() or not list(folder.glob(suite['pattern'])):
                    record.update(status='unavailable', exit_code=None,
                                  reason=f"Missing tests for {suite['path']}/{suite['pattern']} or tools: {missing}")
                    continue
                dest = out / (suite['id'] + '.json')
                argv = [sys.executable, '-B', str(worker), str(folder), suite['pattern'], str(dest),
                        *[str(repo / p) for p in suite['pythonpath']]]
                record.update(argv=argv, log=suite['id'] + '.log')
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
                env.pop('PYTHONPATH', None)
                env.pop('PYTHONHOME', None)
                env.pop('PYTHONOPTIMIZE', None)
                print('CHECK ' + suite['id'], flush=True)
                suite_started = time.monotonic()
                with (out / record['log']).open('w') as log:
                    proc = subprocess.Popen(argv, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT,
                                            start_new_session=True)
                    try:
                        code = proc.wait(timeout=suite['timeout_seconds'])
                    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        proc.wait()
                        record.update(status='timeout' if isinstance(exc, subprocess.TimeoutExpired) else 'interrupted',
                                      exit_code=proc.returncode)
                        if isinstance(exc, KeyboardInterrupt):
                            raise
                        continue
                    finally:
                        record.update(finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                      elapsed_s=time.monotonic() - suite_started)
                if dest.exists():
                    record.update(json.loads(dest.read_text()))
                if code != 0 or record['status'] == 'running':
                    if record['status'] != 'incomplete':
                        record['status'] = 'failed'
                if record['status'] == 'passed' and record['expected_failures'] != record['declared_expected_failures']:
                    record.update(status='failed', reason='Observed unittest expected failures differ from the catalog')
                record['exit_code'] = code
                write(out / 'summary.json', report)
    except KeyboardInterrupt:
        interrupted = True
        raise
    finally:
        report['tests'] = sum(s['tests'] for s in report['suites'])
        states = [s['status'] for s in report['suites'] if s['status'] != 'manual-only']
        report['status'] = ('failed' if any(s in {'failed', 'timeout'} for s in states) else
                            'passed' if states and all(s == 'passed' for s in states) and not interrupted else 'incomplete')
        changed = changed_sources(report['source_sha256'], source_snapshot(repo))
        if changed:
            report.update(status='failed', changed_sources=changed)
        report['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        report['elapsed_s'] = time.monotonic() - started
        write(out / 'summary.json', report)
    print(f"{report['status']}: {report['tests']} tests; {out / 'summary.json'}")
    return 0 if report['status'] == 'passed' else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['list', 'check', 'test'])
    parser.add_argument('--repo', type=Path, default=ROOT)
    parser.add_argument('--manifest', type=Path, default=ROOT / 'supplemental/modules.json')
    parser.add_argument('--module', action='append', default=[])
    parser.add_argument('--suite', action='append', default=[], help='Select a registered offline suite by id; repeatable')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--require-workspace', action='store_true', help='Require uncommitted IPC module too')
    args = parser.parse_args(argv)
    try:
        data = load(args.manifest)
        repo = args.repo.resolve()
        unknown = set(args.module) - {m['id'] for m in data['modules']}
        if unknown:
            raise ValueError(f'Unknown modules: {sorted(unknown)}')
        modules = [m for m in data['modules'] if not args.module or m['id'] in args.module]
        offline = {suite['id'] for module in modules for suite in module['offline_suites']}
        if args.suite:
            if args.command != 'test':
                raise ValueError('--suite applies to the test command')
            unknown = set(args.suite) - offline
            if unknown:
                raise ValueError(f'Suites are not offline suites in the selected modules: {sorted(unknown)}')
        if args.command == 'test':
            if not args.out:
                raise ValueError('test requires --out NEW_DIRECTORY')
            return run_suites(data, repo, modules, args.out.resolve(), set(args.suite))
        result = inventory(data, repo)
        result['modules'] = [m for m in result['modules'] if m['id'] in {v['id'] for v in modules}]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == 'list':
            return 0
        missing = any(m['missing_paths'] for m in result['modules']
                      if m['availability'] != 'workspace' or args.require_workspace or m['id'] in args.module)
        return int(bool(missing or any(result[key] for key in (
            'unowned_files', 'unregistered_python_tests', 'unregistered_canonical_tests',
            'duplicate_offline_tests', 'missing_compatibility_targets', 'missing_offline_suites',
        ))))
    except (ValueError, OSError, KeyError) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
