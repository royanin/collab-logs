#!/usr/bin/env python3
"""Usage ledger: tokens, API calls, model and effort per (agent, session, task), for Claude Code and Codex.

    python3 tools/usage_ledger.py record --from-hook          # Claude Code Stop/SessionEnd hook: transcript_path on stdin
    python3 tools/usage_ledger.py record --sweep              # every new Claude + Codex transcript of this project (git pre-commit)
    python3 tools/usage_ledger.py record --sweep --dry-run    # show what would be written
    python3 tools/usage_ledger.py report [--task X] [--by task|agent|user|model|effort|session|date] [--since YYYY-MM-DD]

Output: <records.usage>/<yyyy-mm>_<git user>.csv (default plan/usage), one row per (date, agent, session, task, model, effort), upserted. Per-user
files do not conflict between collaborators. Idempotent: a watermark (`through_ts` per agent+session) means a call is
counted once however often this runs. Attribution to a task is per call, by timestamp, from the task journals <records.usage>/tasks_<user>.jsonl
(tools/task.py); calls outside any task go to `unassigned` (`report --attribute-gaps` shows a view that moves them to the session's tasks, marked as inferred).

Normalised columns (the vendors count differently):
    input_uncached  Claude: input_tokens                 Codex: input_tokens - cached_input_tokens
    cache_read      Claude: cache_read_input_tokens      Codex: cached_input_tokens
    cache_write     Claude: cache_creation_input_tokens  Codex: cache_write_input_tokens
    output          output_tokens (reasoning/thinking is INSIDE it, verified: Codex total_tokens = input + output)
    reasoning       Claude: thinking_tokens              Codex: reasoning_output_tokens        (subset of output)
    active_s        sum of gaps between consecutive calls, each capped at IDLE_CAP_S (wall-clock minus idle time)
Scope: only sessions LAUNCHED inside this project (the cwd recorded in the transcript, for both agents); a session is one unit,
so a session launched elsewhere is never counted even if it later visits this project, and vice versa.
Counts only: no prompt, tool or file content, and no account ids, is read into the ledger."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage_common as C  # noqa: E402

IDLE_CAP_S = 600
FIELDS = ["date", "agent", "git_user", "os_user", "session_id", "task_id", "model", "effort", "api_calls", "input_uncached",
          "cache_read", "cache_write", "output", "reasoning", "active_s", "first_ts", "through_ts", "branch", "version"]
NUM = ["api_calls", "input_uncached", "cache_read", "cache_write", "output", "reasoning", "active_s"]
CLAUDE_HOME = Path(os.environ.get("COLLAB_CLAUDE_HOME") or Path.home() / ".claude" / "projects")   # overridable for tests
CODEX_HOME = Path(os.environ.get("COLLAB_CODEX_HOME") or Path.home() / ".codex" / "sessions")


@dataclass
class Call:
    ts: datetime
    model: str
    effort: str
    input_uncached: int
    cache_read: int
    cache_write: int
    output: int
    reasoning: int


@dataclass
class Transcript:
    agent: str
    session_id: str
    branch: str
    version: str
    calls: list[Call]


# ---------------------------------------------------------------- adapters
class FormatError(ValueError):
    """A transcript no longer looks the way the adapter expects. Loud on purpose: a changed format must never turn into silent zeros (DESIGN 14)."""


CLAUDE_USAGE_KEYS = {"input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"}


def read_claude(path: Path) -> Transcript:
    by: dict[str, dict] = {}
    sid, branch, version = path.stem, "", ""
    unrecognized = 0
    with path.open() as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") != "assistant":
                continue
            m = d.get("message") or {}
            u = m.get("usage")
            if m.get("model") in (None, "<synthetic>"):
                continue
            if not isinstance(u, dict) or not (CLAUDE_USAGE_KEYS & set(u)):
                unrecognized += 1                       # an assistant record with no usage fields we know: counted, and reported below if nothing else parses
                continue
            sid = d.get("sessionId") or sid
            branch, version = d.get("gitBranch") or branch, d.get("version") or version
            by[d.get("requestId") or m.get("id") or d["uuid"]] = {"ts": d["timestamp"], "m": m, "u": u, "effort": d.get("effort") or ""}
    calls = []
    for r in by.values():            # one request is logged several times as it streams; the last record is final
        u = r["u"]
        c = Call(C.parse_ts(r["ts"]), r["m"]["model"], r["effort"], u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0),
                 u.get("cache_creation_input_tokens", 0), u.get("output_tokens", 0),
                 (u.get("output_tokens_details") or {}).get("thinking_tokens", 0))
        if c.input_uncached or c.cache_read or c.cache_write or c.output:
            calls.append(c)
    calls.sort(key=lambda c: c.ts)
    if unrecognized and not by:
        raise FormatError(f"{path.name}: {unrecognized} assistant record(s) but none has a usage block with any of {sorted(CLAUDE_USAGE_KEYS)}; "
                          "the Claude Code transcript format may have changed")
    return Transcript("claude", sid, branch, version, calls)


def codex_meta(path: Path) -> dict:
    with path.open() as f:
        first = f.readline()
    try:
        d = json.loads(first)
    except ValueError:
        return {}
    p = d.get("payload") or {}
    return p if d.get("type") == "session_meta" else {}


def read_codex(path: Path) -> Transcript:
    meta = codex_meta(path)
    sid, version = meta.get("id") or path.stem, meta.get("cli_version") or ""
    branch = (meta.get("git") or {}).get("branch", "") if isinstance(meta.get("git"), dict) else ""
    model = effort = ""
    prev_total, calls = None, []
    with path.open() as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p = d.get("payload") or {}
            if d.get("type") == "turn_context":
                model, effort = p.get("model") or model, p.get("effort") or effort
            elif d.get("type") == "event_msg" and p.get("type") == "token_count" and p.get("info"):
                i = p["info"]
                total = (i.get("total_token_usage") or {}).get("total_tokens")
                u = i.get("last_token_usage")
                if not isinstance(total, int) or not isinstance(u, dict):
                    raise FormatError(f"{path.name}: a token_count event has no total_token_usage.total_tokens or no last_token_usage; "
                                      "the Codex transcript format may have changed")
                if total == prev_total:        # the same call reported twice
                    continue
                prev_total = total
                cached = u.get("cached_input_tokens", 0)
                calls.append(Call(C.parse_ts(d["timestamp"]), model, effort, u.get("input_tokens", 0) - cached, cached,
                                  u.get("cache_write_input_tokens", 0), u.get("output_tokens", 0), u.get("reasoning_output_tokens", 0)))
    calls.sort(key=lambda c: c.ts)
    return Transcript("codex", sid, branch, version, calls)


# ---------------------------------------------------------------- ledger files
def ledger_files() -> list[Path]:
    return sorted(C.USAGE_DIR.glob("*.csv")) if C.USAGE_DIR.exists() else []


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def watermarks() -> dict[tuple[str, str], str]:
    w: dict[tuple[str, str], str] = {}
    for p in ledger_files():
        for r in read_rows(p):
            k = (r["agent"], r["session_id"])
            w[k] = max(w.get(k, ""), r["through_ts"])
    return w


def user_file(month: str, user: str, imported: bool = False) -> Path:
    return C.USAGE_DIR / f"{month}_{C.user_slug(user)}{'_imported' if imported else ''}.csv"


def is_imported(path: Path) -> bool:
    return path.stem.endswith("_imported")


def slice_transcript(t: Transcript, wm: str, events: list[dict], me: str, osu: str, private=None) -> dict[tuple, dict]:
    """New calls (after the watermark) aggregated per (date, task, model, effort). Calls inside a private window are dropped entirely."""
    out: dict[tuple, dict] = {}
    prev = C.parse_ts(wm) if wm else None
    for c in t.calls:
        if wm and C.iso(c.ts) <= wm:
            prev = c.ts
            continue
        if private is not None and private.dropped(t.agent, t.session_id, c.ts):
            prev = c.ts
            continue
        gap = 0 if prev is None else min(int((c.ts - prev).total_seconds()), IDLE_CAP_S)
        prev = c.ts
        task = C.task_at(events, c.ts, t.agent, t.session_id)
        key = (c.ts.astimezone(timezone.utc).strftime("%Y-%m-%d"), t.agent, t.session_id, task, c.model, c.effort)
        r = out.setdefault(key, {k: 0 for k in NUM} | {"first_ts": C.iso(c.ts), "through_ts": C.iso(c.ts)})
        r["api_calls"] += 1
        r["input_uncached"] += c.input_uncached
        r["cache_read"] += c.cache_read
        r["cache_write"] += c.cache_write
        r["output"] += c.output
        r["reasoning"] += c.reasoning
        r["active_s"] += gap
        r["through_ts"] = max(r["through_ts"], C.iso(c.ts))
    for r in out.values():
        r.update(branch=t.branch, version=t.version, os_user=osu)
    return out


def upsert(slices: dict[tuple, dict], me: str, dry: bool, imported: bool = False) -> int:
    by_file: dict[Path, dict[tuple, dict]] = defaultdict(dict)
    for key, r in slices.items():
        by_file[user_file(key[0][:7], me, imported)][key] = r
    n = 0
    for path, new in by_file.items():
        rows = {(r["date"], r["agent"], r["session_id"], r["task_id"], r["model"], r["effort"]): r
                for r in (read_rows(path) if path.exists() else [])}
        for key, r in new.items():
            old = rows.get(key)
            if old:
                for k in NUM:
                    old[k] = int(old[k]) + r[k]
                old["first_ts"] = min(old["first_ts"], r["first_ts"])
                old["through_ts"] = max(old["through_ts"], r["through_ts"])
                old.update(branch=r["branch"] or old["branch"], version=r["version"] or old["version"], os_user=r["os_user"])
            else:
                rows[key] = dict(zip(["date", "agent", "session_id", "task_id", "model", "effort"], key)) | r | {"git_user": me}
            n += r["api_calls"]
        if not dry:
            C.USAGE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            with tmp.open("w", newline="") as f:
                w = csv.DictWriter(f, FIELDS)
                w.writeheader()
                for k in sorted(rows):
                    w.writerow({f: rows[k].get(f, "") for f in FIELDS})
            tmp.replace(path)
    return n


# ---------------------------------------------------------------- record
def project_claude_dir() -> Path:
    return CLAUDE_HOME / re.sub(r"[^A-Za-z0-9]", "-", str(C.ROOT))


def in_project(cwd: str) -> bool:
    return cwd == str(C.ROOT) or cwd.startswith(str(C.ROOT) + "/")


def claude_cwd(path: Path) -> str:
    """Directory the session was launched in: the first record that carries a cwd."""
    with path.open() as f:
        for line in f:
            try:
                cwd = json.loads(line).get("cwd")
            except ValueError:
                continue
            if cwd:
                return cwd
    return ""


def sweep_paths(wm: dict) -> list[tuple[str, Path]]:
    found = []
    # The folder name is a lossy encoding of the path (every non-alphanumeric becomes '-'), so two different projects can
    # collide, and a session launched in a subdirectory or worktree lives in a longer-named folder. Match by name prefix,
    # then decide by the cwd recorded inside the transcript.
    prefix = project_claude_dir().name
    if CLAUDE_HOME.is_dir():
        for d in sorted(CLAUDE_HOME.glob(prefix + "*")):
            found += [("claude", p) for p in sorted(d.glob("*.jsonl")) if in_project(claude_cwd(p))]
    if CODEX_HOME.is_dir():
        for p in sorted(CODEX_HOME.rglob("rollout-*.jsonl")):
            if in_project(codex_meta(p).get("cwd") or ""):
                found.append(("codex", p))
    out = []
    for agent, p in found:
        sid = p.stem if agent == "claude" else (codex_meta(p).get("id") or p.stem)
        w = wm.get((agent, sid), "")
        if w and C.iso(datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)) <= w:
            continue
        out.append((agent, p))
    return out


@C.serialised("ledger")
def record(a) -> int:
    me, osu = C.git_user(), C.os_user()
    events = C.load_events(me)
    try:
        private = C.load_private()
    except C.PrivateError as e:               # fail toward not recording (7.3), and leave a trace
        C.log_error("usage_ledger private markers", e)
        print(f"usage_ledger: {e}", file=sys.stderr)
        return 1
    wm = watermarks()
    if a.from_hook:
        try:
            tp = json.load(sys.stdin).get("transcript_path")
        except ValueError:
            tp = None
        if not tp or not Path(tp).exists() or not in_project(claude_cwd(Path(tp))):
            return 0
        targets = [("claude", Path(tp))]
    else:
        targets = sweep_paths(wm)
    total, failed = 0, 0
    for agent, p in targets:
        try:
            t = read_claude(p) if agent == "claude" else read_codex(p)
        except FormatError as e:
            failed += 1
            C.log_error(f"usage_ledger {agent} format", e)
            print(f"usage_ledger: {e}", file=sys.stderr)
            continue
        sl = slice_transcript(t, wm.get((agent, t.session_id), ""), events, me, osu, private)
        if a.dry_run:
            for k, r in sorted(sl.items()):
                print(f"  {agent} {t.session_id[:8]} {k[0]} task={k[3]} {k[4]}/{k[5]}: {r['api_calls']} calls, in {r['input_uncached']:,} "
                      f"cache_r {r['cache_read']:,} out {r['output']:,}")
        total += upsert(sl, me, a.dry_run)
    if not a.quiet:
        print(f"{'would record' if a.dry_run else 'recorded'} {total} API call(s) from {len(targets) - failed} transcript(s) for {me}")
    return 1 if failed else 0


# ---------------------------------------------------------------- outside sessions (DESIGN 11.11, Q12)
def read_any(path: Path):
    """A transcript from anywhere, by sniffing the first lines; None if it is neither agent's format."""
    try:
        with path.open() as f:
            head = [json.loads(l) for l, _ in zip(f, range(5)) if l.strip()]
    except (OSError, ValueError):
        return None
    if any(d.get("type") == "session_meta" for d in head):
        return read_codex(path)
    if any(d.get("type") in ("user", "assistant") for d in head):
        return read_claude(path)
    return None


