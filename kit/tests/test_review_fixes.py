"""Fixes that came out of the 2026-12-08 structure review (queue rows S1 to S8): attribution per session, serialised writes, secrets in drafts, UTC ledger dates,
dated slugs, strict LOG rows and exact task matching."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from test_collab import Project, _claude, _w  # noqa: E402
import backfill as B  # noqa: E402
import lint_log as LL  # noqa: E402
import task as T  # noqa: E402
import usage_common as C  # noqa: E402
import usage_ledger as L  # noqa: E402
import view as V  # noqa: E402

TOOLS = Path(__file__).resolve().parents[1] / "tools"
HEAD4 = ["| Date | Area | What happened | Pointer |", "|---|---|---|---|"]


def ev(ts, event, task, agent="any", session=None):
    e = {"ts": ts, "event": event, "task": task, "agent": agent, "git_user": "Ann"}
    if session is not None:
        e["session"] = session
    return e


class AttributionPerSession(unittest.TestCase):
    def test_a_second_session_starting_a_task_does_not_redirect_the_first(self):
        events = [ev("2026-12-08T10:00:00.000Z", "start", "task-a", session="S1"), ev("2026-12-08T10:01:00.000Z", "start", "task-b", session="S2")]
        t = datetime(2026, 12, 8, 10, 2, tzinfo=timezone.utc)
        self.assertEqual(C.task_at(events, t, "codex", "S1"), "task-a")
        self.assertEqual(C.task_at(events, t, "codex", "S2"), "task-b")

    def test_an_end_in_one_session_does_not_end_the_other_and_a_session_with_nothing_of_its_own_is_unassigned(self):
        events = [ev("2026-12-08T10:00:00.000Z", "start", "task-a", session="S1"), ev("2026-12-08T10:01:00.000Z", "end", "unassigned", session="S2")]
        t = datetime(2026, 12, 8, 10, 2, tzinfo=timezone.utc)
        self.assertEqual(C.task_at(events, t, "claude", "S1"), "task-a")
        self.assertEqual(C.task_at(events, t, "claude", "S3"), C.UNASSIGNED)

    def test_an_event_with_no_session_is_the_fallback_and_old_journals_behave_as_before(self):
        events = [ev("2026-12-08T10:00:00.000Z", "start", "plain-terminal")]
        t = datetime(2026, 12, 8, 10, 2, tzinfo=timezone.utc)
        self.assertEqual(C.task_at(events, t, "claude", "S9"), "plain-terminal")
        self.assertEqual(C.task_at(events, t, "claude"), "plain-terminal")             # no session known: every event counts
        events.append(ev("2026-12-08T10:01:00.000Z", "start", "own", session="S9"))
        self.assertEqual(C.task_at(events, t, "claude", "S9"), "own")                  # the session's own task wins over the fallback

    def test_the_agent_scope_still_applies(self):
        events = [ev("2026-12-08T10:00:00.000Z", "start", "only-claude", agent="claude", session="S1")]
        t = datetime(2026, 12, 8, 10, 2, tzinfo=timezone.utc)
        self.assertEqual(C.task_at(events, t, "codex", "S1"), C.UNASSIGNED)


class LedgerDates(unittest.TestCase):
    def test_a_call_is_dated_in_utc_whatever_the_machines_zone(self):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/Los_Angeles"
        time.tzset()
        try:
            call = L.Call(datetime(2026, 12, 9, 0, 30, tzinfo=timezone.utc), "m", "e", 1, 0, 0, 1, 0)
            t = L.Transcript("claude", "S1", "main", "1", [call])
            out = L.slice_transcript(t, "", [], "Ann", "ann")
            self.assertEqual(next(iter(out))[0], "2026-12-09")
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()


class Slugs(Project):
    def setUp(self):
        super().setUp()
        tpl = self.root / C.CFG["tasks"]["template"]
        tpl.parent.mkdir(parents=True, exist_ok=True)
        tpl.write_text("---\ntask: {{task}}\nstatus: planned\n---\n# {{task}}\n")

    def _start(self, slug):
        with unittest.mock.patch.object(T.W, "ancestry", return_value=[]), contextlib.redirect_stdout(io.StringIO()) as out:
            T.main(["start", slug, "--agent", "any", "--by-agent", "human"])
        return out.getvalue()

    def test_an_undated_slug_becomes_dated_and_the_same_slug_later_continues_the_same_doc(self):
        out = self._start("fix-dates")
        today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
        self.assertIn(f"fix-dates -> {today}-fix-dates", out)
        docs = sorted((self.root / C.CFG["records"]["tasks"]).glob("*.md"))
        self.assertEqual([d.stem for d in docs], [f"{today}-fix-dates"])
        self.assertEqual(T.canonical_slug("fix-dates", "2031-01-01"), f"{today}-fix-dates")        # a later day finds the existing doc
        self.assertEqual(T.canonical_slug("other", "2031-01-01"), "2031-01-01-other")
        self.assertEqual(T.canonical_slug("2026-01-02-x", "2031-01-01"), "2026-01-02-x")

    def test_the_journal_records_the_session_of_the_event(self):
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sess-1", "CLAUDECODE": "1"}), unittest.mock.patch.object(T.W, "ancestry", return_value=[]):
            with contextlib.redirect_stdout(io.StringIO()):
                T.main(["start", "2026-12-08-x", "--agent", "any", "--no-doc"])
        rows = C.load_events(C.git_user())
        self.assertEqual(rows[-1]["session"], "sess-1")


class StrictLog(unittest.TestCase):
    def test_a_date_with_trailing_text_or_a_sixth_cell_is_reported_and_a_range_is_not(self):
        bad = HEAD4 + ["| 2026-09-08/09 | `x` | a | task:t |", "| 2026-12-08garbage | `x` | a | task:t |", "| 2026-12-08 | `x` | a | task:t | extra |"]
        problems = LL.lint(bad)
        self.assertEqual([n for n, _ in problems], [4, 5])


class ExactTaskMatch(unittest.TestCase):
    def test_commits_for_foo_does_not_include_task_foobar(self):
        d = Path(tempfile.mkdtemp()).resolve()
        g = lambda *a: subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@t", *a], cwd=d, capture_output=True, text=True, check=True)
        g("init", "-q")
        for i, msg in enumerate(["work task:foo", "work task:foobar", "work task:foo.v2 and more", "plain task:foo"]):
            (d / f"f{i}").write_text("x")
            g("add", ".")
            g("commit", "-q", "-m", msg)
        (d / "collab.toml").write_text("")
        subjects = [c[3] for c in V.Data(d).commits_for("foo")]
        self.assertEqual(sorted(subjects), ["plain task:foo", "work task:foo"])


class DraftsNeverCopyASecret(unittest.TestCase):
    def test_the_comment_under_a_row_does_not_carry_the_subject_that_was_redacted_in_the_row(self):
        d = Path(tempfile.mkdtemp()).resolve()
        g = lambda *a: subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@t", *a], cwd=d, capture_output=True, text=True, check=True)
        g("init", "-q")
        (d / "a.txt").write_text("x")
        g("add", ".")
        secret = "sk-" + "abcdefghijklmnopqrstuvwxyz0123456789ABCD"
        g("commit", "-q", "-m", f"add key {secret}")
        (d / "collab.toml").write_text("")
        text, n, _ = B.draft(d)
        self.assertGreaterEqual(n, 1)
        self.assertNotIn(secret, text)
        self.assertIn("redacted", text)


class OverlappingWriters(Project):
    def test_many_log_rows_added_at_the_same_moment_are_all_kept(self):
        log = self.root / "plan" / "LOG.md"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("# Log\n\n| Date | Area | What happened | Pointer |\n|---|---|---|---|\n")
        env = {**os.environ, "COLLAB_ROOT": str(self.root), "COLLAB_WHO": "human/none"}
        procs = [subprocess.Popen([sys.executable, str(TOOLS / "log_row.py"), "add", "--area", "t", "--text", f"row number {i}", "--task", "2026-12-08-x", "--date", "2026-12-08"],
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(12)]
        for p in procs:
            self.assertEqual(p.wait(), 0)
        rows = [l for l in log.read_text().splitlines() if l.startswith("| 2026-12-08")]
        self.assertEqual(len(rows), 12)
        self.assertEqual(len({r.split("|")[3] for r in rows}), 12)

    def test_several_recorders_started_together_count_each_call_once(self):
        home, codex = self.d / "claude", self.d / "codex"
        codex.mkdir()
        proj = home / __import__("re").sub(r"[^A-Za-z0-9]", "-", str(self.root))
        proj.mkdir(parents=True)
        _w(proj / "S1.jsonl", [_claude(f"2026-12-08T10:0{i}:00.000Z", f"r{i}", 5 + i, cwd=str(self.root)) for i in range(6)])
        env = {**os.environ, "COLLAB_ROOT": str(self.root), "COLLAB_CLAUDE_HOME": str(home), "COLLAB_CODEX_HOME": str(codex), "COLLAB_WHO": "human/none"}
        procs = [subprocess.Popen([sys.executable, str(TOOLS / "usage_ledger.py"), "record", "--sweep", "--quiet"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                 for _ in range(6)]
        for p in procs:
            p.wait()
        calls = 0
        for f in (self.root / "plan" / "usage").glob("*.csv"):
            calls += sum(int(r["api_calls"]) for r in L.read_rows(f))
        self.assertEqual(calls, 6)
        self.assertEqual(list((self.root / "plan" / "usage").glob("*.tmp")), [])

    def test_two_recorders_that_overlap_in_time_do_not_double_count(self):
        """A slowed `upsert` makes the overlap certain: without the lock both read the same watermark and each adds the same calls."""
        import argparse
        import threading
        home, codex = self.d / "claude2", self.d / "codex2"
        codex.mkdir()
        proj = home / __import__("re").sub(r"[^A-Za-z0-9]", "-", str(self.root))
        proj.mkdir(parents=True)
        _w(proj / "S1.jsonl", [_claude(f"2026-12-08T10:0{i}:00.000Z", f"r{i}", 5 + i, cwd=str(self.root)) for i in range(4)])
        L.CLAUDE_HOME, L.CODEX_HOME = home, codex
        real = L.upsert

        def slow(*a, **k):
            time.sleep(0.4)
            return real(*a, **k)
        ns = lambda: argparse.Namespace(from_hook=False, sweep=True, dry_run=False, quiet=True)
        with unittest.mock.patch.object(L, "upsert", slow), unittest.mock.patch.object(T.W, "ancestry", return_value=[]):
            th = [threading.Thread(target=L.record, args=(ns(),)) for _ in range(2)]
            for t in th:
                t.start()
            for t in th:
                t.join()
        calls = sum(int(r["api_calls"]) for f in (self.root / "plan" / "usage").glob("*.csv") for r in L.read_rows(f))
        self.assertEqual(calls, 4)

    def test_the_lock_helper_is_reentrant_across_names_and_never_raises_without_a_collab_folder(self):
        with C.locked("a"):
            with C.locked("b"):
                pass
        self.assertTrue((self.root / ".collab" / "a.lock").exists())


class IdentityNames(unittest.TestCase):
    def test_names_that_normalise_alike_get_different_file_names_and_plain_names_do_not_change(self):
        self.assertEqual(C.user_slug("Ana Smith"), "Ana-Smith")
        self.assertEqual(C.user_slug("  Pat  Q "), "Pat-Q")
        self.assertNotEqual(C.user_slug("Ana/Smith"), C.user_slug("Ana Smith"))
        self.assertNotEqual(C.user_slug("Ana/Smith"), C.user_slug("Ana\\Smith"))
        self.assertRegex(C.user_slug("Ana/Smith"), r"^Ana-Smith-[0-9a-f]{4}$")


class TaskRecordLinks(Project):
    def _doctor(self):
        import doctor as D
        return next((m for lvl, n, m in D.checks(self.root) if n == "task records"), None), next((lvl for lvl, n, m in D.checks(self.root) if n == "task records"), None)

    def test_duplicate_ids_dangling_pointers_and_closed_tasks_without_a_row_are_listed(self):
        tasks = self.root / "plan" / "tasks"
        tasks.mkdir(parents=True)
        (self.root / "plan" / "LOG.md").write_text("\n".join(HEAD4 + ["| 2026-12-08 | `x` | a | task:2026-12-08-ghost |", "| 2026-12-08 | `x` | a | task:2026-12-08-ok |"]) + "\n")
        (tasks / "2026-12-08-ok.md").write_text("---\ntask: 2026-12-08-ok\nstatus: done\n---\n# ok\n")
        (tasks / "2026-12-08-a.md").write_text("---\ntask: 2026-12-08-dup\nstatus: planned\n---\n# a\n")
        (tasks / "2026-12-09-a.md").write_text("---\ntask: 2026-12-08-dup\nstatus: done\n---\n# a\n")
        msg, lvl = self._doctor()
        self.assertEqual(lvl, "WARN")
        self.assertIn("same task id in several docs: 2026-12-08-dup", msg)
        self.assertIn("LOG pointer(s) with no task doc: 2026-12-08-ghost", msg)
        self.assertIn("closed task(s) with no LOG row: 2026-12-08-dup", msg)

    def test_consistent_records_are_ok(self):
        tasks = self.root / "plan" / "tasks"
        tasks.mkdir(parents=True)
        (self.root / "plan" / "LOG.md").write_text("\n".join(HEAD4 + ["| 2026-12-08 | `x` | a | task:2026-12-08-ok |"]) + "\n")
        (tasks / "2026-12-08-ok.md").write_text("---\ntask: 2026-12-08-ok\nstatus: done\n---\n# ok\n")
        msg, lvl = self._doctor()
        self.assertEqual((lvl, msg), ("OK", "1 task doc(s)"))


if __name__ == "__main__":
    unittest.main()
