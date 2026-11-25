#!/usr/bin/env python3
"""Build the Linux public-API driver against an explicitly selected SDK."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT / "python"))
from rpcbench.build.source_bundle import SourceBundle, file_sha256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk-include", required=True, type=Path)
    parser.add_argument("--sdk-lib", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    sdk_include = args.sdk_include.resolve()
    sdk_header = sdk_include / "datasystem/kv_client.h"
    library = args.sdk_lib.resolve()
    if not sdk_header.is_file() or not library.is_file():
        parser.error("SDK headers and library must exist")
    workload = SRC / "workload/sdk"
    capture = SRC / "capture"
    bundle = SourceBundle.read({
        "pacer.h": workload / "pacer.h",
        "priming_gate.h": workload / "priming_gate.h",
        "paced_sdk.cpp": workload / "paced_sdk.cpp",
        "capture_helper.h": capture / "client/capture_helper.h",
        "capture_helper.cpp": capture / "client/capture_helper.cpp",
        "capture_abi.h": capture / "abi/capture_abi.h",
    })
    sdk_digest = file_sha256(library)
    header_digest = file_sha256(sdk_header)
    args.out.mkdir(parents=True, exist_ok=False)
    staged = args.out.resolve() / "sources"
    staged.mkdir()
    bundle.stage(staged)
    binary = args.out.resolve() / "paced_sdk"
    compiler = shlex.split(os.environ.get("CXX", "g++"))
    version = subprocess.check_output(compiler + ["--version"], text=True)
    command = compiler + [
        "-std=c++17", "-O2", "-pthread", "-Wall", "-Wextra", "-Werror", "-fPIE", "-pie", "-fno-plt",
        "-I", str(sdk_include), str(staged / "paced_sdk.cpp"), str(staged / "capture_helper.cpp"),
        str(library), "-Wl,-rpath-link," + str(library.parent),
        "-Wl,-rpath," + str(library.parent), "-ldl", "-o", str(binary),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    (args.out / "compile.stdout").write_text(result.stdout)
    (args.out / "compile.stderr").write_text(result.stderr)
    receipt = {
        "schema": 1, "command": command, "compiler_version": version, "compile_exit": result.returncode,
        "source_sha256": {**bundle.hashes(), "build_sdk_driver.py": file_sha256(Path(__file__))},
        "source_bundle_sha256": file_sha256(ROOT / "python/rpcbench/build/source_bundle.py"),
        "sdk_sha256": sdk_digest, "sdk_public_header_sha256": {"datasystem/kv_client.h": header_digest},
        "functional_or_performance_run": False,
    }
    exit_code = result.returncode
    if exit_code == 0:
        try:
            bundle.verify(staged)
            if file_sha256(library) != sdk_digest or file_sha256(sdk_header) != header_digest:
                raise ValueError("SDK inputs changed while building")
            receipt["binary_sha256"] = file_sha256(binary)
        except (OSError, ValueError) as error:
            receipt["validation_error"] = str(error)
            exit_code = 1
    (args.out / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
