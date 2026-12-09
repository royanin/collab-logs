#!/usr/bin/env python3
"""Build a click-through tour of a generated demo: what the kit records, step by step, as the project grows (DESIGN 9).

    python3 demos/make_tour.py DEMO_DIR --out TOUR_DIR [--kit KITDIR] [--screenshots]

DEMO_DIR is a repo made by `make_demo.py`. TOUR_DIR (outside this repo, like the demos) gets `index.html` plus, for every step from the install on, the read-only viewer
exported as it looked at that commit (`step-N/index.html`, `log.html`, ...). The tour page shows, per step: the story, what changed (your project / the kit's files / the
records that grow), the new LOG rows, the task doc, and the numbers (LOG rows, task docs, queue, usage). `--screenshots` also saves PNGs of the viewer pages when a Chrome or
Chromium is found (set CHROME to point at one). Nothing is read except the demo repo's git history; nothing in the demo is changed. The first page has the growth table, then the viewer in a frame with step arrows (a few lines of inline JavaScript, no libraries and no network; the details below it work without it). Usage numbers in a
scripted demo are synthetic and the page says so. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "kit" / "tools"))
import view as V  # noqa: E402  (styles, and the exporter)

esc = V.esc
KIT_FILES = ("collab/", ".claude/", ".githooks/", "docs/collab/", "collab.toml", "AGENTS.md", "CLAUDE.md", ".gitattributes")
PAGES = (("index", "Overview"), ("log", "LOG"), ("queue", "Queue"), ("tasks", "Tasks"), ("usage", "Usage"))


class TourError(Exception):
    pass


def git(repo: Path, *args, text: bool = True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=text)
    return r.stdout if r.returncode == 0 else ("" if text else b"")


def history(repo: Path) -> list:
    out = []
    for line in git(repo, "log", "--reverse", "--date=short", "--format=%H\t%ad\t%s").splitlines():
        h, d, s = (line.split("\t", 2) + ["", ""])[:3]
        out.append({"hash": h, "short": h[:12], "date": d, "subject": s})
    return out


def show(repo: Path, h: str, path: str) -> str:
    return git(repo, "show", f"{h}:{path}")


def setting(repo: Path, h: str, key: str, default: str) -> str:
    m = re.search(rf'^{key}\s*=\s*"([^"]+)"', show(repo, h, "collab.toml"), re.M)
    return m.group(1) if m else default


def listing(repo: Path, h: str, prefix: str) -> list:
    args = ["ls-tree", "-r", "--name-only", h] + (["--", prefix] if prefix else [])
    return [f for f in git(repo, *args).splitlines() if f]


def numbers(repo: Path, h: str) -> dict:
    """What has grown by this commit."""
    log = show(repo, h, setting(repo, h, "log", "plan/LOG.md"))
    queue = show(repo, h, setting(repo, h, "queue", "plan/open_work_next.md"))
    tasks_dir = setting(repo, h, "tasks", setting(repo, h, "reviews", "plan/tasks"))
    docs = [f for f in listing(repo, h, tasks_dir + "/") if f.endswith(".md")]
    calls = tokens = output = 0
    for f in listing(repo, h, setting(repo, h, "usage", "plan/usage") + "/"):
        if f.endswith(".csv") and "tasks" not in Path(f).name:
            for r in csv.DictReader(io.StringIO(show(repo, h, f))):
                calls += int(r.get("api_calls") or 0)
                output += int(r.get("output") or 0)
                tokens += sum(int(r.get(k) or 0) for k in ("input_uncached", "cache_read", "cache_write"))
    q = [l for l in queue.splitlines() if re.match(r"^\|\s*[A-Za-z]+\d+\s*\|", l) and "<" not in l]            # the template's example row is not work
    done = sum(1 for l in q if re.search(r"\|\s*done\s*\|", l, re.I))
    return {"log_rows": sum(1 for l in log.splitlines() if re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", l)), "task_docs": len(docs),
            "queue_open": len(q) - done, "queue_done": done, "calls": calls, "tokens": tokens, "output": output}


def changes(repo: Path, h: str) -> list:
    out = []
    for line in git(repo, "diff-tree", "--no-commit-id", "--name-status", "-r", "-M", "--root", h).splitlines():
        parts = line.split("\t")
        out.append((parts[0][0], parts[-1]))
    return out


TOUCHED = {"AGENTS.md", "CLAUDE.md", ".claude/settings.json", ".githooks/pre-commit", ".gitignore", ".gitattributes"}


def kind_of(path: str, records: set, status: str = "") -> str:
    if status == "M" and path in TOUCHED:
        return "touched"                 # a file the project owns that the kit changed, after the person approved the diff
    if path in records or path.startswith("plan/"):
        return "records"
    if path.startswith(KIT_FILES) or path in KIT_FILES:
        return "kit"
    return "project"


def added_rows(repo: Path, h: str, path: str) -> list:
    d = git(repo, "show", "--format=", "-U0", h, "--", path)
    return [l[1:] for l in d.splitlines() if l.startswith("+|") and re.match(r"^\+\|\s*\d{4}-", l)]


def task_doc_summary(repo: Path, h: str, path: str) -> dict:
    t = show(repo, h, path)
    title = next((l[2:].strip() for l in t.splitlines() if l.startswith("# ")), Path(path).stem)
    status = (re.search(r"^status:\s*(\S+)", t, re.M) or [None, "?"])[1]
    def section(name):
        m = re.search(rf"^## {name}\n(.*?)(?=^## |\Z)", t, re.M | re.S)
        return " ".join(m.group(1).split())[:420] if m else ""
    return {"path": path, "title": title, "status": status, "goal": section("Goal and success criteria"), "result": section("Result"), "decisions": section("Decisions and dead ends")}


def export_step(repo: Path, h: str, dest: Path, kit: Path, name: str) -> bool:
    """The viewer's static export of the repo as it stood at commit h (no git history inside, so commit links are plain text)."""
    with tempfile.TemporaryDirectory() as tmp0:
        tmp = str(Path(tmp0) / name)                       # the folder name shows in the viewer's footer
        Path(tmp).mkdir()
        raw = git(repo, "archive", "--format=tar", h, text=False)
        if not raw:
            return False
        with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
            try:
                tf.extractall(tmp, filter="data")
            except TypeError:                    # Python before the extraction filters
                tf.extractall(tmp)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, str(kit / "tools" / "view.py"), "--root", tmp, "--export", str(dest)], capture_output=True, text=True, env=env)
        return r.returncode == 0


