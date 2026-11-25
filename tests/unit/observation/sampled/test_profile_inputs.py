"""Input, capability, and partial attach rejection for the sampled collector."""

import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rpcbench.observe.exact_profile import ExactProfile

MODULE = 'rpcbench.observe.exact_profile'


class Inputs(unittest.TestCase):
    def test_bad_digest_and_arch_fail_before_optional_BCC_import(self):
        with patch(MODULE + '.platform.machine', return_value='x86_64'):
            for digest in [None, '', 'x' * 64, 'a' * 63]:
                with self.subTest(digest=digest), self.assertRaises(ValueError):
                    ExactProfile('/unused', '/unused', '/unused', digest)
        with patch(MODULE + '.platform.machine', return_value='aarch64'):
            with self.assertRaisesRegex(RuntimeError, 'x86_64'):
                ExactProfile('/unused', '/unused', '/unused', '0' * 64)

    def test_changed_binary_fails_before_output_or_BCC(self):
        with tempfile.TemporaryDirectory() as directory:
            driver = Path(directory) / 'driver'
            driver.write_bytes(b'fixture')
            output = Path(directory) / 'out'
            with patch(MODULE + '.platform.machine', return_value='x86_64'):
                with self.assertRaisesRegex(RuntimeError, 'driver bytes'):
                    ExactProfile(output, '/unused', driver, '0' * 64)
            self.assertFalse(output.exists())

    def test_missing_raw_tracepoint_support_rejected_before_load(self):
        with tempfile.TemporaryDirectory() as directory:
            driver = Path(directory) / 'driver'
            driver.write_bytes(b'fixture')
            digest = hashlib.sha256(driver.read_bytes()).hexdigest()
            output = Path(directory) / 'output'
            bcc = SimpleNamespace(BPF=SimpleNamespace(support_raw_tracepoint=lambda: False))
            with patch.dict(sys.modules, {'bcc': bcc}), patch(MODULE + '.platform.machine', return_value='x86_64'):
                with self.assertRaisesRegex(RuntimeError, 'raw tracepoint attach and detach'):
                    ExactProfile(output, None, driver, digest)
            self.assertFalse(output.exists())

    def test_partially_attached_uprobe_remains_owned_for_cleanup(self):
        class Allowed:
            def __setitem__(self, key, value):
                pass

        class Bpf:
            def __init__(self):
                self.uprobe_fds = {}

            def __getitem__(self, name):
                return Allowed()

            def attach_uprobe(self, **kwargs):
                self.uprobe_fds['partial-owned-event'] = 42
                raise OSError('simulated partial attach')

        profile = ExactProfile.__new__(ExactProfile)
        profile.bound = False
        profile.driver = Path('driver')
        profile.b = Bpf()
        profile.uprobes = []
        with patch(MODULE + '.task', return_value={'affinity': '3,5,7,9,11,13,15'}):
            with self.assertRaisesRegex(OSError, 'partial attach'):
                profile.bind(100, list(range(100, 132)), 50)
        self.assertEqual(profile.uprobes, ['partial-owned-event'])


if __name__ == '__main__':
    unittest.main()
