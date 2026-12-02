# Resume note (written 2026-12-02 for the agent that picks this up; read this first)

## What this project is
`collab-kit`: a framework that lets several people and several coding agents (Claude Code, Codex) work in one git repo with a shared, in-repo
memory: a one-line-per-event LOG, a living task doc per task, a work queue, and a usage ledger (API calls, tokens, model, effort, user; counts only).
It grew out of an earlier data-pipeline repo (`<origin project folder>`) and is being generalized here. The origin project is only
The origin and the first test case; do not work in it from here.

## Where everything is
- This repo: `/Users/royanin/Sites/fun/collab-kit`, branch `main`, about 13 local commits, **nothing pushed** (never push or merge without the owner's go-ahead).
  Commits use the global git identity and end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- `docs/DESIGN.md`: the plan (sections 1 to 15). **Section 15 is the decision log**; read it, then the section it points to. `docs/usage_ledger_design.md`: the old
  origin-era ledger note (to be merged into DESIGN 6.1 to 6.5). `docs/notes/2026-12-02_retrofit_rehearsal.md`: results of the first rehearsal.
- `kit/`: the installable material. `kit/tools/` (config reader, ledger, task journal, LOG check, doctor), `kit/hooks/`, `kit/githooks/`, `kit/claude/settings.json`,
  `kit/templates/*.tmpl`, `kit/tests/test_collab.py` (35 tests). `demos/`: README and `demos/examples/task_doc_example.md` only; **no demos are built**.
- The rehearsal copy (a clone, safe to delete): `/Users/royanin/Sites/fun/collab-kit-rehearsal`, branch `collab/adopt`. Its findings table:
  `plan/review/2026-12-02-retrofit-rehearsal.md` (22 findings, F1 to F22). It still holds the pre-fix kit on purpose.
- There is **no `plan/`, `AGENTS.md` or LOG in this repo yet**: it has not adopted its own kit (that is the point of the rehearsal and of the `adopt` build).

## What exists and works
Tools tested on Python 3.9 and 3.12: `python3 -W error::ResourceWarning -m unittest discover -s kit/tests` (run from the repo root; one test skips on 3.9).
Ledger reads Claude Code and Codex transcripts and was checked against the origin project's real data; hooks (pre-commit, Claude Stop/SessionStart/SessionEnd) work and
report their own failures to `.collab/hook_errors.log`; `kit/tools/doctor.py` checks the setup.
**Not built:** the `adopt`/`init`/`upgrade` command, the inventory, the Gate A and Gate B flow, the `.tmpl` renderer, guardrails Z1/Z2/Z4/Z5/Z7, `make_demo`, the demos,
the private window and `forget`, per-user task journal (Q8), the LOG date-order lint and `.gitattributes` (Q9), the viewer, the backfill, the ledger import (Q12).

## Decisions in one glance (details: DESIGN section 15)
Folder `collab-kit`; global git identity; undated doc names; Z3 dropped. Demos A (data pipeline + static site) and B (CLI tool), generated into their own repos outside this
one, data bundled and seeded. One repo with zones `kit/`, `demos/`, `docs/`, `plan/`. Adoption never overwrites an existing file: kit-owned files only, kit block in
`AGENTS.md` between `collab:begin/end` markers (retrofit: only after the person approves the diff; greenfield: no questions), kit code in `collab/`, one-shot approval list.
One task journal per person; `merge=union` for LOG.md. Examples live in `demos/`, templates are `*.tmpl`. Context sources: ask with detected candidates plus free text;
two gates (A: folders to read, B: line-by-line include/exclude of drafts and of outside sessions); outside sessions may be imported as flagged usage counts, counted locally.
A "fact file" is a per-task doc (plan first, updated as work proceeds), not the structural files.

## Suggested next steps (the owner has not picked one)
1. Re-run the rehearsal on the fixed kit to confirm F1, F7, F9, F12, F22 end to end (cheap).
2. Build the first `adopt` pieces from the findings table (inventory with the ignore rules, approval list, `.tmpl` rendering with `tools/` rewritten to the kit dir, additions-only check).
3. Step 1 guardrails, then `make_demo` and demo A, then B (DESIGN 4.1a build order).
Open decisions: second adopter (suggested a sibling project), extraction tool, macOS/Linux-only for v0.1, `counts-only` default, ledger dates in UTC or local, sample-material repo later (DESIGN 14).

## How the owner likes to work (keep doing this)
- Discuss before writing or changing code when asked; otherwise act. Give a bulleted review list after each chunk of work and stop for review.
- Put questions as multiple choice with pros and cons and a recommendation; **record every decision in the plan doc** (section 15) as it is made.
- Be honest about what was tested and what was not; state limits. Use they/them for anyone whose pronouns are unstated. Do not push, merge or delete without being asked.
- Scratch files go in the session scratchpad, not `/tmp`.

## Environment gotchas
- `python3` is **not the same in every shell call**: sometimes `/usr/bin/python3` (3.9.6), sometimes the conda env `/opt/anaconda3/envs/<env>/bin/python3` (3.12). Test on both.
- Running `claude -p` from inside a Claude Code session made the parent's tool output unreadable once: redirect nested agent output to files and use `< /dev/null`.
  `codex exec -s read-only -C <dir> -o <file> "<prompt>"` worked. Both agents answered correctly from the installed AGENTS block.
- Agent transcripts: Claude `~/.claude/projects/<cwd with every non-alphanumeric as '-'>/<session>.jsonl`, Codex `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`; the ledger
  scopes sessions by the launch directory recorded inside them.

## Loose ends on the origin side (not in this repo)
- In the origin repo the task `2026-11-05-collab-seed-extraction` was started in its task journal and **never ended**, so later the origin project sessions are attributed to it until
  `python3 tools/task.py end` is run there. That repo also has uncommitted ledger changes (`plan/usage/*`), a deleted `plan/review/2026-10-28_usage_ledger.md` (moved here),
  and several untracked `/export` text files in its root. The owner decides what to do with them.
