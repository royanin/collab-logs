#!/usr/bin/env python3
"""Consent pages: the places where a person says yes or no before the kit writes anything (DESIGN 10.1, Q13 phase 2).

    python3 tools/consent.py [--root DIR] [--port 0] [--open]     # prints http://127.0.0.1:<port>/?t=<token>

Pages: the approval list (each touch-point change as a diff), Gate A (folders the backfill may read), Gate B (each drafted LOG row, and each outside
session to import as usage counts). Every page ends in a plain preview of what will be written, and nothing is written until the person presses the
confirm button on that preview. Each action calls the same function the command line uses, and each also works from the command line.

This is a separate program from the read-only viewer (view.py), so that the viewer can stay GET-only. Safety: binds to 127.0.0.1 only; a per-launch
token is required on every request (the URL printed at start carries it); the Host header must be the local server (DNS rebinding); a POST must carry
an Origin header that is the local server and the token in its body (cross-site requests); POST only to /act/..., body limited in size; every
value is re-validated on the server at confirm time, nothing in a preview is trusted; all text is escaped; no JavaScript is served. Python 3.9+,
standard library only. The approval list needs adopt.py, which lives in the kit source, not in an installed project."""
from __future__ import annotations

import argparse
import contextlib
import hmac
import io
import os
import re
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402
import lint_log  # noqa: E402
import secrets_scan  # noqa: E402
import view as V  # noqa: E402  (styles and escaping only)

esc = V.esc
MAX_BODY = 1_000_000
MAX_FILES = 20000
EXTRA_CSS = """
form.c label{display:block;margin:6px 0}form.c input[type=text],form.c textarea,form.c select{font:inherit;padding:4px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);max-width:100%}
form.c textarea{width:100%;min-height:4.5em}form.c input.wide{width:100%}button{font:inherit;padding:6px 14px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
button.go{border-color:var(--acc);color:var(--acc);font-weight:600}.item{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:10px 0}
.item pre{max-height:360px;overflow:auto}.actions{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
"""
NAV = (("", "Start"), ("approvals", "Approval list"), ("gate-a", "Gate A: folders"), ("drafts", "Gate B: LOG rows"), ("outside", "Gate B: outside sessions"))


def now_utc() -> str:
    return K.now().strftime("%Y-%m-%dT%H:%MZ")


def load_adopt():
    """adopt.py ships with the kit source, not with an installed project; None when it is not next to this file."""
    try:
        import adopt
        return adopt
    except ImportError:
        return None


def who(root: Path) -> str:
    import subprocess
    r = subprocess.run(["git", "-C", str(root), "config", "user.name"], capture_output=True, text=True)
    return r.stdout.strip() or os.environ.get("USER", "unknown")


# ---------------------------------------------------------------- page scaffolding
class Ctx:
    def __init__(self, root: Path, token: str):
        self.root, self.token = root, token
        self.cfg = K.load(root)

    def url(self, page: str = "", **q) -> str:
        qs = "&".join(f"{k}={quote(str(v))}" for k, v in {"t": self.token, **q}.items())
        return f"/{page}?{qs}"

    def form(self, action: str, inner: str, extra_class: str = "") -> str:
        return (f'<form class="c {extra_class}" method="post" action="/act/{esc(action)}"><input type="hidden" name="t" value="{esc(self.token)}">'
                f"{inner}</form>")

    def hidden(self, name: str, values) -> str:
        return "".join(f'<input type="hidden" name="{esc(name)}" value="{esc(v)}">' for v in values)


def page(c: Ctx, title: str, body: str, active: str = "") -> str:
    nav = "".join(f'<a href="{esc(c.url(k))}"{" class=on" if k == active else ""}>{esc(v)}</a>' for k, v in NAV)
    name = c.cfg.get("project") or c.root.name
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)} - consent - {esc(name)}</title><style>{V.CSS}{EXTRA_CSS}</style></head><body>"
            f"<header><nav><b>{esc(name)}</b>{nav}</nav></header><main>{body}</main>"
            f"<footer>Consent mode for <code>{esc(c.root.name)}</code>. Nothing is written until you press a confirm button. Counts only for usage; no session content is shown.</footer></body></html>")


def result(c: Ctx, title: str, rc: int, lines: list, back: str = "") -> str:
    cls = "ok" if rc == 0 else "bad"
    body = f'<h1>{esc(title)}</h1><div class="note {cls}"><pre>{esc(chr(10).join(lines))}</pre></div><p><a href="{esc(c.url(back))}">Back</a></p>'
    return page(c, title, body, back)


