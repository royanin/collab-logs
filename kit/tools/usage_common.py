"""Shared pieces of the usage ledger: identity, paths, the task journal, timestamps.

Nothing here reads prompt or tool content. The ledger holds counts, ids and names only."""
from __future__ import annotations

import contextlib
import functools
import getpass
import hashlib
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


def error_log_path() -> Path:
    return ROOT / ".collab" / "hook_errors.log"       # computed per call, so a changed ROOT (tests, COLLAB_ROOT) is honored


def log_error(where: str, err) -> None:
    """Append one line to .collab/hook_errors.log (local, gitignored). A failing hook must leave a trace that `doctor.py` and the
    next session report. Never raises."""
    try:
        log = error_log_path()
        log.parent.mkdir(parents=True, exist_ok=True)
        msg = " ".join(str(err).split())[:300]
        with open(log, "a") as f:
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


def now() -> datetime:
    return K.now()


def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# ---------------------------------------------------------------- private windows (DESIGN 7)
class PrivateError(Exception):
    """The private-marker file exists but cannot be read: the ledger fails toward not recording (7.3)."""


def private_path() -> Path:
    return ROOT / ".collab" / "private.jsonl"                 # local and gitignored: a committed marker would reveal when someone was private


def add_private_event(row: dict) -> None:
    p = private_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as f:
        f.write(json.dumps(row) + "\n")


class Private:
    """Windows in which usage is dropped entirely (not even `unassigned`): `private` ... `resume` events, closed `window` ranges
    (from `forget --since/--last`) and whole `session` exclusions (from `forget --session`)."""
    def __init__(self, events: list):
        self.windows = [e for e in events if e["event"] == "window"]
        self.sessions = [e for e in events if e["event"] == "session"]
        self.toggles = sorted((e for e in events if e["event"] in ("private", "resume")), key=lambda e: e["ts"])
        self.count = len(events)

    def dropped(self, agent: str, session_id: str, ts: datetime) -> bool:
        t = iso(ts)
        if any(e["session_id"] == session_id and e.get("agent", "any") in ("any", agent) for e in self.sessions):
            return True
        if any(e["from"] <= t <= e["to"] and e.get("agent", "any") in ("any", agent) for e in self.windows):
            return True
        state = False
        for e in self.toggles:
            if e["ts"] > t:
                break
            if e.get("agent", "any") in ("any", agent):
                state = e["event"] == "private"
        return state

    def in_window(self, agent: str) -> bool:
        """Is a private window open right now for `agent`?"""
        return self.dropped(agent, "", datetime.now(timezone.utc))


def load_private() -> Private:
    p = private_path()
    if not p.exists():
        return Private([])
    ev = []
    try:
        for n, line in enumerate(p.read_text().splitlines(), 1):
            if not line.strip():
                continue
            e = json.loads(line)
            if e["event"] not in ("private", "resume", "window", "session"):
                raise ValueError(f"unknown event {e['event']!r}")
            if e["event"] in ("private", "resume"):
                e["ts"]
            elif e["event"] == "window":
                e["from"], e["to"]
            else:
                e["session_id"]
            ev.append(e)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise PrivateError(f"{p}: cannot read the private markers ({type(e).__name__}: {e}); recording is skipped until this is fixed") from e
    return Private(ev)


def user_slug(user: str) -> str:
    """The name used in file names. Spaces become `-`; if any other character had to be replaced, a short hash of the full name is added,
    so `Ana Smith` and `Ana/Smith` do not share files. (Two people with exactly the same name still do.)"""
    name = user.strip()
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", name)
    if base == re.sub(r"\s+", "-", name):
        return base
    return f"{base.strip('-') or 'user'}-{hashlib.sha1(user.encode()).hexdigest()[:4]}"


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


@contextlib.contextmanager
def locked(name: str):
    """Hold a lock on one shared record while it is read, changed and written back, so two processes of this machine (two hooks, two agents) do not overwrite each other.
    The lock file lives in `.collab/` (local, not committed). macOS and Linux (`flock`); where it cannot be had the work goes ahead without it, never failing."""
    fh = None
    try:
        import fcntl
        (ROOT / ".collab").mkdir(parents=True, exist_ok=True)
        fh = open(ROOT / ".collab" / f"{name}.lock", "a")
        fcntl.flock(fh, fcntl.LOCK_EX)
    except (ImportError, OSError):
        pass
    try:
        yield
    finally:
        if fh:
            fh.close()                                  # closing releases the lock


def serialised(name: str):
    def deco(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            with locked(name):
                return fn(*a, **k)
        return inner
    return deco


def task_at(events: list[dict], ts: datetime, agent: str, session: str = "") -> str:
    """The task active at `ts` for `agent`: the latest start/end event at or before it whose agent is 'any' or this one.
    An `end` event (or no event yet) means 'unassigned'.
    With a `session`: events that name that session decide first (two sessions of one person no longer redirect each other); events that name no session (an older journal,
    or a `task start` typed in a plain terminal) are the fallback for sessions that started nothing themselves; events of other sessions are ignored.
    Without a session every event counts, as before."""
    cur, mine, shared = UNASSIGNED, None, None
    t = iso(ts)
    for e in events:
        if e["ts"] > t:
            break
        if e.get("agent", "any") not in ("any", agent):
            continue
        val = e["task"] if e["event"] == "start" else UNASSIGNED
        es = e.get("session") or ""
        if not session:
            cur = val
        elif es == session:
            mine = val
        elif not es:
            shared = val
    if not session:
        return cur
    return mine if mine is not None else shared if shared is not None else UNASSIGNED


def attribute_gaps(rows: list[dict]) -> list[dict]:
    """A report-time view: the `unassigned` calls of a session that did start a task go to a task of the same session (the ledger itself is not changed).
    Before the session's first task started they go to that task (orientation); later ones go to the task that started last before them (wrap-up).
    A session with no task row stays `unassigned`. Rows group calls by day, model and effort, so a row is placed by its `first_ts`: approximate.
    Returns copies; a moved row gets `inferred = True`, so a report can say how much of a figure is inferred."""
    by_session: dict[tuple, list[dict]] = {}
    for r in rows:
        if r["task_id"] != UNASSIGNED:
            by_session.setdefault((r["agent"], r["session_id"]), []).append(r)
    out = []
    for r in rows:
        tasks = by_session.get((r["agent"], r["session_id"]))
        if r["task_id"] != UNASSIGNED or not tasks:
            out.append(dict(r))
            continue
        earlier = [t for t in tasks if t["first_ts"] <= r["first_ts"]]
        pick = max(earlier, key=lambda t: t["first_ts"]) if earlier else min(tasks, key=lambda t: t["first_ts"])
        out.append(dict(r, task_id=pick["task_id"], inferred=True))
    return out