def find_chrome():
    for c in (os.environ.get("CHROME", ""), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome") or "",
              shutil.which("chromium") or "", shutil.which("chromium-browser") or ""):
        if c and Path(c).exists():
            return c
    return None


def screenshot(chrome: str, page: Path, png: Path) -> bool:
    r = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1000,760", f"--screenshot={png}", page.resolve().as_uri()],
                       capture_output=True, text=True, timeout=60)
    return png.exists()


CSS = V.CSS + """
.step{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:18px 0}.step h2{margin-top:0}.story{font-size:16px}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}.cols h4{margin:4px 0}ul.f{list-style:none;padding:0;margin:0;font-size:13px}
ul.f li{overflow-wrap:anywhere}.tag{display:inline-block;min-width:1.4em;text-align:center;font-weight:600;color:var(--mut)}
.k-touched{color:var(--warn)}.k-kit{color:var(--acc)}.k-records{color:var(--ok)}.k-project{color:var(--fg)}.links a{margin-right:12px}figure{margin:10px 0}figure img{max-width:100%;border:1px solid var(--line);border-radius:6px}
blockquote.rows{margin:6px 0;font-size:13px}blockquote.rows div{overflow-wrap:anywhere}table.grow td,table.grow th{white-space:nowrap}
table.grow tr.cur td{background:color-mix(in srgb,var(--acc) 14%,transparent);font-weight:600}
.vw{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:18px 0}
.vw .vbar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}.vw .vbar .vlab{flex:1 1 220px;font-weight:600}
.vw button{font:inherit;padding:5px 12px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
.vw button:disabled{opacity:.4;cursor:default}.vw button[aria-current=true]{border-color:var(--acc);color:var(--acc);font-weight:600}
.vw .vtabs{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.vw .vcap{margin:8px 0}.vw .vcap p{margin:4px 0}
.vw iframe{width:100%;height:min(72vh,620px);min-height:380px;border:1px solid var(--line);border-radius:6px;background:#fff}
details.stepd{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:2px 16px;margin:10px 0}
details.stepd>summary{cursor:pointer;padding:10px 0;font-weight:600}details.stepd[open]>summary{border-bottom:1px solid var(--line);margin-bottom:10px}
details.stepd .step{border:0;padding:0;margin:0 0 12px}
"""


