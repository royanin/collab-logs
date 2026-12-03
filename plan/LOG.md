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
  reasoning go in a task doc under `plan/review/`; the pointer cell names it and carries `task:<slug>`.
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
| 2026-12-02 | `kit` | adopt.py: plan, inventory, install, approvals, apply, check; 24+8 tests; chain-hook bug fixed | task:2026-12-02-build-backlog; `kit/tools/adopt.py` |
| 2026-12-02 | `docs` | Rehearsal 2 on a fresh clone with the real installer: 0 files modified, both agents pass, ledger records | task:2026-12-02-build-backlog; `docs/notes/2026-12-02_rehearsal2.md` |
| 2026-12-02 | `kit` | view.py: read-only viewer (overview, LOG, queue, tasks, usage, docs), row and commit pages, filters auto-apply | task:2026-12-02-build-backlog; `kit/tools/view.py` |
| 2026-12-02 | `decision` | Q13: local web interface, read-only first (phase 1b), consent pages with the backfill (phase 2) | task:2026-12-02-build-backlog; `docs/DESIGN.md` |
| 2026-12-02 | `kit` | Unassigned-usage nudge: SessionStart hint when no task is active (tasks.nudge), viewer link to unassigned sessions | task:2026-12-02-build-backlog |
