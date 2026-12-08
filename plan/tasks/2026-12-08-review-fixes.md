---
task: 2026-12-08-review-fixes
status: in-progress
owner: Anindya Roy
queue: S1 S2 S3 S4 S5 S6 S7 S8 S9
opened: 2026-12-08
---
# Fixes from the structure review

## Goal and success criteria
A reviewer agent compared the kit's code with its README and architecture page (`docs/notes/2026-12-08_kit_structure_review.md`). Each finding was checked against the code and assessed on 2026-12-08; this task records them as queue rows S1 to S9 and fixes the low-effort ones first. Success: each row is fixed with a test that fails without the fix, or is recorded here with why it waits.

## Owner decisions (2026-12-08)
- Ledger dates are **UTC** (the code used the machine's zone while the docs said UTC).
- Journal events gain a **`session` field**.
- Undated task slugs are **silently dated**.

## Plan and status
| Row | Finding (review number) | Status |
|---|---|---|
| S1 | Task attribution cannot tell overlapping sessions of one person apart (#1). Events now carry the session; a call is attributed from its own session's events first, then from events that name no session (an older journal, or a `task start` in a plain terminal); events of other sessions are ignored. | **Done 2026-12-08** |
| S2 | Two processes recording at once could double count or overwrite (#2). A lock (`flock`, `.collab/*.lock`, macOS and Linux) now serialises `record`, `import`, `forget` and `log_row add`; the temp file name is unique per process. | **Done 2026-12-08**; a test with a slowed write fails without the lock |
| S3 | A backfill draft kept the raw commit subject, including a secret, in comments under the redacted row (#3). All copied text is scanned before it is cut; a last scan of the whole draft removes any flagged line. | **Done 2026-12-08** |
| S4 | An undated slug got a date prefix that changes every day, so one task could have several docs (#4). `task.py start` now makes the slug dated (continuing an existing doc of that name) and says so. | **Done 2026-12-08** |
| S5 | Checks gave less assurance than they implied (#5). Done: the lint rejects a date with trailing text and extra cells; the viewer matches `task:<slug>` exactly; `doctor` lists duplicate task ids, LOG pointers with no task doc, and closed tasks with no LOG row. Not done: a shared strict LOG parser (S9); the production-write check stays a daily reminder and is documented as one. | **Mostly done 2026-12-08** |
| S6 | Ledger dates used the local zone (#6). Now UTC. Existing ledgers keep their old dates; a re-record does not rewrite them. | **Done 2026-12-08** |
| S7 | A renamed Codex event, or a mixed-format Claude file, can count zero or too few calls without an error (#7). Plan: count recognised, skipped and suspicious records; raise `FormatError` when a transcript has many unrecognised usage-looking records and none recognised; keep legitimate empty sessions quiet; add contract tests for partial drift and renamed events. | Open |
| S8 | Identity and the legacy folder (#8). Done: file names for names that needed other characters replaced now get a short hash (`Ana/Smith` no longer shares files with `Ana Smith`; identical names still collide). An existing `plan/review` is kept only when it holds task docs in the kit's front-matter shape; otherwise the project's folder is left alone. Open: a stable collaborator id apart from the display name. | **Mostly done 2026-12-08** |
| S9 | Maintainability (review, last section). Shared record readers (one LOG parser for lint and viewer); less module-global state in `usage_common.py`; extract library pieces from `adopt.py`, `view.py` and `consent.py` as fixes need them; prefer run-time configuration to rewriting `tools/` in source; report outstanding hook-wiring changes after an upgrade (see R1). | Open, gradual |

## Reviewer points not taken as written
- #1 and #2 were rated High. They matter for the overlapping Claude and Codex case the kit promises; for one person working one task at a time they are low. Until fixed, the docs should say so.
- #8's legacy-folder finding is only half right: reusing `plan/review` was deliberate for older kit installs, but it needed evidence; that is now required.
- The reviewer's run showed 47 test errors in a sandbox that blocks local servers; outside it, 314 passed and 2 skipped (not a kit fault).

## Log of work
- 2026-12-08: S1 to S6 and parts of S5 and S8 built with tests (`kit/tests/test_review_fixes.py`, 17 tests); the lock tests fail when the lock is removed.

## Result
*(open: S7 and S9 remain)*

## Decisions and dead ends
- The session field falls back to events without a session, so older journals and a `task start` typed in a plain terminal keep working.
- A person's own later `task start` in a plain terminal does not override a running agent session's own task; the session's task wins. Revisit if that surprises people.
- An email address as the stable identity was rejected for file names: it would be committed.

## Open items
- S7, S9; a stable collaborator id (S8); the docs must say the production-write check is a reminder, not a completeness check.
