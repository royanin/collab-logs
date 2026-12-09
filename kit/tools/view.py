#!/usr/bin/env python3
"""Read-only viewer for a project's collaboration records (DESIGN 10.1, Q13). No database, no build step. One small inline script applies the
LOG filters as they change; it is allowed by hash in the CSP and every page works without it.

    python3 tools/view.py [--root DIR] [--port 8765] [--open]     # serve on http://127.0.0.1:<port>/
    python3 tools/view.py [--root DIR] --export OUTDIR            # the same pages as static HTML (unfiltered), for sharing

Pages: overview, LOG (filters apply as you change them), a detail page per LOG row (full text, the commit it was drafted from, the files it touched),
queue, usage (group by task/agent/user/model/effort/date), tasks, one page per task joining its doc, LOG rows, commits carrying `task:<slug>` and usage,
and the document tree. Everything is re-read from the files on
each request, so the page is always current. Only counts are shown; session content is never read.

Safety: binds to 127.0.0.1 only, answers GET and HEAD only, rejects a Host header that is not the local server (DNS rebinding), serves
only the routes below (a document is served only if it is a .md/.txt/.rst file inside the project, not in a dot-folder), escapes all
text, and sends a restrictive Content-Security-Policy. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import csv
import base64
import hashlib
import html
import json
import posixpath
import re
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402
import usage_common as C  # noqa: E402  (attribute_gaps: the report-time view of unassigned calls)

DOC_EXT = (".md", ".txt", ".rst")
MAX_DOC = 2_000_000
LOG_LIMIT = 300
TOKEN_COLS = ("input_uncached", "cache_read", "cache_write", "output")
GROUPS = ("task_id", "agent", "git_user", "model", "effort", "date", "session_id", "src")
GROUP_LABEL = {"task_id": "task", "agent": "agent", "git_user": "user", "model": "model", "effort": "effort", "date": "day", "session_id": "session", "src": "source"}
SLUG_RE = re.compile(r"task:([a-z0-9][a-z0-9._-]*)")
HASH_RE = re.compile(r"inferred:([0-9a-f]{7,40})\b")
# The only script the pages carry: apply the LOG filters as they change (the Filter button stays as the no-JavaScript fallback).
SCRIPT = (
    "document.querySelectorAll('form.f').forEach(function(f){var b=f.querySelector('button');if(b)b.hidden=true;"
    "f.querySelectorAll('select,input[type=date]').forEach(function(e){e.addEventListener('change',function(){f.submit()})});"
    "f.querySelectorAll('input[type=search],input[type=text]').forEach(function(e){var t;"
    "e.addEventListener('input',function(){clearTimeout(t);t=setTimeout(function(){try{sessionStorage.setItem('collabFocus',e.name)}catch(x){}f.submit()},450)});"
    "try{if(sessionStorage.getItem('collabFocus')===e.name){sessionStorage.removeItem('collabFocus');e.focus();var n=e.value.length;e.setSelectionRange(n,n)}}catch(x){}})});"
)
SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()


def esc(s) -> str:
    return html.escape(str(s), quote=True)


# ---------------------------------------------------------------- reading the records
def git(root: Path, *args) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def split_row(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_log(text: str) -> list:
    """Rows of the form `| yyyy-mm-dd | area | what | pointer |`, or with a last `by` cell when the table header has a `By` column. Extra pipes in the middle belong to the text; other lines are ignored."""
    rows, has_by = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if re.match(r"^\|\s*Date\s*\|", line, re.I):
            has_by = bool(re.search(r"\|\s*By\s*\|?\s*$", line.strip(), re.I))
            continue
        if not re.match(r"^\|\s*\d{4}-\d{2}-\d{2}[^|]*\|", line):         # a date, or a range such as 2026-09-08/09
            continue
        c = split_row(line)
        if len(c) < 3:
            continue
        by = c.pop() if has_by and len(c) >= 5 else ""
        pointer = c[-1] if len(c) >= 4 else ""
        what = " | ".join(c[2:-1]) if len(c) >= 4 else c[2]
        rows.append({"n": n, "date": c[0], "area": c[1].strip("`"), "what": what, "pointer": pointer, "by": by,
                     "slugs": SLUG_RE.findall(pointer), "inferred": "inferred" in pointer})
    return rows


def parse_tables(text: str) -> list:
    """Every markdown table as {'head': [...], 'rows': [[...]]}."""
    out, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^[\s|:-]+$", lines[i + 1]) and "-" in lines[i + 1]:
            head = split_row(lines[i])
            rows, j = [], i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                rows.append(split_row(lines[j]))
                j += 1
            out.append({"head": head, "rows": rows})
            i = j
        else:
            i += 1
    return out


def front_matter(text: str) -> tuple:
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if k.strip() and not line.startswith((" ", "#")):
            fm[k.strip()] = re.sub(r"\s+#.*$", "", v).strip()
    return fm, text[m.end():]


def read_csv_rows(path: Path) -> list:
    try:
        with path.open(newline="") as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error):
        return []


def num(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


class Data:
    """Everything the pages need, read fresh from the project files."""

    def __init__(self, root: Path):
        self.root = root
        self.cfg = K.load(root)
        rec = self.cfg["records"]
        self.log_path, self.queue_path = root / rec["log"], root / rec["queue"]
        self.reviews, self.usage_dir = root / rec["tasks"], root / rec["usage"]
        self.log = parse_log(self.log_path.read_text(errors="replace")) if self.log_path.is_file() else []
        self.queue_text = self.queue_path.read_text(errors="replace") if self.queue_path.is_file() else ""
        self.queue_tables = parse_tables(self.queue_text)
        self.usage = []
        for f in sorted(self.usage_dir.glob("*.csv")) if self.usage_dir.is_dir() else []:
            for r in read_csv_rows(f):
                r["_file"] = f.name
                r["src"] = "imported" if f.stem.endswith("_imported") else "live"
                self.usage.append(r)
        self.usage_raw = self.usage                     # the ledger as recorded
        try:
            self.usage = C.attribute_gaps(self.usage_raw)   # what the pages show: calls made before a session's first task or after its last `end` sit under that session's task, marked `inferred`
        except (KeyError, TypeError, ValueError):
            self.usage = self.usage_raw
        self.journal = []
        for f in sorted(self.usage_dir.glob("tasks*.jsonl")) if self.usage_dir.is_dir() else []:
            for line in f.read_text(errors="replace").splitlines():
                try:
                    self.journal.append(json.loads(line))
                except ValueError:
                    pass
        self.task_docs = {}
        for f in sorted(self.reviews.glob("*.md")) if self.reviews.is_dir() else []:
            fm, body = front_matter(f.read_text(errors="replace"))
            slug = fm.get("task") or f.stem
            if slug.startswith(("{{", "_")) or f.stem.startswith("_"):
                continue
            title = next((l.lstrip("# ").strip() for l in body.splitlines() if l.startswith("# ")), f.stem)
            self.task_docs[slug] = {"path": f, "rel": str(f.relative_to(root)), "fm": fm, "title": title}
        self.docs = self.find_docs()
        self.commits_ok = self.check_hashes({h for r in self.log for h in HASH_RE.findall(r["pointer"])})
        self.hook_errors = self.read_hook_errors()
        self.adoption = self.read_adoption()

    # ---- helpers
    def find_docs(self) -> list:
        ign = [re.compile(self._glob(p)) for p in self.cfg["inventory"]["ignore"]]
        tracked = git(self.root, "ls-files").splitlines()
        files = tracked or [str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file() and ".git" not in p.parts]
        out = []
        for rel in sorted(files):
            if rel.lower().endswith(DOC_EXT) and not any(x.startswith(".") for x in rel.split("/")):
                out.append({"rel": rel, "sample": any(rx.match(rel) for rx in ign)})
        return out

    @staticmethod
    def _glob(pattern: str) -> str:
        out, i = "", 0
        while i < len(pattern):
            if pattern.startswith("**/", i):
                out += "(?:.*/)?"
                i += 3
            elif pattern.startswith("**", i):
                out += ".*"
                i += 2
            elif pattern[i] == "*":
                out += "[^/]*"
                i += 1
            else:
                out += re.escape(pattern[i])
                i += 1
        return "^" + out + "$"

    def check_hashes(self, hashes: set) -> set:
        if not hashes:
            return set()
        try:
            r = subprocess.run(["git", "-C", str(self.root), "cat-file", "--batch-check"], input="\n".join(sorted(hashes)) + "\n",
                               capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return set()
        return {h for h, line in zip(sorted(hashes), r.stdout.splitlines()) if line.endswith(" commit") or " commit " in line}

    def commit(self, h: str):
        """Details of one commit, or None. `h` must be a hex id that resolves to a commit in this project."""
        if not re.fullmatch(r"[0-9a-f]{7,40}", h or ""):
            return None
        out = git(self.root, "show", "--no-patch", "--date=short", "--format=%H%x00%an%x00%ad%x00%s%x00%b", h)
        if not out:
            return None
        full, author, date, subject, body = (out.split("\0", 4) + [""] * 5)[:5]
        files = [l.split("\t") for l in git(self.root, "show", "--name-status", "--format=", h).splitlines() if "\t" in l]
        return {"hash": full, "author": author, "date": date, "subject": subject, "body": body.strip(), "files": files}

    def read_hook_errors(self) -> list:
        f = self.root / ".collab" / "hook_errors.log"
        return f.read_text(errors="replace").strip().splitlines() if f.is_file() else []

    def read_adoption(self) -> str:
        f = self.root / "AGENTS.md"
        m = re.search(r"Adoption status: \*\*([\w-]+)\*\*", f.read_text(errors="replace")) if f.is_file() else None
        return m.group(1) if m else ""

    def slugs(self) -> list:
        s = set(self.task_docs) | {e.get("task") for e in self.journal if e.get("event") == "start"}
        s |= {r.get("task_id") for r in self.usage} | {x for r in self.log for x in r["slugs"]}
        return sorted(x for x in s if x and x != "unassigned")

    def usage_for(self, slug: str) -> list:
        return [r for r in self.usage if r.get("task_id") == slug]

    def commits_for(self, slug: str) -> list:
        out = []
        esc = re.sub(r"([.\\^$*+?()\[\]{}|])", r"\\\1", slug)
        for line in git(self.root, "log", "-E", f"--grep=task:{esc}($|[^a-z0-9._-])", "--format=%h\t%ad\t%an\t%s", "--date=short").splitlines():
            p = line.split("\t", 3)
            if len(p) == 4:
                out.append(p)
        return out

    def doc_ok(self, rel: str):
        """The file for a requested doc path, or None. Inside the project, a text doc, no dot-folders, not huge."""
        if not rel or "\0" in rel or rel.startswith("/") or not rel.lower().endswith(DOC_EXT):
            return None
        if any(part.startswith(".") for part in Path(rel).parts):
            return None
        p = (self.root / rel).resolve()
        try:
            p.relative_to(self.root.resolve())
        except ValueError:
            return None
        return p if p.is_file() and p.stat().st_size <= MAX_DOC else None


# ---------------------------------------------------------------- links (live server and static export)
class Links:
    def __init__(self, export: bool, data: Data):
        self.export, self.data = export, data
        self.doc_ids = {d["rel"]: hashlib.sha1(d["rel"].encode()).hexdigest()[:8] for d in data.docs}

    def page(self, name: str, **q) -> str:
        if self.export:
            return f"{name}.html"
        qs = "&".join(f"{k}={quote(str(v))}" for k, v in q.items() if v not in ("", None))
        return f"/{'' if name == 'index' else name}" + (f"?{qs}" if qs else "")

    @staticmethod
    def safe(slug: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]", "_", slug)

    def task(self, slug: str) -> str:
        return f"task-{self.safe(slug)}.html" if self.export else f"/task/{quote(slug)}"

    def row(self, n: int) -> str:
        return f"log-{n}.html" if self.export else f"/log/{n}"

    def commit(self, h: str) -> str:
        return f"commit-{h[:12]}.html" if self.export else f"/commit/{h}"

    def doc(self, rel: str):
        if self.export:
            return f"doc-{self.doc_ids[rel]}.html" if rel in self.doc_ids else None
        return f"/doc?p={quote(rel)}"


# ---------------------------------------------------------------- markdown (small, safe: everything is escaped, no raw HTML)
def inline(s: str, L: Links, base: str = "", docs: bool = True) -> str:
    s = esc(s)

    def code(m):
        t = html.unescape(m.group(1)).strip()
        href = L.doc(t) if docs and t in L.doc_ids else None
        return f'<a href="{esc(href)}"><code>{m.group(1)}</code></a>' if href else f"<code>{m.group(1)}</code>"
    s = re.sub(r"`([^`]+)`", code, s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"<em>\1</em>", s)

    def link(m):
        text, url = m.group(1), html.unescape(m.group(2))
        if not docs:
            return text
        if re.match(r"^https?://", url):
            return f'<a href="{esc(url)}" rel="noopener noreferrer">{text}</a>'
        target = url.split("#")[0]
        if target and not re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
            rel = posixpath.normpath(posixpath.join(posixpath.dirname(base), target))
            href = L.doc(rel) if rel in L.doc_ids else None
            if href:
                return f'<a href="{esc(href)}">{text}</a>'
        return text
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)


def markdown(text: str, L: Links, base: str = "") -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    out, lines, i = [], text.splitlines(), 0
    para: list = []

    def flush():
        if para:
            out.append("<p>" + inline(" ".join(para), L, base) + "</p>")
            para.clear()
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush()
            j, buf = i + 1, []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                buf.append(lines[j])
                j += 1
            out.append("<pre><code>" + esc("\n".join(buf)) + "</code></pre>")
            i = j + 1
        elif re.match(r"^#{1,6}\s", line):
            flush()
            n = len(line) - len(line.lstrip("#"))
            out.append(f"<h{min(n + 1, 6)}>{inline(line[n:].strip(), L, base)}</h{min(n + 1, 6)}>")
            i += 1
        elif line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^[\s|:-]+$", lines[i + 1]) and "-" in lines[i + 1]:
            flush()
            head, j, rows = split_row(line), i + 2, []
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                rows.append(split_row(lines[j]))
                j += 1
            out.append('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{inline(h, L, base)}</th>" for h in head) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c, L, base)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")
            i = j
        elif re.match(r"^\s*([-*]|\d+\.)\s+", line):
            flush()
            tag = "ol" if re.match(r"^\s*\d+\.", line) else "ul"
            items = []
            while i < len(lines) and re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                items.append(re.sub(r"^\s*([-*]|\d+\.)\s+", "", lines[i]))
                i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and not re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                    items[-1] += " " + lines[i].strip()
                    i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x, L, base)}</li>" for x in items) + f"</{tag}>")
        elif line.startswith(">"):
            flush()
            out.append("<blockquote>" + inline(line.lstrip("> "), L, base) + "</blockquote>")
            i += 1
        elif not line.strip():
            flush()
            i += 1
        elif re.match(r"^-{3,}$", line.strip()):
            flush()
            out.append("<hr>")
            i += 1
        else:
            para.append(line.strip())
            i += 1
    flush()
    return "\n".join(out)


# ---------------------------------------------------------------- pages
CSS = """
:root{--bg:#fafaf8;--fg:#1d1d1b;--mut:#6b6b66;--line:#dcdcd5;--card:#fff;--acc:#1f5fbf;--ok:#2a7a3b;--warn:#a05a00;--bad:#b3261e;--code:#f0f0ea}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#171716;--fg:#e8e8e3;--mut:#9a9a92;--line:#34342f;--card:#1f1f1d;--acc:#7aa7f0;--ok:#6cc47f;--warn:#e0a24f;--bad:#f08a82;--code:#26261f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
a{color:var(--acc)}header{border-bottom:1px solid var(--line);background:var(--card)}
nav{max-width:1100px;margin:0 auto;padding:10px 16px;display:flex;flex-wrap:wrap;gap:4px 16px;align-items:center}
nav b{margin-right:8px}nav a{text-decoration:none;color:var(--mut);padding:2px 0}nav a.on{color:var(--fg);border-bottom:2px solid var(--acc)}
main{max-width:1100px;margin:0 auto;padding:16px}h1{font-size:22px;margin:8px 0 12px}h2{font-size:17px;margin:22px 0 8px}h3,h4,h5,h6{font-size:15px;margin:16px 0 6px}
.sub{color:var(--mut);margin:0 0 12px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:8px 0 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}.card .n{font-size:24px;font-weight:600}.card .l{color:var(--mut);font-size:13px}
.scroll{overflow-x:auto;margin:8px 0}table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line)}
th,td{text-align:left;padding:6px 9px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:13px;color:var(--mut);white-space:nowrap}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
code{background:var(--code);padding:1px 4px;border-radius:4px;font-size:13px}td{overflow-wrap:break-word}code{overflow-wrap:anywhere}td:has(code){min-width:7em}pre{background:var(--code);padding:10px;overflow-x:auto;border-radius:6px}pre code{padding:0}
.pill{display:inline-block;font-size:12px;border:1px solid var(--line);border-radius:10px;padding:0 7px;color:var(--mut);white-space:nowrap}
.pill.ok{color:var(--ok);border-color:var(--ok)}.pill.warn{color:var(--warn);border-color:var(--warn)}.pill.bad{color:var(--bad);border-color:var(--bad)}
.note{border-left:3px solid var(--warn);background:var(--card);padding:8px 12px;margin:8px 0}.note.bad{border-color:var(--bad)}.note.ok{border-color:var(--ok)}
form.f{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 12px}form.f input,form.f select,form.f button{font:inherit;padding:4px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg)}
.d{white-space:nowrap}a.row{color:inherit;text-decoration:none}a.row:hover{text-decoration:underline;color:var(--acc)}.clear{align-self:center;font-size:13px}.kv{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:8px 0}.kv dt{color:var(--mut)}.kv dd{margin:0}.mut{color:var(--mut)}.bar{display:inline-block;height:8px;background:var(--acc);border-radius:4px;vertical-align:middle}footer{max-width:1100px;margin:24px auto;padding:0 16px;color:var(--mut);font-size:13px}
blockquote{margin:8px 0;padding-left:12px;border-left:3px solid var(--line);color:var(--mut)}.empty{color:var(--mut);padding:16px 0}
@media (max-width:600px){main{padding:12px}th,td{padding:5px 6px}
.stack thead{display:none}.stack,.stack tbody,.stack tr,.stack td{display:block;width:100%}.stack tr{padding:8px 4px;border-bottom:1px solid var(--line)}
.stack td{border:0;padding:1px 4px}.stack td:nth-child(1),.stack td:nth-child(2){display:inline-block;width:auto;color:var(--mut);font-size:13px}.stack td:nth-child(4){color:var(--mut);font-size:13px}}
"""
NAV = (("index", "Overview"), ("log", "LOG"), ("queue", "Queue"), ("tasks", "Tasks"), ("usage", "Usage"), ("docs", "Docs"))


def layout(title: str, body: str, L: Links, active: str, data: Data) -> str:
    nav = "".join(f'<a href="{esc(L.page(k))}"{" class=on" if k == active else ""}>{v}</a>' for k, v in NAV)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)} - {esc(data.cfg.get('project') or data.root.name)}</title><style>{CSS}</style></head><body>"
            f"<header><nav><b>{esc(data.cfg.get('project') or data.root.name)}</b>{nav}</nav></header><main>{body}</main>"
            + (f"<script>{SCRIPT}</script>" if 'class="f"' in body else "") +
            f"<footer>Read-only view of <code>{esc(data.root.name)}</code>, {'exported' if L.export else 'read'} {stamp}. Counts only; no session content is shown.</footer></body></html>")


def table(head: list, rows: list, num_cols: tuple = (), stack: bool = False) -> str:
    if not rows:
        return '<p class="empty">Nothing to show.</p>'
    th = "".join(f'<th class="n">{h}</th>' if i in num_cols else f"<th>{h}</th>" for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(f'<td class="n">{c}</td>' if i in num_cols else f"<td>{c}</td>" for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="scroll"><table{" class=stack" if stack else ""}><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def fmt(n) -> str:
    return f"{int(n):,}"


def sums(rows: list) -> dict:
    t = {k: sum(num(r.get(k)) for r in rows) for k in ("api_calls",) + TOKEN_COLS + ("reasoning", "active_s")}
    denom = t["input_uncached"] + t["cache_read"] + t["cache_write"]
    t["hit"] = 100 * t["cache_read"] / denom if denom else 0.0
    return t


def task_link(slug: str, L: Links, data: Data) -> str:
    if not slug or slug == "unassigned":
        return esc(slug or "")
    return f'<a href="{esc(L.task(slug))}">{esc(slug)}</a>'


def date_html(r: dict) -> str:
    return f'<span class="d">{esc(r["date"])}</span>'


def cell(text: str, L: Links) -> str:
    return inline(text, L)


def what_html(r: dict, L: Links) -> str:
    """The row's text is the link to its detail page (so no links inside it)."""
    return f'<a class="row" href="{esc(L.row(r["n"]))}">{inline(r["what"], L, docs=False)}</a>'