def build(demo: Path, out: Path, kit: Path, shots: bool) -> Path:
    demo, out = demo.resolve(), out.resolve()
    mf = demo / ".demo-manifest.json"
    if not mf.is_file():
        raise TourError(f"{demo} has no .demo-manifest.json: not a generated demo")
    if out.exists() and any(out.iterdir()):
        raise TourError(f"{out} exists and is not empty; choose a new --out")
    try:
        out.resolve().relative_to(REPO)
        raise TourError(f"refusing --out inside this repository ({out}): a tour is generated output")
    except ValueError:
        pass
    m = json.loads(mf.read_text())
    commits = history(demo)
    episode_of = {c: ep for ep in m.get("episodes", []) for c in ep["commits"]}
    adopt_i = next((i for i, c in enumerate(commits) if any(f in ("collab.toml", "docs/collab/MANIFEST") for _, f in changes(demo, c["hash"]))), None)
    if adopt_i is None:
        raise TourError("this demo has no commit that installs the kit")
    out.mkdir(parents=True, exist_ok=True)
    chrome = find_chrome() if shots else None
    steps = []
    if adopt_i > 0:
        steps.append({"kind": "before", "commits": commits[:adopt_i], "head": commits[adopt_i - 1]})
    for c in commits[adopt_i:]:
        if c["subject"].startswith("Demo manifest"):
            continue
        ep = next((ep for k, ep in episode_of.items() if c["short"].startswith(k[:12]) or k.startswith(c["short"])), None)
        if ep and steps and steps[-1].get("episode") is ep:             # a live step can make several commits (the agent's, the runner's flush): one step in the tour
            steps[-1]["commits"].append(c)
            steps[-1]["head"] = c
            continue
        steps.append({"kind": "commit", "commits": [c], "head": c, "episode": ep})
    prev = None
    for i, st in enumerate(steps):
        h = st["head"]["hash"]
        st["n"] = i
        st["numbers"] = numbers(demo, h)
        records = {setting(demo, h, "log", "plan/LOG.md"), setting(demo, h, "queue", "plan/open_work_next.md")}
        st["records"] = records
        if st["kind"] == "before":
            st["files"] = [("", f) for f in listing(demo, h, "")][:400]
            st["rows"], st["docs"] = [], []
        else:
            seen = {}
            for c in st["commits"]:
                for status, f in changes(demo, c["hash"]):
                    seen.setdefault(f, status)
            st["files"] = [(status, f) for f, status in seen.items()]
            st["rows"] = [r for c in st["commits"] for r in added_rows(demo, c["hash"], setting(demo, h, "log", "plan/LOG.md"))]
            tasks_dir = setting(demo, h, "tasks", setting(demo, h, "reviews", "plan/tasks"))
            st["docs"] = [task_doc_summary(demo, h, f) for s, f in st["files"] if f.startswith(tasks_dir + "/") and f.endswith(".md") and s in "AM"]
            st["viewer"] = export_step(demo, h, out / f"step-{i}", kit, m["demo"])
            if st["viewer"] and chrome:
                st["shots"] = [(label, f"step-{i}/{p}.png") for p, label in PAGES[:3]
                               if screenshot(chrome, out / f"step-{i}" / f"{p}.html", out / f"step-{i}" / f"{p}.png")]
        prev = st
    (out / "index.html").write_text(render(m, demo.name, steps))
    return out


def fmt(n: int) -> str:
    return f"{n:,}"


def banner(m: dict) -> str:
    """Say plainly how the demo was made: a person reading a tour must not take a script's output for an agent's work."""
    if m.get("mode") == "live":
        live = m.get("live", {})
        return (f"<b>Live run.</b> A real agent did the work (<code>{esc(live.get('agent', 'claude'))}</code>, model <code>{esc(live.get('model', '?'))}</code>), given only the episode prompts. "
                "The code, task docs, LOG rows and usage below are what it and the kit's hooks actually wrote; nothing was edited afterwards. A run differs every time.")
    return ("<b>Scripted demo: no agent ran.</b> A script wrote the code, task docs, LOG rows, queue rows and usage figures you see here, and it calls the work by an agent's name "
            "(for example \"handed to Codex\") only to show what the records look like when one does. It shows the shape of the records, not how an agent behaves.")


