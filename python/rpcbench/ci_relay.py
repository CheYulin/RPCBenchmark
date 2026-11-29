"""Wire protocol helpers for the tiantiyun core CI relay."""

import hashlib
import json
import re
import subprocess
from urllib import request


SOURCE_REPO = "CheYulin/RPCBenchmark"
MAX_BUNDLE_BYTES = 32 * 1024 * 1024
HEX64 = re.compile(r"[0-9a-f]{64}")


class RejectRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def valid_hex(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def validate_build_receipt(receipt, profile, sha):
    if not isinstance(receipt, dict) or receipt.get("status") != "passed":
        raise ValueError("Build receipt not marked passed")
    if (type(receipt.get("schema_version")) is not int or receipt["schema_version"] != 1
            or receipt.get("profile") != profile or receipt.get("source_revision") != sha):
        raise ValueError("Build receipt does not match the requested build and source revision")
    environment = receipt.get("runtime_environment")
    if not isinstance(environment, dict) or any(not isinstance(value, str) for value in environment.values()):
        raise ValueError("Build receipt contains an invalid runtime environment")


def validate_phases(receipt):
    phases = receipt["phases"]
    allowed = {"build": ("passed", "failed", "error"), "verify": ("passed", "failed", "error", "skipped")}
    if not isinstance(phases, dict) or phases.keys() != allowed.keys():
        raise ValueError("malformed tiantiyun phases")
    for name, statuses in allowed.items():
        phase = phases[name]
        if not isinstance(phase, dict) or set(phase) != {"status", "exit_code"} or phase["status"] not in statuses:
            raise ValueError("malformed tiantiyun phase")
        code = phase["exit_code"]
        if phase["status"] == "skipped":
            if code is not None:
                raise ValueError("skipped phase has an exit code")
        elif type(code) is not int or code < 0 or (phase["status"] == "passed") != (code == 0):
            raise ValueError("phase status disagrees with its exit code")
    build, verify = phases["build"]["status"], phases["verify"]["status"]
    if ((build != "passed") != (verify == "skipped") or
            (receipt["status"] == "passed") != (build == verify == "passed")):
        raise ValueError("tiantiyun phase outcomes disagree")


def validate_receipt(receipt, request_id, sha):
    keys = {"version", "request_id", "sha", "profile", "status", "exit_code", "offline_tests", "ctest_passed",
            "evidence_sha256"}
    if not isinstance(receipt, dict) or type(receipt.get("version")) is not int or receipt["version"] not in (1, 2):
        raise ValueError("unsupported tiantiyun receipt version")
    if receipt["version"] == 2:
        keys.add("phases")
    if (set(receipt) != keys or receipt["request_id"] != request_id or receipt["sha"] != sha or
            receipt["profile"] != "core" or receipt["status"] not in ("passed", "failed") or
            any(type(receipt[name]) is not int or receipt[name] < 0 for name in ("offline_tests", "ctest_passed")) or
            type(receipt["exit_code"]) is not int or
            (receipt["evidence_sha256"] is not None and not valid_hex(receipt["evidence_sha256"], HEX64))):
        raise ValueError("malformed tiantiyun receipt")
    if receipt["status"] == "passed":
        if (receipt["exit_code"] != 0 or receipt["offline_tests"] == 0 or
                receipt["ctest_passed"] == 0 or receipt["evidence_sha256"] is None):
            raise ValueError("passing receipt lacks execution evidence")
    elif receipt["exit_code"] == 0:
        raise ValueError("failing receipt has a successful exit code")
    if receipt["version"] == 2:
        if receipt["exit_code"] < 0:
            raise ValueError("negative tiantiyun receipt exit code")
        validate_phases(receipt)
    return receipt


def send_bundle(ssh_config, request_id, bundle, sha):
    header = {"version": 1, "request_id": request_id, "sha": sha, "profile": "core",
              "bundle_bytes": len(bundle), "bundle_sha256": hashlib.sha256(bundle).hexdigest()}
    payload = json.dumps(header, separators=(",", ":")).encode() + b"\n" + bundle
    response = subprocess.run(["ssh", "-F", ssh_config, "-T", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                               "-o", "StrictHostKeyChecking=yes", "-o", "ForwardAgent=no", "-o", "ConnectTimeout=10",
                               "rpcbench-tiantiyun-ci"], input=payload, stdout=subprocess.PIPE,
                              check=True, timeout=1050)
    if not 0 < len(response.stdout) <= 8192:
        raise ValueError("missing or oversized tiantiyun receipt")
    return validate_receipt(json.loads(response.stdout), request_id, sha)
