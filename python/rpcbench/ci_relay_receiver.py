"""Run one approved core CI request received over a forced SSH command."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from xml.etree import ElementTree


MAX_HEADER = 1024
MAX_BUNDLE = 32 * 1024 * 1024
MAX_EVIDENCE_FILE = 4 * 1024 * 1024
MAX_ARCHIVE = 17 * 1024 * 1024
APPROVED_PR_REF = "refs/heads/ci-approved"
REQUEST_FIELDS = {"version", "request_id", "sha", "profile", "bundle_bytes", "bundle_sha256"}
RECEIPT_FIELDS = {"version", "request_id", "sha", "profile", "status", "exit_code",
                  "offline_tests", "ctest_passed", "evidence_sha256"}
EVIDENCE_FILES = ("verification.json", "build-receipt.json", "ut-python/summary.json", "ut-cpp.xml")


class Busy(Exception):
    """An existing invocation owns the work or needs reconciliation."""


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate request field")
    return result


def receive(stream, bundle):
    raw = stream.readline(MAX_HEADER + 1)
    if len(raw) > MAX_HEADER or not raw.endswith(b"\n"):
        raise ValueError("invalid request header length")
    request = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if (not isinstance(request, dict) or request.keys() != REQUEST_FIELDS
            or type(request["version"]) is not int or request["version"] != 1
            or not matches(request["request_id"], r"[1-9][0-9]{0,19}")
            or not matches(request["sha"], r"[0-9a-f]{40}") or request["profile"] != "core"
            or type(request["bundle_bytes"]) is not int or not 1 <= request["bundle_bytes"] <= MAX_BUNDLE
            or not matches(request["bundle_sha256"], r"[0-9a-f]{64}")):
        raise ValueError("invalid request fields")
    digest = hashlib.sha256()
    remaining = request["bundle_bytes"]
    with bundle.open("xb") as output:
        while remaining:
            chunk = stream.read(min(remaining, 64 * 1024))
            if not chunk:
                raise ValueError("truncated bundle")
            output.write(chunk)
            digest.update(chunk)
            remaining -= len(chunk)
    if stream.read(1) or digest.hexdigest() != request["bundle_sha256"]:
        raise ValueError("bundle digest or length mismatch")
    return request


@contextmanager
def stdin_deadline():
    def timed_out(_signal, _frame):
        raise ValueError("request read timed out")

    previous = signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(30)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def git(directory, *args):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(["git", *args], cwd=directory, env=environment, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60, check=True)
    return result.stdout.decode("ascii").strip()


def checkout(directory, bundle, expected_sha, source_ref=APPROVED_PR_REF):
    directory.mkdir(mode=0o700)
    git(directory, "init", "--quiet", "--template=")
    git(directory, "bundle", "verify", str(bundle))
    if git(directory, "bundle", "list-heads", str(bundle)) != f"{expected_sha} {source_ref}":
        raise ValueError("bundle must contain only the configured source ref at the requested SHA")
    git(directory, "fetch", "--quiet", "--no-tags", str(bundle), source_ref)
    git(directory, "checkout", "--quiet", "--detach", expected_sha)
    if git(directory, "rev-parse", "HEAD") != expected_sha or git(directory, "status", "--porcelain"):
        raise ValueError("checkout identity mismatch")


def read_file(path, limit=MAX_EVIDENCE_FILE):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        attributes = os.fstat(stream.fileno())
        if not stat.S_ISREG(attributes.st_mode) or attributes.st_size > limit:
            raise ValueError("invalid state or evidence file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("state or evidence file exceeded its limit")
    return data


def store_json(path, value):
    temporary = path.with_suffix(".tmp")
    with temporary.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def reuse_receipt(job, request):
    if not (job / "request.json").is_file():
        raise Busy("incomplete request state")
    if json.loads(read_file(job / "request.json")) != request:
        raise ValueError("request id already used with different inputs")
    if not (job / "receipt.json").is_file():
        raise Busy("request has no final receipt")
    result = json.loads(read_file(job / "receipt.json"))
    if (not isinstance(result, dict) or result.keys() != RECEIPT_FIELDS
            or any(result[key] != request[key] for key in ("version", "request_id", "sha", "profile"))
            or result["status"] not in ("passed", "failed")
            or any(type(result[key]) is not int or result[key] < 0
                   for key in ("exit_code", "offline_tests", "ctest_passed"))
            or (result["evidence_sha256"] is not None and not matches(result["evidence_sha256"], r"[0-9a-f]{64}"))):
        raise ValueError("invalid saved receipt")
    if result["status"] == "passed":
        if (result["exit_code"] != 0 or not result["offline_tests"] or not result["ctest_passed"]
                or sha256(read_file(job / "evidence.tar.gz", MAX_ARCHIVE)) != result["evidence_sha256"]):
            raise ValueError("saved pass lacks matching evidence")
    elif not result["exit_code"]:
        raise ValueError("invalid saved failure")
    return result


def collect_evidence(job, sha):
    evidence = job / "evidence"
    if evidence.is_symlink() or (evidence / "ut-python").is_symlink():
        raise ValueError("unexpected evidence directory")
    files = {name: read_file(evidence / name) for name in EVIDENCE_FILES}
    verification = json.loads(files["verification.json"])
    build = json.loads(files["build-receipt.json"])
    offline = json.loads(files["ut-python/summary.json"])
    cases = list(ElementTree.fromstring(files["ut-cpp.xml"]).iter("testcase"))
    phases = {step["id"] for step in verification["steps"]
              if step["status"] == "passed" and step["exit_code"] == 0}
    if (verification["status"] != "passed" or verification["profile"] != "core"
            or verification["source"]["commit"] != sha or verification["source"]["worktree"] != ""
            or {"catalog", "reproduction", "build", "ut-python", "ut-cpp"} - phases
            or build["status"] != "passed" or build["profile"] != "core" or build["source_revision"] != sha
            or verification["build_receipt"]["sha256"] != sha256(files["build-receipt.json"])
            or offline["status"] != "passed" or type(offline["tests"]) is not int or offline["tests"] <= 0
            or not cases or any(case.get("status", "run") != "run"
                               or any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
                               for case in cases)):
        raise ValueError("core verification evidence did not establish a pass")
    archive = job / "evidence.tar.gz"
    with tarfile.open(archive, "x:gz") as stream:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o600
            stream.addfile(info, io.BytesIO(data))
    with archive.open("rb+") as stream:
        os.fsync(stream.fileno())
        digest = sha256(stream.read(MAX_ARCHIVE + 1))
    return offline["tests"], len(cases), digest


def verify(source, scratch, job, lock):
    with (job / "verify.log").open("xb") as log:
        process = subprocess.Popen(
            ["bash", "./verify.sh", "--profile", "core", "--preset", "tiantiyun",
             "-B", str(scratch / "build"), "--out", str(job / "evidence"), "-u", "3", "--", "-j", "4", "-r"],
            cwd=source, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            pass_fds=(lock.fileno(),),
        )
        try:
            code = process.wait(timeout=600)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            return 124
    return code if code >= 0 else 128 - code


def run(state_dir, source_ref=APPROVED_PR_REF):
    os.umask(0o077)
    if os.geteuid() == 0 or os.environ.get("SSH_ORIGINAL_COMMAND"):
        raise ValueError("only non-root stdin requests are accepted")
    state_dir.mkdir(mode=0o700, exist_ok=True)
    attributes = state_dir.lstat()
    if not stat.S_ISDIR(attributes.st_mode) or attributes.st_uid != os.geteuid() or attributes.st_mode & 0o077:
        raise ValueError("state directory must be private and owned by the receiver")
    state_dir = state_dir.absolute()
    with (state_dir / "receiver.lock").open("ab") as lock, TemporaryDirectory(dir=state_dir) as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Busy("worker busy") from error
        scratch = Path(work)
        bundle = scratch / "source.bundle"
        with stdin_deadline():
            request = receive(sys.stdin.buffer, bundle)
        job = state_dir / request["request_id"]
        if job.is_symlink():
            raise ValueError("unexpected job state path")
        if job.exists():
            return reuse_receipt(job, request)
        source = scratch / "source"
        checkout(source, bundle, request["sha"], source_ref)
        job.mkdir(mode=0o700)
        store_json(job / "request.json", request)
        result = {key: request[key] for key in ("version", "request_id", "sha", "profile")}
        result.update(status="failed", exit_code=1, offline_tests=0, ctest_passed=0, evidence_sha256=None)
        try:
            code = verify(source, scratch, job, lock)
        except OSError:
            print("could not start core verification", file=sys.stderr)
            code = 127
        if code:
            result["exit_code"] = code
        else:
            try:
                offline, ctest, digest = collect_evidence(job, request["sha"])
            except (ValueError, OSError, KeyError, TypeError, ElementTree.ParseError):
                print("core result lacked valid evidence", file=sys.stderr)
            else:
                result.update(status="passed", exit_code=0, offline_tests=offline,
                              ctest_passed=ctest, evidence_sha256=digest)
        store_json(job / "receipt.json", result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--source-ref", choices=(APPROVED_PR_REF,), default=APPROVED_PR_REF)
    args = parser.parse_args()
    try:
        receipt = run(args.state_dir, args.source_ref)
    except Busy as error:
        print(error, file=sys.stderr)
        return 75
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"request rejected: {error}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
