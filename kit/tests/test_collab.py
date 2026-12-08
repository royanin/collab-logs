"""Synthetic-data tests for the kit: usage ledger (dedupe, normalisation, attribution, idempotence, scope), task journal and
task docs, the production-write LOG check, and config defaults. Run: python3 -m unittest discover -s tests -v"""
import json
import os
import re
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import check_log_row as K2  # noqa: E402
import collab_config as K  # noqa: E402
import task as T  # noqa: E402
import usage_common as C  # noqa: E402
import usage_ledger as L  # noqa: E402


def _w(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def _claude(ts, req, out, effort="medium", cwd=None):
    d = {"type": "assistant", "uuid": ts + req, "requestId": req, "timestamp": ts, "sessionId": "S1", "effort": effort,
         "message": {"model": "claude-x", "id": req, "usage": {"input_tokens": 2, "cache_read_input_tokens": 100,
                                                                 "cache_creation_input_tokens": 10, "output_tokens": out}}}
    if cwd:
        d["cwd"] = cwd
    return d


class Project(unittest.TestCase):
    """A throwaway project root, with the modules' module-level paths pointed at it."""
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.root = self.d / "proj"
        self.root.mkdir()
        self._saved = (C.ROOT, C.CFG, C.USAGE_DIR, C.TASKS, L.CLAUDE_HOME, L.CODEX_HOME)
        self.use(self.root)

    def use(self, root, toml=""):
        (root / "collab.toml").write_text(toml)
        C.ROOT, C.CFG = root, K.load(root)
        C.USAGE_DIR = root / C.CFG["records"]["usage"]
        C.TASKS = C.USAGE_DIR / "tasks.jsonl"

    def tearDown(self):
        C.ROOT, C.CFG, C.USAGE_DIR, C.TASKS, L.CLAUDE_HOME, L.CODEX_HOME = self._saved


class Ledger(Project):
    def test_claude_streamed_request_counts_once_with_final_output(self):
        p = self.d / "S1.jsonl"
        _w(p, [_claude("2026-10-28T10:00:00.000Z", "r1", 5), _claude("2026-10-28T10:00:01.000Z", "r1", 50),
               _claude("2026-10-28T10:01:00.000Z", "r2", 7)])
        self.assertEqual([c.output for c in L.read_claude(p).calls], [50, 7])

    def test_claude_skips_synthetic_and_zero_usage_records(self):
        p = self.d / "S1.jsonl"
        syn = _claude("2026-10-28T10:00:00.000Z", "r1", 5)
        syn["message"]["model"] = "<synthetic>"
        zero = _claude("2026-10-28T10:01:00.000Z", "r2", 0)
        zero["message"]["usage"] = {"input_tokens": 0, "output_tokens": 0}
        _w(p, [syn, zero, _claude("2026-10-28T10:02:00.000Z", "r3", 9)])
        self.assertEqual([c.output for c in L.read_claude(p).calls], [9])

    def _codex(self, totals, cwd="/x"):
        p = self.d / "rollout-x.jsonl"
        tc = lambda ts, tot, i, c: {"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"total_tokens": tot}, "last_token_usage": {"input_tokens": i, "cached_input_tokens": c,
                                                                              "cache_write_input_tokens": 0, "output_tokens": 4, "reasoning_output_tokens": 1}}}}
        _w(p, [{"timestamp": "2026-10-28T10:00:00.000Z", "type": "session_meta", "payload": {"id": "C1", "cwd": cwd}},
               {"timestamp": "2026-10-28T10:00:00.000Z", "type": "turn_context", "payload": {"model": "gpt-x", "effort": "high"}}]
              + [tc(f"2026-10-28T10:00:0{n}.000Z", *t) for n, t in enumerate(totals, 1)])
        return p

    def test_codex_cached_is_subset_of_input_and_repeated_total_is_one_call(self):
        t = L.read_codex(self._codex([(104, 100, 90), (104, 100, 90), (300, 192, 100)]))
        self.assertEqual([(c.input_uncached, c.cache_read, c.model, c.effort) for c in t.calls],
                         [(10, 90, "gpt-x", "high"), (92, 100, "gpt-x", "high")])

    def test_codex_sum_of_calls_equals_final_cumulative_total(self):
        t = L.read_codex(self._codex([(104, 100, 90), (300, 192, 100)]))       # second call: 192 in + 4 out = 196; 104 + 196 = 300
        self.assertEqual(sum(c.input_uncached + c.cache_read + c.output for c in t.calls), 300)

    def test_one_session_two_tasks_split_by_call_time(self):
        p = self.d / "S1.jsonl"
        _w(p, [_claude("2026-10-28T10:00:00.000Z", "r1", 1), _claude("2026-10-28T11:00:00.000Z", "r2", 1),
               _claude("2026-10-28T12:00:00.000Z", "r3", 1)])
        ev = [{"ts": "2026-10-28T09:00:00.000Z", "event": "start", "task": "a", "agent": "any"},
              {"ts": "2026-10-28T10:30:00.000Z", "event": "start", "task": "b", "agent": "any"},
              {"ts": "2026-10-28T11:30:00.000Z", "event": "end", "task": "unassigned", "agent": "any"}]
        sl = L.slice_transcript(L.read_claude(p), "", ev, "u", "o")
        self.assertEqual(sorted((k[3], v["api_calls"]) for k, v in sl.items()), [("a", 1), ("b", 1), ("unassigned", 1)])

    def test_agent_specific_event_overrides_any_only_for_that_agent(self):
        ev = [{"ts": "2026-10-28T09:00:00.000Z", "event": "start", "task": "a", "agent": "any"},
              {"ts": "2026-10-28T10:00:00.000Z", "event": "start", "task": "b", "agent": "codex"}]
        ts = C.parse_ts("2026-10-28T11:00:00.000Z")
        self.assertEqual((C.task_at(ev, ts, "claude"), C.task_at(ev, ts, "codex")), ("a", "b"))

    def test_one_task_across_two_sessions_sums_in_the_report(self):
        for sid, ts in (("S1", "2026-10-28T10:00:00.000Z"), ("S2", "2026-10-29T10:00:00.000Z")):
            p = self.d / f"{sid}.jsonl"
            r = _claude(ts, "r" + sid, 3)
            r["sessionId"] = sid
            _w(p, [r])
            ev = [{"ts": "2026-10-28T00:00:00.000Z", "event": "start", "task": "t", "agent": "any"}]
            L.upsert(L.slice_transcript(L.read_claude(p), "", ev, "u", "o"), "u", False)
        rows = [r for f in L.ledger_files() for r in L.read_rows(f)]
        self.assertEqual((len(rows), {r["task_id"] for r in rows}, sum(int(r["output"]) for r in rows)), (2, {"t"}, 6))

    def _row(self, task, first, last, calls=1, sid="S1", model="m"):
        return {"agent": "claude", "session_id": sid, "task_id": task, "first_ts": first, "through_ts": last, "api_calls": str(calls), "model": model}

    def test_attribute_gaps_moves_orientation_to_the_next_task_and_wrap_up_to_the_previous(self):
        rows = [self._row("unassigned", "2026-10-28T10:00:00.000Z", "2026-10-28T10:01:00.000Z"),
                self._row("a", "2026-10-28T10:02:00.000Z", "2026-10-28T10:30:00.000Z"),
                self._row("unassigned", "2026-10-28T10:31:00.000Z", "2026-10-28T10:32:00.000Z"),
                self._row("b", "2026-10-28T11:00:00.000Z", "2026-10-28T11:30:00.000Z"),
                self._row("unassigned", "2026-10-28T11:40:00.000Z", "2026-10-28T11:41:00.000Z")]
        got = C.attribute_gaps(rows)
        self.assertEqual([r["task_id"] for r in got], ["a", "a", "a", "b", "b"])
        self.assertEqual([bool(r.get("inferred")) for r in got], [True, False, True, False, True])

    def test_attribute_gaps_leaves_a_session_without_a_task_and_other_sessions_alone(self):
        rows = [self._row("unassigned", "2026-10-28T10:00:00.000Z", "2026-10-28T10:01:00.000Z", sid="S1"),
                self._row("unassigned", "2026-10-28T10:00:00.000Z", "2026-10-28T10:01:00.000Z", sid="S2"),
                self._row("a", "2026-10-28T10:02:00.000Z", "2026-10-28T10:03:00.000Z", sid="S2")]
        got = C.attribute_gaps(rows)
        self.assertEqual([r["task_id"] for r in got], ["unassigned", "a", "a"])
        self.assertEqual([r["task_id"] for r in rows], ["unassigned", "unassigned", "a"], "the input rows are not changed")

    def test_report_with_attribute_gaps_keeps_the_total_and_says_how_much_is_inferred(self):
        import contextlib
        import io
        p = self.d / "S1.jsonl"
        _w(p, [_claude("2026-10-28T10:00:00.000Z", "r1", 1), _claude("2026-10-28T10:01:00.000Z", "r2", 2),
               _claude("2026-10-28T10:05:00.000Z", "r3", 3), _claude("2026-10-28T10:30:00.000Z", "r4", 4)])
        ev = [{"ts": "2026-10-28T10:02:00.000Z", "event": "start", "task": "a", "agent": "any"},
              {"ts": "2026-10-28T10:20:00.000Z", "event": "end", "task": "a", "agent": "any"}]
        L.upsert(L.slice_transcript(L.read_claude(p), "", ev, "u", "o"), "u", False)

        def run(*extra):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                L.main(["report", "--by", "task", *extra])
            return [l.split() for l in buf.getvalue().splitlines() if l.split()[:1] in (["a"], ["unassigned"])]
        plain, view = run(), run("--attribute-gaps")
        self.assertEqual({r[0]: r[1] for r in plain}, {"unassigned": "3", "a": "1"})
        self.assertEqual(view, [["a", "4", "3"] + view[0][3:]])
        self.assertEqual(sum(int(r["api_calls"]) for f in L.ledger_files() for r in L.read_rows(f)), 4, "the ledger is untouched")

    def test_watermark_makes_a_second_pass_count_nothing_and_idle_gaps_are_capped(self):
        p = self.d / "S1.jsonl"
        _w(p, [_claude("2026-10-28T10:00:00.000Z", "r1", 1), _claude("2026-10-28T20:00:00.000Z", "r2", 1)])
        t = L.read_claude(p)
        sl = L.slice_transcript(t, "", [], "u", "o")
        self.assertEqual(sum(v["active_s"] for v in sl.values()), L.IDLE_CAP_S)
        self.assertEqual(L.slice_transcript(t, "2026-10-28T20:00:00.000Z", [], "u", "o"), {})
        part = L.slice_transcript(t, "2026-10-28T10:00:00.000Z", [], "u", "o")
        self.assertEqual(sum(v["api_calls"] for v in part.values()), 1)

    def test_upsert_merges_rows_with_the_same_key(self):
        p = self.d / "S1.jsonl"
        _w(p, [_claude("2026-10-28T10:00:00.000Z", "r1", 3), _claude("2026-10-28T10:01:00.000Z", "r2", 4)])
        L.upsert(L.slice_transcript(L.read_claude(p), "", [], "u", "o"), "u", False)
        wm = L.watermarks()
        self.assertEqual(wm[("claude", "S1")], "2026-10-28T10:01:00.000Z")
        _w(p, [_claude("2026-10-28T10:00:00.000Z", "r1", 3), _claude("2026-10-28T10:01:00.000Z", "r2", 4),
               _claude("2026-10-28T10:02:00.000Z", "r3", 5)])
        L.upsert(L.slice_transcript(L.read_claude(p), wm[("claude", "S1")], [], "u", "o"), "u", False)
        rows = [r for f in L.ledger_files() for r in L.read_rows(f)]
        self.assertEqual((len(rows), int(rows[0]["api_calls"]), int(rows[0]["output"])), (1, 3, 12))

    def test_ledger_holds_counts_not_content(self):
        p = self.d / "S1.jsonl"
        r = _claude("2026-10-28T10:00:00.000Z", "r1", 3)
        r["message"]["content"] = [{"type": "text", "text": "SECRET-PROMPT-TEXT"}]
        _w(p, [r])
        L.upsert(L.slice_transcript(L.read_claude(p), "", [], "u", "o"), "u", False)
        self.assertNotIn("SECRET-PROMPT-TEXT", "".join(f.read_text() for f in L.ledger_files()))

    def test_scope_is_the_launch_directory_not_a_name_prefix(self):
        root = str(C.ROOT)
        self.assertTrue(L.in_project(root) and L.in_project(root + "/sub") and L.in_project(root + "/.claude/worktrees/w"))
        self.assertFalse(L.in_project(root + "2") or L.in_project(str(C.ROOT.parent)) or L.in_project(str(C.ROOT.parent / "other")))
        p = self.d / "S1.jsonl"
        _w(p, [{"type": "user", "cwd": "/somewhere/else"}, {"type": "user", "cwd": root}])
        self.assertEqual(L.claude_cwd(p), "/somewhere/else")

    def test_sweep_finds_only_sessions_launched_in_this_project(self):
        ch, cx = self.d / "claude", self.d / "codex"
        L.CLAUDE_HOME, L.CODEX_HOME = ch, cx
        enc = lambda p: re.sub(r"[^A-Za-z0-9]", "-", str(p))
        mine, collide, other = enc(self.root), enc(str(self.root) + "2"), "-elsewhere"
        for folder, cwd, name in ((mine, str(self.root), "in.jsonl"), (mine + "-sub", str(self.root) + "/sub", "sub.jsonl"),
                                  (collide, str(self.root) + "2", "collide.jsonl"), (other, "/elsewhere", "out.jsonl")):
            (ch / folder).mkdir(parents=True)
            _w(ch / folder / name, [{"type": "user", "cwd": cwd}, _claude("2026-10-28T10:00:00.000Z", "r" + name, 1)])
        (cx / "2026/10/28").mkdir(parents=True)
        for name, cwd in (("rollout-a.jsonl", str(self.root)), ("rollout-b.jsonl", "/elsewhere")):
            _w(cx / "2026/10/28" / name, [{"timestamp": "2026-10-28T10:00:00.000Z", "type": "session_meta", "payload": {"id": name, "cwd": cwd}}])
        got = sorted((a, p.name) for a, p in L.sweep_paths({}))
        self.assertEqual(got, [("claude", "in.jsonl"), ("claude", "sub.jsonl"), ("codex", "rollout-a.jsonl")])


