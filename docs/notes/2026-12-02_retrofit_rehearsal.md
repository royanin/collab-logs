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
| F2, F3, F4, F5, F6, F8, F13, F14, F16 to F21 | Open or informational; see the findings table |

## What this changes
The `adopt` command should be built from the findings table, F15 and the installer steps first. The rehearsal should be repeated after the
fixes, and once on a repo with a real history (the origin project or a sibling project), where the backfill can be judged properly.
