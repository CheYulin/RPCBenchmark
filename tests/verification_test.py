"""Guard the selectors and failure evidence of the root verification entry."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from rpcbench.benchmark.engine import plan
from rpcbench.verification import ROOT, Verification, benchmark_config


class VerificationTest(unittest.TestCase):
    def test_standard_matrix_uses_this_build(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for profile, count in (("full", 108), ("native", 36), ("smoke", 6)):
                with self.subTest(profile=profile):
                    config = benchmark_config(profile, None, root / "built")
                    expanded = plan(config, ROOT, root / "results", sys.executable)
                    self.assertEqual(sum(job["expected_cases"] for job in expanded["jobs"]), count)
                    binaries = [Path(path) for job in expanded["jobs"] for path in job["files"] if not path.endswith(".py")]
                    self.assertTrue(binaries)
                    self.assertTrue(all(binary.parent == root / "built" for binary in binaries))

    def test_child_failure_is_retained(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            verify = Verification(out, "core", out / "build")
            self.assertFalse(verify.step("bad", "retain the failing child",
                                         [sys.executable, "-c", "print('failed check'); raise SystemExit(19)"]))
            verify.finish("failed")
            receipt = json.loads((out / "verification.json").read_text())
            self.assertEqual(receipt["status"], "failed")
            self.assertEqual(receipt["steps"][0]["exit_code"], 19)
            self.assertEqual((out / "bad.log").read_text(), "failed check\n")


if __name__ == "__main__":
    unittest.main()