PAGES_JS = json.dumps([p for p, _ in PAGES])
COLOUR_KEY = ("<p class=\"sub\">Colour key for the file lists: <span class=\"k-project\">your project</span>, <span class=\"k-touched\">your files the kit changed after you approved the diff</span>, "
              "<span class=\"k-kit\">files the kit installed</span>, <span class=\"k-records\">records that grow</span> (LOG, queue, task docs, usage).</p>")

SCRIPT = """(function(){
var d=JSON.parse(document.getElementById('tour-data').textContent),i=d.length-1,pg='index',pages=%s;
var f=document.getElementById('vframe'),lab=document.getElementById('vlab'),cap=document.getElementById('vcap'),pv=document.getElementById('vprev'),nx=document.getElementById('vnext'),
    op=document.getElementById('vopen'),dt=document.getElementById('vdet'),tabs=document.querySelectorAll('#vtabs button'),rows=document.querySelectorAll('table.grow tbody tr');
function show(k){
  i=Math.max(0,Math.min(d.length-1,k));var s=d[i],src=s.dir+'/'+pg+'.html';
  if(f.getAttribute('src')!==src)f.setAttribute('src',src);op.setAttribute('href',src);
  lab.textContent=s.label+' \u00b7 '+(i+1)+' of '+d.length;
  cap.innerHTML='';
  if(s.story){var p=document.createElement('p');p.textContent=s.story;cap.appendChild(p);}
  var a=document.createElement('p');a.className='sub';a.textContent='After this step: '+s.after+'.';cap.appendChild(a);
  pv.disabled=i===0;nx.disabled=i===d.length-1;
  tabs.forEach(function(b){b.setAttribute('aria-current',b.getAttribute('data-page')===pg?'true':'false');});
  rows.forEach(function(r){r.className=(+r.getAttribute('data-step')===s.n)?'cur':'';});
  dt.setAttribute('href','#d'+s.n);
}
pv.onclick=function(){show(i-1);};nx.onclick=function(){show(i+1);};
tabs.forEach(function(b){b.onclick=function(){pg=b.getAttribute('data-page');show(i);};});
dt.onclick=function(e){var el=document.getElementById('d'+d[i].n);if(el){el.open=true;}};
document.addEventListener('keydown',function(e){var t=(e.target.tagName||'').toLowerCase();if(t==='input'||t==='textarea'||e.altKey||e.ctrlKey||e.metaKey)return;
  if(e.key==='ArrowLeft'){show(i-1);}else if(e.key==='ArrowRight'){show(i+1);}});
show(i);
})();""" % PAGES_JS


def step_label(m: dict, st: dict) -> str:
    label = "Before the kit" if st["kind"] == "before" else (f"Step {st['episode']['id']}: {st['episode']['title']}" if st.get("episode") else st["head"]["subject"])
    return label + (" (scripted)" if st["kind"] != "before" and m.get("mode") != "live" and st.get("episode") else "")


