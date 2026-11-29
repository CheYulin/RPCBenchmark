import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from rpcbench.runners.shared_layout import run_process, validate_build_receipt


class SharedLayoutRunnerTest(unittest.TestCase):
    def test_build_receipt_matches_clean_checkout_and_binary(self):
        receipt = {
            "status": "passed",
            "source_revision": "a" * 40,
            "source_status": "",
            "binaries": {"rpc_shared_layout": {"sha256": "b" * 64}},
        }
        data = json.dumps(receipt)
        self.assertEqual(validate_build_receipt(data, "a" * 40, "", "b" * 64), "a" * 40)
        for revision, status, digest in (
            ("c" * 40, "", "b" * 64),
            ("a" * 40, "", "d" * 64),
            ("a" * 40, " M source.cpp", "b" * 64),
        ):
            with self.subTest(revision=revision, status=status, digest=digest):
                with self.assertRaises(ValueError):
                    validate_build_receipt(data, revision, status, digest)

    def test_timeout_cleans_up_worker_in_the_same_process_group(self):
        with tempfile.TemporaryDirectory() as directory:
            worker_started = Path(directory) / "started"
            worker_completed = Path(directory) / "completed"
            program = """
import os
import sys
import time
from pathlib import Path

if os.fork() == 0:
    started, completed = map(Path, sys.argv[1:])
    started.touch()
    time.sleep(2)
    completed.touch()
    os._exit(0)
os.wait()
"""
            command = [sys.executable, "-c", program, str(worker_started), str(worker_completed)]
            with self.assertRaises(subprocess.TimeoutExpired):
                run_process(command, subprocess.DEVNULL, subprocess.DEVNULL, timeout=1)
            self.assertTrue(worker_started.exists())
            time.sleep(1.25)
            self.assertFalse(worker_completed.exists())
