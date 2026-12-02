"""Tests for the read-only viewer: parsing real-world LOG shapes, joins, escaping, link resolution in the static export, and the server's
refusals (Host check, methods, path traversal). Run: python3 -m unittest discover -s tests -v"""
import http.client
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import view as V  # noqa: E402

HEAD = "date,agent,git_user,os_user,session_id,task_id,model,effort,api_calls,input_uncached,cache_read,cache_write,output,reasoning,active_s,first_ts,through_ts,branch,version"
LOG = """# Project log
| Date | Area | What happened | Pointer |
|---|---|---|---|
| 2026-01-02 | `data` | first row with `code` and **bold** | task:2026-01-02-alpha |
| 2026-01-03 | infra | <script>alert(1)</script> & more | task:2026-01-03-beta; `plan/review/x.md` |
| 2026-09-08/09 | `qa` | a date range row | L123 |
| 2026-01-04 | docs | pipe | inside the text | inferred:abc1234 |
not a row
"""
QUEUE = """# Open work
## Section
| ID | Item | Status | Next step | Task doc |
|---|---|---|---|---|
| A1 | do it | open | now | `plan/review/2026-01-02-alpha.md` |
| B2 | later | open | soon | |
Free prose after the table.
"""
DOC = """---
task: 2026-01-02-alpha
status: in-progress
owner: Sam
opened: 2026-01-02
---
# Alpha work

## Plan
Read [the log](../LOG.md) and [outside](https://example.com/x?a=1&b=2) and [bad](javascript:alert(1)).
<!-- hidden comment -->
- one
- two

```
<b>not html</b>
```
"""


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


class Proj(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()).resolve()
        for rel, text in {"plan/LOG.md": LOG, "plan/open_work_next.md": QUEUE, "plan/review/2026-01-02-alpha.md": DOC,
                          "plan/review/_TEMPLATE.md": "---\ntask: {{task}}\n---\n# t\n", "README.md": "# Hello\n",
                          "templates/LOG.md": "# sample\n", ".hidden/secret.md": "secret\n",
                          "plan/usage/2026-01_sam.csv": HEAD + "\n"
                          "2026-01-02,claude,Sam,sam,S1,2026-01-02-alpha,claude-x,medium,3,10,300,100,50,5,9,2026-01-02T10:00:00Z,2026-01-02T10:05:00Z,main,1\n"
                          "2026-01-03,codex,Sam,sam,S2,unassigned,gpt-x,high,1,5,100,0,20,2,3,2026-01-03T10:00:00Z,2026-01-03T10:01:00Z,main,1\n",
                          "plan/usage/tasks.jsonl": '{"ts":"2026-01-02T09:59:00Z","event":"start","task":"2026-01-02-alpha","agent":"claude","git_user":"Sam"}\nnot json\n',
                          "AGENTS.md": "# P\n<!-- collab:begin -->\n- Adoption status: **in-progress**. x\n<!-- collab:end -->\n"}.items():
            f = self.t / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        sh(self.t, "git", "init", "-q")
        sh(self.t, "git", "config", "user.name", "Sam")
        sh(self.t, "git", "config", "user.email", "s@x")
        sh(self.t, "git", "add", "-A", "-f")
        sh(self.t, "git", "commit", "-q", "-m", "work task:2026-01-02-alpha")
        self.data = V.Data(self.t)
        self.L = V.Links(False, self.data)


class Parsing(Proj):
    def test_log_rows_including_ranges_pipes_and_noise(self):
        rows = self.data.log
        self.assertEqual([r["date"] for r in rows], ["2026-01-02", "2026-01-03", "2026-09-08/09", "2026-01-04"])
        self.assertEqual(rows[0]["slugs"], ["2026-01-02-alpha"])
        self.assertEqual(rows[3]["what"], "pipe | inside the text")
        self.assertTrue(rows[3]["inferred"])
        self.assertEqual(rows[2]["pointer"], "L123")

    def test_queue_tables_and_prose_survive(self):
        self.assertEqual(len(self.data.queue_tables), 1)
        self.assertEqual(len(self.data.queue_tables[0]["rows"]), 2)
        self.assertIn("Free prose", V.page_queue(self.data, self.L))

    def test_front_matter_and_template_docs_are_skipped(self):
        self.assertEqual(list(self.data.task_docs), ["2026-01-02-alpha"])
        self.assertEqual(self.data.task_docs["2026-01-02-alpha"]["fm"]["status"], "in-progress")
        self.assertEqual(self.data.task_docs["2026-01-02-alpha"]["title"], "Alpha work")

    def test_slugs_come_from_every_source_but_not_unassigned(self):
        self.assertEqual(self.data.slugs(), ["2026-01-02-alpha", "2026-01-03-beta"])

    def test_docs_exclude_dot_folders_and_mark_samples(self):
        rels = {d["rel"]: d["sample"] for d in self.data.docs}
        self.assertNotIn(".hidden/secret.md", rels)
        self.assertTrue(rels["templates/LOG.md"])
        self.assertFalse(rels["README.md"])

    def test_adoption_status_and_usage_totals(self):
        self.assertEqual(self.data.adoption, "in-progress")
        s = V.sums(self.data.usage)
        self.assertEqual((s["api_calls"], s["output"]), (4, 70))
        self.assertAlmostEqual(s["hit"], 100 * 400 / (15 + 400 + 100), places=3)


