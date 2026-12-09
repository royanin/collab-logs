#!/usr/bin/env python3
"""Live mode: a real agent works through a demo's episodes (DESIGN 9.4, 4.1a). Nothing is scripted except the starting state and the steps a person would do.

    python3 demos/live.py <a|b|c> --out DIR [--setup-only] [--agent claude|codex] [--model haiku] [--max-usd 1.5] [--timeout 1200] [--only 1,2] [--agent-cmd "CMD"]
    python3 demos/live.py --report DIR                 # print the report of a finished run again

The starting state is built outside this repository (guard Z1), then each step of the demo's `LIVE["steps"]` runs in order: an `agent` step starts a fresh headless
`claude -p` in the demo repo with the step's prompt (the prompts never name the kit; the agent finds the protocol the way a new agent would), a `person` step does what the
owner would do (install the kit, approve the touch points, accept reviewed rows). The agent's output goes to files in `DIR.runs/`, never to the terminal. Whatever the agent left
uncommitted is committed afterwards and reported. The agent may run any shell command inside the demo folder, so use this only on a disposable repo, and set `--max-usd`.

A live run is different every time: the result is a set of observations (did a task start, is there a LOG row for it, was the backup taken, was the plan's conflict
noticed), not pass or fail. `make_tour.py` builds the tour page from the repo like for a scripted demo, and says that the work was done by an agent.
`--agent codex` runs `codex exec -s workspace-write` instead (the model is the person's Codex default unless `--model` is given; no spend cap, only `--timeout`). Codex's headless sandbox does not let
the agent write inside `.git`, so it cannot commit (an interactive Codex session can): the runner commits what it left, as the person would, and the report says so. That is a finding about Codex, not a fault of the run.
`--agent-cmd` replaces `claude -p` (the prompt is appended as the last argument); the tests use a fake agent that way. Python 3.9+, standard library only."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_demo as M  # noqa: E402

TOOLS = ["Bash", "Edit", "Write", "Read", "Glob", "Grep"]


class Run:
    """What a person step can do: run a command in the demo repo with the normal environment (the person's own identity is the repo-local one make_demo set)."""
    def __init__(self, out: Path, kit: Path, runs: Path):
        self.out, self.kit, self.runs = out, kit, runs

    def sh(self, *cmd, check: bool = True) -> subprocess.CompletedProcess:
        env = {**os.environ, "COLLAB_WHO": "human"}              # the runner acts as the person: its commits and kit commands must not be labelled with the agent this runner happens to run under
        r = subprocess.run([str(c) for c in cmd], cwd=self.out, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
        if check and r.returncode != 0:
            raise M.DemoError(f"{' '.join(map(str, cmd))} failed (exit {r.returncode}):\n{r.stdout}\n{r.stderr}")
        return r

    def git(self, *args, check: bool = True) -> subprocess.CompletedProcess:
        return self.sh("git", *args, check=check)

    def commit(self, message: str, verify: bool = True) -> bool:
        """Commit everything that changed (hooks run: this is the person's commit; the runner's own record passes verify=False). False when there was nothing to commit."""
        if not self.git("status", "--porcelain").stdout.strip():
            return False
        self.git("add", "-A")
        self.git("commit", "-q", *([] if verify else ["--no-verify"]), "-m", message)
        return True

    def write(self, rel: str, text: str) -> None:
        p = self.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def read(self, rel: str) -> str:
        return (self.out / rel).read_text()


def agent_command(prompt: str, model: str, usd: float, agent_cmd: str = "", agent: str = "claude", cwd: Path | None = None, last: Path | None = None) -> list:
    if agent_cmd:
        return shlex.split(agent_cmd) + [prompt]
    if agent == "codex":
        exe = shutil.which("codex")
        if not exe:
            raise M.DemoError("`codex` is not on PATH; give --agent-cmd or install Codex")
        return [exe, "exec", "-s", "workspace-write", "-C", str(cwd or "."), "-o", str(last or "last.txt")] + (["-m", model] if model else []) + [prompt]
    exe = shutil.which("claude")
    if not exe:
        raise M.DemoError("`claude` is not on PATH; give --agent-cmd or install Claude Code")
    return [exe, "-p", prompt, "--model", model, "--permission-mode", "acceptEdits", "--allowedTools", *TOOLS,
            "--setting-sources", "project,local", "--max-budget-usd", str(usd), "--output-format", "json"]


def head(run: Run) -> str:
    return run.git("rev-parse", "HEAD").stdout.strip()


def usage_dir(out: Path) -> str:
    toml = (out / "collab.toml").read_text().split("[legacy]")[0] if (out / "collab.toml").exists() else ""
    m = re.search(r'^usage = "([^"]+)"', toml, re.M)
    return (m.group(1) if m else "plan/usage").rstrip("/") + "/"


def leftover_kind(files: list, usage: str) -> str:
    """Only the usage ledger: the end-of-session hook writes it after the agent's last commit, so this is expected. Anything else is work the agent did not commit."""
    if not files:
        return ""
    return "usage ledger only" if all(f.startswith(usage) for f in files) else "files: " + ", ".join(f for f in files if not f.startswith(usage))[:200]


def provenance(run: Run) -> list:
    """Who the records say did the work: the LOG's `by` cells, the task journal's `by_agent`, the commits' `Agent:` trailers. Read from the repo, not from what the agent said."""
    out = []
    toml = (run.out / "collab.toml").read_text().split("[legacy]")[0] if (run.out / "collab.toml").exists() else ""
    m = re.search(r'^log = "([^"]+)"', toml, re.M)
    log = run.out / (m.group(1) if m else "plan/LOG.md")
    text = log.read_text() if log.is_file() else ""
    if re.search(r"^\|\s*Date\s*\|.*\|\s*By\s*\|?\s*$", text, re.I | re.M):
        cells = [[c.strip() for c in l.strip().strip("|").split("|")] for l in text.splitlines() if re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", l)]
        by = [c[4] for c in cells if len(c) >= 5 and c[4]]
        out.append(f"LOG rows with a `by` cell: {len(by)} of {len(cells)}; values: {', '.join(sorted(set(by))) or 'none'}")
    ev = []
    for f in sorted((run.out / usage_dir(run.out)).glob("tasks_*.jsonl")) if (run.out / usage_dir(run.out)).is_dir() else []:
        for l in f.read_text().splitlines():
            try:
                ev.append(json.loads(l))
            except ValueError:
                pass
    if ev:
        kinds = sorted({f"{e.get('by_agent', 'not recorded')}/{e.get('by_model', '-')}" for e in ev})
        out.append(f"task journal: {len(ev)} event(s); who issued them: {', '.join(kinds)}")
    log_out = run.git("log", "--format=%(trailers:key=Agent,valueonly,separator=;)").stdout.split("\n")
    seen = [x for x in log_out if x.strip()]
    out.append(f"commits with an `Agent:` trailer: {len(seen)} of {len(log_out) - 1}; values: {', '.join(sorted(set(seen))) or 'none'}")
    return out


def agent_step(run: Run, step: dict, n: int, model: str, usd: float, timeout: int, agent_cmd: str, agent: str = "claude") -> dict:
    before = head(run)
    rec = {"id": step["id"], "title": step["title"], "kind": "agent", "prompt": step["prompt"]}
    outf, errf = run.runs / f"step-{n}.out.json", run.runs / f"step-{n}.err.txt"
    lastf = run.runs / f"step-{n}.last.txt"
    t0 = time.time()
    env = {k: v for k, v in os.environ.items() if k not in ("COLLAB_ROOT", "COLLAB_NOW", "COLLAB_CLAUDE_HOME", "COLLAB_CODEX_HOME", "COLLAB_WHO")}
    with outf.open("w") as fo, errf.open("w") as fe:
        try:
            r = subprocess.run(agent_command(step["prompt"], model, usd, agent_cmd, agent, run.out, lastf), cwd=run.out, env=env, stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, timeout=timeout)
            rec["exit"] = r.returncode
        except subprocess.TimeoutExpired:
            rec["exit"] = "timeout"
    rec["seconds"] = round(time.time() - t0)
    if agent == "codex" and not agent_cmd:
        rec.update(cost_usd=None, turns=None, session=None, final=(lastf.read_text() if lastf.exists() else "")[:4000])
    else:
        try:
            data = json.loads(outf.read_text() or "{}")
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        rec.update(cost_usd=data.get("total_cost_usd"), turns=data.get("num_turns"), session=data.get("session_id"), final=str(data.get("result", ""))[:4000])
    files = [l[3:].strip().strip('"') for l in run.git("status", "--porcelain").stdout.splitlines()]
    kind = leftover_kind(files, usage_dir(run.out))
    left = False
    if files:
        msg = f"Left uncommitted after step {step['id']} ({step['title']}): {kind}; committed by the runner"
        try:
            left = run.commit(msg)
        except M.DemoError as e:                     # the person's commit hooks refused it: record that, then commit without them so the run can go on
            rec["hook_refused"] = str(e).strip().splitlines()[-1][:200] if str(e).strip() else "refused"
            run.git("add", "-A")
            run.git("commit", "-q", "--no-verify", "-m", msg + " (a commit hook refused it)")
            left = True
    rec["leftover"] = kind if left and not step.get("uncommitted_ok") else ("" if not left else "expected")
    if agent == "codex" and left and kind != "usage ledger only":
        rec["leftover"] = "sandbox: the agent could not commit; the runner did"
    rec["commits"] = [h for h in run.git("rev-list", "--reverse", "--abbrev-commit", "--abbrev=12", f"{before}..HEAD").stdout.split()]
    return rec


def person_step(run: Run, step: dict) -> dict:
    before = head(run)
    rec = {"id": step["id"], "title": step["title"], "kind": "person", "prompt": step.get("story", "")}
    step["run"](run)
    run.commit(step.get("commit", step["title"]))
    rec["commits"] = [h for h in run.git("rev-list", "--reverse", "--abbrev-commit", "--abbrev=12", f"{before}..HEAD").stdout.split()]
    return rec


def start(name: str, out: Path, kit: Path | None = None) -> tuple:
    """The starting state (no episodes replayed, the kit installed as `make_demo` does for a greenfield demo), then the demo's own live setup."""
    mod, _ = M.load_recipe(name)
    live = getattr(mod, "LIVE", None)
    if not live:
        raise M.DemoError(f"demo {name!r} has no LIVE section")
    saved = os.environ.get("COLLAB_WHO")
    os.environ["COLLAB_WHO"] = "human"                     # the starting state is built by the runner as the person, whatever agent the runner itself runs under
    try:
        out = M.make(name, out, kit, at_episode=1)
    finally:
        if saved is None:
            os.environ.pop("COLLAB_WHO", None)
        else:
            os.environ["COLLAB_WHO"] = saved
    runs = out.with_name(out.name + ".runs")
    runs.mkdir(exist_ok=True)
    run = Run(out, (kit or M.REPO / "kit").resolve(), runs)
    run.git("config", "user.name", M.IDENT["name"])
    run.git("config", "user.email", M.IDENT["email"])
    for rel, text in live.get("files", {}).items():
        run.write(rel, text)
    if live.get("setup"):
        live["setup"](run)
    run.commit("Live run: the plan and the starting state")
    return mod, live, run


def execute(name: str, out: Path, model: str | None = "haiku", usd: float = 1.5, timeout: int = 1200, only=None, agent_cmd: str = "", kit: Path | None = None, agent: str = "claude") -> dict:
    mod, live, run = start(name, out, kit)
    steps, results = live["steps"], []
    for i, st in enumerate(steps, 1):
        if only and st["id"] not in only:
            continue
        print(f"step {st['id']}: {st['title']} ({st['kind']})", flush=True)
        try:
            rec = agent_step(run, st, i, model, usd, timeout, agent_cmd, agent) if st["kind"] == "agent" else person_step(run, st)
        except (M.DemoError, RuntimeError) as e:
            rec = {"id": st["id"], "title": st["title"], "kind": st["kind"], "prompt": st.get("story", st.get("prompt", "")), "exit": f"failed: {str(e)[:300]}", "commits": []}
        results.append(rec)
        print(f"  -> exit {rec.get('exit', 'ok')}, {len(rec['commits'])} commit(s)" + (f", left: {rec['leftover']}" if rec.get("leftover") else ""), flush=True)
        if rec.get("exit") not in (None, 0):
            break                                                   # an agent that failed or timed out: stop, the report says where
    notes = (live["observe"](run, results) if live.get("observe") else []) + provenance(run)
    summary = {"demo": name, "agent": agent, "model": model or "the Codex default", "max_usd_per_step": usd, "steps": results, "observations": notes}
    (run.runs / "run.json").write_text(json.dumps(summary, indent=2) + "\n")
    (run.runs / "REPORT.md").write_text(report_md(summary))
    mf = json.loads((run.out / M.MANIFEST).read_text())
    mf.update(mode="live", ledger="real: recorded by the kit's hooks from the agent's own transcripts",
              live={"agent": agent if not agent_cmd else "fake", "model": model or "the Codex default", "max_usd_per_step": usd},
              episodes=[{"id": r["id"], "title": r["title"], "story": ("Prompt given to the agent: " + r["prompt"]) if r["kind"] == "agent" else r["prompt"], "commits": r["commits"]} for r in results],
              episodes_replayed=len(results), episodes_total=len(steps))
    (run.out / M.MANIFEST).write_text(json.dumps(mf, indent=2, sort_keys=True) + "\n")
    run.commit("Demo manifest (live run record)", verify=False)       # the runner's own record: a person's hook has no say in it
    return summary


def setup_text(name: str, out: Path, live: dict) -> str:
    """What to do by hand after `--setup-only`: the repo is ready, and each step is listed with the exact prompt the runner would have given the agent."""
    lines = [f"The starting state of demo {name!r} is ready in {out}", "",
             "Work in it as if it were your project:", f"  cd {out}", "  claude        # or: codex   (an interactive session: type each prompt below, or paste it)", "",
             "Watch the records grow as you go, in a second terminal or the browser:", f"  python3 {out}/collab/view.py --root {out} --open", ""]
    for st in live["steps"]:
        what = st.get("prompt") if st["kind"] == "agent" else st.get("story", "")
        lines += [f"Step {st['id']}  [{st['kind']}]  {st['title']}", f"    {what}", ""]
    lines += ["Steps marked [person] are yours: the live runner does them from the command line (see demos/c/QUICKSTART.md for the commands and the consent pages).",
              "Nothing here is recorded as a live run; there is no report. `git log` and the viewer show what happened."]
    return "\n".join(lines)


def report_md(s: dict) -> str:
    out = [f"# Live run of demo `{s['demo']}` (agent `{s.get('agent', 'claude')}`, model `{s['model']}`" + (f", up to ${s['max_usd_per_step']} per agent step)" if s.get("agent", "claude") == "claude" else ")"), "",
           "| Step | Who | Exit | Seconds | Turns | Cost USD | Commits | Left uncommitted |", "|---|---|---|---|---|---|---|---|"]
    for r in s["steps"]:
        out.append(f"| {r['id']}. {r['title']} | {r['kind']} | {r.get('exit', '-')} | {r.get('seconds', '-')} | {r.get('turns') or '-'} | {r.get('cost_usd') if r.get('cost_usd') is not None else '-'} | {len(r['commits'])} | {r.get('leftover') or 'no'} |")
    out += ["", "## Observations (not pass or fail: a live run differs every time)", ""] + [f"- {o}" for o in s["observations"]]
    for r in s["steps"]:
        if r["kind"] == "agent":
            out += ["", f"## Step {r['id']}: what the agent said at the end", "", r.get("final") or "(nothing captured: see the step's .out.json and .err.txt)"]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("demo", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--agent", default="claude", choices=["claude", "codex"])
    ap.add_argument("--model", default=None, help="default: haiku for claude, the Codex config default for codex")
    ap.add_argument("--max-usd", type=float, default=1.5)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--only", default="")
    ap.add_argument("--agent-cmd", default="")
    ap.add_argument("--kit")
    ap.add_argument("--report")
    ap.add_argument("--setup-only", action="store_true", help="build the starting state and list the steps and prompts; start no agent (you work in the repo yourself)")
    a = ap.parse_args(argv)
    try:
        if a.report:
            print((Path(a.report).resolve().with_name(Path(a.report).resolve().name + ".runs") / "REPORT.md").read_text(), end="")
            return 0
        if not a.demo or not a.out:
            ap.error("give a demo and --out DIR, or --report DIR")
        if a.setup_only:
            _, live, run = start(a.demo, Path(a.out), Path(a.kit) if a.kit else None)
            print(setup_text(a.demo, run.out, live))
            return 0
        only = {int(x) for x in a.only.split(",") if x}
        model = a.model if a.model or a.agent == "codex" else "haiku"
        s = execute(a.demo, Path(a.out), model, a.max_usd, a.timeout, only, a.agent_cmd, Path(a.kit) if a.kit else None, a.agent)
    except (M.DemoError, OSError) as e:
        print(f"live: {e}", file=sys.stderr)
        return 2
    print(report_md(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
