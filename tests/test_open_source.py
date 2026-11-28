import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import open_source as oss  # noqa: E402

SEARCH = json.loads((ROOT / "tests" / "fixtures" / "pr_search.json").read_text(encoding="utf-8"))


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.records = {r["number"]: r for r in map(oss.to_record, SEARCH["items"])}

    def test_status_of_each_kind_of_pull_request(self):
        self.assertEqual(self.records[22249]["status"], "open")
        self.assertEqual(self.records[315]["status"], "merged")
        self.assertEqual(self.records[260]["status"], "closed")
        self.assertEqual(self.records[77]["status"], "draft")

    def test_repo_comes_from_the_api_url(self):
        self.assertEqual(self.records[22249]["repo"], "Lightning-AI/pytorch-lightning")

    def test_only_dates_are_kept_so_the_file_changes_only_with_the_status(self):
        r = self.records[315]
        self.assertEqual((r["opened"], r["merged"]), ("2025-04-29", "2025-05-05"))
        self.assertEqual(set(r), {"repo", "number", "title", "url", "status", "opened", "merged"})


class CollectTest(unittest.TestCase):
    def test_query_skips_my_own_repos_and_results_are_sorted(self):
        with mock.patch.object(oss, "search", return_value=SEARCH["items"]) as search:
            records = oss.collect("msenthi7")
        search.assert_called_once_with("is:pr author:msenthi7 -user:msenthi7")
        keys = [(r["repo"].lower(), r["number"]) for r in records]
        self.assertEqual(keys, sorted(keys))

    def test_issues_without_a_pull_request_are_ignored(self):
        issue = dict(SEARCH["items"][0], number=1)
        del issue["pull_request"]
        with mock.patch.object(oss, "search", return_value=[issue]):
            self.assertEqual(oss.collect("msenthi7"), [])

    def test_github_being_down_keeps_the_saved_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "open_source.json"
            path.write_text("[]\n", encoding="utf-8")
            with mock.patch.object(oss, "DATA", path), mock.patch.object(oss, "ROOT", Path(d)), \
                    mock.patch.object(oss, "search", side_effect=urllib.error.URLError("offline")), \
                    mock.patch.object(sys, "argv", ["open_source.py", "--user", "msenthi7"]):
                oss.main()
            self.assertEqual(path.read_text(encoding="utf-8"), "[]\n")


if __name__ == "__main__":
    unittest.main()
