"""Tests for the first `adopt` pieces: ignore globs, inventory, rendering, install (collisions, idempotence), the additions-only
check and the approval list. Each test builds a throwaway git repo. Run: python3 -m unittest discover -s tests -v"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import adopt as A  # noqa: E402
import usage_ledger as L  # noqa: E402


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


class Repo(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.t = self.d / "proj"
        self.t.mkdir()
        sh(self.t, "git", "init", "-q")
        sh(self.t, "git", "config", "user.name", "Test User")
        sh(self.t, "git", "config", "user.email", "t@example.com")
        self._homes = (L.CLAUDE_HOME, L.CODEX_HOME)
        L.CLAUDE_HOME, L.CODEX_HOME = self.d / "no-claude", self.d / "no-codex"

    def tearDown(self):
        L.CLAUDE_HOME, L.CODEX_HOME = self._homes

    def put(self, rel, text="x\n"):
        f = self.t / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        return f

    def commit(self, msg="c"):
        sh(self.t, "git", "add", "-A")
        sh(self.t, "git", "commit", "-q", "-m", msg)

    def install(self, **kw):
        p = A.build(self.t, **kw)
        return p, A.install(p)


def rewrite_settings(p):
    return A.rewrite((A.KIT / "claude" / "settings.json").read_text(), p)


class Globs(unittest.TestCase):
    def test_ignore_patterns(self):
        pats = ["**/templates/**", "**/examples/**", "demos/**"]
        for yes in ("kit/templates/LOG.md.tmpl", "templates/a.md", "demos/a/b.md", "docs/examples/x.md"):
            self.assertTrue(A.ignored(yes, pats), yes)
        for no in ("docs/templates.md", "src/demos/a.md", "README.md", "mytemplates/a.md"):
            self.assertFalse(A.ignored(no, pats), no)


class Inventory(Repo):
    def test_skips_ignored_and_placeholder_files_and_classifies(self):
        self.put("README.md")
        self.put("CHANGELOG.md")
        self.put("TODO.md")
        self.put("docs/plan.md")
        self.put("docs/templates/LOG.md", "# Log\n")          # ignored by path
        self.put("docs/sample.md", "# {{title}}\n")            # placeholders: a sample
        self.commit()
        inv = A.inventory(self.t)
        self.assertEqual(inv["roles"]["log-like"], ["CHANGELOG.md"])
        self.assertEqual(inv["roles"]["queue-like"], ["TODO.md"])
        self.assertEqual(inv["roles"]["plan-like"], ["docs/plan.md"])
        self.assertEqual(inv["skipped"], ["docs/templates/LOG.md"])
        self.assertEqual(inv["samples"], ["docs/sample.md"])
        self.assertNotIn("docs/sample.md", sum(inv["roles"].values(), []))
        self.assertEqual((inv["commits"], inv["authors"]), (1, ["Test User"]))

    def test_ignore_list_comes_from_collab_toml(self):
        self.put("collab.toml", '[inventory]\nignore = ["notes/**"]\n')
        self.put("notes/a.md")
        self.put("docs/b.md")
        self.commit()
        inv = A.inventory(self.t)
        self.assertEqual(inv["skipped"], ["notes/a.md"])

    def test_detects_a_repo_that_ships_the_kit(self):
        self.put("kit/tools/collab_config.py")
        self.commit()
        self.assertTrue(A.inventory(self.t)["ships_kit"])


class Install(Repo):
    def setUp(self):
        super().setUp()
        self.put("README.md", "# proj\n")
        self.commit("init")
        self.base = A.git(self.t, "rev-parse", "HEAD").stdout.strip()

    def test_greenfield_install_is_rendered_and_additions_only(self):
        p, rc = self.install()
        self.assertEqual(rc, 0)
        for rel in ("collab/task.py", "docs/collab/PROTOCOL.md", "docs/collab/ADOPT.md", "docs/collab/PEOPLE.md", "docs/collab/MANIFEST", "plan/LOG.md",
                    "AGENTS.md", "CLAUDE.md", "collab.toml", ".claude/settings.json", ".githooks/pre-commit"):
            self.assertTrue((self.t / rel).exists(), rel)
        self.assertTrue(os.access(self.t / ".githooks" / "pre-commit", os.X_OK))
        self.assertTrue(os.access(self.t / ".claude" / "hooks" / "collab_run_guarded.sh", os.X_OK))
        everything = "\n".join(f.read_text() for f in self.t.rglob("*") if f.is_file() and ".git/" not in str(f) and f.suffix != ".pyc")
        self.assertNotIn("{{project}}", everything)
        self.assertNotIn("{{adoption_status}}", everything)
        self.assertNotRegex(everything, r"(?<![\w./-])tools/(task|usage_ledger|doctor|check_log_row|collab_config)")
        self.assertIn("python3 collab/task.py start", (self.t / "AGENTS.md").read_text())
        self.assertIn('project = "proj"', (self.t / "collab.toml").read_text())
        self.assertEqual(A.additions_only(self.t, self.base), [])

    def test_a_greenfield_init_leaves_nothing_to_adopt_so_the_status_is_done(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            rc = A.init_greenfield(self.t, "collab", "proj")
        self.assertEqual(rc, 0)
        self.assertIn("Adoption status: **done**", (self.t / "AGENTS.md").read_text())

    def test_manifest_hashes_final_content_and_the_block_separately(self):
        self.install()
        lines = (self.t / "docs/collab/MANIFEST").read_text().splitlines()
        paths = [l.split("  ", 1)[1] for l in lines]
        self.assertIn("AGENTS.md#collab-block", paths)
        self.assertNotIn("AGENTS.md", paths)               # the project's own file is not kit-owned
        self.assertIn("collab/task.py", paths)
        r = subprocess.run([sys.executable, str(self.t / "collab" / "doctor.py")], capture_output=True, text=True, cwd=self.t)
        self.assertIn("kit files: unchanged since install", r.stdout)

    def test_commits_get_agent_and_user_trailers_and_a_person_is_human(self):
        import os
        self.install()
        sh(self.t, "git", "config", "core.hooksPath", ".githooks")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "COLLAB"))}

        def commit(msg, **extra):
            self.put("f.txt", msg)
            sh(self.t, "git", "add", "-A")
            subprocess.run(["git", "commit", "-q", "-m", msg], cwd=self.t, env={**env, **extra}, check=True, capture_output=True)
            return subprocess.run(["git", "log", "-1", "--format=%(trailers:key=Agent,key=User,valueonly,separator=;)"], cwd=self.t, capture_output=True, text=True).stdout.strip()
        self.assertEqual(commit("by an agent", COLLAB_WHO="codex/gpt-x"), "codex/gpt-x;Test User")
        self.assertEqual(commit("by a person", COLLAB_WHO="human"), "human;Test User")

    def test_an_existing_prepare_commit_msg_hook_is_left_alone_with_a_note(self):
        self.put(".githooks/prepare-commit-msg", "#!/bin/sh\nexit 0\n")
        self.commit("their hook")
        p, rc = self.install()
        self.assertEqual((rc, (self.t / ".githooks/prepare-commit-msg").read_text()), (0, "#!/bin/sh\nexit 0\n"))
        self.assertTrue(any("prepare-commit-msg" in n and "trailers" in n for n in p.notes))

    def test_custom_kit_dir_is_used_everywhere(self):
        p, rc = self.install(kitdir="kit_x")
        self.assertEqual(rc, 0)
        self.assertTrue((self.t / "kit_x" / "usage_ledger.py").exists())
        self.assertIn("kit_x/usage_ledger.py", (self.t / ".claude/settings.json").read_text())
        self.assertIn("kit_x/check_log_row.py", (self.t / ".githooks/pre-commit").read_text())
        r = subprocess.run([sys.executable, str(self.t / "kit_x" / "collab_config.py"), "get", "records.log"], capture_output=True, text=True, cwd=self.t)
        self.assertEqual(r.stdout.strip(), "plan/LOG.md")

    def test_a_taken_record_name_is_left_alone_and_the_kit_uses_another(self):
        self.put("plan/LOG.md", "my own log\n")
        self.commit()
        p, rc = self.install()
        self.assertEqual(rc, 0)
        self.assertEqual((self.t / "plan/LOG.md").read_text(), "my own log\n")
        self.assertTrue((self.t / "plan/LOG_kit_1.md").exists())
        toml = (self.t / "collab.toml").read_text()
        self.assertIn('log = "plan/LOG_kit_1.md"', toml)
        self.assertIn('[legacy]', toml)
        self.assertIn('log = "plan/LOG.md"', toml.split("[legacy]")[1])
        self.assertIn("plan/LOG_kit_1.md", (self.t / "AGENTS.md").read_text())
        self.assertIn("NAME TAKEN: plan/LOG.md", A.report(p))
        self.assertEqual(A.additions_only(self.t, "HEAD"), [])

    def test_conflicting_kit_owned_file_stops_everything_before_writing(self):
        self.put("docs/collab/PROTOCOL.md", "someone else's\n")
        self.commit()
        before = sorted(str(f) for f in self.t.rglob("*") if f.is_file() and ".git/" not in str(f))
        p, rc = self.install()
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(str(f) for f in self.t.rglob("*") if f.is_file() and ".git/" not in str(f)), before)
        self.assertEqual((self.t / "docs/collab/PROTOCOL.md").read_text(), "someone else's\n")

    def test_a_foreign_folder_with_the_kit_dir_name_is_a_conflict(self):
        self.put("collab/notes.txt")
        self.commit()
        p, rc = self.install()
        self.assertEqual(rc, 1)
        self.assertTrue(any("collab/" in c[0] for c in p.conflicts))

    def test_a_kit_dir_holding_only_bytecode_caches_is_not_a_conflict(self):
        (self.t / "collab" / "__pycache__").mkdir(parents=True)
        p, rc = self.install()
        self.assertEqual((rc, p.conflicts), (0, []))

    def test_existing_agents_and_claude_files_are_never_written(self):
        self.put("AGENTS.md", "# Mine\nRules.\n")
        self.put("CLAUDE.md", "# Claude notes\n")
        self.commit()
        p, rc = self.install()
        self.assertEqual(rc, 0)
        self.assertEqual((self.t / "AGENTS.md").read_text(), "# Mine\nRules.\n")
        self.assertEqual((self.t / "CLAUDE.md").read_text(), "# Claude notes\n")
        paths = {pr["path"]: pr for pr in p.proposals}
        self.assertIn("<!-- collab:begin", paths["AGENTS.md"]["new"])
        self.assertTrue(paths["AGENTS.md"]["new"].startswith("# Mine\nRules.\n"))
        self.assertIn("CLAUDE.md", paths)
        self.assertEqual(A.additions_only(self.t, "HEAD"), [])

    def test_existing_block_is_replaced_not_duplicated_in_the_proposal(self):
        self.install()
        agents = self.t / "AGENTS.md"
        agents.write_text(agents.read_text().replace("Adoption status: **in-progress**", "Adoption status: **pending**"))
        p = A.build(self.t)
        new = [pr for pr in p.proposals if pr["path"] == "AGENTS.md"][0]["new"]
        self.assertEqual(new.count("<!-- collab:begin"), 1)
        self.assertIn("Adoption status: **in-progress**", new)

    def test_rerun_is_idempotent(self):
        self.install()
        p, rc = self.install()
        self.assertEqual((rc, len(p.writes), p.relocated, p.conflicts), (0, 0, {}, []))
        self.assertEqual(len(p.skipped) > 5, True)

    def test_existing_settings_are_merged_not_replaced(self):
        self.put(".claude/settings.json", json.dumps({"permissions": {"allow": ["Bash(ls)"]},
                                                      "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine.sh"}]}]}}))
        self.commit()
        p, rc = self.install()
        self.assertEqual(json.loads((self.t / ".claude/settings.json").read_text())["permissions"], {"allow": ["Bash(ls)"]})
        merged = json.loads([pr for pr in p.proposals if pr["path"] == ".claude/settings.json"][0]["new"])
        cmds = [h["command"] for g in merged["hooks"]["Stop"] for h in g["hooks"]]
        self.assertIn("mine.sh", cmds)
        self.assertTrue(any("collab_log_reminder.sh" in c for c in cmds))
        self.assertEqual(merged["permissions"], {"allow": ["Bash(ls)"]})
        self.assertEqual(A.merge_settings(merged, merged), merged)      # merging twice adds nothing

    def test_prototype_hooks_are_replaced_not_doubled_and_other_hooks_are_kept(self):
        old = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/log_reminder.sh"},
                                             {"type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR\"/tools/usage_ledger.py record --from-hook"},
                                             {"type": "command", "command": "black ."}]}],
                         "SessionEnd": [{"hooks": [{"type": "command", "command": "python3 tools/usage_ledger.py record --from-hook"}]}]}}
        self.put(".claude/settings.json", json.dumps(old))
        self.commit()
        p, rc = self.install()
        pr = [x for x in p.proposals if x["path"] == ".claude/settings.json"][0]
        merged = json.loads(pr["new"])
        cmds = [h["command"] for ev in merged["hooks"].values() for g in ev for h in g["hooks"]]
        self.assertFalse([c for c in cmds if "tools/usage_ledger.py" in c or c.endswith("/log_reminder.sh")], cmds)
        self.assertIn("black .", cmds)
        self.assertEqual(sum("collab/usage_ledger.py record" in c for c in cmds), 2)       # Stop and SessionEnd, once each
        self.assertIn("replaces your earlier usage ledger recording hook in Stop", pr["why"])
        self.assertIn("replaces your earlier LOG reminder hook", pr["why"])
        self.assertEqual(A.merge_settings(merged, json.loads(rewrite_settings(p))), merged)  # applying it again changes nothing
        self.assertEqual(json.loads((self.t / ".claude/settings.json").read_text()), old)    # nothing is written before approval

    def test_hooks_that_do_something_else_are_never_replaced(self):
        old = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notify.sh usage_ledger_summary"}, {"type": "command", "command": "other_reminder.sh"}]}]}}
        self.put(".claude/settings.json", json.dumps(old))
        self.commit()
        p, rc = self.install()
        merged = json.loads([x for x in p.proposals if x["path"] == ".claude/settings.json"][0]["new"])
        cmds = [h["command"] for g in merged["hooks"]["Stop"] for h in g["hooks"]]
        self.assertIn("notify.sh usage_ledger_summary", cmds)
        self.assertIn("other_reminder.sh", cmds)

    def test_a_precommit_hook_that_already_records_usage_is_noted(self):
        self.put(".githooks/pre-commit", "#!/bin/bash\npython3 tools/usage_ledger.py record --quiet\n")
        self.commit()
        p, rc = self.install()
        self.assertTrue(any("already runs a ledger or LOG check" in n for n in p.notes))
        self.assertIn("NOTE: .githooks/pre-commit already runs", A.report(p))
        self.assertIn("usage_ledger.py record --quiet", (self.t / ".githooks/pre-commit").read_text())

    def test_a_hand_kept_log_queue_and_task_folder_are_never_read_or_used_whatever_their_shape(self):
        log = "# Project log\n\n| Date | Area | What | Pointer |\n|---|---|---|---|\n| 2026-02-01 | `a` | a row | task:x |\n"
        queue = "# Open work\n\n| ID | Item | Status | Next |\n|---|---|---|---|\n| A1 | thing | open | do it |\n"
        self.put("plan/LOG.md", log)
        self.put("plan/open_work_next.md", queue)
        self.put("plan/tasks/2026-01-01_old.md", "an old doc\n")
        self.commit()
        p, rc = self.install()
        self.assertEqual(rc, 0)
        self.assertEqual(p.relocated, {"log": "plan/LOG_kit_1.md", "queue": "plan/open_work_next_kit_1.md", "tasks": "plan/tasks_kit_1"})
        self.assertEqual(p.legacy, {"log": "plan/LOG.md", "queue": "plan/open_work_next.md", "tasks": "plan/tasks"})
        self.assertEqual((self.t / "plan/LOG.md").read_text(), log)
        self.assertEqual((self.t / "plan/open_work_next.md").read_text(), queue)
        self.assertEqual(sorted(f.name for f in (self.t / "plan/tasks").iterdir()), ["2026-01-01_old.md"])        # no placeholder added to the project's folder
        self.assertTrue((self.t / "plan/tasks_kit_1/.gitkeep").exists())
        self.assertFalse((self.t / "plan/collab").exists())
        self.assertEqual(A.additions_only(self.t, "HEAD"), [])
        self.assertEqual(A.install(A.build(self.t)), 0)                         # a second run keeps the names it chose
        again = A.build(self.t)
        self.assertEqual((again.relocated, again.legacy), ({}, p.legacy))        # read back from collab.toml
        self.assertFalse((self.t / "plan/LOG_kit_2.md").exists())
        self.assertEqual(A.upgrade(self.t), (0, ["already up to date"]))
        self.assertEqual(A.remove(self.t, True)[0], 0)
        self.assertEqual((self.t / "plan/LOG.md").read_text(), log)             # removing the kit never touches the project's records

    def test_doctor_lists_the_unharvested_legacy_file_until_it_is_marked_done(self):
        self.put("plan/LOG.md", "mine\n")
        self.commit()
        self.assertEqual(self.install()[1], 0)
        def doctor():
            r = subprocess.run([sys.executable, str(self.t / "collab/doctor.py")], capture_output=True, text=True, cwd=self.t)
            self.assertNotIn("FAIL", r.stdout)
            return next(l for l in r.stdout.splitlines() if "legacy records" in l)
        self.assertIn("not harvested yet", doctor())
        self.assertIn("log: plan/LOG.md", doctor())
        toml = self.t / "collab.toml"
        toml.write_text(toml.read_text().replace('[legacy]', '[legacy]\nharvested = ["log"]'))
        self.assertIn("harvest done", doctor())

    def test_the_next_free_name_is_taken_and_a_chosen_name_wins(self):
        self.put("plan/LOG.md", "mine\n")
        self.put("plan/LOG_kit_1.md", "also mine\n")
        self.commit()
        self.assertEqual(A.build(self.t).relocated["log"], "plan/LOG_kit_2.md")
        p = A.build(self.t, names={"log": "plan/events.md"})
        self.assertEqual((p.records["log"], p.legacy["log"]), ("plan/events.md", "plan/LOG.md"))
        self.put("plan/events.md", "x\n")
        self.assertTrue(any("that path exists" in why for _, why in A.build(self.t, names={"log": "plan/events.md"}).conflicts))

    def test_an_empty_task_folder_or_the_kits_own_is_not_a_clash(self):
        (self.t / "plan/tasks").mkdir(parents=True)
        (self.t / "plan/tasks/.gitkeep").write_text("")
        self.assertEqual(A.build(self.t).relocated, {})
        p, rc = self.install()
        self.assertEqual((rc, A.build(self.t).relocated), (0, {}))

    def test_no_default_record_path_is_left_in_a_rendered_file_when_all_are_renamed(self):
        self.put("plan/LOG.md", "mine\n")
        self.put("plan/open_work_next.md", "mine\n")
        self.put("plan/tasks/x.md", "mine\n")
        self.commit()
        p, rc = self.install()
        self.assertEqual(rc, 0)
        left = []
        for line in (self.t / "docs/collab/MANIFEST").read_text().splitlines():
            f = line.partition("  ")[2]
            if f and "#" not in f and (self.t / f).is_file() and f != "collab.toml":
                text = (self.t / f).read_text()
                left += [f"{f}: {m}" for m in re.findall(r"plan/(?:LOG\.md|open_work_next\.md|tasks(?![\w])|usage_kit)", text)]
        agents = (self.t / "AGENTS.md").read_text()
        left += [f"AGENTS.md: {m}" for m in re.findall(r"plan/(?:LOG\.md|open_work_next\.md|tasks(?![\w]))", agents)]
        self.assertEqual(left, [])

    def test_existing_precommit_hook_is_a_chain_proposal(self):
        self.put(".githooks/pre-commit", "#!/bin/bash\necho mine\n")
        self.commit()
        p, rc = self.install()
        self.assertIn("echo mine", (self.t / ".githooks/pre-commit").read_text())
        self.assertNotIn("collab", (self.t / ".githooks/pre-commit").read_text())
        self.assertIn(".githooks/pre-commit", [pr["path"] for pr in p.proposals])
        self.assertTrue((self.t / ".githooks/collab-pre-commit").exists())     # ours sits beside theirs
        new = [pr for pr in p.proposals if pr["path"] == ".githooks/pre-commit"][0]["new"]
        self.assertTrue(new.startswith("#!/bin/bash\necho mine\n"))              # the project's hook is kept whole, one line appended
        self.assertIn("collab-pre-commit", new)

    def test_gitignore_is_proposed_only_when_needed(self):
        p, _ = self.install()
        self.assertIn(".gitignore", [pr["path"] for pr in p.proposals])        # `.collab/` is not ignored yet
        self.assertFalse((self.t / ".gitignore").exists())
        self.put(".gitignore", "plan/usage/\n.collab/\n.claude/settings.local.json\n")
        self.commit()
        new = [pr for pr in A.build(self.t).proposals if pr["path"] == ".gitignore"][0]["new"]
        self.assertIn("!plan/usage/", new)                                        # a broader rule hides the ledger: add the negations
        self.assertTrue(new.startswith("plan/usage/\n"))

    def test_gitattributes_proposal_is_additive_and_uses_the_relocated_log(self):
        self.put("plan/LOG.md", "mine\n")
        self.put(".gitattributes", "*.png binary\n")
        self.commit()
        pr = [x for x in A.build(self.t).proposals if x["path"] == ".gitattributes"][0]
        self.assertEqual(pr["new"], "*.png binary\nplan/LOG_kit_1.md merge=union\n")

    def test_dirty_tracked_tree_refuses_to_install(self):
        self.put("README.md", "changed\n")
        rc = A.main(["install", "--target", str(self.t)])
        self.assertEqual(rc, 1)
        self.assertFalse((self.t / "collab").exists())


class AdditionsOnly(Repo):
    def test_a_delete_plus_identical_add_is_still_a_deletion(self):
        self.put("b.md")
        self.commit()
        (self.t / "b.md").unlink()
        self.put("c.md")                       # same content: git reports a rename
        sh(self.t, "git", "add", "-A")
        self.assertTrue(A.additions_only(self.t, "HEAD"))

    def test_modified_deleted_and_staged_changes_are_violations(self):
        self.put("a.md")
        self.put("b.md")
        self.commit()
        (self.t / "a.md").write_text("changed\n")
        (self.t / "b.md").unlink()
        self.put("new.md", "brand new\n")
        sh(self.t, "git", "add", "new.md")
        bad = A.additions_only(self.t, "HEAD")
        self.assertIn("M a.md", bad)
        self.assertIn("D b.md", bad)
        self.assertFalse(any("new.md" in b for b in bad))

    def test_an_approved_touch_point_is_allowed(self):
        self.put("AGENTS.md")
        self.commit()
        (self.t / "AGENTS.md").write_text("more\n")
        self.assertEqual(A.additions_only(self.t, "HEAD", allowed=("AGENTS.md",)), [])

    def test_a_kit_file_committed_after_base_may_still_change_before_the_next_commit(self):
        self.put("a.md")
        self.commit()
        base = A.git(self.t, "rev-parse", "HEAD").stdout.strip()
        self.put("collab/new.py", "one\n")
        self.commit("install")
        (self.t / "collab/new.py").write_text("two\n")                 # uncommitted change to a file that did not exist at base
        self.assertEqual(A.additions_only(self.t, base), [])
        (self.t / "a.md").write_text("changed\n")                      # but a file that existed at base is still caught
        self.assertEqual(A.additions_only(self.t, base), ["M a.md"])

    def test_committed_modification_since_base_is_caught(self):
        self.put("a.md")
        self.commit()
        base = A.git(self.t, "rev-parse", "HEAD").stdout.strip()
        (self.t / "a.md").write_text("changed\n")
        self.commit("edit")
        self.assertEqual(A.additions_only(self.t, base), ["M a.md"])


class Apply(Repo):
    def setUp(self):
        super().setUp()
        self.put("AGENTS.md", "# Mine\nRules.\n")
        self.put(".githooks/pre-commit", "#!/bin/bash\necho mine\nexit 0\n")
        self.commit("init")
        self.base = A.git(self.t, "rev-parse", "HEAD").stdout.strip()
        A.install(A.build(self.t))
        self.assertEqual(A.main(["approvals", "--target", str(self.t)]), 0)

    def run_apply(self, approve, base=None):
        args = ["apply", "--target", str(self.t), "--approve", approve] + (["--base", base] if base else [])
        return A.main(args)

    def test_apply_all_changes_only_what_the_list_showed(self):
        self.assertEqual(self.run_apply("all", self.base), 0)
        agents = (self.t / "AGENTS.md").read_text()
        self.assertTrue(agents.startswith("# Mine\nRules.\n"))
        self.assertEqual(agents.count("<!-- collab:begin"), 1)
        hook = (self.t / ".githooks/pre-commit").read_text()
        self.assertTrue(hook.startswith("#!/bin/bash\necho mine\nexit 0\n"))
        self.assertIn("collab-pre-commit", hook)
        self.assertIn("merge=union", (self.t / ".gitattributes").read_text())
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), ".githooks")
        md = (self.t / "docs/collab/adoption_approvals.md").read_text()
        self.assertIn("STATUS: APPROVED", md)
        self.assertIn("by Test User", md)

    def test_manifest_gets_the_block_hash_and_doctor_agrees(self):
        self.run_apply("all")
        man = (self.t / "docs/collab/MANIFEST").read_text()
        self.assertIn("AGENTS.md#collab-block", man)
        r = subprocess.run([sys.executable, str(self.t / "collab" / "doctor.py")], capture_output=True, text=True, cwd=self.t)
        self.assertIn("kit files: unchanged since install", r.stdout)

    def doctor(self):
        r = subprocess.run([sys.executable, str(self.t / "collab" / "doctor.py")], capture_output=True, text=True, cwd=self.t)
        return next(l for l in r.stdout.splitlines() if "kit files" in l)

    def test_doctor_ignores_the_projects_own_records_but_catches_an_edited_kit_file(self):
        self.run_apply("all")
        log = self.t / "plan/LOG.md"
        log.write_text(log.read_text() + "| 2026-01-02 | `a` | a row written after install | task:x |\n")
        (self.t / "plan/open_work_next.md").write_text("# edited queue\n")
        (self.t / "collab.toml").write_text((self.t / "collab.toml").read_text() + "\n# mine\n")
        self.assertIn("unchanged since install", self.doctor())
        (self.t / "collab/status.py").write_text((self.t / "collab/status.py").read_text() + "\n# hand edit\n")
        self.assertIn("edited since install: collab/status.py", self.doctor())

    def test_doctor_and_adopt_agree_on_which_files_the_project_owns(self):
        import doctor
        self.assertEqual(doctor.PROJECT_OWNED, A.PROJECT_OWNED)

    def test_skipped_items_are_left_alone_and_recorded(self):
        self.assertEqual(self.run_apply("1.1"), 0)
        self.assertFalse((self.t / ".gitattributes").exists())
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), "")
        md = (self.t / "docs/collab/adoption_approvals.md").read_text()
        self.assertIn("some items skipped", md)

    def test_unknown_item_changes_nothing(self):
        before = (self.t / "AGENTS.md").read_text()
        self.assertEqual(self.run_apply("9.9"), 1)
        self.assertEqual((self.t / "AGENTS.md").read_text(), before)

    def test_refuses_when_files_changed_after_the_list_was_written(self):
        (self.t / "AGENTS.md").write_text("# Mine\nRules, edited after the list.\n")
        self.assertEqual(self.run_apply("all"), 1)
        self.assertNotIn("collab:begin", (self.t / "AGENTS.md").read_text())

    def test_needs_an_answer_and_an_existing_list(self):
        self.assertEqual(A.main(["apply", "--target", str(self.t)]), 2)
        (self.t / "docs/collab/adoption_approvals.md").unlink()
        self.assertEqual(self.run_apply("all"), 1)

    def test_apply_before_install_is_refused(self):
        (self.t / "docs/collab/MANIFEST").unlink()
        self.assertEqual(self.run_apply("all"), 1)
        self.assertFalse((self.t / ".gitattributes").exists())

    def test_other_hook_manager_is_not_overridden(self):
        A.git(self.t, "config", "core.hooksPath", ".husky")
        self.run_apply("all")
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), ".husky")

    def test_rerun_after_apply_proposes_nothing_new(self):
        self.run_apply("all")
        p = A.build(self.t)
        self.assertEqual([pr["path"] for pr in p.proposals], [])
        self.assertEqual(p.conflicts, [])


class Approvals(Repo):
    def test_list_has_every_section_and_nothing_applied(self):
        self.put("AGENTS.md", "# Mine\n")
        self.put("docs/notes/2026-12-02-150314-this-session.txt", "export\n")
        self.put("notes/a.md")
        self.commit()
        p = A.build(self.t)
        md = A.approvals_md(self.t, p, A.inventory(self.t))
        self.assertIn("NOT APPROVED", md)
        self.assertIn("```diff", md)
        self.assertIn("+<!-- collab:begin", md)
        self.assertIn("- [ ] `notes/`", md)
        self.assertIn("`docs/notes/2026-12-02-150314-this-session.txt`: looks like a saved conversation export", md)
        for h in ("Gate A", "## 3. Hooks", "## 4. Backfill budget", "## 5. Who is recorded"):
            self.assertIn(h, md)
        self.assertEqual((self.t / "AGENTS.md").read_text(), "# Mine\n")

    def test_command_refuses_to_overwrite_an_existing_approvals_file(self):
        self.put("README.md")
        self.commit()
        self.assertEqual(A.main(["approvals", "--target", str(self.t)]), 0)
        self.assertEqual(A.main(["approvals", "--target", str(self.t)]), 1)


if __name__ == "__main__":
    unittest.main()
