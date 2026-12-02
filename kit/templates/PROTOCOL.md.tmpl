# Collaboration protocol (framework-owned; replaced on upgrade, do not edit per project)

Rules for several people and several coding agents working in one repo with a shared, in-repo memory.

## 1. Two kinds of files
- **Structural** (change rarely): `AGENTS.md`, `CLAUDE.md`, the runbook, the plan, this protocol, `collab.toml`.
- **Growing records** (the project's memory): the LOG (index), task docs, the queue, the usage ledger.

## 2. The LOG
One row per unit of work, about 150 characters, newest last. Detail goes in a task doc. A day with a production write
must have a row; `tools/check_log_row.py` checks it (Claude Stop hook blocks once; pre-commit warns, or blocks when
`log.enforce = true`). Rotation at about 300 rows or 100 KB.

## 3. Tasks and task docs
- Start work with `python3 tools/task.py start <slug>`; end it with `task.py end`. A slug looks like `2026-01-15-short-name`.
- `start` creates the task doc from the template with `status: planned`. **Write the plan before the work.** Update the doc
  in the same commits as the work. At close fill Result and Decisions and dead ends, set the status, and move open items to the queue.
- The slug is the join key: `task:<slug>` in the LOG pointer cell; the ledger groups usage by it.
- A task may span sessions, people and agents. A session may hold several tasks.

## 4. The queue
Update the row the work changes in the same commit. Re-measure a row's claim before acting on it.

## 5. Usage ledger
`tools/usage_ledger.py` reads the agents' own transcripts (recorded automatically; `/export` is unrelated) and writes
counts only (API calls, tokens, model, effort, user, active time) to `<usage dir>/<yyyy-mm>_<git user>.csv`.
- Runs from the Claude Stop and SessionEnd hooks, and from `.githooks/pre-commit` (so Codex sessions are picked up at commit time).
- Per call attribution by timestamp from the task journal; calls outside a task are `unassigned`.
- Scope: a session counts only if it was launched inside this project. Sessions launched in a parent folder spanning several projects are not counted.
- `python3 tools/usage_ledger.py report --by task|agent|user|model|effort|session|date [--task X] [--since YYYY-MM-DD]`.

## 6. Privacy (planned, not yet built)
A person may exclude stretches of their own work from the shared records (private window, forget). It covers only this
framework's records, never the agents' own transcripts. A production write still needs its LOG row.

## 7. Sample material and troubleshooting
- Paths in `collab.toml` `[inventory] ignore` (templates, examples, demo recipes) are samples. Never read them to classify documents or
  rebuild history, and never count them as this project's records.
- A hook that fails is logged to `.collab/hook_errors.log` (local, not committed) and reported at the next session start. Run
  `python3 tools/doctor.py` to see what is wrong. The usual cause is the `python3` that hooks find on the PATH.

## 8. Setup per clone
`git config core.hooksPath .githooks`. Claude Code hooks defined mid-session need `/hooks` or a restart to load.
