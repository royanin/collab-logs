"""Tests for the deterministic backfill drafts: clustering, areas, trimming, skipping bookkeeping commits, and the safe `accept`."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import backfill as B  # noqa: E402
import lint_log  # noqa: E402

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


class SkipLoggedDays(Repo):
    def log_with(self, *rows):
        (self.t / "plan").mkdir(exist_ok=True)
        (self.t / "plan/LOG.md").write_text(LOG + "".join(f"| {d} | `x` | hand-written | task:t |\n" for d in rows))

    def test_days_that_already_have_a_row_are_counted_and_left_out_on_request(self):
        self.commit("2026-01-02", "Work on day one", ["src/a.py"])
        self.commit("2026-01-03", "Work on day two", ["src/b.py"])
        self.commit("2026-01-04", "Work on day three", ["src/c.py"])
        self.log_with("2026-01-03")
        text, n, _, on_logged = B.draft_plus(self.t)
        self.assertEqual((n, on_logged), (3, 1))
        text, n, _, on_logged = B.draft_plus(self.t, skip_logged_days=True)
        self.assertEqual((n, on_logged), (2, 1))
        self.assertNotIn("Work on day two", text)
        self.assertIn("Work on day one", text)
        self.assertEqual(B.draft(self.t, skip_logged_days=True)[1], 2)

    def test_a_date_range_row_covers_both_days_and_a_month_heading_covers_none(self):
        self.assertEqual(B.logged_days("| 2026-09-08/09 | a | b | c |\n### 2026-10\n| 2026-10-01 | a | b | c |\n"), {"2026-09-08", "2026-09-09", "2026-10-01"})

    def test_command_line_flag_and_hints(self):
        self.commit("2026-01-02", "Work", ["src/a.py"])
        self.log_with("2026-01-02")
        import io
        from contextlib import redirect_stderr, redirect_stdout
        old = os.environ.get("COLLAB_ROOT")
        os.environ["COLLAB_ROOT"] = str(self.t)
        self.addCleanup(lambda: os.environ.pop("COLLAB_ROOT") if old is None else os.environ.__setitem__("COLLAB_ROOT", old))
        for flags, expect in (([], "--skip-logged-days"), (["--skip-logged-days"], "left out because their day already has a LOG row")):
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = B.main(["draft", "--out", str(self.t / f"d{len(flags)}.md")] + flags)
            self.assertEqual(rc, 0)
            self.assertIn(expect, out.getvalue())


class KitCommits(Repo):
    def test_a_commit_of_draft_files_and_collab_toml_alone_is_bookkeeping_but_mixed_with_source_it_is_work(self):
        self.commit("2026-01-02", "Real work", ["src/a.py"])
        (self.t / "collab.toml").write_text('project = "x"\n')
        self.commit("2026-01-03", "Harvest the own log", ["plan/tasks/2026-01-03_harvest_drafts.md", "plan/tasks/2026-01-03_backfill_drafts.md"])
        (self.t / "collab.toml").write_text('project = "y"\n')
        self.commit("2026-01-04", "Tune collab.toml and the code", ["src/b.py"])
        text, n, _ = self.rows()
        self.assertEqual(n, 2)
        self.assertNotIn("Harvest the own log", "".join(l for l in text.splitlines() if l.startswith("- [ ] |")))
        self.assertIn("Tune collab.toml and the code", text)

    def test_commits_that_only_install_or_approve_the_kit_are_not_drafted_but_real_edits_to_the_same_files_are(self):
        self.commit("2026-01-02", "Real work", ["src/a.py"])
        (self.t / "docs/collab").mkdir(parents=True)
        (self.t / "docs/collab/MANIFEST").write_text("abc  collab/task.py\nabc  docs/collab/PROTOCOL.md\nabc  AGENTS.md#collab-block\n")
        self.commit("2026-01-03", "Install the kit", ["collab/task.py", "docs/collab/PROTOCOL.md", "docs/collab/MANIFEST"])
        self.commit("2026-01-04", "Apply the touch points", ["AGENTS.md", ".githooks/pre-commit", "docs/collab/adoption_approvals.md"])
        self.commit("2026-01-05", "Update the agent notes", ["AGENTS.md"])                 # a project edit to a touch-point file: still project work
        self.commit("2026-01-06", "Mixed: kit file and source", ["collab/task.py", "src/b.py"])
        text, n, _ = self.rows()
        rows = [l for l in text.splitlines() if l.startswith("- [ ] |")]
        self.assertEqual(n, 3)
        self.assertEqual(len(rows), 3)
        for kept in ("Real work", "Update the agent notes", "Mixed: kit file and source"):
            self.assertTrue(any(kept in r for r in rows), kept)
        for skipped in ("Install the kit", "Apply the touch points"):
            self.assertFalse(any(skipped in r for r in rows), skipped)


class Origin(Repo):
    def first(self, subject, files):
        self.commit("2026-01-02", subject, files)

    def test_an_import_looking_first_commit_gets_an_origin_row(self):
        self.first("Import the project from the old repo", ["src/a.py"])
        self.commit("2026-01-03", "Real work", ["src/b.py"])
        text, n, _ = self.rows()
        self.assertEqual(n, 3)                         # origin row, the import commit's own row, the work
        origin = [l for l in text.splitlines() if "#origin" in l][0]
        self.assertTrue(origin.startswith("- [ ] | 2026-01-02 | `meta` | History before this repo is not in git"))
        self.assertLessEqual(len(origin) - len("- [ ] "), 150)
        self.assertIn("<!-- origin of this repo: the first commit is", text)

    def test_a_first_commit_with_many_files_counts_as_an_import(self):
        self.first("Add everything", [f"src/f{i}.py" for i in range(25)])
        self.assertIn("#origin", self.rows()[0])

    def test_an_ordinary_first_commit_gets_no_origin_row(self):
        self.first("Start the project", ["src/a.py"])
        self.assertNotIn("#origin", self.rows()[0])

    def test_no_origin_row_with_a_since_window_or_once_one_is_in_the_log(self):
        self.first("Initial import", ["src/a.py"])
        self.assertNotIn("#origin", B.draft(self.t, since="2026-01-01")[0])
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG + "| 2026-01-02 | `meta` | History before this repo is not in git | inferred:abc1234#origin |\n")
        self.assertNotIn("#origin", self.rows()[0])

    def test_an_origin_row_does_not_hide_the_commits_own_row_and_passes_accept(self):
        self.first("Import it", ["src/a.py"])
        text, _, _ = self.rows()
        h = subprocess.run(["git", "-C", str(self.t), "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True).stdout.strip()
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG.replace("| 2026-03-01 | `kit` | existing newest row | task:x |\n", "") + f"| 2026-01-02 | `meta` | origin | inferred:{h}#origin |\n")
        self.assertIn("Import it", B.draft(self.t)[0])                    # still offered: only `#origin` was logged
        review = self.t / "r.md"
        review.write_text("\n".join(l.replace("- [ ]", "- [x]") for l in text.splitlines() if l.startswith("- [ ] |")) + "\n")
        (self.t / "plan/LOG.md").write_text(LOG)
        self.assertEqual(B.accept(self.t, review)[0], 0)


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

    def test_a_log_with_a_by_column_gets_rows_that_say_they_were_drafted_later_and_who_accepted_them(self):
        self.t.joinpath("plan/LOG.md").write_text("# Log\n\n| Date | Area | What | Pointer | By |\n|---|---|---|---|---|\n| 2026-03-01 | `kit` | existing | task:x | codex/gpt-x · Ann |\n")
        self.review.write_text("- [x] | 2026-01-05 | `src` | from history | inferred:bbb1111 |\n- [x] | 2026-01-06 | `src` | from an old log | harvested:plan/LOG.md#L4 |\n")
        rc, msg = B.accept(self.t, self.review)
        self.assertEqual(rc, 0, msg)
        rows = [l for l in (self.t / "plan/LOG.md").read_text().splitlines() if l.startswith("| 2026")]
        self.assertTrue(rows[0].endswith("| inferred:bbb1111 | backfill · Test User |") or " | backfill · " in rows[0], rows[0])
        self.assertIn(" | harvest · ", rows[1])
        self.assertEqual(lint_log.lint((self.t / "plan/LOG.md").read_text().splitlines()), [])

    def test_refuses_rows_that_fail_lint_or_are_missing(self):
        before = (self.t / "plan/LOG.md").read_text()
        self.review.write_text("- [x] | 2026-01-01 | `src` | " + "x" * 200 + " | inferred:aaa0000 |\n")
        rc, msg = B.accept(self.t, self.review)
        self.assertEqual(rc, 1)
        self.assertIn("characters", msg)
        self.review.write_text("- [ ] | 2026-01-01 | `src` | nothing marked | inferred:aaa0000 |\n")
        self.assertEqual(B.accept(self.t, self.review)[0], 1)
        self.assertEqual((self.t / "plan/LOG.md").read_text(), before)

    def test_rows_are_merged_by_date_among_existing_rows_which_stay_as_they_are(self):
        self.t.joinpath("plan/LOG.md").write_text(LOG.replace("| 2026-03-01 | `kit` | existing newest row | task:x |\n", "")
                                                  + "| 2026-01-10 | `a` | early | task:x |\n\n### 2026-02\nsome prose\n| 2026-02-10 | `a` | middle | task:x |\n| 2026-03-01 | `a` | late | task:x |\n")
        new = ["| 2026-01-05 | `s` | before all | inferred:aaa0001 |", "| 2026-01-20 | `s` | between one and two | inferred:aaa0002 |",
               "| 2026-02-10 | `s` | same day as middle | inferred:aaa0003 |", "| 2026-04-01 | `s` | after all | inferred:aaa0004 |"]
        before = (self.t / "plan/LOG.md").read_text()
        rc, msg = B.accept_rows(self.t, list(reversed(new)))
        self.assertEqual(rc, 0, msg)
        after = (self.t / "plan/LOG.md").read_text().splitlines()
        rows = [l.split("|")[3].strip() for l in after if l.startswith("| 2026")]
        self.assertEqual(rows, ["before all", "early", "between one and two", "middle", "same day as middle", "late", "after all"])
        self.assertEqual([l for l in after if l in before.splitlines()], before.splitlines())          # every old line is still there, in the same order
        self.assertIn("some prose", after)
        self.assertEqual([m for _, m in lint_log.lint(after) if "earlier than" in m], [])          # still oldest first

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