def outside_sessions(folder: Path) -> list:
    """Every transcript under `folder` with counts only: nothing but names, ids, times and numbers is read out of it."""
    out = []
    for p in sorted(folder.rglob("*.jsonl")):
        try:
            t = read_any(p)
        except FormatError as e:
            out.append({"path": p, "error": str(e)})
            continue
        if t is None:
            continue
        cwd = claude_cwd(p) if t.agent == "claude" else (codex_meta(p).get("cwd") or "")
        out.append({"path": p, "agent": t.agent, "session_id": t.session_id, "cwd": cwd, "calls": len(t.calls),
                    "models": sorted({c.model for c in t.calls}), "first": C.iso(t.calls[0].ts) if t.calls else "", "last": C.iso(t.calls[-1].ts) if t.calls else "",
                    "output": sum(c.output for c in t.calls), "transcript": t})
    return out


def list_outside(a) -> int:
    rows = outside_sessions(Path(a.folder).expanduser())
    live = {r["session_id"] for p in ledger_files() for r in read_rows(p)}
    if not rows:
        print("no transcripts found there")
        return 0
    for r in rows:
        if "error" in r:
            print(f"ERROR {r['path'].name}: {r['error']}")
            continue
        flag = "  [already in the ledger]" if r["session_id"] in live else ""
        print(f"{r['agent']:6} {r['session_id'][:12]:12} {r['first'][:16]} to {r['last'][:16]}  {r['calls']:>5} calls  out {r['output']:>9,}  {','.join(r['models'])[:30]:30} cwd {r['cwd']}{flag}")
    print(f"{len(rows)} transcript(s); counts only. Import chosen ones with: import --folder DIR --session ID [--from T --to T] [--task SLUG]")
    return 0


