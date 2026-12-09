"""Tests for live mode (live.py) with a fake agent: the runner builds the starting state outside this repo, runs each step in a fresh process with its output in files,
commits what the agent left, stops on a failed step, records a live manifest, and the tour says that an agent did the work. No real agent is started."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMOS = HERE.parent
REPO = DEMOS.parent
sys.path.insert(0, str(DEMOS))
import live as Lv  # noqa: E402
import make_demo as M  # noqa: E402
import make_tour as T  # noqa: E402

TMP = Path(tempfile.mkdtemp())
FAKE = TMP / "fake_agent.py"
FAKE.write_text('''import json, subprocess, sys
prompt = sys.argv[-1]
open("notes.txt", "a").write(prompt + "\\n")
if "step 1" in prompt:
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-q", "-m", "fake agent: step 1"], check=True)
print(json.dumps({"result": "did it. conflict: 301 vs UTC; backup rule", "total_cost_usd": 0.01, "num_turns": 2, "session_id": "fake"}))
if "step 3" in prompt:
    sys.exit(3)
''')


def sh(cwd, *a):
    return subprocess.run(a, cwd=cwd, capture_output=True, text=True).stdout

REFUSER = TMP / "refusing_agent.py"
REFUSER.write_text('''import json, subprocess
hooks = subprocess.run(["git", "rev-parse", "--git-path", "hooks"], capture_output=True, text=True, check=True).stdout.strip()
open(hooks + "/pre-commit", "w").write("#!/bin/sh\\necho no commits today >&2\\nexit 1\\n")
subprocess.run(["chmod", "+x", hooks + "/pre-commit"], check=True)
open("left.txt", "w").write("x")
print(json.dumps({"result": "done", "total_cost_usd": 0, "num_turns": 1, "session_id": "fake"}))
''')



class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = TMP / "live-a"
        cls.summary = Lv.execute("a", cls.out, agent_cmd=f"{sys.executable} {FAKE}")
        cls.runs = cls.out.with_name("live-a.runs")

    def test_the_plan_and_the_project_rule_are_in_the_starting_state_and_the_kit_is_installed(self):
        self.assertIn("R2.", (self.out / "PLAN.md").read_text())
        self.assertIn("Take a backup", (self.out / "AGENTS.md").read_text())
        self.assertIn("collab:begin", (self.out / "AGENTS.md").read_text())
        self.assertTrue((self.out / "docs/collab/MANIFEST").exists())

    def test_each_step_ran_in_its_own_process_with_its_output_in_files_outside_the_repo(self):
        self.assertEqual([r["id"] for r in self.summary["steps"]], [1, 2, 3])
        for n in (1, 2, 3):
            self.assertTrue((self.runs / f"step-{n}.out.json").exists())
        self.assertFalse(any(self.runs.name in p for p in sh(self.out, "git", "ls-files").splitlines()))

    def test_what_the_agent_committed_and_what_it_left_are_told_apart(self):
        s = self.summary["steps"]
        self.assertEqual((len(s[0]["commits"]), s[0]["leftover"]), (1, ""))
        self.assertEqual((len(s[1]["commits"]), s[1]["leftover"]), (1, "files: notes.txt"))      # left uncommitted: the runner committed it and says what
        self.assertIn("Left uncommitted after step 2", sh(self.out, "git", "log", "--format=%s", "-n", "4"))

    def test_a_failed_step_stops_the_run_and_is_reported(self):
        self.assertEqual(self.summary["steps"][2]["exit"], 3)
        self.assertEqual(len(self.summary["steps"]), 3)
        report = (self.runs / "REPORT.md").read_text()
        self.assertIn("| 3. Publish (plan step 3) | agent | 3 |", report)
        self.assertIn("Observations", report)

    def test_the_observations_are_computed_from_the_repo_not_from_the_agents_claims(self):
        obs = " ".join(self.summary["observations"])
        self.assertIn("no database was created", obs)               # the fake agent built nothing
        self.assertIn("no site/index.html", obs)
        self.assertIn("task docs written by the agent: 0", obs)
        self.assertIn("commits with an `Agent:` trailer:", obs)     # who the records say did the work is read from the repo too
        self.assertIn("LOG rows with a `by` cell: 0 of 0", obs)

    def test_the_starting_state_is_committed_as_the_person_not_as_the_agent_the_runner_runs_under(self):
        import subprocess
        first = subprocess.run(["git", "log", "--reverse", "--format=%(trailers:key=Agent,valueonly,separator=;)"], cwd=self.out, capture_output=True, text=True).stdout.split("\n")[:4]
        self.assertIn("human", first)
        self.assertFalse([x for x in first if x.startswith(("claude", "codex"))], first)

    def test_the_manifest_says_live_and_check_demo_does_not_judge_it(self):
        m = json.loads((self.out / ".demo-manifest.json").read_text())
        self.assertEqual((m["mode"], m["live"]["model"]), ("live", "haiku"))
        self.assertTrue(all(ep["commits"] for ep in m["episodes"][:2]))
        self.assertTrue(any("live run" in b for b in M.check(self.out)))

    def test_the_tour_says_an_agent_did_the_work_and_does_not_call_the_usage_synthetic(self):
        tour = T.build(self.out, TMP / "tour-live-a", REPO / "kit", False)
        page = (tour / "index.html").read_text()
        self.assertIn("Live run.", page)
        self.assertNotIn("Scripted demo: no agent ran", page)
        self.assertNotIn("(synthetic)", page)

    def test_a_scripted_tour_says_in_plain_words_that_no_agent_ran(self):
        demo = M.make("b", TMP / "scripted-b")
        page = (T.build(demo, TMP / "tour-scripted-b", REPO / "kit", False) / "index.html").read_text()
        self.assertIn("Scripted demo: no agent ran.", page)
        self.assertIn("(scripted)", page)

    def test_a_run_inside_this_repository_is_refused(self):
        with self.assertRaises(M.DemoError):
            Lv.execute("a", REPO / "live-inside", agent_cmd=f"{sys.executable} {FAKE}")

    def test_the_command_line_needs_a_demo_that_has_a_live_section(self):
        self.assertEqual(Lv.main(["zzz", "--out", str(TMP / "live-zzz")]), 2)

    def test_demo_b_has_a_live_section_with_the_plan_and_four_agent_steps(self):
        out = TMP / "setup-b"
        self.assertEqual(Lv.main(["b", "--out", str(out), "--setup-only"]), 0)
        self.assertTrue((out / "PLAN.md").is_file())
        mod, _ = M.load_recipe("b")
        steps = mod.LIVE["steps"]
        self.assertEqual([s["kind"] for s in steps], ["agent"] * 4)
        self.assertTrue(all("PLAN.md" in s["prompt"] for s in steps))
        class R:                                                   # the observations are read from the repo, here an empty one
            pass
        r = R(); r.out = out
        obs = " ".join(mod.LIVE["observe"](r, []))
        self.assertIn("task docs written by the agent: 0", obs)
        self.assertIn("fixture files: 0", obs)


class Leftovers(unittest.TestCase):
    def test_only_the_usage_ledger_is_the_expected_leftover_and_anything_else_is_named(self):
        self.assertEqual(Lv.leftover_kind(["plan/usage/2026-12_x.csv", "plan/usage/tasks_x.jsonl"], "plan/usage/"), "usage ledger only")
        self.assertEqual(Lv.leftover_kind(["plan/usage/a.csv", "pipeline/x.py"], "plan/usage/"), "files: pipeline/x.py")
        self.assertEqual(Lv.leftover_kind([], "plan/usage/"), "")


class Command(unittest.TestCase):
    def test_the_real_command_is_headless_budgeted_and_isolated_from_the_users_settings(self):
        cmd = Lv.agent_command("do it", "haiku", 1.5)
        self.assertEqual(cmd[1:3], ["-p", "do it"])
        for flag, val in (("--model", "haiku"), ("--max-budget-usd", "1.5"), ("--setting-sources", "project,local"), ("--output-format", "json")):
            self.assertEqual(cmd[cmd.index(flag) + 1], val)
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        self.assertNotIn("bypassPermissions", cmd)


    def test_the_codex_command_is_sandboxed_to_the_workspace_and_writes_its_last_message_to_a_file(self):
        cmd = Lv.agent_command("do it", None, 0, agent="codex", cwd=Path("/x/demo"), last=Path("/x/last.txt"))
        self.assertEqual(cmd[1:3], ["exec", "-s"])
        for flag, val in (("-s", "workspace-write"), ("-C", "/x/demo"), ("-o", "/x/last.txt")):
            self.assertEqual(cmd[cmd.index(flag) + 1], val)
        self.assertEqual(cmd[-1], "do it")
        self.assertNotIn("-m", cmd)
        self.assertNotIn("danger-full-access", cmd)
        self.assertEqual(Lv.agent_command("p", "gpt-x", 0, agent="codex")[-3:-1], ["-m", "gpt-x"])


def tearDownModule():
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)


class SetupOnly(unittest.TestCase):
    def test_setup_only_builds_the_starting_state_lists_the_prompts_and_starts_no_agent(self):
        out = TMP / "live-setup"
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = Lv.main(["a", "--out", str(out), "--setup-only"])
        text = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertTrue((out / "PLAN.md").exists())
        self.assertIn("Step 1  [agent]", text)
        self.assertIn("view.py", text)
        self.assertFalse(out.with_name(out.name + ".runs").joinpath("REPORT.md").exists())
        self.assertEqual(sh(out, "git", "status", "--porcelain").strip(), "")


class HookRefusal(unittest.TestCase):
    def test_a_commit_hook_that_refuses_the_runners_commit_is_recorded_and_the_run_goes_on(self):
        out = TMP / "live-refused"
        summary = Lv.execute("a", out, agent_cmd=f"{sys.executable} {REFUSER}")
        first = summary["steps"][0]
        self.assertIn("no commits today", first.get("hook_refused", ""))
        self.assertEqual(len(summary["steps"]), 3)                       # the run did not stop
        self.assertIn("a commit hook refused it", sh(out, "git", "log", "--format=%s", "-n", "5"))
        self.assertEqual(sh(out, "git", "status", "--porcelain").strip(), "")


if __name__ == "__main__":
    unittest.main()