class Tasks(Project):
    def test_start_writes_journal_and_creates_task_doc_from_template(self):
        (self.root / "docs/collab").mkdir(parents=True)
        (self.root / "docs/collab/task_doc.template.md").write_text("task: {{task}} opened {{date}} by {{user}} ({{agent}})\n")
        self.assertEqual(T.main(["start", "2026-01-15-demo", "--agent", "claude"]), 0)
        ev = C.load_events()
        self.assertEqual((ev[-1]["event"], ev[-1]["task"], ev[-1]["agent"]), ("start", "2026-01-15-demo", "claude"))
        doc = self.root / "plan/tasks/2026-01-15-demo.md"
        self.assertTrue(doc.exists())
        self.assertIn("task: 2026-01-15-demo opened ", doc.read_text())
        doc.write_text("edited\n")
        T.main(["start", "2026-01-15-demo", "--agent", "claude"])          # a second start never overwrites the doc
        self.assertEqual(doc.read_text(), "edited\n")

    def test_missing_template_does_not_block_declaring_a_task(self):
        self.assertEqual(T.main(["start", "demo", "--no-doc"]), 0)
        self.assertEqual(T.main(["start", "demo"]), 0)
        self.assertEqual(len(C.load_events()), 2)

    def test_bad_slug_and_unknown_agent_are_rejected(self):
        with self.assertRaises(SystemExit):
            T.main(["start", "Bad Slug"])
        with self.assertRaises(SystemExit):
            T.main(["start", "ok", "--agent", "nobody"])

    def test_end_means_unassigned(self):
        T.main(["start", "demo", "--no-doc"])
        T.main(["end"])
        self.assertEqual(C.task_at(C.load_events(), datetime.now(timezone.utc), "claude"), C.UNASSIGNED)


