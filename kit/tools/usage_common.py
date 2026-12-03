"""Shared pieces of the usage ledger: identity, paths, the task journal, timestamps.

Nothing here reads prompt or tool content. The ledger holds counts, ids and names only."""
from __future__ import annotations

import getpass
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collab_config as K  # noqa: E402

ROOT = K.find_root()
CFG = K.load(ROOT)
USAGE_DIR = ROOT / CFG["records"]["usage"]
TASKS = USAGE_DIR / "tasks.jsonl"            # the old shared journal: still read, never written (Q8)
UNASSIGNED = "unassigned"
SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


ERROR_LOG = ROOT / ".collab" / "hook_errors.log"


def log_error(where: str, err) -> None:
    """Append one line to .collab/hook_errors.log (local, gitignored). A failing hook must leave a trace that `doctor.py` and the
    next session report. Never raises."""
    try:
        ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
        msg = " ".join(str(err).split())[:300]
        with open(ERROR_LOG, "a") as f:
            f.write(f"{iso(datetime.now(timezone.utc))}\t{where}\t{msg}\n")
    except Exception:
        pass


def git_user() -> str:
    try:
        n = subprocess.run(["git", "-C", str(ROOT), "config", "user.name"], capture_output=True, text=True).stdout.strip()
    except OSError:
        n = ""
    return n or "unknown"


def os_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "unknown"


def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def user_slug(user: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", user)


def tasks_file(user: str) -> Path:
    """One journal per person (Q8): `<records.usage>/tasks_<user>.jsonl`, so two people never append to the same file."""
    return USAGE_DIR / f"tasks_{user_slug(user)}.jsonl"


def journal_files() -> list:
    found = sorted(USAGE_DIR.glob("tasks_*.jsonl")) if USAGE_DIR.is_dir() else []
    return ([TASKS] if TASKS.exists() else []) + found


def load_events(user: str | None = None) -> list[dict]:
    """Task journals (every person's, plus the old shared file if present), oldest first. One JSON object per line:
    ts, event(start|end), task, agent, git_user, os_user. Unreadable lines are skipped."""
    ev = []
    for f in journal_files():
        for line in f.read_text().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and "ts" in e and (user is None or e.get("git_user") == user):
                ev.append(e)
    ev.sort(key=lambda e: e["ts"])
    return ev


def task_at(events: list[dict], ts: datetime, agent: str) -> str:
    """The task active at `ts` for `agent`: the latest start/end event at or before it whose agent is 'any' or this one.
    An `end` event (or no event yet) means 'unassigned'."""
    cur = UNASSIGNED
    t = iso(ts)
    for e in events:
        if e["ts"] > t:
            break
        if e.get("agent", "any") in ("any", agent):
            cur = e["task"] if e["event"] == "start" else UNASSIGNED
    return cur
