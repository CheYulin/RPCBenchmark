"""Configure and build the root CMake project, with a per-build receipt."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[3]
CORE_BINARIES = ("rpc_histogram_test", "rpc_core_contract_test")
NATIVE_BINARIES = (
    "rpc_brpc", "rpc_coro", "rpc_coro_pipeline", "rpc_coro_mixed", "rpc_coro_caller_io",
    "rpc_caller_io_drain_test", "rpc_caller_io_drain_negative", "rpc_caller_io_asio_test",
)
IPC_BINARIES = (
    "ipc-boost", "ipc-cpp", "ipc-iox", "ipc-boost-blocking", "ipc-iox-blocking",
    "ipc-boost-adaptive", "ipc-iox-adaptive", "boost-mq", "cpp-ipc-probe",
)
PROFILE_VARIABLES = (
    "RPC_LAB_BUILD_BRPC", "RPC_LAB_BUILD_CORO", "RPC_LAB_BUILD_PIPELINE_EXPERIMENT",
    "RPC_LAB_BUILD_CALLER_IO_EXPERIMENT", "RPC_LAB_BUILD_IPC", "BUILD_TESTING",
)
IPC_OPTIONS = ("boost_headers", "cpp_ipc_source", "cpp_ipc_library", "iceoryx2_prefix")
BUILD_TYPES = ("Release", "RelWithDebInfo", "Debug", "MinSizeRel")
OPTIONS = {
    "brpc_archive": "RPC_LAB_BRPC_ARCHIVE",
    "brpc_root": "RPC_LAB_BRPC_ROOT",
    "ylt_archive": "RPC_LAB_YLT_ARCHIVE",
    "boost_headers": "BOOST_HEADERS",
    "cpp_ipc_source": "CPP_IPC_SOURCE",
    "cpp_ipc_library": "CPP_IPC_LIBRARY",
    "iceoryx2_prefix": "iceoryx2-cxx_ROOT",
    "library_path": "CMAKE_LIBRARY_PATH",
    "rpath": "CMAKE_BUILD_RPATH",
    "compiler": "CMAKE_CXX_COMPILER",
    "python": "Python3_EXECUTABLE",
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as data:
        for chunk in iter(lambda: data.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def input_file(path):
    return {"path": str(path.resolve()), "sha256": sha256(path), "bytes": path.stat().st_size}


def command_stdout(argv, env=None):
    try:
        completed = subprocess.run(argv, cwd=ROOT, env=env, text=True, capture_output=True, check=False)
    except OSError:
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def args_parser(*, forwarded=False):
    parser = argparse.ArgumentParser(
        prog="verify.sh --" if forwarded else "build.sh",
        description=__doc__,
        allow_abbrev=False,
        add_help=not forwarded,
    )
    if not forwarded:
        parser.add_argument("--profile", choices=("core", "native", "full"), default="full")
        parser.add_argument("-B", "--build-dir", type=Path, help="Build directory (default: build/PROFILE)")
        parser.add_argument("--python", help="Python interpreter for CTest")
    parser.add_argument("--preset", choices=("tiantiyun",), help="Select versioned host and dependency paths")
    parser.add_argument("-j", "--jobs", type=int, default=min(8, os.cpu_count() or 1), help="Compile jobs")
    build_type = parser.add_mutually_exclusive_group()
    build_type.add_argument("--build-type", choices=BUILD_TYPES, help="Build type (default: Release)")
    build_type.add_argument("-r", dest="build_type", action="store_const", const="Release", help="Release build")
    build_type.add_argument("-d", dest="build_type", action="store_const", const="Debug", help="Debug build")
    parser.add_argument("--generator", help="Single-config CMake generator (default: CMake's platform default)")
    parser.add_argument("--brpc-archive", help="Locked bRPC 1.15.0 source archive path or URL")
    parser.add_argument("--brpc-root", help="Existing shared bRPC 1.15.0 installation")
    parser.add_argument("--ylt-archive", help="Locked yaLanTingLibs source archive path or URL")
    parser.add_argument("--boost-headers", help="Extracted Boost 1.87.0 tree")
    parser.add_argument("--cpp-ipc-source", help="Extracted pinned cpp-ipc tree")
    parser.add_argument("--cpp-ipc-library", help="Pinned cpp-ipc libipc.a")
    parser.add_argument("--iceoryx2-prefix", help="Pinned iceoryx2-cxx installation prefix")
    parser.add_argument("--prefix-path", action="append", default=[], help="CMake dependency prefix; repeatable")
    parser.add_argument("--library-path", help="CMake library search path")
    parser.add_argument("--rpath", help="CMake build-time runtime library search path")
    parser.add_argument("--compiler", help="C++ compiler executable")
    parser.add_argument("--cmake-arg", action="append", default=[], metavar="-DNAME=VALUE",
                        help="Additional CMake cache definition, e.g. --cmake-arg=-DCMAKE_C_COMPILER=gcc")
    return parser


def cmake_overrides(parser, args):
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    definitions = {}
    for item in args.cmake_arg:
        match = re.fullmatch(r"-D([^:=]+)(?::[A-Za-z_]+)?=(.*)", item, re.DOTALL)
        if not match:
            parser.error(f"--cmake-arg must be a CMake cache definition: {item}")
        name = match[1]
        if name in PROFILE_VARIABLES or name in ("CMAKE_BUILD_TYPE", "CMAKE_EXPORT_COMPILE_COMMANDS"):
            parser.error(f"{name} is controlled by the selected build options")
        if name in definitions:
            parser.error(f"duplicate CMake definition: {name}")
        definitions[name] = item
    return definitions


def select_environment(parser, args, definitions):
    env = os.environ.copy()
    if not args.preset:
        return env, None
    path = ROOT / "experiments" / "environments" / f"{args.preset}.json"
    try:
        preset = json.loads(path.read_text())
        options = preset["build"]
        if preset["schema_version"] != 1 or preset["name"] != args.preset:
            raise ValueError("unsupported environment preset schema")
        if not isinstance(options, dict) or options.keys() - OPTIONS.keys() - {"prefix_path"}:
            raise ValueError("unknown preset build option")
        if any(not isinstance(value, str) for key, value in options.items() if key != "prefix_path"):
            raise ValueError("expected preset path strings")
        prefixes = options.get("prefix_path", [])
        if not isinstance(prefixes, list) or not all(isinstance(value, str) for value in prefixes):
            raise ValueError("expected a list of dependency prefixes")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"Invalid preset {path}: {exc}")
    if args.profile != "core":
        for key, value in options.items():
            cmake_key = OPTIONS.get(key, "CMAKE_PREFIX_PATH")
            if cmake_key in definitions or getattr(args, key):
                continue
            if args.profile == "full" or key not in IPC_OPTIONS:
                setattr(args, key, value)
        # A system tool invoked by CMake, such as protoc, may need the same
        # sysroot libraries that the final executables use.
        configured = definitions.get("CMAKE_LIBRARY_PATH")
        library_path = configured.split("=", 1)[1] if configured else args.library_path or options.get("library_path")
        if platform.system() == "Linux" and library_path:
            paths = library_path.split(";") + env.get("LD_LIBRARY_PATH", "").split(":")
            env["LD_LIBRARY_PATH"] = ":".join(dict.fromkeys(path for path in paths if path))
    return env, {"config": input_file(path), "name": args.preset, "host": preset.get("host")}


def configure_argv(parser, args, build_dir, definitions):
    argv = ["cmake", "-S", str(ROOT), "-B", str(build_dir)]
    if args.generator:
        argv += ["-G", args.generator]
    build_type = args.build_type or "Release"
    argv += [f"-DCMAKE_BUILD_TYPE={build_type}", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DBUILD_TESTING=ON"]
    native = args.profile != "core"
    for name in PROFILE_VARIABLES[:-1]:
        enabled = args.profile == "full" if name == "RPC_LAB_BUILD_IPC" else native
        argv.append(f"-D{name}={'ON' if enabled else 'OFF'}")
    for option, name in OPTIONS.items():
        value = getattr(args, option)
        if value is not None:
            if name in definitions:
                parser.error(f"{name} specified through both --{option.replace('_', '-')} and --cmake-arg")
            # CMake resolves relative cache paths from its own working directory.
            if option in ("compiler", "python"):
                value = shutil.which(value) or str(Path(value).expanduser().resolve())
            elif option not in ("library_path", "rpath") and "://" not in value:
                value = str(Path(value).expanduser().resolve())
            argv.append(f"-D{name}={value}")
    if args.prefix_path:
        if "CMAKE_PREFIX_PATH" in definitions:
            parser.error("CMAKE_PREFIX_PATH specified through both --prefix-path and --cmake-arg")
        prefixes = ";".join(str(Path(path).expanduser().resolve()) for path in args.prefix_path)
        argv.append(f"-DCMAKE_PREFIX_PATH={prefixes}")
    return argv + list(definitions.values())


def run_step(name, argv, directory, env):
    log = directory / f"rpcbench-{name}.log"
    started = time.monotonic()
    receipt = {"name": name, "argv": argv, "log": str(log), "started_utc": utc_now()}
    print(f"{name}: {log}", flush=True)
    try:
        with log.open("w") as stream:
            completed = subprocess.run(argv, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, check=False)
        code = completed.returncode
    except OSError as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        log.write_text(str(exc) + "\n")
        code = 127
    if code:
        lines = log.read_text(errors="replace").splitlines()
        if lines:
            print("\n".join(lines[-24:]), file=sys.stderr)
    receipt.update(exit_code=code, finished_utc=utc_now(), elapsed_s=time.monotonic() - started)
    return receipt


def cache_values(path):
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(errors="replace").splitlines():
        match = re.fullmatch(r"([^/:][^:]*):[^=]+=(.*)", line)
        if match:
            values[match[1]] = match[2]
    return values


def attest(directory, receipt):
    cache = directory / "CMakeCache.txt"
    commands = directory / "compile_commands.json"
    values = cache_values(cache)
    if cache.is_file():
        receipt["cmake_cache"] = input_file(cache)
    if commands.is_file():
        receipt["compile_commands"] = input_file(commands)
    build_type_flags = tuple(f"CMAKE_CXX_FLAGS_{build_type.upper()}" for build_type in BUILD_TYPES)
    config_keys = ("CMAKE_GENERATOR", "CMAKE_BUILD_TYPE", "CMAKE_CXX_COMPILER", "CMAKE_C_COMPILER",
                   "CMAKE_CXX_FLAGS", *build_type_flags, "CMAKE_PREFIX_PATH", "CMAKE_LIBRARY_PATH",
                   "CMAKE_BUILD_RPATH", "Protobuf_LIBRARY_RELEASE", "Protobuf_PROTOC_EXECUTABLE",
                   "iceoryx2-cxx_DIR", "RPC_LAB_BUILD_SHARED_LAYOUT", "RPC_LAB_ARROW_INCLUDE",
                   "RPC_LAB_ARROW_LIBRARY", "RPC_LAB_FLATBUFFERS_INCLUDE", "RPC_LAB_FLATC",
                   *PROFILE_VARIABLES, *OPTIONS.values())
    receipt["configured_values"] = {name: values[name] for name in config_keys if name in values}
    receipt["compiler"] = (command_stdout([values["CMAKE_CXX_COMPILER"], "--version"])
                           if values.get("CMAKE_CXX_COMPILER") else None)
    dependency_files = [
        Path(values.get(name, ""))
        for name in ("RPC_LAB_BRPC_ARCHIVE", "RPC_LAB_YLT_ARCHIVE", "CPP_IPC_LIBRARY",
                     "RPC_LAB_BRPC_SHARED", "Protobuf_LIBRARY_RELEASE", "Protobuf_PROTOC_EXECUTABLE",
                     "RPC_LAB_ARROW_LIBRARY", "RPC_LAB_FLATC")
        if values.get(name)
    ]
    if values.get("BOOST_HEADERS"):
        dependency_files.append(Path(values["BOOST_HEADERS"]) / "boost/version.hpp")
    if values.get("CPP_IPC_SOURCE"):
        dependency_files.append(Path(values["CPP_IPC_SOURCE"]) / "include/libipc/ipc.h")
    if values.get("iceoryx2-cxx_DIR"):
        package_dir = Path(values["iceoryx2-cxx_DIR"])
        dependency_files.extend(sorted(package_dir.glob("*.cmake")))
        dependency_files.extend(sorted(package_dir.parent.parent.glob("libiceoryx2*.a")))
    receipt["dependency_files"] = [input_file(path) for path in dependency_files if path.is_file()]


def main(argv=None):
    parser = args_parser()
    args = parser.parse_args(argv)
    build_dir = (args.build_dir or ROOT / "build" / args.profile).expanduser().resolve()
    definitions = cmake_overrides(parser, args)
    env, preset = select_environment(parser, args, definitions)
    configure_command = configure_argv(parser, args, build_dir, definitions)
    build_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = build_dir / "build-receipt.json"
    receipt = {
        "schema_version": 1,
        "profile": args.profile,
        "source": str(ROOT),
        "source_revision": command_stdout(["git", "rev-parse", "HEAD"]),
        "source_status": command_stdout(["git", "status", "--porcelain"]),
        "build_directory": str(build_dir),
        "started_utc": utc_now(),
        "host": platform.node(),
        "platform": platform.platform(),
        "cmake": command_stdout(["cmake", "--version"]),
        "environment_preset": preset,
        "runtime_environment": {name: env[name] for name in ("LD_LIBRARY_PATH", "CMAKE_PREFIX_PATH", "CC", "CXX")
                                if name in env},
        "steps": [],
        "binaries": {},
    }
    result = 1
    try:
        for name, command in (
            ("configure", configure_command),
            ("build", ["cmake", "--build", str(build_dir), "--parallel", str(args.jobs)]),
        ):
            step = run_step(name, command, build_dir, env)
            receipt["steps"].append(step)
            result = step["exit_code"]
            if result:
                break
            if name == "configure" and cache_values(build_dir / "CMakeCache.txt").get("CMAKE_CONFIGURATION_TYPES"):
                receipt["error"] = "Use a single-config CMake generator, such as Ninja or Unix Makefiles."
                print(receipt["error"], file=sys.stderr)
                result = 1
                break
        if result == 0:
            names = CORE_BINARIES
            if args.profile != "core":
                names += NATIVE_BINARIES
            if args.profile == "full":
                names += IPC_BINARIES
            if cache_values(build_dir / "CMakeCache.txt").get("RPC_LAB_BUILD_SHARED_LAYOUT", "").upper() in (
                "1", "ON", "YES", "TRUE", "Y",
            ):
                names += ("rpc_shared_layout", "rpc_shared_layout_workload")
            missing = [name for name in names if not (build_dir / name).is_file()]
            if missing:
                receipt["error"] = f"Expected binaries missing from {build_dir}: {', '.join(missing)}"
                print(receipt["error"], file=sys.stderr)
                result = 1
            else:
                receipt["binaries"] = {name: input_file(build_dir / name) for name in names}
    except KeyboardInterrupt:
        result = 130
        receipt["error"] = "Build interrupted"
    except (OSError, ValueError) as exc:
        result = 1
        receipt["error"] = str(exc)
        print(f"build: {exc}", file=sys.stderr)
    finally:
        try:
            attest(build_dir, receipt)
        except OSError as exc:
            result = result or 1
            receipt["attestation_error"] = str(exc)
            print(f"build receipt: {exc}", file=sys.stderr)
        receipt.update(status="passed" if result == 0 else "failed", exit_code=result, finished_utc=utc_now())
        temporary = receipt_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(receipt, indent=2) + "\n")
        temporary.replace(receipt_path)
        print(f"Build receipt: {receipt_path}")
    return result


if __name__ == "__main__":
    sys.exit(main())
