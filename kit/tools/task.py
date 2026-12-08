#!/usr/bin/env python3
"""Declare which task the current work belongs to, so usage lands under it, and open its task doc.

    python3 tools/task.py start <slug> [--agent any|claude|codex] [--no-doc]   # work on <slug> from now on
    python3 tools/task.py end   [--agent ...]                                  # back to 'unassigned'
    (`--agent` is the SCOPE: whose API calls the event covers, `any` by default. Who issued it is detected (tools/who.py) and written as by_agent / by_model;
     if detection fails, say who you are with `--by-agent claude|codex|human --model <your model id>`; it is never left to `any`.)
    python3 tools/task.py status
    python3 tools/task.py split-journal                # one-time: move the old shared tasks.jsonl into per-person tasks_<user>.jsonl
    python3 tools/task.py private [--agent ...]       # private window: from now on usage is not recorded at all (DESIGN 7)
    python3 tools/task.py resume  [--agent ...]       # end the private window
    python3 tools/task.py hint [--agent claude]     # one line if the current user has no active task (used by the SessionStart hook)

The slug is the join key: put `task:<slug>` in the pointer cell of the LOG row for that work. A task may span many
sessions, users and agents; a session may hold many tasks (usage is attributed per API request, by timestamp).
`start` also creates the task doc (config `records.tasks`, from the template at `tasks.template`) with status `planned`,
unless one exists: write the plan in it BEFORE doing the work."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage_common as C  # noqa: E402
import who as W  # noqa: E402


def canonical_slug(slug: str, today: str) -> str:
    """A task's identity is dated, so its doc, its journal events and its ledger rows all agree and the name does not change tomorrow.
    A dated slug stays as typed. An undated one continues an existing task doc of that name (the newest), or else gets today's date."""
    if re.match(r"^\d{4}-\d{2}-\d{2}", slug):
        return slug
    folder = C.ROOT / C.CFG["records"]["tasks"]
    found = sorted(f.stem for f in folder.glob("*.md") if re.fullmatch(r"\d{4}-\d{2}-\d{2}[-_]" + re.escape(slug), f.stem)) if folder.is_dir() else []
    return found[-1] if found else f"{today}-{slug}"


def task_doc_path(slug: str, today: str) -> Path:
    name = slug if re.match(r"^\d{4}-\d{2}-\d{2}", slug) else f"{today}_{slug}"
    return C.ROOT / C.CFG["records"]["tasks"] / f"{name}.md"


def create_task_doc(slug: str, user: str, agent: str, today: str, by: str = "") -> str:
    """Returns a one-line note for the user; never raises (a missing template must not block declaring a task)."""
    path = task_doc_path(slug, today)
    if path.exists():
        return f"task doc exists: {path.relative_to(C.ROOT)}"
    tpl = C.ROOT / C.CFG["tasks"]["template"]
    if not tpl.exists():
        return f"no task doc created (template {tpl.relative_to(C.ROOT)} not found)"
    text = tpl.read_text()
    for k, v in {"task": slug, "date": today, "user": user, "agent": agent, "by": by or W.UNKNOWN}.items():
        text = text.replace("{{" + k + "}}", v)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return f"created task doc {path.relative_to(C.ROOT)} (status: planned): write the plan before the work"


def hint(me: str, agent: str) -> int:
    """Print one line when `me` has no active task for `agent` (and `[tasks] nudge` is on); print nothing otherwise. Always exit 0."""
    if not C.CFG["tasks"].get("nudge", True):
        return 0
    if C.task_at(C.load_events(me), C.now(), agent, W.session_of(agent, os.environ)) != C.UNASSIGNED:
        return 0
    kit = Path(__file__).resolve().parent.name
    print(f"collab: no task is active for {me}, so usage from this session lands under 'unassigned'. If the session will change files, "
          f"start one first: python3 {kit}/task.py start <yyyy-mm-dd-name> --agent {agent} (it opens the task doc: write the plan there). "
          "Skip it for read-only questions.")
    return 0


