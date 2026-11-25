"""Check pinned inputs, unmodified staging and source drift."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "python"))
from rpcbench.build.source_bundle import SourceBundle, file_sha256


class SourceBundleTest(unittest.TestCase):
    def test_refuses_mismatching_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.cpp"
            source.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError, "pinned source mismatch"):
                SourceBundle.read({"driver.cpp": source}, pinned={"driver.cpp": "0" * 64})

    def test_rejects_mutation_on_either_side_of_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.cpp"
            source.write_bytes(b"original")
            expected = file_sha256(source)
            bundle = SourceBundle.read({"driver.cpp": source}, pinned={"driver.cpp": expected})
            out = root / "staged"
            out.mkdir()
            bundle.stage(out)
            self.assertEqual(bundle.hashes(), {"driver.cpp": expected})
            bundle.verify(out)
            with self.assertRaisesRegex(ValueError, "staging directory must be empty"):
                bundle.stage(out)
            staged = out / "driver.cpp"
            staged.write_bytes(b"changed by compiler")
            with self.assertRaisesRegex(ValueError, "copied sources changed"):
                bundle.verify(out)
            staged.write_bytes(b"original")
            source.write_bytes(b"changed at origin")
            with self.assertRaisesRegex(ValueError, "original source changed"):
                bundle.verify(out)


if __name__ == "__main__":
    unittest.main()
