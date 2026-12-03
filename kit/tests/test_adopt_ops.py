"""Tests for init, upgrade, remove, join and prove: the life of an installed kit after the first install."""
import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from test_adopt import Repo, sh  # noqa: E402
import adopt as A  # noqa: E402


def h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Installed(Repo):
    def setUp(self):
        super().setUp()
        self.put("README.md", "# proj\n")
        self.commit("init")
        p, rc = self.install()
        self.assertEqual(rc, 0)

    def manifest(self):
        return dict(reversed(l.split("  ", 1)) for l in (self.t / "docs/collab/MANIFEST").read_text().splitlines())

    def set_manifest(self, path, text):
        lines = [l for l in (self.t / "docs/collab/MANIFEST").read_text().splitlines() if not l.endswith("  " + path)]
        if text is not None:
            lines.append(f"{h(text)}  {path}")
        (self.t / "docs/collab/MANIFEST").write_text("\n".join(lines) + "\n")


class Init(unittest.TestCase):
    def test_greenfield_init_makes_a_git_repo_installs_and_applies_everything(self):
        d = Path(tempfile.mkdtemp()).resolve() / "fresh"
        d.mkdir()
        self.assertEqual(A.main(["init", "--target", str(d)]), 0)
        for rel in ("AGENTS.md", "collab/task.py", "docs/collab/MANIFEST", ".githooks/pre-commit", ".gitattributes", "docs/collab/adoption_approvals.md"):
            self.assertTrue((d / rel).exists(), rel)
        self.assertEqual(A.git(d, "config", "core.hooksPath").stdout.strip(), ".githooks")
        self.assertIn("STATUS: APPROVED", (d / "docs/collab/adoption_approvals.md").read_text())
        self.assertIn("greenfield: applied by default", (d / "docs/collab/adoption_approvals.md").read_text())
        r = subprocess.run([sys.executable, str(d / "collab/doctor.py")], capture_output=True, text=True, cwd=d)
        self.assertNotIn("FAIL", r.stdout)
        self.assertIn("kit files: unchanged since install", r.stdout)


