#!/usr/bin/env python3
"""Append one row to the LOG, with the `by` cell filled in by the tool (DESIGN 6.10).

    python3 tools/log_row.py add --area AREA --text "what happened" [--task SLUG | --pointer P] [--date YYYY-MM-DD] [--by-agent claude|codex|human --model ID]

`by` is `agent/model · person`, found by tools/who.py (process, session variables, transcript); `--by-agent` and `--model` are for when detection fails, and a row that still
cannot say writes `unknown · person` and warns. The pointer defaults to the task you are working on (`task:<slug>`). The date is today on this machine (the same day the task doc is named for; the usage ledger alone is UTC). A log whose header has no `By` column
(an older one) gets a four-cell row. The row must pass the length limit (`log.row_max_chars`); if it does not, nothing is written. Never edits an existing row. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402
import lint_log as LL  # noqa: E402
import usage_common as C  # noqa: E402
import who as W  # noqa: E402


def build_row(area: str, text: str, pointer: str, day: str, by: str, with_by: bool) -> str:
    clean = lambda s: " ".join(s.replace("|", "/").split())
    cells = [day, f"`{clean(area).strip('`')}`", clean(text), clean(pointer)] + ([clean(by)] if with_by else [])
    return "| " + " | ".join(cells) + " |"


@C.serialised("log")
def add(a) -> int:
    root, cfg = C.ROOT, C.CFG
    path = root / cfg["records"]["log"]
    if not path.is_file():
        print(f"log_row: {path.relative_to(root)} does not exist", file=sys.stderr)
        return 2
    lines = path.read_text().split("\n")
    head = next((i for i, l in enumerate(lines) if re.match(r"^\|\s*Date\s*\|", l.strip(), re.I)), None)
    if head is None:
        print(f"log_row: no table header (| Date | Area | ... |) in {path.relative_to(root)}", file=sys.stderr)
        return 2
    with_by = bool(re.search(r"\|\s*By\s*\|?\s*$", lines[head].strip(), re.I))
    me = C.git_user()
    pointer = a.pointer or (f"task:{a.task}" if a.task else "")
    w = W.detect(a.by_agent, a.model, user=me)
    if not pointer:
        cur = C.task_at(C.load_events(me), C.now(), "any", w["session"])
        pointer = f"task:{cur}" if cur != C.UNASSIGNED else ""
    if not pointer:
        print("log_row: no task is active: give --task SLUG or --pointer (a commit or a doc)", file=sys.stderr)
        return 2
    day = a.date or C.now().astimezone().strftime("%Y-%m-%d")
    row = build_row(a.area, a.text, pointer, day, W.text(w), with_by)
    problems = LL.lint([lines[head], "|---|", row], int(cfg["log"]["row_max_chars"]))
    problems = [m for _, m in problems if "earlier than the row above" not in m and "`by`" not in m]
    if problems:
        print("log_row: nothing written: " + "; ".join(problems), file=sys.stderr)
        return 1
    last = max(i for i, l in enumerate(lines) if i >= head and l.startswith("|"))
    lines.insert(last + 1, row)
    text = "\n".join(lines)
    path.write_text(text if text.endswith("\n") else text + "\n")
    print(row)
    if with_by and w["agent"] == W.UNKNOWN:
        print("log_row: warning: the agent could not be detected, so `by` says unknown; next time pass --by-agent claude|codex|human --model <your model id>", file=sys.stderr)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("add")
    s.add_argument("--area", required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--task", default="")
    s.add_argument("--pointer", default="")
    s.add_argument("--date", default="")
    s.add_argument("--by-agent", default="")
    s.add_argument("--model", default="")
    a = ap.parse_args(argv)
    return add(a)


if __name__ == "__main__":
    sys.exit(main())