@C.serialised("ledger")
def import_outside(a) -> int:
    me, osu = C.git_user(), C.os_user()
    hits = [r for r in outside_sessions(Path(a.folder).expanduser()) if "error" not in r and r["session_id"].startswith(a.session)]
    if len(hits) != 1:
        print(f"--session {a.session!r} matches {len(hits)} transcript(s) in that folder" + ("; give more of the id" if hits else ""), file=sys.stderr)
        return 2
    r = hits[0]
    live = {x["session_id"] for p in ledger_files() for x in read_rows(p)}
    if r["session_id"] in live:
        print(f"session {r['session_id'][:12]} is already in the ledger; importing it again would count it twice", file=sys.stderr)
        return 2
    t = r["transcript"]
    try:
        lo = parse_when(a.since) if a.since else None
        hi = parse_when(a.until) if a.until else None
    except ValueError as e:
        print(f"import: {e}", file=sys.stderr)
        return 2
    kept = [c for c in t.calls if (lo is None or c.ts >= lo) and (hi is None or c.ts <= hi)]
    if not kept:
        print("no calls fall inside that window", file=sys.stderr)
        return 2
    t.calls = kept
    ev = [{"ts": "0000-01-01T00:00:00.000Z", "event": "start", "task": a.task, "agent": "any"}] if a.task != C.UNASSIGNED else []
    sl = slice_transcript(t, "", ev, me, osu, C.load_private())
    n = upsert(sl, me, a.dry_run, imported=True)
    print(f"{'would import' if a.dry_run else 'imported'} {n} call(s) of {t.agent} session {r['session_id'][:12]} ({len(t.calls)} in the window) as task {a.task!r} into the _imported ledger file")
    return 0