class Upgrade(Installed):
    def test_nothing_to_do_right_after_install(self):
        self.assertEqual(A.upgrade(self.t), (0, ["already up to date"]))

    def test_an_unedited_file_from_an_older_kit_is_replaced_and_the_manifest_follows(self):
        old = "# an older version of the task tool\n"
        (self.t / "collab/task.py").write_text(old)
        self.set_manifest("collab/task.py", old)
        rc, msgs = A.upgrade(self.t)
        self.assertEqual(rc, 0)
        self.assertIn("updated collab/task.py", msgs)
        self.assertIn("argparse", (self.t / "collab/task.py").read_text())
        self.assertEqual(A.upgrade(self.t), (0, ["already up to date"]))
        r = subprocess.run([sys.executable, str(self.t / "collab/doctor.py")], capture_output=True, text=True, cwd=self.t)
        self.assertIn("kit files: unchanged since install", r.stdout)

    def test_an_edited_file_is_kept_and_the_new_version_goes_beside_it(self):
        (self.t / "collab/task.py").write_text("# my local patch\n")
        before = self.manifest()["collab/task.py"]
        rc, msgs = A.upgrade(self.t)
        self.assertTrue(any("kept collab/task.py" in m for m in msgs))
        self.assertEqual((self.t / "collab/task.py").read_text(), "# my local patch\n")
        self.assertIn("argparse", (self.t / "collab/task.py.new").read_text())
        self.assertEqual(self.manifest()["collab/task.py"], before)             # still reported as edited by doctor

    def test_a_file_the_kit_gained_is_added_and_a_foreign_file_in_the_way_is_not_replaced(self):
        (self.t / "collab/backfill.py").unlink()
        self.set_manifest("collab/backfill.py", None)
        self.assertIn("added collab/backfill.py", A.upgrade(self.t)[1])
        self.assertTrue((self.t / "collab/backfill.py").exists())
        (self.t / "collab/lint_log.py").unlink()
        self.set_manifest("collab/lint_log.py", None)
        (self.t / "collab/lint_log.py").write_text("mine\n")
        self.assertTrue(any("skipped collab/lint_log.py" in m for m in A.upgrade(self.t)[1]))
        self.assertEqual((self.t / "collab/lint_log.py").read_text(), "mine\n")

    def test_the_agents_block_is_replaced_only_while_unedited(self):
        agents = self.t / "AGENTS.md"
        text = agents.read_text()
        old_block = A.BLOCK_RE.search(text).group(0)
        older = old_block.replace("Never push or merge", "Maybe push or merge")
        agents.write_text(text.replace(old_block, older))
        lines = [l for l in (self.t / "docs/collab/MANIFEST").read_text().splitlines() if not l.endswith("AGENTS.md#collab-block")]
        (self.t / "docs/collab/MANIFEST").write_text("\n".join(lines + [f"{h(older)}  AGENTS.md#collab-block"]) + "\n")
        self.assertIn("updated the kit block in AGENTS.md", A.upgrade(self.t)[1])
        self.assertIn("Never push or merge", agents.read_text())
        edited = agents.read_text().replace("Never push or merge", "Do whatever")
        agents.write_text(edited)
        rc, msgs = A.upgrade(self.t)
        self.assertTrue(any("edited by hand" in m for m in msgs))
        self.assertEqual(agents.read_text(), edited)
        self.assertTrue((self.t / "docs/collab/AGENTS.block.new").exists())

    def test_project_owned_files_are_never_touched_and_dry_run_changes_nothing(self):
        (self.t / "collab.toml").write_text('project = "mine"\n[log]\nenforce = true\n')
        old = "# older\n"
        (self.t / "collab/doctor.py").write_text(old)
        self.set_manifest("collab/doctor.py", old)
        rc, msgs = A.upgrade(self.t, dry=True)
        self.assertIn("updated collab/doctor.py", msgs)
        self.assertEqual((self.t / "collab/doctor.py").read_text(), old)
        A.upgrade(self.t)
        self.assertIn("enforce = true", (self.t / "collab.toml").read_text())

    def test_relocated_records_survive_an_upgrade(self):
        d = Path(tempfile.mkdtemp()).resolve() / "p"
        d.mkdir()
        sh(d, "git", "init", "-q")
        sh(d, "git", "config", "user.name", "T")
        sh(d, "git", "config", "user.email", "t@x")
        (d / "plan").mkdir()
        (d / "plan/LOG.md").write_text("mine\n")
        sh(d, "git", "add", "-A")
        sh(d, "git", "commit", "-q", "-m", "c")
        self.assertEqual(A.install(A.build(d))[0] if False else A.install(A.build(d)), 0)
        self.assertTrue((d / "plan/collab/LOG.md").exists())
        self.assertEqual(A.upgrade(d), (0, ["already up to date"]))
        self.assertEqual((d / "plan/LOG.md").read_text(), "mine\n")

    def test_not_installed_is_reported(self):
        self.assertEqual(A.upgrade(Path(tempfile.mkdtemp()))[0], 1)