def split_journal() -> int:
    """Q8 migration: copy each event of the old shared journal into its author's own file, then rename the old file to
    tasks.jsonl.migrated (kept, no longer read). Events already present in the personal file are not duplicated."""
    if not C.TASKS.exists():
        print("no shared tasks.jsonl: nothing to do")
        return 0
    n = 0
    for line in C.TASKS.read_text().splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        dest = C.tasks_file(e.get("git_user") or "unknown")
        have = set(dest.read_text().splitlines()) if dest.exists() else set()
        if line not in have:
            C.USAGE_DIR.mkdir(parents=True, exist_ok=True)
            with open(dest, "a") as f:
                f.write(line + "\n")
            n += 1
    C.TASKS.rename(C.TASKS.with_name(C.TASKS.name + ".migrated"))
    print(f"split {n} event(s) into per-person journals; old file kept as {C.TASKS.name}.migrated")
    return 0


def main(argv=None) -> int:
    agents = ["any"] + list(C.CFG["agents"]["enabled"])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("slug"); s.add_argument("--agent", default="any"); s.add_argument("--no-doc", action="store_true")
    e = sub.add_parser("end"); e.add_argument("--agent", default="any")
    for sp in (s, e):
        sp.add_argument("--by-agent", default="", help="who you are (claude, codex, human), only when detection fails; --agent is the scope of the event")
        sp.add_argument("--model", default="", help="your model id, only when detection fails")
    sub.add_parser("status")
    sub.add_parser("split-journal")
    pv = sub.add_parser("private"); pv.add_argument("--agent", default="any")
    rs = sub.add_parser("resume"); rs.add_argument("--agent", default="any")
    h = sub.add_parser("hint"); h.add_argument("--agent", default="claude")
    a = ap.parse_args(argv)
    me = C.git_user()
    if a.cmd == "status":
        ev = C.load_events(me)
        now = C.now()
        try:
            pv = C.load_private()
            note = "".join(f"; {g}: PRIVATE window open" for g in agents[1:] if pv.in_window(g))
        except C.PrivateError as e:
            note = f"; WARNING {e}"
        print(f"{me}: " + ", ".join(f"{g} -> {C.task_at(ev, now, g, W.session_of(g, os.environ))}" for g in agents[1:]) + note)
        return 0
    if a.cmd in ("private", "resume"):
        if a.agent not in agents:
            ap.error("--agent must be one of: " + ", ".join(agents))
        C.add_private_event({"ts": C.iso(C.now()), "event": a.cmd, "agent": a.agent, "git_user": me})
        print(("private window open: usage is NOT recorded until `task.py resume`. A production write still needs a LOG row."
               if a.cmd == "private" else "private window closed: usage is recorded again.") + f" (agent={a.agent}; local marker, not committed)")
        return 0
    if a.cmd == "split-journal":
        return split_journal()
    if a.cmd == "hint":
        return hint(me, a.agent)
    if a.agent not in agents:
        ap.error("--agent must be one of: " + ", ".join(agents))
    if a.cmd == "start" and not C.SLUG.match(a.slug):
        ap.error("slug must match [a-z0-9][a-z0-9._-]*  (e.g. 2026-01-15-add-monthly-aggregate)")
    now = C.now()
    if a.cmd == "start":
        canon = canonical_slug(a.slug, now.astimezone().strftime("%Y-%m-%d"))
        if canon != a.slug:
            print(f"slug: {a.slug} -> {canon} (task names are dated, so the doc, the journal and the ledger agree)")
            a.slug = canon
    w = W.detect(a.by_agent, a.model, user=me)                # who issued this event: `agent` below is the scope (which agents' calls it covers), not the author
    row = {"ts": C.iso(now), "event": a.cmd, "task": a.slug if a.cmd == "start" else C.UNASSIGNED,
           "agent": a.agent, "git_user": me, "os_user": C.os_user(), "by_agent": w["agent"], "by_model": w["model"], "by_how": w["how"], "session": w["session"]}
    C.USAGE_DIR.mkdir(parents=True, exist_ok=True)
    with open(C.tasks_file(me), "a") as f:
        f.write(json.dumps(row) + "\n")
    print(f"{a.cmd}: {row['task']} (scope={a.agent}, by {W.text(w)})" + ("  [who could not be detected: pass --by-agent and --model]" if w["agent"] == W.UNKNOWN else ""))
    if a.cmd == "start" and not a.no_doc:
        print(create_task_doc(a.slug, me, a.agent, now.astimezone().strftime("%Y-%m-%d"), W.text(w)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
