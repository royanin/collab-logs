#!/usr/bin/env python3
"""Agent-neutral check: if a production write happened today, the LOG must have a row starting "| <today> ".

    python3 tools/check_log_row.py [project root] [--staged] [--today YYYY-MM-DD]

What counts as a production write is project configuration (`[production_write]` in collab.toml): glob patterns relative
to the project root (with {today}), and/or a `command` whose exit code 0 means "a write happened". With neither set the
check does nothing. --staged reads the index copy of the LOG (for a pre-commit hook).
Exit codes: 0 = fine (silent); 1 = a problem, with the message on stdout; 2 = the check itself could not run (reason on stderr). A caller
must treat anything else, or exit 1 with no message, as a crash, never as an empty warning. A missing LOG is fine (an unadopted repo)."""
from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402


def write_evidence(root: Path, cfg: dict, today: str) -> str:
    """What shows a production write today: the first matching path or the command, else ''."""
    pw = cfg["production_write"]
    for pat in pw.get("globs", []):
        hits = sorted(glob.glob(os.path.join(root, pat.replace("{today}", today))))
        if hits:
            return os.path.relpath(hits[0], root)
    cmd = pw.get("command", "")
    if cmd and subprocess.run(cmd, shell=True, cwd=root, env={**os.environ, "COLLAB_TODAY": today},
                              capture_output=True).returncode == 0:
        return f"`{cmd}`"
    return ""


def log_text(root: Path, cfg: dict, staged: bool) -> str | None:
    rel = cfg["records"]["log"]
    if staged:
        r = subprocess.run(["git", "-C", str(root), "show", f":{rel}"], capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None
    p = root / rel
    return p.read_text() if p.exists() else None


def check(root: Path, cfg: dict, today: str, staged: bool = False) -> str:
    """'' when fine, else the message to show."""
    text = log_text(root, cfg, staged)
    if text is None:
        return ""
    ev = write_evidence(root, cfg, today)
    if not ev or re.search(rf"^\| {re.escape(today)} ", text, re.M):
        return ""
    log, rev = cfg["records"]["log"], cfg["records"]["reviews"]
    return (f"A production write happened today ({today}: {ev}) but {log} has no row starting \"| {today} \". Append one row "
            f"(~{cfg['log']['row_max_chars']} chars, detail in {rev}/, pointer cell with task:<slug>) and update the matching "
            f"row in {cfg['records']['queue']}.")


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    staged = "--staged" in a
    today = date.today().isoformat()
    if "--today" in a:
        today = a[a.index("--today") + 1]
        del a[a.index("--today"):a.index("--today") + 2]
    pos = [x for x in a if not x.startswith("--")]
    try:
        root = Path(pos[0]).resolve() if pos else K.find_root()
        msg = check(root, K.load(root), today, staged)
    except Exception as e:                    # noqa: BLE001
        print(f"collab check could not run: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if msg:
        print(msg)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
