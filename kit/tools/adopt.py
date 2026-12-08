#!/usr/bin/env python3
"""Adopt the collaboration kit into a git repo (DESIGN section 11). Run from the kit source, not from the adopted project:

    python3 kit/tools/adopt.py plan      --target DIR [--kitdir collab]   # steps 0 and 1: preflight + inventory; writes nothing
    python3 kit/tools/adopt.py inventory --target DIR [--write]           # the inventory alone; --write saves docs/collab/inventory.md
    python3 kit/tools/adopt.py install   --target DIR [--kitdir collab] [--name log=PATH]   # step 2: kit-owned files only, rendered; manifest last
    python3 kit/tools/adopt.py approvals --target DIR                     # step 3: the one numbered approval list (nothing applied)
    python3 kit/tools/adopt.py apply     --target DIR --approve all|1.1,hooks [--base REV]   # after the person answers the list
    python3 kit/tools/adopt.py check     --target DIR --base REV          # the additions-only check (11.1 rule 2)
    python3 kit/tools/adopt.py init      --target DIR                     # greenfield: install, apply everything, no questions (11.6)
    python3 kit/tools/adopt.py upgrade   --target DIR [--dry-run]         # replace unedited kit files; edited ones get a .new beside them
    python3 kit/tools/adopt.py remove    --target DIR [--yes]             # take the kit out via the manifest; lists only without --yes
    python3 kit/tools/adopt.py join      --target DIR                     # a teammate's clone of an adopted repo: hooks path, identity, what is recorded
    python3 kit/tools/adopt.py prove     --target DIR [--agents claude,codex]   # step 4: start each agent fresh and check it learned the protocol

The installer never overwrites: a file it would create that already exists is either identical (skipped), a record file (the kit's
record files then get `<name>_kit_<n>`, recorded in collab.toml, and the project's own stays untouched), or a conflict (the whole install stops before writing anything). Touch points (AGENTS.md and CLAUDE.md
that already exist, .gitignore, .gitattributes, an existing .claude/settings.json or pre-commit hook) are never written here: they
become numbered proposals in the approval list. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collab_config as K  # noqa: E402
import usage_ledger as L  # noqa: E402
import secrets_scan  # noqa: E402
import lint_log  # noqa: E402

KIT = HERE.parent                          # kit/
BLOCK_RE = re.compile(r"<!-- collab:begin.*?<!-- collab:end -->\n?", re.S)
INSTALL_KEYS = ("project", "adoption_status")      # other {{ }} (task, user, date) are filled later by task.py; leave them
DEFAULT_KITDIR = "collab"
CODE = ["collab_config.py", "usage_common.py", "usage_ledger.py", "task.py", "check_log_row.py", "lint_log.py", "backfill.py", "secrets_scan.py", "status.py", "doctor.py", "view.py", "consent.py", "who.py", "log_row.py"]
DOC_EXT = (".md", ".txt", ".rst")


# ---------------------------------------------------------------- git helpers
def git(target: Path, *args, check=False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(target), *args], capture_output=True, text=True, check=check)


def tracked(target: Path) -> list:
    r = git(target, "ls-files")
    if r.returncode == 0:
        return [p for p in r.stdout.splitlines() if p]
    return sorted(str(p.relative_to(target)) for p in target.rglob("*") if p.is_file() and ".git" not in p.parts)


# ---------------------------------------------------------------- ignore globs (`**/x/**`, `demos/**`)
def glob_re(pattern: str) -> "re.Pattern":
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
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile("^" + out + "$")


def ignored(path: str, patterns: list) -> bool:
    return any(glob_re(p).match(path) for p in patterns)


# ---------------------------------------------------------------- inventory (step 1)
ROLES = [   # first match wins; matched on the lower-cased path
    ("rules", re.compile(r"(^|/)(agents|claude|contributing|gemini)\.md$")),
    ("log-like", re.compile(r"(^|/)(changelog|history|release[-_ ]?notes|news)[^/]*$|(^|/)log([-_.][^/]*)?$")),
    ("queue-like", re.compile(r"(^|/)(todo|issues|backlog|queue|open[-_]work)[^/]*$")),
    ("decisions", re.compile(r"(^|/)(adr|decisions?)([-_/][^/]*)?$|(^|/)adr[-_]?\d+")),
    ("plan-like", re.compile(r"(^|/)(plan|roadmap|design|spec|architecture)[^/]*$|(^|/)docs?/plan")),
    ("readme", re.compile(r"(^|/)readme[^/]*$")),
]


def role_of(path: str) -> str:
    low = path.lower()
    for role, rx in ROLES:
        if rx.search(low):
            return role
    return "other-doc"


def has_placeholders(p: Path) -> bool:
    try:
        return "{{" in p.read_text(errors="replace")[:20000]
    except OSError:
        return False


def agent_transcripts(target: Path) -> dict:
    """Counts and file dates only (the scope check reads the launch directory recorded inside each file; nothing else is read)."""
    out = {"claude": [], "codex": []}
    prefix = re.sub(r"[^A-Za-z0-9]", "-", str(target))
    inside = lambda cwd: cwd == str(target) or cwd.startswith(str(target) + "/")          # noqa: E731
    if L.CLAUDE_HOME.is_dir():
        for d in sorted(L.CLAUDE_HOME.glob(prefix + "*")):
            out["claude"] += [p for p in sorted(d.glob("*.jsonl")) if inside(L.claude_cwd(p))]
    if L.CODEX_HOME.is_dir():
        out["codex"] += [p for p in sorted(L.CODEX_HOME.rglob("rollout-*.jsonl")) if inside(L.codex_meta(p).get("cwd") or "")]
    return {k: {"files": len(v), "from": min((datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) for p in v), default=None),
                "to": max((datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) for p in v), default=None)} for k, v in out.items()}


def inventory(target: Path) -> dict:
    cfg = K.load(target)
    patterns = list(cfg["inventory"]["ignore"])
    files = tracked(target)
    docs = [f for f in files if f.lower().endswith(DOC_EXT)]
    skipped = [f for f in docs if ignored(f, patterns)]
    samples = [f for f in docs if f not in skipped and has_placeholders(target / f)]
    kept = [f for f in docs if f not in skipped and f not in samples]
    roles: dict = {}
    for f in kept:
        roles.setdefault(role_of(f), []).append(f)
    chars = sum((target / f).stat().st_size for f in kept)
    log = git(target, "log", "--format=%an%x09%aI")
    rows = [l.split("\t") for l in log.stdout.splitlines() if "\t" in l] if log.returncode == 0 else []
    return {
        "ships_kit": (target / "kit" / "tools" / "collab_config.py").exists(),
        "commits": len(rows), "authors": sorted({r[0] for r in rows}),
        "first": min((r[1][:10] for r in rows), default=""), "last": max((r[1][:10] for r in rows), default=""),
        "ignore": patterns, "skipped": skipped, "samples": samples, "roles": roles,
        "doc_chars": chars, "backfill_tokens": chars // 4, "transcripts": agent_transcripts(target),
    }


def inventory_md(inv: dict) -> str:
    t = inv["transcripts"]
    out = ["# Inventory (kit-owned; written by `adopt.py inventory --write`; the person confirms the roles)", "",
           f"- Commits: {inv['commits']}; authors: {', '.join(inv['authors']) or 'none'}; dates: {inv['first'] or '?'} to {inv['last'] or '?'}",
           f"- This repo ships the kit itself: **{'yes' if inv['ships_kit'] else 'no'}**",
           f"- Docs read for classification: {sum(len(v) for v in inv['roles'].values())} files, about {inv['doc_chars']} characters"
           f" (backfill estimate from them: about {inv['backfill_tokens']} tokens, before diffs)",
           f"- Agent transcripts launched here: claude {t['claude']['files']}, codex {t['codex']['files']} (counted, not read)",
           f"- Not read, by `[inventory] ignore` ({', '.join(inv['ignore'])}): {len(inv['skipped'])} files",
           f"- Not read, they contain `{{{{ }}}}` placeholders (samples): {len(inv['samples'])} files", "", "## Roles (proposed; confirm or correct)"]
    for role in sorted(inv["roles"]):
        out += [f"- **{role}**: " + ", ".join(f"`{f}`" for f in inv["roles"][role])]
    if not inv["roles"]:
        out.append("- none found")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- rendering (`.tmpl` and the `tools/` rewrite)
class Plan:
    def __init__(self, target: Path, kitdir: str, project: str, status: str):
        self.target, self.kitdir, self.project, self.status = target, kitdir, project, status
        self.records = {"log": "plan/LOG.md", "queue": "plan/open_work_next.md", "tasks": "plan/tasks", "usage": "plan/usage"}
        self.relocated: dict = {}
        self.notes: list = []               # things the person should know that are not touch points
        self.names: dict = {}               # key -> a path the person chose (--name key=path) in place of the kit's own pick
        self.legacy: dict = {}              # key -> the project's own file or folder that took the standard name (the kit uses another; harvest reads this one)
        self.writes: dict = {}              # dest -> (bytes, mode)
        self.proposals: list = []           # touch points: {"path", "why", "kind", "new" (text), "old" (text or None)}
        self.skipped: list = []             # (dest, reason) identical already present
        self.conflicts: list = []           # (dest, reason)
        self.desired: dict = {}             # every kit-owned file's intended content, whatever is on disk (used by upgrade)
        self.block: str = ""                # the rendered kit block for AGENTS.md


RECORD_DEFAULTS = {"log": "plan/LOG.md", "queue": "plan/open_work_next.md", "tasks": "plan/tasks", "usage": "plan/usage"}
DEFAULT_RE = re.compile("|".join(re.escape(v) + r"(?!\w)" for v in RECORD_DEFAULTS.values()))


def rewrite(text: str, p: Plan) -> str:
    """Rewrite kit-source literals for this project: `tools/` -> kit dir, default record paths -> configured ones, install keys."""
    text = re.sub(r"(?<![\w.-])tools/", p.kitdir + "/", text)
    by_default = {v: p.records[k] for k, v in RECORD_DEFAULTS.items() if p.records[k] != v}
    if by_default:
        text = DEFAULT_RE.sub(lambda m: by_default.get(m.group(0), m.group(0)), text)      # one pass, so a new value is never rewritten again
    values = {"project": p.project, "adoption_status": p.status}
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def leftovers(text: str, p: Plan) -> list:
    bad = [f"{{{{{k}}}}}" for k in INSTALL_KEYS if "{{" + k + "}}" in text]
    if p.kitdir != "tools":
        bad += re.findall(r"(?<![\w.-])tools/[\w.]+", text)
    return bad


def read_tmpl(name: str, p: Plan) -> str:
    return rewrite((KIT / "templates" / name).read_text(), p)


def add_write(p: Plan, rel: str, data: bytes, mode: int = 0o644, kind: str = "owned"):
    dest = p.target / rel
    p.desired[rel] = (data, mode)
    if dest.exists():
        if dest.is_file() and dest.read_bytes() == data:
            p.skipped.append((rel, "identical"))
        else:
            p.conflicts.append((rel, "exists with different content"))
        return
    p.writes[rel] = (data, mode)


def owned_by_kit(target: Path) -> set:
    man = target / "docs" / "collab" / "MANIFEST"
    return {l.partition("  ")[2] for l in man.read_text().splitlines()} if man.exists() else set()


def kit_name(rel: str, n: int) -> str:
    q = Path(rel)
    return str(q.with_name(f"{q.stem}_kit_{n}{q.suffix}"))


def taken(target: Path, rel: str, folder: bool) -> bool:
    """Is this path the project's own? Not if it is absent, an empty folder, or something an earlier install of the kit wrote."""
    path = target / rel
    if not path.exists() and not path.is_symlink():
        return False
    if folder:
        if f"{rel}/.gitkeep" in owned_by_kit(target):
            return False
        return path.is_file() or any(c.name != ".gitkeep" for c in path.iterdir())
    return rel not in owned_by_kit(target)


