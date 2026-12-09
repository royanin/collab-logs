#!/usr/bin/env python3
"""Generate a demo repo from a recipe (DESIGN 9.4 and 4.1a). The output is a pure function of (kit, recipe, seed): fixed clock, fixed identity.

    python3 demos/make_demo.py <a|b> --out DIR [--kit KITDIR] [--seed N] [--at-episode N] [--no-kit] [--force]
    python3 demos/make_demo.py --check DIR            # assert the demo's invariants (check_demo)

DIR must be OUTSIDE this repository (guard Z1: sessions launched there count in their own ledger), must not exist (`--force` deletes only a directory that
contains `.demo-manifest.json`). `--kit` is a kit source folder (it holds `tools/adopt.py`); the default is this repo's `kit/`. `--at-episode N` replays only the
episodes before N, so the repo stands as it was before episode N. This is the scripted mode: no agent runs; the usage ledger is synthetic and marked so
(session ids start with `demo-`). Generated repos are disposable.
`--no-kit` stops at the project as it stood before the kit (the baseline commit; for a retrofit recipe, its own history): no kit, no manifest, no fixed identity,
so a person installs the kit themselves with `adopt.py init`, as the demo quickstarts say. A demo that has a live plan (`LIVE["files"]`, for example `PLAN.md`) gets it as one more commit, because the quickstart prompts point at it."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
MANIFEST = ".demo-manifest.json"
IDENT = {"name": "Demo Dev", "email": "demo@example.com"}
# Must equal usage_ledger.FIELDS (a kit test guards this).
LEDGER_FIELDS = ["date", "agent", "git_user", "os_user", "session_id", "task_id", "model", "effort", "api_calls", "input_uncached",
                 "cache_read", "cache_write", "output", "reasoning", "active_s", "first_ts", "through_ts", "branch", "version"]


class DemoError(Exception):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def recipe_hash(recipe_dir: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(recipe_dir.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            h.update(f.relative_to(recipe_dir).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


class Ctx:
    """What a recipe's episodes can do. Everything goes through here so the clock, identity and environment stay fixed."""
    def __init__(self, out: Path, kit: Path, seed: int, name: str):
        self.out, self.kit, self.seed, self.name = out, kit, seed, name
        self.when = "2026-01-12T09:00:00Z"
        self.installed_kit = "collab"
        self.ledger: list = []
        self.commits: list = []          # short hash of every commit this run made, in order (the tour maps them to episodes)

    # clock
    def at(self, day: str, hhmm: str = "09:00") -> None:
        self.when = f"{day}T{hhmm}:00Z"

    @property
    def today(self) -> str:
        return self.when[:10]

    def env(self) -> dict:
        e = dict(os.environ)
        e.update(TZ="UTC", COLLAB_NOW=self.when, DEMO_TODAY=self.today, PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0",
                 GIT_AUTHOR_NAME=IDENT["name"], GIT_AUTHOR_EMAIL=IDENT["email"], GIT_COMMITTER_NAME=IDENT["name"], GIT_COMMITTER_EMAIL=IDENT["email"],
                 GIT_AUTHOR_DATE=self.when, GIT_COMMITTER_DATE=self.when, COLLAB_ROOT=str(self.out), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        for k in ("COLLAB_CLAUDE_HOME", "COLLAB_CODEX_HOME"):
            e[k] = str(self.out / ".collab" / "no-transcripts")          # a demo run never reads the person's real transcripts
        return e

    # files and processes
    def write(self, rel: str, text: str) -> None:
        p = self.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def append(self, rel: str, text: str) -> None:
        p = self.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(text)

    def read(self, rel: str) -> str:
        return (self.out / rel).read_text()

    def run(self, *cmd, check: bool = True, input: str | None = None) -> subprocess.CompletedProcess:
        r = subprocess.run([str(c) for c in cmd], cwd=self.out, env=self.env(), capture_output=True, text=True, input=input)
        if check and r.returncode != 0:
            raise DemoError(f"{' '.join(map(str, cmd))} failed (exit {r.returncode}):\n{r.stdout}\n{r.stderr}")
        return r

    def git(self, *args, check: bool = True) -> subprocess.CompletedProcess:
        return self.run("git", *args, check=check)

    def commit(self, message: str) -> None:
        self.flush_ledger()                 # usage recorded so far goes into this commit, so the ledger grows with the project
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", message)
        self.commits.append(self.git("rev-parse", "--short=12", "HEAD").stdout.strip())

    # the framework's records
    def task_start(self, slug: str, agent: str = "any") -> None:
        self.run(sys.executable, f"{self.installed_kit}/task.py", "start", slug, "--agent", agent)

    def task_end(self, agent: str = "any") -> None:
        self.run(sys.executable, f"{self.installed_kit}/task.py", "end", "--agent", agent)

    def record_path(self, key: str, default: str) -> str:
        """The path collab.toml gives a record (the kit uses another name when the project's own file took the standard one)."""
        toml = self.out / "collab.toml"
        m = re.search(rf'^{key} = "([^"]+)"', toml.read_text().split("[legacy]")[0], re.M) if toml.exists() else None
        return m.group(1) if m else default

    def log_row(self, area: str, what: str, pointer: str, by: str = "claude/claude-sonnet-5-5") -> None:
        """A LOG row. A scripted demo names the agent the story gives the work (`by`, default Claude); the cell is added only where the LOG's header has a `By` column."""
        rel = self.record_path("log", "plan/LOG.md")
        has_by = (self.out / rel).exists() and re.search(r"^\|\s*Date\s*\|.*\|\s*By\s*\|?\s*$", self.read(rel), re.I | re.M)
        self.append(rel, f"| {self.today} | `{area}` | {what} | {pointer} |" + (f" {by} · {IDENT['name']} |" if has_by else "") + "\n")

    def queue_set(self, rows: list) -> None:
        """Rewrite the queue table: rows are (id, item, status, next step, task doc)."""
        queue = self.record_path("queue", "plan/open_work_next.md")
        head = (self.read(queue).split("| ID |")[0])
        body = "| ID | Item | Status | Next step | Task doc |\n|---|---|---|---|---|\n" + "".join("| " + " | ".join(r) + " |\n" for r in rows)
        self.write(queue, head + body)

    def usage(self, agent: str, task: str, model: str, effort: str, calls: int, tokens: tuple, session: str, active_s: int = 600) -> None:
        """One synthetic ledger row (scripted mode has no real agent). tokens = (input_uncached, cache_read, cache_write, output)."""
        iu, cr, cw, out = tokens
        self.ledger.append({"date": self.today, "agent": agent, "git_user": IDENT["name"], "os_user": "demo", "session_id": f"demo-{session}", "task_id": task,
                            "model": model, "effort": effort, "api_calls": calls, "input_uncached": iu, "cache_read": cr, "cache_write": cw, "output": out,
                            "reasoning": out // 10, "active_s": active_s, "first_ts": self.when, "through_ts": self.when, "branch": "main", "version": "demo"})

    def flush_ledger(self) -> None:
        by_month: dict = {}
        for r in self.ledger:
            by_month.setdefault(r["date"][:7], []).append(r)
        for month, rows in by_month.items():
            p = self.out / "plan" / "usage" / f"{month}_Demo-Dev.csv"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("w", newline="") as f:
                w = csv.DictWriter(f, LEDGER_FIELDS)
                w.writeheader()
                for r in sorted(rows, key=lambda r: (r["date"], r["agent"], r["session_id"], r["task_id"])):
                    w.writerow(r)

    def task_doc(self, slug: str, title: str, status: str, queue: str, goal: str, plan: str, work: list, result: str, decisions: str, open_items: str) -> None:
        opened = self.read(f"plan/tasks/{slug}.md").split("opened:")[1].split("\n")[0].strip() if (self.out / f"plan/tasks/{slug}.md").exists() else self.today
        text = (f"---\ntask: {slug}\nstatus: {status}\nowner: {IDENT['name']}\nqueue: {queue}\nopened: {opened}\n---\n# {title}\n\n"
                f"## Goal and success criteria\n{goal}\n\n## Plan\n{plan}\n\n## Log of work\n" + "".join(f"- {w}\n" for w in work) +
                f"\n## Result\n{result}\n\n## Decisions and dead ends\n{decisions}\n\n## Open items\n{open_items}\n")
        self.write(f"plan/tasks/{slug}.md", text)


def load_recipe(name: str):
    d = HERE / name
    if not (d / "recipe.py").is_file():
        raise DemoError(f"no recipe {name!r}: expected demos/{name}/recipe.py")
    spec = importlib.util.spec_from_file_location(f"recipe_{name}", d / "recipe.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(d))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod, d


def kit_commit(kit: Path) -> str:
    r = subprocess.run(["git", "-C", str(kit), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True)
    dirty = subprocess.run(["git", "-C", str(kit), "status", "--porcelain", "--", str(kit)], capture_output=True, text=True).stdout.strip()
    return (r.stdout.strip() or "unknown") + ("+uncommitted" if dirty else "")


def make(name: str, out: Path, kit: Path | None = None, seed: int = 7, at_episode: int | None = None, force: bool = False, no_kit: bool = False) -> Path:
    out = out.expanduser().resolve()
    kit = (kit or REPO / "kit").resolve()
    if inside(out, REPO):                                                       # Z1
        raise DemoError(f"refusing --out inside this repository ({out}): a demo run must not leak into the kit's ledger and scope; use a folder outside it")
    if not (kit / "tools" / "adopt.py").is_file():
        raise DemoError(f"--kit {kit} is not a kit source folder (no tools/adopt.py); url@ref kits are not supported yet")
    if out.exists():
        if not force:
            raise DemoError(f"{out} exists; choose a new --out (a redo is a new directory), or --force to delete a directory that holds {MANIFEST}")
        if not (out / MANIFEST).is_file():
            raise DemoError(f"--force refuses to delete {out}: it has no {MANIFEST}, so it is not a generated demo")
        shutil.rmtree(out)
    mod, rdir = load_recipe(name)
    episodes = mod.EPISODES
    upto = len(episodes) if at_episode is None else max(0, min(at_episode - 1, len(episodes)))
    out.mkdir(parents=True)
    ctx = Ctx(out, kit, seed, mod.NAME)
    ctx.git("init", "-q", "-b", "main")
    ctx.git("config", "user.name", IDENT["name"])
    ctx.git("config", "user.email", IDENT["email"])
    ctx.at(mod.START_DAY, "08:00")
    mod.baseline(ctx)
    if no_kit:
        if not getattr(mod, "RETROFIT", False):
            ctx.commit("Baseline: the project before the kit")
        plan = getattr(mod, "LIVE", {}).get("files", {})                       # the plan the quickstart's prompts point at: part of the project, not of the kit
        if plan:
            for rel, text in plan.items():
                ctx.write(rel, text)
            ctx.commit("Add the plan")
        ctx.git("config", "--unset", "user.name")                                # the person's own git identity applies from here
        ctx.git("config", "--unset", "user.email")
        return out
    if getattr(mod, "RETROFIT", False):
        pass                              # the recipe's baseline is a whole history of its own commits; its episodes adopt the kit step by step
    else:
        ctx.commit("Baseline: the project before the kit")
        ctx.at(mod.START_DAY, "08:30")
        ctx.run(sys.executable, kit / "tools" / "adopt.py", "init", "--target", ".", "--project", mod.NAME, "--kitdir", ctx.installed_kit)
        mod.configure(ctx)
        ctx.commit("Install the collaboration kit (adopt.py init)")
    log = []
    for ep in episodes[:upto]:
        first = len(ctx.commits)
        ep["run"](ctx)
        log.append({"id": ep["id"], "title": ep["title"], "story": ep.get("story", ""), "commits": ctx.commits[first:]})
    ctx.flush_ledger()
    manifest = {"demo": mod.NAME, "recipe": name, "recipe_hash": recipe_hash(rdir), "kit_commit": kit_commit(kit), "seed": seed, "mode": "scripted",
                "episodes_replayed": upto, "episodes_total": len(episodes), "episodes": log, "ledger": "synthetic (scripted mode: session ids start with demo-)",
                "data_checksums": {p.relative_to(out).as_posix(): sha256(p.read_bytes()) for p in sorted((out / "data" / "raw").glob("*")) if p.is_file()}
                if (out / "data" / "raw").is_dir() else {}}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    ctx.at(mod.START_DAY if upto == 0 else ctx.today, "18:00")
    ctx.commit("Demo manifest and synthetic ledger")
    return out


def check(out: Path) -> list:
    """check_demo: invariants, not exact text. Returns a list of failures (empty = pass)."""
    out = out.resolve()
    bad = []
    mf = out / MANIFEST
    if not mf.is_file():
        return [f"{MANIFEST} missing: not a generated demo"]
    m = json.loads(mf.read_text())
    if m.get("mode") == "live":
        return ["this is a live run, whose result is a set of observations, not invariants: python3 demos/live.py --report " + str(out)]
    mod, rdir = load_recipe(m["recipe"])
    if m["recipe_hash"] != recipe_hash(rdir):
        bad.append("the recipe changed since this demo was generated (recipe hash differs)")
    toml = (out / "collab.toml").read_text().split("[legacy]")[0] if (out / "collab.toml").exists() else ""
    rec = lambda key, default: (re.search(rf'^{key} = "([^"]+)"', toml, re.M) or [None, default])[1]
    tasks_dir, log_path = out / rec("tasks", "plan/tasks"), out / rec("log", "plan/LOG.md")
    docs = [d for d in sorted(tasks_dir.glob("*.md")) if not d.name.endswith("_drafts.md")] if tasks_dir.is_dir() else []
    open_docs = [d.name for d in docs if "status: done" not in d.read_text()[:300]]
    if m["episodes_replayed"] == m["episodes_total"] and open_docs:
        bad.append(f"task docs not closed: {', '.join(open_docs)}")
    log = log_path.read_text() if log_path.is_file() else ""
    for d in docs:
        slug = d.stem
        if f"task:{slug}" not in log:
            bad.append(f"no LOG row for task {slug}")
    env = dict(os.environ, COLLAB_ROOT=str(out), PYTHONDONTWRITEBYTECODE="1")          # checking must not leave files behind
    waiting = getattr(mod, "RETROFIT", False) and not (out / "collab" / "lint_log.py").is_file()        # a retrofit demo before its first episode has no kit yet
    lint = subprocess.run([sys.executable, str(out / "collab" / "lint_log.py")], cwd=out, env=env, capture_output=True, text=True) if not waiting else None
    if lint is not None and lint.returncode != 0:
        bad.append("LOG lint: " + lint.stdout.strip().splitlines()[0] if lint.stdout.strip() else "LOG lint failed")
    rows = []
    for f in sorted((out / "plan" / "usage").glob("*.csv")):
        with f.open(newline="") as fh:
            rows += list(csv.DictReader(fh))
    agents = {r["agent"] for r in rows}
    tasks = {r["task_id"] for r in rows if r["task_id"] != "unassigned"}
    complete = m["episodes_replayed"] == m["episodes_total"]
    need_tasks = mod.EXPECT["tasks"] if "tasks" in mod.EXPECT and complete else (0 if "tasks" in mod.EXPECT else m["episodes_replayed"])
    if m["episodes_replayed"] and (len(tasks) < need_tasks or (complete and len(agents) < mod.EXPECT["agents"])):
        bad.append(f"ledger has {len(agents)} agent(s) and {len(tasks)} task(s); expected at least {mod.EXPECT['agents'] if complete else 1} and {need_tasks}")
    doc = subprocess.run([sys.executable, str(out / "collab" / "doctor.py")], cwd=out, env=env, capture_output=True, text=True) if not waiting else None
    fails = [l for l in doc.stdout.splitlines() if l.startswith("FAIL")] if doc else []
    if fails:
        bad.append("doctor: " + fails[0])
    bad += mod.check(out, m)
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("demo", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--kit")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--at-episode", type=int)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-kit", action="store_true", help="stop before the kit is installed: the starting project only, for the quickstarts")
    ap.add_argument("--check")
    a = ap.parse_args(argv)
    try:
        if a.check:
            bad = check(Path(a.check))
            print("check_demo: PASS" if not bad else "check_demo: FAIL\n  " + "\n  ".join(bad))
            return 1 if bad else 0
        if not a.demo or not a.out:
            ap.error("give a demo (a or b) and --out DIR, or --check DIR")
        out = make(a.demo, Path(a.out), Path(a.kit) if a.kit else None, a.seed, a.at_episode, a.force, a.no_kit)
    except DemoError as e:
        print(f"make_demo: {e}", file=sys.stderr)
        return 2
    if a.no_kit:
        print(f"generated {out} (no kit installed)\nnext: cd {out} && python3 <kit>/tools/adopt.py init --target .")
        return 0
    print(f"generated {out}\nnext: python3 {Path(__file__).name} --check {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
