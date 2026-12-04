# Resume note (rewritten 2026-12-02 after the long build session; read this first)

## What this project is
`collab-kit`: a framework that lets several people and several coding agents (Claude Code, Codex) work in one git repo with a shared, in-repo
memory: a one-line-per-event LOG, a living task doc per task, a work queue, and a usage ledger (API calls, tokens, model, effort, user; counts only).
It grew out of an earlier data-pipeline project and is generalized here. That project is only the origin: **do not work in it, and leave it out of docs, findings,
test data and approval lists** (the owner said so on 2026-12-02; an earlier session pointed the viewer at it without asking and had to clean up).

## Where everything is
- This repo: `/Users/royanin/Sites/fun/collab-kit`, branch `main`, 49 local commits, **nothing pushed** (never push or merge without the owner's go-ahead).
  Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. **Stage individual files, never a directory or `-A`**: an untracked conversation export
  (`docs/notes/2026-12-02-150314-...txt`) sits in `docs/notes/` on purpose and must not be committed or deleted without the owner's say. **Known problem:** a `git add docs kit plan` swept it into commit
  `36f87d7`, unnoticed for 11 commits; it was untracked again in `593d9c8` (file kept), but **local history still contains it**. There is no remote, so nothing was pushed. Before any push the history should be rewritten to
  drop it (owner's call; commit hashes after `36f87d7` would change). After every commit check `git show --stat HEAD` and that the file still shows as `??` in `git status`.
- `docs/DESIGN.md`: the plan. **Section 15 is the decision log**; sections 6.9, 7.3a, 10, 11 and 4.1a carry "Built 2026-12-02" notes saying what exists.
- `kit/`: the installable material (`tools/`, `hooks/`, `githooks/`, `claude/`, `templates/*.tmpl`, `tests/`). `demos/`: `make_demo.py`, recipes A (`bike_share`) and B (`csvpeek`), `tests/`, `z6_extractability.py`.
- This repo now keeps its own records: `plan/LOG.md`, `plan/open_work_next.md` (the queue: groups A to F), `plan/tasks/2026-12-02-build-backlog.md` (the running journal of the build). It has **not
  installed the kit into itself** (no hooks, so its own sessions show as 100% `unassigned`); that is a decision for the owner (it needs the Z5 drift check as a guard).
- Rehearsal clones (safe to delete, owner's call): `../collab-kit-rehearsal` (pre-fix kit, on purpose) and `../collab-kit-rehearsal2` (installed with the real installer; it predates the viewer and
  several tools, `adopt.py upgrade` would bring it up to date). Notes: `docs/notes/2026-12-02_retrofit_rehearsal.md` and `..._rehearsal2.md` (findings F1-F22, R1-R7, U1-U7).

## What exists and works (all tested on Python 3.9 and 3.12)
Run from the repo root: `python3 -W error::ResourceWarning -m unittest discover -s kit/tests` (278 tests) and `... -s demos/tests` (51 tests). One test skips on 3.9, one needs `COLLAB_SLOW=1` (Z6).
- **Records and ledger:** per-person task journals (`tasks_<user>.jsonl`, `task.py split-journal` migrates the old shared file), ledger for Claude and Codex with contract tests (a changed format fails loudly),
  private windows and `forget`, outside-session import (`list-outside`, `import`, flagged `_imported` file, `report --live-only`), the SessionStart nudge when no task is active, `COLLAB_NOW` for reproducible histories.
- **Checks:** `lint_log.py` (row shape, length, date order; pre-commit lints only the rows a commit adds), `doctor.py` (hooks interpreter, transcript expiry, LOG lint, edited kit files), `status.py` (drift report, `--strict` for CI),
  `secrets_scan.py` (backfill, candidate listing, opt-in pre-commit), guardrails Z2, Z4, Z5 (`adopt.py drift`) as tests, Z1 and Z7 in `demos/tests`, Z6 passes (`demos/z6_extractability.py`).
- **Adoption (`kit/tools/adopt.py`, run from the kit source):** `plan`, `inventory`, `install`, `approvals`, `apply`, `check`, `init` (greenfield), `upgrade`, `remove`, `join`, `prove` (starts the real agents), `drift`, `install --with-ci`.
- **Viewer (`kit/tools/view.py`):** read-only pages on 127.0.0.1 (overview, LOG with filters that apply as you change them, row and commit pages, queue incl. tables-only view, tasks, usage by 7 groupings, docs); `--export DIR` for static HTML.
- **Taken names (2026-12-03):** a project's own LOG, queue or task folder with the standard name is never read or used; the kit takes `<name>_kit_<n>` (or `--name`), `[legacy]` in `collab.toml` remembers the own file, and an agent harvests it for Gate B review (ADOPT step 5b; no script, so not yet tried with a real agent). Replaces the earlier use-in-place rule.
- **Backfill (`kit/tools/backfill.py`):** deterministic `draft` and `accept` (no model).
- **Demos:** scripted mode (no agent; synthetic ledger; tours say so) and **live mode** (`demos/live.py`, 2026-12-03): a real headless `claude -p` works demo A (greenfield, plan with planted conflicts) or C (history, own LOG, harvest); output goes to `<out>.runs/`; results in `docs/notes/2026-12-03_live_runs.md` (Haiku, four runs, about $0.40).
**Not built:** live mode for Codex, episode prompt files (9.5), episodes 5-8; backfill model tiers 2 and 3 and U6
(turning confirmed rows into `task:` pointers); `upgrade` does not re-propose changed touch points; the Codex path of `forget` has no test; `counts-only` mode; Windows is untested.

## Decisions in one glance (details: DESIGN section 15)
Folder `collab-kit`; global git identity; undated doc names; Z3 dropped. Demos A and B generated into their own repos outside this one. One repo with zones `kit/`, `demos/`, `docs/`, `plan/`.
Adoption never overwrites an existing file: kit block in `AGENTS.md` between markers (retrofit: only after the person approves the diff), kit code in `collab/`, one-shot approval list, two consent gates.
Q8 per-person journals and Q9 `merge=union` are built. Q13: local web interface, read-only first, consent pages are built (`consent.py`, separate from the read-only `view.py`, no JavaScript); one hash-allowed filter script is the only JavaScript in the viewer.

## Next steps (the owner has not picked one; nothing here needs a decision unless marked)
**Latest (2026-12-03, after live mode):** open for the owner: N2 (attribute `unassigned` calls?), N3 (backup rule on a first write), N5 (what live mode does next), I1/A3 (browser, interactive and Python 3.9 checks), L1 (publish, split demos). Scratch copies under the session scratchpad can be deleted on the owner's say.
1. **Owner:** try the viewer in a real browser (`python3 kit/tools/view.py --root <project> --open`; search box, cursor behaviour); run an interactive agent session in a rehearsal clone (trust prompts, SessionStart nudge); rehearse on a repo with real history.
2. **Owner decisions (queue row E1):** second adopter (suggested a sibling project), extraction tool (`git subtree split` now works, Z6 passed), macOS/Linux-only for v0.1, `counts-only` default. (Superseded: all answered 2026-12-03, see item 3.)
3. Rehearsal 3 done 2026-12-03 (`docs/notes/2026-12-03_rehearsal3.md`): consent pages, install, upgrade and `prove` on a fresh clone of this repo and on copies of two older projects; bugs fixed; open: O3 (a person in a browser), O4 (Python 3.9 live), O5 (backfill redrafts logged work, queue K1). Decided 2026-12-03: GitHub, MIT, download and run in a project folder; demos in a separate repo; public repo by subtree split of `kit/`; dogfooding after publish; the export was purged from local history (file on disk, excluded locally; backup clone in the scratchpad). Also decided: macOS/Linux only, UTC dates, rename `plan/review/` to `plan/tasks/` (not yet built, queue row G1), ledger default counts plus task attribution, subtree split. Name stays `collab-kit`; second adopter is a generated messy-history repo (queue H1). A kit feature for optional conversation export is queued as F2.
4. Build: rehearse on the clone and on copies of other repos (the owner allowed copies of the origin project on 2026-12-03), then live demo mode and prompts, backfill model tiers, `upgrade` touch-point re-proposals.

## How the owner likes to work (keep doing this)
- Discuss before writing or changing code when asked; otherwise act. Give a bulleted review list after each chunk of work and stop for review.
- Put questions as multiple choice with pros and cons and a recommendation; **record every decision in the plan doc** (section 15) as it is made.
- Be honest about what was tested and what was not; state limits. Use they/them for anyone whose pronouns are unstated. Do not push, merge or delete without being asked.
- Scratch files go in the session scratchpad, not `/tmp`.
- Test and demo data comes only from the repo or clone the owner names (the rehearsal clones, generated demos): never from the origin project. When something goes wrong in your own work, say so plainly and fix it (2026-12-02: an `add -A` swept the owner's untracked export into a commit; it was undone). Stage by explicit path.
- Say what was and was not verified (a browser check is not a unit test; headless Chrome is not a phone). Do not leave placeholder assertions in tests (`if False` slipped in three times and was caught on review).

## Environment gotchas
- `python3` is **not the same in every shell call**: sometimes `/usr/bin/python3` (3.9.6), sometimes the conda env `/opt/anaconda3/envs/<env>/bin/python3` (3.12). Test on both.
- Running `claude -p` from inside a Claude Code session made the parent's tool output unreadable once: redirect nested agent output to files and use `< /dev/null`.
  `codex exec -s read-only -C <dir> -o <file> "<prompt>"` worked. Both agents answered correctly from the installed AGENTS block.
- Agent transcripts: Claude `~/.claude/projects/<cwd with every non-alphanumeric as '-'>/<session>.jsonl`, Codex `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`; the ledger
  scopes sessions by the launch directory recorded inside them.
