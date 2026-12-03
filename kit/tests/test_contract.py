"""Contract tests for the transcript adapters (DESIGN 6.3, 14): golden samples in the formats the agents write today, and loud failure when a format drifts.
The samples are synthetic but follow the real shapes (field names and nesting); they document what the adapters rely on."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from test_collab import Project, _w  # noqa: E402
import usage_common as C  # noqa: E402
import usage_ledger as L  # noqa: E402

CLAUDE_GOLDEN = [
    {"type": "user", "cwd": "/proj", "sessionId": "S-claude", "timestamp": "2026-10-28T10:00:00.000Z", "uuid": "u1"},
    {"type": "assistant", "uuid": "a1", "requestId": "req_1", "timestamp": "2026-10-28T10:00:05.000Z", "sessionId": "S-claude", "cwd": "/proj", "gitBranch": "main",
     "version": "2.1.0", "effort": "high",
     "message": {"id": "msg_1", "model": "claude-x", "role": "assistant", "content": [{"type": "text", "text": "hello"}],
                 "usage": {"input_tokens": 12, "cache_creation_input_tokens": 300, "cache_read_input_tokens": 4000, "output_tokens": 77,
                           "output_tokens_details": {"thinking_tokens": 20}}}},
    {"type": "assistant", "uuid": "a2", "requestId": "req_1", "timestamp": "2026-10-28T10:00:06.000Z", "sessionId": "S-claude", "cwd": "/proj", "gitBranch": "main",
     "version": "2.1.0", "effort": "high",
     "message": {"id": "msg_1", "model": "claude-x", "role": "assistant", "content": [],
                 "usage": {"input_tokens": 12, "cache_creation_input_tokens": 300, "cache_read_input_tokens": 4000, "output_tokens": 90,
                           "output_tokens_details": {"thinking_tokens": 20}}}},
]


def codex_golden(total_key="total_tokens", last=True):
    ev = lambda ts, tot, i, c, o, r: {"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {    # noqa: E731
        "total_token_usage": {total_key: tot} if total_key else {}, **({"last_token_usage": {"input_tokens": i, "cached_input_tokens": c, "output_tokens": o,
                                                                                            "reasoning_output_tokens": r, "total_tokens": i + o}} if last else {})}}}
    return [{"timestamp": "2026-10-28T10:00:00.000Z", "type": "session_meta", "payload": {"id": "S-codex", "cwd": "/proj", "cli_version": "0.9.0", "git": {"branch": "main"}}},
            {"timestamp": "2026-10-28T10:00:01.000Z", "type": "turn_context", "payload": {"model": "gpt-x", "effort": "medium"}},
            ev("2026-10-28T10:00:05.000Z", 1100, 1000, 800, 100, 30), ev("2026-10-28T10:00:05.500Z", 1100, 1000, 800, 100, 30), ev("2026-10-28T10:00:20.000Z", 2400, 1200, 1000, 100, 10)]


class Golden(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_claude_golden_sample(self):
        p = self.d / "c.jsonl"
        _w(p, CLAUDE_GOLDEN)
        t = L.read_claude(p)
        self.assertEqual((t.agent, t.session_id, t.branch, t.version), ("claude", "S-claude", "main", "2.1.0"))
        self.assertEqual(len(t.calls), 1)                                    # two streamed records of one request are one call, the last one final
        c = t.calls[0]
        self.assertEqual((c.model, c.effort, c.input_uncached, c.cache_read, c.cache_write, c.output, c.reasoning), ("claude-x", "high", 12, 4000, 300, 90, 20))

    def test_codex_golden_sample(self):
        p = self.d / "x.jsonl"
        _w(p, codex_golden())
        t = L.read_codex(p)
        self.assertEqual((t.agent, t.session_id, t.branch, t.version), ("codex", "S-codex", "main", "0.9.0"))
        self.assertEqual([(c.input_uncached, c.cache_read, c.output, c.reasoning) for c in t.calls], [(200, 800, 100, 30), (200, 1000, 100, 10)])
        self.assertEqual({(c.model, c.effort) for c in t.calls}, {("gpt-x", "medium")})

    def test_scope_fields_the_sweep_depends_on(self):
        p, q = self.d / "c.jsonl", self.d / "x.jsonl"
        _w(p, CLAUDE_GOLDEN)
        _w(q, codex_golden())
        self.assertEqual(L.claude_cwd(p), "/proj")
        self.assertEqual(L.codex_meta(q)["cwd"], "/proj")


class DriftIsLoud(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_claude_usage_fields_renamed(self):
        drifted = json.loads(json.dumps(CLAUDE_GOLDEN))
        for r in drifted:
            if r["type"] == "assistant":
                r["message"]["usage"] = {"prompt_tokens": 12, "completion_tokens": 90}
        p = self.d / "c.jsonl"
        _w(p, drifted)
        with self.assertRaises(L.FormatError) as cm:
            L.read_claude(p)
        self.assertIn("format may have changed", str(cm.exception))

    def test_claude_usage_block_removed(self):
        drifted = json.loads(json.dumps(CLAUDE_GOLDEN))
        for r in drifted:
            if r["type"] == "assistant":
                del r["message"]["usage"]
        p = self.d / "c.jsonl"
        _w(p, drifted)
        with self.assertRaises(L.FormatError):
            L.read_claude(p)

    def test_codex_totals_or_last_usage_missing(self):
        for kw in ({"total_key": None}, {"total_key": "grand_total"}, {"last": False}):
            p = self.d / "x.jsonl"
            _w(p, codex_golden(**kw))
            with self.assertRaises(L.FormatError, msg=str(kw)):
                L.read_codex(p)

    def test_legitimately_empty_sessions_are_not_errors(self):
        p = self.d / "c.jsonl"
        _w(p, [{"type": "user", "cwd": "/proj", "sessionId": "S", "timestamp": "2026-10-28T10:00:00.000Z", "uuid": "u"}])
        self.assertEqual(L.read_claude(p).calls, [])
        syn = json.loads(json.dumps(CLAUDE_GOLDEN[1]))
        syn["message"]["model"] = "<synthetic>"
        syn["message"]["usage"] = {"input_tokens": 0, "output_tokens": 0}
        _w(p, [syn])
        self.assertEqual(L.read_claude(p).calls, [])
        q = self.d / "x.jsonl"
        _w(q, codex_golden()[:2])
        self.assertEqual(L.read_codex(q).calls, [])


class RecordKeepsGoing(Project):
    def test_one_drifted_transcript_is_reported_the_others_are_still_recorded_and_the_run_fails(self):
        L.CLAUDE_HOME, L.CODEX_HOME = self.d / "claude", self.d / "codex"
        folder = L.CLAUDE_HOME / "".join(ch if ch.isalnum() else "-" for ch in str(self.root))
        folder.mkdir(parents=True)
        good = json.loads(json.dumps(CLAUDE_GOLDEN))
        for r in good:
            r["cwd"] = str(self.root)
        _w(folder / "good.jsonl", good)
        bad = json.loads(json.dumps(good))
        for r in bad:
            r["sessionId"] = "S-bad"
            if r["type"] == "assistant":
                r["message"]["usage"] = {"tokens_in": 1}
        _w(folder / "bad.jsonl", bad)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = L.main(["record", "--sweep"])
        self.assertEqual(rc, 1)
        self.assertIn("format may have changed", err.getvalue())
        self.assertIn("recorded 1 API call(s) from 1 transcript(s)", out.getvalue())
        self.assertIn("claude format", (self.root / ".collab/hook_errors.log").read_text())
        rows = [r for f in L.ledger_files() for r in L.read_rows(f)]
        self.assertEqual({r["session_id"] for r in rows}, {"S-claude"})


if __name__ == "__main__":
    unittest.main()