# ---------------------------------------------------------------- forget (DESIGN 7.1 item 2)
def parse_when(s: str) -> datetime:
    """`2026-12-02T14:30`, `2026-12-02`, `14:30` (today) in local time, or an ISO time with Z/offset."""
    s = s.strip()
    if re.fullmatch(r"\d{1,2}:\d{2}", s):
        h, m = map(int, s.split(":"))
        return datetime.now().astimezone().replace(hour=h, minute=m, second=0, microsecond=0).astimezone(timezone.utc)
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.astimezone()).astimezone(timezone.utc)


def parse_last(s: str):
    m = re.fullmatch(r"(\d+)([mhd])", s.strip())
    if not m:
        raise ValueError(f"--last wants a number and m, h or d (for example 90m), got {s!r}")
    unit = {"m": "minutes", "h": "hours", "d": "days"}[m.group(2)]
    return timedelta(**{unit: int(m.group(1))})


def remove_session_rows(agent: str, session_id: str, me: str) -> tuple:
    """Delete this person's ledger rows of one session. Returns (rows removed, was it already committed in git)."""
    removed, committed = 0, False
    for path in ledger_files():
        rows = read_rows(path)
        keep = [r for r in rows if not (r["agent"] == agent and r["session_id"] == session_id and r["git_user"] == me)]
        if len(keep) == len(rows):
            continue
        removed += len(rows) - len(keep)
        try:
            rel = str(path.relative_to(C.ROOT))
            shown = subprocess.run(["git", "-C", str(C.ROOT), "show", f"HEAD:{rel}"], capture_output=True, text=True)
            committed = committed or (shown.returncode == 0 and session_id in shown.stdout)
        except (ValueError, OSError):
            pass
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        with tmp.open("w", newline="") as f:
            w = csv.DictWriter(f, FIELDS)
            w.writeheader()
            for r in keep:
                w.writerow({k: r.get(k, "") for k in FIELDS})
        tmp.replace(path)
    return removed, committed


