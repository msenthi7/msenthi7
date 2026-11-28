import json
import math
import shutil
import sys
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build  # noqa: E402

PROFILE = tomllib.loads((ROOT / "profile.toml").read_text(encoding="utf-8"))


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        shutil.copy(ROOT / "profile.toml", self.tmp / "profile.toml")

    def test_every_figure_is_valid_svg_in_both_themes(self):
        written = build.build(self.tmp)
        svgs = [p for p in written if p.suffix == ".svg"]
        self.assertEqual(len(svgs), 6)
        for path in svgs:
            ET.parse(path)  # raises on malformed XML

    def test_output_is_deterministic(self):
        first = {p.name: p.read_bytes() for p in build.build(self.tmp)}
        second = {p.name: p.read_bytes() for p in build.build(self.tmp)}
        self.assertEqual(first, second)

    def test_readme_has_every_section(self):
        build.build(self.tmp)
        readme = (self.tmp / "README.md").read_text(encoding="utf-8")
        for heading in ("## About me", "## Tech stack", "## Projects", "## Open source", "## What I work with",
                        "## How I build AI tools",
                        "## My learning curve", "## Research, publications & talks", "## This week"):
            self.assertIn(heading, readme)

    def test_notebook_entries_are_rendered_escaped(self):
        (self.tmp / "data").mkdir()
        entry = {"week": "2026-W43", "date": "2026-10-19", "headline": "<script>x</script>", "body": "ok",
                 "repos": ["ClaudeHack"], "writer": "deterministic", "attempts": 0}
        (self.tmp / "data" / "notebook.json").write_text(json.dumps([entry]), encoding="utf-8")
        build.build(self.tmp)
        readme = (self.tmp / "README.md").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", readme)
        self.assertNotIn("<script>", readme)


class PlaygroundDataTest(unittest.TestCase):
    def setUp(self):
        self.data = build.site_data(PROFILE)

    def test_every_prompt_has_sampled_slots_with_ranked_probabilities(self):
        for prompt in self.data["prompts"]:
            slots = [t for t in prompt["tokens"] if "options" in t]
            self.assertTrue(slots, prompt["prompt"])
            for slot in slots:
                probs = [p for _, p in slot["options"]]
                self.assertEqual(probs, sorted(probs, reverse=True))

    def test_attention_evidence_matches_counts(self):
        att = self.data["attention"]
        for i, row in enumerate(att["counts"]):
            for j, n in enumerate(row):
                self.assertEqual(len(att["evidence"].get(f"{i},{j}", [])), n)

    def test_markdown_is_escaped_before_it_becomes_html(self):
        self.assertEqual(build.md_html("<b>x</b> **y** [z](https://e.com)"),
                         '&lt;b&gt;x&lt;/b&gt; <strong>y</strong> <a href="https://e.com">z</a>')


def pr(repo="Lightning-AI/pytorch-lightning", number=22249, status="open", title="Fix a thing", opened="2026-11-28",
       merged=""):
    return {"repo": repo, "number": number, "title": title, "url": f"https://github.com/{repo}/pull/{number}",
            "status": status, "opened": opened, "merged": merged}


class OpenSourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        shutil.copy(ROOT / "profile.toml", self.tmp / "profile.toml")

    def build_with(self, fetched):
        (self.tmp / "data").mkdir(exist_ok=True)
        (self.tmp / "data" / "open_source.json").write_text(json.dumps(fetched), encoding="utf-8")
        build.build(self.tmp)
        return (self.tmp / "README.md").read_text(encoding="utf-8")

    def test_falls_back_to_profile_toml_without_fetched_data(self):
        entries = build.open_source(PROFILE)
        self.assertEqual([(e["repo"], e["number"]) for e in entries],
                         [(n["repo"], n["number"]) for n in PROFILE["open_source"]["prs"]])
        build.build(self.tmp)
        readme = (self.tmp / "README.md").read_text(encoding="utf-8")
        self.assertIn("pytorch-lightning/pull/22249", readme)

    def test_merged_status_from_github_wins_and_shows(self):
        readme = self.build_with([pr(status="merged", merged="2026-12-03")])
        self.assertIn("1 so far (1 merged)", readme)
        self.assertIn('alt="merged"', readme)
        self.assertNotIn('alt="in review"', readme)

    def test_profile_toml_adds_summary_issue_and_cleaner_title(self):
        entry, = build.open_source(PROFILE, [pr(title="Fix save_last... rel\u2026")])
        note = PROFILE["open_source"]["prs"][0]
        self.assertEqual(entry["title"], note["title"])
        self.assertEqual(entry["summary"], note["summary"])
        self.assertTrue(entry["issue_url"].endswith(f"/issues/{note['issue']}"))

    def test_new_prs_appear_without_touching_profile_toml(self):
        entries = build.open_source(PROFILE, [pr(), pr(repo="sktime/sktime", number=9000, title="Add a test")])
        self.assertIn(("sktime/sktime", 9000), [(e["repo"], e["number"]) for e in entries])

    def test_closed_skipped_and_own_repos_are_left_out(self):
        fetched = [pr(), pr(repo="someone/else", number=1, status="closed"),
                   pr(repo="gpsaggese/tutorials", number=315, status="merged", merged="2025-05-05"),
                   pr(repo="msenthi7/ClaudeHack", number=2)]
        self.assertEqual([e["repo"] for e in build.open_source(PROFILE, fetched)], ["Lightning-AI/pytorch-lightning"])

    def test_merged_listed_first_then_in_review_then_draft(self):
        fetched = [pr(repo="a/draft", number=1, status="draft"), pr(),
                   pr(repo="b/old", number=2, status="merged", merged="2026-01-01"),
                   pr(repo="c/new", number=3, status="merged", merged="2026-06-01")]
        self.assertEqual([e["repo"] for e in build.open_source(PROFILE, fetched)],
                         ["c/new", "b/old", "Lightning-AI/pytorch-lightning", "a/draft"])

    def test_titles_from_github_are_escaped_for_the_table(self):
        readme = self.build_with([pr(repo="x/y", number=5, title="<script>a</script> | [link](https://e.com)")])
        self.assertIn("&lt;script&gt;", readme)
        self.assertNotIn("<script>", readme)
        self.assertIn("\\| \\[link\\]", readme)

    def test_nothing_to_show(self):
        empty = json.loads(json.dumps(PROFILE))
        empty["open_source"] = {}
        self.assertIn("Nothing here yet", build.render_open_source(build.open_source(empty)))
        self.assertEqual(build.site_data(empty)["open_source"], [])

    def test_unknown_status_in_profile_is_rejected(self):
        bad = json.loads(json.dumps(PROFILE))
        bad["open_source"]["prs"][0]["status"] = "approved"
        with self.assertRaises(SystemExit):
            build.open_source(bad)

    def test_playground_gets_the_list_and_can_search_it(self):
        data = build.site_data(PROFILE, build.open_source(PROFILE, [pr(status="merged", merged="2026-12-03")]))
        self.assertEqual(data["open_source"][0]["label"], "merged")
        self.assertTrue(any(c["source"].startswith("Open source ·") for c in data["chunks"]))


class AttentionTest(unittest.TestCase):
    def test_rows_are_probability_distributions(self):
        _, _, matrix, _ = build.attention_matrix(PROFILE)
        for row in matrix:
            self.assertTrue(math.isclose(sum(row), 1.0))

    def test_unknown_method_tag_is_rejected(self):
        bad = json.loads(json.dumps(PROFILE))
        bad["projects"][0]["uses"].append("telepathy")
        with self.assertRaises(SystemExit):
            build.attention_matrix(bad)


class HeroTest(unittest.TestCase):
    def test_sampled_tokens_carry_their_alternatives(self):
        tokens = build.tokenize("I {build|ship} things.")
        self.assertEqual([t.text for t in tokens], ["I", " build", " things", "."])
        self.assertEqual(tokens[1].alternatives, ["ship"])

    def test_candidate_probabilities_are_ranked_and_sum_below_one(self):
        probs = build.candidate_probs("seed", 3)
        self.assertEqual(probs, sorted(probs, reverse=True))
        self.assertLessEqual(sum(probs), 1.0)


if __name__ == "__main__":
    unittest.main()