# ---------------------------------------------------------------- Start
def page_start(c: Ctx) -> str:
    A = load_adopt()
    gate_a = c.root / "docs" / "collab" / "gate_a.md"
    drafts = draft_files(c)
    rows = [("Approval list", "approvals", "Each change to a file you own, as a diff; you pick which to apply." + ("" if A else " (needs adopt.py: run this page from the kit source)")),
            ("Gate A: folders", "gate-a", "Which folders and files the backfill may read." + (" Answered before: see docs/collab/gate_a.md." if gate_a.exists() else " Not answered yet.")),
            ("Gate B: LOG rows", "drafts", f"{len(drafts)} draft file(s): include, edit or drop each drafted LOG row."),
            ("Gate B: outside sessions", "outside", "Choose which sessions from another folder to import as usage counts.")]
    items = "".join(f'<div class="item"><a href="{esc(c.url(k))}"><b>{esc(n)}</b></a><div class="sub">{esc(d)}</div></div>' for n, k, d in rows)
    return page(c, "Consent", "<h1>Consent</h1><p class=\"sub\">Each page shows exactly what would be written and asks you to confirm. "
                "You can do every one of these from the command line instead.</p>" + items)


# ---------------------------------------------------------------- approval list (adopt.py)
def adopt_plan(c: Ctx):
    """(adopt module, plan, error text). The plan is rebuilt on every request, as `apply` does."""
    A = load_adopt()
    if A is None:
        return None, None, "adopt.py is not available here. Run this page from the kit source (python3 <kit>/tools/consent.py --root <project>)."
    if not (c.root / "docs" / "collab" / "MANIFEST").exists():
        return A, None, "The kit is not installed here yet (no docs/collab/MANIFEST). Run adopt.py install first."
    if not (c.root / "docs" / "collab" / "adoption_approvals.md").exists():
        return A, None, "There is no approval list yet. Run adopt.py approvals first; it writes docs/collab/adoption_approvals.md."
    kitdir, project, status = A.installed_state(c.root)
    return A, A.build(c.root, kitdir, project, status), ""


HOOKS_TEXT = "Set git config core.hooksPath to .githooks (usage recording and the LOG check at commit; warn-only until log.enforce is true)."


def approval_ids(plan) -> dict:
    return {f"1.{i + 1}": pr for i, pr in enumerate(plan.proposals)}


def page_approvals(c: Ctx) -> str:
    A, plan, err = adopt_plan(c)
    if err:
        return page(c, "Approval list", f'<h1>Approval list</h1><div class="note">{esc(err)}</div>', "approvals")
    state = (c.root / "docs" / "collab" / "adoption_approvals.md").read_text()
    banner = ""
    if "STATUS: APPROVED" in state:
        banner = '<div class="note ok">An answer is already recorded in the approval list. You can apply more items; each answer is appended.</div>'
    names = ""
    if plan.legacy:
        lines = "".join(f"<li>Your <b>{esc(k)}</b> <code>{esc(v)}</code> is not touched and not read by the kit. The kit uses <code>{esc(plan.records[k])}</code> instead.</li>"
                        for k, v in plan.legacy.items())
        names = (f'<div class="note"><b>Names already taken.</b><ul>{lines}</ul>To choose another name, run <code>adopt.py install --name log=PATH</code> '
                 f'(or queue=, tasks=) before the install; to keep the standard name, move your file first. Afterwards an agent can harvest your file into the '
                 f'kit\'s: it drafts rows, and you review them on the Gate B page (docs/collab/ADOPT.md, step 5b).</div>')
    items = []
    for i, pr in approval_ids(plan).items():
        diff = A.diff_text(pr["path"], pr["old"], pr["new"]) or "(no change)"
        items.append(f'<div class="item"><label><input type="checkbox" name="item" value="{esc(i)}"> <b>{esc(i)} <code>{esc(pr["path"])}</code></b></label>'
                     f'<div class="sub">{esc(pr["why"])}</div><pre>{esc(diff)}</pre></div>')
    if not plan.proposals:
        items.append('<p class="empty">No touch-point changes are proposed.</p>')
    items.append(f'<div class="item"><label><input type="checkbox" name="item" value="hooks"> <b>hooks</b></label><div class="sub">{esc(HOOKS_TEXT)}</div></div>')
    body = ("<h1>Approval list</h1><p class=\"sub\">Nothing is pre-selected. Tick the changes you accept; the next screen shows what will be written.</p>" + banner + names +
            c.form("approvals-preview", "".join(items) + '<div class="actions"><button class="go">Preview what will be written</button></div>'))
    return page(c, "Approval list", body, "approvals")