@C.serialised("ledger")
def forget(a) -> int:
    me, osu = C.git_user(), C.os_user()
    now = datetime.now(timezone.utc)
    modes = [bool(a.last), bool(a.since), bool(a.session)]
    if sum(modes) != 1:
        print("forget needs exactly one of --last, --since, --session", file=sys.stderr)
        return 2
    try:
        if a.session:
            marker, lo, hi = {"event": "session", "agent": a.agent, "session_id": a.session, "ts": C.iso(now)}, None, None
        else:
            lo = now - parse_last(a.last) if a.last else parse_when(a.since)
            marker, hi = {"event": "window", "agent": a.agent, "from": C.iso(lo), "to": C.iso(now), "ts": C.iso(now)}, now
    except ValueError as e:
        print(f"forget: {e}", file=sys.stderr)
        return 2
    try:
        private = C.load_private()
    except C.PrivateError as e:
        print(f"usage_ledger: {e}", file=sys.stderr)
        return 1
    # sessions that have calls in the range (or the named session)
    affected = []
    for agent, p in sweep_paths({}):
        t = read_claude(p) if agent == "claude" else read_codex(p)
        if a.agent not in ("any", agent):
            continue
        if a.session:
            hit = t.session_id.startswith(a.session)
        else:
            hit = any(lo <= c.ts <= hi for c in t.calls)
        if hit:
            affected.append((agent, p, t))
    if a.session and len(affected) > 1:
        print(f"--session {a.session!r} matches {len(affected)} sessions; give more of the id", file=sys.stderr)
        return 2
    if a.session and affected:
        marker["session_id"] = affected[0][2].session_id           # store the full id
    if not affected:
        print("nothing to forget: no session of this project has calls in that range" + ("" if not a.session else " (or no such session)"))
        if not a.dry_run:
            C.add_private_event(marker)                            # still honor it for calls that arrive later in the range
        return 0
    for agent, p, t in affected:
        print(f"  {agent} {t.session_id[:8]}: {len(t.calls)} call(s) in the transcript")
    if a.dry_run:
        print("dry run: nothing changed")
        return 0
    C.add_private_event(marker)
    private = C.load_private()
    events, warned = C.load_events(me), False
    for agent, p, t in affected:
        removed, committed = remove_session_rows(agent, t.session_id, me)
        sl = slice_transcript(t, "", events, me, osu, private)
        kept = upsert(sl, me, False)
        print(f"  {agent} {t.session_id[:8]}: removed {removed} ledger row(s), re-recorded {kept} of {len(t.calls)} call(s)")
        if committed and not warned:
            warned = True
            print("note: the earlier rows were already committed, so git history still holds them; this only fixes the ledger from now on")
    return 0


