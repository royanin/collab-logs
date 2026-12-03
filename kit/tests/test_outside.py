"""Tests for importing sessions launched outside the project as flagged usage counts (DESIGN 11.11, Q12): the person chooses each session, counts only, a separate file."""
import io
import json
import os
import sys
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from test_collab import Project, _claude, _w  # noqa: E402
from test_contract import codex_golden  # noqa: E402
import usage_common as C  # noqa: E402
import usage_ledger as L  # noqa: E402
import view as V  # noqa: E402

PRIVATE_TEXT = "SECRET-PROMPT-TEXT-do-not-leak"


class Outside(Project):
    def setUp(self):
        super().setUp()
        L.CLAUDE_HOME, L.CODEX_HOME = self.d / "claude-home", self.d / "codex-home"
        self.who = unittest.mock.patch.object(C, "git_user", return_value="u")
        self.who.start()
        self.addCleanup(self.who.stop)
        self.folder = self.d / "elsewhere"
        self.folder.mkdir()

    def claude_session(self, sid, minutes, cwd="/somewhere/else"):
        rows = [{"type": "user", "cwd": cwd, "message": {"content": PRIVATE_TEXT}}]
        for m in minutes:
            r = _claude(f"2026-10-28T10:{m:02d}:00.000Z", f"{sid}-{m}", 10, cwd=cwd)
            r["sessionId"] = sid
            r["message"]["content"] = [{"type": "text", "text": PRIVATE_TEXT}]
            rows.append(r)
        _w(self.folder / f"{sid}.jsonl", rows)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = L.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def rows(self, imported=None):
        return [(L.is_imported(f), r) for f in L.ledger_files() for r in L.read_rows(f) if imported is None or L.is_imported(f) == imported]


class Listing(Outside):
    def test_lists_sessions_with_counts_only_and_flags_what_is_already_counted(self):
        self.claude_session("S-one", [0, 5, 10])
        _w(self.folder / "x.jsonl", codex_golden())
        (self.folder / "notes.jsonl").write_text('{"hello": "not a transcript"}\n')
        rc, out, _ = self.cli("list-outside", "--folder", str(self.folder))
        self.assertEqual(rc, 0)
        self.assertIn("S-one", out)
        self.assertIn("3 calls", out)
        self.assertIn("S-codex", out)
        self.assertIn("cwd /somewhere/else", out)
        self.assertNotIn("notes.jsonl", out)
        self.assertNotIn(PRIVATE_TEXT, out)
        self.cli("import", "--folder", str(self.folder), "--session", "S-one")
        self.assertIn("[already in the ledger]", self.cli("list-outside", "--folder", str(self.folder))[1])

    def test_a_drifted_transcript_is_listed_as_an_error_not_hidden(self):
        bad = [{"type": "user", "cwd": "/x"}, {"type": "assistant", "message": {"model": "m", "usage": {"tokens_in": 1}}, "timestamp": "2026-10-28T10:00:00.000Z"}]
        _w(self.folder / "bad.jsonl", bad)
        self.assertIn("ERROR bad.jsonl", self.cli("list-outside", "--folder", str(self.folder))[1])