def pointer_html(row: dict, L: Links, data: Data) -> str:
    out = inline(row["pointer"], L)
    for s in row["slugs"]:
        out = out.replace(esc("task:" + s), "task:" + task_link(s, L, data))
    for h in HASH_RE.findall(row["pointer"]):
        if h in data.commits_ok:
            out = out.replace("inferred:" + h, f'inferred:<a href="{esc(L.commit(h))}"><code>{h}</code></a>')
    if row["inferred"]:
        out += ' <span class="pill warn">inferred</span>'
    return out


def page_index(data: Data, L: Links) -> str:
    b = ["<h1>Overview</h1>"]
    t = sums(data.usage)
    unassigned = sums([r for r in data.usage if r.get("task_id") == "unassigned"])
    share = 100 * unassigned["api_calls"] / t["api_calls"] if t["api_calls"] else 0
    moved = sums([r for r in data.usage if r.get("inferred")])["api_calls"]
    status = status_counts(data)
    cards = [(len(data.log), "LOG rows"), (sum(1 for t in data.queue_tables for r in t["rows"] if r and re.match(r"^[A-Za-z]{1,3}\d+$", r[0].strip("`*"))) or "-", "queue rows"),
             (len(data.slugs()), "tasks seen"), (fmt(t["api_calls"]), "API calls recorded"), (fmt(t["output"]), "output tokens")]
    b.append('<div class="cards">' + "".join(f'<div class="card"><div class="n">{n}</div><div class="l">{l}</div></div>' for n, l in cards) + "</div>")
    notes = []
    if data.adoption and data.adoption != "done":
        notes.append(("warn", f"Adoption status is <b>{esc(data.adoption)}</b>: the kit is installed but adoption is not finished."))
    if data.hook_errors:
        notes.append(("bad", f"{len(data.hook_errors)} hook error(s) recorded in <code>.collab/hook_errors.log</code>; last: <code>{esc(data.hook_errors[-1][:200])}</code>. Run <code>doctor.py</code>."))
    if t["api_calls"] and share >= 20:
        notes.append(("warn", f"{share:.0f}% of recorded API calls are <code>unassigned</code>: they come from sessions in which no task was started. <a href=\"{esc(L.page('usage', by='session_id', only='unassigned'))}\">See the unassigned sessions</a>."))
    if moved:
        notes.append(("ok", f"{moved:,} of {t['api_calls']:,} API calls ({100 * moved / t['api_calls']:.0f}%) were made before a session's first task started or after one ended (reading the LOG, the final commit and message). "
                            "They are shown under the task of the same session and marked <code>inferred</code>; the ledger files themselves are unchanged."))
    inferred = sum(1 for r in data.log if r["inferred"])
    if inferred:
        notes.append(("warn", f"{inferred} of {len(data.log)} LOG rows are <code>inferred</code> (reconstructed, not yet confirmed by a person)."))
    active = active_tasks(data)
    for who, slug in active:
        notes.append(("ok", f"Active task for {esc(who)}: {task_link(slug, L, data)}"))
    if not data.log_path.is_file():
        notes.append(("warn", f"No LOG found at <code>{esc(str(data.log_path.relative_to(data.root)))}</code>."))
    b += [f'<div class="note {k if k != "warn" else ""}">{m}</div>' for k, m in notes] or ['<p class="empty">Nothing needs attention.</p>']
    b.append("<h2>Tasks by status</h2>")
    b.append(table(["status", "tasks"], [[esc(k), v] for k, v in sorted(status.items())], (1,)))
    recent = list(reversed(data.log))[:8]
    b.append(f'<h2>Latest LOG rows</h2>' + table(["date", "area", "what", "pointer"], stack=True, rows= [[date_html(r), f'<span class="d">{esc(r["area"])}</span>', what_html(r, L), pointer_html(r, L, data)] for r in recent]))
    return layout("Overview", "".join(b), L, "index", data)


