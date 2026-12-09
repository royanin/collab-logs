"""Tests for make_demo and the two recipes: guardrails Z1 (no output inside the repo) and Z7 (the same inputs give an identical repo), the redo and
safety rules, check_demo (and that it catches tampering), and that nothing generated lives in this repo. Run: python3 -m unittest discover -s demos/tests"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMOS = HERE.parent
REPO = DEMOS.parent
sys.path.insert(0, str(DEMOS))
sys.path.insert(0, str(REPO / "kit" / "tools"))
import make_demo as M  # noqa: E402

TMP = Path(tempfile.mkdtemp())


def tracked(d: Path) -> dict:
    """Every tracked file's content hash plus the commit ids: what 'identical repo' means."""
    ls = subprocess.run(["git", "-C", str(d), "ls-tree", "-r", "HEAD"], capture_output=True, text=True).stdout
    log = subprocess.run(["git", "-C", str(d), "log", "--format=%H %an %ae %ad %s", "--date=iso"], capture_output=True, text=True).stdout
    return {"tree": ls, "log": log}


class Generated(unittest.TestCase):
    cache: dict = {}

    @classmethod
    def demo(cls, name: str, tag: str = "x", **kw) -> Path:
        key = (name, tag, tuple(sorted(kw.items())))
        if key not in cls.cache:
            out = TMP / f"{name}-{tag}-{len(cls.cache)}"
            cls.cache[key] = M.make(name, out, **kw)
        return cls.cache[key]

    @classmethod
    def tearDownClass(cls):
        pass


class Z1_NotInsideTheRepo(unittest.TestCase):
    def test_an_output_path_inside_this_repo_is_refused_and_nothing_is_created(self):
        for inside in (REPO / "tmp-demo", REPO / "demos" / "out", REPO / "kit" / "x"):
            with self.assertRaises(M.DemoError) as cm:
                M.make("a", inside)
            self.assertIn("inside this repository", str(cm.exception))
            self.assertFalse(inside.exists())

    def test_the_command_line_refuses_too(self):
        r = subprocess.run([sys.executable, str(DEMOS / "make_demo.py"), "a", "--out", str(REPO / "tmp-demo2")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertFalse((REPO / "tmp-demo2").exists())

    def test_no_generated_output_is_kept_in_this_repo(self):
        self.assertEqual(list(REPO.rglob(M.MANIFEST)), [])
        self.assertEqual([p for p in DEMOS.rglob("*.db")], [])


class Safety(Generated):
    def test_no_kit_stops_before_the_install_and_leaves_no_trace_of_the_generator(self):
        for name in ("a", "c"):
            d = M.make(name, TMP / f"nokit-{name}", no_kit=True)
            self.assertFalse((d / M.MANIFEST).exists())
            self.assertFalse((d / "collab.toml").exists())
            self.assertFalse((d / "docs" / "collab").exists())
            self.assertTrue((d / "PLAN.md").is_file())                              # the quickstarts' prompts point at the plan
            self.assertEqual(subprocess.run(["git", "config", "--local", "user.name"], cwd=d, capture_output=True).returncode, 1)
            self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=d, capture_output=True, text=True).stdout, "")

    def test_existing_directory_is_refused_and_force_needs_the_manifest(self):
        d = TMP / "exists"
        d.mkdir()
        (d / "precious.txt").write_text("keep me")
        with self.assertRaises(M.DemoError):
            M.make("b", d)
        with self.assertRaises(M.DemoError) as cm:
            M.make("b", d, force=True)
        self.assertIn("not a generated demo", str(cm.exception))
        self.assertEqual((d / "precious.txt").read_text(), "keep me")

    def test_force_replaces_a_real_generated_demo(self):
        out = M.make("b", TMP / "redo")
        marker = out / "stale.txt"
        marker.write_text("x")
        again = M.make("b", out, force=True)
        self.assertFalse(marker.exists())
        self.assertTrue((again / M.MANIFEST).exists())

    def test_a_bad_kit_or_recipe_is_a_clear_error(self):
        with self.assertRaises(M.DemoError):
            M.make("a", TMP / "badkit", kit=TMP / "nowhere")
        with self.assertRaises(M.DemoError):
            M.make("zzz", TMP / "norecipe")
        self.assertFalse((TMP / "badkit").exists() and any((TMP / "badkit").iterdir()))