def chosen_items(form: dict, plan) -> tuple:
    ids = approval_ids(plan)
    items = sorted(set(form.get("item", [])))
    bad = [i for i in items if i not in ids and i != "hooks"]
    return items, bad, ids


def act_approvals_preview(c: Ctx, form: dict) -> str:
    A, plan, err = adopt_plan(c)
    if err:
        return result(c, "Approval list", 1, [err], "approvals")
    items, bad, ids = chosen_items(form, plan)
    if bad:
        return result(c, "Approval list", 1, [f"unknown item(s): {', '.join(bad)}"], "approvals")
    if not items:
        return result(c, "Approval list", 1, ["Nothing was ticked, so nothing will be written."], "approvals")
    out = ["<h1>Confirm</h1><p>These files will be written exactly as shown on the previous screen:</p><ul>"]
    for i in items:
        out.append(f"<li><b>{esc(i)}</b> " + (f"<code>{esc(ids[i]['path'])}</code>: {esc(ids[i]['why'])}" if i in ids else esc(HOOKS_TEXT)) + "</li>")
    out.append("</ul><p class=\"sub\">If a file changed since the list was made, the write is refused and you regenerate the list.</p>")
    out.append(c.form("approvals-apply", c.hidden("item", items) + '<div class="actions"><button class="go">Confirm and write</button>'
                      f'<a href="{esc(c.url("approvals"))}">Back</a></div>'))
    return page(c, "Confirm", "".join(out), "approvals")


def act_approvals_apply(c: Ctx, form: dict) -> str:
    A, plan, err = adopt_plan(c)
    if err:
        return result(c, "Approval list", 1, [err], "approvals")
    items, bad, _ = chosen_items(form, plan)
    if bad or not items:
        return result(c, "Approval list", 1, [f"unknown item(s): {', '.join(bad)}" if bad else "Nothing was ticked, so nothing was written."], "approvals")
    rc, msgs, _ = A.apply_approved(c.root, plan, ",".join(items), who(c.root), now_utc())
    return result(c, "Approval list", rc, msgs, "approvals")


