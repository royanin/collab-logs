#!/usr/bin/env python3
"""Drift report: is the project keeping its records? (DESIGN 11.9 gap 1.) Read-only.

    python3 tools/status.py [--days 14] [--strict]       # --strict: exit 1 on any WARN (for CI)

Checks: adoption status; commits in the last N days that have no LOG row dated that day; the share of recorded API calls that are
`unassigned`; open task docs (planned or in-progress) with no commit for `status.stale_task_days`; record files modified but uncommitted for
`status.uncommitted_hours`; LOG lint problems. Counts and file names only."""
from __future__ import annotations

import csv
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backfill  # noqa: E402
import collab_config as K  # noqa: E402
import lint_log  # noqa: E402


def log_days(text: str) -> set:
    days = set()
    for line in text.splitlines():
        m = re.match(r"^\|\s*(\d{4}-\d{2}-)(\d{2})(?:/(\d{2}))?", line)
        if m:
            days.add(m.group(1) + m.group(2))
            if m.group(3):
                days.add(m.group(1) + m.group(3))
    return days


def checks(root: Path, days: int = 14) -> list:
    cfg = K.load(root)
    rec = cfg["records"]
    out = []

    def add(level, name, detail):
        out.append((level, name, detail))

    agents = root / "AGENTS.md"
    m = re.search(r"Adoption status: \*\*([\w-]+)\*\*", agents.read_text()) if agents.exists() else None
    if m:
        add("OK" if m.group(1) == "done" else "WARN", "adoption", m.group(1))
    else:
        add("WARN", "adoption", "no kit block in AGENTS.md")
    log = root / rec["log"]
    have = log_days(log.read_text()) if log.is_file() else set()
    records = {rec["log"], rec["queue"], rec["usage"]}
    try:
        cs = [c for c in backfill.commits(root, since=f"{days} days ago")
              if not c["files"] or any(not any(f == r or f.startswith(r.rstrip("/") + "/") for r in records) for f in c["files"])]
        missing = sorted({c["date"] for c in cs} - have)
        add("WARN" if missing else "OK", "commits without a LOG row", f"{len(missing)} day(s) with commits and no LOG row: {', '.join(missing[:6])}" if missing
            else f"every day with commits in the last {days} days has a LOG row ({len(cs)} commit(s))")
    except RuntimeError as e:
        add("WARN", "commits without a LOG row", f"cannot read git history: {e}")
    usage = root / rec["usage"]
    total = un = 0
    for f in sorted(usage.glob("*.csv")) if usage.is_dir() else []:
        with f.open(newline="") as fh:
            for r in csv.DictReader(fh):
                n = int(float(r.get("api_calls") or 0))
                total += n
                un += n if r.get("task_id") == "unassigned" else 0
    if total:
        share = 100 * un / total
        add("WARN" if share >= 20 else "OK", "unassigned usage", f"{share:.0f}% of {total:,} recorded calls have no task (start one with task.py start)")
    else:
        add("OK", "unassigned usage", "no usage recorded yet")
    stale_days = int(cfg["status"]["stale_task_days"])
    stale = []
    reviews = root / rec["reviews"]
    for f in sorted(reviews.glob("*.md")) if reviews.is_dir() else []:
        text = f.read_text(errors="replace")
        st = re.search(r"^status:\s*([\w-]+)", text, re.M)
        if not st or st.group(1) not in ("planned", "in-progress"):
            continue
        r = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%ct", "--", str(f.relative_to(root))], capture_output=True, text=True)
        last = int(r.stdout.strip()) if r.stdout.strip() else int(f.stat().st_mtime)
        if (time.time() - last) / 86400 >= stale_days:
            stale.append(f.name)
    add("WARN" if stale else "OK", "stale task docs", f"{len(stale)} open task doc(s) untouched for {stale_days}+ days: {', '.join(stale[:5])}" if stale else "none")
    hours = int(cfg["status"]["uncommitted_hours"])
    dirty = []
    r = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "-uall"], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        rel = line[3:].strip()
        if any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in (rec["log"], rec["queue"], rec["usage"], rec["reviews"])):
            f = root / rel
            if f.exists() and (time.time() - f.stat().st_mtime) / 3600 >= hours:
                dirty.append(rel)
    add("WARN" if dirty else "OK", "uncommitted records", f"{len(dirty)} record file(s) changed more than {hours}h ago and not committed: {', '.join(dirty[:4])}" if dirty else "none")
    if log.is_file():
        probs = lint_log.lint(log.read_text().splitlines(), int(cfg["log"]["row_max_chars"]))
        add("WARN" if probs else "OK", "LOG lint", f"{len(probs)} problem(s); first: line {probs[0][0]}: {probs[0][1]}" if probs else "rows are well-formed")
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    days = int(a[a.index("--days") + 1]) if "--days" in a else 14
    res = checks(K.find_root(), days)
    for lvl, name, detail in res:
        print(f"{lvl:4}  {name}: {detail}")
    return 1 if "--strict" in a and any(l == "WARN" for l, _, _ in res) else 0


if __name__ == "__main__":
    sys.exit(main())
