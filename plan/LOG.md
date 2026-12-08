# Project log

Chronological index of what has happened in this project, oldest first. **Append-only: never edit a past row.**
One row per unit of work. This is an index, not the record: the detail lives in the task doc the last column points at.

```bash
grep '^| 2026-01' plan/LOG.md        # one month
grep '`data`' plan/LOG.md            # one area, whole history
tail -25 plan/LOG.md                 # what happened recently
```

## Conventions

- **A row is one line, about 150 characters or less:** `| yyyy-mm-dd | \`area\` | what happened | pointer |`. Numbers and
  reasoning go in a task doc under `plan/tasks/`; the pointer cell names it and carries `task:<slug>`.
- **No paragraphs, no headed sections, no bold blocks in this file.** Format drift is the usual way a log dies: rows grow
  until nobody can scan them. Two queries must keep working: `grep '^| <date>'` returns a day's rows, `tail -25` about 25 rows.
- **Date** is when the work landed, not when it was written up. **Area** is a filter tag, not an authority.
- A row's presence means *it happened*, not that it is still true. Open items belong in the queue, not here.
- **Rotation:** when this file passes about 300 rows or 100 KB, move the oldest months verbatim to `LOG-<yyyy-mm>.md` and
  keep one index row per entry here.

## When to append

