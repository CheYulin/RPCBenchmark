import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from check_modules import main, run_suites
from module_checks.registry import load, inventory, owner


class ModuleCatalogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.data = {'schema_version': 1, 'index_files': [], 'manual_python_tests': [], 'modules': []}

    def module(self, name, source='import unittest\nclass Test(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n'):
        folder = self.repo / 'supplemental' / name
        folder.mkdir(parents=True)
        (folder / 'test_contract.py').write_text(source)
        module = {'id': name, 'title': name, 'availability': 'main', 'paths': [f'supplemental/{name}'],
                  'docs': [], 'profiles': [], 'depends_on': [], 'offline_suites': [
                      {'id': name, 'path': f'supplemental/{name}', 'pattern': 'test_*.py',
                       'pythonpath': [], 'requires': [], 'timeout_seconds': 5}]}
        self.data['modules'].append(module)
        return module

    def execute(self):
        out = self.repo / 'output'
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_suites(self.data, self.repo, self.data['modules'], out)
        return code, json.loads((out / 'summary.json').read_text())

    def test_nested_ownership_and_coverage(self):
        parent = self.module('parent')
        nested = self.module('parent/nested')
        self.assertEqual(owner(self.data, 'supplemental/parent/nested/impl.py'), nested['id'])
        self.assertEqual(owner(self.data, 'supplemental/parent/impl.py'), parent['id'])
        (self.repo / 'supplemental/unknown.cpp').write_text('')
        self.assertEqual(inventory(self.data, self.repo)['unowned_files'], ['supplemental/unknown.cpp'])
        parent['offline_suites'] = []
        self.assertEqual(inventory(self.data, self.repo)['unregistered_python_tests'], ['supplemental/parent/test_contract.py'])

    def test_invalid_graph_and_paths(self):
        module = self.module('one')
        path = self.repo / 'manifest.json'
        for changes in [{'depends_on': ['one']}, {'depends_on': ['absent']}, {'paths': ['../outside']}]:
            bad = copy.deepcopy(self.data)
            bad['modules'][0].update(changes)
            path.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                load(path)
        self.data['modules'].append(copy.deepcopy(module))
        path.write_text(json.dumps(self.data))
        with self.assertRaises(ValueError):
            load(path)

    def test_process_isolation_for_same_module_names(self):
        for name, value in [('first', 1), ('second', 2)]:
            self.module(name, f'import unittest, helper\nclass T(unittest.TestCase):\n def test_value(self): self.assertEqual(helper.VALUE, {value})\n')
            (self.repo / 'supplemental' / name / 'helper.py').write_text(f'VALUE = {value}\n')
        code, result = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual(result['tests'], 2)
        self.assertEqual(result['manual_validation'], 'not_run')
        with self.assertRaises(FileExistsError):
            self.execute()

    def test_skip_is_incomplete(self):
        self.module('skip', 'import unittest\nclass T(unittest.TestCase):\n @unittest.skip("missing real SDK")\n def test_real(self): pass\n')
        code, result = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['suites'][0]['skipped'][0]['reason'], 'missing real SDK')

    def test_empty_and_missing_suites_do_not_pass(self):
        m = self.module('empty', '')
        self.module('missing')['offline_suites'][0]['pattern'] = 'absent.py'
        code, result = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual([r['status'] for r in result['suites']], ['incomplete', 'unavailable'])
        self.assertEqual(result['tests'], 0)

    def test_assertion_failure_is_failure(self):
        self.module('bad', 'import unittest\nclass T(unittest.TestCase):\n def test_bad(self): self.fail("regression")\n')
        code, result = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['suites'][0]['failures'], 1)

    def test_modular_source_changes_invalidate_report(self):
        source = self.repo / 'src' / 'validation'
        source.mkdir(parents=True)
        (source / 'contract.py').write_text('VERSION = 1\n')
        nested = self.repo / 'tests' / 'unit'
        nested.mkdir(parents=True)
        (nested / 'contract_test.py').write_text('# source identity\n')
        self.module('mutation', "import unittest\nfrom pathlib import Path\nclass T(unittest.TestCase):\n def test_mutation(self):\n  p=Path('../../src/validation/contract.py'); p.write_text('VERSION = 2')\n  Path('../../src/validation/added.py').write_text('new')\n")
        code, result = self.execute()
        self.assertEqual(code, 1)
        self.assertIn('tests/unit/contract_test.py', result['source_sha256'])
        self.assertEqual(result['changed_sources'], ['src/validation/added.py', 'src/validation/contract.py'])

    def test_timeout_is_failure(self):
        m = self.module('slow', 'import unittest,time\nclass T(unittest.TestCase):\n def test_slow(self): time.sleep(10)\n')
        m['offline_suites'][0]['timeout_seconds'] = 1
        code, result = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(result['suites'][0]['status'], 'timeout')
        self.assertEqual(result['status'], 'failed')

    def test_select_suite_preserves_purpose_and_marks_external_unrun(self):
        first = self.module('first')
        self.module('second', 'raise RuntimeError("unselected suite must never run")\n')
        first['offline_suites'][0]['purpose'] = 'Exercise explicit selection and report metadata.'
        first['external_suites'] = [{
            'id': 'real-st', 'level': 'ST', 'command': 'prepared_binary check',
            'sources': ['supplemental/first/test_contract.py'], 'purpose': 'Real binary behavior.',
            'prerequisites': 'Linux binary', 'expected_exit': 0,
            'negative_cases': [{'case': 'stalled peer', 'expected_exit': 2}],
        }]
        manifest = self.repo / 'catalog.json'
        manifest.write_text(json.dumps(self.data))
        common = ['test', '--repo', str(self.repo), '--manifest', str(manifest)]
        with contextlib.redirect_stdout(io.StringIO()):
            code = main([*common, '--suite', 'first', '--out', str(self.repo / 'result')])
        summary = json.loads((self.repo / 'result/summary.json').read_text())
        self.assertEqual(code, 0)
        self.assertEqual(summary['selection']['suites'], ['first'])
        self.assertEqual(len(summary['suites']), 1)
        self.assertEqual(summary['suites'][0]['purpose'], first['offline_suites'][0]['purpose'])
        self.assertEqual(summary['suites'][0]['exit_code'], 0)
        self.assertEqual(summary['external_suites'][0]['status'], 'not_run')
        self.assertEqual(summary['external_suites'][0]['negative_cases'][0]['expected_exit'], 2)
        with contextlib.redirect_stderr(io.StringIO()):
            code = main([*common, '--suite', 'real-st', '--out', str(self.repo / 'unselected')])
        self.assertEqual(code, 1)
        self.assertFalse((self.repo / 'unselected').exists())

    def test_compatibility_alias_must_not_be_discovered(self):
        module = self.module('single')
        alias = self.repo / 'supplemental/single/test_old.py'
        alias.write_text('# legacy alias\n')
        self.data['compatibility_tests'] = {
            alias.relative_to(self.repo).as_posix(): 'supplemental/single/test_contract.py',
        }
        result = inventory(self.data, self.repo)
        self.assertEqual(result['duplicate_offline_tests'],
                         [{'path': alias.relative_to(self.repo).as_posix(), 'suites': ['single']}])
        module['offline_suites'][0]['pattern'] = 'test_contract.py'
        self.assertFalse(inventory(self.data, self.repo)['duplicate_offline_tests'])

    def test_expected_failure_is_explicit(self):
        module = self.module('expected', 'import unittest\nclass T(unittest.TestCase):\n'
                             ' @unittest.expectedFailure\n def test_negative(self): self.fail("semantic red")\n')
        code, result = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(result['suites'][0]['exit_code'], 0)
        self.assertEqual(result['suites'][0]['expected_failures'], 1)
        module['offline_suites'][0]['expected_failures'] = 1
        out = self.repo / 'declared'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_suites(self.data, self.repo, [module], out), 0)
        self.assertEqual(json.loads((out / 'summary.json').read_text())['status'], 'passed')


if __name__ == '__main__':
    unittest.main()
