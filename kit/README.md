# Kit: generalized files for the collaboration framework

These are the project-independent pieces of the kit. They are the **kit source**,
not yet the package described in `../docs/DESIGN.md` (sections 4.1 and 4.1a). Copy-in layout, stdlib-only Python
3.9 or newer (uses `tomllib` when present, a small built-in reader otherwise), no dependencies except `jq` for the Claude Stop hook.
Kit files use the literal `tools/`; the installer rewrites it to the kit directory (`collab/` in a retrofit) in every installed file.

## Contents and where each file goes in an adopting project

| Here | Goes to | What it is |
|---|---|---|
| `tools/collab_config.py` | `tools/` | Reads `collab.toml`; defaults when absent. `get <a.b>` prints one setting |
| `tools/usage_common.py`, `tools/usage_ledger.py` | `tools/` | Ledger: Claude + Codex adapters, per-call task attribution, idempotent upsert, report; `forget`, `list-outside` and `import` (outside sessions as flagged counts in a separate `_imported` file), `report --live-only` |
| `tools/who.py`, `tools/log_row.py` | `tools/` | Detect which agent, model and person is acting; add a LOG row with its `By` cell filled in |
| `tools/task.py` | `tools/` | `start`/`end`/`status`/`hint`/`split-journal`/`private`/`resume`; `start` also creates the task doc from the template; journals are per person (`tasks_<user>.jsonl`); `hint` powers the SessionStart nudge |
| `tools/check_log_row.py` | `tools/` | Production write today but no LOG row today? (config-driven, agent-neutral) |
| `tools/lint_log.py` | `tools/` | LOG lint: four cells, valid date (ranges ok), row length (`log.row_max_chars`), area and pointer present, dates in order. `--staged` judges only the rows a commit adds; the pre-commit hook runs it (warn, or block when `log.enforce = true`) |
| `tools/backfill.py` | `tools/` | Deterministic backfill (no model): `draft` clusters commits by day and area into a review file of `inferred:` LOG rows (long lines cut at a word and flagged), `accept` adds the rows marked `[x]` before the existing ones after lint |
| `tools/status.py` | `tools/` | Drift report, read-only: commit days with no LOG row, unassigned share, stale open task docs, uncommitted records, LOG lint; `--strict` exits 1 on any WARN (for CI) |
| `templates/collab_ci.yml.tmpl` | `.github/workflows/collab.yml` (only with `--with-ci`) | The check that cannot be skipped: lint, doctor and `status.py --strict` on every push and pull request |
| `tools/secrets_scan.py` | `tools/` | A conservative secrets scan (private keys, known token shapes, bearer tokens, passwords in URLs, `api_key = ...`); prints file, line and kind, never the value. Used by `backfill.py` (a draft never copies a secret; `accept` refuses a row that holds one) and offered as an opt-in pre-commit step (`[secrets] precommit = true`); credential-like file names are never offered as context sources |
| `tools/doctor.py` | `tools/` | Health check: the `python3` the hooks will use, config, hooks path, ledger path not ignored, earlier hook errors, edited kit files |
| `tools/view.py` | `tools/` (installed) | Read-only viewer: `python3 tools/view.py [--port N] [--open]` serves overview, LOG (filters), queue, tasks, per-task pages joining doc, LOG rows, commits and usage, usage by task/agent/user/model/effort/day, and the document tree; `--export DIR` writes static HTML. 127.0.0.1 only, GET/HEAD only, Host check, CSP, escaped text, one hash-allowed filter script |
| `tools/adopt.py` | stays in the kit source | Adoption: `init` (greenfield, no questions), `upgrade` (replaces unedited kit files, `.new` beside edited ones), `remove` (via the manifest; lists unless `--yes`), `join` (teammate's clone), `prove` (step 4 with the real agents), `install --with-ci`; and the retrofit pieces: `plan` (preflight + inventory, writes nothing), `inventory`, `install` (kit-owned files only, rendered with `tools/` rewritten to the kit dir, collisions relocated, manifest last), `approvals` (the one numbered list; nothing applied), `apply` (only the approved items, exactly as shown; records the answer), `check` (additions-only) |
| `hooks/collab_log_reminder.sh` | `.claude/hooks/` | Claude Stop hook: blocks once on a missing LOG row; says so (without blocking) if the check could not run |
| `hooks/collab_run_guarded.sh` | `.claude/hooks/` | Runs a kit command for a hook; logs failures to `.collab/hook_errors.log`, never fails the caller |
| `hooks/collab_session_notice.sh` | `.claude/hooks/` | Claude SessionStart hook: reports earlier hook errors at the start of a session |
| `claude/settings.json` | `.claude/settings.json` | SessionStart, Stop and SessionEnd hook wiring |
| `githooks/prepare-commit-msg` | `.githooks/prepare-commit-msg` | Adds `Agent:` and `User:` trailers to a commit message; never fails a commit |
| `githooks/pre-commit` | `.githooks/pre-commit` | Records usage, stages the ledger, warns or blocks on a missing LOG row; a step that cannot run is reported and logged, never silent |
| `templates/collab.toml.tmpl` | `collab.toml` | Project settings (what counts as a production write, record paths, enforce) |
| `templates/agents_project.md.tmpl`, `CLAUDE.md.tmpl` | root `AGENTS.md`, `CLAUDE.md` | Project-owned sections: fill the `<...>` placeholders |
| `templates/agents_block.md.tmpl` | inside `AGENTS.md`, between its markers | Kit-owned block (replaced on upgrade); carries the rule not to read sample material |
| `templates/ADOPT.md.tmpl` | `docs/collab/ADOPT.md` | Agent-neutral adoption runbook (retrofit, greenfield, join) |
| `templates/PROTOCOL.md.tmpl` | `docs/collab/PROTOCOL.md` | Framework-owned rules (replaced on upgrade) |
| `templates/README.md.tmpl` | `docs/collab/README.md` | A one-page guide for people: what to say to agents, what to expect (GitHub shows it when the folder is opened) |
| `templates/LOG.md.tmpl`, `open_work_next.md.tmpl` | `plan/LOG.md`, `plan/open_work_next.md` | Empty index and queue with the conventions that stop format drift |
| `templates/task_doc.md.tmpl` | `docs/collab/task_doc.template.md` | The task doc (a.k.a. fact file) skeleton, plan first |
| `templates/gitignore.snippet` | append to `.gitignore` | Keeps the ledger committed and local files local |
| `tests/test_collab.py`, `test_adopt.py`, `test_view.py` | `tests/` | The kit's tests, run on Python 3.9 and 3.12 (includes the real shell hooks in a throwaway git repo) |

**Templates are `*.tmpl`** so a scan for `*.md` never mistakes them for a project's records; the installer renders each one and drops the suffix
(`task_doc.md.tmpl` is installed as `docs/collab/task_doc.template.md`). The worked task-doc example lives with the demos: `demos/examples/task_doc_example.md`.

Setup per clone: `git config core.hooksPath .githooks`. Claude hooks defined mid-session need `/hooks` or a restart.

## Verified

- `python3 -W error::ResourceWarning -m unittest discover -s tests`: over 300 tests pass on Python 3.9 and 3.12 (one skips on 3.9: it compares the built-in TOML reader with `tomllib`).
- **Hooks in a throwaway git repo:** the Stop hook blocks once with no LOG row and stays silent when `stop_hook_active`; pre-commit warns with `enforce = false`, blocks with `enforce = true`, passes once the row exists; the ledger and task journal get staged.
- **Contract tests** (`tests/test_contract.py`) pin the transcript formats both adapters read, so a format change fails loudly instead of counting zeros.

## Known limits

1. The Codex adapter relies on transcript fields the vendor does not document; the contract tests catch a change, but only after it happens, and a renamed token-count event currently reads as zero calls without an error (queue row S7).
2. The Claude `Stop` hook needs `jq`.
3. `task.py` takes the user from `git config user.name`. Names that differ only in characters the file name cannot hold get a short hash; two people with exactly the same name still share a ledger file name for a month (their rows carry `os_user`).
4. Writes are locked per machine (macOS and Linux). A task started by a person at a plain terminal is the fallback for sessions that started none, but never overrides a running session's own task.
5. Ledger dates are UTC. Python 3.9 or newer, macOS and Linux; Windows is untested.
6. `adopt.py upgrade` does not yet propose changes to the project's own hook settings (`plan/tasks/2026-12-07-followup-and-upgrade.md`, item R1).
