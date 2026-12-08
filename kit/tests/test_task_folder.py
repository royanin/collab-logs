"""The task-doc folder is `plan/tasks`; projects that still use `plan/review` keep working (renamed 2026-12-03)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import adopt as A  # noqa: E402
import collab_config as K  # noqa: E402


class TaskFolder(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.root = Path(self._d.name)

    def test_default_is_plan_tasks(self):
        self.assertEqual(K.load(self.root)["records"]["tasks"], "plan/tasks")
        self.assertNotIn("reviews", K.load(self.root)["records"])

    def test_an_existing_plan_review_is_used_when_nothing_is_configured(self):
        (self.root / "plan/review").mkdir(parents=True)
        self.assertEqual(K.load(self.root)["records"]["tasks"], "plan/review")

    def test_plan_tasks_wins_when_both_exist(self):
        (self.root / "plan/review").mkdir(parents=True)
        (self.root / "plan/tasks").mkdir(parents=True)
        self.assertEqual(K.load(self.root)["records"]["tasks"], "plan/tasks")

    def test_the_old_config_key_still_works(self):
        (self.root / "collab.toml").write_text('[records]\nreviews = "docs/old"\n')
        cfg = K.load(self.root)
        self.assertEqual(cfg["records"]["tasks"], "docs/old")
        self.assertNotIn("reviews", cfg["records"])

    def test_the_new_key_beats_the_old_one(self):
        (self.root / "collab.toml").write_text('[records]\nreviews = "docs/old"\ntasks = "docs/new"\n')
        self.assertEqual(K.load(self.root)["records"]["tasks"], "docs/new")

    def test_install_leaves_a_projects_own_plan_review_folder_alone(self):
        (self.root / "plan/review").mkdir(parents=True)
        (self.root / "plan/review/2026-01-01-x.md").write_text("# x\n")                      # no kit front matter: not evidence of an earlier kit install
        p = A.build(self.root)
        self.assertEqual(p.records["tasks"], "plan/tasks")
        self.assertFalse(any(w.startswith("plan/review") for w in p.writes))

    def test_install_keeps_a_plan_review_folder_that_an_earlier_kit_install_made(self):
        (self.root / "plan/review").mkdir(parents=True)
        (self.root / "plan/review/2026-01-01-x.md").write_text("---\ntask: 2026-01-01-x\nstatus: done\n---\n# x\n")
        p = A.build(self.root)
        self.assertEqual(p.records["tasks"], "plan/review")
        self.assertNotIn("plan/review/.gitkeep", p.writes)       # the folder exists and has task docs: no placeholder
        self.assertNotIn("plan/tasks/.gitkeep", p.writes)

    def test_no_placeholder_is_added_to_a_task_folder_that_already_exists(self):
        (self.root / "plan/tasks").mkdir(parents=True)
        (self.root / "plan/tasks/2026-01-01-x.md").write_text("# x\n")
        p = A.build(self.root)
        self.assertNotIn("plan/tasks/.gitkeep", p.writes)

    def test_a_fresh_install_uses_plan_tasks(self):
        p = A.build(self.root)
        self.assertEqual(p.records["tasks"], "plan/tasks")
        self.assertIn("plan/tasks/.gitkeep", p.writes)


if __name__ == "__main__":
    unittest.main()
