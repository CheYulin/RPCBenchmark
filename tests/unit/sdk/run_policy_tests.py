#!/usr/bin/env python3
"""Run SDK arrival/admission contracts with fake clocks and isolated staging."""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
UNIT = ROOT / "tests/unit/sdk"
PACED = ROOT / "supplemental/ds-latency30"
FIXED = ROOT / "supplemental/fixed-owner-sdk-rpc"


def run(out, label, argv, timeout):
    result = subprocess.run(argv, text=True, capture_output=True, timeout=timeout)
    (out / (label + ".stdout")).write_text(result.stdout)
    (out / (label + ".stderr")).write_text(result.stderr)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--compiler", default="c++")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    compiler = shlex.split(args.compiler)
    receipt = {"scope": "C++ UT with fake clock and no SDK processes", "passed": False, "groups": []}

    def command(label, argv, expected, timeout=60, check_output=None):
        row = {"label": label, "argv": list(map(str, argv)), "expected_exit": expected}
        receipt["groups"].append(row)
        try:
            result = run(out, label, row["argv"], timeout)
            row["exit"] = result.returncode
            if result.returncode != expected or (check_output and not check_output(result.stdout)):
                raise RuntimeError(f"{label}: unexpected result; inspect {out}")
        except subprocess.TimeoutExpired:
            row["timeout"] = True
            raise

    def compile_run(label, source, includes, expected=0, counts=None, marker=None):
        binary = out / label
        flags = ["-std=c++20", "-O2", "-pthread", "-Wall", "-Wextra", "-Werror"]
        includes = [arg for path in includes for arg in ("-I", path)]
        command(label + "-build", [*compiler, *flags, *includes, source, "-o", binary], 0)
        receipt["groups"][-1]["binary_sha256"] = hashlib.sha256(binary.read_bytes()).hexdigest()

        def check(stdout):
            if marker and marker not in stdout:
                return False
            if counts is None:
                return True
            lines = stdout.splitlines()
            return (sum(line.startswith("PASS ") for line in lines),
                    sum(line.startswith("FAIL ") for line in lines)) == counts

        command(label, [binary], expected, timeout=8, check_output=check)

    try:
        command("compiler", [*compiler, "--version"], 0)
        for label, script in (("pacing", "run_fake_clock_tests.py"), ("priming", "run_priming_tests.py")):
            import os
            previous = os.environ.get("CXX")
            os.environ["CXX"] = args.compiler
            try:
                command(label, [sys.executable, PACED / script, "--out", out / label], 0)
            finally:
                if previous is None:
                    os.environ.pop("CXX", None)
                else:
                    os.environ["CXX"] = previous
        compile_run("finite-plan", UNIT / "finite/plan_test.cpp", [ROOT / "src/workload/sdk"],
                    marker="CLOSED_LOOP_PLAN_TESTS_PASS")
        compile_run("bounded32", UNIT / "fixed/bounded_admission_test.cpp",
                    [ROOT / "src/execution/admission"], counts=(8, 0))
        for label, builder, test, red_counts in (
            ("owner8", FIXED / "owner8/build_owner8.py", "owner8_profile_test.cpp", (3, 5)),
            ("queued8", FIXED / "owner8/queued/build_queued.py", "owner8_queued_admission_test.cpp", (5, 3)),
        ):
            staged = out / (label + "-sources")
            command(label + "-stage", [sys.executable, builder, "--stage-only", "--output", staged], 0)
            compile_run(label + "-green", staged / test, [staged], counts=(8, 0))
            compile_run(label + "-red", staged / "red-semantic-v1" / test, [staged], expected=1, counts=red_counts)
        receipt["passed"] = True
    finally:
        (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
