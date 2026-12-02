"""Synthetic-data tests for the kit: usage ledger (dedupe, normalisation, attribution, idempotence, scope), task journal and
task docs, the production-write LOG check, and config defaults. Run: python3 -m unittest discover -s tests -v"""
import json
import os
import re
import sys
import tempfile
import unittest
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
        doc = self.root / "plan/review/2026-01-15-demo.md"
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

    def test_shipped_template_parses(self):
        import tomllib
        with open(Path(__file__).parent.parent / "templates/collab.toml", "rb") as f:
            self.assertEqual(tomllib.load(f)["collab_version"], "0.1")


if __name__ == "__main__":
    unittest.main()
