"""Tests for the deterministic backfill drafts: clustering, areas, trimming, skipping bookkeeping commits, and the safe `accept`."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import backfill as B  # noqa: E402

LOG = "# Log\n\n| Date | Area | What | Pointer |\n|---|---|---|---|\n| 2026-03-01 | `kit` | existing newest row | task:x |\n"


class Repo(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()).resolve()
        for c in (["init", "-q"], ["config", "user.name", "Dev"], ["config", "user.email", "d@x"]):
            subprocess.run(["git", "-C", str(self.t), *c], check=True, capture_output=True)

    def commit(self, day, subject, files, hour="10"):
        for f in files:
            p = self.t / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(p.read_text() + subject + "\n" if p.exists() else subject + "\n")
        env = dict(os.environ, GIT_AUTHOR_DATE=f"{day}T{hour}:00:00", GIT_COMMITTER_DATE=f"{day}T{hour}:00:00")
        subprocess.run(["git", "-C", str(self.t), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.t), "commit", "-q", "-m", subject], check=True, capture_output=True, env=env)

    def rows(self):
        text, n, trimmed = B.draft(self.t)
        return text, n, trimmed


class Draft(Repo):
    def test_clusters_by_day_and_area_and_counts_extra_commits(self):
        self.commit("2026-01-02", "Add parser", ["src/a.py"], "09")
        self.commit("2026-01-02", "Fix parser edge case", ["src/b.py"], "11")
        self.commit("2026-01-02", "Write the docs", ["docs/x.md"], "12")
        self.commit("2026-01-03", "Another day", ["src/c.py"])
        text, n, _ = self.rows()
        self.assertEqual(n, 3)
        self.assertIn("| 2026-01-02 | `src` | Add parser (+1 more commits) | inferred:", text)
        self.assertIn("| 2026-01-02 | `docs` | Write the docs |", text)
        self.assertIn("| 2026-01-03 | `src` | Another day |", text)

    def test_areas_come_from_config_with_the_longest_prefix(self):
        (self.t / "collab.toml").write_text('[areas]\n"src/" = "code"\n"src/api/" = "api"\n')
        self.commit("2025-12-31", "Config", [])          # git add -A picks up the file written above
        self.commit("2026-01-02", "Core", ["src/core.py"])
        self.commit("2026-01-03", "Endpoint", ["src/api/x.py"])
        text, _, _ = self.rows()
        self.assertIn("`code` | Core", text)
        self.assertIn("`api` | Endpoint", text)

    def test_bookkeeping_only_commits_are_skipped(self):
        self.commit("2026-01-02", "Real work", ["src/a.py"])
        self.commit("2026-01-02", "Log it", ["plan/LOG.md", "plan/usage/2026-01_dev.csv"])
        text, n, _ = self.rows()
        self.assertEqual(n, 1)
        self.assertNotIn("Log it", text.split("<!--")[0])

    def test_long_subjects_are_cut_at_a_word_and_flagged_and_every_row_fits(self):
        self.commit("2026-01-02", "Implement the new incremental ingestion pipeline with watermark handling retries and a very long explanation of why", ["src/a.py"])
        text, _, trimmed = self.rows()
        self.assertEqual(trimmed, 1)
        row = [l for l in text.splitlines() if l.startswith("- [ ] |")][0]
        self.assertIn("[trimmed]", row)
        body = row[len("- [ ] "):].replace("  [trimmed]", "")
        self.assertLessEqual(len(body), 150)
        self.assertNotIn("...", body)
        self.assertTrue(body.split("|")[3].strip())                                                      # never empty

    def test_rows_already_in_the_log_are_not_drafted_again(self):
        self.commit("2026-01-02", "First", ["src/a.py"])
        h = subprocess.run(["git", "-C", str(self.t), "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True).stdout.strip()
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG + f"| 2026-01-02 | `src` | First | inferred:{h} |\n")
        self.commit("2026-01-04", "Second", ["src/b.py"])
        text, n, _ = self.rows()
        self.assertEqual(n, 1)
        self.assertIn("Second", text)

    def test_a_tie_between_areas_prefers_a_real_area_over_root(self):
        self.commit("2026-01-02", "Mixed", ["README.md", "src/a.py"])
        self.assertIn("`src` | Mixed", self.rows()[0])

    def test_since_and_until_limit_the_range(self):
        self.commit("2026-01-02", "Early", ["src/a.py"])
        self.commit("2026-02-10", "Late", ["src/b.py"])
        self.assertEqual(B.draft(self.t, since="2026-02-01")[1], 1)
        self.assertEqual(B.draft(self.t, until="2026-01-31")[1], 1)


class Accept(Repo):
    def setUp(self):
        super().setUp()
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG)
        self.review = self.t / "drafts.md"

    def test_accepted_rows_go_before_the_existing_ones_in_date_order(self):
        self.review.write_text("- [x] | 2026-01-05 | `src` | later one | inferred:bbb1111 |\n- [ ] | 2026-01-04 | `src` | not accepted | inferred:ccc2222 |\n"
                               "- [X] | 2026-01-02 | `src` | earlier one  | inferred:aaa0000 |  [trimmed]\n")
        rc, msg = B.accept(self.t, self.review)
        self.assertEqual(rc, 0, msg)
        rows = [l for l in (self.t / "plan/LOG.md").read_text().splitlines() if l.startswith("| 2026")]
        self.assertEqual([r.split("|")[1].strip() for r in rows], ["2026-01-02", "2026-01-05", "2026-03-01"])
        self.assertNotIn("not accepted", (self.t / "plan/LOG.md").read_text())
        self.assertNotIn("[trimmed]", (self.t / "plan/LOG.md").read_text())

    def test_refuses_rows_that_do_not_predate_the_log_or_fail_lint_or_are_missing(self):
        before = (self.t / "plan/LOG.md").read_text()
        self.review.write_text("- [x] | 2026-04-01 | `src` | too new | inferred:aaa0000 |\n")
        self.assertEqual(B.accept(self.t, self.review)[0], 1)
        self.review.write_text("- [x] | 2026-01-01 | `src` | " + "x" * 200 + " | inferred:aaa0000 |\n")
        rc, msg = B.accept(self.t, self.review)
        self.assertEqual(rc, 1)
        self.assertIn("characters", msg)
        self.review.write_text("- [ ] | 2026-01-01 | `src` | nothing marked | inferred:aaa0000 |\n")
        self.assertEqual(B.accept(self.t, self.review)[0], 1)
        self.assertEqual((self.t / "plan/LOG.md").read_text(), before)

    def test_draft_command_does_not_overwrite_an_existing_review_file(self):
        self.commit("2026-01-02", "Work", ["src/a.py"])
        env = dict(os.environ, COLLAB_ROOT=str(self.t))
        cmd = [sys.executable, os.path.join(os.path.dirname(__file__), "..", "tools", "backfill.py"), "draft", "--out", str(self.review)]
        self.assertEqual(subprocess.run(cmd, env=env, capture_output=True, text=True).returncode, 0)
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not overwriting", r.stderr)


if __name__ == "__main__":
    unittest.main()
