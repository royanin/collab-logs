# demos/

Recipes that generate small, self-contained demo repos (DESIGN sections 9 and 4.1a). The point of a demo is for a person to see what to expect, so each can also be turned into a
click-through **tour** (`make_tour.py`, see `SCREENCAST.md`). **C** `tidy_shop` is a retrofit: a project with 21 commits, a hand-written LOG, `AGENTS.md` and its own hooks, into which the kit is
adopted step by step. **A** `bike_share`, a seeded data pipeline with a static site (traps: a trip in two
files, malformed rows, local vs UTC month bucketing; a production write behind a backup), and **B** `csvpeek`, a CSV summarizer CLI with tests (task docs, a Codex
handoff, no production write).

    python3 demos/make_demo.py a --out ~/collab-demos/a-1        # outside this repo (guard Z1); a redo is a new directory
    python3 demos/make_demo.py --check ~/collab-demos/a-1        # check_demo: invariants, not exact text
    python3 demos/make_demo.py b --out DIR --at-episode 3        # the repo as it stood before episode 3
    python3 demos/make_demo.py a --out DIR --kit /path/to/kit    # build from any kit source folder (it holds tools/adopt.py)
    python3 demos/make_tour.py DEMO_DIR --out TOUR_DIR [--screenshots]   # a click-through page: the project and its records, step by step

**To run a demo yourself with your own agent, start from the quickstarts:** [`a/QUICKSTART.md`](a/QUICKSTART.md) (a new project) and [`c/QUICKSTART.md`](c/QUICKSTART.md) (adding the kit to an existing one). Demo B has no quickstart yet.

This is the **scripted** mode: no agent runs; the history is replayed with a fixed clock and identity (the same inputs give an identical repo, guardrail Z7), the
kit is installed with `adopt.py init`, and the usage ledger is **synthetic** (session ids start with `demo-`; the manifest says so). A scripted demo shows the **shape** of the records; no agent ran, and its tour says so. For what a real agent does with the kit there is **live mode**:

    python3 demos/live.py a --out ~/collab-demos/live-a --model haiku --max-usd 1.5     # greenfield: a plan with two planted conflicts, no history
    python3 demos/live.py c --out ~/collab-demos/live-c --model haiku --max-usd 1.5     # a project with history and its own LOG: install, harvest, backfill, then plan steps
    python3 demos/live.py b --out ~/collab-demos/live-b --model haiku --max-usd 1.5     # a small tool built from PLAN.md in four steps (no data, nothing to back up)
    python3 demos/live.py a --out ~/collab-demos/mine --setup-only                      # the same starting state, no agent: you run the steps yourself in an interactive claude or codex session
    python3 demos/live.py --report ~/collab-demos/live-a                                 # the report again (also in <out>.runs/REPORT.md)

The starting state is built outside this repo, the kit is installed as a person would (steps marked *person*), and each *agent* step starts a fresh headless `claude -p` in the demo repo with a short prompt that never names the kit.
Its output goes to files in `<out>.runs/`. The agent may run any shell command in that folder, so use a disposable repo and a spend cap. The result is a report of **observations** (task started? LOG row? backup? was the plan's conflict noticed?),
not pass or fail; a run differs every time. `make_tour.py` builds a tour from the finished repo and says that an agent did the work. Claude only for now; `--agent-cmd` swaps in another command (the tests use a fake agent).

A recipe is inputs only: `recipe.py` (the episodes, with the project's code embedded), a seeded data generator where there is data, and `expected/answers.json`
(the answer key). Generated demo repos live **outside** this repository, because the ledger counts sessions by launch directory; this folder must never hold the
output of a run. `examples/` holds a worked task doc with invented content: a sample, not a record.

Tests: `python3 -m unittest discover -s demos/tests` (Z1, Z7, safety, check_demo, `--at-episode`, the retrofit demo and the tour). Z6, the extractability dry run
(`python3 demos/z6_extractability.py`, or `COLLAB_SLOW=1` with the tests), clones the committed history, splits `kit/` with `git subtree split`, runs the kit's tests on
the copy and builds both demos from it.

**Separate repo.** The demos are meant to live in their own repository, built from the kit: `git subtree split --prefix=demos` gives it with history. Nothing here depends on this repo's
`plan/` or `docs/`; `make_demo.py --kit` takes any kit source folder.
