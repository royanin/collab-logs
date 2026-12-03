#!/usr/bin/env python3
"""Usage ledger: tokens, API calls, model and effort per (agent, session, task), for Claude Code and Codex.

    python3 tools/usage_ledger.py record --from-hook          # Claude Code Stop/SessionEnd hook: transcript_path on stdin
    python3 tools/usage_ledger.py record --sweep              # every new Claude + Codex transcript of this project (git pre-commit)
    python3 tools/usage_ledger.py record --sweep --dry-run    # show what would be written
    python3 tools/usage_ledger.py report [--task X] [--by task|agent|user|model|effort|session|date] [--since YYYY-MM-DD]

Output: <records.usage>/<yyyy-mm>_<git user>.csv (default plan/usage), one row per (date, agent, session, task, model, effort), upserted. Per-user
files do not conflict between collaborators. Idempotent: a watermark (`through_ts` per agent+session) means a call is
counted once however often this runs. Attribution to a task is per call, by timestamp, from the task journals <records.usage>/tasks_<user>.jsonl
(tools/task.py); calls outside any task go to `unassigned`.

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
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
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
def read_claude(path: Path) -> Transcript:
    by: dict[str, dict] = {}
    sid, branch, version = path.stem, "", ""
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
            if not u or m.get("model") in (None, "<synthetic>"):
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
                if total == prev_total:        # the same call reported twice
                    continue
                prev_total = total
                u = i["last_token_usage"]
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


def user_file(month: str, user: str) -> Path:
    return C.USAGE_DIR / f"{month}_{C.user_slug(user)}.csv"


def slice_transcript(t: Transcript, wm: str, events: list[dict], me: str, osu: str) -> dict[tuple, dict]:
    """New calls (after the watermark) aggregated per (date, task, model, effort)."""
    out: dict[tuple, dict] = {}
    prev = C.parse_ts(wm) if wm else None
    for c in t.calls:
        if wm and C.iso(c.ts) <= wm:
            prev = c.ts
            continue
        gap = 0 if prev is None else min(int((c.ts - prev).total_seconds()), IDLE_CAP_S)
        prev = c.ts
        task = C.task_at(events, c.ts, t.agent)
        key = (c.ts.astimezone().strftime("%Y-%m-%d"), t.agent, t.session_id, task, c.model, c.effort)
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


def upsert(slices: dict[tuple, dict], me: str, dry: bool) -> int:
    by_file: dict[Path, dict[tuple, dict]] = defaultdict(dict)
    for key, r in slices.items():
        by_file[user_file(key[0][:7], me)][key] = r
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
            tmp = path.with_suffix(".tmp")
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


def record(a) -> int:
    me, osu = C.git_user(), C.os_user()
    events = C.load_events(me)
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
    total = 0
    for agent, p in targets:
        t = read_claude(p) if agent == "claude" else read_codex(p)
        sl = slice_transcript(t, wm.get((agent, t.session_id), ""), events, me, osu)
        if a.dry_run:
            for k, r in sorted(sl.items()):
                print(f"  {agent} {t.session_id[:8]} {k[0]} task={k[3]} {k[4]}/{k[5]}: {r['api_calls']} calls, in {r['input_uncached']:,} "
                      f"cache_r {r['cache_read']:,} out {r['output']:,}")
        total += upsert(sl, me, a.dry_run)
    if not a.quiet:
        print(f"{'would record' if a.dry_run else 'recorded'} {total} API call(s) from {len(targets)} transcript(s) for {me}")
    return 0


# ---------------------------------------------------------------- report
def report(a) -> int:
    rows = [r for p in ledger_files() for r in read_rows(p)]
    rows = [r for r in rows if (not a.task or r["task_id"] == a.task) and (not a.since or r["date"] >= a.since)
            and (not a.agent or r["agent"] == a.agent) and (not a.user or r["git_user"] == a.user)]
    col = {"task": "task_id", "agent": "agent", "user": "git_user", "model": "model", "effort": "effort",
           "session": "session_id", "date": "date"}[a.by]
    g: dict[str, dict] = defaultdict(lambda: {k: 0 for k in NUM} | {"sessions": set()})
    for r in rows:
        x = g[r[col]]
        for k in NUM:
            x[k] += int(r[k])
        x["sessions"].add((r["agent"], r["session_id"]))
    hdr = ["calls", "in_uncached", "cache_read", "cache_write", "output", "reasoning", "hit%", "act_h", "sess"]
    lines = []
    for k, x in sorted(g.items(), key=lambda kv: -kv[1]["api_calls"]):
        denom = x["input_uncached"] + x["cache_read"] + x["cache_write"]
        hit = 100 * x["cache_read"] / denom if denom else 0
        lines.append([k[:46], f"{x['api_calls']:,}", f"{x['input_uncached']:,}", f"{x['cache_read']:,}", f"{x['cache_write']:,}",
                      f"{x['output']:,}", f"{x['reasoning']:,}", f"{hit:.1f}", f"{x['active_s'] / 3600:.1f}", str(len(x["sessions"]))])
    w = [max(len(h), *(len(r[i]) for r in lines)) if lines else len(h) for i, h in enumerate([a.by] + hdr)]
    print("  ".join(h.ljust(w[0]) if i == 0 else h.rjust(w[i]) for i, h in enumerate([a.by] + hdr)))
    for r in lines:
        print("  ".join(c.ljust(w[0]) if i == 0 else c.rjust(w[i]) for i, c in enumerate(r)))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--from-hook", action="store_true")
    r.add_argument("--sweep", action="store_true")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--quiet", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("--task"); p.add_argument("--agent"); p.add_argument("--user"); p.add_argument("--since")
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
    return report(a)


if __name__ == "__main__":
    sys.exit(main())
