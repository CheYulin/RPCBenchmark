import argparse
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
            )
            with patch.object(ci_pr_watch, "github", return_value=[self.comment]), \
                 patch.object(ci_pr_watch.subprocess, "run") as run, patch("builtins.print"):
                run.return_value.returncode = 0
                self.assertEqual(ci_pr_watch.poll(args), 0)
                self.assertIsNone(ci_pr_watch.poll(args))
                run.assert_called_once()

    def test_ambiguous_send_requires_reconciliation(self):
        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(
                state_dir=Path(directory), pr_number=self.pr_number, comment_id=self.comment_id, ssh_config=None,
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


if __name__ == "__main__":
    unittest.main()