class Z7_Reproducible(Generated):
    def test_demo_a_generated_twice_is_identical(self):
        one, two = M.make("a", TMP / "a-one"), M.make("a", TMP / "a-two")
        self.assertEqual(tracked(one), tracked(two))

    def test_demo_b_generated_twice_is_identical(self):
        one, two = M.make("b", TMP / "b-one"), M.make("b", TMP / "b-two")
        self.assertEqual(tracked(one), tracked(two))

    def test_a_different_seed_gives_different_data_but_still_passes_its_check(self):
        s7, s9 = self.demo("a", "s7", seed=7), self.demo("a", "s9", seed=9)
        m7, m9 = json.loads((s7 / M.MANIFEST).read_text()), json.loads((s9 / M.MANIFEST).read_text())
        self.assertNotEqual(m7["data_checksums"], m9["data_checksums"])
        self.assertEqual(M.check(s9), [])

    def test_the_repo_contains_no_machine_specific_paths(self):
        out = self.demo("a")
        bad = []
        for f in subprocess.run(["git", "-C", str(out), "ls-files"], capture_output=True, text=True).stdout.splitlines():
            text = (out / f).read_bytes().decode("utf-8", "ignore")
            if str(out) in text or str(Path.home()) in text or str(REPO) in text:
                bad.append(f)
        self.assertEqual(bad, [])


class Checks(Generated):
    def test_both_full_demos_pass_check_demo(self):
        self.assertEqual(M.check(self.demo("a")), [])
        self.assertEqual(M.check(self.demo("b")), [])

    def test_checking_a_demo_leaves_no_files_behind(self):
        out = M.make("a", TMP / "clean-check")
        M.check(out)
        self.assertEqual(list(out.rglob("*.pyc")), [])
        self.assertEqual(subprocess.run(["git", "-C", str(out), "status", "--porcelain"], capture_output=True, text=True).stdout, "")

    def test_the_story_is_what_the_design_says(self):
        a = self.demo("a")
        docs = sorted(p.name for p in (a / "plan/tasks").glob("*.md") if p.name != ".gitkeep")
        self.assertEqual(len(docs), 4)
        self.assertTrue(list((a / "data").glob("trips.db.bak-*-pre-feb-mar")))
        agents = {l.split(",")[1] for f in (a / "plan/usage").glob("*.csv") for l in f.read_text().splitlines()[1:]}
        self.assertEqual(agents, {"claude", "codex"})
        self.assertIn("task:2026-01-14-derive-and-site", (a / "plan/LOG.md").read_text())

    def test_check_demo_catches_a_wrong_number_a_missing_log_row_and_an_open_task(self):
        out = M.make("a", TMP / "tamper")
        m = out / "data/derived/monthly.json"
        good = m.read_text()
        m.write_text(good.replace("300", "301", 1))
        self.assertTrue(any("independent UTC count" in b for b in M.check(out)))
        m.write_text(good)
        log = out / "plan/LOG.md"
        text = log.read_text()
        log.write_text("\n".join(l for l in text.splitlines() if "load-feb-mar" not in l) + "\n")
        self.assertTrue(any("no LOG row for task 2026-01-13-load-feb-mar" in b for b in M.check(out)))
        log.write_text(text)
        doc = out / "plan/tasks/2026-01-12-bike-share-ingest.md"
        doc.write_text(doc.read_text().replace("status: done", "status: in-progress", 1))
        self.assertTrue(any("not closed" in b for b in M.check(out)))

    def test_check_demo_notices_a_changed_recipe(self):
        out = M.make("b", TMP / "recipe-changed")
        mf = out / M.MANIFEST
        m = json.loads(mf.read_text())
        m["recipe_hash"] = "0" * 64
        mf.write_text(json.dumps(m))
        self.assertTrue(any("recipe changed" in b for b in M.check(out)))


class AtEpisode(Generated):
    def test_replaying_only_the_episodes_before_n(self):
        out = M.make("a", TMP / "mid", at_episode=3)
        m = json.loads((out / M.MANIFEST).read_text())
        self.assertEqual((m["episodes_replayed"], m["episodes_total"]), (2, 4))
        self.assertEqual(len(list((out / "plan/tasks").glob("2026-*.md"))), 2)
        self.assertFalse((out / "site").exists())
        self.assertEqual(M.check(out), [])                        # a partial demo passes its partial check

    def test_at_episode_one_is_just_the_kit_installed(self):
        out = M.make("b", TMP / "start", at_episode=1)
        self.assertEqual(list((out / "plan/tasks").glob("2026-*.md")), [])
        self.assertEqual(M.check(out), [])