def status_counts(data: Data) -> dict:
    out: dict = {}
    for slug, d in data.task_docs.items():
        s = d["fm"].get("status", "unknown") or "unknown"
        out[s] = out.get(s, 0) + 1
    return {("(no status line)" if k == "unknown" else k): v for k, v in out.items()}


def active_tasks(data: Data) -> list:
    last: dict = {}
    for e in data.journal:
        last[(e.get("git_user", "?"), e.get("agent", "any"))] = e
    return sorted((f"{u} ({a})", e["task"]) for (u, a), e in last.items() if e.get("event") == "start" and e.get("task"))


def page_log(data: Data, L: Links, q: dict) -> str:
    area, task, text, since, until, order = (q.get(k, "") for k in ("area", "task", "q", "since", "until", "order"))
    rows = data.log
    if area:
        rows = [r for r in rows if r["area"] == area]
    if task:
        rows = [r for r in rows if task in r["slugs"] or task in r["pointer"]]
    if text:
        rows = [r for r in rows if text.lower() in (r["what"] + " " + r["pointer"] + " " + r["area"] + " " + r.get("by", "")).lower()]
    if since:
        rows = [r for r in rows if r["date"][:10] >= since]
    if until:
        rows = [r for r in rows if r["date"][:10] <= until]
    if order != "asc":
        rows = list(reversed(rows))
    total, shown = len(rows), rows if q.get("all") else rows[:LOG_LIMIT]
    areas = sorted({r["area"] for r in data.log})
    opts = '<option value="">all areas</option>' + "".join(f'<option{" selected" if a == area else ""}>{esc(a)}</option>' for a in areas)
    active = any((area, task, text, since, until, order == "asc"))
    form = ("" if L.export else
            f'<form class="f" method="get" action="/log"><select name="area" aria-label="area">{opts}</select>'
            f'<input type="search" name="q" value="{esc(text)}" placeholder="search text" aria-label="search">'
            f'<input type="text" name="task" value="{esc(task)}" placeholder="task slug" aria-label="task">'
            f'<input type="date" name="since" value="{esc(since)}" aria-label="from"><input type="date" name="until" value="{esc(until)}" aria-label="to">'
            f'<select name="order" aria-label="order"><option value="">newest first</option><option value="asc"{" selected" if order == "asc" else ""}>oldest first</option></select>'
            '<button>Filter</button>' + (f'<a class="clear" href="{esc(L.page("log"))}">Clear filters</a>' if active else "") + '</form>')
    body = [f"<h1>LOG</h1><p class=sub>{total} of {len(data.log)} rows" + (f", showing {len(shown)}" if len(shown) < total else "") + ".</p>", form]
    show_by = any(r.get("by") for r in data.log)
    body.append(table(["date", "area", "what happened", "pointer"] + (["by"] if show_by else []), stack=True, rows=
                      [[date_html(r), f'<span class="d">{esc(r["area"])}</span>', what_html(r, L), pointer_html(r, L, data)] + ([esc(r.get("by", ""))] if show_by else []) for r in shown]))
    if len(shown) < total and not L.export:
        body.append(f'<p><a href="{esc(L.page("log", **{**q, "all": "1"}))}">Show all {total} rows</a></p>')
    return layout("LOG", "".join(body), L, "log", data)