# ---------------------------------------------------------------- report
def report(a) -> int:
    all_rows = [(is_imported(p), r) for p in ledger_files() for r in read_rows(p)]
    n_imported = sum(1 for imp, _ in all_rows if imp)
    rows = [r for imp, r in all_rows if not (imp and a.live_only)]
    if a.attribute_gaps:
        rows = C.attribute_gaps(rows)
    rows = [r for r in rows if (not a.task or r["task_id"] == a.task) and (not a.since or r["date"] >= a.since)
            and (not a.agent or r["agent"] == a.agent) and (not a.user or r["git_user"] == a.user)]
    col = {"task": "task_id", "agent": "agent", "user": "git_user", "model": "model", "effort": "effort",
           "session": "session_id", "date": "date"}[a.by]
    g: dict[str, dict] = defaultdict(lambda: {k: 0 for k in NUM} | {"sessions": set(), "inferred": 0})
    for r in rows:
        x = g[r[col]]
        x["inferred"] += int(r["api_calls"]) if r.get("inferred") else 0
        for k in NUM:
            x[k] += int(r[k])
        x["sessions"].add((r["agent"], r["session_id"]))
    show = a.attribute_gaps
    hdr = ["calls"] + (["inferred"] if show else []) + ["in_uncached", "cache_read", "cache_write", "output", "reasoning", "hit%", "act_h", "sess"]
    lines = []
    for k, x in sorted(g.items(), key=lambda kv: -kv[1]["api_calls"]):
        denom = x["input_uncached"] + x["cache_read"] + x["cache_write"]
        hit = 100 * x["cache_read"] / denom if denom else 0
        lines.append([k[:46], f"{x['api_calls']:,}"] + ([f"{x['inferred']:,}"] if show else []) + [f"{x['input_uncached']:,}", f"{x['cache_read']:,}", f"{x['cache_write']:,}",
                      f"{x['output']:,}", f"{x['reasoning']:,}", f"{hit:.1f}", f"{x['active_s'] / 3600:.1f}", str(len(x["sessions"]))])
    w = [max(len(h), *(len(r[i]) for r in lines)) if lines else len(h) for i, h in enumerate([a.by] + hdr)]
    print("  ".join(h.ljust(w[0]) if i == 0 else h.rjust(w[i]) for i, h in enumerate([a.by] + hdr)))
    for r in lines:
        print("  ".join(c.ljust(w[0]) if i == 0 else c.rjust(w[i]) for i, c in enumerate(r)))
    try:
        n = C.load_private().count
    except C.PrivateError:
        n = 0
    if n:
        print(f"(excludes {n} private marker(s) on this machine; not identified)")
    if show:
        print("(`inferred` = calls moved from `unassigned` to a task of the same session: before its first task they go to that task, later ones to the task started last before them; the ledger itself is unchanged)")
    if n_imported:
        print(f"({'excluding' if a.live_only else 'including'} {n_imported} imported row(s) from sessions launched outside this project; `--live-only` leaves them out)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--from-hook", action="store_true")
    r.add_argument("--sweep", action="store_true")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--quiet", action="store_true")
    lo = sub.add_parser("list-outside", help="list transcripts in a folder (counts only) so you can choose which to import (Q12)")
    lo.add_argument("--folder", required=True)
    im = sub.add_parser("import", help="import chosen outside sessions as flagged usage counts (Q12); never read content")
    im.add_argument("--folder", required=True); im.add_argument("--session", required=True); im.add_argument("--since"); im.add_argument("--until")
    im.add_argument("--task", default=C.UNASSIGNED); im.add_argument("--dry-run", action="store_true")
    f = sub.add_parser("forget", help="drop a stretch of your own usage from the ledger (DESIGN 7): --last 90m | --since TIME | --session ID")
    f.add_argument("--last"); f.add_argument("--since"); f.add_argument("--session"); f.add_argument("--agent", default="any")
    f.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("--task"); p.add_argument("--agent"); p.add_argument("--user"); p.add_argument("--since"); p.add_argument("--live-only", action="store_true")
    p.add_argument("--attribute-gaps", action="store_true", help="report only: put `unassigned` calls of a session that started a task on that session's tasks (marked as inferred)")
    p.add_argument("--by", default="task", choices=["task", "agent", "user", "model", "effort", "session", "date"])
    a = ap.parse_args(argv)
    if a.cmd == "record":
        if not (a.from_hook or a.sweep):
            ap.error("record needs --from-hook or --sweep")
        if a.from_hook:                       # a hook must never fail the session or print on stdout
            try:
                a.quiet = True
                return record(a)
            except Exception as e:            # noqa: BLE001
                C.log_error("usage_ledger --from-hook", f"{type(e).__name__}: {e}")
                return 0
        return record(a)
    if a.cmd == "forget":
        return forget(a)
    if a.cmd == "list-outside":
        return list_outside(a)
    if a.cmd == "import":
        return import_outside(a)
    return report(a)


if __name__ == "__main__":
    sys.exit(main())