class LogCheck(Project):
    TODAY = "2026-01-15"

    def setUp(self):
        super().setUp()
        self.use(self.root, '[production_write]\nglobs = ["data/*.bak-{today}-*", "data/run_logs/{today}*"]\n')
        (self.root / "plan").mkdir()
        (self.root / "data/run_logs").mkdir(parents=True)

    def msg(self, staged=False):
        return K2.check(self.root, C.CFG, self.TODAY, staged)

    def test_no_write_today_is_fine(self):
        (self.root / "plan/LOG.md").write_text("| 2026-01-14 | x | y | z |\n")
        self.assertEqual(self.msg(), "")

    def test_write_without_row_is_flagged_and_with_row_is_fine(self):
        (self.root / "plan/LOG.md").write_text("| 2026-01-14 | x | y | z |\n")
        (self.root / f"data/db.bak-{self.TODAY}-pre").write_text("")
        self.assertIn("no row starting", self.msg())
        (self.root / "plan/LOG.md").write_text(f"| 2026-01-14 | x | y | z |\n| {self.TODAY} | x | y | z |\n")
        self.assertEqual(self.msg(), "")

    def test_only_one_of_two_patterns_matching_still_counts(self):
        # regression: a shell `ls` over several globs failed when ONE had no match and silently disabled the check
        (self.root / "plan/LOG.md").write_text("")
        (self.root / f"data/run_logs/{self.TODAY}-run.log").write_text("")
        self.assertIn("run_logs", self.msg())

    def test_command_trigger(self):
        self.use(self.root, '[production_write]\ncommand = "test -f data/flag-$COLLAB_TODAY"\n')
        (self.root / "plan/LOG.md").write_text("")
        self.assertEqual(self.msg(), "")
        (self.root / f"data/flag-{self.TODAY}").write_text("")
        self.assertIn("flag-", self.msg())

    def test_unconfigured_or_unadopted_project_is_silent(self):
        self.use(self.root, "")
        (self.root / "plan/LOG.md").write_text("")
        (self.root / f"data/db.bak-{self.TODAY}-pre").write_text("")
        self.assertEqual(self.msg(), "")                       # no patterns configured
        self.use(self.root, '[production_write]\nglobs = ["data/*.bak-{today}-*"]\n')
        (self.root / "plan/LOG.md").unlink()
        self.assertEqual(self.msg(), "")                       # no LOG yet