def page_row(data: Data, L: Links, n: int) -> str:
    rows = data.log
    idx = next((i for i, r in enumerate(rows) if r["n"] == n), None)
    if idx is None:
        return ""
    r = rows[idx]
    b = [f"<h1>{esc(r['date'])} &middot; {esc(r['area'])}</h1>", f'<p style="font-size:17px">{inline(r["what"], L)}</p>']
    b.append(f'<dl class="kv"><dt>pointer</dt><dd>{pointer_html(r, L, data)}</dd>' + (f'<dt>by</dt><dd>{esc(r["by"])}</dd>' if r.get("by") else "") + f'<dt>LOG line</dt><dd>{r["n"]} of <code>{esc(str(data.log_path.relative_to(data.root)))}</code></dd></dl>')
    for h in HASH_RE.findall(r["pointer"]):
        c = data.commit(h) if h in data.commits_ok else None
        if c:
            b.append(f"<h2>The commit this row was drafted from</h2>" + commit_block(c, L, data))
    same = [x for x in rows if x is not r and x["area"] == r["area"]]
    related = [x for s in r["slugs"] for x in rows if s in x["slugs"] and x is not r]
    if related:
        b.append("<h2>Other rows for the same task</h2>" + table(["date", "what"], [[date_html(x), what_html(x, L)] for x in related]))
    nav = []
    if idx > 0:
        nav.append(f'<a href="{esc(L.row(rows[idx - 1]["n"]))}">&larr; previous row</a>')
    if idx + 1 < len(rows):
        nav.append(f'<a href="{esc(L.row(rows[idx + 1]["n"]))}">next row &rarr;</a>')
    nav.append(f'<a href="{esc(L.page("log"))}">all rows</a>')
    if not L.export and same:
        nav.append(f'<a href="{esc(L.page("log", area=r["area"]))}">{len(same) + 1} rows in area {esc(r["area"])}</a>')
    b.append("<p>" + " &middot; ".join(nav) + "</p>")
    return layout("LOG row", "".join(b), L, "log", data)