class Remove(Installed):
    def test_without_yes_nothing_is_deleted(self):
        before = sorted(str(f) for f in self.t.rglob("*") if f.is_file() and ".git/" not in str(f))
        rc, msgs = A.remove(self.t, False)
        self.assertTrue(any(m.startswith("would delete collab/task.py") for m in msgs))
        self.assertEqual(sorted(str(f) for f in self.t.rglob("*") if f.is_file() and ".git/" not in str(f)), before)

    def test_yes_deletes_unedited_kit_files_and_keeps_edits_and_records(self):
        (self.t / "collab/task.py").write_text("# edited\n")
        (self.t / "plan/usage").mkdir(parents=True, exist_ok=True)
        (self.t / "plan/usage/2026-01_t.csv").write_text("date\n")
        agents = self.t / "AGENTS.md"
        agents.write_text("# Mine first\n\n" + agents.read_text())
        rc, msgs = A.remove(self.t, True)
        self.assertEqual(rc, 0)
        self.assertFalse((self.t / "collab/usage_ledger.py").exists())
        self.assertFalse((self.t / ".claude/hooks/collab_run_guarded.sh").exists())
        self.assertEqual((self.t / "collab/task.py").read_text(), "# edited\n")
        for kept in ("collab.toml", "plan/LOG.md", "plan/open_work_next.md", "plan/usage/2026-01_t.csv", "README.md"):
            self.assertTrue((self.t / kept).exists(), kept)
        self.assertNotIn("collab:begin", agents.read_text())
        self.assertTrue(agents.read_text().startswith("# Mine first"))
        self.assertIn("collab/task.py", (self.t / "docs/collab/MANIFEST").read_text())       # the edited file is still tracked

    def test_a_clean_removal_leaves_no_manifest_or_kit_folders(self):
        rc, msgs = A.remove(self.t, True)
        self.assertFalse((self.t / "collab").exists())
        self.assertFalse((self.t / ".claude/hooks").exists())
        self.assertFalse((self.t / "docs/collab/MANIFEST").exists())
        self.assertTrue((self.t / "plan/LOG.md").exists())

    def test_an_edited_block_is_kept(self):
        agents = self.t / "AGENTS.md"
        agents.write_text(agents.read_text().replace("Never push or merge", "Do whatever"))
        rc, msgs = A.remove(self.t, True)
        self.assertTrue(any("keep the kit block" in m for m in msgs))
        self.assertIn("collab:begin", agents.read_text())


class Join(Installed):
    def test_sets_the_hooks_path_and_says_what_is_recorded_about_the_person(self):
        (self.t / "plan/usage").mkdir(parents=True, exist_ok=True)
        (self.t / "plan/usage/2026-01_Test-User.csv").write_text("date,api_calls\n2026-01-01,5\n2026-01-02,7\n")
        rc, msgs = A.join(self.t)
        self.assertEqual(rc, 0)
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), ".githooks")
        text = "\n".join(msgs)
        self.assertIn("12 API call(s)", text)
        self.assertIn("task.py private", text)

    def test_other_hook_managers_are_left_alone(self):
        A.git(self.t, "config", "core.hooksPath", ".husky")
        rc, msgs = A.join(self.t)
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), ".husky")
        self.assertTrue(any("another hook manager" in m for m in msgs))

    def test_needs_an_install_and_an_identity(self):
        self.assertEqual(A.join(Path(tempfile.mkdtemp()))[0], 1)
        A.git(self.t, "config", "--unset", "user.name")
        with unittest.mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}):
            rc, msgs = A.join(self.t)
        self.assertEqual(rc, 1)
        self.assertIn("user.name is not set", "\n".join(msgs))


class Prove(Installed):
    def fake(self, name, body):
        b = self.d / "bin"
        b.mkdir(exist_ok=True)
        f = b / name
        f.write_text("#!/bin/sh\n" + body + "\n")
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
        return b

    def run_prove(self, agents):
        env = {"PATH": f"{self.d / 'bin'}:/usr/bin:/bin"}
        with unittest.mock.patch.dict(os.environ, env):
            return A.prove(self.t, agents, timeout=20)

    def test_pass_fail_and_skip(self):
        self.fake("claude", "echo 'Protocol: start tasks. Source: docs/collab/PROTOCOL.md and AGENTS.md'")
        self.fake("codex", "echo 'I am not sure what you mean'")
        rc, msgs = self.run_prove(["claude", "codex", "nonexistent-agent"])
        self.assertEqual(rc, 1)
        self.assertTrue(any(m.startswith("PASS claude") for m in msgs))
        self.assertTrue(any(m.startswith("FAIL codex") for m in msgs))
        self.assertTrue(any(m.startswith("SKIP nonexistent-agent") for m in msgs))

    def test_all_pass_returns_zero_and_nothing_run_is_not_a_pass(self):
        self.fake("claude", "echo 'see PROTOCOL.md'")
        self.assertEqual(self.run_prove(["claude"])[0], 0)
        self.assertEqual(self.run_prove(["nonexistent-agent"])[0], 1)

    def test_a_crashing_agent_fails(self):
        self.fake("claude", "echo 'PROTOCOL.md' ; exit 3")
        rc, msgs = self.run_prove(["claude"])
        self.assertEqual(rc, 1)
        self.assertIn("exit 3", msgs[0])


if __name__ == "__main__":
    unittest.main()
