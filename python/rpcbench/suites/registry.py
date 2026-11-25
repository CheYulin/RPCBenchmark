import fnmatch
import json
from pathlib import Path, PurePosixPath
import re

from .evidence import SOURCE_ROOTS


def relative(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or '..' in path.parts or '\\' in value:
        raise ValueError(f'Expected repository-relative path: {value!r}')
    return value


def load(path):
    data = json.loads(Path(path).read_text())
    if data['schema_version'] != 1:
        raise ValueError('Unsupported module schema')
    ids, paths, suites = set(), set(), set()
    for module in data['modules']:
        if module['id'] in ids:
            raise ValueError('Duplicate module id')
        ids.add(module['id'])
        for path in module['paths']:
            relative(path)
            if path in paths:
                raise ValueError(f'Ambiguous owner: {path}')
            paths.add(path)
        for path in module['docs']:
            relative(path)
        for suite in module['offline_suites']:
            if (not isinstance(suite['id'], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', suite['id'])
                    or suite['id'] in suites):
                raise ValueError(f"Invalid or duplicate suite id: {suite['id']}")
            suites.add(suite['id'])
            for path in [suite['path'], *suite['pythonpath']]:
                relative(path)
            if '/' in suite['pattern'] or '\\' in suite['pattern']:
                raise ValueError('Suite patterns must select immediate files')
            if type(suite['timeout_seconds']) is not int or not 1 <= suite['timeout_seconds'] <= 600:
                raise ValueError('Suite timeout outside 1..600 seconds')
            if 'purpose' in suite and not (isinstance(suite['purpose'], str) and suite['purpose'].strip()):
                raise ValueError('Suite purpose must be a nonempty string')
            if suite.get('level', 'UT') not in ('UT', 'offline-contract'):
                raise ValueError('Offline suite level must be UT or offline-contract')
            expected = suite.get('expected_failures', 0)
            if type(expected) is not int or expected < 0:
                raise ValueError('Expected unittest failures must be a nonnegative integer')
        for suite in module.get('external_suites', []):
            if (not isinstance(suite['id'], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', suite['id'])
                    or suite['id'] in suites):
                raise ValueError(f"Invalid or duplicate suite id: {suite['id']}")
            suites.add(suite['id'])
            if suite['level'] not in ('UT', 'ST', 'performance'):
                raise ValueError(f"Invalid external suite level: {suite['level']}")
            for source in suite['sources']:
                relative(source)
            for field in ('purpose', 'command', 'prerequisites'):
                if not isinstance(suite[field], str) or not suite[field].strip():
                    raise ValueError(f"Empty external suite {field}: {suite['id']}")
            for case in [suite, *suite.get('negative_cases', [])]:
                code = case['expected_exit']
                if type(code) is not int or not 0 <= code <= 255 or (case is not suite and code == 0):
                    raise ValueError(f"Invalid expected exit: {suite['id']}")
    graph = {m['id']: m['depends_on'] for m in data['modules']}
    def visit(key, stack):
        if key not in graph or key in stack:
            raise ValueError(f'Unknown or cyclic dependency: {key}')
        for dep in graph[key]:
            visit(dep, stack | {key})
    for key in graph:
        visit(key, set())
    for path in data['index_files'] + data['manual_python_tests']:
        relative(path)
    for alias, target in data.get('compatibility_tests', {}).items():
        relative(alias)
        relative(target)
        if alias == target or target in data['compatibility_tests']:
            raise ValueError(f'Compatibility test must directly reference its canonical source: {alias}')
    return data


def owner(data, path):
    candidates = [(len(prefix.split('/')), module['id'])
                  for module in data['modules'] for prefix in module['paths']
                  if path == prefix or path.startswith(prefix + '/')]
    return max(candidates)[1] if candidates else None


def inventory(data, repo):
    repo = Path(repo).resolve()
    files = sorted(p.relative_to(repo).as_posix() for root in SOURCE_ROOTS for p in (repo / root).rglob('*')
                   if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
    files += [p.name for p in sorted(repo.iterdir()) if p.is_file() and owner(data, p.name)]
    owners = {path: owner(data, path) for path in files if path not in data['index_files']}
    unregistered_tests = []
    unregistered_canonical_tests = []
    duplicate_offline_tests = []
    registrations = []
    suites = [s for m in data['modules'] for s in m['offline_suites']]
    matched_suites = set()
    external = {}
    for module in data['modules']:
        for suite in module.get('external_suites', []):
            for path in suite['sources']:
                external.setdefault(path, []).append(suite['id'])
    aliases = data.get('compatibility_tests', {})
    for path in files:
        p = PurePosixPath(path)
        if (p.suffix not in ('.py', '.c', '.cc', '.cpp', '.sh') or p.name == '__init__.py'
                or 'fixtures' in p.parts or path.startswith('tests/support/')):
            continue
        python_test = p.suffix == '.py' and (p.name.startswith('test_') or p.name.endswith('_test.py'))
        canonical_test = path.startswith(('tests/unit/', 'tests/integration/'))
        if not (python_test or canonical_test or path in aliases or path in external or path in data['manual_python_tests']):
            continue
        offline = [s['id'] for s in suites if str(p.parent) == s['path'] and fnmatch.fnmatchcase(p.name, s['pattern'])]
        if path not in aliases:
            matched_suites.update(offline)
        if path in aliases:
            registrations.append({'path': path, 'compatibility_target': aliases[path]})
        elif path in data['manual_python_tests'] or path in external or offline:
            registrations.append({'path': path, 'offline': offline, 'external': external.get(path, []),
                                  'manual': path in data['manual_python_tests']})
        elif python_test:
            unregistered_tests.append(path)
        elif canonical_test:
            unregistered_canonical_tests.append(path)
        if len(offline) > 1 or (offline and path in aliases):
            duplicate_offline_tests.append({'path': path, 'suites': offline})
    modules = []
    for module in data['modules']:
        external_suites = module.get('external_suites', [])
        declared_paths = module['paths'] + module['docs'] + [p for s in external_suites for p in s['sources']]
        missing = [p for p in declared_paths if not (repo / p).exists()]
        modules.append({'id': module['id'], 'title': module['title'], 'availability': module['availability'],
                        'missing_paths': sorted(set(missing)),
                        'owned_files': sum(v == module['id'] for v in owners.values()),
                        'offline_suites': [s['id'] for s in module['offline_suites']],
                        'offline_suite_purposes': {s['id']: s.get('purpose') for s in module['offline_suites']},
                        'external_suites': external_suites,
                        'profiles': module['profiles'], 'depends_on': module['depends_on']})
    source_layout_errors = [
        path for path in files
        if (path.startswith('src/') and PurePosixPath(path).suffix == '.py')
        or (path.startswith('python/') and PurePosixPath(path).suffix in {'.c', '.cc', '.cpp', '.cxx', '.h', '.hpp', '.proto'})
    ]
    if (repo / 'supplemental').exists():
        source_layout_errors.append('supplemental/')
    dangling = sorted(path.relative_to(repo).as_posix()
                      for folder in SOURCE_ROOTS for path in (repo / folder).rglob('*')
                      if path.is_symlink() and not path.exists())
    return {'repo': str(repo), 'modules': modules,
            'unowned_files': [p for p, v in owners.items() if v is None],
            'source_layout_errors': source_layout_errors,
            'dangling_links': dangling,
            'unregistered_python_tests': unregistered_tests,
            'unregistered_canonical_tests': unregistered_canonical_tests,
            'duplicate_offline_tests': duplicate_offline_tests,
            'missing_offline_suites': sorted(s['id'] for s in suites if s['id'] not in matched_suites),
            'test_registrations': registrations,
            'missing_compatibility_targets': sorted({target for alias, target in aliases.items()
                                                      if (repo / alias).is_file() and not (repo / target).is_file()}),
            'manual_cpp_tests': [p for p in files if p.endswith('.cpp') and 'test' in PurePosixPath(p).stem
                                 and p not in external and p not in aliases],
            'manual_python_tests': data['manual_python_tests'],
            'note': 'Missing modules and manual tests are not passing tests. Logical ownership uses longest path.'}
