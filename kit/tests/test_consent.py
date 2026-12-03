"""Tests for the consent pages (consent.py): the request rules (token, Host, Origin, size), that previews write nothing, and each page's confirm step
(approval list, Gate A, Gate B drafts and outside sessions). The server runs on a free port in a thread."""
import hashlib
import http.client
import os
import sys
import threading
import unittest
import unittest.mock
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from test_adopt import Repo as AdoptRepo  # noqa: E402
from test_backfill import Repo as GitRepo, LOG  # noqa: E402
from test_outside import Outside  # noqa: E402
import adopt as A  # noqa: E402
import backfill as B  # noqa: E402
import consent as X  # noqa: E402

TOKEN = "tok-for-tests"


class Served:
    """Mixin: start the consent server for self.consent_root and offer get/post helpers."""
    def serve(self, root):
        self.srv = X.make_server(Path(root), 0, TOKEN)
        self.port = self.srv.server_address[1]
        th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        th.start()

        def stop():
            self.srv.shutdown()
            self.srv.server_close()
            th.join(5)
        self.addCleanup(stop)

    def req(self, method, path, body=None, host=None, origin="same", ctype="application/x-www-form-urlencoded"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest(method, path, skip_host=True)
            c.putheader("Host", host or f"127.0.0.1:{self.port}")
            if origin == "same":
                origin = f"http://127.0.0.1:{self.port}"
            if origin:
                c.putheader("Origin", origin)
            data = body.encode() if isinstance(body, str) else (body or b"")
            if method in ("POST", "PUT"):
                c.putheader("Content-Type", ctype)
            c.putheader("Content-Length", str(len(data)))
            c.endheaders(data)
            r = c.getresponse()
            return r.status, r.read().decode(), dict(r.getheaders())
        finally:
            c.close()

    def get(self, page="", token=TOKEN, **q):
        qs = urlencode({"t": token, **q}) if token is not None else urlencode(q)
        return self.req("GET", f"/{page}?{qs}")

    def post(self, action, fields, token=TOKEN, **kw):
        pairs = ([("t", token)] if token is not None else []) + [(k, v) for k, vs in fields.items() for v in (vs if isinstance(vs, list) else [vs])]
        return self.req("POST", f"/act/{action}", urlencode(pairs), **kw)


def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(root.rglob("*")):
        if f.is_file() and ".git/" not in f.as_posix():
            h.update(f.relative_to(root).as_posix().encode() + f.read_bytes())
    return h.hexdigest()


class Rules(Served, GitRepo):
    def setUp(self):
        super().setUp()
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG)
        self.serve(self.t)

    def test_every_page_needs_the_token(self):
        for tok in (None, "", "wrong", TOKEN[:-1]):
            self.assertEqual(self.get("", token=tok)[0], 403, tok)
        self.assertEqual(self.get("")[0], 200)
        for page in ("approvals", "gate-a", "drafts", "outside"):
            self.assertEqual(self.get(page)[0], 200, page)

    def test_unknown_page_is_404_and_other_methods_are_refused(self):
        self.assertEqual(self.get("nope")[0], 404)
        for m in ("PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
            self.assertEqual(self.req(m, f"/?t={TOKEN}")[0], 405, m)

    def test_a_foreign_host_header_is_refused(self):
        self.assertEqual(self.req("GET", f"/?t={TOKEN}", host="evil.example")[0], 403)
        self.assertEqual(self.req("POST", "/act/gate-a-save", urlencode({"t": TOKEN}), host="evil.example")[0], 403)

    def test_post_needs_a_local_origin_the_token_and_form_encoding(self):
        f = {"src": "x"}
        self.assertEqual(self.post("gate-a-save", f, origin=None)[0], 403)
        self.assertEqual(self.post("gate-a-save", f, origin="http://evil.example")[0], 403)
        self.assertEqual(self.post("gate-a-save", f, origin=f"http://127.0.0.1:{self.port + 1}")[0], 403)
        self.assertEqual(self.post("gate-a-save", f, token=None)[0], 403)
        self.assertEqual(self.post("gate-a-save", f, token="wrong")[0], 403)
        self.assertEqual(self.post("gate-a-save", f, ctype="text/plain")[0], 415)
        self.assertEqual(self.post("no-such-action", f)[0], 404)
        self.assertEqual(self.req("POST", "/elsewhere", urlencode({"t": TOKEN}))[0], 404)

    def test_an_oversize_body_is_refused_before_it_is_read(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest("POST", "/act/gate-a-save", skip_host=True)
            c.putheader("Host", f"127.0.0.1:{self.port}")
            c.putheader("Origin", f"http://127.0.0.1:{self.port}")
            c.putheader("Content-Type", "application/x-www-form-urlencoded")
            c.putheader("Content-Length", str(X.MAX_BODY + 1))
            c.endheaders()
            self.assertEqual(c.getresponse().status, 413)
        finally:
            c.close()

    def test_no_javascript_and_a_strict_policy_are_served(self):
        status, html, headers = self.get("gate-a")
        self.assertNotIn("<script", html.lower())
        csp = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("script-src", csp)
        self.assertIn("frame-ancestors 'none'", csp)

    def test_visiting_every_page_and_previewing_writes_nothing(self):
        (self.t / "x.txt").write_text("hello\n")
        before = tree_hash(self.t)
        for page in ("", "approvals", "gate-a", "drafts", "outside"):
            self.get(page)
        self.assertEqual(self.post("gate-a-preview", {"other": "x.txt"})[0], 200)
        self.assertEqual(self.post("drafts-preview", {"inc": "0", "row0": "| 2026-01-01 | `a` | x | y |"})[0], 200)
        self.assertEqual(tree_hash(self.t), before)


class GateA(Served, GitRepo):
    def setUp(self):
        super().setUp()
        (self.t / "notes").mkdir()
        (self.t / "notes/a.md").write_text("x" * 400)
        (self.t / "notes/.env").write_text("SECRET=1\n")
        (self.t / ".env").write_text("A=1\n")
        self.serve(self.t)
        self.record = self.t / "docs/collab/gate_a.md"

    def test_preview_shows_files_and_a_token_estimate_and_never_counts_credential_files(self):
        _, html, _ = self.post("gate-a-preview", {"other": "notes"})
        self.assertIn("Confirm Gate A", html)
        self.assertIn("<td class=n>1</td><td class=n>400</td><td class=n>about 100</td>", html)
        self.assertIn("sent to the model provider", html)
        self.assertFalse(self.record.exists())

    def test_confirm_records_the_approval_with_who_and_when_and_appends_next_time(self):
        self.post("gate-a-save", {"src": "notes", "exclude": "notes/private\nsecret.txt"})
        text = self.record.read_text()
        self.assertIn(f"- approved: `{(self.t / 'notes').resolve()}` (1 files, about 100 tokens; 1 credential-like file(s) never read)", text)
        self.assertIn("- never read: `notes/private`", text)
        self.assertIn("- never read: `secret.txt`", text)
        self.assertIn("by Dev", text)
        self.post("gate-a-save", {"src": "notes"})
        self.assertEqual(self.record.read_text().count("## 20"), 2)
        self.assertEqual(X.approved_folders(X.Ctx(self.t, TOKEN)), [str((self.t / "notes").resolve())])

    def test_credential_files_and_missing_paths_are_refused_and_nothing_is_written(self):
        _, html, _ = self.post("gate-a-preview", {"other": ".env\nno/such/dir"})
        self.assertIn("credentials file", html)
        self.assertIn("does not exist", html)
        self.assertNotIn("Confirm and record", html)
        status, html, _ = self.post("gate-a-save", {"src": [".env", "no/such/dir"]})
        self.assertIn("Nothing valid to record", html)
        self.assertFalse(self.record.exists())

    def test_agent_auth_files_and_key_folders_are_refused(self):
        home = self.t / "home"
        (home / ".codex").mkdir(parents=True)
        (home / ".codex/auth.json").write_text("{}")
        (home / ".ssh").mkdir()
        (home / ".ssh/config").write_text("Host x\n")
        _, html, _ = self.post("gate-a-preview", {"other": f"{home}/.codex/auth.json\n{home}/.ssh\n{home}/.ssh/config"})
        self.assertEqual(html.count("credentials file"), 3)
        self.assertNotIn("Confirm and record", html)

    def test_nothing_chosen_is_not_recorded(self):
        _, html, _ = self.post("gate-a-preview", {"other": "  \n"})
        self.assertIn("nothing will be recorded", html)

    def test_a_huge_folder_is_refused_with_advice(self):
        with unittest.mock.patch.object(X, "MAX_FILES", 3):
            for i in range(5):
                (self.t / f"notes/f{i}.md").write_text("x")
            _, html, _ = self.post("gate-a-preview", {"other": "notes"})
        self.assertIn("approve a narrower folder", html)

    def test_page_text_is_escaped(self):
        _, html, _ = self.post("gate-a-preview", {"other": "<script>alert(1)</script>"})
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;", html)


class Drafts(Served, GitRepo):
    def setUp(self):
        super().setUp()
        (self.t / "plan").mkdir()
        (self.t / "plan/LOG.md").write_text(LOG)
        self.commit("2026-01-02", "Add parser", ["src/a.py"])
        self.commit("2026-01-05", "Write the docs", ["docs/x.md"])
        self.commit("2026-01-09", "Tune the build", ["build/y.sh"])
        text, self.n, _ = B.draft(self.t)
        (self.t / "plan/tasks").mkdir()
        self.file = self.t / "plan/tasks/2026-03-02_backfill_drafts.md"
        self.file.write_text(text)
        self.serve(self.t)
        self.log = self.t / "plan/LOG.md"

    def rows_in_log(self):
        return [l for l in self.log.read_text().splitlines() if "inferred:" in l]

    def draft_rows(self):
        return X.parse_drafts(self.file.read_text(), self.log.read_text())

    def test_page_lists_each_draft_row_unticked_with_its_commit(self):
        self.assertEqual(self.n, 3)
        _, html, _ = self.get("drafts")
        self.assertEqual(html.count('name="inc"'), 3)
        self.assertNotIn("checked", html)
        self.assertIn("Add parser", html)
        self.assertIn("inferred from git history", html)

    def test_confirm_adds_only_the_ticked_rows_with_edits_and_in_date_order(self):
        rows = self.draft_rows()
        edited = rows[1]["row"].replace("Write the docs", "Write the user guide")
        fields = {"f": self.file.name, "inc": [str(rows[1]["n"]), str(rows[0]["n"])], f"row{rows[1]['n']}": edited, f"row{rows[0]['n']}": rows[0]["row"]}
        _, html, _ = self.post("drafts-preview", fields)
        self.assertIn("Confirm and add to the LOG", html)
        self.assertEqual(self.rows_in_log(), [])                       # the preview wrote nothing
        _, html, _ = self.post("drafts-save", fields)
        self.assertIn("added 2 row(s)", html)
        got = self.rows_in_log()
        self.assertEqual(len(got), 2)
        self.assertIn("Add parser", got[0])
        self.assertIn("Write the user guide", got[1])
        self.assertNotIn("Tune the build", self.log.read_text())
        self.assertIn("existing newest row", self.log.read_text())

    def test_rows_already_in_the_log_are_no_longer_offered(self):
        rows = self.draft_rows()
        self.post("drafts-save", {"f": self.file.name, "inc": str(rows[0]["n"]), f"row{rows[0]['n']}": rows[0]["row"]})
        self.assertEqual(len(self.draft_rows()), 2)
        _, html, _ = self.get("drafts")
        self.assertEqual(html.count('name="inc"'), 2)

    def test_a_row_that_looks_like_it_holds_a_secret_is_blocked_at_preview_and_at_confirm(self):
        rows = self.draft_rows()
        bad = rows[0]["row"].replace("Add parser", "Add parser key AKIAIOSFODNN7EXAMPLE")
        fields = {"f": self.file.name, "inc": str(rows[0]["n"]), f"row{rows[0]['n']}": bad}
        _, html, _ = self.post("drafts-preview", fields)
        self.assertIn("secret", html)
        self.assertNotIn("Confirm and add to the LOG", html)
        _, html, _ = self.post("drafts-save", fields)
        self.assertIn("secret", html)
        self.assertEqual(self.rows_in_log(), [])

    def test_an_origin_row_is_offered_once_and_not_again_after_it_is_accepted(self):
        row = "| 2025-12-01 | `meta` | History before this repo is not in git; add it from outside sources or by hand | inferred:abc1234#origin |"
        self.file.write_text(self.file.read_text() + f"- [ ] {row}\n  <!-- origin of this repo: the first commit is abc1234 (Import) -->\n")
        origin = [d for d in self.draft_rows() if "#origin" in d["row"]]
        self.assertEqual(len(origin), 1)
        n = origin[0]["n"]
        self.post("drafts-save", {"f": self.file.name, "inc": str(n), f"row{n}": origin[0]["row"]})
        self.assertEqual([d for d in self.draft_rows() if "#origin" in d["row"]], [])
        _, html, _ = self.get("drafts")
        self.assertNotIn("no commit", html)

    def test_a_forged_row_number_or_a_malformed_edit_is_refused(self):
        rows = self.draft_rows()
        _, html, _ = self.post("drafts-save", {"f": self.file.name, "inc": "99", "row99": "| 2026-01-01 | `a` | injected | task:x |"})
        self.assertIn("not an open draft row", html)
        n = rows[0]["n"]
        _, html, _ = self.post("drafts-save", {"f": self.file.name, "inc": str(n), f"row{n}": "just some text"})
        self.assertIn("four cells", html)
        self.assertEqual(self.rows_in_log(), [])

    def test_a_draft_file_name_cannot_point_outside_the_task_folder(self):
        (self.t / "evil_backfill_drafts.md").write_text(self.file.read_text())
        self.assertIsNone(X.draft_path(X.Ctx(self.t, TOKEN), "../../evil_backfill_drafts.md"))
        _, html, _ = self.post("drafts-save", {"f": "../../evil_backfill_drafts.md", "inc": "0", "row0": "| 2026-01-01 | `a` | x | y |"})
        self.assertIn("does not exist", html)

    def test_newlines_in_an_edited_row_cannot_add_a_second_row(self):
        rows = self.draft_rows()
        n = rows[0]["n"]
        text = rows[0]["row"] + "\n| 2026-01-01 | `a` | smuggled | task:x |"
        self.post("drafts-save", {"f": self.file.name, "inc": str(n), f"row{n}": text})
        self.assertNotIn("smuggled", self.log.read_text())

    def test_no_draft_file_explains_what_to_run(self):
        self.file.unlink()
        _, html, _ = self.get("drafts")
        self.assertIn("backfill.py draft", html)


class OutsidePage(Served, Outside):
    def setUp(self):
        super().setUp()
        self.claude_session("S-one", [0, 5, 10])
        self.claude_session("S-two", [20, 25])
        self.serve(self.root)
        self.rows_before = len(self.rows())

    def listing(self):
        rows, err = X.load_sessions(str(self.folder))
        self.assertEqual(err, "")
        return rows

    def fields(self, include, task="unassigned", **extra):
        out = {"folder": str(self.folder), "task": task}
        for i, r in enumerate(self.listing()):
            out[f"act{i}"] = "yes" if r["session_id"] in include else "no"
        out.update(extra)
        return out

    def test_lists_sessions_by_counts_and_marks_none_for_import(self):
        _, html, _ = self.get("outside", folder=str(self.folder))
        self.assertIn("S-one", html)
        self.assertIn("S-two", html)
        self.assertNotIn(self.folder.name + "/S-one", html)
        self.assertNotIn("SECRET-PROMPT-TEXT", html)
        self.assertEqual(html.count('<option value="yes">'), 2)
        self.assertNotIn("selected", html)

    def test_preview_counts_the_calls_in_the_window_and_imports_nothing(self):
        idx = [r["session_id"] for r in self.listing()].index("S-one")
        _, html, _ = self.post("outside-preview", self.fields({"S-one"}, **{f"since{idx}": "2026-10-28T10:04:00Z"}))
        self.assertIn("Confirm and import", html)
        self.assertIn("<td class=n>2</td>", html)               # the calls at 10:05 and 10:10
        self.assertEqual(len(self.rows()), self.rows_before)

    def test_confirm_imports_only_the_chosen_session_into_the_flagged_file(self):
        _, html, _ = self.post("outside-save", self.fields({"S-two"}, task="2026-10-28-early-work"))
        self.assertIn("imported 2 call(s)", html)
        got = self.rows(imported=True)
        self.assertEqual({r["session_id"] for _, r in got}, {"S-two"})
        self.assertTrue(all(r["task_id"] == "2026-10-28-early-work" for _, r in got))
        self.assertEqual(self.rows(imported=False), [])

    def test_a_window_with_no_calls_and_a_bad_time_are_refused(self):
        idx = [r["session_id"] for r in self.listing()].index("S-one")
        _, html, _ = self.post("outside-save", self.fields({"S-one"}, **{f"since{idx}": "2027-01-01T00:00:00Z"}))
        self.assertIn("no calls fall inside that window", html)
        _, html, _ = self.post("outside-save", self.fields({"S-one"}, **{f"since{idx}": "not a time"}))
        self.assertIn("S-one", html)
        self.assertEqual(self.rows(), [])

    def test_a_session_already_in_the_ledger_cannot_be_imported_twice(self):
        self.post("outside-save", self.fields({"S-one"}))
        n = len(self.rows())
        _, html, _ = self.get("outside", folder=str(self.folder))
        self.assertIn("already in the ledger", html)
        _, html, _ = self.post("outside-save", self.fields({"S-one"}))
        self.assertIn("already in the ledger", html)
        self.assertEqual(len(self.rows()), n)

    def test_nothing_marked_and_a_bad_task_slug_import_nothing(self):
        _, html, _ = self.post("outside-save", self.fields(set()))
        self.assertIn("nothing was imported", html)
        _, html, _ = self.post("outside-save", self.fields({"S-one"}, task="Bad Task!"))
        self.assertIn("not a valid slug", html)
        self.assertEqual(self.rows(), [])

    def test_a_missing_folder_says_so(self):
        _, html, _ = self.get("outside", folder=str(self.d / "nowhere"))
        self.assertIn("that folder does not exist", html)

    def test_approved_gate_a_folders_are_offered_as_links(self):
        rec = self.root / "docs/collab/gate_a.md"
        rec.parent.mkdir(parents=True)
        rec.write_text(f"## now\n- approved: `{self.folder}` (2 files)\n")
        _, html, _ = self.get("outside")
        self.assertIn("Approved at Gate A", html)
        self.assertIn(str(self.folder), html)


class TakenNames(Served, AdoptRepo):
    """The approval page says which of the project's own files kept their names and what the kit uses instead (and that harvesting is a later, reviewed step)."""
    def setUp(self):
        super().setUp()
        self.put("plan/LOG.md", "| Date | What |\n|---|---|\n| 2026-01-02 | did a thing |\n")
        self.commit("init")
        A.install(A.build(self.t))
        self.assertEqual(A.main(["approvals", "--target", str(self.t)]), 0)
        self.serve(self.t)

    def test_the_page_names_the_untouched_file_and_the_kits_own(self):
        _, html, _ = self.get("approvals")
        self.assertIn("Names already taken", html)
        self.assertIn("<code>plan/LOG.md</code>", html)
        self.assertIn("<code>plan/LOG_kit_1.md</code>", html)
        self.assertIn("step 5b", html)

    def test_no_notice_when_no_name_was_taken(self):
        self.assertNotIn("Names already taken", self.page_for_clean_repo())

    def page_for_clean_repo(self):
        import tempfile
        d = Path(tempfile.mkdtemp()).resolve()
        for args in (("init", "-q"), ("config", "user.name", "T"), ("config", "user.email", "t@x")):
            A.git(d, *args)
        (d / "README.md").write_text("x\n")
        A.git(d, "add", "-A")
        A.git(d, "commit", "-q", "-m", "c")
        A.install(A.build(d))
        A.main(["approvals", "--target", str(d)])
        self.srv.shutdown()
        self.srv.server_close()
        self.serve(d)
        return self.get("approvals")[1]


class HarvestDrafts(Served, GitRepo):
    """An agent's harvest of the project's own LOG is a draft file like the backfill's, reviewed on the same page; rows already accepted are not offered again."""
    def setUp(self):
        super().setUp()
        (self.t / "plan/tasks").mkdir(parents=True)
        (self.t / "plan/LOG.md").write_text(LOG)
        self.file = self.t / "plan/tasks/2026-03-02_harvest_drafts.md"
        self.file.write_text("# Harvest drafts\n\n- [ ] | 2026-01-03 | `data` | loaded the january file | harvested:old/LOG.md#L12 |\n"
                             "- [ ] | 2026-01-04 | `data` | fixed the join | harvested:old/LOG.md#L13 |\n")
        self.serve(self.t)

    def test_the_page_lists_harvest_files_and_accepting_hides_the_row_afterwards(self):
        _, html, _ = self.get("drafts")
        self.assertEqual(html.count('name="inc"'), 2)
        rows = X.parse_drafts(self.file.read_text(), (self.t / "plan/LOG.md").read_text())
        rc, _ = B.accept_rows(self.t, [rows[0]["row"]])
        self.assertEqual(rc, 0)
        left = X.parse_drafts(self.file.read_text(), (self.t / "plan/LOG.md").read_text())
        self.assertEqual([r["row"] for r in left], [rows[1]["row"]])


class ApprovalList(Served, AdoptRepo):
    def setUp(self):
        super().setUp()
        self.put("AGENTS.md", "# Mine\nRules.\n")
        self.put(".githooks/pre-commit", "#!/bin/bash\necho mine\nexit 0\n")
        self.commit("init")
        self.serve(self.t)

    def prepare(self):
        A.install(A.build(self.t))
        self.assertEqual(A.main(["approvals", "--target", str(self.t)]), 0)

    def test_before_install_and_before_the_list_the_page_says_what_to_run(self):
        _, html, _ = self.get("approvals")
        self.assertIn("not installed", html)
        A.install(A.build(self.t))
        _, html, _ = self.get("approvals")
        self.assertIn("adopt.py approvals", html)

    def test_page_shows_each_proposal_as_a_diff_with_nothing_pre_ticked(self):
        self.prepare()
        _, html, _ = self.get("approvals")
        self.assertIn("1.1", html)
        self.assertIn("+&lt;!-- collab:begin", html)
        self.assertIn('value="hooks"', html)
        self.assertNotIn("checked", html)

    def test_preview_and_a_forged_id_change_nothing(self):
        self.prepare()
        before = (self.t / "AGENTS.md").read_text()
        _, html, _ = self.post("approvals-preview", {"item": ["1.1", "hooks"]})
        self.assertIn("Confirm and write", html)
        _, html, _ = self.post("approvals-preview", {"item": "9.9"})
        self.assertIn("unknown item", html)
        _, html, _ = self.post("approvals-apply", {"item": "../../etc/passwd"})
        self.assertIn("unknown item", html)
        _, html, _ = self.post("approvals-apply", {})
        self.assertIn("Nothing was ticked", html)
        self.assertEqual((self.t / "AGENTS.md").read_text(), before)

    def test_confirm_applies_exactly_the_ticked_items_through_the_same_function_as_the_command(self):
        self.prepare()
        _, html, _ = self.post("approvals-apply", {"item": "1.1"})
        self.assertIn("applied 1.1", html)
        self.assertEqual((self.t / "AGENTS.md").read_text().count("<!-- collab:begin"), 1)
        self.assertFalse((self.t / ".gitattributes").exists())
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), "")
        md = (self.t / "docs/collab/adoption_approvals.md").read_text()
        self.assertIn("some items skipped", md)
        self.assertIn("by Test User", md)

    def test_the_hooks_item_sets_the_hooks_path(self):
        self.prepare()
        self.post("approvals-apply", {"item": "hooks"})
        self.assertEqual(A.git(self.t, "config", "core.hooksPath").stdout.strip(), ".githooks")

    def test_a_file_edited_after_the_list_was_made_is_refused(self):
        self.prepare()
        (self.t / "AGENTS.md").write_text("# Mine\nRules, edited after the list.\n")
        _, html, _ = self.post("approvals-apply", {"item": "1.1"})
        self.assertIn("regenerate the list", html)
        self.assertNotIn("collab:begin", (self.t / "AGENTS.md").read_text())

    def test_without_adopt_the_page_says_to_run_from_the_kit_source(self):
        with unittest.mock.patch.object(X, "load_adopt", return_value=None):
            _, html, _ = self.get("approvals")
        self.assertIn("kit source", html)


if __name__ == "__main__":
    unittest.main()