def commit_block(c: dict, L: Links, data: Data) -> str:
    files = []
    for f in c["files"]:
        status, path = f[0][:1], f[-1]
        link = L.doc(path) if path in L.doc_ids else None
        label = f'<a href="{esc(link)}"><code>{esc(path)}</code></a>' if link else f"<code>{esc(path)}</code>"
        files.append([esc({"A": "added", "M": "changed", "D": "deleted", "R": "renamed"}.get(status, status)), label])
    return (f'<dl class="kv"><dt>commit</dt><dd><code>{esc(c["hash"][:12])}</code></dd><dt>author</dt><dd>{esc(c["author"])}, {esc(c["date"])}</dd>'
            f'<dt>subject</dt><dd>{esc(c["subject"])}</dd></dl>' + (f"<blockquote>{esc(c['body'])}</blockquote>" if c["body"] else "")
            + f"<h3>Files in this commit ({len(files)})</h3>" + table(["", "file (links to the current version)"], files))


def page_commit(data: Data, L: Links, h: str) -> str:
    c = data.commit(h)
    if not c:
        return ""
    rows = [r for r in data.log if h in HASH_RE.findall(r["pointer"])]
    b = [f"<h1>Commit {esc(c['hash'][:12])}</h1>", commit_block(c, L, data)]
    if rows:
        b.append("<h2>LOG rows drafted from it</h2>" + table(["date", "what"], [[date_html(x), what_html(x, L)] for x in rows]))
    return layout("Commit " + c["hash"][:7], "".join(b), L, "log", data)


