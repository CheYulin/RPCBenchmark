"""Dispatch recent, unedited owner approvals from RPCBenchmark PR comments."""

import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from urllib.parse import urlencode

if __package__:
    from .ci_pr_relay import API_REPO, APPROVAL, OWNER_ID, durable_write, github
else:
    from ci_pr_relay import API_REPO, APPROVAL, OWNER_ID, durable_write, github


ISSUE_URL = re.compile(re.escape(API_REPO) + r"/issues/([1-9][0-9]{0,19})", re.IGNORECASE)
GITHUB_TIME = "%Y-%m-%dT%H:%M:%SZ"


def select_comment(comments, since, state, target_pr):
    if not isinstance(comments, list):
        raise ValueError("invalid GitHub comments response")
    eligible = []
    for comment in comments:
        identifier = comment["id"]
        if (type(identifier) is not int or not 0 < identifier < 10 ** 20 or
                (comment["user"] or {}).get("id") != OWNER_ID or comment["author_association"] != "OWNER" or
                comment["created_at"] != comment["updated_at"] or comment["created_at"] < since or
                APPROVAL.fullmatch(comment["body"]) is None):
            continue
        issue = ISSUE_URL.fullmatch(comment["issue_url"])
        if issue is None:
            continue
        pr_number = int(issue.group(1))
        if target_pr is None or pr_number == target_pr:
            marker = state / f"{identifier}.observed"
            last_attempt = 0
            if marker.exists():
                record = json.loads(marker.read_text())
                if record.get("state") == "finished" or record.get("exit_code") == 0:
                    continue
                last_attempt = marker.stat().st_mtime_ns
            eligible.append((last_attempt, identifier, pr_number))
    return min(eligible)[1:] if eligible else None


def poll(args):
    window = datetime.now(timezone.utc) - timedelta(hours=24)
    since = max(args.since, window.strftime(GITHUB_TIME))
    filters = urlencode({"since": since, "sort": "created", "direction": "desc", "per_page": 100})
    selected = select_comment(github(f"/issues/comments?{filters}"), since, args.state_dir, args.pr_number)
    if selected is None:
        return None
    comment_id, pr = selected
    marker = args.state_dir / f"{comment_id}.observed"
    print(f"Dispatching PR #{pr} owner approval {comment_id}", flush=True)
    relay = Path(__file__).with_name("ci_pr_relay.py")
    command = [sys.executable, str(relay), "--pr-number", str(pr), "--comment-id", str(comment_id),
               "--state-dir", args.state_dir, "--ssh-config", args.ssh_config]
    if args.status_token_file is not None:
        command.extend(["--status-token-file", args.status_token_file])
    try:
        code = subprocess.run(command, timeout=1400).returncode
    except subprocess.TimeoutExpired:
        code = os.EX_TEMPFAIL
    # Only the relay holding relay.lock may dispatch. On retry it reconciles .sent
    # and the receipt before touching SSH, including after an interrupted send.
    state = "retry" if code == os.EX_TEMPFAIL else "finished"
    durable_write(marker, (json.dumps({"pr": pr, "state": state, "exit_code": code}) + "\n").encode())
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", required=True, help="earliest acceptable GitHub UTC timestamp")
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--ssh-config", type=Path, required=True)
    parser.add_argument("--status-token-file", type=Path)
    parser.add_argument("--pr-number", type=int)
    parser.add_argument("--wait-seconds", type=int, default=0)
    args = parser.parse_args()
    if os.geteuid() == 0 or not 0 <= args.wait_seconds <= 240 or (args.pr_number is not None and args.pr_number <= 0):
        parser.error("use a non-root account, a short polling window and a positive PR number")
    os.umask(0o077)
    try:
        if datetime.strptime(args.since, GITHUB_TIME).strftime(GITHUB_TIME) != args.since:
            raise ValueError("expected a UTC timestamp ending in Z")
        args.state_dir.mkdir(mode=0o700, exist_ok=True)
        info = args.state_dir.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("state directory must be private to the relay account")
        deadline = time.monotonic() + args.wait_seconds
        with (args.state_dir / "watch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            while True:
                result = poll(args)
                if result is not None:
                    return result
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return 0
                time.sleep(min(12, remaining))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        print(f"PR CI watcher: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
