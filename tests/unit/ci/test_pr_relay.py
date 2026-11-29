import argparse
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from rpcbench import ci_pr_relay, ci_pr_watch, ci_relay, ci_relay_receiver

WORKFLOW_REPORTER = Path(ci_pr_relay.__file__).parents[2] / "tools/report_tiantiyun_status.py"


class PrRelayTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.pr_number = 7
        self.comment_id = 1234
        self.timestamp = datetime.now(timezone.utc).strftime(ci_pr_watch.GITHUB_TIME)
        repo = {"full_name": ci_relay.SOURCE_REPO}
        self.pr = {
            "number": self.pr_number,
            "state": "open",
            "draft": False,
            "head": {"sha": self.sha, "repo": repo},
            "base": {"ref": "master", "repo": repo},
        }
        self.comment = {
            "id": self.comment_id,
            "user": {"id": ci_pr_relay.OWNER_ID},
            "author_association": "OWNER",
            "created_at": self.timestamp,
            "updated_at": self.timestamp,
            "issue_url": f"{ci_pr_relay.API_REPO}/issues/{self.pr_number}",
            "body": f"/tiantiyun core {self.sha}",
        }
        self.receipt = {
            "version": 1,
            "request_id": str(self.comment_id),
            "sha": self.sha,
            "profile": "core",
            "status": "passed",
            "exit_code": 0,
            "offline_tests": 5,
            "ctest_passed": 2,
            "evidence_sha256": "b" * 64,
        }

    def approved_sha(self, comment, pr):
        responses = {
            f"/issues/comments/{self.comment_id}": comment,
            f"/pulls/{self.pr_number}": pr,
        }
        with patch.object(ci_pr_relay, "github", side_effect=responses.__getitem__):
            return ci_pr_relay.approved_sha(self.pr_number, self.comment_id)

    def test_exact_owner_approval(self):
        self.assertEqual(self.approved_sha(self.comment, self.pr), self.sha)

    def test_rejects_unapproved_comments(self):
        changes = (
            {"user": {"id": ci_pr_relay.OWNER_ID + 1}},
            {"author_association": "MEMBER"},
            {"body": self.comment["body"] + "\nother text"},
            {"updated_at": "2020-01-01T00:00:00Z"},
            {"issue_url": f"{ci_pr_relay.API_REPO}/issues/8"},
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.approved_sha({**self.comment, **change}, self.pr)

    def test_rejects_ineligible_pull_requests(self):
        changes = (
            {"state": "closed"},
            {"draft": True},
            {"head": {**self.pr["head"], "sha": "b" * 40}},
            {"head": {**self.pr["head"], "repo": {"full_name": "fork/RPCBenchmark"}}},
            {"base": {**self.pr["base"], "ref": "other"}},
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.approved_sha(self.comment, {**self.pr, **change})

    def test_one_shot_can_check_an_explicit_same_repository_base(self):
        base_branch = "codex/clang-format-baseline"
        pr = {**self.pr, "base": {**self.pr["base"], "ref": base_branch}}
        with patch.object(ci_pr_relay, "github", side_effect=[self.comment, pr, self.comment, pr]):
            with self.assertRaises(ValueError):
                ci_pr_relay.approved_sha(self.pr_number, self.comment_id)
            self.assertEqual(ci_pr_relay.approved_sha(self.pr_number, self.comment_id, base_branch=base_branch),
                             self.sha)

    def test_watcher_dispatches_a_comment_once(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory)
            args = argparse.Namespace(
                since=self.timestamp, state_dir=state_dir, pr_number=None, ssh_config=state_dir / "ssh_config",
                status_token_file=state_dir / "token",
            )
            with patch.object(ci_pr_watch, "github", return_value=[self.comment]), \
                 patch.object(ci_pr_watch.subprocess, "run") as run, patch("builtins.print"):
                run.return_value.returncode = 0
                self.assertEqual(ci_pr_watch.poll(args), 0)
                self.assertIsNone(ci_pr_watch.poll(args))
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0][-2:], ["--status-token-file", args.status_token_file])

    def test_transient_watcher_retries_and_then_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(since=self.timestamp, state_dir=Path(directory), pr_number=None,
                                      ssh_config=None, status_token_file=None)
            with patch.object(ci_pr_watch, "github", return_value=[self.comment]), \
                 patch.object(ci_pr_watch.subprocess, "run") as run, patch("builtins.print"):
                run.return_value.returncode = os.EX_TEMPFAIL
                self.assertEqual(ci_pr_watch.poll(args), os.EX_TEMPFAIL)
                run.return_value.returncode = 0
                self.assertEqual(ci_pr_watch.poll(args), 0)
                self.assertIsNone(ci_pr_watch.poll(args))
                self.assertEqual(run.call_count, 2)

    def test_slow_preview_and_same_sha_multiple_prs(self):
        script = runpy.run_path(str(WORKFLOW_REPORTER))
        status = {"context": "tiantiyun/core", "state": "failure", "creator": {"id": ci_pr_relay.OWNER_ID},
                  "description": "v2 build=passed verify=failed offline=0 ctest=0",
                  "target_url": f"https://github.com/{ci_relay.SOURCE_REPO}/pull/7#issuecomment-1234"}
        older = {**status, "state": "success", "target_url": status["target_url"].replace("1234", "1000")}
        other_pr = {**status, "target_url": status["target_url"].replace("pull/7", "pull/8")}
        now = [0]

        def read_page(req, **_):
            if now[0] < 450:
                return io.BytesIO(b"[]")
            page = [other_pr] * 100 if "page=2" not in req.full_url else [status, older]
            return io.BytesIO(json.dumps(page).encode())

        with patch("time.monotonic", side_effect=lambda: now[0]), \
             patch("time.sleep", side_effect=lambda t: now.__setitem__(0, now[0] + t)), \
             patch("urllib.request.urlopen", side_effect=read_page):
            record = script["wait_for_status"](self.sha, 7, "unit_test_token")
        self.assertEqual(now[0], 450)
        self.assertEqual(record["state"], "failure")
        self.assertEqual(record["target_url"], status["target_url"])
        with patch.object(ci_pr_relay, "github", side_effect=[[other_pr] * 100, [status, older]]):
            current, identifier = ci_pr_relay.matching_status(self.sha, 7, "unit_test_token", 2)
        self.assertEqual((current, identifier), (status, 1234))

    def test_receiver_rejects_invalid_bound_receipt(self):
        passed = {"status": "passed", "exit_code": 0}
        build = {"schema_version": 1, "runtime_environment": {}, "status": "passed",
                 "profile": "core", "source_revision": self.sha}
        for change in ({"schema_version": 2}, {"runtime_environment": {"CC": 42}}):
            raw = json.dumps({**build, **change}).encode()
            manifest = {"schema_version": 2, "profile": "core", "status": "failed",
                        "source": {"commit": self.sha, "worktree": ""},
                        "steps": [{"id": name, **passed} for name in ("catalog", "build")],
                        "build_receipt": {"sha256": ci_relay_receiver.sha256(raw)}}
            files = {"build-receipt.json": raw, "verification.json": json.dumps(manifest).encode()}
            build_phase, verify_phase, _, _ = ci_relay_receiver.phase_outcomes(files, self.sha, 1)
            self.assertEqual((build_phase["status"], verify_phase["status"]), ("error", "skipped"))

    def test_failure_archive_keeps_bounded_log_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)
            evidence = job / "evidence"
            evidence.mkdir()
            limit = ci_relay_receiver.MAX_FAILURE_LOG
            original = b"x" * limit + b"final diagnostic"
            (evidence / "build.log").write_bytes(original)
            ci_relay_receiver.collect_evidence(job, self.sha, 1)
            with tarfile.open(job / "evidence.tar.gz") as archive:
                tail = archive.extractfile("build.log").read()
            self.assertEqual(len(tail), limit)
            self.assertTrue(tail.startswith(f"[truncated log: original size {len(original)} bytes".encode()))
            self.assertTrue(tail.endswith(b"final diagnostic"))
            with self.assertRaises(ValueError):
                ci_relay_receiver.read_file(evidence / "build.log", limit)

    @unittest.skipUnless(sys.platform.startswith("linux"), "receiver runs on Linux")
    def test_timeout_reaps_detached_worker_before_returning(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "verify.sh").write_text(
                "echo $$ > main.pid\n"
                "setsid sh -c 'echo $$ > worker.pid; while :; do echo tick >> heartbeat; sleep .02; done' &\n"
                "wait\n"
            )
            # The real receiver is a dedicated single-job process.
            harness = ("from pathlib import Path\nfrom rpcbench.ci_relay_receiver import verify\n"
                       "p = Path.cwd()\nwith open('lock', 'wb') as lock:\n"
                       "    raise SystemExit(verify(p, p, p, lock, timeout=1))\n")
            env = dict(os.environ, PYTHONPATH=str(Path(ci_relay.__file__).resolve().parents[1]))
            result = subprocess.run([sys.executable, "-B", "-c", harness], cwd=root, env=env, timeout=10)
            self.assertEqual(result.returncode, 124)
            self.assertTrue((root / "heartbeat").stat().st_size)
            for name in ("main.pid", "worker.pid"):
                pid = int((root / name).read_text())
                self.assertFalse(Path(f"/proc/{pid}").exists())

    def test_ambiguous_send_requires_reconciliation(self):
        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(
                state_dir=Path(directory), pr_number=self.pr_number, comment_id=self.comment_id, ssh_config=None,
                status_token_file=None,
            )
            with patch.object(ci_pr_relay, "approved_sha", return_value=self.sha), \
                 patch.object(ci_pr_relay, "make_bundle", return_value=b"bundle"), \
                 patch.object(ci_pr_relay, "send_bundle", side_effect=OSError) as send_bundle:
                with self.assertRaises(OSError):
                    ci_pr_relay.relay(args)
                with self.assertRaisesRegex(ValueError, "already have run"):
                    ci_pr_relay.relay(args)
                send_bundle.assert_called_once()

    def test_pass_requires_matching_receipt_and_evidence(self):
        request_id = str(self.comment_id)
        self.assertEqual(ci_relay.validate_receipt(self.receipt, request_id, self.sha), self.receipt)
        changes = (
            {"request_id": "4321"},
            {"sha": "b" * 40},
            {"profile": "smoke"},
            {"offline_tests": 0},
            {"ctest_passed": 0},
            {"evidence_sha256": None},
            {"exit_code": 1},
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                ci_relay.validate_receipt({**self.receipt, **change}, request_id, self.sha)

    def test_v2_phase_receipts_require_consistent_outcomes(self):
        passed = {"status": "passed", "exit_code": 0}
        failed = {"status": "failed", "exit_code": 1}
        skipped = {"status": "skipped", "exit_code": None}
        receipt = {**self.receipt, "version": 2, "phases": {"build": passed, "verify": passed}}
        self.assertEqual(ci_relay.validate_receipt(receipt, str(self.comment_id), self.sha), receipt)
        bad = {**receipt, "status": "failed", "exit_code": 1, "offline_tests": 0, "ctest_passed": 0}
        for phases in ({"build": failed, "verify": skipped}, {"build": passed, "verify": failed}):
            self.assertEqual(ci_relay.validate_receipt({**bad, "phases": phases}, str(self.comment_id), self.sha),
                             {**bad, "phases": phases})
        for phases in ({"build": failed, "verify": passed}, {"build": passed, "verify": skipped}):
            with self.assertRaises(ValueError):
                ci_relay.validate_receipt({**bad, "phases": phases}, str(self.comment_id), self.sha)

    def test_receiver_reports_observed_failure_in_the_correct_phase(self):
        passed = {"status": "passed", "exit_code": 0}
        failed = {"status": "failed", "exit_code": 1}
        skipped = {"status": "skipped", "exit_code": None}
        receipt = json.dumps({"schema_version": 1, "runtime_environment": {}, "status": "passed",
                              "profile": "core", "source_revision": self.sha}).encode()
        manifest = {
            "schema_version": 1, "profile": "core", "source": {"commit": self.sha, "worktree": ""},
            "status": "failed", "build_receipt": {"sha256": ci_relay_receiver.sha256(receipt)},
        }
        for stages, build, verify in (
            ({"catalog": passed, "reproduction": failed}, failed, skipped),
            ({"catalog": passed, "reproduction": passed, "build": failed}, failed, skipped),
            ({"catalog": passed, "reproduction": passed, "build": passed, "ut-python": failed}, passed, failed),
        ):
            record = {**manifest, "steps": [{"id": name, **values} for name, values in stages.items()]}
            files = {"verification.json": json.dumps(record).encode(), "build-receipt.json": receipt}
            with self.subTest(stages=stages):
                self.assertEqual(ci_relay_receiver.phase_outcomes(files, self.sha, 1), (build, verify, 0, 0))
                self.assertEqual(ci_relay_receiver.phase_outcomes(files, "b" * 40, 1),
                                 ({"status": "error", "exit_code": 1}, skipped, 0, 0))

    def test_receiver_uses_required_steps_for_each_verification_schema(self):
        passed = {"status": "passed", "exit_code": 0}
        receipt = json.dumps({"schema_version": 1, "runtime_environment": {}, "status": "passed",
                              "profile": "core", "source_revision": self.sha}).encode()
        manifest = {
            "profile": "core", "source": {"commit": self.sha, "worktree": ""},
            "status": "passed", "build_receipt": {"sha256": ci_relay_receiver.sha256(receipt)},
        }
        files = {
            "build-receipt.json": receipt,
            "ut-python/summary.json": b'{"status": "passed", "tests": 10}',
            "ut-cpp.xml": b'<testsuite><testcase name="core"/></testsuite>',
        }
        steps = ("catalog", "build", "ut-python", "ut-cpp")
        for version, stages, valid in (
            (1, ("catalog", "reproduction", *steps[1:]), True),
            (1, steps, False),
            (2, steps, True),
            (2, ("catalog", "reproduction", *steps[1:]), False),
            (2, steps[1:], False),
            (3, steps, False),
        ):
            with self.subTest(version=version, stages=stages):
                record = {**manifest, "schema_version": version,
                          "steps": [{"id": name, **passed} for name in stages]}
                evidence = {**files, "verification.json": json.dumps(record).encode()}
                expected = ((passed, passed, 10, 1) if valid else
                            ({"status": "error", "exit_code": 1}, {"status": "skipped", "exit_code": None}, 0, 0))
                self.assertEqual(ci_relay_receiver.phase_outcomes(evidence, self.sha, 0), expected)

    def test_phase_status_description_identifies_build_and_verification(self):
        description = ci_pr_relay.status_description({
            **self.receipt, "version": 2, "offline_tests": 0, "ctest_passed": 0,
            "phases": {"build": {"status": "failed", "exit_code": 2},
                       "verify": {"status": "skipped", "exit_code": None}},
        })
        self.assertEqual(description, "v2 build=failed verify=skipped offline=0 ctest=0")

    def test_workflow_reports_both_phases_from_one_status(self):
        publisher = {"id": ci_pr_relay.OWNER_ID}
        approval = f"https://github.com/{ci_relay.SOURCE_REPO}/pull/{self.pr_number}#issuecomment-{self.comment_id}"
        event = {
            "repository": {"full_name": ci_relay.SOURCE_REPO}, "sender": publisher, "sha": self.sha,
            "context": "tiantiyun/core", "state": "success", "target_url": approval,
            "description": "v2 build=passed verify=passed offline=5 ctest=2",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            event_path, output, summary = (path / name for name in ("event.json", "output", "summary"))
            event_path.write_text(json.dumps(event))
            env = dict(os.environ, GITHUB_EVENT_PATH=str(event_path), GITHUB_EVENT_NAME="status",
                       GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(summary))
            for stage in ("build", "verify"):
                result = subprocess.run([sys.executable, "-B", WORKFLOW_REPORTER, stage], env=env, capture_output=True,
                                        text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                if stage == "build":
                    env["TIANTIYUN_RESULT"] = output.read_text().strip().removeprefix("result=")
            self.assertEqual(summary.read_text().count(approval), 2)
            self.assertIn("Offline tests | 5", summary.read_text())

            event_path.write_text(json.dumps({**event, "sender": {"id": ci_pr_relay.OWNER_ID + 1}}))
            result = subprocess.run([sys.executable, "-B", WORKFLOW_REPORTER, "build"], env=env, capture_output=True,
                                    text=True, timeout=10)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("unexpected status publisher", result.stderr)

    def test_pr_preview_reads_status_list_with_creator(self):
        script = runpy.run_path(str(WORKFLOW_REPORTER))
        status = {
            "context": "tiantiyun/core", "state": "success", "creator": {"id": ci_pr_relay.OWNER_ID},
            "description": "v2 build=passed verify=passed offline=5 ctest=2",
            "target_url": f"https://github.com/{ci_relay.SOURCE_REPO}/pull/{self.pr_number}"
                          f"#issuecomment-{self.comment_id}",
        }

        def read_statuses(fetch, **_kwargs):
            self.assertEqual(fetch.full_url, f"{ci_pr_relay.API_REPO}/commits/{self.sha}/statuses?per_page=100")
            return io.BytesIO(json.dumps([status]).encode())

        with patch("urllib.request.urlopen", side_effect=read_statuses):
            result = script["wait_for_status"](self.sha, self.pr_number, "unit_test_token")
        self.assertEqual(result["sha"], self.sha)
        self.assertEqual(result["target_url"], status["target_url"])

    def test_writeback_posts_terminal_status_on_receipt_sha(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory)
            token_file = state_dir / "token"
            token_file.write_text("unit_test_token\n")
            token_file.chmod(0o400)
            for receipt, expected_state in (
                (self.receipt, "success"),
                ({**self.receipt, "status": "failed", "exit_code": 5}, "failure"),
            ):
                marker = state_dir / expected_state

                def response(path, *, token, body=None):
                    self.assertEqual(token, "unit_test_token")
                    if body is None:
                        self.assertEqual(path, f"/commits/{self.sha}/status")
                        return {"sha": self.sha, "statuses": []}
                    self.assertEqual(path, f"/statuses/{self.sha}")
                    self.assertEqual(body["state"], expected_state)
                    self.assertEqual(body["context"], "tiantiyun/core")
                    self.assertEqual(body["target_url"], "https://github.com/CheYulin/RPCBenchmark/"
                                                        f"pull/{self.pr_number}#issuecomment-{self.comment_id}")
                    return body

                with self.subTest(expected_state=expected_state), \
                     patch.object(ci_pr_relay, "github", side_effect=response) as github:
                    ci_pr_relay.publish_status(token_file, self.pr_number, receipt, marker)
                    self.assertEqual(json.loads(marker.read_text())["state"], expected_state)
                    ci_pr_relay.publish_status(token_file, self.pr_number, receipt, marker)
                    self.assertEqual(github.call_count, 2)

    def test_writeback_reconciles_status_already_posted(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "status.json"
            status = {
                "context": "tiantiyun/core", "state": "success",
                "description": "Core passed: 5 offline, 2 CTest",
                "target_url": f"https://github.com/CheYulin/RPCBenchmark/pull/{self.pr_number}"
                              f"#issuecomment-{self.comment_id}",
            }
            with patch.object(ci_pr_relay, "read_status_token", return_value="unit_test_token"), \
                 patch.object(ci_pr_relay, "github", return_value={"sha": self.sha, "statuses": [status]}) as github:
                ci_pr_relay.publish_status(None, self.pr_number, self.receipt, marker)
                github.assert_called_once_with(f"/commits/{self.sha}/status", token="unit_test_token")
            self.assertEqual(json.loads(marker.read_text()), status)

    def test_writeback_failure_preserves_receipt_for_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory)
            token_file = state_dir / "token"
            args = argparse.Namespace(
                state_dir=state_dir, pr_number=self.pr_number, comment_id=self.comment_id, ssh_config=None,
                status_token_file=token_file,
            )
            receipt_path = state_dir / f"{self.comment_id}.json"
            failure = HTTPError(None, 403, "private test error", None, None)

            def rejected_status(*_args, **_kwargs):
                self.assertEqual(json.loads(receipt_path.read_text()), self.receipt)
                raise failure

            with patch.object(ci_pr_relay, "approved_sha", return_value=self.sha) as approval, \
                 patch.object(ci_pr_relay, "owner_approval_sha", return_value=self.sha) as old_approval, \
                 patch.object(ci_pr_relay, "make_bundle", return_value=b"bundle") as bundle, \
                 patch.object(ci_pr_relay, "send_bundle", return_value=self.receipt) as send, \
                 patch.object(ci_pr_relay, "read_status_token", return_value="unit_test_token"), \
                 patch.object(ci_pr_relay, "github", side_effect=rejected_status), patch("builtins.print"):
                with self.assertRaisesRegex(ValueError, r"HTTP 403.*Saved receipt"):
                    ci_pr_relay.relay(args)
                with patch.object(ci_pr_relay, "github", side_effect=HTTPError(None, 503, "", None, None)):
                    with self.assertRaisesRegex(ConnectionError, "HTTP 503"):
                        ci_pr_relay.relay(args)
                with patch.object(ci_pr_relay, "publish_status") as publish:
                    self.assertEqual(ci_pr_relay.relay(args), 0)
                    publish.assert_called_once()
                self.assertEqual(approval.call_count, 2)
                self.assertEqual(old_approval.call_count, 2)
                self.assertFalse(list(state_dir.glob("*.bundle")))
                bundle.assert_called_once()
                send.assert_called_once()

    def test_rejects_unprotected_and_symlinked_token_files(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory)
            token_file = state_dir / "token"
            token_file.write_text("unit_test_token")
            token_file.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "private file"):
                ci_pr_relay.read_status_token(token_file)
            token_file.chmod(0o600)
            symlink = state_dir / "link"
            symlink.symlink_to(token_file)
            with self.assertRaises(OSError):
                ci_pr_relay.read_status_token(symlink)


if __name__ == "__main__":
    unittest.main()