class Config(unittest.TestCase):
    def test_defaults_and_partial_override(self):
        d = Path(tempfile.mkdtemp())
        self.assertEqual(K.load(d)["records"]["usage"], "plan/usage")
        (d / "collab.toml").write_text('[records]\nusage = "ops/usage"\n[log]\nenforce = true\n')
        c = K.load(d)
        self.assertEqual((c["records"]["usage"], c["records"]["log"], c["log"]["enforce"], c["log"]["row_max_chars"]),
                         ("ops/usage", "plan/LOG.md", True, 150))

    def test_shipped_template_parses_with_either_reader(self):
        text = (Path(__file__).parent.parent / "templates/collab.toml.tmpl").read_text()
        mini = K._loads_minimal(text)
        self.assertEqual((mini["collab_version"], mini["log"]["enforce"], mini["inventory"]["ignore"][0]), ("0.1", False, "**/templates/**"))
        if K._tomllib:
            self.assertEqual(K._tomllib.loads(text), mini)      # the fallback reader agrees with tomllib on the shipped file

    def test_fallback_reader_matches_tomllib_on_the_subset_collab_toml_uses(self):
        if not K._tomllib:
            self.skipTest("tomllib not available")
        text = ('project = "a # not a comment"   # a comment\nn = 3\nf = 1.5\nb = true\n[x]\nlist = [\n  "one",   # first\n  \'two\',\n]\n'
                'inline = ["a", "b"]\n[x.y]\nk = "v\\"q"\n')
        self.assertEqual(K._loads_minimal(text), K._tomllib.loads(text))

    def test_unsupported_toml_is_an_error_not_silence(self):
        with self.assertRaises(K.ConfigError):
            K._loads_minimal("t = { a = 1 }\n")
        d = Path(tempfile.mkdtemp())
        (d / "collab.toml").write_text("this is not toml\n")
        with self.assertRaises(K.ConfigError):
            K.load(d)


