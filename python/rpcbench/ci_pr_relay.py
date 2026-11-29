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
from urllib import request

if __package__:
    from .ci_relay import MAX_BUNDLE_BYTES, SOURCE_REPO, RejectRedirect, send_bundle, validate_receipt
else:
    from ci_relay import MAX_BUNDLE_BYTES, SOURCE_REPO, RejectRedirect, send_bundle, validate_receipt


OWNER_ID = 11263398
API_REPO = f"https://api.github.com/repos/{SOURCE_REPO}"
GIT_REPO = f"https://github.com/{SOURCE_REPO}.git"
TARGET_REF = "refs/heads/ci-approved"
APPROVAL = re.compile(r"/tiantiyun core ([0-9a-f]{40})")


def github(path):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    opener = request.build_opener(RejectRedirect())
    with opener.open(request.Request(API_REPO + path, headers=headers), timeout=15) as response:
        content = response.read(1024 * 1024 + 1)
    if len(content) > 1024 * 1024:
        raise ValueError("oversized GitHub response")
    return json.loads(content)


def approved_sha(pr_number, comment_id):
    comment = github(f"/issues/comments/{comment_id}")
    if (comment["id"] != comment_id or comment["user"]["id"] != OWNER_ID or
            comment["author_association"] != "OWNER" or
            comment["created_at"] != comment["updated_at"] or
            comment["issue_url"].lower() != f"{API_REPO}/issues/{pr_number}".lower()):
        raise ValueError("expected a canonical repository owner comment on this PR")
    approval = APPROVAL.fullmatch(comment["body"])
    if approval is None:
        raise ValueError("comment must be exactly /tiantiyun core <full lowercase SHA>")
    sha = approval.group(1)
    pr = github(f"/pulls/{pr_number}")
    head, base = pr["head"], pr["base"]
    if (pr["number"] != pr_number or pr["state"] != "open" or pr["draft"] is not False or
            any((side["repo"] or {}).get("full_name", "").lower() != SOURCE_REPO.lower() for side in (head, base)) or
            base["ref"] != "master" or head["sha"] != sha):
        raise ValueError("approval does not match the head of an open same-repository PR against master")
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


def relay(args):
    sha = approved_sha(args.pr_number, args.comment_id)
    request_id = str(args.comment_id)
    result_path = args.state_dir / f"{request_id}.json"
    bundle_path = args.state_dir / f"{request_id}.bundle"
    sent_path = args.state_dir / f"{request_id}.sent"

    if result_path.exists():
        receipt = validate_receipt(json.loads(result_path.read_text()), request_id, sha)
    else:
        if sent_path.exists():
            raise ValueError("request may already have run. Inspect the receiver receipt before another approval")
        with TemporaryDirectory(prefix="pr.", dir=args.state_dir) as work:
            bundle = make_bundle(Path(work), args.pr_number, sha)
        if approved_sha(args.pr_number, args.comment_id) != sha:
            raise ValueError("approval SHA changed during bundle preparation")
        durable_write(bundle_path, bundle)
        durable_write(sent_path, (sha + "\n").encode())
        receipt = send_bundle(args.ssh_config, request_id, bundle, sha)
        durable_write(result_path, (json.dumps(receipt, indent=2) + "\n").encode())

    print(json.dumps(receipt))
    return 0 if receipt["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr-number", type=int, required=True)
    parser.add_argument("--comment-id", type=int, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--ssh-config", type=Path, required=True)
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
            return relay(args)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        print(f"PR CI relay: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