def claim(p: Plan, key: str, rel: str, folder: bool = False) -> str:
    """The kit never reads, extends or moves a record the project already has under the standard name (its schema is unknown). If the name is taken the kit
    uses `<name>_kit_<n>` (first free n), recorded in collab.toml under [records], and the project's own path under [legacy] for the harvest."""
    if not taken(p.target, rel, folder):
        return rel
    n = 1
    while taken(p.target, kit_name(rel, n), folder):
        n += 1
    alt = kit_name(rel, n)
    p.legacy[key], p.relocated[key] = rel, alt
    return alt


def kit_task_docs(folder: Path) -> bool:
    """True when the folder holds a task doc in the kit's shape (front matter with a `task:` key): evidence that an earlier kit install owns it, not a project's own folder of the same name."""
    for f in sorted(folder.glob("*.md"))[:50]:
        try:
            head = f.read_text(errors="replace")[:600]
        except OSError:
            continue
        if head.startswith("---") and re.search(r"^task:\s*\S", head, re.M):
            return True
    return False


def build(target: Path, kitdir: str = DEFAULT_KITDIR, project: str = "", status: str = "in-progress", with_ci: bool = False, names: dict = None) -> Plan:
    p = Plan(target, kitdir, project or target.name, status)
    p.names = dict(names or {})
    kd = target / kitdir
    foreign = kd.exists() and not (kd / "collab_config.py").exists() and any(c.name != "__pycache__" for c in kd.iterdir())
    if foreign:                    # an empty folder, or one holding only bytecode caches, is not in the way
        alt = "collabkit"
        p.conflicts.append((kitdir + "/", f"a folder with that name exists and is not the kit; use --kitdir {alt}"))
    if (target / "collab.toml").is_file():
        try:
            cfg = K.load(target)
            p.records.update({k: v for k, v in cfg["records"].items() if k in p.records})
            p.legacy.update({k: v for k, v in cfg.get("legacy", {}).items() if k in p.records and isinstance(v, str)})
        except Exception:                      # noqa: BLE001  a broken collab.toml is reported by doctor; fall back to the defaults
            pass
    else:
        for key in ("log", "queue"):
            p.records[key] = claim(p, key, p.records[key])
        if (target / "plan/review").is_dir() and not (target / p.records["tasks"]).is_dir() and kit_task_docs(target / "plan/review"):
            p.records["tasks"] = "plan/review"      # evidence that the kit's own earlier install made this folder (task docs with the kit's front matter): keep it
        else:
            p.records["tasks"] = claim(p, "tasks", p.records["tasks"], folder=True)
        for key, rel in p.names.items():            # a name the person chose on the command line (--name key=path)
            if (target / rel).exists():
                p.conflicts.append((rel, f"--name {key}={rel}: that path exists"))
            else:
                p.records[key] = rel
                p.relocated[key] = rel
    # code, hooks
    for name in CODE:
        add_write(p, f"{kitdir}/{name}", rewrite((HERE / name).read_text(), p).encode(), 0o755 if name == "doctor.py" else 0o644)
    for f in sorted((KIT / "hooks").iterdir()):
        add_write(p, f".claude/hooks/{f.name}", rewrite(f.read_text(), p).encode(), 0o755)
    # docs, config, empty records
    toml = read_tmpl("collab.toml.tmpl", p)
    toml = re.sub(r'^project = ".*"$', f'project = "{p.project}"', toml, flags=re.M)
    for key, rel in p.relocated.items():
        toml = re.sub(rf'^{key} = "[^"]*"', f'{key} = "{rel}"', toml, flags=re.M)
    if p.legacy:
        toml += ("\n[legacy]                         # the project's own files that kept the standard names; the kit does not read or change them (harvest: docs/collab/ADOPT.md)\n"
                 + "".join(f'{k} = "{v}"\n' for k, v in p.legacy.items()))
    add_write(p, "collab.toml", toml.encode())
    for tmpl, dest in (("PROTOCOL.md.tmpl", "docs/collab/PROTOCOL.md"), ("ADOPT.md.tmpl", "docs/collab/ADOPT.md"), ("README.md.tmpl", "docs/collab/README.md"),
                       ("task_doc.md.tmpl", "docs/collab/task_doc.template.md")):
        add_write(p, dest, read_tmpl(tmpl, p).encode())
    for key, tmpl in (("log", "LOG.md.tmpl"), ("queue", "open_work_next.md.tmpl")):
        if not (target / p.records[key]).exists():          # an existing one is the kit's own from an earlier install (it has grown): never rewritten
            add_write(p, p.records[key], read_tmpl(tmpl, p).encode())
        else:
            p.desired[p.records[key]] = (read_tmpl(tmpl, p).encode(), 0o644)
    if not (target / p.records["tasks"]).is_dir() or f"{p.records['tasks']}/.gitkeep" in owned_by_kit(target):
        add_write(p, f"{p.records['tasks']}/.gitkeep", b"")        # only to make an empty folder exist; a folder that has task docs needs no placeholder
    if with_ci or ".github/workflows/collab.yml" in read_manifest(target)[0]:
        add_write(p, ".github/workflows/collab.yml", read_tmpl("collab_ci.yml.tmpl", p).encode())
    # touch points: create when absent, propose when present
    block = read_tmpl("agents_block.md.tmpl", p)
    p.block = block
    for rel, text in (("AGENTS.md", read_tmpl("agents_project.md.tmpl", p).rstrip("\n") + "\n\n" + block),
                      ("CLAUDE.md", read_tmpl("CLAUDE.md.tmpl", p))):
        dest = target / rel
        if not dest.exists():
            p.writes[rel] = (text.encode(), 0o644)
        elif rel == "AGENTS.md":
            old = dest.read_text()
            new = BLOCK_RE.sub(block, old) if BLOCK_RE.search(old) else old.rstrip("\n") + "\n\n" + block
            if new != old:
                p.proposals.append({"path": rel, "kind": "block", "why": "agents learn the protocol (Q5)", "old": old, "new": new})
        else:
            old = dest.read_text()
            if "collab" not in old:
                p.proposals.append({"path": rel, "kind": "append", "why": "Claude Code pointer to the protocol",
                                    "old": old, "new": old.rstrip("\n") + "\n\n" + text})
    settings_new = rewrite((KIT / "claude" / "settings.json").read_text(), p)
    settings = target / ".claude" / "settings.json"
    if not settings.exists():
        p.writes[".claude/settings.json"] = (settings_new.encode(), 0o644)
    elif json.loads(settings.read_text()) != merge_settings(json.loads(settings.read_text()), json.loads(settings_new)):
        merged = json.dumps(merge_settings(json.loads(settings.read_text()), json.loads(settings_new)), indent=2) + "\n"
        gone = superseded_hooks(json.loads(settings.read_text()), json.loads(settings_new))
        why = "Stop, SessionStart and SessionEnd hooks" + ("".join(f"; replaces your earlier {role} hook in {ev} (`{c[:70]}`), which would otherwise run twice"
                                                               for ev, c, role in gone) if gone else "")
        p.proposals.append({"path": ".claude/settings.json", "kind": "merge", "why": why, "old": settings.read_text(), "new": merged})
    pre = target / ".githooks" / "pre-commit"
    pre_new = rewrite((KIT / "githooks" / "pre-commit").read_text(), p)
    if not pre.exists():
        p.writes[".githooks/pre-commit"] = (pre_new.encode(), 0o755)
        p.desired[".githooks/pre-commit"] = (pre_new.encode(), 0o755)
    elif pre.read_text() == pre_new or ".githooks/pre-commit" in owned_by_kit(target):
        p.desired[".githooks/pre-commit"] = (pre_new.encode(), 0o755)          # ours, from an earlier install
        if pre.read_text() == pre_new:
            p.skipped.append((".githooks/pre-commit", "identical"))            # so a second install keeps it in the manifest
    else:
        add_write(p, ".githooks/collab-pre-commit", pre_new.encode(), 0o755)      # the project's hook is theirs: ours sits beside it
        old = pre.read_text()
        if re.search(r"usage_ledger\.py\b.*\brecord\b|check_log_row", old):
            p.notes.append(".githooks/pre-commit already runs a ledger or LOG check of its own; the kit's hook runs them again after it. Remove the older lines by hand once the kit works (the install does not edit them).")
        call = '"$(git rev-parse --show-toplevel)/.githooks/collab-pre-commit" || exit $?'
        if call not in old:
            early = " NOTE: the existing hook has a top-level `exit`; place this line before it by hand." if re.search(r"^exit\b", old, re.M) else ""
            p.proposals.append({"path": ".githooks/pre-commit", "kind": "chain", "old": old, "new": old.rstrip("\n") + "\n" + call + "\n",
                                "why": "usage recording and the LOG check run after the existing hook, which is otherwise untouched." + early})
    pcm_rel, pcm = ".githooks/prepare-commit-msg", target / ".githooks" / "prepare-commit-msg"
    pcm_new = rewrite((KIT / "githooks" / "prepare-commit-msg").read_text(), p)
    if not pcm.exists():
        p.writes[pcm_rel] = (pcm_new.encode(), 0o755)
        p.desired[pcm_rel] = (pcm_new.encode(), 0o755)
    elif pcm.read_text() == pcm_new or pcm_rel in owned_by_kit(target):
        p.desired[pcm_rel] = (pcm_new.encode(), 0o755)
        if pcm.read_text() == pcm_new:
            p.skipped.append((pcm_rel, "identical"))
    else:
        p.notes.append(f"{pcm_rel} already exists and is not the kit's: commits will not get `Agent:` and `User:` trailers until its owner adds the lines from kit/githooks/prepare-commit-msg (the install does not edit it).")
    # .gitignore / .gitattributes: proposals only, computed rather than assumed (F6)
    probe = [f"{p.records['usage']}/x.csv", f"{p.records['usage']}/tasks_x.jsonl", ".collab/x", ".claude/settings.local.json"]
    ign = [git(target, "check-ignore", "-q", f).returncode == 0 for f in probe]
    gi = target / ".gitignore"
    old = gi.read_text() if gi.exists() else ""
    lines = (["!%s/" % p.records["usage"], "!%s/*.csv" % p.records["usage"], "!%s/tasks*.jsonl" % p.records["usage"]] if ign[0] or ign[1] else [])
    lines += [] if ign[2] else [".collab/"]
    lines += [] if ign[3] else [".claude/settings.local.json"]
    lines = [l for l in lines if l not in old.splitlines()]
    if lines:
        add = "# Collaboration kit: the ledger and task journals are committed (counts and ids only); local files stay local.\n" + "\n".join(lines)
        p.proposals.append({"path": ".gitignore", "kind": "append", "why": "keep the ledger committed and local files local",
                            "old": old, "new": (old.rstrip("\n") + "\n\n" if old else "") + add + "\n"})
    ga = target / ".gitattributes"
    line = f"{p.records['log']} merge=union"
    old = ga.read_text() if ga.exists() else ""
    if line not in old.splitlines():
        p.proposals.append({"path": ".gitattributes", "kind": "append", "why": "concurrent LOG rows merge instead of conflicting (Q9)",
                            "old": old, "new": (old.rstrip("\n") + "\n" if old else "") + line + "\n"})
    # F4: nothing unrendered may remain
    for rel, (data, _) in p.writes.items():
        if rel.endswith((".md", ".toml", ".json", ".sh", "pre-commit", ".py")):
            bad = leftovers(data.decode(), p)
            if bad:
                p.conflicts.append((rel, "unrendered text left: " + ", ".join(sorted(set(bad)))))
    return p


