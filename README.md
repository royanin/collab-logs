# collab_agent_human

A framework for several people and several coding agents (Claude Code, Codex, ...) to work in one repo with a shared,
in-repo memory: a one-line-per-event log, a living doc per task, a work queue, and a usage ledger (API calls, tokens,
model, effort, user; counts only). Grew out of an earlier data-pipeline project and is being generalized here.

**Status:** early. Design is in [`docs/DESIGN.md`](docs/DESIGN.md); the first generalized code is in [`kit/`](kit/).

## Layout (the zone rules are in DESIGN.md section 4.1a)

| Folder | What it is | Rule |
|---|---|---|
| [`kit/`](kit/) | What people install: tools, hooks, templates, protocol, kit tests | Never refers to `demos/` or `plan/` |
| [`demos/`](demos/) | Recipes that generate small demo repos (not built yet) | Inputs only; demo runs live outside this repo |
| [`docs/`](docs/) | Design and reference docs about the kit | Edited on purpose, not appended to |
| `plan/` (step 2) | This repo's own LOG, queue, task docs and usage ledger | Created when the repo adopts its own kit |

Run the kit's tests: `cd kit && python3 -m unittest discover -s tests`.