Triggers are events that already force a stop, not spare-attention moments:
1. A production write completes (the check in `kit/tools/check_log_row.py` enforces this for the project's definition of a write).
2. An owner decision is recorded.
3. A review or task closes.

## Log

| Date | Area | What happened | Pointer |
|---|---|---|---|
| 2026-12-02 | `kit` | adopt.py: plan, inventory, install, approvals, apply, check | task:2026-12-02-build-backlog |
| 2026-12-02 | `docs` | Rehearsal 2 on a fresh clone: 0 files modified, both agents pass, ledger records | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | view.py: read-only viewer, row and commit pages, filters apply on change | task:2026-12-02-build-backlog |
| 2026-12-02 | `decision` | Q13: local web interface, read-only first, consent pages with the backfill | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | Unassigned-usage nudge: SessionStart hint and viewer link to unassigned sessions | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | Q8 done: per-person task journals, split-journal migration | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | LOG lint (row shape, length, date order) in pre-commit, warn-only | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | doctor: transcript expiry and LOG lint checks; ledger note merged into DESIGN 6.9 | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | Private windows and forget: markers are local, unreadable markers stop recording | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | backfill.py draft/accept (no model); viewer table-only queue and day timeline | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | adopt.py init, upgrade, remove, join, prove; status.py drift report; optional CI workflow | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | Guardrails Z2, Z4, Z5 as tests; adopt.py drift; COLLAB_NOW for reproducible histories | task:2026-12-02-build-backlog |
| 2026-12-02 | `demo-a` | make_demo with demos A and B (scripted), check_demo, guardrails Z1 and Z7, Z6 script | task:2026-12-02-build-backlog |
| 2026-12-02 | `meta` | Z6 extractability passes: kit splits out with history, tests pass, both demos build from it | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | Transcript contract tests; a changed format now fails loudly instead of recording zeros | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | secrets_scan: used by backfill and context candidates, opt-in pre-commit warning | task:2026-12-02-build-backlog |
| 2026-12-02 | `kit` | Q12: list and import outside sessions as flagged counts in a separate file | task:2026-12-02-build-backlog |
| 2026-12-02 | `docs` | RESUME note rewritten to the current state; working-style lessons recorded | task:2026-12-02-build-backlog |
| 2026-12-02 | `meta` | Export swept into commits by a directory git add; untracked again, purge awaits owner | task:2026-12-02-build-backlog |
| 2026-12-03 | `meta` | Owner stated GitHub, MIT, download-and-run; demos leaning separate repo; recorded in DESIGN 15, queue, RESUME | task:2026-12-02-build-backlog |
| 2026-12-03 | `meta` | Export purged from local history at owner's go-ahead; demos separate, publish by subtree split, dogfood later | task:2026-12-02-build-backlog |
| 2026-12-03 | `meta` | Decided: macOS/Linux only, UTC dates, plan/tasks to plan/tasks (G1), ledger default keeps task attribution | task:2026-12-02-build-backlog |
| 2026-12-03 | `meta` | Decided: name stays collab-kit; second adopter is a generated messy-history repo (H1) | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | G1: task docs move to plan/tasks (config records.tasks); old folder and key still honoured; 7 tests | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | Phase 2: consent.py web pages for approval list, Gate A and Gate B (rows, outside sessions); 36 tests | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | Rehearsal 3: fixed doctor false warning, Gate A credential rules, hook name collisions; O1 and O2 open | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | Install uses a well-formed existing LOG in place and replaces prototype hooks (O1, O2); manifest fix | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | K1 --skip-logged-days and F15 origin row built; all 22 rehearsal findings closed out | task:2026-12-02-build-backlog |
| 2026-12-03 | `demo-a` | Tour page for demos, retrofit demo C, SCREENCAST script; three kit bugs found by C fixed | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | Taken names: own LOG, queue, tasks untouched; kit uses `_kit_<n>`; harvest step | task:2026-12-02-build-backlog |
| 2026-12-03 | `demo-a` | Live mode (demos/live.py): Haiku ran demos A and C twice; tours say who did it | task:2026-12-02-build-backlog |
| 2026-12-03 | `kit` | Every task gets a LOG row, housekeeping too (live run finding); queue rows N3 to N5 added | task:2026-12-02-build-backlog |
| 2026-12-04 | `kit` | report --attribute-gaps: unassigned calls shown on the session's tasks, marked inferred; demo A backup rule | task:2026-12-02-build-backlog |
| 2026-12-04 | `kit` | Who did it: By column, log_row.py, who.py, journal and trailers; Codex live mode; runs checked | task:2026-12-02-build-backlog |
| 2026-12-04 | `kit` | Harvest is a task (prompt and ADOPT 5b reworded, re-run wrote its row); log_row.py dates by local day; doctor checks a row's by against the commit trailer | task:2026-12-02-build-backlog |
| 2026-12-05 | `demo-c` | Harvest re-run with Codex wrote its row; attribute-gaps checked on real live data; hook-refusal path tested and a crash fixed | task:2026-12-02-build-backlog |
| 2026-12-07 | `kit` | Greenfield init sets adoption done; session-start orientation in AGENTS block and PROTOCOL; usage bar column labelled | task:2026-12-02-build-backlog |
| 2026-12-07 | `kit` | Follow-up work rule (AGENTS block, PROTOCOL 3a) and a people guide, PEOPLE.md; upgrade tried on two older installs | task:2026-12-02-build-backlog |
| 2026-12-07 | `kit` | Wrote down the follow-up nudge, upgrade touch points, versioning and live-observation items as queue rows R1 to R4 and a task doc | task:2026-12-07-followup-and-upgrade |
| 2026-12-08 | `kit` | Origin project no longer named in the repo; follow-up task revised (instruction text and a followup setting, no per-prompt hook; one page for people) | task:2026-12-07-followup-and-upgrade |
| 2026-12-08 | `kit` | Demos stay in the repo; the people page is the quickstart, tied to the README and installed in both flows; discoverability and consistency test planned | task:2026-12-07-followup-and-upgrade |
| 2026-12-08 | `kit` | The people guide is installed as docs/collab/README.md (GitHub shows it when the folder is opened); older PEOPLE.md installs keep their file | task:2026-12-07-followup-and-upgrade |
| 2026-12-08 | `kit` | Review fixes: session-aware attribution, locked writes, no secrets in drafts, UTC ledger dates, dated slugs, stricter lint and exact task matching, doctor checks task links | task:2026-12-08-review-fixes |