class KeepingInStep(unittest.TestCase):
    def test_the_ledger_columns_match_the_kit(self):
        import usage_ledger
        self.assertEqual(M.LEDGER_FIELDS, usage_ledger.FIELDS)

    def test_the_answer_keys_match_the_generators(self):
        sys.path.insert(0, str(DEMOS / "a"))
        import data_gen
        self.assertEqual(json.loads((DEMOS / "a/expected/answers.json").read_text()), data_gen.expected(7))

    def test_the_recipes_are_inputs_only(self):
        for d in ("a", "b", "c"):
            self.assertTrue((DEMOS / d / "recipe.py").is_file())
            self.assertTrue((DEMOS / d / "expected" / "answers.json").is_file())


class DemoC_Retrofit(Generated):
    """Demo C starts from a project with a history, its own LOG, AGENTS.md and hooks, and adopts the kit in its episodes."""
    def test_generated_twice_is_identical_and_passes_its_check(self):
        one, two = M.make("c", TMP / "c-one"), M.make("c", TMP / "c-two")
        self.assertEqual(tracked(one), tracked(two))
        self.assertEqual(M.check(one), [])

    def test_the_project_history_comes_first_and_the_adoption_is_on_a_branch(self):
        out = self.demo("c")
        git = lambda *a: subprocess.run(["git", "-C", str(out), *a], capture_output=True, text=True).stdout
        self.assertEqual(git("branch", "--show-current").strip(), "collab/adopt")
        self.assertEqual(len(git("rev-list", "--count", "main").split()), 1)
        self.assertEqual(int(git("rev-list", "--count", "main")), 21)
        self.assertNotIn("collab", git("ls-tree", "-r", "--name-only", "main"))

    def test_the_hand_written_log_keeps_its_name_untouched_and_the_kit_uses_another(self):
        out = self.demo("c")
        self.assertFalse((out / "plan" / "collab").exists())
        before = subprocess.run(["git", "-C", str(out), "show", "main:plan/LOG.md"], capture_output=True, text=True).stdout
        self.assertEqual((out / "plan" / "LOG.md").read_text(), before)
        toml = (out / "collab.toml").read_text()
        self.assertIn('log = "plan/LOG_kit_1.md"', toml)
        self.assertIn('log = "plan/LOG.md"', toml.split("[legacy]")[1])
        self.assertIn("plan/LOG_kit_1.md", (out / "AGENTS.md").read_text())
        self.assertNotIn("plan/LOG.md", (out / "docs/collab/MANIFEST").read_text())

    def test_the_harvest_brings_in_every_row_of_the_own_log_with_a_pointer_to_its_line(self):
        out = self.demo("c")
        own = (out / "plan" / "LOG.md").read_text().splitlines()
        rows = [l for l in (out / "plan" / "LOG_kit_1.md").read_text().splitlines() if "harvested:plan/LOG.md#L" in l]
        self.assertEqual(len(rows), 8)
        for r in rows:
            n = int(r.rsplit("#L", 1)[1].split()[0])
            self.assertIn(r.split("|")[3].strip(), own[n - 1])                    # the row's text is on the line it points at
        self.assertIn('harvested = ["log"]', (out / "collab.toml").read_text())

    def test_the_projects_own_lines_survive_in_the_touched_files(self):
        out = self.demo("c")
        self.assertIn("python3 -m unittest discover", (out / ".githooks/pre-commit").read_text())
        self.assertIn("collab-pre-commit", (out / ".githooks/pre-commit").read_text())
        self.assertIn("# tidy_shop: notes for agents", (out / "AGENTS.md").read_text())
        self.assertIn("compileall", (out / ".claude/settings.json").read_text())

    def test_a_partial_replay_passes_check_demo_too(self):
        for n in (1, 2, 3, 4):
            out = M.make("c", TMP / f"c-at-{n}", at_episode=n)
            self.assertEqual(M.check(out), [], n)

    def test_check_demo_catches_a_lost_hand_written_row(self):
        out = M.make("c", TMP / "c-tamper")
        log = out / "plan" / "LOG.md"
        log.write_text(log.read_text().replace("Added export_csv; starting to keep this log by hand", "edited"))
        self.assertTrue(any("project's own LOG" in b for b in M.check(out)))


@unittest.skipUnless(os.environ.get("COLLAB_SLOW"), "set COLLAB_SLOW=1 to run the extractability dry run (it runs the whole kit test suite)")
class Z6_Extractable(unittest.TestCase):
    def test_the_dry_run_passes(self):
        r = subprocess.run([sys.executable, str(DEMOS / "z6_extractability.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
