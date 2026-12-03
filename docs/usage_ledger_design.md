# Usage ledger, task journal, AGENTS.md — 2026-10-28

> Note (2026-12-01): written in the origin repo before the kit was extracted, so paths such as `tools/` and `plan/usage/`
> refer to that repo. The generalized code is in `kit/tools/`. **Merged into `DESIGN.md` section 6.9 (and 6.1) on 2026-12-02; kept as the original record.**

Task: `2026-10-28-usage-ledger-and-agents-md`. Owner asked for token/API-call/model/user visibility per logged task, across Claude Code and
Codex, with a shared documentation schema.

## What exists
| Piece | Path |
|---|---|
| Task journal (start/end events, per user and agent) | `tools/task.py` → `plan/usage/tasks.jsonl` |
| Ledger (adapters for Claude Code + Codex, upsert, report) | `tools/usage_ledger.py`, `tools/usage_common.py` → `plan/usage/<yyyy-mm>_<git user>.csv` |
| Agent-neutral LOG-row check | `tools/check_log_row.sh` (Claude Stop hook blocks; `.githooks/pre-commit` warns) |
| Triggers | `.claude/settings.json` Stop + SessionEnd; `.githooks/pre-commit` (needs `git config core.hooksPath .githooks`) |
| Shared rules | `AGENTS.md` (single source), `CLAUDE.md` imports it |
| Tests | `qa/test_usage_ledger.py` (5, synthetic transcripts) |

## Decisions
- **Sidecar, not LOG columns:** LOG.md stays one ~150-char row per unit of work; its pointer cell carries `task:<slug>`.
- **Task attribution is per API call by timestamp** (journal lookup), so one session can hold many tasks and one task spans sessions,
  users and agents. Calls outside any task are `unassigned`. A journal event with `--agent` applies to that agent only.
- **Idempotent:** watermark `through_ts` per (agent, session); rows upserted by (date, agent, session, task, model, effort).
- **Normalised columns:** `input_uncached`, `cache_read`, `cache_write`, `output`, `reasoning` (inside output), `active_s` (gaps capped at 600 s).
- **Identity:** `git config user.name` and OS user. No account ids, no prompt or tool content.
- **No dollar cost** (model + effort recorded instead).

## Verified
- Claude: one request is logged several times while streaming; keep the last record per `requestId`. This session: ledger = independent count
  (82 calls, 72,700 output, 9,584,832 cache-read). A naive sum overstates output ~2x.
- Codex: a call can be reported twice (unchanged cumulative `total_tokens`); sum of per-call `last_token_usage` equals the final cumulative
  total exactly; `total_tokens = input + output` so reasoning tokens are inside output; `cached_input_tokens` is a subset of `input_tokens`.
- Backfill of the 23 existing project transcripts (Claude 17, Codex 4 sessions in this project's cwd): 7,959 calls, all `unassigned`.
- Second run records nothing new; file hash stable.

## Scope: which sessions count (added 2026-10-28)
- Ledger storage is per repo (`plan/usage/` inside it), so another repo or clone keeps its own and cannot be contaminated.
- A session counts only if it was **launched inside this repo** (the cwd recorded in the transcript, both agents). A session is one unit:
  one launched elsewhere is never counted even if it later visits this repo, and the reverse. Verified on this machine: the one Codex
  session for a sibling project and the other Claude project folders are excluded; the 4 Codex and 17 Claude sessions are all
  launched at the repo root (cwd only moved into `qa/`, `plan/`, etc. mid-session).
- Claude's project folder name is a lossy encoding (non-alphanumerics become `-`), so the sweep matches by name prefix and then confirms
  by cwd; this also finds sessions launched in a subdirectory or worktree under the repo.
- Not counted (undercount, by design): sessions launched in the parent `<origin parent folder>/` folder that work on several repos.

## Known limits
- `cache_write_input_tokens` is treated as additive for Codex (always 0 in the sample; revisit if it ever is not).
- Codex has no hook we rely on: its sessions are recorded at the next commit (pre-commit sweep). Transcript retention could drop old ones first.
- Subagent (sidechain) usage is included only if it appears in the main transcript file (none seen yet).
- `active_s` is a lower bound of working time, not billing time.
- The pre-commit hook is per-clone config; a clone without it still gets the Claude hooks, not the sweep.
