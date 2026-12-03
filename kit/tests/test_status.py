"""Tests for the drift report (status.py), the CI template and the installer's --with-ci option."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from test_adopt import Repo as AdoptRepo  # noqa: E402
from test_backfill import Repo  # noqa: E402
import adopt as A  # noqa: E402
import status as S  # noqa: E402

LOG = "# Log\n\n| Date | Area | What | Pointer |\n|---|---|---|---|\n"
HEAD = "date,agent,git_user,os_user,session_id,task_id,model,effort,api_calls,input_uncached,cache_read,cache_write,output,reasoning,active_s,first_ts,through_ts,branch,version\n"


class Status(Repo):
    def levels(self, days=14):
        return {n: (lv, d) for lv, n, d in S.checks(self.t, days)}

    def today(self):
        return time.strftime("%Y-%m-%d")

    def test_commit_days_without_a_log_row_are_reported_and_a_row_clears_them(self):
        self.commit(self.today(), "Work", ["src/a.py"])
        lv = self.levels()
        self.assertEqual(lv["commits without a LOG row"][0], "WARN")
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG + f"| {self.today()} | `src` | did work | task:x |\n")
        self.assertEqual(self.levels()["commits without a LOG row"][0], "OK")

    def test_records_only_commits_do_not_count_as_work(self):
        (self.t / "plan").mkdir()
        self.commit(self.today(), "Log it", ["plan/LOG.md"])
        self.assertEqual(self.levels()["commits without a LOG row"][0], "OK")

    def test_a_date_range_row_covers_both_days(self):
        self.assertEqual(S.log_days("| 2026-09-08/09 | `a` | x | p |\n| 2026-09-12 | `a` | y | p |"), {"2026-09-08", "2026-09-09", "2026-09-12"})

    def test_unassigned_share(self):
        (self.t / "plan/usage").mkdir(parents=True)
        (self.t / "plan/usage/2026-01_t.csv").write_text(HEAD + "2026-01-01,claude,T,t,S1,unassigned,m,e,8,0,0,0,0,0,0,a,b,main,1\n"
                                                         "2026-01-01,claude,T,t,S2,2026-01-01-x,m,e,2,0,0,0,0,0,0,a,b,main,1\n")
        lv = self.levels()["unassigned usage"]
        self.assertEqual(lv[0], "WARN")
        self.assertIn("80%", lv[1])

    def test_stale_open_task_docs_but_not_closed_ones(self):
        (self.t / "plan/review").mkdir(parents=True)
        old = self.t / "plan/review/2026-01-01-old.md"
        old.write_text("---\ntask: old\nstatus: in-progress\n---\n# Old\n")
        done = self.t / "plan/review/2026-01-01-done.md"
        done.write_text("---\ntask: done\nstatus: done\n---\n# Done\n")
        past = time.time() - 40 * 86400
        for f in (old, done):
            os.utime(f, (past, past))
        lv = self.levels()["stale task docs"]
        self.assertEqual(lv[0], "WARN")
        self.assertIn("2026-01-01-old.md", lv[1])
        self.assertNotIn("done.md", lv[1])

    def test_uncommitted_records_only_after_the_threshold(self):
        self.commit(self.today(), "Base", ["src/a.py"])
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG)
        self.assertEqual(self.levels()["uncommitted records"][0], "OK")
        old = time.time() - 30 * 3600
        os.utime(self.t / "plan/LOG.md", (old, old))
        self.assertEqual(self.levels()["uncommitted records"][0], "WARN")

    def test_adoption_and_lint_lines(self):
        (self.t / "AGENTS.md").write_text("<!-- collab:begin -->\n- Adoption status: **in-progress**.\n<!-- collab:end -->\n")
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG + "| 2026-01-01 | `a` | " + "x" * 200 + " | p |\n")
        lv = self.levels()
        self.assertEqual((lv["adoption"], lv["LOG lint"][0]), (("WARN", "in-progress"), "WARN"))

    def test_strict_exit_code(self):
        env = dict(os.environ, COLLAB_ROOT=str(self.t))
        cmd = [sys.executable, os.path.join(os.path.dirname(__file__), "..", "tools", "status.py")]
        self.assertEqual(subprocess.run(cmd, env=env, capture_output=True, text=True).returncode, 0)          # no strict: always 0
        r = subprocess.run(cmd + ["--strict"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)                                                                     # no kit block => adoption WARN
        self.assertIn("WARN  adoption", r.stdout)


class CI(AdoptRepo):
    def test_with_ci_writes_a_workflow_that_calls_the_installed_tools_and_upgrade_keeps_it(self):
        self.put("README.md", "# p\n")
        self.commit("init")
        self.assertEqual(A.install(A.build(self.t, with_ci=True)), 0)
        wf = (self.t / ".github/workflows/collab.yml").read_text()
        self.assertIn("python3 collab/status.py --strict", wf)
        self.assertNotIn("tools/", wf)
        self.assertEqual(A.upgrade(self.t), (0, ["already up to date"]))
        self.assertEqual(A.additions_only(self.t, "HEAD"), [])

    def test_no_workflow_by_default(self):
        self.put("README.md", "# p\n")
        self.commit("init")
        A.install(A.build(self.t))
        self.assertFalse((self.t / ".github").exists())


if __name__ == "__main__":
    unittest.main()
