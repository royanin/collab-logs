"""Guardrails Z2, Z4 and Z5 (DESIGN 4.1a): the kit has no hidden dependency on the repo around it, example material is never read as records,
and an installed copy equals the kit source."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(KIT / "tools"))
sys.path.insert(0, str(HERE))
import adopt as A  # noqa: E402
import lint_log as LL  # noqa: E402
import collab_config as K  # noqa: E402
import check_log_row as CR  # noqa: E402
from test_adopt import Repo  # noqa: E402

MENTION = re.compile(r"\b(demos|plan)/[A-Za-z0-9_.*{}<>/-]*")
DEFAULT_PLAN = re.compile(r"^plan/(LOG\.md|open_work_next\.md|usage.*|tasks.*|review.*|collab/.*)?$")        # the documented default record locations
ALLOWED_DEMOS = {"demos/**"}                                                                            # the `[inventory] ignore` default
README_ONLY = {"demos/examples/task_doc_example.md"}                                                     # a pointer in the kit README


class Z2_NoHiddenDependency(unittest.TestCase):
    def test_kit_files_mention_demos_or_plan_only_as_documented_defaults(self):
        bad = []
        for f in sorted(KIT.rglob("*")):
            if not f.is_file() or "tests" in f.relative_to(KIT).parts or "__pycache__" in f.parts or f.suffix == ".pyc":
                continue
            for m in MENTION.finditer(f.read_text(errors="replace")):
                ref = m.group(0).rstrip(".,;:)")
                ok = (ref in ALLOWED_DEMOS or (ref in README_ONLY and f.name == "README.md") or (ref.startswith("plan") and DEFAULT_PLAN.match(ref)))
                if not ok:
                    bad.append(f"{f.relative_to(KIT)}: {ref}")
        self.assertEqual(bad, [], "kit files must not depend on this repo's demos/ or plan/ (only documented defaults are allowed)")

    def test_the_guard_itself_distinguishes_defaults_from_dependencies(self):
        for ok in ("plan/LOG.md", "plan/usage/x.csv", "plan/tasks/", "plan/collab/LOG.md", "plan/"):
            self.assertTrue(DEFAULT_PLAN.match(ok), ok)
        for bad in ("plan/notes/mine.md", "plan/DESIGN.md", "plan/anything.md"):
            self.assertIsNone(DEFAULT_PLAN.match(bad), bad)


class Z4_OnlyConfiguredPathsAreRecords(Repo):
    BAD = "| Date | Area | What | Pointer |\n|---|---|---|---|\n| not a date | x | decoy |\n"

    def test_lint_and_the_log_check_ignore_decoy_logs_in_demos_and_templates(self):
        today = __import__("time").strftime("%Y-%m-%d")
        decoy = f"| Date | Area | What | Pointer |\n|---|---|---|---|\n| {today} | `a` | decoy row for today | task:x |\n"
        self.put("plan/LOG.md", "| Date | Area | What | Pointer |\n|---|---|---|---|\n| 2026-01-01 | `a` | real | task:x |\n")
        self.put("collab.toml", '[production_write]\nglobs = ["data/out-{today}*"]\n')
        self.put(f"data/out-{today}.txt", "a production write today\n")
        self.put("demos/a/plan/LOG.md", decoy)
        self.put("kit/templates/LOG.md.tmpl", decoy)
        self.put("examples/LOG.md", self.BAD)
        self.commit()
        r = __import__("subprocess").run([sys.executable, str(KIT / "tools" / "check_log_row.py"), str(self.t)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, "a decoy log with today's row must not satisfy the check; only the configured LOG counts")
        self.assertIn("no row starting", r.stdout)
        log = self.t / K.load(self.t)["records"]["log"]
        self.assertEqual(log.relative_to(self.t).as_posix(), "plan/LOG.md")
        self.assertEqual(LL.lint(log.read_text().splitlines()), [])               # the bad decoys elsewhere are never linted

    def test_the_inventory_never_reads_demos_or_templates_as_documents(self):
        self.put("demos/a/PLAN.md", "# plan\n")
        self.put("kit/templates/AGENTS.md", "# sample\n")
        self.put("docs/real.md", "# real\n")
        self.commit()
        inv = A.inventory(self.t)
        listed = sum(inv["roles"].values(), [])
        self.assertIn("docs/real.md", listed)
        self.assertNotIn("demos/a/PLAN.md", listed)
        self.assertNotIn("kit/templates/AGENTS.md", listed)


class Z5_InstalledCopyEqualsSource(Repo):
    def setUp(self):
        super().setUp()
        self.put("README.md", "# p\n")
        self.commit()
        self.assertEqual(A.install(A.build(self.t)), 0)

    def test_a_fresh_install_has_no_drift(self):
        self.assertEqual(A.drift(self.t), [])

    def test_an_edited_or_missing_kit_file_is_reported(self):
        (self.t / "collab/task.py").write_text("# drifted\n")
        (self.t / "collab/status.py").unlink()
        d = A.drift(self.t)
        self.assertIn("collab/task.py: differs from the kit source", d)
        self.assertIn("collab/status.py: missing", d)

    def test_this_repos_own_installed_copy_if_it_has_one(self):
        repo = KIT.parent
        if not (repo / "docs/collab/MANIFEST").exists():
            self.skipTest("this repo has not installed its own copy of the kit yet")
        self.assertEqual(A.drift(repo), [])


if __name__ == "__main__":
    unittest.main()
