# Retrofit rehearsal, 2026-12-02: highlights

A note, not a record: the full findings table is in the rehearsal copy. Written in the primary repo so the results are not left in a sandbox.

## What was done
The retrofit process of `docs/DESIGN.md` section 11 was followed by hand, by an agent, on a clone of this repo
(`/Users/royanin/Sites/fun/collab-kit-rehearsal`, branch `collab/adopt`, 4 commits; delete it any time). The real repo was not changed.
Steps run: preflight, inventory, install (prototype script), connect agents, fresh-agent test with Claude Code (`claude -p`) and Codex
(`codex exec`), backfill from in-repo sources only, review. No person approved anything: the approval list is marked NOT APPROVED, and the
19 origin-project transcripts were not read.

Where to look in the copy:
- findings table (22 rows): `plan/review/2026-12-02-retrofit-rehearsal.md`
- the one-shot approval list: `docs/collab/adoption_approvals.md`
- the `AGENTS.md` with its marked kit block, `CLAUDE.md`, `.gitattributes`, `docs/collab/ADOPT.md` (draft), `docs/collab/MANIFEST`
- inferred records: `plan/LOG.md` (6 rows), `plan/open_work_next.md` (9 rows); ledger: `plan/usage/`

## Results
- **0 existing files modified or deleted** by the install: `git diff --name-status main` showed 23 additions at the end.
- **Both agents learned the protocol from the files.** Claude (read-only, 5 s, 607 output tokens) summarized it correctly and said it had not opened
  `PROTOCOL.md`; Codex (read-only, 37 s) read both files and cited them. Claude's Stop hook ran in headless mode and recorded usage; the Codex session
  was picked up by the commit-time sweep (2 calls, model `gpt-5.6-sol`).
- **Backfill from the repo alone** gave 6 accurate LOG rows and 9 queue rows, but nothing before the first commit: the 10-28 design work, the 11-05
  extraction and the identity rewrite are invisible, and the import row dates the origin 12-01.
- Steps 0 to 5 took about 4 minutes of tool time.

## Findings that mattered
| Finding | Status |
|---|---|
| F12, F22 (critical): the hooks' `python3` was the system 3.9 with no `tomllib`; the ledger step failed silently and the LOG check printed an empty warning | **Fixed 2026-12-02** (kit: Python 3.9+ support, failure log, session notice, `doctor`, check exit codes; 12 new tests, one of which caught an invalid-JSON bug in the new session notice) |
| F7 (high): the AGENTS template did not fit the Q5 design | Fixed: split into `agents_project.md` and `agents_block.md` |
| F9 (high): the block pointed to `ADOPT.md`, which did not exist | Fixed in the kit (`templates/ADOPT.md`); the installer step that copies it is not built |
| F1 (high): sample files look like project records | **Fixed 2026-12-02** (Q10 b): the example moved to `demos/examples/`, templates renamed `*.tmpl`, ignore list kept as a backstop |
| F15 (high): history before the first commit cannot be recovered | Designed 2026-12-02 (DESIGN 11.11, Q11 c and Q12 b): ask for context sources and let the person choose outside sessions line by line; not built |
| F2, F3, F4, F5, F6, F8, F13, F14, F16 to F21 | Closed out 2026-12-03: see the table below |

## What this changes
The `adopt` command should be built from the findings table, F15 and the installer steps first. The rehearsal should be repeated after the
fixes, and once on a repo with a real history (the origin project or a sibling project), where the backfill can be judged properly.

## Close-out of all 22 findings (2026-12-03)
The full table lived in a rehearsal clone; this is where each one ended up. "Fixed" means built and covered by a test.
| # | Status | Where |
|---|---|---|
| F1 samples read as records | Fixed | inventory ignores `templates/`, `examples/`, `demos/`, `{{ }}` files; guardrails Z2 and Z4 |
| F2 outside transcripts indistinguishable | Fixed by design | two gates (Q11, Q12): `list-outside` shows counts, times, models and the launch folder, never content; consent pages for Gate A and Gate B |
| F3 `tools/` to `collab/` | Fixed | every kit file is rendered for the chosen kit dir |
| F4 missed substitution | Fixed | the install fails on any unrendered `{{` |
| F5 installed copy duplicates source in a self-hosting repo | Fixed | guardrail Z5 and `adopt.py drift` |
| F6 `.gitignore` | Fixed | touch points computed with `git check-ignore` |
| F7 AGENTS template | Fixed | split into a block and a project section |
| F8 stale manifest | Fixed | manifest written last, block hashed separately; a second install keeps pre-commit in it |
| F9 `ADOPT.md` missing | Fixed | installed and cited; both agents confirmed by `prove` |
| F10 Stop hook records usage in headless runs | Positive | kept |
| F11 Claude did not open `PROTOCOL.md` | Informational | the block carries the rules that matter; `prove` checks real agents answer from it |
| F12, F22 hooks failing silently on Python 3.9 | Fixed | Python 3.9+, failure log, session notice, `doctor`, check exit codes |
| F13 nested `claude -p` hid parent output | Informational (harness) | in `RESUME.md` gotchas; ADOPT step 8 says the person launches the agent |
| F14 `claude -p` waits for stdin | Fixed | `prove` runs agents with stdin closed |
| F15 history before the first commit | Fixed (2026-12-03) | the draft starts with an `origin` row when the first commit looks like an import; earlier history only comes from sources approved at Gate A |
| F16 hashes invalid after history rewrites | Mitigated | ADOPT says to commit the backfill before any rebase; the viewer shows a missing hash as plain text, not an error. Not fixable in general |
| F17 `inferred` convention | Fixed | `inferred:<hash>` is the fixed pointer; the viewer and the backfill read it |
| F18 shared `tasks.jsonl` | Fixed | per-person `tasks_<user>.jsonl` and `split-journal` |
| F19, F20 agent usage landed in another repo's ledger | Fixed by process | ADOPT step 8; `prove` starts agents inside the target |
| F21 timing baseline | Informational | about 4 minutes of tool time for steps 0 to 5; `prove` about 30 s |