def page_queue(data: Data, L: Links, q: dict | None = None) -> str:
    q = q or {}
    body = ["<h1>Queue</h1>"]
    if not data.queue_text:
        body.append('<p class="empty">No queue file found.</p>')
        return layout("Queue", "".join(body), L, "queue", data)
    base = str(data.queue_path.relative_to(data.root))
    tables_only = q.get("view") == "tables"
    if not L.export:
        body.append(f'<p>View: ' + ("<b>tables only</b> &middot; " + f'<a href="{esc(L.page("queue"))}">as written</a>' if tables_only else
                                    f'<a href="{esc(L.page("queue", view="tables"))}">tables only</a> &middot; <b>as written</b>') + "</p>")
    if tables_only:
        n = len(data.queue_tables)
        body.append(f"<p class=sub>The {n} table(s) of <code>{esc(base)}</code>, without the prose around them.</p>")
        for t in data.queue_tables:
            body.append(table([inline(h, L, base) for h in t["head"]], [[inline(c, L, base) for c in r] + [""] * (len(t["head"]) - len(r)) for r in t["rows"]]))
        if not n:
            body.append('<p class="empty">No tables found in the queue file; use the "as written" view.</p>')
    else:
        body.append(f"<p class=sub>From <code>{esc(base)}</code>. Rendered as written; rows are not interpreted beyond the tables.</p>")
        body.append(markdown(data.queue_text, L, base))
    return layout("Queue", "".join(body), L, "queue", data)


def page_usage(data: Data, L: Links, q: dict) -> str:
    by = q.get("by") if q.get("by") in GROUPS else "task_id"
    since, only = q.get("since", ""), q.get("only", "")
    rows = [r for r in data.usage if (not since or r.get("date", "") >= since) and (not only or r.get("task_id") == only)]
    groups: dict = {}
    for r in rows:
        groups.setdefault(r.get(by, "") or "(blank)", []).append(r)
    items = sorted(((k, sums(v), len(v)) for k, v in groups.items()),
                   key=(lambda x: x[0]) if by == "date" else (lambda x: (-x[1]["api_calls"], x[0])))      # a day view reads as a timeline
    mx = max((s["output"] for _, s, _ in items), default=0) or 1
    trows = []
    for k, s, _ in items:
        first = groups[k][0]
        label = (task_link(k, L, data) if by == "task_id" else
                 f'<code>{esc(k[:8])}</code> {esc(first.get("agent", ""))}, {esc(first.get("date", ""))}' if by == "session_id" else esc(k))
        trows.append([label, fmt(s["api_calls"]), fmt(s["input_uncached"]), fmt(s["cache_read"]), fmt(s["cache_write"]), fmt(s["output"]),
                      f'<span class="bar" style="width:{max(2, int(80 * s["output"] / mx))}px" title="output tokens"></span>', f'{s["hit"]:.0f}%'])
    tot = sums(rows)
    switch = " ".join(f'<a href="{esc(L.page("usage", by=g))}">{GROUP_LABEL[g]}</a>' if g != by else f"<b>{GROUP_LABEL[g]}</b>" for g in GROUPS[:6] + GROUPS[7:])
    if L.export:
        switch = ""
    flt = (f'<p class="note">Showing only usage with task <code>{esc(only)}</code>. <a href="{esc(L.page("usage"))}">Show all</a>. '
           + (f"To stop new usage landing here, start a task before the work: <code>python3 {Path(__file__).resolve().parent.name}/task.py start &lt;yyyy-mm-dd-name&gt;</code>."
              if only == "unassigned" else "") + "</p>") if only else ""
    try:
        pv = sum(1 for l in (data.root / ".collab" / "private.jsonl").read_text().splitlines() if l.strip())
    except OSError:
        pv = 0
    b = [flt, f"<h1>Usage</h1><p class=sub>Counts only, from {len({r['_file'] for r in data.usage})} ledger file(s); {len(rows)} session-slices. "
         f"Cache hit = cache read / (uncached + cache read + cache write)."
         + (f" This machine excludes {pv} private marker(s); they are not identified." if pv else "")
         + (f" {sum(1 for r in data.usage if r.get('inferred'))} session-slice(s) recorded as <code>unassigned</code> are counted under the task of the same session (calls before its first task or after one ended; inferred, the ledger files are unchanged)." if any(r.get("inferred") for r in data.usage) else "")
         + (f" Includes {sum(1 for r in data.usage if r['src'] == 'imported')} imported row(s) from sessions launched outside this project (group by source to see them apart)." if any(r["src"] == "imported" for r in data.usage) else "") + "</p>",
         f'<p>Group by: {switch or GROUP_LABEL[by]}</p>']
    b.append(table([GROUP_LABEL[by], "calls", "uncached in", "cache read", "cache write", "output", "output (bar, vs the largest row)", "hit"], trows, (1, 2, 3, 4, 5, 7)))
    b.append(f'<p class=sub>Total: {fmt(tot["api_calls"])} calls, {fmt(tot["output"])} output tokens, {fmt(tot["reasoning"])} reasoning tokens.</p>')
    return layout("Usage", "".join(b), L, "usage", data)


