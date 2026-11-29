"""Build and verify the checkout from one auditable entry point."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import uuid

from rpcbench.build.entry import args_parser as build_args_parser

ROOT = Path(__file__).resolve().parents[2]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def source_identity():
    info = {}
    for field, git_args in {
        "commit": ["rev-parse", "HEAD"],
        "branch": ["rev-parse", "--abbrev-ref", "HEAD"],
        "worktree": ["status", "--porcelain"],
    }.items():
        command = subprocess.run(["git", *git_args], cwd=ROOT, capture_output=True, text=True)
        info[field] = command.stdout.strip() if command.returncode == 0 else None
    return info


def benchmark_config(profile, config_path, build_dir, receipt=None):
    """Bind the selected config to the programs built by this verification."""
    # Load through the public parser so YAML, JSON, v1 and v2 use the same validation.
    from rpcbench.benchmark.config import load

    if config_path:
        config = load(config_path)
    else:
        config = load(ROOT / "experiments/native-rpc-leaderboard.json")
        config["name"] = f"verify-{profile}"
        if profile != "native":
            ipc = load(ROOT / "experiments/ipc-leaderboard.json")
            config["experiments"].extend(ipc["experiments"])
        if profile == "smoke":
            for job in config["experiments"]:
                params = job["parameters"]
                params.update(seconds=1, repeats=1)
                if job["runner"] == "rpc-matrix":
                    params.update(cases=["64B-c32"])
                else:
                    params.update(payloads=[64], concurrencies=[32])
    if not config_path and receipt and receipt.get("environment_preset"):
        config["host"] = receipt["environment_preset"]["host"]
    for job in config["experiments"]:
        if job["runner"] == "native-pipeline":
            job["binary"] = str(build_dir / Path(job["binary"]).name)
        else:
            job["binary_dir"] = str(build_dir)
    if receipt and config["schema_version"] == 2:
        bind_build_attestation(config, receipt)
    return config


def bind_build_attestation(config, receipt):
    from rpcbench.benchmark.engine import plan

    accepted = {job["id"]: job for job in config["experiments"]}
    expected = plan(config, ROOT, ROOT / "results", sys.executable)
    dependencies = {entry["path"]: entry["sha256"] for entry in receipt["dependency_files"]}
    if receipt.get("compile_commands"):
        dependencies["compile_commands.json"] = receipt["compile_commands"]["sha256"]
    values = receipt["configured_values"]
    flags = shlex.split(" ".join(values.get(name, "") for name in (
        "CMAKE_CXX_FLAGS", "CMAKE_CXX_FLAGS_" + values["CMAKE_BUILD_TYPE"].upper(),
    )))
    revision = receipt.get("source_revision") or "unavailable"
    for job in expected["jobs"]:
        builds = accepted[job["id"]].setdefault("builds", {})
        for output in job["files"][1:]:
            name = Path(output).name
            if name in receipt["binaries"]:
                builds.setdefault(name, {
                    "binary_sha256": receipt["binaries"][name]["sha256"],
                    "revision": revision,
                    "dependencies": dependencies,
                    "compiler": receipt["compiler"],
                    "flags": flags,
                })


class Verification:
    def __init__(self, out, profile, build_dir):
        self.out = out
        self.manifest_path = out / "verification.json"
        self.started = time.monotonic()
        self.environment = os.environ.copy()
        self.manifest = {
            "schema_version": 2,
            "run_id": out.name,
            "profile": profile,
            "status": "running",
            "source": source_identity(),
            "build_directory": str(build_dir),
            "started_utc": utc_now(),
            "steps": [],
        }
        self.flush()

    def flush(self):
        write_json(self.manifest_path, self.manifest)

    def archive_build_receipt(self, build_dir):
        receipt_path = build_dir / "build-receipt.json"
        if not receipt_path.is_file():
            raise RuntimeError(f"Missing build receipt: {receipt_path}")
        receipt_data = receipt_path.read_bytes()
        (self.out / receipt_path.name).write_bytes(receipt_data)
        self.manifest["build_receipt"] = {
            "path": receipt_path.name,
            "sha256": hashlib.sha256(receipt_data).hexdigest(),
        }
        receipt = json.loads(receipt_data)
        if not isinstance(receipt, dict) or receipt["status"] != "passed":
            raise RuntimeError("Build receipt not marked passed")
        return receipt

    def step(self, name, purpose, argv):
        log = self.out / f"{name}.log"
        record = {
            "id": name,
            "purpose": purpose,
            "argv": [str(value) for value in argv],
            "log": log.name,
            "status": "running",
            "started_utc": utc_now(),
        }
        self.manifest["steps"].append(record)
        self.flush()
        print(f"[{name}] {purpose} · {log}", flush=True)
        print(shlex.join(record["argv"]), flush=True)
        started = time.monotonic()
        try:
            with log.open("xb") as target:
                result = subprocess.run(record["argv"], cwd=ROOT, stdout=target, stderr=subprocess.STDOUT, env=self.environment)
                record["exit_code"] = result.returncode
        except OSError as error:
            record["error"] = str(error)
            record["exit_code"] = None
        except KeyboardInterrupt:
            record.update(status="interrupted", exit_code=130)
            raise
        finally:
            record.update(finished_utc=utc_now(), elapsed_s=time.monotonic() - started)
            if record["status"] == "running":
                record["status"] = "passed" if record.get("exit_code") == 0 else "failed"
            self.flush()
        if record["status"] != "passed":
            print(f"[{name}] failed; see {log}", file=sys.stderr)
            return False
        return True

    def finish(self, status, error=None):
        self.manifest.update(status=status, finished_utc=utc_now(), elapsed_s=time.monotonic() - self.started)
        if error is not None:
            self.manifest["error"] = str(error)
        self.flush()
        print(f"{status.upper()} {self.manifest_path}", flush=True)


def verify(args, build_args):
    run_id = "verify-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    output_dir = (args.out or ROOT / "results" / run_id).resolve()
    build_dir = (args.build_dir or output_dir / "build").resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    run = Verification(output_dir, args.profile, build_dir)
    build_first = run.environment.get("RPCBENCH_VERIFY_BUILD_FIRST") == "1"
    core = args.profile == "core"
    build_profile = "full" if args.profile == "smoke" else args.profile
    python_executable = sys.executable
    module_checker = ROOT / "tools/check_modules.py"
    ctest_command = ["ctest", "--test-dir", build_dir, "--output-on-failure", "--no-tests=error"]
    if args.test_jobs is not None:
        ctest_command += ["--parallel", str(args.test_jobs)]
    try:
        catalog = run.step("catalog", "Check source layout and registered suite paths",
                           [python_executable, "-B", module_checker, "check", "--require-workspace"])
        if not catalog:
            run.finish("failed", "Module catalog validation failed.")
            return 1
        if args.preset:
            build_args = ["--preset", args.preset, *build_args]
        built = run.step("build", "Configure and compile the selected native targets",
                         [ROOT / "build.sh", "--profile", build_profile, "--build-dir", build_dir,
                          "--python", python_executable, *build_args])
        offline_step = ("ut-python", "Run isolated Python contracts and expected failure controls",
                        [python_executable, "-B", module_checker, "test", "--out", output_dir / "ut-python"])
        if not build_first:
            offline = run.step(*offline_step)
        if not built:
            run.finish("failed", "Native build failed. Native tests and benchmarks require a successful build.")
            return 1

        build_receipt = run.archive_build_receipt(build_dir)
        runtime_environment = build_receipt["runtime_environment"]
        if build_first:
            if (build_receipt.get("schema_version") != 1 or build_receipt.get("profile") != build_profile
                    or build_receipt.get("source_revision") != run.manifest["source"]["commit"]):
                raise RuntimeError("Build receipt does not match the requested build and source revision")
            if not isinstance(runtime_environment, dict) or any(
                    not isinstance(value, str) for value in runtime_environment.values()):
                raise RuntimeError("Build receipt contains an invalid runtime environment")
            offline = run.step(*offline_step)
        run.environment.update(runtime_environment)
        native_ut = run.step("ut-cpp", "Check native contracts, histograms and negative controls",
                             [*ctest_command, "-L", "^UT$", "--output-junit", output_dir / "ut-cpp.xml"])
        native_st = core or run.step("st", "Exercise real RPC/IPC endpoints and lifecycle under CTest",
                                     [*ctest_command, "-L", "^ST$", "--output-junit", output_dir / "st.xml"])
        if not (catalog and offline and native_ut and native_st):
            run.finish("failed", "A required test stage failed. Benchmark acceptance requires passing tests.")
            return 1
        if not core:
            config_path = output_dir / "benchmark-config.json"
            write_json(config_path, benchmark_config(args.profile, args.benchmark_config, build_dir, build_receipt))
            benchmark_dir = output_dir / "benchmark"
            if not run.step("benchmark", "Run the declared matrix and validate per-case results",
                            [python_executable, "-B", ROOT / "bench.py", "run", config_path, "--out", benchmark_dir]):
                run.finish("failed", "Benchmark runner failed.")
                return 1
            result = json.loads((benchmark_dir / "manifest.json").read_text())
            if result.get("status") != "complete":
                raise RuntimeError("Benchmark manifest has no complete result")
            run.manifest["benchmark"] = {
                "manifest": "benchmark/manifest.json",
                "report": "benchmark/index.html",
                "run_id": result["run_id"],
            }
        else:
            run.manifest["scope"] = "Core build and unit contracts"
        run.finish("passed")
        return 0
    except KeyboardInterrupt:
        run.finish("interrupted")
        return 130
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        run.finish("failed", error)
        print(error, file=sys.stderr)
        return 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    build_args = []
    if "--" in argv:
        split = argv.index("--")
        build_args = argv[split + 1:]
        argv = argv[:split]
    parser = argparse.ArgumentParser(
        description=__doc__,
        prog="verify.sh",
        allow_abbrev=False,
        epilog="Pass build options after --, for example: -- -j 8 --ylt-archive /path/to/ylt.tar.gz",
    )
    parser.add_argument("--profile", choices=("full", "smoke", "native", "core"), default="full")
    parser.add_argument("--preset", choices=("tiantiyun",), help="Use pinned host and dependency paths")
    parser.add_argument("--out", type=Path, help="New evidence directory")
    parser.add_argument("-B", "--build-dir", type=Path, help="Build directory; defaults to an independent directory in the run")
    parser.add_argument("-u", "--test-jobs", type=int, help="CTest jobs for native UT and ST")
    parser.add_argument("--benchmark-config", type=Path, help="Existing YAML/JSON experiment configuration")
    args = parser.parse_args(argv)
    if args.profile == "core" and args.benchmark_config:
        parser.error("--benchmark-config requires full, smoke or native")
    if args.test_jobs is not None and args.test_jobs < 1:
        parser.error("--test-jobs must be positive")
    build_args_parser(forwarded=True).parse_args(build_args)
    try:
        return verify(args, build_args)
    except OSError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
