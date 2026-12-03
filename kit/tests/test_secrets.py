"""Tests for the secrets scan and where it is used: backfill drafts, context candidates, and the opt-in pre-commit step."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import secrets_scan as S  # noqa: E402
import backfill as B  # noqa: E402
import adopt as A  # noqa: E402
from test_backfill import Repo as GitRepo  # noqa: E402
from test_adopt import Repo as AdoptRepo  # noqa: E402

# Fake values, assembled at runtime so no real-looking secret sits in the source.
FAKES = {
    "private key block": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "AWS access key id": "key = AKIA" + "ABCDEFGHIJKLMNOP",
    "GitHub token": "token ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
    "Slack token": "xoxb-" + "123456789012-abcdefghij",
    "Google API key": "AIza" + "SyA1B2C3D4E5F6G7H8I9J0K1L2M3N4O5P6Q",
    "API key (sk- prefix)": "sk-" + "abcdefghijklmnopqrstuvwxyz0123",
    "JSON web token": "eyJ" + "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop",
    "bearer token": "Authorization: Bearer " + "abcdefghijklmnop1234",
    "password in a URL": "https://user:" + "hunter22@example.com/x",
    "secret assignment": "api_key = " + "abcdef1234567890ABCDEF",
}
SAFE = ["Built the parser and fixed the date handling", "commit 0123456789abcdef0123456789abcdef01234567 fixed it", "password = x", "set the password field in the form",
        "sk-short", "see https://example.com/docs for details", "token count per call is 4000"]


class Patterns(unittest.TestCase):
    def test_each_kind_is_found_and_labelled_with_its_line(self):
        for kind, text in FAKES.items():
            self.assertEqual(S.scan_text("harmless\n" + text), [(2, kind)], kind)

    def test_ordinary_text_is_not_flagged(self):
        for text in SAFE:
            self.assertEqual(S.scan_text(text), [], text)

    def test_credential_looking_file_names(self):
        for yes in (".env", ".env.production", "server.pem", "deploy.key", "id_rsa", "x/y/credentials.json", ".npmrc", "prod.tfvars",
                    "~/.codex/auth.json", "client_secret_123.json", "/home/u/.ssh/config", "/home/u/.aws/anything.txt", "x/.kube/y"):
            self.assertTrue(S.credential_path(yes), yes)
        for no in ("README.md", "environment.md", "keys.md", "notes/export.txt", "docs/auth.md", "sshd-notes.md"):
            self.assertFalse(S.credential_path(no), no)


class Cli(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.script = os.path.join(os.path.dirname(__file__), "..", "tools", "secrets_scan.py")

    def run_cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, self.script, *args], capture_output=True, text=True, cwd=cwd)

    def test_findings_name_the_file_line_and_kind_but_never_the_value(self):
        f = self.d / "notes.md"
        f.write_text("ok\n" + FAKES["GitHub token"] + "\n")
        r = self.run_cli(str(f))
        self.assertEqual(r.returncode, 1)
        self.assertIn(":2: GitHub token", r.stdout)
        self.assertNotIn("a1B2c3D4", r.stdout + r.stderr)

    def test_a_credentials_file_is_reported_and_not_read(self):
        f = self.d / ".env"
        f.write_text("harmless\n")
        r = self.run_cli(str(f))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not read", r.stdout)

    def test_clean_file_and_missing_file(self):
        f = self.d / "ok.md"
        f.write_text("nothing here\n")
        self.assertEqual(self.run_cli(str(f)).returncode, 0)
        self.assertEqual(self.run_cli(str(self.d / "missing.md")).returncode, 2)
        self.assertEqual(self.run_cli().returncode, 2)

    def test_staged_mode_scans_only_added_lines(self):
        for c in (["init", "-q"], ["config", "user.name", "T"], ["config", "user.email", "t@x"]):
            subprocess.run(["git", "-C", str(self.d), *c], check=True, capture_output=True)
        (self.d / "a.md").write_text(FAKES["Slack token"] + "\n")
        subprocess.run(["git", "-C", str(self.d), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.d), "commit", "-q", "-m", "old secret already committed"], check=True)
        (self.d / "b.md").write_text("fine\n")
        subprocess.run(["git", "-C", str(self.d), "add", "-A"], check=True)
        self.assertEqual(self.run_cli("--staged", cwd=self.d).returncode, 0)                  # the old line is not an added line
        (self.d / "b.md").write_text("fine\n" + FAKES["AWS access key id"] + "\n")
        subprocess.run(["git", "-C", str(self.d), "add", "-A"], check=True)
        r = self.run_cli("--staged", cwd=self.d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("b.md: added line 2: AWS access key id", r.stdout)


class InBackfill(GitRepo):
    def test_a_secret_in_a_commit_subject_never_reaches_the_draft(self):
        self.commit("2026-01-02", "Rotate " + FAKES["GitHub token"], ["src/a.py"])
        text, n, _ = self.rows()
        self.assertEqual(n, 1)
        self.assertNotIn("a1B2c3D4", text.split("<!--")[0])
        self.assertIn("redacted", text)

    def test_accept_refuses_a_row_that_looks_like_it_holds_a_secret(self):
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text("# Log\n\n| Date | Area | What | Pointer |\n|---|---|---|---|\n| 2026-03-01 | `kit` | newest | task:x |\n")
        review = self.t / "d.md"
        review.write_text("- [x] | 2026-01-02 | `src` | used " + FAKES["Slack token"] + " | inferred:abc1234 |\n")
        rc, msg = B.accept(self.t, review)
        self.assertEqual(rc, 1)
        self.assertIn("Slack token", msg)
        self.assertNotIn("xoxb-1234", msg)
        self.assertNotIn("xoxb", (self.t / "plan/LOG.md").read_text())


class InAdoption(AdoptRepo):
    def test_credential_like_files_are_never_offered_as_context_sources(self):
        self.put("docs/notes/2026-12-02-150314-session.txt", "export\n")
        self.put("docs/notes/.env.export.txt", "KEY=1\n")
        self.put("secrets.export.txt", "x\n")
        self.commit()
        offered = [p for p, _ in A.context_candidates(self.t)]
        self.assertIn("docs/notes/2026-12-02-150314-session.txt", offered)
        self.assertNotIn("docs/notes/.env.export.txt", offered)
        self.assertNotIn("secrets.export.txt", offered)


class PreCommit(unittest.TestCase):
    """The opt-in hook step, with the real shell hook (see Hooks in test_collab for the setup)."""
    def test_off_by_default_warns_when_on_blocks_with_enforce(self):
        from test_collab import Hooks
        h = Hooks("test_session_notice_is_silent_when_clean_and_valid_json_when_not")
        h.setUp()
        try:
            (h.root / "notes.txt").write_text(FAKES["GitHub token"] + "\n")
            r = h.sh("git add -A && git commit -m one")
            self.assertNotIn("possible secret", r.stderr)
            (h.root / "collab.toml").write_text("[secrets]\nprecommit = true\n")
            (h.root / "more.txt").write_text(FAKES["Slack token"] + "\n")
            r = h.sh("git add -A && git commit -m two")
            self.assertIn("WARNING (pre-commit): possible secret", r.stderr)
            self.assertEqual(r.returncode, 0)
            self.assertNotIn("xoxb-1234", r.stderr)
            (h.root / "collab.toml").write_text("[secrets]\nprecommit = true\n[log]\nenforce = true\n")
            (h.root / "third.txt").write_text(FAKES["AWS access key id"] + "\n")
            r = h.sh("git add -A && git commit -m three")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("ERROR (pre-commit): possible secret", r.stderr)
        finally:
            h.tearDown() if hasattr(h, "tearDown") else None


if __name__ == "__main__":
    unittest.main()
