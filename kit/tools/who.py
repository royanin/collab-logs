#!/usr/bin/env python3
"""Who is working: which agent, which model, which person (DESIGN 6.10). Used by `task.py` (the journal), `log_row.py` (the LOG's `by` cell) and the commit hook (trailers).

    python3 tools/who.py                    # one line: agent/model · person   (add --json for the fields and how each was found)

Order of trust, first match wins, and the result says which one was used (`how`):
1. a person's explicit statement: the `COLLAB_WHO` environment variable (`agent/model`);
2. detection: the nearest ancestor process called `claude` or `codex`; where that cannot be read (Codex's sandbox forbids `ps`) the agent's own session variables; a Codex started from
   Claude carries both sets, and then the session whose transcript was written most recently is the one running this command (the outer agent is waiting); the model comes from that session's transcript, the same files the usage ledger reads (neither agent puts its model in the environment);
3. what the caller declares (`--by-agent`, `--model`): a fallback only. It is used when detection found no agent (`human` or `unknown`) or no model; where detection found both, the declaration is ignored and the
   result says so, because an agent that names its own model is often wrong (a Codex declared `gpt-5` for a session the ledger shows as `gpt-5.6-sol`);
4. no agent process and no agent variable at all: `human` (a person at a terminal; both agents set their variables for every command they run, which was checked on 2026-12-04);
   `unknown` is for what cannot be told apart (both families set and no transcript to decide, or a model that is not in the transcript). Never a guess: the lint and `doctor` list rows that say `unknown`. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage_common as C  # noqa: E402

UNKNOWN = "unknown"
CLAUDE_VARS = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID")
CODEX_VARS = ("CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_CI")


def ancestry(pid: int | None = None, limit: int = 25) -> list:
    """Executable names of the parent processes, nearest first. Empty where `ps` does not answer."""
    out, pid = [], pid or os.getppid()
    for _ in range(limit):
        try:
            r = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            break
        parts = r.stdout.strip().split(None, 1)
        if r.returncode != 0 or len(parts) < 2:
            break
        out.append(Path(parts[1]).name)
        try:
            pid = int(parts[0])
        except ValueError:
            break
        if pid <= 1:
            break
    return out


def agent_of(env: dict, procs: list) -> tuple:
    """(agent, how). The nearest `claude` or `codex` ancestor wins; with no such ancestor the variables decide, unless both families are set."""
    for name in procs:
        n = name.lower()
        if n.startswith("claude"):
            return "claude", "process"
        if n.startswith("codex"):
            return "codex", "process"
    claude, codex = any(env.get(v) for v in CLAUDE_VARS), any(env.get(v) for v in CODEX_VARS)
    if claude and codex:
        return UNKNOWN, "both Claude and Codex variables are set and no ancestor process names one"
    if claude:
        return "claude", "environment"
    if codex:
        return "codex", "environment"
    return "human", "no agent process or variable found: a person at a terminal"


def session_of(agent: str, env: dict) -> str:
    if agent == "claude":
        return env.get("CLAUDE_CODE_SESSION_ID", "")
    return env.get("CODEX_THREAD_ID") or env.get("CODEX_SESSION_ID") or ""


def transcript_of(agent: str, session: str):
    """The session's transcript file, or None."""
    if not session:
        return None
    import usage_ledger as L  # noqa: E402  (imported late: the ledger reads the whole config at import)
    paths = []
    if agent == "claude" and L.CLAUDE_HOME.is_dir():
        paths = sorted(L.CLAUDE_HOME.glob(f"*/{session}.jsonl"))
    elif agent == "codex" and L.CODEX_HOME.is_dir():
        paths = sorted(L.CODEX_HOME.rglob(f"rollout-*{session}*.jsonl"))
    return paths[-1] if paths else None


def model_of(agent: str, session: str) -> tuple:
    """(model, effort) of the newest call in the session's transcript, or ("", "") when there is no transcript or no call yet."""
    import usage_ledger as L  # noqa: E402
    p = transcript_of(agent, session)
    if not p:
        return "", ""
    try:
        t = L.read_claude(p) if agent == "claude" else L.read_codex(p)
    except (OSError, ValueError):
        return "", ""
    if t.calls:
        return t.calls[-1].model or "", t.calls[-1].effort or ""
    if agent == "codex":                       # the first command of a session runs before any token count exists: the turn's own record has the model
        model = effort = ""
        for line in p.read_text().splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") == "turn_context" and isinstance(d.get("payload"), dict):
                model, effort = d["payload"].get("model") or model, d["payload"].get("effort") or effort
        return model, effort
    return "", ""


def newest_session(env: dict) -> str:
    """With both families' variables set: the one whose transcript changed last, or "" when neither transcript is found."""
    best, who = -1.0, ""
    for agent in ("claude", "codex"):
        p = transcript_of(agent, session_of(agent, env))
        if p and p.stat().st_mtime > best:
            best, who = p.stat().st_mtime, agent
    return who


def detect(agent: str = "", model: str = "", env: dict | None = None, procs: list | None = None, user: str = "") -> dict:
    """The fields: agent (claude|codex|human|unknown or what a person said), model, effort, user, session, how."""
    env = os.environ if env is None else env
    said = env.get("COLLAB_WHO", "")
    declared_agent, declared_model = agent, model
    if said:
        agent, _, model = said.partition("/")
        how = "COLLAB_WHO"
    else:
        agent, how = agent_of(env, ancestry() if procs is None else procs)
        if agent == UNKNOWN and how.startswith("both"):
            agent = newest_session(env) or UNKNOWN
            how = "both families' variables are set: the session written most recently" if agent != UNKNOWN else how
        model = ""
    session = session_of(agent, env) if agent in ("claude", "codex") else ""
    effort = ""
    if not model and agent in ("claude", "codex"):
        model, effort = model_of(agent, session)
        how += "; model from the transcript" if model else "; model not found"
    if declared_agent or declared_model:                    # a declaration fills a gap and never overrides what was found
        if agent in ("human", UNKNOWN) and declared_agent:
            agent, how = declared_agent, "declared (nothing was detected)"
            model = declared_model or model
        elif declared_agent and declared_agent != agent:
            how += f"; declared {declared_agent!r} ignored"
        if model in ("", UNKNOWN) and declared_model:
            model, how = declared_model, how + "; model declared"
        elif declared_model and declared_model != model:
            how += f"; declared model {declared_model!r} ignored"
    return {"agent": agent or UNKNOWN, "model": model or UNKNOWN, "effort": effort, "user": user or C.git_user(), "session": session, "how": how}


def text(w: dict) -> str:
    """The value of a LOG row's `by` cell: `agent/model · person`, `human · person`, or `unknown · person`."""
    who = w["agent"] if w["agent"] in ("human", UNKNOWN) else f"{w['agent']}/{w['model']}"
    return f"{who} · {w['user']}"


def trailers(w: dict) -> list:
    """Commit trailers: `Agent: claude/claude-sonnet-5-5` (or `human`, `unknown`) and `User: person`."""
    return [f"Agent: {w['agent'] if w['agent'] in ('human', UNKNOWN) else w['agent'] + '/' + w['model']}", f"User: {w['user']}"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--trailers", action="store_true", help="print the two commit trailers, one per line (used by the prepare-commit-msg hook)")
    ap.add_argument("--agent", default="")
    ap.add_argument("--model", default="")
    a = ap.parse_args(argv)
    w = detect(a.agent, a.model)
    print("\n".join(trailers(w)) if a.trailers else json.dumps(w) if a.json else text(w))
    return 0


if __name__ == "__main__":
    sys.exit(main())