class Importing(Outside):
    def test_import_goes_to_a_separate_flagged_file_and_never_reads_content(self):
        self.claude_session("S-one", [0, 5, 10])
        rc, out, _ = self.cli("import", "--folder", str(self.folder), "--session", "S-on")
        self.assertEqual(rc, 0)
        self.assertIn("imported 3 call(s)", out)
        self.assertEqual({imp for imp, _ in self.rows()}, {True})
        files = [f.name for f in L.ledger_files()]
        self.assertEqual(files, ["2026-10_u_imported.csv"])
        self.assertNotIn(PRIVATE_TEXT, (self.root / "plan/usage" / files[0]).read_text())
        self.assertEqual(sum(int(r["api_calls"]) for _, r in self.rows()), 3)

    def test_a_time_window_selects_only_the_calls_inside_it(self):
        self.claude_session("S-one", [0, 5, 10, 15])
        rc, out, _ = self.cli("import", "--folder", str(self.folder), "--session", "S-one", "--since", "2026-10-28T10:04:00Z", "--until", "2026-10-28T10:11:00Z")
        self.assertEqual(rc, 0)
        self.assertEqual(sum(int(r["api_calls"]) for _, r in self.rows()), 2)

    def test_task_assignment_and_dry_run(self):
        self.claude_session("S-one", [0, 5])
        self.cli("import", "--folder", str(self.folder), "--session", "S-one", "--dry-run")
        self.assertEqual(self.rows(), [])
        self.cli("import", "--folder", str(self.folder), "--session", "S-one", "--task", "2026-10-28-origin-work")
        self.assertEqual({r["task_id"] for _, r in self.rows()}, {"2026-10-28-origin-work"})

    def test_refuses_double_counting_unknown_ambiguous_and_empty_windows(self):
        self.claude_session("S-aa", [0])
        self.claude_session("S-ab", [1])
        self.assertEqual(self.cli("import", "--folder", str(self.folder), "--session", "S-a")[0], 2)           # ambiguous
        self.assertEqual(self.cli("import", "--folder", str(self.folder), "--session", "nope")[0], 2)
        self.assertEqual(self.cli("import", "--folder", str(self.folder), "--session", "S-aa")[0], 0)
        self.assertEqual(self.cli("import", "--folder", str(self.folder), "--session", "S-aa")[0], 2)          # already counted
        self.assertEqual(self.cli("import", "--folder", str(self.folder), "--session", "S-ab", "--since", "2030-01-01")[0], 2)
        self.assertEqual(sum(int(r["api_calls"]) for _, r in self.rows()), 1)

    def test_private_windows_still_apply(self):
        self.claude_session("S-one", [0, 5, 10])
        C.private_path().parent.mkdir(parents=True, exist_ok=True)
        C.private_path().write_text(json.dumps({"event": "window", "agent": "any", "from": "2026-10-28T10:04:00.000Z", "to": "2026-10-28T10:06:00.000Z", "ts": "x"}) + "\n")
        self.cli("import", "--folder", str(self.folder), "--session", "S-one")
        self.assertEqual(sum(int(r["api_calls"]) for _, r in self.rows()), 2)


class Reporting(Outside):
    def test_report_includes_imported_rows_with_a_note_and_live_only_leaves_them_out(self):
        self.claude_session("S-one", [0, 5])
        self.cli("import", "--folder", str(self.folder), "--session", "S-one")
        rc, out, _ = self.cli("report", "--by", "agent")
        lines = out.strip().splitlines()
        self.assertTrue(lines[1].startswith("claude") and " 2 " in lines[1], lines[1])           # the two imported calls are counted
        self.assertIn("including 1 imported row(s)", out)
        rc, live, _ = self.cli("report", "--by", "agent", "--live-only")
        live_lines = live.strip().splitlines()
        self.assertFalse(any(l.startswith("claude") for l in live_lines))                         # no live rows at all
        self.assertIn("excluding 1 imported row(s)", live)

    def test_the_viewer_marks_imported_usage_and_can_group_by_source(self):
        self.claude_session("S-one", [0, 5])
        self.cli("import", "--folder", str(self.folder), "--session", "S-one")
        d = V.Data(self.root)
        self.assertEqual({r["src"] for r in d.usage}, {"imported"})
        page = V.page_usage(d, V.Links(False, d), {"by": "src"})
        self.assertIn("imported", page)
        self.assertIn("imported row(s) from sessions launched outside this project", page)

    def test_a_normal_sweep_does_not_touch_or_double_count_imported_sessions(self):
        self.claude_session("S-one", [0, 5])
        self.cli("import", "--folder", str(self.folder), "--session", "S-one")
        before = [f.read_text() for f in L.ledger_files()]
        self.cli("record", "--sweep", "--quiet")
        self.assertEqual([f.read_text() for f in L.ledger_files()], before)


if __name__ == "__main__":
    unittest.main()
