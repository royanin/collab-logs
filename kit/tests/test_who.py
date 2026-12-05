"""Who is working: agent, model, person (tools/who.py)."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from test_collab import Project, _claude, _w  # noqa: E402
import doctor as D  # noqa: E402
import lint_log as LL  # noqa: E402
import log_row as R  # noqa: E402
import task as T  # noqa: E402
import usage_common as C  # noqa: E402
import usage_ledger as L  # noqa: E402
import who as W  # noqa: E402


class AgentOf(unittest.TestCase):
    def test_the_nearest_agent_process_wins_over_the_variables(self):
        both = {"CLAUDECODE": "1", "CODEX_THREAD_ID": "t"}
        self.assertEqual(W.agent_of(both, ["zsh", "codex", "zsh", "claude"]), ("codex", "process"))
        self.assertEqual(W.agent_of(both, ["zsh", "node", "claude", "codex"])[0], "claude")

    def test_variables_decide_when_no_process_is_readable_and_only_one_family_is_set(self):
        self.assertEqual(W.agent_of({"CODEX_THREAD_ID": "t"}, []), ("codex", "environment"))
        self.assertEqual(W.agent_of({"CLAUDECODE": "1"}, []), ("claude", "environment"))

    def test_both_families_without_a_process_are_unknown_not_a_guess_and_no_agent_at_all_is_a_person(self):
        self.assertEqual(W.agent_of({"CLAUDECODE": "1", "CODEX_CI": "1"}, [])[0], "unknown")
        self.assertEqual(W.agent_of({}, ["zsh"])[0], "human")


class Detect(Project):
    def test_a_persons_statement_comes_first_and_a_declaration_only_fills_a_gap(self):
        w = W.detect(env={"COLLAB_WHO": "codex/gpt-x", "CLAUDECODE": "1"}, procs=["claude"], user="Ann")
        self.assertEqual((w["agent"], w["model"], w["how"]), ("codex", "gpt-x", "COLLAB_WHO"))
        w = W.detect("claude", "claude-y", env={}, procs=[], user="Ann")                       # nothing detected: the declaration is used
        self.assertEqual((W.text(w), w["how"]), ("claude/claude-y · Ann", "declared (nothing was detected)"))

    def test_a_declared_model_never_overrides_the_one_in_the_transcript(self):
        proj = self.d / "claude-home" / "p"
        proj.mkdir(parents=True)
        L.CLAUDE_HOME = proj.parent
        _w(proj / "SID1.jsonl", [_claude("2026-10-28T10:00:00.000Z", "r1", 5)])
        env = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "SID1"}
        w = W.detect("codex", "gpt-5", env=env, procs=["claude"], user="Ann")
        self.assertEqual((w["agent"], w["model"]), ("claude", "claude-x"))
        self.assertIn("declared 'codex' ignored", w["how"])
        self.assertIn("declared model 'gpt-5' ignored", w["how"])
        w = W.detect("claude", "claude-z", env={"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "NOPE"}, procs=["claude"], user="Ann")    # no transcript: the declared model fills the gap
        self.assertEqual((w["agent"], w["model"]), ("claude", "claude-z"))

    def test_no_agent_at_all_is_a_person_and_an_undecidable_case_says_unknown_in_the_cell(self):
        self.assertEqual(W.text(W.detect(env={}, procs=[], user="Ann")), "human · Ann")
        w = W.detect(env={"CLAUDECODE": "1", "CODEX_CI": "1"}, procs=[], user="Ann")
        self.assertEqual((W.text(w), W.trailers(w)), ("unknown · Ann", ["Agent: unknown", "User: Ann"]))
        self.assertEqual(W.trailers(W.detect("claude", "claude-y", env={}, procs=[], user="Ann")), ["Agent: claude/claude-y", "User: Ann"])

    def test_the_model_comes_from_the_sessions_transcript(self):
        proj = self.d / "claude-home" / "p"
        proj.mkdir(parents=True)
        L.CLAUDE_HOME = proj.parent
        _w(proj / "SID1.jsonl", [_claude("2026-10-28T10:00:00.000Z", "r1", 5, effort="high")])
        w = W.detect(env={"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "SID1"}, procs=["claude"], user="Ann")
        self.assertEqual((w["model"], w["effort"], W.text(w)), ("claude-x", "high", "claude/claude-x · Ann"))

    def test_a_codex_session_with_no_call_yet_still_gives_its_model_from_the_turn_record(self):
        home = self.d / "codex-home" / "2026" / "10" / "28"
        home.mkdir(parents=True)
        L.CODEX_HOME = self.d / "codex-home"
        _w(home / "rollout-2026-10-28T10-00-00-TID9.jsonl",
           [{"timestamp": "2026-10-28T10:00:00.000Z", "type": "session_meta", "payload": {"id": "TID9", "cwd": "/x"}},
            {"timestamp": "2026-10-28T10:00:00.000Z", "type": "turn_context", "payload": {"model": "gpt-x", "effort": "low"}}])
        w = W.detect(env={"CODEX_THREAD_ID": "TID9"}, procs=[], user="Ann")
        self.assertEqual((w["agent"], w["model"], w["effort"]), ("codex", "gpt-x", "low"))

    def test_with_both_families_set_the_transcript_written_last_decides(self):
        import os
        cl = self.d / "ch" / "p"
        cl.mkdir(parents=True)
        cx = self.d / "xh"
        cx.mkdir()
        L.CLAUDE_HOME, L.CODEX_HOME = cl.parent, cx
        _w(cl / "CS.jsonl", [_claude("2026-10-28T10:00:00.000Z", "r1", 5)])
        _w(cx / "rollout-1-XS.jsonl", [{"timestamp": "2026-10-28T10:00:00.000Z", "type": "session_meta", "payload": {"id": "XS", "cwd": "/x"}}])
        os.utime(cl / "CS.jsonl", (1000, 1000))
        os.utime(cx / "rollout-1-XS.jsonl", (2000, 2000))
        env = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "CS", "CODEX_THREAD_ID": "XS"}
        self.assertEqual(W.detect(env=env, procs=[], user="A")["agent"], "codex")
        os.utime(cl / "CS.jsonl", (3000, 3000))
        self.assertEqual(W.detect(env=env, procs=[], user="A")["agent"], "claude")
        self.assertEqual(W.detect(env={"CLAUDECODE": "1", "CODEX_CI": "1"}, procs=[], user="A")["agent"], "unknown", "no transcript found: no guess")


NO_AGENT = {k: "" for k in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_CI", "COLLAB_WHO")}      # this session's own markers must not leak into a test


class Journal(Project):
    def _start(self, *args, env=None):
        with unittest.mock.patch.dict("os.environ", {**NO_AGENT, **(env or {})}, clear=False), unittest.mock.patch.object(W, "ancestry", return_value=[]), contextlib.redirect_stdout(io.StringIO()) as out:
            T.main(["start", "2026-01-02-x", *args])
        return json.loads(C.tasks_file(C.git_user()).read_text().splitlines()[-1]), out.getvalue()

    def test_an_event_records_who_issued_it_and_keeps_the_scope_as_it_was(self):
        row, out = self._start("--by-agent", "codex", "--model", "gpt-x")
        self.assertEqual((row["agent"], row["by_agent"], row["by_model"], row["by_how"]), ("any", "codex", "gpt-x", "declared (nothing was detected)"))
        self.assertIn("by codex/gpt-x", out)

    def test_when_detection_cannot_decide_the_event_says_unknown_and_the_output_asks_for_a_declaration(self):
        row, out = self._start(env={"CLAUDECODE": "1", "CODEX_CI": "1", "CLAUDE_CODE_SESSION_ID": "", "CODEX_THREAD_ID": "", "COLLAB_WHO": ""})
        self.assertEqual((row["agent"], row["by_agent"], row["by_model"]), ("any", "unknown", "unknown"))
        self.assertIn("--by-agent", out)

    def test_a_person_with_no_agent_is_recorded_as_human(self):
        import os
        clean = {k: "" for k in list(os.environ) if k.startswith(("CLAUDE", "CODEX", "COLLAB_WHO"))}
        row, out = self._start(env=clean)
        self.assertEqual(row["by_agent"], "human")
        self.assertNotIn("--by-agent", out)

    def test_the_task_doc_says_who_started_it(self):
        tpl = self.root / C.CFG["tasks"]["template"]
        tpl.parent.mkdir(parents=True, exist_ok=True)
        tpl.write_text((Path(__file__).resolve().parents[1] / "templates" / "task_doc.md.tmpl").read_text())
        self._start("--by-agent", "claude", "--model", "claude-x")
        doc = next((self.root / C.CFG["records"]["tasks"]).glob("*.md")).read_text()
        self.assertIn(f"started_by: claude/claude-x · {C.git_user()}", doc)


LOG_BY = "# Log\n\n| Date | Area | What happened | Pointer | By |\n|---|---|---|---|---|\n"
LOG_OLD = "# Log\n\n| Date | Area | What happened | Pointer |\n|---|---|---|---|\n"


class LintBy(unittest.TestCase):
    def test_a_log_with_a_by_column_wants_the_cell_and_a_log_without_one_is_judged_on_four(self):
        row4 = "| 2026-01-02 | `x` | did it | task:t |"
        self.assertEqual(LL.lint((LOG_OLD + row4).splitlines()), [])
        msgs = [m for _, m in LL.lint((LOG_BY + row4).splitlines())]
        self.assertEqual(len(msgs), 1)
        self.assertIn("no `by` cell", msgs[0])
        self.assertEqual(LL.lint((LOG_BY + row4 + " claude/claude-x · Ann |").splitlines()), [])

    def test_unknown_is_reported_and_the_by_cell_does_not_count_toward_the_length(self):
        msgs = [m for _, m in LL.lint((LOG_BY + "| 2026-01-02 | `x` | did it | task:t | unknown · Ann |").splitlines())]
        self.assertTrue(len(msgs) == 1 and "could not be detected" in msgs[0])
        text = "a" * 110
        row = f"| 2026-01-02 | `x` | {text} | task:t | claude/a-very-long-model-name-for-the-test · Ann Lee |"
        self.assertGreater(len(row), 150)
        self.assertEqual(LL.lint((LOG_BY + row).splitlines()), [])


class LogRow(Project):
    def _log(self, text=LOG_BY):
        f = self.root / "plan" / "LOG.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        return f

    def _add(self, *args, env=None):
        with unittest.mock.patch.dict("os.environ", {**NO_AGENT, **(env or {})}, clear=False), unittest.mock.patch.object(W, "ancestry", return_value=[]), \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            rc = R.main(["add", *args])
        return rc, out.getvalue(), err.getvalue()

    def test_a_row_is_appended_with_the_by_cell_and_the_pointer_from_the_task(self):
        f = self._log()
        rc, out, _ = self._add("--area", "kit", "--text", "did a | thing", "--task", "2026-01-02-x", "--date", "2026-01-02", "--by-agent", "codex", "--model", "gpt-x")
        self.assertEqual(rc, 0)
        self.assertEqual(f.read_text().splitlines()[-1], f"| 2026-01-02 | `kit` | did a / thing | task:2026-01-02-x | codex/gpt-x · {C.git_user()} |")
        self.assertEqual(LL.lint(f.read_text().splitlines()), [])

    def test_the_active_task_is_the_default_pointer_and_none_is_an_error(self):
        f = self._log()
        rc, _, err = self._add("--area", "kit", "--text", "x", "--by-agent", "human")
        self.assertEqual(rc, 2)
        self.assertIn("no task is active", err)
        C.tasks_file(C.git_user()).parent.mkdir(parents=True, exist_ok=True)
        C.tasks_file(C.git_user()).write_text(json.dumps({"ts": "2000-01-01T00:00:00.000Z", "event": "start", "task": "t1", "agent": "any", "git_user": C.git_user()}) + "\n")
        rc, out, _ = self._add("--area", "kit", "--text", "x", "--by-agent", "human")
        self.assertEqual(rc, 0)
        self.assertIn("| task:t1 | human · ", f.read_text())

    def test_a_row_over_the_limit_is_refused_and_nothing_is_written(self):
        f = self._log()
        before = f.read_text()
        rc, _, err = self._add("--area", "kit", "--text", "x" * 200, "--task", "t", "--by-agent", "human")
        self.assertEqual((rc, f.read_text()), (1, before))
        self.assertIn("limit 150", err)

    def test_an_older_log_gets_a_four_cell_row_and_an_undetected_agent_warns(self):
        f = self._log(LOG_OLD)
        rc, _, _ = self._add("--area", "kit", "--text", "x", "--task", "t", "--by-agent", "human")
        self.assertEqual((rc, f.read_text().splitlines()[-1].count("|")), (0, 5))
        f = self._log()
        rc, _, err = self._add("--area", "kit", "--text", "x", "--task", "t", env={"CLAUDECODE": "1", "CODEX_CI": "1"})
        self.assertEqual(rc, 0)
        self.assertIn("could not be detected", err)
        self.assertIn("| unknown · ", f.read_text())


class DoctorProvenance(LogRow):
    def line(self):
        return next((m for lvl, name, m in D.checks(self.root) if name == "LOG provenance"), None)

    def test_doctor_counts_rows_without_by_and_with_unknown_and_stays_quiet_for_an_older_log(self):
        self._log(LOG_BY + "| 2026-01-02 | `x` | a | task:t |\n| 2026-01-03 | `x` | b | task:t | unknown · Ann |\n| 2026-01-04 | `x` | c | task:t | codex/g · Ann |\n")
        self.assertIn("3 row(s): 1 with no `by`, 1 unknown", self.line())
        self._log(LOG_OLD + "| 2026-01-02 | `x` | a | task:t |\n")
        self.assertIsNone(self.line())
        self._log(LOG_BY + "| 2026-01-04 | `x` | c | task:t | codex/g · Ann |\n")
        self.assertIn("each says who wrote it", self.line())


class DoctorRowVsCommit(LogRow):
    def line(self):
        return next((m for lvl, name, m in D.checks(self.root) if name == "LOG row vs commit"), None)

    def _commit(self, row, agent):
        f = self.root / "plan" / "LOG.md"
        self._log((f.read_text() if f.exists() else LOG_BY) + row + "\n")
        g = lambda *a: subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@t", *a], cwd=self.root, capture_output=True, text=True, check=True)
        if not (self.root / ".git").exists():
            g("init", "-q")
        g("add", "plan/LOG.md")
        g("commit", "-q", "-m", "row", *(["--trailer", f"Agent: {agent}"] if agent else []))

    def test_a_row_that_disagrees_with_its_commits_agent_is_listed_and_a_person_or_no_trailer_proves_nothing(self):
        self._commit("| 2026-01-02 | `x` | a | task:t | codex/g · Ann |", "claude/m")
        self.assertIn("1 of 1 agent-signed commit(s) disagree", self.line())
        self._commit("| 2026-01-03 | `x` | b | task:t | codex/g · Ann |", "codex/g")
        self.assertIn("1 of 2", self.line())
        self._commit("| 2026-01-04 | `x` | c | task:t | codex/g · Ann |", "human")
        self.assertIn("1 of 2", self.line())

    def test_no_trailers_means_no_line_at_all(self):
        self._commit("| 2026-01-02 | `x` | a | task:t | codex/g · Ann |", "")
        self.assertIsNone(self.line())


if __name__ == "__main__":
    unittest.main()
