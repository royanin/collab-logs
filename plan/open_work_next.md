# Open work

The queue: what is still open, in priority order. Update the row your work changes **in the same commit**.
A row says what is open and what the next step is; the history of it is in the LOG and the task doc.

Re-measure a row's claim before acting on it: rows go stale.

| ID | Item | Status | Next step | Task doc |
|---|---|---|---|---|
| A1 | Viewer: table-only queue view, usage over time, real-browser check of search box and `--open` | partly done 2026-12-02 | table view and day timeline built; owner to try search box and `--open` in a browser | `plan/tasks/2026-12-02-build-backlog.md` |
| A2 | Backfill drafts: R3 truncation, R4 area mapping, R6 clustering; U6 task pointers on review | partly done 2026-12-02 | R3, R4, R6 done in `backfill.py`; U6 and model tiers open | `docs/notes/2026-12-02_rehearsal2.md` |
| A3 | Rehearsal gaps: interactive session, Python 3.9 live hooks, repo with real history | open | needs a person to run interactive | `docs/notes/2026-12-02_rehearsal2.md` |
| B1 | `init` (greenfield), `upgrade`, `remove`, `join` | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| B2 | Step 4 automatic check; `collab status` drift report; CI job template | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| B3 | Backfill flow (steps 5-6), Gate A/B review, secrets scan, Q12 outside-session import | done 2026-12-03 except model tiers | draft/accept, secrets scan, outside-session import and the web consent pages (`consent.py`: approval list, Gate A, Gate B rows and sessions) built; model tiers 2 and 3 and U6 open (see A2) | `plan/tasks/2026-12-02-build-backlog.md` |
| C1 | Per-user task journal (Q8) | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| C2 | LOG lint: date order, row length | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| C3 | Private window and `forget` | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| C4 | `doctor`: warn when transcripts near expiry; merge usage_ledger_design into DESIGN 6.1-6.5 | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| D1 | Guardrails Z1, Z2, Z4, Z5, Z7 (Z6 extractability dry run last) | done 2026-12-02 |  | `plan/tasks/2026-12-02-build-backlog.md` |
| D2 | `make_demo`, demos A, B and C with answer keys and `check_demo`; the tour (`make_tour.py`); transcript contract tests | done for scripted mode 2026-12-03 | live mode and episode prompt files not built (owner: can wait) | `plan/tasks/2026-12-02-build-backlog.md` |
| E1 | Owner decisions (all answered 2026-12-03, row stays until G1 and H1 are built): second adopter, extraction tool, macOS/Linux only, counts-only default, UTC vs local, name kept, second adopter generated; platforms, UTC, counts-plus-tasks default, tasks/ rename, subtree split, demos in a separate repo, subtree-split publishing, dogfooding after publish, license MIT and hosting GitHub decided 2026-12-03 | blocked: owner | owner answers the multiple-choice list of 2026-12-03 | `docs/DESIGN.md` section 14 |
| F1 | Conversation export in docs/notes swept into commits | done 2026-12-03 | purged from local history at the owner's go-ahead; file kept on disk, excluded in `.git/info/exclude`. Follow-up row F2 | `plan/tasks/2026-12-02-build-backlog.md` |
| F2 | Kit feature: optional export of a session's conversation to a file, ignored by git by default, never pushed, opt-in to commit as an audit trail | open | design in DESIGN 6.9 / 7 when the owner picks it up | `docs/DESIGN.md` |
| Z0 | Unassigned-usage nudge (U5) | done 2026-12-02 |  | `kit/tools/task.py` |
| G1 | Rename task-doc folder `plan/review/` to `plan/tasks/` in templates, tools, tests and docs; keep reading the old folder for existing projects; migrate this repo's own folder | done 2026-12-03 | config key `records.tasks` (old `reviews` key and an existing `plan/review/` still honoured); 214 tests | `docs/DESIGN.md` |
| H1 | Generate a messy-history repo as the second adopter and rehearse a retrofit on a clone | done 2026-12-03 | demo C `tidy_shop` (21 commits, hand-written LOG, own hooks); rehearsal on copies of two real projects in rehearsal 3 | `docs/notes/2026-12-02_rehearsal2.md` |
| I1 | Owner: try `python3 kit/tools/consent.py --root <clone> --open` in a real browser and click through each page; rehearse the approval list on a retrofit clone | open | owner runs it; I then fix what it shows | `docs/DESIGN.md` 10.1 |
| J1 | Rehearsal 3 open items O1 and O2 | done 2026-12-03 | owner chose use-in-place and replace-hooks; both built; O3 and O4 remain with the owner (row A3) | `docs/notes/2026-12-03_rehearsal3.md` |
| K1 | Backfill: option to skip days that already have a LOG row (an older hand-written log gets drafts for work it already logged) | done 2026-12-03 | `draft --skip-logged-days`, with a hint when drafts fall on logged days; also F15 (origin row) | `docs/notes/2026-12-03_rehearsal3.md` O5 |
| K2 | Close out the 22 findings of the first retrofit rehearsal (F1 to F22) | done 2026-12-03 | table in `docs/notes/2026-12-02_retrofit_rehearsal.md`; F15 and F16 were the last open ones | `docs/notes/2026-12-02_retrofit_rehearsal.md` |
| M1 | Taken record names: kit never reads or uses the project's own LOG, queue or task folder; it takes `<name>_kit_<n>`, propagates the path, and an agent harvests the own file for review (replaces O1) | done 2026-12-03 | `adopt.claim`, `--name`, `[legacy]`, consent notice, `doctor` line, ADOPT step 5b, demo C episode 3; harvest is agent-only (no script), so a real-agent harvest is untested | `docs/DESIGN.md` 11.1 rule 4 |
| N1 | Live mode (`demos/live.py`): a real junior agent works demos A (greenfield, plan with two planted conflicts) and C (history, own LOG, harvest); tours say scripted or live | done 2026-12-03 | first real runs on Haiku: see `docs/notes/2026-12-03_live_runs.md`; Codex not yet; owner to try runs from a terminal | `demos/README.md` |
| N2 | Live runs: 30 to 50 percent of API calls were `unassigned` | done 2026-12-04 | `usage_ledger.py report --attribute-gaps` (report-time, marked inferred); the viewer's usage pages still show raw `unassigned`: add the same view there if wanted | `docs/DESIGN.md` 15 |
| N3 | Backup rule when the file is new | done 2026-12-04 | owner chose the wording: "before any write, the first one included; if the file does not exist yet, say so in the task doc"; demo A's rule and its live observation changed; re-run live demo A to see if agents leave the trace | `docs/notes/2026-12-03_live_runs.md` |
| N4 | Housekeeping tasks (harvest, migration) get a LOG row | done 2026-12-03 | PROTOCOL section 3 says so; DESIGN 15 records it; revisit if it proves superfluous | `docs/DESIGN.md` |
| N5 | Live mode next: Codex as the agent; bike_share with a generated history (the "same project, with history" comparison); a stronger model; a person in the consent pages | open | pick one with the owner | `docs/notes/2026-12-03_live_runs.md` |
| P1 | Who did it: `By` column in the LOG, `log_row.py`, `who.py`, journal `by_*`, commit trailers, lint and `doctor` checks | built 2026-12-04; live runs with Haiku and Codex show correct cells | row-versus-trailer check built (`doctor`, 2026-12-04); still to check: Codex outside Claude, Claude started from Codex. Usage pages already show agent and model per call, so no `by` was added there | `docs/DESIGN.md` 6.10 |
| P2 | Codex cannot commit in its sandbox (`.git` read-only); live mode commits for it | open, noted | decide whether Codex steps should run with a wider sandbox on a disposable repo, or accept that a person commits | `docs/notes/2026-12-03_live_runs.md` |
| P3 | The harvest step: the agent opens a task and a doc but writes no LOG row (5 of 5 runs); the prompt says to stop and not commit | done 2026-12-04: prompt and ADOPT 5b reworded; the re-run (Haiku, demo C) wrote the task doc and the LOG row | Codex re-run 2026-12-05 also wrote the row | `docs/notes/2026-12-03_live_runs.md` |
| L1 | Move `demos/` to its own repository (subtree split) when the kit is published; record a screencast with `demos/SCREENCAST.md` | blocked: owner | owner publishes, then splits | `demos/SCREENCAST.md` |