def page_tasks(data: Data, L: Links) -> str:
    recs = []
    for slug in data.slugs():
        d = data.task_docs.get(slug)
        recs.append({"slug": slug, "d": d, "calls": sums(data.usage_for(slug))["api_calls"], "log": sum(1 for r in data.log if slug in r["slugs"]),
                     "status": (d["fm"].get("status") or "") if d else "no doc", "owner": d["fm"].get("owner", "") if d else "",
                     "opened": d["fm"].get("opened", "") if d else "", "title": d["title"] if d else ""})
    recs.sort(key=lambda r: (r["opened"] == "", [-ord(c) for c in r["opened"]], -r["calls"], r["slug"]))
    cols = [("task", lambda r: task_link(r["slug"], L, data), False), ("status", lambda r: pill(r["status"]), False)]
    if any(r["owner"] for r in recs):
        cols.append(("owner", lambda r: esc(r["owner"]), False))
    if any(r["opened"] for r in recs):
        cols.append(("opened", lambda r: f'<span class="d">{esc(r["opened"])}</span>', False))
    cols += [("title", lambda r: inline(r["title"], L), False)]
    if any(r["log"] for r in recs):
        cols.append(("LOG", lambda r: r["log"] or "", True))
    cols.append(("calls", lambda r: fmt(r["calls"]) if r["calls"] else "", True))
    b = [f"<h1>Tasks</h1><p class=sub>{len(recs)} task slugs seen in a task doc, the task journal, the ledger or a LOG pointer.</p>"]
    b.append(table([c[0] for c in cols], [[c[1](r) for c in cols] for r in recs], tuple(i for i, c in enumerate(cols) if c[2])))
    return layout("Tasks", "".join(b), L, "tasks", data)


def pill(st: str) -> str:
    if not st:
        return '<span class="mut">&mdash;</span>'
    cls = {"done": "ok", "in-progress": "warn", "abandoned": "bad"}.get(st, "")
    return f'<span class="pill {cls}">{esc(st)}</span>'


def page_task(data: Data, L: Links, slug: str) -> str:
    d = data.task_docs.get(slug)
    u = data.usage_for(slug)
    s = sums(u)
    b = [f"<h1>{esc(slug)}</h1>"]
    if d:
        fm = d["fm"]
        b.append("<p class=sub>" + " &middot; ".join(f"{esc(k)}: {esc(v)}" for k, v in fm.items() if v) + f" &middot; <code>{esc(d['rel'])}</code></p>")
    else:
        b.append('<div class="note">No task doc found for this slug. It appears in the ledger, the journal or a LOG pointer.</div>')
    b.append('<div class="cards">' + "".join(f'<div class="card"><div class="n">{n}</div><div class="l">{l}</div></div>' for n, l in
                                           [(fmt(s["api_calls"]), "API calls"), (fmt(s["output"]), "output tokens"), (len({r.get("session_id") for r in u}), "sessions"),
                                            (len({r.get("git_user") for r in u}), "people")]) + "</div>")
    rows = [r for r in data.log if slug in r["slugs"]]
    b.append(f"<h2>LOG rows ({len(rows)})</h2>" + table(["date", "area", "what", "pointer"], stack=True, rows= [[date_html(r), f'<span class="d">{esc(r["area"])}</span>', what_html(r, L), pointer_html(r, L, data)] for r in rows]))
    commits = data.commits_for(slug)
    b.append(f"<h2>Commits carrying task:{esc(slug)} ({len(commits)})</h2>" + table(["commit", "date", "author", "subject"], [[f"<code>{esc(c[0])}</code>", esc(c[1]), esc(c[2]), esc(c[3])] for c in commits]))
    by: dict = {}
    for r in u:
        by.setdefault((r.get("agent"), r.get("model"), r.get("effort")), []).append(r)
    b.append("<h2>Usage</h2>" + table(["agent", "model", "effort", "calls", "output", "first", "last"],
             [[esc(k[0]), esc(k[1]), esc(k[2]), fmt(sums(v)["api_calls"]), fmt(sums(v)["output"]), esc(min(r.get("first_ts", "") for r in v)[:16]), esc(max(r.get("through_ts", "") for r in v)[:16])]
              for k, v in sorted(by.items(), key=lambda x: str(x[0]))], (3, 4)))
    ev = [e for e in data.journal if e.get("task") == slug]
    if ev:
        b.append("<h2>Task journal</h2>" + table(["time", "event", "by", "covers", "user"], [[esc(e.get("ts", "")[:16]), esc(e.get("event", "")), esc(e["by_agent"] + ("/" + e["by_model"] if e.get("by_model") not in (None, "", "unknown") and e["by_agent"] not in ("human", "unknown") else "") if e.get("by_agent") else "(not recorded)"), esc(e.get("agent", "")), esc(e.get("git_user", ""))] for e in ev]))
    if d:
        _, body = front_matter(d["path"].read_text(errors="replace"))
        b.append("<h2>Task doc</h2>" + markdown(body, L, d["rel"]))
    return layout(slug, "".join(b), L, "tasks", data)