class Pages(Proj):
    def test_text_is_escaped_everywhere(self):
        page = V.page_log(self.data, self.L, {})
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_log_filters(self):
        self.assertEqual(V.page_log(self.data, self.L, {"area": "qa"}).count("<tr>"), 1 + 1)           # header row + one
        self.assertIn("1 of 4 rows", V.page_log(self.data, self.L, {"task": "2026-01-02-alpha"}))
        self.assertIn("1 of 4 rows", V.page_log(self.data, self.L, {"q": "RANGE"}))
        self.assertIn("2 of 4 rows", V.page_log(self.data, self.L, {"until": "2026-01-03"}))
        self.assertIn("1 of 4 rows", V.page_log(self.data, self.L, {"since": "2026-09-01"}))

    def test_log_cells_render_inline_markdown_and_link_tasks(self):
        page = V.page_log(self.data, self.L, {})
        self.assertIn("<code>code</code>", page)
        self.assertIn("<strong>bold</strong>", page)
        self.assertIn('href="/task/2026-01-02-alpha"', page)
        self.assertIn("inferred</span>", page)

    def test_task_page_joins_doc_log_commits_usage_and_journal(self):
        page = V.page_task(self.data, self.L, "2026-01-02-alpha")
        for needle in ("Alpha work", "LOG rows (1)", "Commits carrying task:2026-01-02-alpha (1)", "claude-x", "Task journal", "<li>one</li>"):
            self.assertIn(needle, page)
        self.assertNotIn("hidden comment", page)
        self.assertNotIn("<b>not html</b>", page)
        self.assertIn("&lt;b&gt;not html&lt;/b&gt;", page)

    def test_markdown_links_only_http_or_known_docs(self):
        page = V.page_task(self.data, self.L, "2026-01-02-alpha")
        self.assertIn('href="https://example.com/x?a=1&amp;b=2"', page)
        self.assertIn('href="/doc?p=plan/LOG.md"', page)
        self.assertNotIn("javascript:", page)

    def test_overview_flags_what_needs_attention(self):
        (self.t / ".collab").mkdir()
        (self.t / ".collab" / "hook_errors.log").write_text("t\tusage-ledger\trc=1 boom\n")
        page = V.page_index(V.Data(self.t), self.L)
        self.assertIn("hook error", page)
        self.assertIn("in-progress", page)
        self.assertIn("inferred", page)

    def test_usage_grouping_and_unknown_group_falls_back(self):
        self.assertIn("claude", V.page_usage(self.data, self.L, {"by": "agent"}))
        self.assertIn(">task<", V.page_usage(self.data, self.L, {"by": "nonsense; drop"}))

    def test_empty_project_renders_every_page(self):
        e = Path(tempfile.mkdtemp())
        d = V.Data(e)
        L = V.Links(False, d)
        for fn in (V.page_index, V.page_queue, V.page_tasks, V.page_docs):
            self.assertIn("<html", fn(d, L))
        self.assertIn("<html", V.page_log(d, L, {}))
        self.assertIn("<html", V.page_usage(d, L, {}))


class Export(Proj):
    def test_every_internal_link_in_the_export_resolves(self):
        out = Path(tempfile.mkdtemp())
        names = V.export(self.t, out)
        self.assertIn("task-2026-01-02-alpha", names)
        bad = []
        for f in out.glob("*.html"):
            for href in re.findall(r'href="([^"]+)"', f.read_text()):
                if href.startswith(("http://", "https://", "#")):
                    continue
                if not (out / href.split("#")[0]).exists():
                    bad.append((f.name, href))
        self.assertEqual(bad, [])

    def test_unsafe_slug_characters_become_safe_file_names(self):
        self.assertEqual(V.Links.safe("a/b c"), "a_b_c")


class Server(Proj):
    def setUp(self):
        super().setUp()
        self.srv = V.make_server(self.t, 0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest(method, path, skip_host=True)
        c.putheader("Host", host or f"127.0.0.1:{self.port}")
        c.endheaders()
        r = c.getresponse()
        body = r.read().decode()
        h = dict(r.getheaders())
        c.close()
        return r.status, body, h

    def test_pages_and_security_headers(self):
        for path in ("/", "/log", "/queue", "/usage", "/tasks", "/docs", "/task/2026-01-02-alpha", "/doc?p=README.md"):
            st, body, h = self.req("GET", path)
            self.assertEqual(st, 200, path)
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.req("HEAD", "/")[1], "")

    def test_only_the_local_host_header_is_accepted(self):
        self.assertEqual(self.req("GET", "/", host="evil.example")[0], 403)
        self.assertEqual(self.req("GET", "/", host=f"localhost:{self.port}")[0], 200)

    def test_read_only_methods(self):
        for m in ("POST", "PUT", "DELETE"):
            self.assertEqual(self.req(m, "/log")[0], 405)

    def test_documents_are_confined_to_the_project(self):
        for p in ("/doc?p=../../../etc/passwd", "/doc?p=/etc/passwd", "/doc?p=.hidden/secret.md", "/doc?p=.git/config",
                  "/doc?p=plan/usage/2026-01_sam.csv", "/doc?p=nope.md", "/doc?p=%00", "/task/unknown", "/nowhere"):
            self.assertEqual(self.req("GET", p)[0], 404, p)

    def test_a_broken_config_shows_an_error_page_not_a_blank_one(self):
        (self.t / "collab.toml").write_text("[records\nlog = 1")
        st, body, _ = self.req("GET", "/")
        self.assertEqual(st, 500)
        self.assertIn("Could not read the records", body)


if __name__ == "__main__":
    unittest.main()
