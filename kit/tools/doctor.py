#!/usr/bin/env python3
"""Health check for the collaboration kit in this project.

    python3 tools/doctor.py        # prints OK / WARN / FAIL lines; exit 1 if anything FAILs

The question it answers first: will the hooks actually work? Hooks run `python3` from the PATH of whoever commits or runs the agent,
which is not always the Python you are using now, and a hook that fails must not fail silently."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
import collab_config as K  # noqa: E402


# Files the project owns after install; adopt.py has the same set (a test keeps the two equal).
PROJECT_OWNED = {"collab.toml", "docs/collab/task_doc.template.md", ".claude/settings.json", "AGENTS.md", "CLAUDE.md"}

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def checks(root: Path) -> list:
    out = []

    def add(level, name, detail):
        out.append((level, name, detail))

    # 1. the interpreter the hooks will use
    py = shutil.which("python3")
    if not py:
        add("FAIL", "python3", "not found on PATH: hooks cannot run")
    else:
        r = run([py, "-c", f"import sys; sys.path.insert(0, {str(KIT)!r}); import usage_common, usage_ledger, check_log_row; "
                           "print('%d.%d' % sys.version_info[:2])"])
        if r.returncode:
            add("FAIL", "python3", f"{py} cannot import the kit: {(r.stderr.strip().splitlines() or ['?'])[-1]}")
        else:
            v = r.stdout.strip()
            lvl = "WARN" if tuple(map(int, v.split("."))) < (3, 11) else "OK"
            add(lvl, "python3", f"{py} is {v}" + (" (older than 3.11: using the built-in TOML reader)" if lvl == "WARN" else ""))
    if py and os.path.realpath(py) != os.path.realpath(sys.executable):
        add("WARN", "python3", f"this check runs under {sys.executable}, but hooks will use {py}")
    # 2. config
    try:
        cfg = K.load(root)
        add("OK", "collab.toml", "parses" if (root / "collab.toml").exists() else "absent: defaults in use")
    except Exception as e:                    # noqa: BLE001
        cfg = K.load(Path("/nonexistent"))
        add("FAIL", "collab.toml", str(e))
    # 3. tools the hooks need
    settings = root / ".claude" / "settings.json"
    if settings.exists():
        try:
            json.loads(settings.read_text())
            add("OK", ".claude/settings.json", "valid JSON")
        except ValueError as e:
            add("FAIL", ".claude/settings.json", f"invalid JSON: {e}")
        if not shutil.which("jq"):
            add("FAIL", "jq", "not found: the Claude Stop hook needs it")
    # 4. git hooks
    r = run(["git", "-C", str(root), "config", "core.hooksPath"])
    hp = r.stdout.strip()
    if hp != ".githooks":
        add("WARN", "git hooks", f"core.hooksPath is {hp or 'unset'}; run: git config core.hooksPath .githooks")
    else:
        pc = root / ".githooks" / "pre-commit"
        add("OK" if pc.exists() and os.access(pc, os.X_OK) else "FAIL", "git hooks", "pre-commit present and executable" if pc.exists() and os.access(pc, os.X_OK) else "pre-commit missing or not executable")
    # 5. ledger location is committed, not ignored
    usage = cfg["records"]["usage"]
    r = run(["git", "-C", str(root), "check-ignore", "-q", f"{usage}/x.csv"])
    add("FAIL" if r.returncode == 0 else "OK", "ledger path", f"{usage}/ is ignored by git: the ledger would never be committed" if r.returncode == 0 else f"{usage}/ is not ignored")
    # 6. earlier hook failures
    log = root / ".collab" / "hook_errors.log"
    if log.exists() and log.read_text().strip():
        lines = log.read_text().strip().splitlines()
        add("WARN", "hook errors", f"{len(lines)} recorded in .collab/hook_errors.log; last: {lines[-1][:160]}")
    else:
        add("OK", "hook errors", "none recorded")
    # 7. agent transcript folders
    for agent, p in (("claude", Path.home() / ".claude" / "projects"), ("codex", Path.home() / ".codex" / "sessions")):
        if agent in cfg["agents"]["enabled"]:
            add("OK" if p.is_dir() else "WARN", f"{agent} transcripts", str(p) + ("" if p.is_dir() else " not found: nothing to record yet"))
    # 7b. transcripts not yet recorded that are getting old (agents delete their transcripts after a while)
    try:
        import usage_ledger as L
        warn = int(cfg.get("usage", {}).get("expiry_warn_days", 20))
        now = time.time()
        aged = sorted(((now - p.stat().st_mtime) / 86400, a) for a, p in L.sweep_paths(L.watermarks()))
        old = [x for x in aged if x[0] >= warn]
        if old:
            add("WARN", "transcript expiry", f"{len(old)} unrecorded transcript(s) are {old[-1][0]:.0f} days old or more (agents may delete theirs after "
                f"about 30 days); record them now: python3 {KIT.name}/usage_ledger.py record --sweep")
        else:
            add("OK", "transcript expiry", f"{len(aged)} unrecorded transcript(s), none older than {warn} days")
    except Exception as e:                    # noqa: BLE001
        add("WARN", "transcript expiry", f"could not check: {e}")
    # 7c. the LOG itself
    try:
        import lint_log
        log = root / cfg["records"]["log"]
        if log.is_file():
            probs = lint_log.lint(log.read_text().splitlines(), int(cfg["log"]["row_max_chars"]))
            add("WARN" if probs else "OK", "LOG lint", f"{len(probs)} problem(s); first: line {probs[0][0]}: {probs[0][1]}" if probs else "rows are well-formed")
    except Exception as e:                    # noqa: BLE001
        add("WARN", "LOG lint", f"could not check: {e}")
    # 7c2. who wrote the LOG rows (only for a LOG whose header has a `By` column)
    try:
        log = root / cfg["records"]["log"]
        text = log.read_text() if log.is_file() else ""
        if re.search(r"^\|\s*Date\s*\|.*\|\s*By\s*\|?\s*$", text, re.I | re.M):
            import lint_log
            body = [lint_log.cells(l) for l in text.splitlines() if re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", l)]
            none = sum(1 for c in body if len(c) < 5 or not c[4])
            unk = sum(1 for c in body if len(c) >= 5 and c[4].lower().startswith("unknown"))
            add("WARN" if none or unk else "OK", "LOG provenance", f"{len(body)} row(s): {none} with no `by`, {unk} unknown" + ("; add rows with log_row.py so the agent, model and person are filled in" if none or unk else "; each says who wrote it"))
    except Exception as e:                    # noqa: BLE001
        add("WARN", "LOG provenance", f"could not check: {e}")
    # 7c3. a row's `by` against the `Agent:` trailer of the commit that added it (a commit by a person, or with no trailer, proves nothing: Codex's sandbox cannot commit)
    try:
        log_rel = cfg["records"]["log"]
        text = (root / log_rel).read_text() if (root / log_rel).is_file() else ""
        if re.search(r"^\|\s*Date\s*\|.*\|\s*By\s*\|?\s*$", text, re.I | re.M):
            import lint_log
            rows = [l for l in text.splitlines() if re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", l)][-40:]
            checked, bad = 0, []
            for l in rows:
                c = lint_log.cells(l)
                if len(c) < 5 or not c[4]:
                    continue
                r = subprocess.run(["git", "log", "-S" + l, "--format=%(trailers:key=Agent,valueonly,separator=%x2C)", "--", log_rel], cwd=root, capture_output=True, text=True, timeout=30)
                trailers = [t.strip() for t in r.stdout.splitlines() if t.strip()]
                if r.returncode != 0 or not trailers:
                    continue
                said, by = trailers[-1], c[4].split("·")[0].strip()          # the oldest commit that touched this row's text is the last line
                if "/" not in said:
                    continue
                checked += 1
                if said != by:
                    bad.append(f"{c[0]} {c[1]}: row says {by}, commit says {said}")
            if checked:
                add("WARN" if bad else "OK", "LOG row vs commit", f"{len(bad)} of {checked} agent-signed commit(s) disagree with their row" + (f"; first: {bad[0]}" if bad else ""))
    except Exception as e:                    # noqa: BLE001
        add("WARN", "LOG row vs commit", f"could not check: {e}")
    # 7c4. the links between task docs and LOG rows (one task id per doc, every pointer resolves, every closed task has a row)
    try:
        import lint_log
        tdir = root / cfg["records"]["tasks"]
        log = root / cfg["records"]["log"]
        if tdir.is_dir() and log.is_file():
            ids: dict = {}
            closed = set()
            for f in sorted(tdir.glob("*.md")):
                head = f.read_text(errors="replace")[:800]
                if not head.startswith("---"):
                    continue
                m = re.search(r"^task:\s*(\S+)", head, re.M)
                st = re.search(r"^status:\s*(\S+)", head, re.M)
                tid = m.group(1) if m else f.stem
                ids.setdefault(tid, []).append(f.name)
                if st and st.group(1) in ("done", "abandoned", "superseded"):
                    closed.add(tid)
            pointed = set()
            for l in log.read_text().splitlines():
                if re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", l):
                    c = lint_log.cells(l)
                    mm = re.match(r"task:(\S+)", c[3]) if len(c) > 3 else None
                    if mm:
                        pointed.add(mm.group(1))
            stems = {f.stem for f in tdir.glob("*.md")}
            dup = sorted(k for k, v in ids.items() if len(v) > 1)
            missing = sorted(p for p in pointed if p not in ids and p not in stems)
            unlogged = sorted(t for t in closed if t not in pointed)
            bits = [f"{len(ids)} task doc(s)"]
            if dup:
                bits.append("same task id in several docs: " + ", ".join(dup[:5]))
            if missing:
                bits.append("LOG pointer(s) with no task doc: " + ", ".join(missing[:5]))
            if unlogged:
                bits.append("closed task(s) with no LOG row: " + ", ".join(unlogged[:5]))
            add("WARN" if (dup or missing or unlogged) else "OK", "task records", "; ".join(bits))
    except Exception as e:                    # noqa: BLE001
        add("WARN", "task records", f"could not check: {e}")
    # 7d. the project's own files that kept the standard names (the kit never reads them itself; an agent harvests them on request)
    legacy = {k: v for k, v in cfg.get("legacy", {}).items() if isinstance(v, str)}
    if legacy:
        done = cfg.get("legacy", {}).get("harvested", [])
        todo = [f"{k}: {v}" for k, v in legacy.items() if k not in done and (root / v).exists()]
        add("OK", "legacy records", ("not harvested yet (docs/collab/ADOPT.md, step 5b; then list the key in [legacy] harvested): " + "; ".join(todo)) if todo
            else "the project's own " + ", ".join(legacy) + " kept; harvest done or the file is gone")
    # 8. kit-owned files edited by hand (the project's own records and the files it owns are meant to change: not listed)
    man = root / "docs" / "collab" / "MANIFEST"
    if man.exists():
        bad = []
        mine = PROJECT_OWNED | {cfg["records"]["log"], cfg["records"]["queue"], f"{cfg['records']['tasks']}/.gitkeep"}
        for line in man.read_text().splitlines():
            h, _, f = line.partition("  ")
            if f and "#" not in f and f not in mine and (root / f).exists() and hashlib.sha256((root / f).read_bytes()).hexdigest() != h:
                bad.append(f)
        add("WARN" if bad else "OK", "kit files", ("edited since install: " + ", ".join(bad)) if bad else "unchanged since install")
    return out


def main(argv=None) -> int:
    root = K.find_root()
    res = checks(root)
    for lvl, name, detail in res:
        print(f"{lvl:4}  {name}: {detail}")
    return 1 if any(l == "FAIL" for l, _, _ in res) else 0


if __name__ == "__main__":
    sys.exit(main())