# ---------------------------------------------------------------- Gate A: folders the backfill may read
def source_info(c: Ctx, raw: str) -> dict:
    """Resolve one path the person typed or ticked. Credential-like files are never counted or read."""
    raw = raw.strip()
    if not raw:
        return {"raw": raw, "error": "empty"}
    p = Path(os.path.expanduser(raw))
    p = (p if p.is_absolute() else c.root / p)
    if not p.exists():
        return {"raw": raw, "error": "does not exist"}
    p = p.resolve()
    if secrets_scan.credential_path(str(p)):
        return {"raw": raw, "error": "looks like a credentials file: never read"}
    files = skipped = size = 0
    if p.is_file():
        files, size = 1, p.stat().st_size
    else:
        for dirpath, dirs, names in os.walk(p):
            dirs[:] = [d for d in dirs if d != ".git"]
            for n in names:
                if secrets_scan.credential_path(n):
                    skipped += 1
                    continue
                files += 1
                if files > MAX_FILES:
                    return {"raw": raw, "path": str(p), "error": f"more than {MAX_FILES} files: approve a narrower folder"}
                try:
                    size += (Path(dirpath) / n).stat().st_size
                except OSError:
                    pass
    return {"raw": raw, "path": str(p), "files": files, "skipped": skipped, "bytes": size, "tokens": size // 4}


def lines_of(text: str) -> list:
    return [l.strip() for l in text.replace("\r", "").split("\n") if l.strip()]


def gate_a_candidates(c: Ctx) -> list:
    A = load_adopt()
    return A.context_candidates(c.root) if A else []


def page_gate_a(c: Ctx) -> str:
    cands = gate_a_candidates(c)
    boxes = "".join(f'<label><input type="checkbox" name="src" value="{esc(p)}"> <code>{esc(p)}</code> <span class="sub">{esc(why)}</span></label>' for p, why in cands)
    if not cands:
        boxes = '<p class="empty">No candidates detected (or adopt.py is not available here). Type paths below.</p>'
    inner = (f"<h2>Detected candidates</h2>{boxes}<h2>Other folders or files</h2><p class=\"sub\">One path per line; a relative path is inside the project.</p>"
             '<textarea name="other" aria-label="other paths"></textarea><h2>Never read these</h2><textarea name="exclude" aria-label="exclusions"></textarea>'
             '<div class="actions"><button class="go">Preview</button></div>')
    body = ('<h1>Gate A: folders the backfill may read</h1><div class="note"><b>The content of anything you approve is sent to the model provider.</b> '
            "Approve the narrowest folder. Nothing is pre-selected. Credential-like files (<code>.env</code>, keys, <code>credentials*</code>) are never read, even inside an approved folder.</div>"
            + c.form("gate-a-preview", inner))
    return page(c, "Gate A", body, "gate-a")


def gate_a_selection(c: Ctx, form: dict) -> tuple:
    raws = list(dict.fromkeys(form.get("src", []) + lines_of((form.get("other") or [""])[0])))
    excl = list(dict.fromkeys(lines_of((form.get("exclude") or [""])[0])))
    return [source_info(c, r) for r in raws], excl


def act_gate_a_preview(c: Ctx, form: dict) -> str:
    infos, excl = gate_a_selection(c, form)
    if not infos:
        return result(c, "Gate A", 1, ["No folder or file was chosen, so nothing will be recorded."], "gate-a")
    rows = []
    for i in infos:
        if "error" in i and "path" not in i:
            rows.append(f"<tr><td><code>{esc(i['raw'])}</code></td><td colspan=3><span class=\"pill bad\">{esc(i['error'])}</span></td></tr>")
        elif "error" in i:
            rows.append(f"<tr><td><code>{esc(i['path'])}</code></td><td colspan=3><span class=\"pill bad\">{esc(i['error'])}</span></td></tr>")
        else:
            rows.append(f"<tr><td><code>{esc(i['path'])}</code></td><td class=n>{i['files']:,}</td><td class=n>{i['bytes']:,}</td><td class=n>about {i['tokens']:,}</td></tr>")
    ok = [i for i in infos if "error" not in i]
    body = ('<h1>Confirm Gate A</h1><div class="scroll"><table><thead><tr><th>Path</th><th class=n>Files</th><th class=n>Bytes</th><th class=n>Tokens (bytes / 4)</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>")
    if excl:
        body += "<p>Never read: " + ", ".join(f"<code>{esc(e)}</code>" for e in excl) + "</p>"
    if not ok:
        body += f'<div class="note bad">Nothing valid to record.</div><p><a href="{esc(c.url("gate-a"))}">Back</a></p>'
        return page(c, "Gate A", body, "gate-a")
    body += (f'<div class="note"><b>Recording this approves {len(ok)} source(s).</b> Their content is sent to the model provider when the backfill reads them. '
             f'It is written to <code>docs/collab/gate_a.md</code> (appended, with your name and the time).</div>'
             + c.form("gate-a-save", c.hidden("src", [i["raw"] for i in ok]) + c.hidden("exclude", excl) +
                      f'<div class="actions"><button class="go">Confirm and record</button><a href="{esc(c.url("gate-a"))}">Back</a></div>'))
    return page(c, "Gate A", body, "gate-a")


def act_gate_a_save(c: Ctx, form: dict) -> str:
    raws = list(dict.fromkeys(form.get("src", [])))
    excl = list(dict.fromkeys(l for e in form.get("exclude", []) for l in lines_of(e)))
    infos = [source_info(c, r) for r in raws]
    ok = [i for i in infos if "error" not in i]
    if not ok:
        return result(c, "Gate A", 1, ["Nothing valid to record; nothing was written."] + [f"{i['raw']}: {i['error']}" for i in infos if "error" in i], "gate-a")
    dest = c.root / "docs" / "collab" / "gate_a.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = dest.read_text() if dest.exists() else "# Gate A: sources the backfill may read\n\nThe person approved these; nothing else is read. Content of approved sources goes to the model provider.\n"
    entry = [f"\n## {now_utc()} by {who(c.root)}"] + [f"- approved: `{i['path']}` ({i['files']} files, about {i['tokens']:,} tokens; {i['skipped']} credential-like file(s) never read)" for i in ok]
    entry += [f"- never read: `{e}`" for e in excl]
    dest.write_text(text + "\n".join(entry) + "\n")
    return result(c, "Gate A", 0, [f"recorded {len(ok)} source(s) in docs/collab/gate_a.md"] + [f"skipped {i['raw']}: {i['error']}" for i in infos if "error" in i], "gate-a")


def approved_folders(c: Ctx) -> list:
    f = c.root / "docs" / "collab" / "gate_a.md"
    return list(dict.fromkeys(re.findall(r"^- approved: `([^`]+)`", f.read_text(), re.M))) if f.exists() else []


# ---------------------------------------------------------------- Gate B: drafted LOG rows
ROW_RE = re.compile(r"^- \[[ xX]\] (\|.*\|)\s*(?:\[trimmed\])?\s*$")


def draft_files(c: Ctx) -> list:
    d = c.root / c.cfg["records"]["tasks"]
    return sorted(list(d.glob("*_backfill_drafts.md")) + list(d.glob("*_harvest_drafts.md"))) if d.is_dir() else []      # from git history, or an agent's harvest of the project's own LOG


def parse_drafts(text: str, in_log: str) -> list:
    """[{n, row, trimmed, hashes}] for the draft rows whose commits are not in the LOG yet."""
    out, cur = [], None
    for line in text.splitlines():
        m = ROW_RE.match(line)
        if m:
            cur = {"n": len(out), "row": m.group(1), "trimmed": "[trimmed]" in line, "hashes": []}
            out.append(cur)
        elif cur is not None and (h := re.match(r"^\s*<!-- ([0-9a-f]{7,40}) ", line)):
            cur["hashes"].append(h.group(1))
    def logged(d):
        pointer = d["row"].strip("|").split("|")[-1].strip()
        return (bool(d["hashes"]) and any(h in in_log for h in d["hashes"])) or (("#origin" in pointer or pointer.startswith("harvested:")) and pointer in in_log)       # these rows have no commit comment
    return [d for d in out if not logged(d)]


def log_text(c: Ctx) -> str:
    f = c.root / c.cfg["records"]["log"]
    return f.read_text() if f.is_file() else ""


def draft_path(c: Ctx, name: str):
    files = {f.name: f for f in draft_files(c)}
    return files.get(name) or (next(iter(files.values())) if files and not name else None)


def page_drafts(c: Ctx, name: str = "") -> str:
    files = draft_files(c)
    if not files:
        return page(c, "Gate B", '<h1>Gate B: drafted LOG rows</h1><div class="note">No draft file yet. Run <code>python3 tools/backfill.py draft</code>; it writes one into the task folder.</div>', "drafts")
    f = draft_path(c, name) or files[-1]
    rows = parse_drafts(f.read_text(), log_text(c))
    pick = " ".join(f'<a href="{esc(c.url("drafts", f=x.name))}">{esc(x.name)}</a>' if x != f else f"<b>{esc(x.name)}</b>" for x in files)
    if not rows:
        return page(c, "Gate B", f'<h1>Gate B: drafted LOG rows</h1><p class="sub">{pick}</p><div class="note ok">Every draft row from this file is already in the LOG.</div>', "drafts")
    items = []
    for d in rows:
        flag = ' <span class="pill warn">trimmed: rewrite it</span>' if d["trimmed"] else ""
        items.append(f'<div class="item"><label><input type="checkbox" name="inc" value="{d["n"]}"> include{flag}</label>'
                     f'<input type="text" class="wide" name="row{d["n"]}" value="{esc(d["row"])}" aria-label="row {d["n"]}">'
                     f'<div class="sub">{("from commit " + esc(", ".join(h[:9] for h in d["hashes"]))) if d["hashes"] else "a note about the history before this repo (no commit)"}</div></div>')
    inner = c.hidden("f", [f.name]) + "".join(items) + '<div class="actions"><button class="go">Preview what will be written</button></div>'
    body = (f'<h1>Gate B: drafted LOG rows</h1><p class="sub">{pick}</p><div class="note">These rows were inferred from git history, not recorded at the time. '
            "Nothing is pre-selected. Edit a row freely (one line, same four cells); rows you leave unticked are dropped.</div>" + c.form("drafts-preview", inner))
    return page(c, "Gate B", body, "drafts")


def chosen_rows(c: Ctx, form: dict) -> tuple:
    """(rows, problems). The draft file is re-read, so only rows that exist in it can be chosen, but their text may be edited."""
    f = draft_path(c, (form.get("f") or [""])[0])
    if f is None:
        return [], ["that draft file does not exist"]
    valid = {d["n"] for d in parse_drafts(f.read_text(), log_text(c))}
    rows, probs = [], []
    for n in form.get("inc", []):
        if not n.isdigit() or int(n) not in valid:
            probs.append(f"row {n} is not an open draft row")
            continue
        text = " ".join((form.get(f"row{n}") or [""])[0].replace("\r", " ").replace("\n", " ").split())
        if not (text.startswith("|") and text.endswith("|") and len(lint_log.cells(text)) == 4):
            probs.append(f"row {n}: a LOG row is four cells between pipes")
            continue
        rows.append(text)
    return rows, probs


def act_drafts_preview(c: Ctx, form: dict) -> str:
    import backfill
    rows, probs = chosen_rows(c, form)
    if not rows and not probs:
        return result(c, "Gate B", 1, ["No row was ticked, so nothing will be written."], "drafts")
    rc, msg = backfill.accept_rows(c.root, rows, dry=True) if rows else (1, "")
    body = "<h1>Confirm Gate B rows</h1>"
    if probs or rc:
        body += '<div class="note bad"><pre>' + esc("\n".join(probs + ([msg] if msg else []))) + "</pre></div>"
    shown = "".join(f"<tr><td><code>{esc(r)}</code></td></tr>" for r in rows)
    body += f'<div class="scroll"><table><thead><tr><th>Rows to add (put in date order among the existing rows)</th></tr></thead><tbody>{shown}</tbody></table></div>'
    if rc == 0 and not probs:
        inner = c.hidden("f", form.get("f", [])) + c.hidden("inc", form.get("inc", [])) + "".join(c.hidden(f"row{n}", form.get(f"row{n}", [])) for n in form.get("inc", []))
        body += c.form("drafts-save", inner + f'<div class="actions"><button class="go">Confirm and add to the LOG</button><a href="{esc(c.url("drafts"))}">Back</a></div>')
    else:
        body += f'<p><a href="{esc(c.url("drafts"))}">Back to edit</a></p>'
    return page(c, "Gate B", body, "drafts")


def act_drafts_save(c: Ctx, form: dict) -> str:
    import backfill
    rows, probs = chosen_rows(c, form)
    if probs or not rows:
        return result(c, "Gate B", 1, probs or ["No row was ticked, so nothing was written."], "drafts")
    rc, msg = backfill.accept_rows(c.root, rows)
    return result(c, "Gate B", rc, [msg], "drafts")


# ---------------------------------------------------------------- Gate B: outside sessions imported as usage counts
def load_sessions(folder: str) -> tuple:
    """(rows, error). Counts only: nothing but names, ids, times and numbers is read from a transcript."""
    p = Path(os.path.expanduser(folder.strip()))
    if not folder.strip() or not p.is_dir():
        return [], "that folder does not exist"
    import usage_ledger as L
    rows = [r for r in L.outside_sessions(p) if "error" not in r]
    live = {r["session_id"] for f in L.ledger_files() for r in L.read_rows(f)}
    for r in rows:
        r["live"] = r["session_id"] in live
    return rows, ""


def page_outside(c: Ctx, folder: str = "") -> str:
    known = approved_folders(c)
    hint = ("<p class=\"sub\">Approved at Gate A: " + ", ".join(f'<a href="{esc(c.url("outside", folder=k))}"><code>{esc(k)}</code></a>' for k in known) + "</p>") if known else ""
    ask = (f'<form class="c" method="get" action="/outside"><input type="hidden" name="t" value="{esc(c.token)}">'
           f'<label>Folder with transcripts <input type="text" class="wide" name="folder" value="{esc(folder)}"></label><button>List sessions</button></form>')
    body = '<h1>Gate B: outside sessions</h1><div class="note">Only counts are read (times, models, token numbers). They are imported into a separate, flagged file and never mixed with live usage.</div>' + hint + ask
    if folder:
        rows, err = load_sessions(folder)
        if err or not rows:
            body += f'<div class="note">{esc(err or "No transcripts found there.")}</div>'
        else:
            trs = []
            for i, r in enumerate(rows):
                ctrl = ('<span class="pill">already in the ledger</span>' if r["live"] else
                        f'<select name="act{i}" aria-label="include or exclude"><option value="no">exclude</option><option value="yes">include</option></select> '
                        f'<input type="text" name="since{i}" size=14 placeholder="from" aria-label="from"> <input type="text" name="until{i}" size=14 placeholder="to" aria-label="to">')
                trs.append(f"<tr><td>{esc(r['agent'])} <code>{esc(r['session_id'][:12])}</code></td><td class=d>{esc(r['first'][:16])} to {esc(r['last'][:16])}</td>"
                           f"<td class=n>{r['calls']:,}</td><td>{esc(', '.join(r['models'])[:40])}</td><td><code>{esc(r['cwd'])}</code></td><td>{ctrl}</td></tr>")
            table = ('<div class="scroll"><table><thead><tr><th>Session</th><th>Time</th><th class=n>Calls</th><th>Models</th><th>Launch folder</th><th>Choose (optional time window)</th></tr></thead><tbody>'
                     + "".join(trs) + "</tbody></table></div>")
            body += c.form("outside-preview", c.hidden("folder", [folder]) + table +
                           f'<label>Task to attribute the imported usage to <input type="text" name="task" value="unassigned"></label>'
                           '<div class="actions"><button class="go">Preview</button></div>')
    return page(c, "Gate B", body, "outside")


def outside_choices(form: dict, rows: list) -> tuple:
    """([(row, since, until)], problems) for the sessions marked include."""
    chosen, probs = [], []
    import usage_ledger as L
    for i, r in enumerate(rows):
        if (form.get(f"act{i}") or ["no"])[0] != "yes":
            continue
        if r["live"]:
            probs.append(f"{r['session_id'][:12]}: already in the ledger")
            continue
        since, until = (form.get(f"since{i}") or [""])[0].strip(), (form.get(f"until{i}") or [""])[0].strip()
        try:
            lo = L.parse_when(since) if since else None
            hi = L.parse_when(until) if until else None
        except ValueError as e:
            probs.append(f"{r['session_id'][:12]}: {e}")
            continue
        kept = [x for x in r["transcript"].calls if (lo is None or x.ts >= lo) and (hi is None or x.ts <= hi)]
        if not kept:
            probs.append(f"{r['session_id'][:12]}: no calls fall inside that window")
            continue
        chosen.append((r, since, until, len(kept)))
    return chosen, probs


def valid_task(task: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9._-]*", task)) or task == "unassigned"


def act_outside_preview(c: Ctx, form: dict) -> str:
    folder = (form.get("folder") or [""])[0]
    rows, err = load_sessions(folder)
    task = (form.get("task") or ["unassigned"])[0].strip() or "unassigned"
    if err:
        return result(c, "Gate B", 1, [err], "outside")
    chosen, probs = outside_choices(form, rows)
    if not valid_task(task):
        probs.append(f"task {task!r}: use a slug such as 2026-12-03-name, or unassigned")
    if not chosen and not probs:
        return result(c, "Gate B", 1, ["No session was marked include, so nothing will be imported."], "outside")
    body = "<h1>Confirm import</h1>"
    if probs:
        body += '<div class="note bad"><pre>' + esc("\n".join(probs)) + "</pre></div>"
    trs = "".join(f"<tr><td>{esc(r['agent'])} <code>{esc(r['session_id'][:12])}</code></td><td>{esc(s or 'start')} to {esc(u or 'end')}</td><td class=n>{n:,}</td></tr>" for r, s, u, n in chosen)
    body += f'<div class="scroll"><table><thead><tr><th>Session</th><th>Window</th><th class=n>Calls to import</th></tr></thead><tbody>{trs}</tbody></table></div>'
    body += f"<p>Attributed to task <code>{esc(task)}</code>, written to the <code>_imported</code> ledger file with the imported flag. Counts only.</p>"
    if chosen and not probs:
        keep = [f"act{i}" for i in range(len(rows))] + [f"since{i}" for i in range(len(rows))] + [f"until{i}" for i in range(len(rows))]
        inner = c.hidden("folder", [folder]) + c.hidden("task", [task]) + "".join(c.hidden(k, form.get(k, [])) for k in keep)
        body += c.form("outside-save", inner + f'<div class="actions"><button class="go">Confirm and import</button><a href="{esc(c.url("outside", folder=folder))}">Back</a></div>')
    else:
        body += f'<p><a href="{esc(c.url("outside", folder=folder))}">Back</a></p>'
    return page(c, "Gate B", body, "outside")


def act_outside_save(c: Ctx, form: dict) -> str:
    import argparse as ap
    import usage_ledger as L
    folder = (form.get("folder") or [""])[0]
    rows, err = load_sessions(folder)
    task = (form.get("task") or ["unassigned"])[0].strip() or "unassigned"
    if err or not valid_task(task):
        return result(c, "Gate B", 1, [err or f"task {task!r} is not a valid slug"], "outside")
    chosen, probs = outside_choices(form, rows)
    if probs or not chosen:
        return result(c, "Gate B", 1, probs or ["No session was marked include, so nothing was imported."], "outside")
    msgs, worst = [], 0
    for r, since, until, _ in chosen:
        out, e = io.StringIO(), io.StringIO()
        ns = ap.Namespace(folder=folder, session=r["session_id"], since=since, until=until, task=task, dry_run=False)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(e):
            rc = L.import_outside(ns)
        worst = max(worst, rc)
        msgs.append((out.getvalue() + e.getvalue()).strip() or f"{r['session_id'][:12]}: rc {rc}")
    return result(c, "Gate B", worst, msgs, "outside")


# ---------------------------------------------------------------- routing and server
GET_PAGES = {"": lambda c, q: page_start(c), "approvals": lambda c, q: page_approvals(c), "gate-a": lambda c, q: page_gate_a(c),
             "drafts": lambda c, q: page_drafts(c, q.get("f", "")), "outside": lambda c, q: page_outside(c, q.get("folder", ""))}
ACTIONS = {"approvals-preview": act_approvals_preview, "approvals-apply": act_approvals_apply, "gate-a-preview": act_gate_a_preview, "gate-a-save": act_gate_a_save,
           "drafts-preview": act_drafts_preview, "drafts-save": act_drafts_save, "outside-preview": act_outside_preview, "outside-save": act_outside_save}


class Handler(BaseHTTPRequestHandler):
    server_version = "collab-consent"
    root: Path = Path(".")
    port: int = 0
    token: str = ""

    def log_message(self, *a):
        pass

    def _send(self, code: int, body: str, ctype="text/html; charset=utf-8"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _plain(self, code: int, msg: str):
        self._send(code, msg, "text/plain; charset=utf-8")

    def _local(self, header: str, scheme: bool = False) -> bool:
        value = (self.headers.get(header) or "").lower()
        names = (f"127.0.0.1:{self.port}", f"localhost:{self.port}")
        return value in (tuple(f"http://{n}" for n in names) if scheme else names)

    def _token_ok(self, given: str) -> bool:
        return bool(given) and hmac.compare_digest(given.encode(), self.token.encode())

    def do_GET(self):
        if not self._local("Host"):
            return self._plain(403, "Forbidden: unexpected Host header.")
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self._token_ok(q.get("t", "")):
            return self._plain(403, "Forbidden: open the address printed when consent.py started (it carries a one-time token).")
        name = u.path.strip("/")
        fn = GET_PAGES.get(name)
        if fn is None:
            return self._plain(404, "Not found.")
        try:
            self._send(200, fn(Ctx(self.root, self.token), q))
        except Exception as e:                  # noqa: BLE001  show the error rather than a blank page
            self._send(500, f"<!doctype html><title>Error</title><h1>Something went wrong</h1><pre>{esc(type(e).__name__ + ': ' + str(e))}</pre>")

    def do_POST(self):
        if not self._local("Host"):
            return self._plain(403, "Forbidden: unexpected Host header.")
        if not self._local("Origin", scheme=True):
            return self._plain(403, "Forbidden: the request did not come from this page.")
        u = urlparse(self.path)
        if not u.path.startswith("/act/") or u.path[5:] not in ACTIONS:
            return self._plain(404, "Not found.")
        try:
            n = int(self.headers.get("Content-Length") or "-1")
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            return self._plain(413, "Body missing or too large.")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/x-www-form-urlencoded":
            return self._plain(415, "Unsupported content type.")
        form = parse_qs(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True)
        if not self._token_ok((form.get("t") or [""])[0]):
            return self._plain(403, "Forbidden: missing or wrong token.")
        try:
            self._send(200, ACTIONS[u.path[5:]](Ctx(self.root, self.token), form))
        except Exception as e:                  # noqa: BLE001
            self._send(500, f"<!doctype html><title>Error</title><h1>Nothing was confirmed</h1><pre>{esc(type(e).__name__ + ': ' + str(e))}</pre>")

    def _refuse(self):
        self._plain(405, "Only GET and POST are served.")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _refuse


def make_server(root: Path, port: int = 0, token: str = "") -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    Handler.root, Handler.port, Handler.token = root, srv.server_address[1], token or secrets.token_urlsafe(16)
    return srv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default="")
    ap.add_argument("--port", type=int, default=0, help="default: any free port")
    ap.add_argument("--open", action="store_true", help="open the page in a browser")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve() if a.root else K.find_root()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2
    os.environ["COLLAB_ROOT"] = str(root)          # usage_common reads this when it is first imported (the outside-session pages)
    try:
        srv = make_server(root, a.port)
    except OSError as e:
        print(f"cannot listen on 127.0.0.1:{a.port}: {e}", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={Handler.token}"
    print(f"Consent pages for {root} at {url}\nThis page can write to the project, but only after you confirm each preview. Ctrl-C to stop.", flush=True)
    if a.open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