def render(m: dict, name: str, steps: list) -> str:
    title = f"{m['demo']}: what the kit records, step by step"
    rows = []
    for st in steps:
        n = st["numbers"]
        label = step_label(m, st)
        rows.append(f"<tr data-step=\"{st['n']}\"><td>{esc(label)}</td><td class=n>{n['log_rows']}</td><td class=n>{n['task_docs']}</td><td class=n>{n['queue_open']} open / {n['queue_done']} done</td>"
                    f"<td class=n>{fmt(n['calls'])}</td><td class=n>{fmt(n['output'])}</td><td class=n>{fmt(n['tokens'])}</td></tr>")
    body = [f"<h1>{esc(title)}</h1>",
            f"<p class=\"sub\">A generated demo project (<code>{esc(m['demo'])}</code>), replayed commit by commit. Everything on this page is read from its git history. "
            + banner(m) + "</p>",
            "<h2>How the project grows</h2><div class=\"scroll\"><table class=\"grow\"><thead><tr><th>Step</th><th class=n>LOG rows</th><th class=n>Task docs</th><th class=n>Queue</th>"
            "<th class=n>API calls</th><th class=n title=\"Tokens the model wrote. The viewer's Overview and Usage pages show this figure.\">Output tokens</th><th class=n title=\"Tokens the model read: uncached input plus cache reads and writes. Mostly cache reads, so it is far larger than the output.\">Input and cache tokens</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>", *([f"<p class=\"sub\">Before the kit this project kept its own LOG ({steps[0]['numbers']['log_rows']} rows). The kit starts a separate LOG so that yours is never read or changed, which is why the count starts again at 0 after the install. "
        "The harvest and backfill steps bring the old rows into the kit's LOG.</p>"] if len(steps) > 1 and steps[0]["kind"] == "before" and steps[0]["numbers"]["log_rows"] and not steps[1]["numbers"]["log_rows"] else [])]
    vsteps = [st for st in steps if st.get("viewer")]
    if vsteps:
        data = [{"n": st["n"], "dir": f"step-{st['n']}", "label": step_label(m, st), "story": (st.get("episode") or {}).get("story", "") or ("The kit is installed into the project." if st["n"] == 1 else ""),
                 "after": f"{st['numbers']['log_rows']} LOG row(s), {st['numbers']['task_docs']} task doc(s), queue {st['numbers']['queue_open']} open / {st['numbers']['queue_done']} done, {fmt(st['numbers']['calls'])} API calls, {fmt(st['numbers']['output'])} output tokens"
                          + ("" if m.get("mode") == "live" else " (synthetic)")} for st in vsteps]
        last = vsteps[-1]
        body.append("<div class=\"vw\" id=\"vw\"><div class=\"vbar\"><button type=\"button\" id=\"vprev\" aria-label=\"Previous step\">&#9664; Previous</button>"
                    "<span class=\"vlab\" id=\"vlab\" aria-live=\"polite\"></span><button type=\"button\" id=\"vnext\" aria-label=\"Next step\">Next &#9654;</button></div>"
                    "<div class=\"vtabs\" id=\"vtabs\">" + "".join(f"<button type=\"button\" data-page=\"{p}\">{label}</button>" for p, label in PAGES) + "</div>"
                    "<div class=\"vcap\" id=\"vcap\"></div>"
                    f"<iframe id=\"vframe\" title=\"The project's viewer as it looked after the selected step\" src=\"step-{last['n']}/index.html\" loading=\"lazy\"></iframe>"
                    "<p class=\"sub\"><a id=\"vopen\" href=\"step-" + str(last['n']) + "/index.html\" target=\"_blank\" rel=\"noopener\">Open this page on its own</a> &middot; <a href=\"#details\" id=\"vdet\">Details for this step</a> &middot; "
                    "Use the arrows, or the left and right arrow keys, to step through the project.</p>"
                    "<noscript><p class=\"sub\">Without JavaScript, use the step links in the details below.</p></noscript></div>")
        body.append("<h2 id=\"details\">Details, step by step</h2>" + COLOUR_KEY)
    for st in steps:
        h = st["head"]
        if st["kind"] == "before":
            body.append(f"<details class=\"stepd\" id=\"d{st['n']}\"><summary>Before the kit</summary><section class=\"step\" id=\"s{st['n']}\"><p class=\"story\">The project as it stood before anyone installed anything: "
                        f"{len(st['commits'])} commit(s), up to <code>{esc(h['short'])}</code> on {esc(h['date'])} (\"{esc(h['subject'])}\"). Nothing here is the kit's yet.</p>"
                        f"<details><summary>{len(st['files'])} files</summary><ul class=\"f\">" + "".join(f"<li>{esc(f)}</li>" for _, f in st["files"][:80]) + "</ul></details></section></details>")
            continue
        ep = st.get("episode")
        head = (f"Step {ep['id']}: {ep['title']}" if ep else h["subject"])
        story = ep["story"] if ep and ep.get("story") else ("The kit is installed into the project. It adds files, changes none of yours except the few it asks about, and starts the records." if st["n"] == 1 or not ep else "")
        groups = {"project": [], "touched": [], "kit": [], "records": []}
        for s, f in st["files"]:
            groups[kind_of(f, st["records"], s)].append((s, f))
        def col(title, kind):
            items = groups[kind]
            return (f"<div><h4 class=\"k-{kind}\">{title} ({len(items)})</h4><ul class=\"f\">" + "".join(f"<li><span class=\"tag\">{esc(s)}</span>{esc(f)}</li>" for s, f in items[:40])
                    + (f"<li>... and {len(items) - 40} more</li>" if len(items) > 40 else "") + "</ul></div>") if items else ""
        sec = [f"<details class=\"stepd\" id=\"d{st['n']}\"><summary>{esc(head)}</summary><section class=\"step\" id=\"s{st['n']}\"><p class=\"sub\">{esc(h['date'])} &middot; commit <code>{esc(h['short'])}</code> &middot; \"{esc(h['subject'])}\"</p>"]
        if story:
            sec.append(f"<p class=\"story\">{esc(story)}</p>")
        sec.append("<div class=\"cols\">" + col("Your project", "project") + col("Your files, changed with approval", "touched") + col("Kit files", "kit") + col("Records", "records") + "</div>")
        if st["rows"]:
            sec.append("<h4>New LOG rows</h4><blockquote class=\"rows\">" + "".join(f"<div><code>{esc(r)}</code></div>" for r in st["rows"]) + "</blockquote>")
        for d in st["docs"]:
            sec.append(f"<h4>Task doc: {esc(d['title'])} <span class=\"pill\">{esc(d['status'])}</span></h4><div class=\"sub\"><code>{esc(d['path'])}</code></div>"
                       + (f"<p><b>Goal.</b> {esc(d['goal'])}</p>" if d["goal"] else "") + (f"<p><b>Result.</b> {esc(d['result'])}</p>" if d["result"] else "")
                       + (f"<p><b>Decisions and dead ends.</b> {esc(d['decisions'])}</p>" if d["decisions"] else ""))
        n = st["numbers"]
        sec.append(f"<p class=\"sub\">After this step: {n['log_rows']} LOG row(s), {n['task_docs']} task doc(s), queue {n['queue_open']} open / {n['queue_done']} done, {fmt(n['calls'])} API calls{' (synthetic)' if m.get('mode') != 'live' else ''}.</p>")
        if st.get("viewer"):
            sec.append("<p class=\"links\"><b>Open the viewer as it looked here:</b> " + "".join(f"<a href=\"step-{st['n']}/{p}.html\">{label}</a>" for p, label in PAGES) + "</p>")
        for label, png in st.get("shots", []):
            sec.append(f"<figure><img src=\"{esc(png)}\" alt=\"{esc(label)} page at step {st['n']}\"><figcaption class=\"sub\">{esc(label)}</figcaption></figure>")
        sec.append("</section></details>")
        body.append("".join(sec))
    if vsteps:
        body.append("<script type=\"application/json\" id=\"tour-data\">" + json.dumps(data).replace("</", "<\\/") + "</script><script>" + SCRIPT + "</script>")
    return (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{esc(title)}</title>"
            f"<style>{CSS}</style></head><body><header><nav><b>{esc(m['demo'])}</b><a href=\"#vw\">Viewer</a><a href=\"#details\">Details</a></nav></header><main>{''.join(body)}</main>"
            f"<footer>Generated by demos/make_tour.py from a {'live-run' if m.get('mode') == 'live' else 'scripted'} demo (kit commit {esc(m.get('kit_commit', '?'))}). {'Usage is from the agent' + chr(39) + 's own transcripts.' if m.get('mode') == 'live' else 'Synthetic usage; nothing here was run by an agent.'}</footer></body></html>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("demo")
    ap.add_argument("--out", required=True)
    ap.add_argument("--kit", default="", help="kit source folder whose tools/view.py makes the exports (default: this repo's kit/)")
    ap.add_argument("--screenshots", action="store_true", help="also save PNGs of the viewer pages (needs Chrome or Chromium)")
    a = ap.parse_args(argv)
    try:
        out = build(Path(a.demo), Path(a.out).expanduser(), Path(a.kit).resolve() if a.kit else REPO / "kit", a.screenshots)
    except TourError as e:
        print(f"make_tour: {e}", file=sys.stderr)
        return 2
    print(f"wrote {out}/index.html")
    if a.screenshots and not find_chrome():
        print("note: no Chrome or Chromium found, so no screenshots (set CHROME)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