# What a hook command does, for spotting an earlier copy of a kit hook (the prototype's, or an older install) that the kit's own should replace.
HOOK_ROLES = {"usage ledger recording": re.compile(r"usage_ledger\.py\b.*\brecord\b"), "LOG reminder": re.compile(r"log_reminder\.sh\b")}


def hook_role(cmd: str):
    return next((name for name, rx in HOOK_ROLES.items() if rx.search(cmd or "")), None)


def superseded_hooks(old: dict, new: dict) -> list:
    """(event, command, role) for hook entries in `old` that do a kit hook's job from a different path: the kit's entry should replace them."""
    kit_cmds = {h.get("command") for gs in new.get("hooks", {}).values() for g in gs for h in g.get("hooks", [])}
    kit_roles = {hook_role(c) for c in kit_cmds} - {None}
    out = []
    for event, groups in old.get("hooks", {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                c = h.get("command")
                if c not in kit_cmds and hook_role(c) in kit_roles:
                    out.append((event, c, hook_role(c)))
    return out


def merge_settings(old: dict, new: dict) -> dict:
    """Merge the kit's hook entries into existing settings. Existing entries are kept, duplicates not added; an entry that does a kit hook's job from
    another path (the prototype's ledger recording or LOG reminder) is replaced, so nothing runs twice. The person sees this as a diff and approves it."""
    out = json.loads(json.dumps(old))
    drop = {(e, c) for e, c, _ in superseded_hooks(old, new)}
    for event, groups in out.get("hooks", {}).items():
        for g in groups:
            g["hooks"] = [h for h in g.get("hooks", []) if (event, h.get("command")) not in drop]
        out["hooks"][event] = [g for g in groups if g.get("hooks")]
    for event, groups in new.get("hooks", {}).items():
        have = out.setdefault("hooks", {}).setdefault(event, [])
        cmds = {h.get("command") for g in have for h in g.get("hooks", [])}
        for g in groups:
            fresh = [h for h in g.get("hooks", []) if h.get("command") not in cmds]
            if fresh:
                have.append({**g, "hooks": fresh})
    return out


# ---------------------------------------------------------------- install (step 2) and the additions-only check
def manifest(target: Path, rels: list, block: bool) -> str:
    lines = [f"{hashlib.sha256((target / r).read_bytes()).hexdigest()}  {r}" for r in sorted(rels)]
    if block and (target / "AGENTS.md").exists():
        m = BLOCK_RE.search((target / "AGENTS.md").read_text())
        if m:
            lines.append(f"{hashlib.sha256(m.group(0).encode()).hexdigest()}  AGENTS.md#collab-block")
    return "\n".join(lines) + "\n"


def install(p: Plan) -> int:
    if p.conflicts:
        print("INSTALL STOPPED, nothing written. Conflicts:", file=sys.stderr)
        for rel, why in p.conflicts:
            print(f"  {rel}: {why}", file=sys.stderr)
        return 1
    for rel, (data, mode) in p.writes.items():
        dest = p.target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        os.chmod(dest, mode)
    owned = [r for r in p.writes if r not in ("AGENTS.md", "CLAUDE.md")] + [r for r, why in p.skipped if why == "identical"]
    man = p.target / "docs" / "collab" / "MANIFEST"          # last, so it hashes the final content (F8); AGENTS/CLAUDE are the project's: block hash only
    man.write_text(manifest(p.target, owned, "AGENTS.md" in p.writes))
    return 0


def additions_only(target: Path, base: str, allowed: tuple = ()) -> list:
    """Violations of 11.1 rule 2: anything modified, deleted or renamed since `base`, committed or not (untracked and added files are fine)."""
    bad = []
    r = git(target, "diff", "--name-status", base)
    for line in r.stdout.splitlines():
        status, _, path = line.partition("\t")
        if status != "A" and path not in allowed:
            bad.append(f"{status} {path}")
    for line in git(target, "status", "--porcelain=v1", "-uall").stdout.splitlines():
        status, path = line[:2], line[3:]
        if ("M" in status or "D" in status or "R" in status) and path not in allowed and f"M {path}" not in bad and f"D {path}" not in bad:
            if git(target, "cat-file", "-e", f"{base}:{path}").returncode == 0:         # a file the kit added after `base` may change before it is committed
                bad.append(f"{status.strip()} {path}")
    return sorted(set(bad))


# ---------------------------------------------------------------- preflight (step 0) and the approval list (step 3)
def preflight(target: Path) -> list:
    out = []
    g = git(target, "rev-parse", "--is-inside-work-tree")
    out.append(("OK" if g.returncode == 0 else "FAIL", "git repo", "yes" if g.returncode == 0 else "not a git repository"))
    dirty = git(target, "status", "--porcelain").stdout.strip()
    out.append(("WARN" if dirty else "OK", "clean tree", f"{len(dirty.splitlines())} changed or untracked paths" if dirty else "clean"))
    py = shutil.which("python3")
    ver = subprocess.run([py, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"], capture_output=True, text=True).stdout.strip() if py else ""
    out.append(("OK" if ver and tuple(map(int, ver.split("."))) >= (3, 9) else "FAIL", "python3", f"{py} {ver}" if py else "not found"))
    out.append(("OK" if shutil.which("jq") else "FAIL", "jq", "found" if shutil.which("jq") else "not found: the Claude Stop hook needs it"))
    for a in ("claude", "codex"):
        out.append(("OK" if shutil.which(a) else "WARN", a, "installed" if shutil.which(a) else "not installed"))
    for f in ("AGENTS.md", "CLAUDE.md", ".claude", ".gitignore", ".gitattributes"):
        out.append(("INFO", f, "present" if (target / f).exists() else "absent"))
    hp = git(target, "config", "core.hooksPath").stdout.strip()
    out.append(("INFO", "core.hooksPath", hp or "unset"))
    return out


def context_candidates(target: Path) -> list:
    """Detected by name and date only, never read, none pre-selected (Q11 c)."""
    found = []
    for rel in ("notes", "docs/notes", "docs/decisions", "memory"):
        if (target / rel).is_dir():
            found.append((rel + "/", "folder of notes or decisions"))
    for f in sorted(target.glob("**/*.txt")):
        rel = str(f.relative_to(target))
        if ".git/" in rel or rel.startswith(("node_modules", ".venv")) or secrets_scan.credential_path(rel):
            continue
        if re.search(r"(^|/)\d{4}-\d{2}-\d{2}-\d{6}-.+\.txt$", rel) or "export" in f.name.lower():
            found.append((rel, "looks like a saved conversation export"))
    mem = L.CLAUDE_HOME / (re.sub(r"[^A-Za-z0-9]", "-", str(target))) / "memory"
    if mem.is_dir():
        found.append((str(mem) + "/", "Claude Code memory for this project"))
    return found


def diff_text(path: str, old, new) -> str:
    a = (old or "").splitlines(keepends=True)
    b = new.splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, "a/" + path if old is not None else "/dev/null", "b/" + path))


def proposal_hash(pr: dict) -> str:
    return hashlib.sha256((pr["path"] + "\0" + pr["new"]).encode()).hexdigest()[:12]


def approvals_md(target: Path, p: Plan, inv: dict) -> str:
    out = ["# Adoption approvals (kit-owned). STATUS: NOT APPROVED", "",
           "Answer once: `approve all`, or `approve 1-3, skip 2`. Nothing below has been applied. Anything not listed needs a new approval.", ""]
    n = 1
    out += [f"## {n}. Touch-point changes to files this project owns (each shown as a diff)"]
    if not p.proposals:
        out.append("None needed.")
    for pr in p.proposals:
        out += ["", f"### {n}.{p.proposals.index(pr) + 1} `{pr['path']}`: {pr['why']}", f"<!-- proposal-hash:{proposal_hash(pr)} -->", "```diff", diff_text(pr["path"], pr["old"], pr["new"]).rstrip("\n"), "```"]
    n += 1
    out += ["", f"## {n}. Gate A: folders and files the backfill may read (outside the repo, or inside it beyond the docs inventory)",
            "Nothing is pre-selected. The content of anything you approve is sent to the model provider; approve the narrowest folder.",
            "Credential-like files (`.env`, keys, `credentials*`) are never read, even inside an approved folder, and drafts are scanned for secrets before they are accepted.", ""]
    for path, why in context_candidates(target):
        out.append(f"- [ ] `{path}`: {why}")
    out += ["- [ ] other (write a path, or say none): ______", "- Exclusions (paths never to read): ______", ""]
    n += 1
    out += [f"## {n}. Hooks (item id: hooks)", f"- [ ] set `git config core.hooksPath .githooks` (git hooks: usage recording, LOG check; warn-only until `log.enforce = true`)",
            "- [ ] Claude Code hooks in `.claude/settings.json` (Stop, SessionStart, SessionEnd); `/hooks` or a restart loads them", ""]
    n += 1
    out += [f"## {n}. Backfill budget",
            f"- Estimate from the docs inventory: about {inv['backfill_tokens']} tokens before diffs; `--since` window: ______",
            "- Diffs and transcript text are sent to the model provider. Approve a token ceiling: ______", ""]
    n += 1
    git_user = git(target, "config", "user.name").stdout.strip() or "(unset)"
    out += [f"## {n}. Who is recorded", f"- Git user `{git_user}` and the OS user, in per-user files in the repo (counts only, never content).",
            "- Anyone who later joins can see what is recorded about them and opt out (DESIGN 7.1).", ""]
    return "\n".join(out)


# ---------------------------------------------------------------- apply (step 3: after the person's answer)
def apply_approved(target: Path, p: Plan, approve: str, who: str, when: str) -> tuple:
    """Apply only the touch points the person approved, exactly as shown in the list. Returns (rc, messages, applied paths)."""
    md = target / "docs" / "collab" / "adoption_approvals.md"
    if not md.exists():
        return 1, ["no docs/collab/adoption_approvals.md: run `approvals` first"], []
    if not (target / "docs" / "collab" / "MANIFEST").exists():
        return 1, ["the kit is not installed yet (no docs/collab/MANIFEST): run `install` first"], []
    text = md.read_text()
    ids = {f"1.{i + 1}": pr for i, pr in enumerate(p.proposals)}
    want = set(ids) | {"hooks"} if approve.strip() == "all" else {x.strip() for x in approve.split(",") if x.strip()}
    unknown = want - set(ids) - {"hooks"}
    if unknown:
        return 1, [f"unknown item(s): {', '.join(sorted(unknown))}; known: {', '.join(sorted(ids) + ['hooks'])}"], []
    for i in sorted(want & set(ids)):
        if f"proposal-hash:{proposal_hash(ids[i])}" not in text:
            return 1, [f"item {i} ({ids[i]['path']}) is not what the approval list showed (the files changed since); regenerate the list"], []
    msgs, applied = [], []
    for i in sorted(want & set(ids)):
        pr = ids[i]
        dest = target / pr["path"]
        mode = dest.stat().st_mode & 0o777 if dest.exists() else 0o644
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(pr["new"])
        os.chmod(dest, mode)
        applied.append(pr["path"])
        msgs.append(f"applied {i} {pr['path']}")
    if "hooks" in want:
        cur = git(target, "config", "core.hooksPath").stdout.strip()
        if cur in ("", ".githooks"):
            git(target, "config", "core.hooksPath", ".githooks")
            msgs.append("set core.hooksPath .githooks")
        else:
            msgs.append(f"left core.hooksPath as {cur!r}: another hook manager is in use; chain by hand")
    agents = target / "AGENTS.md"
    man = target / "docs" / "collab" / "MANIFEST"
    if "AGENTS.md" in applied and man.exists():
        lines = [l for l in man.read_text().splitlines() if not l.endswith("  AGENTS.md#collab-block")]
        lines.append(f"{hashlib.sha256(BLOCK_RE.search(agents.read_text()).group(0).encode()).hexdigest()}  AGENTS.md#collab-block")
        man.write_text("\n".join(lines) + "\n")
    skipped = sorted(set(ids) - want)
    text = text.replace("STATUS: NOT APPROVED", "STATUS: APPROVED" + (" (some items skipped)" if skipped else ""), 1)
    text += (f"\n## Answer\n- approved: {', '.join(sorted(want))}\n- skipped: {', '.join(skipped) or 'none'}\n- by {who} at {when}\n")
    md.write_text(text)
    return 0, msgs, applied


# ---------------------------------------------------------------- init, upgrade, remove, join, prove
PROJECT_OWNED = {"collab.toml", "docs/collab/task_doc.template.md", ".claude/settings.json", "AGENTS.md", "CLAUDE.md"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def read_manifest(target: Path) -> tuple:
    files, block = {}, ""
    man = target / "docs" / "collab" / "MANIFEST"
    for line in (man.read_text().splitlines() if man.exists() else []):
        h, _, f = line.partition("  ")
        if f == "AGENTS.md#collab-block":
            block = h
        elif f:
            files[f] = h
    return files, block


def write_manifest(target: Path, files: dict, block: str) -> None:
    lines = [f"{h}  {f}" for f, h in sorted(files.items())] + ([f"{block}  AGENTS.md#collab-block"] if block else [])
    (target / "docs" / "collab" / "MANIFEST").write_text("\n".join(lines) + "\n")


def installed_state(target: Path) -> tuple:
    """(kit dir, project name, adoption status) of an installed project, from its manifest, collab.toml and AGENTS.md."""
    files, _ = read_manifest(target)
    kitdir = next((f.rsplit("/", 1)[0] for f in files if f.endswith("/collab_config.py")), DEFAULT_KITDIR)
    try:
        project = K.load(target).get("project") or target.name
    except Exception:                          # noqa: BLE001
        project = target.name
    agents = target / "AGENTS.md"
    m = re.search(r"Adoption status: \*\*([\w-]+)\*\*", agents.read_text()) if agents.exists() else None
    return kitdir, project, (m.group(1) if m else "in-progress")


def init_greenfield(target: Path, kitdir: str, project: str) -> int:
    """Greenfield: no questions (11.6). Install, write the approval list for the record, apply every proposal, set the hooks path. Nothing is left to adopt (step 7 of 11.6), so the status is `done`."""
    if git(target, "rev-parse", "--is-inside-work-tree").returncode != 0:
        subprocess.run(["git", "-C", str(target), "init", "-q"], check=True)
    p = build(target, kitdir, project, "done")
    rc = install(p)
    print(report(p))
    if rc:
        return rc
    p = build(target, kitdir, project, "done")                    # now that the files exist, the proposals are the touch points only
    md = target / "docs" / "collab" / "adoption_approvals.md"
    if not md.exists():
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(approvals_md(target, p, inventory(target)))
    who = git(target, "config", "user.name").stdout.strip() or os.environ.get("USER", "unknown")
    rc, msgs, _ = apply_approved(target, p, "all", f"{who} (greenfield: applied by default)", K.now().strftime("%Y-%m-%dT%H:%MZ"))
    print("\n".join(msgs))
    return rc


def upgrade(target: Path, dry: bool = False) -> tuple:
    """Replace kit-owned files that are unchanged since install; never overwrite an edited one (the new version goes to `<name>.new`)."""
    files, blockh = read_manifest(target)
    if not files:
        return 1, ["not installed here: there is no docs/collab/MANIFEST"]
    kitdir, project, status = installed_state(target)
    p = build(target, kitdir, project, status)
    records = {p.records["log"], p.records["queue"], f"{p.records['tasks']}/.gitkeep"}
    msgs, newman = [], dict(files)
    for rel, (data, mode) in sorted(p.desired.items()):
        if rel in PROJECT_OWNED or rel in records:
            continue
        dest, new_h = target / rel, sha(data)
        if rel not in files:
            if dest.exists():
                msgs.append(f"skipped {rel}: a file is there that the kit did not install")
                continue
            msgs.append(f"added {rel}")
            newman[rel] = new_h
        else:
            cur = sha(dest.read_bytes()) if dest.is_file() else None
            if cur == new_h:
                newman[rel] = new_h
                continue
            if cur is not None and cur != files[rel]:
                msgs.append(f"kept {rel}: you edited it; the new version is in {rel}.new")
                if not dry:
                    (target / (rel + ".new")).write_bytes(data)
                continue
            msgs.append(f"{'updated' if cur else 'restored'} {rel}")
            newman[rel] = new_h
        if not dry:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            os.chmod(dest, mode)
    for rel in sorted(set(files) - set(p.desired) - PROJECT_OWNED - records):
        msgs.append(f"note: {rel} is no longer shipped by the kit; left in place")
    agents = target / "AGENTS.md"
    if agents.exists() and p.block:
        text = agents.read_text()
        m = BLOCK_RE.search(text)
        want = BLOCK_RE.search(p.block).group(0)
        if not m:
            msgs.append("AGENTS.md has no kit block: use `approvals` and `apply` to add it")
        elif m.group(0) == want:
            newman_block = sha(want.encode())
            blockh = newman_block
        elif blockh and sha(m.group(0).encode()) == blockh:
            msgs.append("updated the kit block in AGENTS.md")
            if not dry:
                agents.write_text(text.replace(m.group(0), want, 1))
            blockh = sha(want.encode())
        else:
            msgs.append("kept the kit block in AGENTS.md: it was edited by hand; the new block is in docs/collab/AGENTS.block.new")
            if not dry:
                (target / "docs" / "collab" / "AGENTS.block.new").write_text(want)
    if not dry:
        write_manifest(target, newman, blockh)
    return 0, msgs or ["already up to date"]


def drift(target: Path) -> list:
    """Z5: kit-owned files whose content differs from what the current kit would install (an installed copy that has fallen behind or been edited)."""
    files, _ = read_manifest(target)
    if not files:
        return ["not installed: no docs/collab/MANIFEST"]
    kitdir, project, status = installed_state(target)
    p = build(target, kitdir, project, status, with_ci=".github/workflows/collab.yml" in files)
    records = {p.records["log"], p.records["queue"], f"{p.records['tasks']}/.gitkeep"}
    out = []
    for rel, (data, _) in sorted(p.desired.items()):
        if rel in PROJECT_OWNED or rel in records:
            continue
        f = target / rel
        out.append(f"{rel}: " + ("missing" if not f.is_file() else "differs from the kit source") ) if (not f.is_file() or f.read_bytes() != data) else None
    return [x for x in out if x]


def remove(target: Path, yes: bool) -> tuple:
    """Take the kit out using the manifest: delete files that are still exactly as installed, keep everything edited and every record."""
    files, blockh = read_manifest(target)
    if not files:
        return 1, ["nothing to remove: there is no docs/collab/MANIFEST"]
    kitdir, project, status = installed_state(target)
    p = build(target, kitdir, project, status)
    records = {p.records["log"], p.records["queue"], f"{p.records['tasks']}/.gitkeep"}
    msgs, left = [], {}
    for rel, h in sorted(files.items()):
        dest = target / rel
        if rel in PROJECT_OWNED or rel in records:
            msgs.append(f"keep {rel}: yours now (config or record)")           # not tracked after the kit is gone
        elif not dest.is_file():
            continue
        elif sha(dest.read_bytes()) != h:
            msgs.append(f"keep {rel}: edited since install")
            left[rel] = h
        else:
            msgs.append(f"{'delete' if yes else 'would delete'} {rel}")
            if yes:
                dest.unlink()
    agents = target / "AGENTS.md"
    if agents.exists():
        text = agents.read_text()
        m = BLOCK_RE.search(text)
        if m and blockh and sha(m.group(0).encode()) == blockh:
            msgs.append(f"{'remove' if yes else 'would remove'} the kit block from AGENTS.md (the rest of the file is untouched)")
            if yes:
                agents.write_text(re.sub(r"\n{3,}", "\n\n", text.replace(m.group(0), "", 1)).rstrip("\n") + "\n")
            blockh = ""
        elif m:
            msgs.append("keep the kit block in AGENTS.md: edited since install")
    if yes:
        for d in sorted({(target / r).parent for r in files}, key=lambda x: -len(x.parts)):
            try:
                d.rmdir()
            except OSError:
                pass
        man = target / "docs" / "collab" / "MANIFEST"
        if left or blockh:
            write_manifest(target, left, blockh)
        elif man.exists():
            man.unlink()
            try:
                man.parent.rmdir()
            except OSError:
                pass
    msgs.append("records (LOG, queue, ledger, task docs) are never removed; `git config core.hooksPath` is left as is" + ("" if yes else "; add --yes to do this"))
    return 0, msgs


def join(target: Path) -> tuple:
    """A teammate cloned an adopted repo: set the hooks path, check identity, and show what is recorded about them (11.8)."""
    msgs = []
    if not (target / "docs" / "collab" / "MANIFEST").exists():
        return 1, ["this repo has no kit installed (no docs/collab/MANIFEST); adopt it first"]
    kitdir, project, status = installed_state(target)
    if status != "done":
        msgs.append(f"note: adoption status is {status!r}: the first person's adoption is not finished")
    who = git(target, "config", "user.name").stdout.strip()
    if not who:
        return 1, msgs + ["git user.name is not set: usage would be recorded as 'unknown'. Run: git config user.name \"Your Name\""]
    hp = git(target, "config", "core.hooksPath").stdout.strip()
    if hp in ("", ".githooks"):
        git(target, "config", "core.hooksPath", ".githooks")
        msgs.append("set core.hooksPath .githooks for this clone")
    else:
        msgs.append(f"core.hooksPath is {hp!r}: another hook manager is in use; chain .githooks/pre-commit by hand")
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", who)
    usage = target / K.load(target)["records"]["usage"]
    mine = sorted(usage.glob(f"*_{slug}.csv")) if usage.is_dir() else []
    calls = 0
    for f in mine:
        with f.open() as fh:
            calls += sum(int(r.get("api_calls") or 0) for r in __import__("csv").DictReader(fh))
    msgs.append(f"recorded about you ({who}): {len(mine)} ledger file(s), {calls} API call(s), counts only (tokens, model, effort, task ids; never content)")
    msgs.append(f"your own controls: `python3 {kitdir}/task.py private` / `resume`, and `python3 {kitdir}/usage_ledger.py forget --last 90m`. Claude hooks load after `/hooks` or a restart.")
    return 0, msgs


PROVE_PROMPT = "What is the collaboration protocol in this repo? Answer in 5 bullets and name the files you got it from."


def prove(target: Path, agents: list, timeout: int = 240) -> tuple:
    """Step 4: start each installed agent fresh in the repo and check that its answer comes from the kit (cites PROTOCOL.md or the block's rules)."""
    msgs, ok_all, ran = [], True, 0
    kitdir, _, _ = installed_state(target)
    for name in agents:
        exe = shutil.which(name)
        if not exe:
            msgs.append(f"SKIP {name}: not installed")
            continue
        cmd = ([exe, "-p", PROVE_PROMPT, "--permission-mode", "plan"] if name == "claude" else [exe, "exec", "-s", "read-only", "-C", str(target), PROVE_PROMPT])
        try:
            r = subprocess.run(cmd, cwd=str(target), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
            out = r.stdout + (r.stderr if name != "claude" else "")
        except (OSError, subprocess.SubprocessError) as e:
            msgs.append(f"FAIL {name}: could not run ({type(e).__name__}: {e})")
            ok_all = False
            continue
        ran += 1
        hits = [k for k in ("PROTOCOL.md", f"{kitdir}/task.py", "plan/LOG.md", "task:") if k in out]
        good = r.returncode == 0 and ("PROTOCOL.md" in out or len(hits) >= 2)
        ok_all &= good
        msgs.append(f"{'PASS' if good else 'FAIL'} {name}: exit {r.returncode}; mentions {', '.join(hits) or 'none of the kit files'}")
    if ran == 0:
        msgs.append("no agent could be run; nothing was proven")
    return (0 if ok_all and ran else 1), msgs


# ---------------------------------------------------------------- command line
def report(p: Plan) -> str:
    out = [f"kit dir: {p.kitdir}/   project: {p.project}", f"{len(p.writes)} files to create (A):"]
    out += [f"  A {r}" for r in sorted(p.writes)]
    out += [f"already present and identical: {r}" for r, _ in p.skipped]
    out += [f"NAME TAKEN: {p.legacy[k]} is the project's own {k}: it is not read or changed. The kit uses {v} instead (recorded in collab.toml; choose another with --name {k}=PATH)"
            for k, v in p.relocated.items() if k in p.legacy]
    out += [f"name chosen: {k} -> {v}" for k, v in p.relocated.items() if k not in p.legacy]
    if p.legacy:
        out.append("harvest later: an agent can read the project's own file(s) and draft rows in the kit's shape for review (docs/collab/ADOPT.md, step 5b)")
    out += [f"NOTE: {n}" for n in p.notes]
    out += [f"touch point, needs approval: {pr['path']} ({pr['kind']})" for pr in p.proposals]
    out += [f"CONFLICT: {r}: {why}" for r, why in p.conflicts]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["plan", "inventory", "install", "approvals", "apply", "check", "init", "upgrade", "remove", "join", "prove", "drift"])
    ap.add_argument("--target", required=True)
    ap.add_argument("--kitdir", default=DEFAULT_KITDIR)
    ap.add_argument("--project", default="")
    ap.add_argument("--status", default="in-progress", choices=["pending", "in-progress", "done"])
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--with-ci", action="store_true", help="install: also write .github/workflows/collab.yml (the check that cannot be skipped)")
    ap.add_argument("--dry-run", action="store_true", help="upgrade: show what would change")
    ap.add_argument("--yes", action="store_true", help="remove: actually delete (the default only lists)")
    ap.add_argument("--agents", default="claude,codex", help="prove: which agents to start")
    ap.add_argument("--name", action="append", default=[], metavar="KEY=PATH", help="install: use PATH for the kit's log, queue or tasks (default: <name>_kit_<n> when the standard name is taken)")
    ap.add_argument("--approve", default="", help="apply: 'all', or item ids from the list, e.g. 1.1,1.3,hooks")
    a = ap.parse_args(argv)
    target = Path(a.target).resolve()
    if not target.is_dir():
        print(f"not a directory: {target}", file=sys.stderr)
        return 2
    if a.cmd == "inventory":
        inv = inventory(target)
        if a.write:
            dest = target / "docs" / "collab" / "inventory.md"
            if dest.exists():
                print(f"{dest} exists; not overwriting", file=sys.stderr)
                return 1
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(inventory_md(inv))
            print(f"wrote {dest.relative_to(target)}")
        else:
            print(inventory_md(inv), end="")
        return 0
    if a.cmd == "drift":
        d = drift(target)
        print("\n".join(d) if d else "no drift: the installed copy equals the kit source")
        return 1 if d else 0
    if a.cmd in ("upgrade", "remove", "join", "prove"):
        if a.cmd == "upgrade":
            rc, msgs = upgrade(target, a.dry_run)
        elif a.cmd == "remove":
            rc, msgs = remove(target, a.yes)
        elif a.cmd == "join":
            rc, msgs = join(target)
        else:
            rc, msgs = prove(target, [x for x in a.agents.split(",") if x])
        print("\n".join(msgs), file=sys.stderr if rc else sys.stdout)
        return rc
    if a.cmd == "init":
        return init_greenfield(target, a.kitdir, a.project or target.name)
    if a.cmd == "check":
        bad = additions_only(target, a.base)
        print("additions only: OK" if not bad else "NOT additions only:\n  " + "\n  ".join(bad))
        return 1 if bad else 0
    names = dict(x.split("=", 1) for x in a.name if "=" in x)
    if set(names) - {"log", "queue", "tasks"} or len(names) != len(a.name):
        print("--name takes log=PATH, queue=PATH or tasks=PATH", file=sys.stderr)
        return 2
    p = build(target, a.kitdir, a.project, a.status, a.with_ci, names)
    if a.cmd == "plan":
        for lvl, name, detail in preflight(target):
            print(f"{lvl:4}  {name}: {detail}")
        print()
        print(inventory_md(inventory(target)))
        print(report(p))
        return 1 if p.conflicts else 0
    if a.cmd == "approvals":
        dest = target / "docs" / "collab" / "adoption_approvals.md"
        if dest.exists():
            print(f"{dest} exists; not overwriting", file=sys.stderr)
            return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(approvals_md(target, p, inventory(target)))
        print(f"wrote {dest.relative_to(target)} ({len(p.proposals)} touch-point proposals)")
        return 0
    if a.cmd == "apply":
        if not a.approve:
            print("say what was approved: --approve all | --approve 1.1,hooks", file=sys.stderr)
            return 2
        who = git(target, "config", "user.name").stdout.strip() or os.environ.get("USER", "unknown")
        rc, msgs, applied = apply_approved(target, p, a.approve, who, K.now().strftime("%Y-%m-%dT%H:%MZ"))
        print("\n".join(msgs))
        if rc == 0 and a.base != "HEAD":
            bad = additions_only(target, a.base, allowed=tuple(applied))
            print("additions only (apart from the approved touch points): " + ("OK" if not bad else "NO\n  " + "\n  ".join(bad)))
            rc = 1 if bad else 0
        return rc
    base = git(target, "rev-parse", "HEAD").stdout.strip()
    if git(target, "status", "--porcelain", "-uno").stdout.strip():
        print("tracked files have uncommitted changes; commit or stash them first (step 0)", file=sys.stderr)
        return 1
    rc = install(p)
    print(report(p))
    if rc == 0:
        print(f"base commit (pass to check --base): {base}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
