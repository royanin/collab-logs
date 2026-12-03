---
task: 2026-12-02-build-backlog
status: in-progress
owner: Anindya Roy
queue: A1 A2 A3 B1 B2 B3 C1 C2 C3 C4 D1 D2
opened: 2026-12-02
---
# Build backlog after rehearsal 2 (groups A to D)

## Goal and success criteria
*(written 2026-12-02, after the owner approved working through the list)* Work through the open tasks in groups A to D of the list given on 2026-12-02,
leaving E (owner decisions) alone. Each chunk: built with tests on Python 3.9 and 3.12, committed locally (never pushed), a LOG row, and a line here.

## Plan
Order: nudge (done) -> C (journal Q8, LOG lint, doctor expiry warning, doc merge, private window and `forget`) -> A (viewer follow-ups, backfill drafts) -> B (init,
upgrade, remove, join, status) -> D (guardrails, make_demo, demos). Stop and say so when a task needs the owner (interactive sessions, decisions).

## Log of work
- 2026-12-02: nudge done: `task.py hint`, SessionStart hint, `[tasks] nudge`, viewer "unassigned sessions" view. 102 tests.
- 2026-12-02: C1 done: `usage_common.tasks_file/journal_files`, `task.py split-journal`, pre-commit and snippet updated; old shared file still read. 6 tests.
- 2026-12-02: C2 done: `lint_log.py` (shape, length, date order), staged-only mode in pre-commit, checked on this repo's own LOG (it caught 5 of my rows over 150). 6 tests; suite 114 on 3.9 and 3.12.
- 2026-12-02: C4 done: `doctor` checks transcript expiry (`usage.expiry_warn_days`, default 20) and LOG lint; old ledger note merged into DESIGN 6.9 (and 6.1, 6.6), original kept with a banner. 116 tests.
- 2026-12-02: C3 done: private windows and forget (`usage_common.Private`, `task.py private/resume`, `usage_ledger.py forget`), 14 tests in `test_private.py`. Found and fixed on the way: `log_error` wrote to an import-time path, so a test wrote into the kit's own `.collab/`. Codex forget path untested.
- 2026-12-02: A1/A2 code done: viewer table-only queue view and chronological day grouping; `backfill.py` draft/accept (R3, R4, R6). Found on the way: a valid out-of-order review file was refused because lint ran before sorting (fixed). 142 tests. Not done: real-browser check (needs the owner), U6, model tiers.
- 2026-12-02: B1 and B2 done: `adopt.py` init/upgrade/remove/join/prove, `status.py`, optional CI template. Bugs found by the tests: pre-commit was not recorded as kit-owned (upgrade reported it as no longer shipped); remove kept project-owned files in the manifest. End-to-end on a fresh folder with the real agents: prove PASS for both, ledger recorded 5 calls. 171 tests. Limits: upgrade does not re-propose changed touch points.
- 2026-12-02: D1 part 1: guardrails Z2, Z4, Z5 (3 test classes, 7 tests), `adopt.py drift`, `COLLAB_NOW`. First draft of two guardrail tests asserted nothing (`if False` placeholders); caught on review and replaced with real checks, including a decoy LOG that must not satisfy the production-write check. 178 tests. Z1, Z6, Z7 wait for make_demo.
- 2026-12-02: D1/D2: `demos/make_demo.py` (Z1 refusal, manifest, `--kit`, `--at-episode`, `--force` only with a manifest, `check_demo`), recipes A (4 episodes) and B (4 episodes), 20 demo tests incl. Z7 (twice = identical commit hashes and trees) and tamper detection; Z6 script. Found: a partial demo cannot yet have two agents (check fixed). Scripted mode only: ledger is synthetic and marked; live mode and prompts not built.
- 2026-12-02: Z6 run on committed history: PASS (18 kit-only commits, kit tests OK on the extracted copy, both demos identical files via --kit). It first failed on my own comparison (untracked .pyc left by check_demo); fixed and added a regression test. D1 done.
- 2026-12-02: contract tests: found two silent-zero paths in the adapters (Claude usage fields renamed; Codex event without a total) and made them raise `FormatError`; `record` now reports, logs, continues, exits 1. Checked read-only against this repo's real transcripts (159 calls parse). 186 tests. Side observation: this very session shows up as 100% unassigned, since this repo has no hooks installed yet (U5 live).
- 2026-12-02: B3 part: `secrets_scan.py`, wired into backfill (mask on draft, refuse on accept), candidate listing, and an opt-in pre-commit step. Scanned this whole repo and the untracked export: no findings. 197 tests.
- 2026-12-02: B3 part: Q12 import (`list-outside`, `import`, `report --live-only`, viewer source grouping); checked read-only on this project's real transcripts. 207 tests. A lazy `if False` assertion slipped into the report test again and was replaced with precise checks.
- 2026-12-02: wrap-up: RESUME note rewritten. Open for the owner: E1 decisions, F1 (the untracked export), self-hosting, a real-browser check, an interactive-session rehearsal, a rehearsal on a repo with real history. Open to build: Gate A/B web pages, live demo mode and prompts, backfill model tiers and U6, `upgrade` touch-point re-proposals. Status of this task doc stays in-progress.
- 2026-12-02: **mistake found at wrap-up:** `git add docs kit plan` (from commit 36f87d7 on) staged the owner's untracked conversation export; I read the empty `git status` as clean and did not notice the export had stopped showing as `??`. Untracked again in 593d9c8; history still holds it (11 commits, no remote, nothing pushed). Memory note and RESUME updated: stage single files, check `git show --stat HEAD` after each commit.
- 2026-12-03: plan files brought up to date. Owner stated the distribution intent (GitHub, MIT, download and run in a project folder; demos leaning separate repo). Recorded in DESIGN 14 and 15, queue E1, RESUME. README demos line was stale (said not built); fixed. Multiple-choice list of open decisions sent to the owner.
- 2026-12-03: F1 done at the owner's go-ahead: backed up, `git filter-branch` dropped the export from 35 commits (hashes changed, one empty commit pruned), backup refs and reflog expired, `git rev-list --objects --all` finds no trace, file intact on disk, both suites pass (207, 21). Also decided: demos separate repo, subtree-split publishing, dogfood after publish, export policy case by case (queue F2).
- 2026-12-03: owner decisions: macOS/Linux only, UTC, rename to plan/tasks/ (queue G1), ledger default stays counts plus task attribution (owner: tracking work history is the point; task names are already in LOG and task docs), subtree split. Still open: naming, second adopter.
- 2026-12-03: name stays collab-kit; second adopter generated (queue H1). All E1 decisions answered.
- 2026-12-03: G1 done: config key `records.tasks` (default `plan/tasks`); the old `reviews` key and an existing `plan/review/` are still honoured (config load and install both); templates, demos, tests and DESIGN updated; this repo's folder moved with git mv. 214 tests on 3.9 and 3.12 (7 new); demos 21. Z2 guard needed `tasks.*` added to its allowed defaults.
- 2026-12-03: phase 2 built: `kit/tools/consent.py` (approval list, Gate A, Gate B drafted rows, Gate B outside sessions) as a separate program so `view.py` stays GET-only; `backfill.accept_rows` split out of `accept` (with a dry mode) so the page and the CLI share the checks. 36 new tests (250 kit tests, 3.9 and 3.12). A test caught that an edited row with a newline became one row with extra cells; rows must now have exactly four cells. Checked a real server process with curl (token, Host, Origin) and headless Chrome (desktop and 500 px); not an interactive browser session. Found and fixed a CSS class clash (`.bar`) from the screenshot. Gate A's record is read by the agent per ADOPT.md, not by any tool.
