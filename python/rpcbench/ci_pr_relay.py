"""Relay one owner-approved PR commit to the isolated tiantiyun core runner."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib import error, request

if __package__:
    from .ci_relay import MAX_BUNDLE_BYTES, SOURCE_REPO, RejectRedirect, send_bundle, validate_receipt
else:
    from ci_relay import MAX_BUNDLE_BYTES, SOURCE_REPO, RejectRedirect, send_bundle, validate_receipt


OWNER_ID = 11263398
API_REPO = f"https://api.github.com/repos/{SOURCE_REPO}"
GIT_REPO = f"https://github.com/{SOURCE_REPO}.git"
TARGET_REF = "refs/heads/ci-approved"
APPROVAL = re.compile(r"/tiantiyun core ([0-9a-f]{40})")
STATUS_CONTEXT = "tiantiyun/core"


def github(path, *, token=None, body=None):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    payload = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body).encode()
    opener = request.build_opener(RejectRedirect())
    with opener.open(request.Request(API_REPO + path, data=payload, headers=headers), timeout=15) as response:
        content = response.read(1024 * 1024 + 1)
    if len(content) > 1024 * 1024:
        raise ValueError("oversized GitHub response")
    return json.loads(content)


def owner_approval_sha(pr_number, comment_id):
    comment = github(f"/issues/comments/{comment_id}")
    if (comment["id"] != comment_id or comment["user"]["id"] != OWNER_ID or
            comment["author_association"] != "OWNER" or
            comment["created_at"] != comment["updated_at"] or
            comment["issue_url"].lower() != f"{API_REPO}/issues/{pr_number}".lower()):
        raise ValueError("expected a canonical repository owner comment on this PR")
    approval = APPROVAL.fullmatch(comment["body"])
    if approval is None:
        raise ValueError("comment must be exactly /tiantiyun core <full lowercase SHA>")
    return approval.group(1)


def approved_sha(pr_number, comment_id, *, base_branch="master"):
    sha = owner_approval_sha(pr_number, comment_id)
    pr = github(f"/pulls/{pr_number}")
    head, base = pr["head"], pr["base"]
    if (pr["number"] != pr_number or pr["state"] != "open" or pr["draft"] is not False or
            any((side["repo"] or {}).get("full_name", "").lower() != SOURCE_REPO.lower() for side in (head, base)) or
            base["ref"] != base_branch or head["sha"] != sha):
        raise ValueError(f"approval does not match the head of an open same-repository PR against {base_branch}")
    return sha


def make_bundle(directory, pr_number, expected_sha):
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*args):
        return subprocess.run(["git", "-c", "credential.helper=", *args], cwd=directory,
                              env=env, check=True, timeout=120, stdout=subprocess.PIPE).stdout

    git("init", "--quiet")
    git("fetch", "--quiet", "--no-tags", GIT_REPO, f"refs/pull/{pr_number}/head:{TARGET_REF}")
    actual_sha = git("rev-parse", "--verify", f"{TARGET_REF}^{{commit}}").decode().strip()
    if actual_sha != expected_sha:
        raise ValueError("public PR head changed during fetch")
    bundle = directory / "pr.bundle"
    git("bundle", "create", bundle, TARGET_REF)
    if not 0 < bundle.stat().st_size <= MAX_BUNDLE_BYTES:
        raise ValueError("bundle outside core pilot size limit")
    return bundle.read_bytes()


def durable_write(path, payload):
    temporary = path.with_suffix(".tmp")
    with temporary.open("wb") as out:
        out.write(payload)
        out.flush()
        os.fsync(out.fileno())
    temporary.replace(path)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def read_status_token(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid not in (0, os.geteuid()) or
                metadata.st_mode & 0o077):
            raise ValueError("status token must be a private file owned by root or the relay account")
        token = stream.read(4097)
    if len(token) > 4096 or re.fullmatch(rb"[A-Za-z0-9_-]+", token.strip()) is None:
        raise ValueError("invalid status token file")
    return token.strip().decode("ascii")


def status_description(receipt):
    if receipt["version"] == 2:
        phases = receipt["phases"]
        return (f"v2 build={phases['build']['status']} verify={phases['verify']['status']} "
                f"offline={receipt['offline_tests']} ctest={receipt['ctest_passed']}")
    if receipt["status"] == "passed":
        return f"Core passed: {receipt['offline_tests']} offline, {receipt['ctest_passed']} CTest"
    return f"Core failed (exit {receipt['exit_code']})"


def matching_status(sha, pr_number, token, version):
    approval = re.compile(rf"https://github\.com/{re.escape(SOURCE_REPO)}/pull/{pr_number}#issuecomment-([1-9][0-9]*)")
    page = 1
    while True:
        if version == 1:
            view = github(f"/commits/{sha}/status", token=token)
            if view["sha"] != sha:
                raise ValueError("unexpected status SHA")
            statuses = view["statuses"]
        else:
            statuses = github(f"/commits/{sha}/statuses?per_page=100&page={page}", token=token)
        for item in statuses:
            if item["context"] != STATUS_CONTEXT or (version == 2 and (
                    (item.get("creator") or {}).get("id") != OWNER_ID or
                    item.get("state") not in ("success", "failure", "error"))):
                continue
            match = approval.fullmatch(item.get("target_url") or "")
            if match:
                return item, int(match.group(1))
        if version == 1 or len(statuses) < 100:
            return {}, 0
        page += 1


def publish_status(token_file, pr_number, receipt, marker):
    if marker.exists():
        return
    request_id, sha = receipt["request_id"], receipt["sha"]
    approval_url = f"https://github.com/{SOURCE_REPO}/pull/{pr_number}#issuecomment-{request_id}"
    passed = receipt["status"] == "passed"
    status = {"context": STATUS_CONTEXT, "state": "success" if passed else "failure",
              "description": status_description(receipt), "target_url": approval_url}
    try:
        token = read_status_token(token_file)
    except OSError:
        raise ValueError("status token file could not be read") from None
    try:
        current, current_id = matching_status(sha, pr_number, token, receipt["version"])
        if current_id > int(request_id):
            durable_write(marker, (json.dumps({"superseded": str(current_id)}) + "\n").encode())
            return
        if any(current.get(key) != value for key, value in status.items()):
            response = github(f"/statuses/{sha}", token=token, body=status)
            if any(response.get(key) != value for key, value in status.items()):
                raise ValueError("unconfirmed status")
            if receipt["version"] == 2 and (response.get("creator") or {}).get("id") != OWNER_ID:
                raise ValueError("unexpected status publisher")
    except error.HTTPError as failure:
        if failure.code in (408, 429) or failure.code >= 500:
            raise ConnectionError(f"GitHub status API returned HTTP {failure.code}") from None
        raise ValueError(f"GitHub status API returned HTTP {failure.code}") from None
    except OSError:
        raise ConnectionError("GitHub status connection unavailable") from None
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ValueError("GitHub status connection or response unavailable") from None
    durable_write(marker, (json.dumps(status, indent=2) + "\n").encode())


def relay(args, *, base_branch="master"):
    request_id = str(args.comment_id)
    result_path = args.state_dir / f"{request_id}.json"
    sent_path = args.state_dir / f"{request_id}.sent"

    if result_path.exists():
        if args.status_token_file is not None:
            sha = owner_approval_sha(args.pr_number, args.comment_id)
        else:
            sha = approved_sha(args.pr_number, args.comment_id, base_branch=base_branch)
        receipt = validate_receipt(json.loads(result_path.read_text()), request_id, sha)
    else:
        sha = approved_sha(args.pr_number, args.comment_id, base_branch=base_branch)
        if sent_path.exists():
            raise ValueError("request may already have run. Inspect the receiver receipt before another approval")
        with TemporaryDirectory(prefix="pr.", dir=args.state_dir) as work:
            bundle = make_bundle(Path(work), args.pr_number, sha)
        if approved_sha(args.pr_number, args.comment_id, base_branch=base_branch) != sha:
            raise ValueError("approval SHA changed during bundle preparation")
        durable_write(sent_path, (sha + "\n").encode())
        receipt = send_bundle(args.ssh_config, request_id, bundle, sha)
        durable_write(result_path, (json.dumps(receipt, indent=2) + "\n").encode())

    print(json.dumps(receipt))
    if args.status_token_file is not None:
        try:
            publish_status(args.status_token_file, args.pr_number, receipt, args.state_dir / f"{request_id}.status.json")
        except ValueError as failure:
            raise ValueError(f"{failure}. Saved receipt: {result_path}. Retry this PR and comment ID.") from None
    return 0 if receipt["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr-number", type=int, required=True)
    parser.add_argument("--comment-id", type=int, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--ssh-config", type=Path, required=True)
    parser.add_argument("--status-token-file", type=Path)
    parser.add_argument("--base-branch", default="master", help="Exact approved base for a one-shot relay")
    args = parser.parse_args()
    if os.geteuid() == 0 or not (0 < args.pr_number < 10 ** 20 and 0 < args.comment_id < 10 ** 20):
        parser.error("use a non-root account and positive PR and comment IDs")
    os.umask(0o077)
    try:
        args.state_dir.mkdir(mode=0o700, exist_ok=True)
        metadata = args.state_dir.lstat()
        if (not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.geteuid() or
                stat.S_IMODE(metadata.st_mode) & 0o077):
            raise ValueError("state directory must be private to the relay account")
        with (args.state_dir / "relay.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return relay(args, base_branch=args.base_branch)
    except error.HTTPError as failure:
        print(f"PR CI relay: HTTP {failure.code}", file=sys.stderr)
        return os.EX_TEMPFAIL if failure.code in (408, 429) or failure.code >= 500 else 1
    except (OSError, subprocess.SubprocessError) as failure:
        print(f"PR CI relay: {failure}", file=sys.stderr)
        return os.EX_TEMPFAIL
    except (ValueError, KeyError, TypeError) as failure:
        print(f"PR CI relay: {failure}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
