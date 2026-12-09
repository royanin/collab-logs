# Demo showcase trial: three ways to show a finished project on GitHub

Date: 2026-12-08. Design: [DESIGN.md 9.7](../DESIGN.md). Nothing was pushed; the trial is a scratch repo on the owner's machine.

## Why

The owner wants each demo to have a quickstart, and wants a visitor to see what a finished project looks like (the viewer) without running anything, with the caveat that a real run differs.
A zip of a fully run demo was rejected: it is a binary that cannot be diffed, it goes stale as the kit changes, it is one non-repeatable agent run, and a live ledger carries the login name.

## What was built

- `make_demo.py --no-kit` (`demos/make_demo.py`, test `Safety.test_no_kit_stops_before_the_install...`): the starting project only, no kit, no manifest, no fixed git identity. `adopt.py init --target .` ran cleanly on the demo A output; not run on C.
- A throwaway script built `~/collab-demos/showcase-trial` from a scripted demo A tour (`make_tour.py`, with and without `--screenshots`). It is not in the repo; if an option is chosen, it becomes a real script in `demos/`.

| Option | Where | Command to see it |
|---|---|---|
| 1. `gh-pages` (orphan branch, site at the root, landing page, `.nojekyll`) | `~/collab-demos/showcase-trial-gh-pages/` (a `git worktree`) | `open ~/collab-demos/showcase-trial-gh-pages/index.html` |
| 2. `showcase` (orphan branch, README plus screenshots) | `~/collab-demos/showcase-trial-showcase/` | open `README.md` in an editor or push it to see GitHub render it |
| 3. `docs/showcase/a/` on `main`, with a `.gitattributes` `-diff linguist-generated` line | `~/collab-demos/showcase-trial/` (branch `main`) | `open ~/collab-demos/showcase-trial/docs/showcase/a/index.html` |

`git branch -v` and `git ls-tree --name-only gh-pages` in `showcase-trial` show the branches. Each is about 1 MB; the tour is 111 files.

## Findings

- Building the tour twice from one demo gives byte-identical output, so a committed export would diff empty unless the kit, recipe or viewer changed. Not tested across separate generations of the kit.
- A search of the demo A export found no login name, home path or absolute path (the scripted demo has a fixed identity). A live-run export would need scrubbing.
- GitHub shows `.html` files as source, which is the weakness of option 3 without Pages. Option 2's screenshots render but cannot be clicked.
- Demo A's `PLAN.md` is added by the live recipe, not its baseline, so `--no-kit` output has no plan to point an agent at. Needs a decision.

## Open

Choice of option (leading: 1); the real export script; scrubbing for live runs; `PLAN.md` for A; the two quickstarts; caching the scripted build by (kit version, recipe hash, seed).

## Update, later on 2026-12-08

- Demos A and C were re-run live (Claude Haiku, kit `bfd2f23`); demo B was run by hand (Codex for tasks 1 and 2, Claude for 3 and 4). All three pages are in the `gh-pages` trial. B's page was built from a copy of the project with a hand-made manifest and the owner's name replaced by "Demo Dev" in the export. The three pages are about 5.9 MB together.
- Codex committed itself in the interactive session: its commits carry `Agent: codex/gpt-6.1-sol` (DESIGN 6.10).
- **Unassigned calls in B (11 of 38).** The ledger rows show where they fall: the Codex session (one session for both tasks) has 9, before its first `task start`, between its `end` and the next `start`, and after the last `end` (the final commit and message); the Claude session has 2, before its first `start`. Neither agent ended its tasks the same way: Codex ended each task before committing, Claude never ended its tasks. The transcript holds 15 distinct calls and the ledger has 15, so leaving Claude early lost nothing. The cause is the order of the routine (orient, start, work, end, commit), not a recording fault. Queue row V4.
- The owner's order of work from here: first make the package complete with the demos (V1 to V5), then check install on an existing project (W1), then upgrade (W2).

## Decision, later on 2026-12-08

The owner closed the showcase options: the `gh-pages` branch is the approach, and the other layouts are dropped for now. Recorded in DESIGN 9.7 and queue row V2. The viewer now shows the attributed usage view (queue row V4), C's table has a footnote on the LOG count (it restarts at 0 after the install because the kit starts a separate LOG), and demo B has a live section (`live.py b`, queue row V5). The trial branch is still local and unpublished.

