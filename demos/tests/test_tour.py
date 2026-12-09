"""Tests for make_tour: the tour reads only the demo's git history, shows growth step by step, links resolve, no script, no machine paths, and it refuses bad inputs."""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMOS = HERE.parent
REPO = DEMOS.parent
sys.path.insert(0, str(DEMOS))
sys.path.insert(0, str(HERE))
import make_demo as M  # noqa: E402
import make_tour as T  # noqa: E402

TMP = Path(tempfile.mkdtemp())


class Tour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = M.make("b", TMP / "demo-b")
        cls.out = T.build(cls.demo, TMP / "tour-b", REPO / "kit", False)
        cls.page = (cls.out / "index.html").read_text()
        cls.manifest = json.loads((cls.demo / ".demo-manifest.json").read_text())

    def test_every_episode_has_a_titled_section_with_its_story(self):
        for ep in self.manifest["episodes"]:
            self.assertIn(f"Step {ep['id']}: {ep['title']}", self.page)
            self.assertTrue(ep["story"])
            self.assertIn(ep["story"].split(".")[0][:40].replace("`", ""), self.page.replace("`", ""))

    def test_growth_table_never_shrinks_and_ends_with_the_demos_totals(self):
        nums = [(T.numbers(self.demo, c["hash"])) for c in T.history(self.demo)]
        for key in ("log_rows", "task_docs", "calls"):
            seq = [n[key] for n in nums]
            self.assertEqual(seq, sorted(seq), key)
        self.assertEqual(nums[-1]["log_rows"], 4)
        self.assertEqual(nums[-1]["task_docs"], 4)
        self.assertGreater(nums[-1]["calls"], 0)

    def test_usage_grows_step_by_step_not_only_at_the_end(self):
        eps = self.manifest["episodes"]
        calls = [T.numbers(self.demo, T.history(self.demo)[[c["short"] for c in T.history(self.demo)].index(next(iter(e["commits"])))]["hash"])["calls"] for e in eps]
        self.assertTrue(all(calls[i] < calls[i + 1] for i in range(len(calls) - 1)), calls)

    def test_new_log_rows_and_task_docs_are_quoted_from_the_commits(self):
        self.assertIn("New LOG rows", self.page)
        self.assertIn("Task doc: ", self.page)
        self.assertIn("task:2026-02-02-core-summary", self.page)

    def test_the_first_page_has_the_growth_table_unlinked_then_the_viewer_frame_then_collapsed_details(self):
        i_table, i_frame, i_details = self.page.index("How the project grows"), self.page.index("<iframe"), self.page.index("Details, step by step")
        self.assertLess(i_table, i_frame)
        self.assertLess(i_frame, i_details)
        table = self.page[i_table:self.page.index("</table>", i_table)]
        self.assertNotIn("<a ", table)
        self.assertIn('id="vprev"', self.page)
        self.assertIn('id="vnext"', self.page)
        self.assertNotIn("<details class=\"stepd\" open", self.page)
        self.assertEqual(self.page.count('<details class="stepd"'), len(re.findall(r'<section class="step"', self.page)))

    def test_the_growth_table_output_tokens_match_the_viewer_overview_at_each_step(self):
        for st in sorted(self.out.glob("step-*")):
            n = int(st.name.split("-")[1])
            viewer = re.search(r'<div class="n">([\d,]+)</div><div class="l">output tokens', (st / "index.html").read_text())
            row = re.search(rf'<tr data-step="{n}">(.*?)</tr>', self.page, re.S)
            cells = re.findall(r"<td[^>]*>([^<]*)</td>", row.group(1))
            self.assertEqual(cells[5], viewer.group(1), st.name)               # Output tokens column; the next column is input and cache
        self.assertIn("Output tokens", self.page)
        self.assertIn("Input and cache tokens", self.page)

    def test_viewer_exports_exist_for_each_step_and_every_local_link_resolves(self):
        steps = sorted(self.out.glob("step-*"))
        self.assertGreaterEqual(len(steps), 5)
        for d in steps:
            self.assertTrue((d / "index.html").is_file(), d)
        for page in [self.out / "index.html"] + [f for d in steps for f in d.glob("*.html")]:
            for href in re.findall(r'href="([^"#]+)"', page.read_text()):
                if href.startswith(("http:", "https:", "mailto:")):
                    continue
                self.assertTrue((page.parent / href).exists(), f"{page.name} -> {href}")

    def test_the_tour_page_has_only_inline_script_no_machine_paths_and_says_the_usage_is_synthetic(self):
        scripts = re.findall(r"<script[^>]*>", self.page.lower())
        self.assertEqual(len(scripts), 2)                           # the step data and the arrows: both inline
        self.assertTrue(all("src=" not in t for t in scripts), scripts)
        for js in re.findall(r"<script[^>]*>(.*?)</script>", self.page, re.S):
            self.assertNotIn("http", js)
        self.assertEqual([p.name for p in self.out.glob("step-*/*.js")], [])
        for page in [self.out / "index.html"] + list(self.out.glob("step-*/*.html")):
            t = page.read_text()
            self.assertNotIn(str(TMP), t, page.name)
            self.assertNotIn("/Users/", t, page.name)
        self.assertIn("synthetic", self.page)

    def test_refuses_a_non_demo_a_nonempty_output_and_an_output_inside_the_repo(self):
        with self.assertRaises(T.TourError):
            T.build(TMP, TMP / "t1", REPO / "kit", False)
        with self.assertRaises(T.TourError):
            T.build(self.demo, self.out, REPO / "kit", False)
        with self.assertRaises(T.TourError):
            T.build(self.demo, REPO / "tour-out", REPO / "kit", False)
        self.assertFalse((REPO / "tour-out").exists())

    def test_the_demo_repo_is_not_changed_by_a_tour(self):
        import subprocess
        before = subprocess.run(["git", "-C", str(self.demo), "status", "--porcelain"], capture_output=True, text=True).stdout
        T.build(self.demo, TMP / "tour-b2", REPO / "kit", False)
        after = subprocess.run(["git", "-C", str(self.demo), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual((before, after), ("", ""))


class TourOfARetrofit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = M.make("c", TMP / "demo-c")
        cls.out = T.build(cls.demo, TMP / "tour-c", REPO / "kit", False)
        cls.page = (cls.out / "index.html").read_text()

    def test_the_history_before_the_kit_is_one_step_and_the_adoption_steps_follow(self):
        self.assertIn("Before the kit", self.page)
        self.assertIn("21 commit(s)", self.page)
        for title in ("Install the kit on a branch", "Approve the touch points", "Backfill the LOG from git history", "The first task under the kit"):
            self.assertIn(title, self.page)

    def test_the_log_count_that_restarts_at_the_install_is_explained_under_the_table(self):
        self.assertIn("Before the kit this project kept its own LOG (8 rows)", self.page)
        self.assertLess(self.page.index("Before the kit this project kept its own LOG"), self.page.index("<iframe") if "<iframe" in self.page else len(self.page))

    def test_files_the_kit_changed_after_approval_are_shown_apart_from_its_own_files(self):
        self.assertIn("Your files, changed with approval", self.page)
        i = self.page.index("Approve the touch points", self.page.index("<section"))
        section = self.page[i:self.page.index("</section>", i)]
        for touched in ("AGENTS.md", ".githooks/pre-commit", ".claude/settings.json"):
            self.assertIn(touched, section)

    def test_the_backfilled_rows_and_the_origin_row_are_quoted_and_the_queue_template_row_is_not_counted(self):
        self.assertIn("#origin", self.page)
        self.assertIn("inferred:", self.page)
        before = T.numbers(self.demo, T.history(self.demo)[-5]["hash"])
        self.assertEqual((before["queue_open"], before["queue_done"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
