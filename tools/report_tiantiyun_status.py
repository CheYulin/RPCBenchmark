"""Report the stages of one tiantiyun Core status in GitHub Actions."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib import request


SOURCE_REPO = "CheYulin/RPCBenchmark"
PUBLISHER_ID = 11263398
STATUS_CONTEXT = "tiantiyun/core"
TERMINAL_STATES = ("success", "failure", "error")
# Allow one running 25-minute relay job, two timer intervals and this job.
PREVIEW_WAIT_SECONDS = 60 * 60
POLL_SECONDS = 15
FULL_SHA = re.compile(r"[0-9a-f]{40}")
APPROVAL_URL = re.compile(
    r"https://github\.com/CheYulin/RPCBenchmark/pull/"
    r"(?P<pr>[1-9][0-9]*)#issuecomment-(?P<comment>[1-9][0-9]*)"
)
DESCRIPTION = re.compile(
    r"v2 build=(?P<build>passed|failed|error) "
    r"verify=(?P<verify>passed|failed|error|skipped) "
    r"offline=(?P<offline>0|[1-9][0-9]*) ctest=(?P<ctest>0|[1-9][0-9]*)"
)


def status_record(status, sha):
    return {
        "context": status["context"],
        "state": status["state"],
        "description": status["description"],
        "target_url": status["target_url"],
        "sha": sha,
    }


def read_result(record):
    if record["context"] != STATUS_CONTEXT or record["state"] not in TERMINAL_STATES:
        raise ValueError("unexpected status context or state")

    description = DESCRIPTION.fullmatch(record["description"] or "")
    approval = APPROVAL_URL.fullmatch(record["target_url"] or "")
    if not description or not approval or not FULL_SHA.fullmatch(record["sha"]):
        raise ValueError("invalid status description, approval link or tested SHA")

    result = description.groupdict()
    build_passed = result["build"] == "passed"
    verify_skipped = result["verify"] == "skipped"
    if build_passed == verify_skipped:
        raise ValueError("verification must be skipped only when the build did not pass")
    if (record["state"] == "success") != (build_passed and result["verify"] == "passed"):
        raise ValueError("status state disagrees with the stage outcomes")

    result.update(approval.groupdict(), sha=record["sha"], target_url=record["target_url"])
    return result


def select_status(statuses, sha, pr_number):
    if not isinstance(statuses, list):
        raise ValueError("GitHub did not return a commit status list")
    for status in statuses:
        if status["context"] != STATUS_CONTEXT:
            continue
        approval = APPROVAL_URL.fullmatch(status["target_url"] or "")
        if (
            (status.get("creator") or {}).get("id") == PUBLISHER_ID
            and status["state"] in TERMINAL_STATES
            and (status["description"] or "").startswith("v2 ")
            and approval
            and approval["pr"] == str(pr_number)
        ):
            return status_record(status, sha)
    return None


def wait_for_status(sha, pr_number, token):
    endpoint = f"https://api.github.com/repos/{SOURCE_REPO}/commits/{sha}/statuses?per_page=100"
    deadline = time.monotonic() + PREVIEW_WAIT_SECONDS
    while (remaining := deadline - time.monotonic()) > 0:
        page = 1
        while remaining > 0:
            url = endpoint if page == 1 else f"{endpoint}&page={page}"
            fetch = request.Request(url, headers={"Accept": "application/vnd.github+json"})
            fetch.add_unredirected_header("Authorization", f"Bearer {token}")
            try:
                with request.urlopen(fetch, timeout=min(8, remaining)) as response:
                    payload = json.load(response)
            except OSError:
                break
            record = select_status(payload, sha, pr_number)
            if record is not None:
                return record
            if len(payload) < 100:
                break
            page += 1
            remaining = deadline - time.monotonic()
        time.sleep(max(0, min(POLL_SECONDS, deadline - time.monotonic())))
    raise TimeoutError(
        f"No matching tiantiyun Core receipt for PR #{pr_number} at `{sha}` "
        f"within {PREVIEW_WAIT_SECONDS // 60} minutes. The backend result is unknown."
    )


def read_build_record(event_name, event):
    if event["repository"]["full_name"] != SOURCE_REPO:
        raise ValueError("unexpected status repository")
    if event_name == "status":
        if event["sender"]["id"] != PUBLISHER_ID:
            raise ValueError("unexpected status publisher")
        return status_record(event, event["sha"])

    if event_name != "pull_request":
        raise ValueError("unexpected workflow event")
    pr = event["pull_request"]
    sha, pr_number = pr["head"]["sha"], event["number"]
    if (
        event["action"] not in ("opened", "synchronize", "reopened")
        or pr["head"]["repo"]["full_name"] != SOURCE_REPO
        or pr["user"]["id"] != PUBLISHER_ID
        or pr["draft"] is not False
        or not FULL_SHA.fullmatch(sha)
        or type(pr_number) is not int
        or pr_number < 1
    ):
        raise ValueError("PR is outside the tiantiyun Core preview scope")
    return wait_for_status(sha, pr_number, os.environ["GITHUB_TOKEN"])


def render_summary(result, stage):
    status = result[stage]
    lines = [
        f"### tiantiyun Core {stage} {status}",
        "",
        "| Field | Result |",
        "| --- | --- |",
        f"| Tested SHA | `{result['sha']}` |",
        f"| Approval | [PR #{result['pr']} · comment {result['comment']}]({result['target_url']}) |",
    ]
    if stage == "verify":
        lines.extend(
            (
                f"| Offline tests | {result['offline']} |",
                f"| CTest passed | {result['ctest']} |",
            )
        )
    elif status != "passed":
        lines.append("| Verification | Skipped |")
    return "\n".join(lines) + "\n"


def append_to(path_variable, text):
    with Path(os.environ[path_variable]).open("a", encoding="utf-8") as output:
        output.write(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "verify"))
    args = parser.parse_args()
    try:
        if args.stage == "build":
            with Path(os.environ["GITHUB_EVENT_PATH"]).open(encoding="utf-8") as stream:
                record = read_build_record(os.environ["GITHUB_EVENT_NAME"], json.load(stream))
        else:
            record = json.loads(os.environ["TIANTIYUN_RESULT"])
        result = read_result(record)
        if args.stage == "build":
            append_to("GITHUB_OUTPUT", f"result={json.dumps(record, separators=(',', ':'))}\n")
        append_to("GITHUB_STEP_SUMMARY", render_summary(result, args.stage))
    except TimeoutError as error:
        append_to("GITHUB_STEP_SUMMARY", f"### tiantiyun Core receipt unavailable\n\n{error}\n")
        print(error, file=sys.stderr)
        return 2
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"Cannot report tiantiyun Core status: {error}", file=sys.stderr)
        return 2

    status = result[args.stage]
    print(f"tiantiyun Core {args.stage} {status}")
    return 0 if status == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
