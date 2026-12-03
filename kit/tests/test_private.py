"""Tests for the private window and `forget` (DESIGN 7): calls inside a window are dropped entirely, an unreadable marker file fails toward
not recording, and forget rebuilds the affected sessions from their transcripts. Run: python3 -m unittest discover -s tests -v"""
import io
import json
import os
import re
import subprocess
import sys
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from test_collab import Project, _claude, _w  # noqa: E402
import task as T  # noqa: E402
import usage_common as C  # noqa: E402
import usage_ledger as L  # noqa: E402


def ts(minutes: int, day="2026-10-28") -> str:
    return (datetime.fromisoformat(day + "T10:00:00+00:00") + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class PrivateBase(Project):
    def setUp(self):
        super().setUp()
        L.CLAUDE_HOME, L.CODEX_HOME = self.d / "claude", self.d / "codex"
        self.folder = L.CLAUDE_HOME / re.sub(r"[^A-Za-z0-9]", "-", str(self.root))
        self.folder.mkdir(parents=True)
        self.who = unittest.mock.patch.object(C, "git_user", return_value="u")
        self.who.start()
        self.addCleanup(self.who.stop)

    def session(self, sid, minutes, day="2026-10-28"):
        rows = [{"type": "user", "cwd": str(self.root)}]
        for m in minutes:
            r = _claude(ts(m, day), f"{sid}-{m}", 10, cwd=str(self.root))
            r["sessionId"] = sid
            rows.append(r)
        _w(self.folder / f"{sid}.jsonl", rows)

    def marker(self, *events):
        p = C.private_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(e) for e in events) + "\n")

    def run_ledger(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = L.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def rows(self):
        return [r for f in L.ledger_files() for r in L.read_rows(f)]

    def calls(self, sid=None):
        return sum(int(r["api_calls"]) for r in self.rows() if sid in (None, r["session_id"]))


class Windows(PrivateBase):
    def test_private_resume_window_drops_calls_inside_only(self):
        self.session("S1", [0, 10, 20, 30])
        self.marker({"ts": ts(5), "event": "private", "agent": "any"}, {"ts": ts(25), "event": "resume", "agent": "any"})
        self.run_ledger("record", "--sweep", "--quiet")
        self.assertEqual(self.calls("S1"), 2)                                    # minutes 0 and 30
        self.assertEqual({r["task_id"] for r in self.rows()}, {"unassigned"})
        self.run_ledger("record", "--sweep", "--quiet")                         # idempotent: dropped calls stay dropped
        self.assertEqual(self.calls("S1"), 2)

    def test_open_window_drops_everything_after_it_and_is_agent_specific(self):
        pv = C.Private([{"ts": ts(5), "event": "private", "agent": "claude"}])
        t = lambda m: C.parse_ts(ts(m))                                          # noqa: E731
        self.assertTrue(pv.dropped("claude", "S", t(60)))
        self.assertFalse(pv.dropped("codex", "S", t(60)))
        self.assertFalse(pv.dropped("claude", "S", t(1)))
        pv2 = C.Private([{"ts": ts(5), "event": "private", "agent": "any"}, {"ts": ts(8), "event": "resume", "agent": "claude"}])
        self.assertFalse(pv2.dropped("claude", "S", t(10)))
        self.assertTrue(pv2.dropped("codex", "S", t(10)))

    def test_session_and_window_exclusions(self):
        pv = C.Private([{"event": "session", "agent": "any", "session_id": "S9"},
                        {"event": "window", "agent": "codex", "from": ts(0), "to": ts(10)}])
        self.assertTrue(pv.dropped("claude", "S9", C.parse_ts(ts(500))))
        self.assertFalse(pv.dropped("claude", "S1", C.parse_ts(ts(5))))
        self.assertTrue(pv.dropped("codex", "S1", C.parse_ts(ts(5))))

    def test_unreadable_markers_fail_toward_not_recording_and_leave_a_trace(self):
        self.session("S1", [0, 10])
        C.private_path().parent.mkdir(parents=True)
        C.private_path().write_text("this is not json\n")
        rc, out, err = self.run_ledger("record", "--sweep", "--quiet")
        self.assertEqual(rc, 1)
        self.assertIn("cannot read the private markers", err)
        self.assertEqual(self.rows(), [])
        self.assertIn("usage_ledger private markers", (self.root / ".collab/hook_errors.log").read_text())

    def test_marker_with_a_missing_field_is_unreadable_too(self):
        self.marker({"event": "window", "from": ts(0)})
        with self.assertRaises(C.PrivateError):
            C.load_private()

    def test_private_and_resume_commands_write_local_markers_and_status_shows_the_window(self):
        out = io.StringIO()
        with redirect_stdout(out):
            T.main(["private"])
        self.assertIn("usage is NOT recorded", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            T.main(["status"])
        self.assertIn("PRIVATE window open", out.getvalue())
        with redirect_stdout(io.StringIO()):
            T.main(["resume"])
        out = io.StringIO()
        with redirect_stdout(out):
            T.main(["status"])
        self.assertNotIn("PRIVATE", out.getvalue())
        self.assertEqual([json.loads(l)["event"] for l in C.private_path().read_text().splitlines()], ["private", "resume"])

    def test_report_footnote_counts_markers_without_identifying_them(self):
        self.session("S1", [0])
        self.run_ledger("record", "--sweep", "--quiet")
        self.marker({"ts": ts(5), "event": "private", "agent": "any"})
        rc, out, _ = self.run_ledger("report")
        self.assertIn("excludes 1 private marker(s)", out)
        self.assertNotIn(ts(5), out)


class Forget(PrivateBase):
    def record_all(self):
        self.run_ledger("record", "--sweep", "--quiet")

    def test_forget_last_removes_the_window_from_an_already_recorded_session(self):
        now = datetime.now(timezone.utc)
        base = (now - timedelta(minutes=100)).strftime("%Y-%m-%d")
        rows = [{"type": "user", "cwd": str(self.root)}]
        for mins_ago in (95, 60, 30, 5):
            r = _claude((now - timedelta(minutes=mins_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), f"r{mins_ago}", 10, cwd=str(self.root))
            r["sessionId"] = "S1"
            rows.append(r)
        _w(self.folder / "S1.jsonl", rows)
        self.record_all()
        self.assertEqual(self.calls("S1"), 4)
        rc, out, _ = self.run_ledger("forget", "--last", "40m")
        self.assertEqual(rc, 0)
        self.assertIn("re-recorded 2 of 4 call(s)", out)
        self.assertEqual(self.calls("S1"), 2)
        self.record_all()                                                         # a later sweep does not bring them back
        self.assertEqual(self.calls("S1"), 2)
        self.assertEqual(json.loads(C.private_path().read_text().splitlines()[0])["event"], "window")

    def test_forget_session_by_prefix_drops_the_whole_session_and_future_calls(self):
        self.session("S1abcdef", [0, 10])
        self.session("S2zzzzzz", [20])
        self.record_all()
        rc, out, _ = self.run_ledger("forget", "--session", "S1ab")
        self.assertEqual(rc, 0)
        self.assertEqual((self.calls("S1abcdef"), self.calls("S2zzzzzz")), (0, 1))
        self.session("S1abcdef", [0, 10, 40])                                     # the session continues later
        self.record_all()
        self.assertEqual(self.calls("S1abcdef"), 0)
        self.assertEqual(json.loads(C.private_path().read_text().splitlines()[0])["session_id"], "S1abcdef")

    def test_ambiguous_prefix_and_bad_arguments_change_nothing(self):
        self.session("S1a", [0])
        self.session("S1b", [1])
        self.record_all()
        self.assertEqual(self.run_ledger("forget", "--session", "S1")[0], 2)
        self.assertEqual(self.run_ledger("forget")[0], 2)
        self.assertEqual(self.run_ledger("forget", "--last", "soon")[0], 2)
        self.assertEqual(self.run_ledger("forget", "--last", "5m", "--session", "S1a")[0], 2)
        self.assertEqual(self.calls(), 2)
        self.assertFalse(C.private_path().exists())

    def test_dry_run_changes_nothing(self):
        self.session("S1", [0])
        self.record_all()
        rc, out, _ = self.run_ledger("forget", "--session", "S1", "--dry-run")
        self.assertIn("dry run", out)
        self.assertEqual(self.calls("S1"), 1)
        self.assertFalse(C.private_path().exists())

    def test_nothing_to_forget_still_records_the_marker_for_calls_that_arrive_later(self):
        rc, out, _ = self.run_ledger("forget", "--last", "1h")
        self.assertIn("nothing to forget", out)
        self.assertTrue(C.private_path().exists())

    def test_warns_when_the_removed_rows_were_already_committed(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "u"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "u@x"], check=True)
        self.session("S1", [0])
        self.record_all()
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-q", "-m", "ledger"], check=True)
        rc, out, _ = self.run_ledger("forget", "--session", "S1")
        self.assertIn("already committed", out)

    def test_parse_helpers(self):
        self.assertEqual(L.parse_last("90m"), timedelta(minutes=90))
        self.assertEqual(L.parse_last("2h"), timedelta(hours=2))
        with self.assertRaises(ValueError):
            L.parse_last("90")
        self.assertEqual(L.parse_when("2026-10-28T10:00:00Z"), datetime(2026, 10, 28, 10, tzinfo=timezone.utc))
        self.assertEqual(L.parse_when("14:30").astimezone().strftime("%H:%M"), "14:30")


if __name__ == "__main__":
    unittest.main()
