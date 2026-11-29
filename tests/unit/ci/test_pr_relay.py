import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from rpcbench import ci_pr_relay, ci_pr_watch, ci_relay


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
                with patch.object(ci_pr_relay, "publish_status") as publish:
                    self.assertEqual(ci_pr_relay.relay(args), 0)
                    publish.assert_called_once()
                self.assertEqual(approval.call_count, 2)
                old_approval.assert_called_once()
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