# ------------------------------------------------------------------ F12 / F22: failures must be visible, never silent
import json as _json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import stat  # noqa: E402
import doctor as D  # noqa: E402

KIT = Path(__file__).resolve().parent.parent


class CheckExitCodes(unittest.TestCase):
    def run_check(self, root, *args):
        return subprocess.run([sys.executable, str(KIT / "tools/check_log_row.py"), str(root), *args], capture_output=True, text=True)

    def test_exit_0_for_fine_1_for_a_problem_2_for_a_crash(self):
        d = Path(tempfile.mkdtemp())
        (d / "plan").mkdir()
        (d / "plan/LOG.md").write_text("")
        (d / "collab.toml").write_text('[production_write]\nglobs = ["flag-{today}"]\n')
        self.assertEqual(self.run_check(d).returncode, 0)
        today = __import__("datetime").date.today().isoformat()
        (d / f"flag-{today}").write_text("")
        r = self.run_check(d)
        self.assertEqual((r.returncode, "no row starting" in r.stdout), (1, True))
        (d / "collab.toml").write_text("not = valid = toml ===\n")
        r = self.run_check(d)
        self.assertEqual((r.returncode, r.stdout, "could not run" in r.stderr), (2, "", True))


class Doctor(Project):
    def levels(self):
        return {name: lvl for lvl, name, _ in D.checks(self.root)}

    def test_flags_hooks_path_unset_and_clean_error_log(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        lv = self.levels()
        self.assertEqual((lv["git hooks"], lv["hook errors"]), ("WARN", "OK"))

    def test_error_log_and_ignored_ledger_path_are_reported(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / ".gitignore").write_text("plan/**\n")
        (self.root / ".collab").mkdir()
        (self.root / ".collab/hook_errors.log").write_text("2026-12-02T00:00:00Z\tusage-ledger\trc=1 boom\n")
        lv = self.levels()
        self.assertEqual((lv["ledger path"], lv["hook errors"]), ("FAIL", "WARN"))

    def test_old_unrecorded_transcripts_are_flagged_and_recent_ones_are_not(self):
        L.CLAUDE_HOME, L.CODEX_HOME = self.d / "claude", self.d / "codex"
        folder = L.CLAUDE_HOME / re.sub(r"[^A-Za-z0-9]", "-", str(self.root))
        folder.mkdir(parents=True)
        p = folder / "s.jsonl"
        _w(p, [{"type": "user", "cwd": str(self.root)}, _claude("2026-01-01T10:00:00.000Z", "r1", 1)])
        self.assertEqual(self.levels()["transcript expiry"], "OK")
        old = __import__("time").time() - 25 * 86400
        os.utime(p, (old, old))
        self.assertEqual(self.levels()["transcript expiry"], "WARN")
        self.assertIn("record --sweep", [d for lv, n, d in D.checks(self.root) if n == "transcript expiry"][0])

    def test_log_lint_is_reported(self):
        (self.root / "plan").mkdir()
        (self.root / "plan/LOG.md").write_text("| Date | Area | What | Pointer |\n|---|---|---|---|\n| 2026-01-01 | `a` | ok | p |\n")
        self.assertEqual(self.levels()["LOG lint"], "OK")
        (self.root / "plan/LOG.md").write_text((self.root / "plan/LOG.md").read_text() + "| 2026-01-02 | `a` | " + "x" * 200 + " | p |\n")
        self.assertEqual(self.levels()["LOG lint"], "WARN")

    def test_bad_config_is_a_fail(self):
        (self.root / "collab.toml").write_text("not = valid = toml ===\n")
        self.assertEqual(self.levels()["collab.toml"], "FAIL")

    def test_edited_kit_file_is_reported_from_the_manifest(self):
        (self.root / "docs/collab").mkdir(parents=True)
        (self.root / "f.txt").write_text("one")
        import hashlib
        (self.root / "docs/collab/MANIFEST").write_text(hashlib.sha256(b"one").hexdigest() + "  f.txt\n")
        self.assertEqual(self.levels()["kit files"], "OK")
        (self.root / "f.txt").write_text("edited")
        self.assertEqual(self.levels()["kit files"], "WARN")


class LogLint(unittest.TestCase):
    import lint_log as LL

    ROWS = ["| Date | Area | What | Pointer |", "|---|---|---|---|",
            "| 2026-01-02 | `a` | one | task:x |", "| 2026-01-03 | `b` | two | task:y |"]

    def test_clean_log_has_no_problems(self):
        self.assertEqual(self.LL.lint(self.ROWS), [])

    def test_long_row_bad_date_missing_cells_and_prose_are_reported(self):
        rows = self.ROWS + ["| 2026-01-04 | `a` | " + "x" * 160 + " | p |", "| 2026-13-40 | `a` | bad date | p |",
                            "| 2026-01-05 | `a` | only three |", "| 2026-01-06 | | no area | p |", "| 2026-01-07 | `a` | no pointer | |",
                            "A paragraph that does not belong here."]
        msgs = [m for _, m in self.LL.lint(rows)]
        self.assertTrue(any("characters (limit 150)" in m for m in msgs))
        self.assertEqual(sum("not a valid row" in m for m in msgs), 2)
        self.assertTrue(any(m == "empty area" for m in msgs))
        self.assertTrue(any("empty pointer" in m for m in msgs))
        self.assertTrue(any("not a table row" in m for m in msgs))

    def test_date_order_ranges_and_equal_dates(self):
        ok = self.ROWS + ["| 2026-01-03 | `a` | same day | p |", "| 2026-09-08/09 | `a` | range | p |"]
        self.assertEqual(self.LL.lint(ok), [])
        late = self.ROWS + ["| 2026-01-01 | `a` | goes back | p |"]
        self.assertIn("earlier than the row above", self.LL.lint(late)[0][1])

    def test_only_limits_the_report_but_order_still_uses_the_rows_above(self):
        rows = self.ROWS + ["| 2026-01-01 | `a` | goes back | p |", "| 2026-01-09 | `a` | " + "y" * 200 + " | p |"]    # lines 5 and 6
        self.assertEqual([n for n, _ in self.LL.lint(rows)], [5, 6])
        self.assertEqual([n for n, _ in self.LL.lint(rows, only={6})], [6])
        self.assertIn("earlier than", self.LL.lint(rows, only={5})[0][1])
        self.assertEqual(self.LL.lint(rows, only=set()), [])

    def test_rows_before_the_table_header_are_ignored(self):
        self.assertEqual(self.LL.lint(["| 2026-01-01 | prose example in the conventions | x |"] + self.ROWS), [])


class Journal(Project):
    """Q8: one task journal per person."""
    def ev(self, user, task, ts="2026-01-01T10:00:00.000Z", event="start", agent="any"):
        return json.dumps({"ts": ts, "event": event, "task": task, "agent": agent, "git_user": user, "os_user": "x"})

    def test_start_writes_the_personal_file_not_the_shared_one(self):
        with unittest.mock.patch.object(C, "git_user", return_value="Ann Lee"):
            T.main(["start", "2026-01-01-a", "--no-doc"])
        self.assertTrue((C.USAGE_DIR / "tasks_Ann-Lee.jsonl").exists())
        self.assertFalse(C.TASKS.exists())

    def test_two_people_never_share_a_file_and_each_sees_only_their_own_task(self):
        with unittest.mock.patch.object(C, "git_user", return_value="Ann"):
            T.main(["start", "2026-01-01-ann", "--no-doc"])
        with unittest.mock.patch.object(C, "git_user", return_value="Bob"):
            T.main(["start", "2026-01-01-bob", "--no-doc"])
        self.assertEqual(sorted(f.name for f in C.USAGE_DIR.glob("tasks_*.jsonl")), ["tasks_Ann.jsonl", "tasks_Bob.jsonl"])
        now = datetime.now(timezone.utc)
        self.assertEqual(C.task_at(C.load_events("Ann"), now, "claude"), "2026-01-01-ann")
        self.assertEqual(C.task_at(C.load_events("Bob"), now, "claude"), "2026-01-01-bob")
        self.assertEqual(len(C.load_events()), 2)

    def test_the_old_shared_file_is_still_read(self):
        C.USAGE_DIR.mkdir(parents=True, exist_ok=True)
        C.TASKS.write_text(self.ev("Ann", "2026-01-01-old") + "\nnot json\n")
        self.assertEqual([e["task"] for e in C.load_events("Ann")], ["2026-01-01-old"])

    def test_split_journal_moves_events_once_and_keeps_the_old_file(self):
        C.USAGE_DIR.mkdir(parents=True, exist_ok=True)
        C.TASKS.write_text(self.ev("Ann", "t1") + "\n" + self.ev("Bob", "t2", "2026-01-01T11:00:00.000Z") + "\n")
        self.assertEqual(T.split_journal(), 0)
        self.assertFalse(C.TASKS.exists())
        self.assertTrue((C.USAGE_DIR / "tasks.jsonl.migrated").exists())
        self.assertEqual([e["task"] for e in C.load_events("Ann")], ["t1"])
        self.assertEqual([e["task"] for e in C.load_events("Bob")], ["t2"])
        self.assertEqual(len(C.load_events()), 2)                       # not read twice
        self.assertEqual(T.split_journal(), 0)                           # nothing left to do

    def test_user_names_become_safe_file_names(self):
        self.assertRegex(C.user_slug("A/B c"), r"^A-B-c-[0-9a-f]{4}$")          # a replaced character adds a short hash of the full name
        self.assertEqual(C.user_slug("A B"), "A-B")                              # spaces alone do not


@unittest.skipUnless(shutil.which("git") and shutil.which("bash") and shutil.which("jq"), "needs git, bash and jq")
class Hooks(unittest.TestCase):
    """The shell hooks, run for real in a throwaway git repo with the kit in its source layout (tools/)."""
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.root = self.d / "proj"
        shutil.copytree(KIT / "tools", self.root / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".githooks").mkdir()
        (self.root / ".claude/hooks").mkdir(parents=True)
        shutil.copy(KIT / "githooks/pre-commit", self.root / ".githooks/pre-commit")
        for f in ("collab_log_reminder.sh", "collab_run_guarded.sh", "collab_session_notice.sh"):
            shutil.copy(KIT / "hooks" / f, self.root / ".claude/hooks" / f)
        for f in list((self.root / ".githooks").iterdir()) + list((self.root / ".claude/hooks").iterdir()):
            f.chmod(f.stat().st_mode | stat.S_IXUSR)
        (self.root / "plan").mkdir()
        (self.root / "plan/LOG.md").write_text("| Date | Area | What | Pointer |\n")
        self.empty = self.d / "empty"
        self.empty.mkdir()
        self.broken = self.d / "broken"
        self.broken.mkdir()
        py = self.broken / "python3"
        py.write_text("#!/bin/sh\necho 'Traceback: boom' >&2\nexit 1\n")
        py.chmod(0o755)
        self.sh("git init -q && git config core.hooksPath .githooks && git config user.name t && git config user.email t@example.com")
        self.today = __import__("datetime").date.today().isoformat()

    def env(self, broken=False, stdin=None):
        e = dict(os.environ, COLLAB_CLAUDE_HOME=str(self.empty), COLLAB_CODEX_HOME=str(self.empty), CLAUDE_PROJECT_DIR=str(self.root),
                 COLLAB_ROOT=str(self.root))
        if broken:
            e["PATH"] = f"{self.broken}:{e['PATH']}"
        else:
            e["PATH"] = f"{Path(sys.executable).parent}:{e['PATH']}"
        return e

    def sh(self, cmd, broken=False, inp=None):
        return subprocess.run(["bash", "-c", cmd], cwd=self.root, env=self.env(broken), capture_output=True, text=True, input=inp)

    def commit(self, broken=False):
        (self.root / ".gitignore").write_text(".collab/\n")
        (self.root / "x.txt").write_text(str(__import__("time").time()))
        return self.sh("git add -A && git commit -q -m c", broken)

    def errlog(self):
        p = self.root / ".collab/hook_errors.log"
        return p.read_text().splitlines() if p.exists() else []

    def test_pre_commit_with_a_broken_python_reports_and_logs_and_never_shows_an_empty_warning(self):
        r = self.commit(broken=True)
        self.assertEqual(r.returncode, 0)                                   # never blocks the commit
        self.assertIn("usage-ledger could not run", r.stderr)
        self.assertIn("check-log-row could not run", r.stderr)
        self.assertNotIn("WARNING (pre-commit): \n", r.stderr)              # F22: no empty warning
        self.assertEqual(len(self.errlog()), 2)

    def test_pre_commit_warns_then_blocks_when_enforce_is_on(self):
        (self.root / "collab.toml").write_text('[production_write]\nglobs = ["flag-{today}"]\n')
        (self.root / f"flag-{self.today}").write_text("")
        r = self.commit()
        self.assertEqual(r.returncode, 0)
        self.assertIn("WARNING (pre-commit): A production write", r.stderr)
        (self.root / "collab.toml").write_text('[log]\nenforce = true\n[production_write]\nglobs = ["flag-{today}"]\n')
        r = self.commit()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ERROR (pre-commit)", r.stderr)
        with open(self.root / "plan/LOG.md", "a") as f:
            f.write(f"| {self.today} | `x` | y | z |\n")
        self.assertEqual(self.commit().returncode, 0)
        self.assertEqual(self.errlog(), [])

    def test_stop_hook_blocks_once_says_so_when_the_check_cannot_run_and_respects_stop_hook_active(self):
        (self.root / "collab.toml").write_text('[production_write]\nglobs = ["flag-{today}"]\n')
        (self.root / f"flag-{self.today}").write_text("")
        hook = ".claude/hooks/collab_log_reminder.sh"
        r = self.sh(hook, inp="{}")
        self.assertEqual(_json.loads(r.stdout)["decision"], "block")
        self.assertEqual(self.sh(hook, inp='{"stop_hook_active": true}').stdout, "")
        r = self.sh(hook, broken=True, inp="{}")
        out = _json.loads(r.stdout)
        self.assertNotIn("decision", out)                                   # a crash must not block the agent ...
        self.assertIn("could not run", out["systemMessage"])               # ... but must be said
        self.assertEqual(len(self.errlog()), 1)

    def test_run_guarded_passes_stdin_through_logs_failures_and_always_exits_0(self):
        guard = ".claude/hooks/collab_run_guarded.sh"
        r = self.sh(f"{guard} copy sh -c \'cat > got.txt\'", inp="hello")
        self.assertEqual((r.returncode, (self.root / "got.txt").read_text(), self.errlog()), (0, "hello", []))
        r = self.sh(f"{guard} failing sh -c \'echo oops >&2; exit 3\'")
        self.assertEqual(r.returncode, 0)
        self.assertIn("failing could not run", r.stderr)
        self.assertRegex(self.errlog()[0], r"failing\trc=3 oops")

    def nudge(self, on: bool):
        (self.root / "collab.toml").write_text(f"[tasks]\nnudge = {'true' if on else 'false'}\n")

    def test_session_notice_is_silent_when_clean_and_valid_json_when_not(self):
        hook = ".claude/hooks/collab_session_notice.sh"
        self.nudge(False)
        self.assertEqual(self.sh(hook).stdout, "")
        self.sh(f"{self.root}/.claude/hooks/collab_run_guarded.sh t sh -c \'echo \"bad \\\"quote\\\"\" >&2; exit 1\'")
        out = _json.loads(self.sh(hook).stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("1 hook error(s)", out["additionalContext"])
        self.assertNotIn("no task is active", out["additionalContext"])

    def test_session_hint_appears_without_an_active_task_and_stops_once_one_starts(self):
        hook = ".claude/hooks/collab_session_notice.sh"
        self.nudge(True)
        out = _json.loads(self.sh(hook).stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("no task is active for t", out)
        self.assertIn("python3 tools/task.py start <yyyy-mm-dd-name> --agent claude", out)
        self.sh("python3 tools/task.py start 2026-01-01-demo --no-doc")
        self.assertEqual(self.sh(hook).stdout, "")
        self.sh("python3 tools/task.py end")
        self.assertIn("no task is active", self.sh(hook).stdout)

    def test_session_hint_can_be_switched_off_and_joins_an_error_notice(self):
        hook = ".claude/hooks/collab_session_notice.sh"
        self.nudge(False)
        self.assertEqual(self.sh(hook).stdout, "")
        self.nudge(True)
        self.sh(f"{self.root}/.claude/hooks/collab_run_guarded.sh t sh -c \'echo boom >&2; exit 1\'")
        out = _json.loads(self.sh(hook).stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("hook error(s)", out)
        self.assertIn("no task is active", out)

    def test_precommit_lints_only_the_rows_a_commit_adds(self):
        log = self.root / "plan/LOG.md"
        old = "| Date | Area | What | Pointer |\n|---|---|---|---|\n| 2026-01-01 | `a` | " + "z" * 200 + " | p |\n"
        log.write_text(old)
        self.sh("git add -A && git commit -q -m base --no-verify")
        log.write_text(old + "| 2026-01-02 | `a` | fine | task:x |\n")
        r = self.sh("git add -A && git commit -m ok")
        self.assertNotIn("LOG lint", r.stderr)                                # the old long row is not judged again
        log.write_text(log.read_text() + "| 2026-01-03 | `a` | " + "w" * 200 + " | p |\n")
        r = self.sh("git add -A && git commit -m long")
        self.assertIn("WARNING (pre-commit): LOG lint", r.stderr)
        self.assertEqual(r.returncode, 0)
        (self.root / "collab.toml").write_text("[log]\nenforce = true\n")
        log.write_text(log.read_text() + "| 2026-01-04 | `a` | " + "v" * 200 + " | p |\n")
        r = self.sh("git add -A && git commit -m blocked")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ERROR (pre-commit): LOG lint", r.stderr)

    def test_a_task_hint_that_cannot_run_is_logged_not_silent(self):
        self.nudge(True)
        self.sh(".claude/hooks/collab_session_notice.sh", broken=True)
        self.assertRegex((self.root / ".collab/hook_errors.log").read_text(), r"task-hint\trc=1")


if __name__ == "__main__":
    unittest.main()