def doc_groups(data: Data) -> list:
    rules = ("AGENTS.md", "CLAUDE.md", "docs/collab/PROTOCOL.md", "docs/collab/ADOPT.md")
    log_q = {str(data.log_path.relative_to(data.root)), str(data.queue_path.relative_to(data.root))}
    reviews = str(data.reviews.relative_to(data.root)) + "/"
    g: dict = {"Rules (read first)": [], "Records": [], "Task docs": [], "Other documents": [], "Samples (templates, examples, demos)": []}
    for d in data.docs:
        r = d["rel"]
        k = ("Samples (templates, examples, demos)" if d["sample"] else "Rules (read first)" if r in rules else "Records" if r in log_q
             else "Task docs" if r.startswith(reviews) else "Other documents")
        g[k].append(r)
    return [(k, v) for k, v in g.items() if v]


def page_docs(data: Data, L: Links) -> str:
    b = ["<h1>Documents</h1><p class=sub>Tracked text documents, in the order an agent should trust them. Samples are listed but are not this project's records.</p>"]
    for k, items in doc_groups(data):
        b.append(f"<h2>{esc(k)} ({len(items)})</h2><ul>" + "".join(f'<li><a href="{esc(L.doc(r))}">{esc(r)}</a></li>' for r in items) + "</ul>")
    return layout("Documents", "".join(b), L, "docs", data)


def page_doc(data: Data, L: Links, rel: str) -> str:
    p = data.doc_ok(rel)
    text = p.read_text(errors="replace") if p else ""
    fm, body = front_matter(text) if rel.endswith(".md") else ({}, text)
    shown = markdown(body, L, rel) if rel.endswith(".md") else f"<pre><code>{esc(text)}</code></pre>"
    meta = ("<p class=sub>" + " &middot; ".join(f"{esc(k)}: {esc(v)}" for k, v in fm.items() if v) + "</p>") if fm else ""
    return layout(rel, f"<h1>{esc(rel)}</h1>{meta}{shown}", L, "docs", data)


# ---------------------------------------------------------------- serving and export
def route(data: Data, L: Links, path: str, query: dict):
    """(status, html) for a path, or None."""
    if path in ("/", "/index"):
        return 200, page_index(data, L)
    if path == "/log":
        return 200, page_log(data, L, query)
    if path == "/queue":
        return 200, page_queue(data, L, query)
    if path == "/usage":
        return 200, page_usage(data, L, query)
    if path == "/tasks":
        return 200, page_tasks(data, L)
    if path == "/docs":
        return 200, page_docs(data, L)
    if re.fullmatch(r"/log/\d+", path):
        out = page_row(data, L, int(path[5:]))
        return (200, out) if out else (404, None)
    if path.startswith("/commit/"):
        out = page_commit(data, L, path[len("/commit/"):]) if path[len("/commit/"):] in data.commits_ok else ""
        return (200, out) if out else (404, None)
    if path.startswith("/task/"):
        slug = unquote(path[len("/task/"):])
        return (200, page_task(data, L, slug)) if slug in data.slugs() else (404, None)
    if path == "/doc":
        rel = query.get("p", "")
        return (200, page_doc(data, L, rel)) if data.doc_ok(rel) else (404, None)
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "collab-view"
    root: Path = Path(".")
    port: int = 0

    def log_message(self, *a):
        pass

    def _send(self, code: int, body: str, head_only=False, ctype="text/html; charset=utf-8"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src '" + SCRIPT_HASH + "'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _get(self, head_only=False):
        host = (self.headers.get("Host") or "").lower()
        if host not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return self._send(403, "Forbidden: unexpected Host header.", head_only, "text/plain; charset=utf-8")
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            data = Data(self.root)
            res = route(data, Links(False, data), u.path, q)
        except Exception as e:                      # noqa: BLE001  a broken record must show an error page, not a blank one
            return self._send(500, f"<!doctype html><title>Error</title><h1>Could not read the records</h1><pre>{esc(type(e).__name__ + ': ' + str(e))}</pre>", head_only)
        if not res or res[0] != 200:
            return self._send(404, "<!doctype html><title>Not found</title><h1>Not found</h1><p><a href=\"/\">Overview</a></p>", head_only)
        self._send(200, res[1], head_only)

    def do_GET(self):
        self._get()

    def do_HEAD(self):
        self._get(True)

    def _refuse(self):
        self._send(405, "Read-only: only GET and HEAD are served.", False, "text/plain; charset=utf-8")

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse


def make_server(root: Path, port: int = 8765) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    Handler.root, Handler.port = root, srv.server_address[1]
    return srv


def export(root: Path, out: Path) -> list:
    data = Data(root)
    L = Links(True, data)
    out.mkdir(parents=True, exist_ok=True)
    pages = {"index": page_index(data, L), "log": page_log(data, L, {"all": "1"}), "queue": page_queue(data, L), "usage": page_usage(data, L, {}),
             "tasks": page_tasks(data, L), "docs": page_docs(data, L)}
    for r in data.log[:2000]:
        pages[f"log-{r['n']}"] = page_row(data, L, r["n"])
    for h in sorted(data.commits_ok)[:500]:
        pages[f"commit-{h[:12]}"] = page_commit(data, L, h)
    for s in data.slugs():
        pages[f"task-{L.safe(s)}"] = page_task(data, L, s)
    for rel, i in L.doc_ids.items():
        if data.doc_ok(rel):
            pages[f"doc-{i}"] = page_doc(data, L, rel)
    for name, text in pages.items():
        (out / f"{name}.html").write_text(text)
    return sorted(pages)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default="")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open the page in a browser")
    ap.add_argument("--export", default="", help="write static HTML into this folder instead of serving")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve() if a.root else K.find_root()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    if a.export:
        names = export(root, Path(a.export))
        print(f"wrote {len(names)} pages to {a.export} (open index.html)")
        return 0
    try:
        srv = make_server(root, a.port)
    except OSError as e:
        print(f"cannot listen on 127.0.0.1:{a.port}: {e}; try --port 0 for any free port", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Read-only view of {root} at {url}  (Ctrl-C to stop)")
    if a.open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
