#!/usr/bin/env python3
"""Lint the LOG: row shape, row length, date order (DESIGN 6.7, Q9).

    python3 tools/lint_log.py              # the whole file: print every problem; exit 1 if any
    python3 tools/lint_log.py --staged     # only the rows this commit adds (used by the git pre-commit hook): old rows are not judged

Checks, per row `| date | area | what happened | pointer | by |`: four or five cells (the `by` cell says who wrote the row, `agent/model · person`; a log whose header has no `By` column is
judged on four, so an older log needs no migration; when the header has one, a new row without it, or with `unknown`, is reported); a valid date (a range such as 2026-09-08/09 is fine); the row (its first four cells) no longer than
`log.row_max_chars` (default 150); an area and a pointer; dates not earlier than the row above (the log is oldest first; a union merge of two
people's rows can interleave them). Lines that look like part of the table but are not rows are reported too. Everything is a warning
for the pre-commit hook unless `log.enforce = true`. Exit 0 = clean, 1 = problems, 2 = could not run."""
from __future__ import annotations

import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:/\d{2}(?:-\d{2})?)?$")      # a day, or a range such as 2026-09-08/09


def cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def valid_date(s: str) -> bool:
    if not DATE.match(s):
        return False
    try:
        date.fromisoformat(s[:10])
    except ValueError:
        return False
    return True


def lint(lines: list, max_chars: int = 150, only: set | None = None) -> list:
    """Problems as (line number, message). `only` limits the report to those line numbers (order is still checked against the row above)."""
    out, prev, in_table, has_by = [], "", False, False
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if re.match(r"^\|\s*Date\s*\|", s, re.I):
            in_table, has_by = True, bool(re.search(r"\|\s*By\s*\|?\s*$", s, re.I))
            continue
        if not in_table or not s or re.match(r"^\|[\s:|-]+\|?$", s):
            continue
        report = only is None or n in only
        c = cells(s)
        if not s.startswith("|"):
            if report:
                out.append((n, "not a table row (the log is rows only; put detail in a task doc)"))
            continue
        if len(c) < 4 or not valid_date(c[0]):
            if report:
                out.append((n, f"not a valid row: need `| yyyy-mm-dd | area | what | pointer |` (got {len(c)} cell(s), date {c[0][:12]!r})"))
            continue
        if report:
            if len(c) > (5 if has_by else 4):
                out.append((n, f"{len(c)} cells where {5 if has_by else 4} are expected: a `|` inside the text splits a cell (log_row.py replaces it with `/`)"))
            core = "| " + " | ".join(c[:4]) + " |"
            if len(core) > max_chars:
                out.append((n, f"row is {len(core)} characters (limit {max_chars}): shorten it and move detail to the task doc"))
            if not c[1].strip("` "):
                out.append((n, "empty area"))
            if not c[3].strip():
                out.append((n, "empty pointer: point at the task doc (task:<slug>) or the commit"))
            if has_by and (len(c) < 5 or not c[4]):
                out.append((n, "no `by` cell: add rows with `python3 tools/log_row.py add` so the agent, model and person are filled in"))
            elif has_by and c[4].lower().startswith("unknown"):
                out.append((n, f"`by` says {c[4]!r}: the agent could not be detected; pass --by-agent and --model to log_row.py"))
            if prev and c[0][:10] < prev:
                out.append((n, f"date {c[0][:10]} is earlier than the row above ({prev}): the log is oldest first"))
        prev = max(prev, c[0][:10])
    return out


def staged_added(path: str, root: Path) -> set | None:
    """Line numbers (in the staged file) of lines this commit adds to `path`; None if git cannot say."""
    r = subprocess.run(["git", "-C", str(root), "diff", "--cached", "-U0", "--", path], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    added: set = set()
    for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", r.stdout, re.M):
        start, cnt = int(m.group(1)), int(m.group(2) or 1)
        added.update(range(start, start + cnt))
    return added


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    staged = "--staged" in a
    root = K.find_root()
    try:
        cfg = K.load(root)
    except Exception as e:                      # noqa: BLE001
        print(f"lint_log: cannot read collab.toml: {e}", file=sys.stderr)
        return 2
    rel = cfg["records"]["log"]
    path = root / rel
    if not path.is_file():
        return 0
    only = None
    if staged:
        only = staged_added(rel, root)
        if only is None:
            print("lint_log: cannot read the staged diff", file=sys.stderr)
            return 2
        if not only:
            return 0
        # judge the staged content, not the working tree
        text = subprocess.run(["git", "-C", str(root), "show", f":{rel}"], capture_output=True, text=True).stdout or path.read_text()
    else:
        text = path.read_text()
    problems = lint(text.splitlines(), int(cfg["log"]["row_max_chars"]), only)
    for n, msg in problems:
        print(f"{rel}:{n}: {msg}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
