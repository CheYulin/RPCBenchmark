#!/usr/bin/env python3
"""Inventory every tracked/unignored source; ownership is not migration acceptance."""
import argparse
import collections
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from rpcbench.suites.registry import load, owner

ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = {'.py', '.cpp', '.cc', '.c', '.h', '.hpp', '.sh', '.js', '.css', '.inc', '.proto', '.cmake', '.bazel', '.bzl', '.patch'}


def inventory(repo):
    catalog = load(repo / 'experiments/modules.json')
    names = subprocess.check_output(['git', '-C', str(repo), 'ls-files', '-z', '--cached', '--others', '--exclude-standard']).decode().split('\0')
    rows = []
    for name in sorted(set(names) - {''}):
        path = repo / name
        if not path.is_file() or not (path.suffix in SUFFIXES or path.name == 'CMakeLists.txt'):
            continue
        domain = owner(catalog, name)
        if name.startswith('src/'):
            module = '/'.join(path.relative_to(repo).parts[:2]); disposition = 'canonical-review-required'
        elif name.startswith('tests/'):
            module = 'tests'; disposition = 'test-purpose-and-registration-review-required'
        elif name.startswith('repro/'):
            module = domain or 'UNOWNED'; disposition = 'migrate-or-document-frozen-identity'
        elif name.startswith(('python/', 'tools/')):
            module = name.split('/')[0]; disposition = 'orchestration-review-required'
        else:
            module = 'build-or-entry'; disposition = 'review-required'
        rows.append({'path': name, 'module': module, 'disposition': disposition,
                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    return {'generated_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'head': subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD']).decode().strip(),
            'scope': 'All tracked and unignored source/build/patch files; includes uncommitted work. Every entry requires review, not a claim of completion.',
            'counts': dict(sorted(collections.Counter(r['module'] for r in rows).items())), 'files': rows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = inventory(ROOT)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'total': len(result['files']), 'counts': result['counts']}, ensure_ascii=False))
