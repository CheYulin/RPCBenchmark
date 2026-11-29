"""Guard the selectors and failure evidence of the root verification entry."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from rpcbench import verification
from rpcbench.benchmark.engine import plan
from rpcbench.build.entry import args_parser, attest, configure_argv
from rpcbench.verification import ROOT, Verification, benchmark_config


class BuildOptionsTest(unittest.TestCase):
    def test_datasystem_aliases_select_build_settings(self):
        parser = args_parser()
        default_command = configure_argv(parser, parser.parse_args([]), Path("output"), {})
        self.assertIn("-DCMAKE_BUILD_TYPE=Release", default_command)
        for flag, build_type in (("-r", "Release"), ("-d", "Debug")):
            with self.subTest(flag=flag):
                args = parser.parse_args(["-B", "output", "-j2", flag])
                self.assertEqual(args.build_dir, Path("output"))
                self.assertEqual(args.jobs, 2)
                self.assertEqual(args.build_type, build_type)
        args = parser.parse_args(["--build-dir", "output", "--jobs", "2", "--build-type", "RelWithDebInfo"])
        self.assertEqual((args.build_dir, args.jobs, args.build_type), (Path("output"), 2, "RelWithDebInfo"))

    def test_conflicting_build_types_and_abbreviated_directory_are_rejected(self):
        parser = args_parser()
        for argv in (["-r", "-d"], ["-d", "--build-type", "Release"], ["--build-di", "output"]):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(argv)

    def test_receipt_retains_flags_for_selected_build_type(self):
        with tempfile.TemporaryDirectory() as folder:
            build_dir = Path(folder)
            (build_dir / "CMakeCache.txt").write_text(
                "CMAKE_BUILD_TYPE:STRING=Debug\n"
                "CMAKE_CXX_FLAGS_RELEASE:STRING=-O3 -DNDEBUG\n"
                "CMAKE_CXX_FLAGS_DEBUG:STRING=-g -Og\n"
            )
            receipt = {}
            attest(build_dir, receipt)
            self.assertEqual(receipt["configured_values"]["CMAKE_CXX_FLAGS_DEBUG"], "-g -Og")
            self.assertEqual(receipt["configured_values"]["CMAKE_CXX_FLAGS_RELEASE"], "-O3 -DNDEBUG")


class VerificationTest(unittest.TestCase):
    def test_build_dir_and_independent_test_jobs_options(self):
        for options, jobs in (([], None), (["-u", "3"], 3), (["--test-jobs", "3"], 3)):
            with self.subTest(options=options), patch.object(verification, "verify", return_value=0) as verify:
                self.assertEqual(verification.main(["-B", "output", *options, "--", "-j2"]), 0)
                args, forwarded = verify.call_args.args
                self.assertEqual(args.build_dir, Path("output"))
                self.assertEqual(args.test_jobs, jobs)
                self.assertEqual(forwarded, ["-j2"])

    def test_invalid_job_counts_and_forwarded_build_dir_are_rejected(self):
        arguments = (["-u", "0"], ["--test-jobs", "-1"], ["--", "-B", "output"],
                     ["--", "-Boutput"], ["--", "-B=output"], ["--", "-dBoutput"],
                     ["--", "--build-di", "output"])
        for argv in arguments:
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                verification.main(argv)

    def test_test_jobs_only_configure_ctest(self):
        for jobs in (None, 3):
            with self.subTest(jobs=jobs), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                out, build_dir = root / "out", root / "build"
                build_dir.mkdir()
                (build_dir / "build-receipt.json").write_text(json.dumps({
                    "status": "passed", "runtime_environment": {},
                }))

                def run_step(name, _purpose, argv):
                    if name == "benchmark":
                        benchmark_dir = Path(argv[-1])
                        benchmark_dir.mkdir()
                        (benchmark_dir / "manifest.json").write_text(json.dumps({
                            "status": "complete", "run_id": "stub-benchmark",
                        }))
                    return True

                argv = ["--out", str(out), "-B", str(build_dir)]
                if jobs is not None:
                    argv.extend(["-u", str(jobs)])
                with patch.object(Verification, "step", side_effect=run_step) as step, \
                     patch.dict(verification.os.environ, {"RPCBENCH_VERIFY_BUILD_FIRST": "0"}), \
                     patch.object(verification, "benchmark_config", return_value={}), redirect_stdout(io.StringIO()):
                    self.assertEqual(verification.main([*argv, "--", "-j2"]), 0)
                commands = {name: command for name, _, command in (call.args for call in step.call_args_list)}
                self.assertIn("-j2", commands["build"])
                self.assertEqual({name for name, command in commands.items() if command[0] == "ctest"},
                                 {"ut-cpp", "st"})
                for name, command in commands.items():
                    if jobs is not None and name in ("ut-cpp", "st"):
                        self.assertEqual(command[command.index("--parallel") + 1], str(jobs))
                    else:
                        self.assertNotIn("--parallel", command)

    def test_build_first_archives_receipt_before_offline_tests(self):
        revision = "a" * 40
        receipt = json.dumps({"schema_version": 1, "status": "passed", "profile": "core",
                              "source_revision": revision, "runtime_environment": {}}).encode()
        for option in ("0", "1"):
            with self.subTest(option=option), tempfile.TemporaryDirectory() as folder:
                out, build_dir = Path(folder) / "out", Path(folder) / "build"
                archived = out / "build-receipt.json"

                def run_step(_run, name, _purpose, _argv):
                    if name == "build":
                        build_dir.mkdir()
                        (build_dir / archived.name).write_bytes(receipt)
                    elif name == "ut-python":
                        self.assertEqual(archived.is_file(), option == "1")
                        if option == "1":
                            self.assertEqual(archived.read_bytes(), receipt)
                    return True

                with patch.dict(verification.os.environ, {"RPCBENCH_VERIFY_BUILD_FIRST": option}), \
                     patch.object(verification, "source_identity", return_value={"commit": revision}), \
                     patch.object(Verification, "step", autospec=True, side_effect=run_step) as step, \
                     redirect_stdout(io.StringIO()):
                    self.assertEqual(verification.main(["--profile", "core", "--out", str(out),
                                                        "-B", str(build_dir)]), 0)
                self.assertEqual([call.args[1] for call in step.call_args_list],
                                 ["catalog", "reproduction", "build", "ut-python", "ut-cpp"])
                manifest = json.loads((out / "verification.json").read_text())
                self.assertEqual(manifest["build_receipt"], {
                    "path": archived.name, "sha256": hashlib.sha256(receipt).hexdigest(),
                })

    def test_build_first_skips_tests_on_preflight_build_or_receipt_failure(self):
        revision = "a" * 40
        receipt = {"schema_version": 1, "status": "passed", "profile": "full",
                   "source_revision": revision, "runtime_environment": {}}
        cases = (
            ("catalog", None, "Source layout or reproduction identities failed validation."),
            ("reproduction", None, "Source layout or reproduction identities failed validation."),
            ("build", None, "Native build failed."),
            (None, None, "Missing build receipt"),
            (None, "{", "Expecting property name"),
            (None, "[]", "Build receipt not marked passed"),
            (None, json.dumps({**receipt, "status": "failed"}), "Build receipt not marked passed"),
            (None, json.dumps({**receipt, "profile": "core"}), "requested build and source revision"),
            (None, json.dumps({**receipt, "source_revision": "b" * 40}), "requested build and source revision"),
            (None, json.dumps({**receipt, "runtime_environment": {"LD_LIBRARY_PATH": 42}}),
             "invalid runtime environment"),
        )
        for failed_step, payload, diagnostic in cases:
            with self.subTest(failed_step=failed_step, payload=payload), tempfile.TemporaryDirectory() as folder:
                out, build_dir = Path(folder) / "out", Path(folder) / "build"

                def run_step(name, _purpose, _argv):
                    if name == "build" and payload is not None:
                        build_dir.mkdir()
                        (build_dir / "build-receipt.json").write_text(payload)
                    return name != failed_step

                with patch.dict(verification.os.environ, {"RPCBENCH_VERIFY_BUILD_FIRST": "1"}), \
                     patch.object(verification, "source_identity", return_value={"commit": revision}), \
                     patch.object(Verification, "step", side_effect=run_step) as step, \
                     redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(verification.main(["--profile", "smoke", "--out", str(out),
                                                        "-B", str(build_dir)]), 1)
                expected = ["catalog", "reproduction"]
                if failed_step not in expected:
                    expected.append("build")
                self.assertEqual([call.args[0] for call in step.call_args_list], expected)
                manifest = json.loads((out / "verification.json").read_text())
                self.assertEqual(manifest["status"], "failed")
                self.assertIn(diagnostic, manifest["error"])

    def test_default_mode_keeps_offline_diagnostics_when_build_fails(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(verification.os.environ, {"RPCBENCH_VERIFY_BUILD_FIRST": "0"}), \
             patch.object(Verification, "step", side_effect=lambda name, *_: name != "build") as step, \
             redirect_stdout(io.StringIO()):
            out = Path(folder) / "out"
            self.assertEqual(verification.main(["--profile", "core", "--out", str(out)]), 1)
            self.assertEqual([call.args[0] for call in step.call_args_list],
                             ["catalog", "reproduction", "build", "ut-python"])
            manifest = json.loads((out / "verification.json").read_text())
            self.assertEqual(manifest["error"],
                             "Native build failed. Native tests and benchmarks require a successful build.")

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
            self.assertEqual(receipt["schema_version"], 2)
            self.assertEqual(receipt["status"], "failed")
            self.assertEqual(receipt["steps"][0]["exit_code"], 19)
            self.assertEqual((out / "bad.log").read_text(), "failed check\n")


if __name__ == "__main__":
    unittest.main()
