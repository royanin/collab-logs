# Design: a project-independent framework for multi-human, multi-agent collaboration

Status: draft for owner review, 2026-10-28; revised 2026-12-01 (`seed/` renamed `kit/`, the repo adopts its own kit, demo
candidates recorded in section 9). Name: `collab-logs` (chosen 2026-12-08, replacing `collab-kit`, chosen 2026-12-01; the local folder is still `collab-kit`); the Python package name is still open.
Starting material: this doc plus the kit's source in `kit/` (the layout it may take later is in section 12).

## 1. Purpose and non-goals

**Purpose.** Let several people and several coding agents (Claude Code, Codex, later others) work in one repo
and share a memory that survives sessions: what the project is, what was done, what is queued, why, and what it cost.
The memory lives in the repo as plain files; the agents' private memories are not the system of record.

**Non-goals.**
- Not a replacement for issue trackers, CI or the agents' own memory features.
- Does not change how agents store transcripts or manage sessions. It only reads them, and only for counts.
- No hosted service, database or account. Everything is files plus small stdlib Python.
- Not a cost-accounting product: no dollar figures; model and effort are recorded instead.

## 2. Principles (each came from something that went wrong or right in practice)

1. **The repo is the memory.** Durable lessons go in versioned files that every person and agent can read.
2. **One rules file, many readers.** `AGENTS.md` is the single source; `CLAUDE.md` is a thin import plus tool specifics.
3. **Enforce by hook, not by hope.** A habit that depends on remembering will decay. Hooks check it for every agent.
4. **Counts, never content.** The ledger stores numbers and identifiers, not prompts or answers.
5. **Index and detail are separate.** One short line per event; detail lives in a task doc. (A log that grows from a line per row to a section per row stops being searchable, and the documented searches stop working.)
6. **Privacy is personal and local.** A person can exclude stretches of work from the shared records. A team cannot force it.
7. **Be honest about inference.** Anything reconstructed rather than recorded is labeled `inferred`.
8. **Adoption must be gentle.** Warn first, block later; never overwrite an existing project's files.

### 2.1 Vocabulary: two kinds of files

| Kind | Files | Behavior |
|---|---|---|
| **Structural** (change rarely) | `AGENTS.md`, `CLAUDE.md`, `INSTRUCTIONS.md`/runbook, the plan, the protocol, `collab.toml` | Written at adoption, edited on purpose, reviewed like code |
| **Growing records** (the project's memory) | `LOG.md` (index), **task docs** ("fact files"), the **issues registry / queue** (`open_work_next.md`), the usage ledger | Appended to as work proceeds; every adopter accumulates these |

**Task doc** (a.k.a. fact file): the detailed per-task document. It **starts as a plan** before the work begins,
is **updated while the work runs** (what was tried, measured, decided, what went wrong) and ends as the **record**
of what was done and what remains open. One task = one task doc, named by the task slug, and the LOG row and ledger
rows for that task point to it. A task doc written after the fact shows the end state only; the framework's job is to make the *start* state (the plan)
normal too.

The structural files tell an agent how to behave; the growing records tell it what has happened and what is open.
Both are read at session start, but only the growing records need tooling (linting, rotation, joins, viewing).

## 3. Lessons that became requirements

| What went wrong in practice | Requirement it creates |
|---|---|
| LOG.md drifted in format after 10-21; pointer column lost; ~105 KB of sections | Row-per-event schema, size/entry rotation rule, a linter that checks row shape |
| A habit (log a row after a production write) was easy to forget | Stop hook plus pre-commit check, agent-neutral script |
| Claude logs a streamed request several times; naive sum overstated output ~2x | Dedupe by request id, keep last record; test with a streaming fixture |
| Codex reports cumulative totals and repeats them | Dedupe on unchanged cumulative total; cross-check sum of per-call == final total |
| Codex `cached_input_tokens` is a subset of `input_tokens`; Claude's is separate | Normalized columns (section 6.3) with per-adapter mapping |
| A session held several tasks; one task spanned several sessions | Attribute per API call by timestamp from a task journal |
| Sibling-project sessions could be miscounted; Claude's folder name is a lossy encoding | Scope by the launch `cwd` recorded in the transcript, not by folder name |
| `.gitignore` rule `plan/**` hid the ledger files | `init` checks `git check-ignore` on every file the kit commits |
| A bash `ls` glob failed when one pattern had no match, silently disabling the check | Use `compgen -G`/Python globbing; test the "no match" case |
| Hooks defined mid-session did not load | `doctor` warns that `/hooks` or a restart is needed |
| The rehearsal (2026-12-02): `python3` on the PATH was an older Python with no `tomllib`; the ledger step failed silently and the LOG check printed an empty warning | Built-in TOML fallback (Python 3.9+); hooks log failures and the next session reports them; a crashed check exits 2 and is never shown as an empty warning; `doctor` checks the interpreter the hooks will use |

## 4. Architecture

### 4.1 The framework repo

```
collab-logs/
  README.md
  docs/
    PROTOCOL.md              # the collaboration rules; copied into adopters as docs/collab/PROTOCOL.md
    DESIGN.md                # this document, kept current
    ADAPTERS.md              # how to add an agent
  templates/                 # rendered by `collab init`
    AGENTS.md.tmpl  CLAUDE.md.tmpl  collab.toml.tmpl  LOG.md.tmpl  open_work_next.md.tmpl
    review.md.tmpl  gitignore.snippet  claude_settings.json.tmpl  githooks/pre-commit.tmpl
  collab/                    # stdlib-only Python package, `python -m collab` or `collab` entry point
    cli.py                   # init, adopt, upgrade, doctor, task, record, report, forget, view, backfill
    config.py                # reads collab.toml
    journal.py               # task journal + private windows
    ledger.py                # slicing, attribution, upsert, report
    adapters/{base,claude,codex}.py
    checks/{log_row,log_lint}.py
    view/                    # local viewer (phase 1b)
    backfill/                # history reconstruction (phase 2)
  hooks/{collab_log_reminder.sh, ledger_hook.sh}
  demos/                     # section 9: recipes, data and prompts that generate standalone demo repos
  tests/                     # section 8
```

### 4.1a This repo: zones, guardrails and a way out

The repo is itself a project that uses the framework (dogfooding: first greenfield adopter and first integration test).
Starting as one repo is the simplest thing that works now. The risk is that three different things get mixed: the
**product** (the kit), the **demos** (teaching material) and the **records** of building both. This section sets the rules
that keep them apart and keep the one-repo choice reversible. They are built **before** the content, so the content grows
inside them.

**Zones and who owns what**

| Zone | Contains | Rule |
|---|---|---|
| `kit/` | What people install: tools, hooks, templates, protocol, kit tests, `VERSION` | Never references `demos/` or `plan/`. Has no records of its own |
| `demos/<x>/` | A demo **recipe**: spec (`PLAN.md`), seeded data generator and its checksums, episode prompts, expected results (answer key) | Inputs only. Never holds a run's output. Never read by the kit's tools as records |
| `docs/` | Design doc, ledger design note, decisions: reference docs about the kit | Structural: edited on purpose, not appended to |
| `plan/` + root files | This repo's own LOG, queue, task docs, usage ledger (`plan/usage/`), `AGENTS.md`, `collab.toml`, and the installed copy of the kit | Records of developing the kit **and** authoring demo recipes |
| *outside the repo* | **Generated demo repos** (e.g. `~/collab-demos/<demo>-<timestamp>/`), each with its own LOG, task docs and ledger | Disposable. Never inside this repo |

**Three kinds of records, kept apart**
1. *Development records* (this repo's `plan/`): what we did to the kit and to the recipes. Each row's `area` tag is one of
   `kit | demo-a | demo-b | docs | meta`, and task slugs carry the same prefix (`kit-...`, `demo-a-...`), so any slice of
   the history and usage can be pulled out with `grep` or `report --task <prefix>`.
2. *Demo-run records*: live in the generated demo repo, because sessions launched there count there (the ledger scopes by
   launch directory). Running a demo never touches this repo's ledger.
3. *Expected records*: the answer key in `demos/<x>/expected/` is a golden file for tests, not a live record. Tools read
   only the paths named in `collab.toml`, so these are never confused with the real LOG.

**Redoing a demo from scratch** must be one command and always give the same result:
- A generated demo is a pure function of (kit version, recipe version, seed). `make_demo` fixes timestamps and author and
  writes `.demo-manifest.json` (kit commit, recipe hash, seed, data checksums).
- It refuses an `--out` inside this repo (guard Z1) and refuses an existing directory. `--force` deletes only a directory
  that contains the manifest, so a wrong path cannot be wiped.
- *Re-do* means regenerate, not "git reset": a new timestamped directory, the old run left alone for comparison.
- `--at-episode N` generates the repo as it stands before episode N, by replaying the scripted history, so one episode can
  be redone or a newcomer can start midway.
- `--kit <path|url@ref>` builds the demo from any kit copy, so the demo does not depend on a sibling folder. It is also the
  real adoption path under test.
- `check_demo <dir>` asserts invariants (task docs closed, LOG rows on write days, ledger has two agents and N tasks), not
  exact text, because a live agent's output varies.

**Guardrails (automated, written first)**

| # | Check | Stops what |
|---|---|---|
| Z1 | `make_demo` rejects an output path inside the repo | Demo runs leaking into the kit's ledger and scope |
| Z2 | A kit test fails if any file in `kit/` mentions `demos/` or `plan/` (except documented defaults) | The kit growing a hidden dependency on this repo |
| ~~Z3~~ | *Dropped 2026-12-02.* Was: warn when one commit touches several zones. Too strict for what it protects (almost every kit change also edits `docs/`), and a mixed commit does not break `git subtree split`; it only makes the split history less tidy. Z6 would show any real damage | n/a |
| Z4 | Lint and the LOG check read only `collab.toml` paths and ignore `demos/**` and `kit/templates/**` | Example rows being mistaken for real ones |
| Z5 | Installed copy equals `kit/` source (symlinks do not work: tools find the root as the parent of `tools/`) | Dogfooded copy drifting |
| ~~Z6~~ | *Retired 2026-12-08 (script and test kept in a local, untracked stash).* **Extractability dry run:** `git subtree split --prefix=kit` into a temp branch, run the kit tests there, generate demo A with `--kit` pointing at it | The one-repo choice becoming irreversible |
| Z7 | Generate each demo twice; the two trees must be identical | Demos that cannot be redone reliably |

**Extracting later.** If findings say the layout is wrong, the cut lines already exist: `kit/` and `demos/` have one-way
dependencies (demos depend on the kit, never the reverse), and records carry the `area` tag.
`git subtree split` or `git filter-repo --subdirectory-filter` then yields a clean kit history, and `grep` on `area` splits the
LOG and the ledger. Z6 proves this works, and is run at each phase end, not only when needed.

**Signals to split into separate repos:** the kit gets an outside adopter and needs releases; recipes change faster than the
kit and the history gets noisy; CI time for demos starts to slow kit changes.

**Alternatives considered**
| Option | Verdict |
|---|---|
| One repo with zones (above) | **Chosen to start.** Fastest iteration while the kit is unstable; dogfooding needs no cross-repo pinning |
| Two repos from day one (`kit`, `demos`) | Cleaner, but every kit change needs a cross-repo bump while the interface is still moving. Kept as the first extraction target |
| Demos as nested repos or submodules inside this repo | **Rejected:** sessions launched in a nested demo would be counted as this repo's (scope is by launch-directory prefix), and nesting complicates hooks and `git user` |
| Kit only; demos generated from recipes kept inside `kit/` | **Rejected:** couples teaching material to the installable product and puts answer keys in what people install |

**Built 2026-12-02:** Z2, Z4 and Z5 as tests in `kit/tests/test_guardrails.py` (Z5 through `adopt.py drift`; skipped here until this repo installs its own copy). Z1 and Z7 need
`make_demo`; Z6 needs both a `--kit` build and the demos. A `COLLAB_NOW` setting fixes the clock so a scripted history can be reproduced exactly.

**Built 2026-12-02 (scripted mode):** `demos/make_demo.py` with Z1 (refuses an output path inside the repo), `--kit`, `--at-episode`, `--force` only on a directory with a manifest, and `check_demo`;
recipes A and B; Z7 as a test (generate twice, identical commit ids and trees). `demos/z6_extractability.py` was Z6 (retired 2026-12-08). The ledger in a scripted demo is synthetic and says so. *Built 2026-12-03:* live mode (`demos/live.py`, demos A and C): a real headless `claude -p` per agent step, person steps for what the owner would do, a report of observations rather than pass or fail, tours that say who did the work (scripted tours say that no agent ran). Not built: Codex in live mode, episode
prompt files, episodes 5 to 8 of 9.5, `--kit <url@ref>`.

**Build order (each step leaves the repo consistent):**
0. **Done 2026-12-01.** `git init` (branch `main`), then two commits (rewritten to the global identity after Q2): the existing files imported as they were, then moved into zones
   (`docs/DESIGN.md`, `docs/usage_ledger_design.md`, `kit/`, empty `demos/`) with a README per zone, a root README and `.gitignore`; no new
   behavior; the 23 kit tests still pass. Review decisions are in 4.1b.
1. Write the guardrails first (Z1 stub, Z2, Z4, Z5, Z7 skeleton) so they exist before content does. *Not started.*
2. **Retrofit rehearsal (replaces "dogfood by copy script"; see section 11). First run done 2026-12-02 on a copy (`docs/notes/2026-12-02_retrofit_rehearsal.md`); F12, F22, F7, F9 and F1 fixed since; re-run pending.** Run the retrofit process on this repo **by hand**
   (the agent following `ADOPT.md`), with an observation log. The friction found is the spec for the `adopt` command, which is
   built *after* the rehearsal, not before. Suggested order from here: re-run the rehearsal on the fixed kit; then build the first `adopt` pieces
   (inventory with the ignore rules, Gate A and Gate B, `.tmpl` rendering, additions-only check); then step 1 guardrails; then steps 3 to 5.
3. `make_demo` with manifest, determinism test and `--kit`; empty recipe skeletons for A and B.
4. Demo A, then demo B, each with its answer key and `check_demo`.
5. Z6 extractability dry run as the gate to calling v0.1.

### 4.1b Step 0 review: decisions (resolved 2026-12-01)

State after step 0: a git repo on `main` with two commits (import as-is, then reorganize). `docs/DESIGN.md` is this document (renamed
from `2026-10-28_collab_framework_design.md`), `docs/usage_ledger_design.md` has a one-line banner saying it predates the extraction,
`kit/` is unchanged apart from its README link, `demos/` holds only a README, and `plan/` does not exist yet (step 2).
Each question lists the options. All four were answered on 2026-12-01; the **Decision** line under each records the outcome.

**Q1. Folder and project name.** Decide before step 2: the ledger scopes by launch directory and Claude Code keys its project
folder (transcripts, memory) to the path, so a rename after sessions have started splits that history.
| Option | Pros | Cons |
|---|---|---|
| a. Keep `collab_agent_human` | No change; nothing to relaunch | Awkward as a repo or package name; renaming later splits ledger scope and transcript history |
| b. Rename now to `collab-kit` (the working name used in this doc) | Matches the doc and the future package; free right now (no ledger yet) | Moves the folder in use; sessions must be relaunched from the new path |
| c. Choose a different name now | Avoids a second rename | Needs a naming decision before step 2 |
**Decision: b.** The folder is now `collab-kit` (renamed before any session ledger existed, so no history is split).

**Q2. Commit identity.** Step 0's commits are local and unpushed, so they can be rewritten.
| Option | Pros | Cons |
|---|---|---|
| a. A repo-local identity (a project or business address) (**used in step 0**) | Same name in ledger filenames across your projects | An address on a repo that may become public |
| b. The person's global git identity | Personal attribution; no repo-local config | Ledger file names follow the person's name, so they differ from any earlier repo-local name |
| c. A project-specific identity | Clean separation if the repo is shared | A third identity to maintain |
**Decision: b.** The repo-local identity setting was removed and the two commits were rewritten to the global identity (the commits were
unpushed). Ledger files for this repo will be named after the global `user.name`.

**Q3. Names of the two docs.** I renamed them to `docs/DESIGN.md` and `docs/usage_ledger_design.md`.
| Option | Pros | Cons |
|---|---|---|
| a. Keep undated names | Stable links; matches the layout in 4.1; git history keeps the dates | The 2026-10-28 date is no longer visible in the file name |
| b. Keep the dated names | Shows age at a glance | Links change when the doc is revised; contradicts "DESIGN.md, kept current" in 4.1 |
| c. `DESIGN.md` plus dated snapshots in `docs/history/` | Stable name and visible history | More files to keep in sync; git already holds the history |
**Decision: a.**

**Q4. How strict is guardrail Z3** (a commit touching more than one zone)?
**Decision (revised 2026-12-02): drop Z3 altogether.** First answered "c, warn then block" on 2026-12-01, then reversed after the
review: the row counted `docs/`, which changes with nearly every kit change, and a mixed commit does not break a split (`git subtree
split` keeps the part of the commit under the chosen folder). The extractability dry run (Z6) is the real test. Which extraction tool
to use, `git subtree split` or `filter-repo`, is deferred until we split.

**Q5 to Q7 (adoption process, 2026-12-02)** are in section 11.

### 4.2 What an adopting project gets

```
AGENTS.md                    # project facts (owned by the project) + one link to the protocol
CLAUDE.md                    # `@AGENTS.md` + Claude-only notes (thin)
collab.toml                  # project-specific settings (what counts as a production write, paths, agents)
docs/collab/PROTOCOL.md      # framework rules, versioned, replaced on `upgrade`
.githooks/pre-commit         # calls `collab record --sweep` then `collab check --staged`
.claude/settings.json        # Stop and SessionEnd hooks
plan/LOG.md                  # one line per event (growing)
plan/open_work_next.md       # the queue / issues registry (growing)
plan/tasks/                  # task docs ("fact files"), one per task (renamed from plan/review, section 15, 2026-12-03)
plan/usage/                  # <yyyy-mm>_<git user>.csv and tasks.jsonl (committed)
.collab/                     # LOCAL, gitignored: private windows, state, caches
```

**The split you asked for.** The project owns `AGENTS.md`/`CLAUDE.md` content (what the project is, its runbook, its
authority order, its hazards). The framework owns `docs/collab/PROTOCOL.md` (how we log, track tasks, record usage,
exclude private work). `AGENTS.md` links to the protocol in one line, so upgrading the framework never edits project text.

### 4.3 Versioning
Copy, don't depend. Each adopter records `collab_version` in `collab.toml`. `collab upgrade` shows a diff of the
framework-owned files (PROTOCOL, hooks, templates the project did not edit) and applies it only on confirmation.

## 5. Configuration (`collab.toml`)

The only project-specific logic in the tools is what counts as a "production write". Everything else is generic.

```toml
collab_version = "0.1"
project = "myproject"

[records]
log = "plan/LOG.md"
queue = "plan/open_work_next.md"
tasks = "plan/tasks"
usage = "plan/usage"

[log]
row_max_chars = 150
rotate_entries = 300
rotate_kb = 100

[production_write]            # any ONE trigger present today means a LOG row is required
globs = ["../data/*.bak-{today}-*", "../data/pipeline_logs/{today}*"]
# command = "scripts/did_write_today.sh"   # alternative: exit 0 = a write happened

[agents]
enabled = ["claude", "codex"]

[privacy]
default_mode = "on"           # on | off  (counts-only deferred, see 7.4)
```

`{today}` expands to the local date. A project with no production concept leaves `[production_write]` empty and the
LOG check becomes advisory.

## 6. Components

### 6.1 Task journal (`plan/usage/tasks_<user>.jsonl`, committed; one file per person, Q8)
Append-only JSON lines `{ts, event: start|end, task, agent: any|claude|codex, git_user, os_user, by_agent, by_model, by_how, session}`. `session` is the id of the agent session that issued the event (empty for a person at a plain terminal); a call is attributed from events of its own session first, then from events with no session, and events of other sessions are ignored, so two sessions of one person do not redirect each other (2026-12-08). A slug without a date is dated when the task starts, so a task keeps one name and one doc. Two people never append to the same file, so there are no
merge conflicts; every reader takes all `tasks_*.jsonl` (and the old shared `tasks.jsonl` if it exists; `task.py split-journal` migrates it once).
`task.py start <slug>` / `end` / `status` / `hint`. `hint` prints one line when the current person has no active task; the Claude SessionStart hook shows it
(`[tasks] nudge = false` turns it off), so work is not silently recorded as `unassigned`; the viewer lists unassigned sessions. Slug `^[a-z0-9][a-z0-9._-]*$`. The latest event at or before a call's
timestamp for that agent (or `any`) decides the call's task; an `end` event means `unassigned`.

### 6.2 Ledger (`plan/usage/<yyyy-mm>_<git user>.csv`, committed)
One row per (date, agent, session, task, model, effort). Fields:
`date, agent, git_user, os_user, session_id, task_id, model, effort, api_calls, input_uncached, cache_read,
cache_write, output, reasoning, active_s, first_ts, through_ts, branch, version`.
- **Idempotent** through a per-(agent, session) `through_ts` watermark; upsert merges.
- **Per user, per month** files avoid merge conflicts between people.
- `active_s` = sum of gaps between consecutive calls, each capped at 600 s.
- Writes are atomic (temp file then rename).
- Hook mode swallows every error and prints nothing. A usage tool must never break a session.

### 6.3 Normalized columns and adapter mapping

| Column | Claude Code | Codex |
|---|---|---|
| input_uncached | `input_tokens` | `input_tokens - cached_input_tokens` |
| cache_read | `cache_read_input_tokens` | `cached_input_tokens` |
| cache_write | `cache_creation_input_tokens` | `cache_write_input_tokens` |
| output | `output_tokens` | `output_tokens` (includes reasoning) |
| reasoning | `thinking_tokens` | `reasoning_output_tokens` |

Formats are undocumented and can change, so each adapter ships a **contract test** (section 8.4).

### 6.4 Adapter interface

```python
class Adapter:
    name: str
    def discover(self, project_root) -> Iterable[Transcript]: ...     # scoped by launch cwd
    def calls(self, transcript) -> Iterable[Call]: ...                # deduped, one per API call
# Call: ts, session_id, model, effort, input_uncached, cache_read, cache_write, output, reasoning, branch, version
```
Claude: transcripts under `~/.claude/projects/<encoded cwd>*`, confirmed by the `cwd` inside the file; dedupe by
`requestId`; skip `<synthetic>` and zero-usage records. Codex: `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`;
`session_meta.cwd` for scope; `turn_context` for model/effort; `token_count` events for usage.
**Scope rule:** a session counts only if launched inside the project root (prefix match on the recorded cwd).
A session is one unit; a session launched elsewhere that later visits the repo is not counted, and sessions
launched in a parent folder spanning several repos are undercounted by design.

### 6.5 When recording happens
- Claude: `Stop` and `SessionEnd` hooks run `collab record --from-hook`.
- Any agent: `.githooks/pre-commit` runs `collab record --sweep` so Codex sessions are picked up at commit time,
  then stages `plan/usage/*.csv` and `tasks.jsonl`.
- Codex has no equivalent hook today; if it gains one, the adapter just calls the same command.

### 6.6 LOG check and lint (agent-neutral)
`collab check` exits non-zero if `[production_write]` shows a write today and `plan/LOG.md` has no `^| <today> ` row.
The Claude `Stop` hook turns that into a one-time block; the pre-commit hook only warns (and blocks after the
adoption soft-landing period). `lint_log.py` checks row shape (four cells, a valid date, a range such as `2026-09-08/09` is allowed), length
(`log.row_max_chars`), area and pointer present, and date order. The pre-commit hook runs it on **the rows the commit adds** (old rows are not judged again),
warning or blocking by `log.enforce`; `doctor` reports the whole file. That every pointer resolves is not checked yet.

### 6.7 Task docs (the "fact files")

**Lifecycle.** `collab task start <slug>` creates `plan/tasks/<date>_<slug>.md` from a template, if none exists,
with `status: planned`, and records the path in the journal. The agent fills the plan before doing the work. As work
proceeds the doc is updated in the same commits as the code or data change. `collab task end` asks for a closing
status (`done | abandoned | superseded`) and checks the doc has a Result section.

**Template** (sections are headings so they can be linted and rendered):

```
---
task: 2026-10-28-short-name
status: planned | in-progress | done | abandoned | superseded
owner: <git user>            # people and agents who touched it are derived from the ledger, not typed
queue: D3                    # queue row(s) this task serves
---
# <title>
## Goal and success criteria          (written first, before work)
## Plan                               (steps, risks, what will be measured)
## Log of work                        (dated, appended: what was run, measured, decided; pointers to commits)
## Result                             (filled at close: what changed, before/after numbers)
## Decisions and dead ends            (what was rejected and why; git cannot recover this)
## Open items                         (each becomes or links to a queue row)
```

**Rules.**
- A task doc is the *detail*; the LOG row is one line pointing to it; the queue row says what is still open.
- Edit in place while in progress; once `done`, add dated addenda instead of rewriting history.
- `collab lint` flags: `in-progress` with no change for N days, `done` without a Result, Open items with no queue
  link, and a LOG pointer to a task doc that does not exist.
- Small tasks may use a short task doc (Goal, Result); the framework should not make a one-line fix heavy.

### 6.8 Doctor and silent failures
Built 2026-12-02 (`kit/tools/doctor.py`, after rehearsal findings F12 and F22). `doctor` checks: the `python3` the hooks will actually use
(can it import the kit, which version, is it the same one running the check), config parses, `jq` present when Claude hooks exist,
`.claude/settings.json` valid, `core.hooksPath` set and the pre-commit executable, the ledger path not ignored by git, earlier hook errors,
agent transcript folders, and kit-owned files edited since install (from `MANIFEST`). It exits 1 on any FAIL.

How failures are made visible instead of silent:
- `check_log_row.py` exits 0 (fine), 1 (a problem, message on stdout) or 2 (the check could not run, reason on stderr). A caller treats
  anything else, or exit 1 with no message, as a crash.
- `githooks/pre-commit` and `.claude/hooks/collab_run_guarded.sh` capture stderr of each step; a failing step is appended to
  `.collab/hook_errors.log` (local, ignored) and reported with one line pointing to `doctor`. They never block the commit or the agent for a crash.
- `.claude/hooks/collab_session_notice.sh` (SessionStart) tells the agent and the person that earlier hooks failed.
- Config is read with `tomllib` when present and a built-in reader otherwise (Python 3.9+); an unsupported construct is a `ConfigError`, never a
  silent default.
Still to do: `doctor` is not yet run by an installer step, and Codex has no equivalent of the SessionStart notice (it relies on the
AGENTS block line "if a hook says could not run, run doctor").

### 6.9 Ledger decisions, verified facts and known limits (merged 2026-12-02 from `usage_ledger_design.md`)
**Decisions.** A sidecar, not LOG columns: the LOG stays one short row per unit of work and its pointer cell carries `task:<slug>`. Attribution is per API call by
timestamp, so one session can hold many tasks and one task can span sessions, people and agents; a journal event with `--agent` applies to that agent only. Identity is
`git config user.name` plus the OS user; no account ids, no prompt or tool content. No dollar cost is stored (model and effort are recorded instead).

**Verified against real transcripts.** Claude logs one request several times while streaming: keep the last record per `requestId` (a naive sum overstated
output about 2x). Codex can report a call twice with an unchanged cumulative total; the sum of per-call `last_token_usage` equals the final cumulative total exactly;
`total_tokens = input + output`, so reasoning tokens are inside output, and `cached_input_tokens` is a subset of `input_tokens`. A second run records nothing new and
the file hash is stable.

**Scope (which sessions count).** The ledger lives inside the repo, so another repo or clone keeps its own. A session counts only if it was launched inside the repo (the
cwd recorded in the transcript, both agents); a session launched elsewhere is never counted even if it later visits the repo, and the reverse. Claude's project folder name is
a lossy encoding (non-alphanumerics become `-`), so the sweep matches by name prefix and then confirms by cwd, which also finds sessions launched in a subdirectory or
worktree. Sessions launched in a parent folder that spans several repos are undercounted by design (Q12 covers importing them by choice).

**Known limits.** `cache_write_input_tokens` is treated as additive for Codex (always 0 in the sample). Codex has no hook, so its sessions are recorded at the next commit,
and transcript retention could drop old ones first (`doctor` warns when an unrecorded transcript is `usage.expiry_warn_days` old). Subagent (sidechain) usage counts only if it
appears in the main transcript file. `active_s` is a lower bound of working time, not billing time. The pre-commit hook is per-clone config: a clone without it still gets the
Claude hooks but not the sweep.

### 6.10 Who did it: agent, model and person (built 2026-12-04)
A merged LOG has to say who wrote each row. Before this, the LOG had no such cell, the task doc had one `owner`, the task journal said `agent: any` (the scope of the event, which agents' calls it covers) and git showed the person's identity for every commit, agent or not.
Only the ledger knew the agent and the model, taken from transcripts, and the join from a row to the ledger needs the `task:` pointer and the hooks.

- **Detection (`tools/who.py`), in order of trust:** a person's statement (`COLLAB_WHO=agent/model`); the nearest ancestor process called `claude` or `codex`; the agent's session variables
  (`CLAUDE_CODE_SESSION_ID`, `CODEX_THREAD_ID`); with both families' variables present (a Codex started from Claude carries both) the session whose transcript was written last; no agent marker at all means `human`; otherwise `unknown`,
  never a guess. An agent's own declaration (`--by-agent`, `--model`) only fills a gap and never overrides what was found: a live Codex run declared `gpt-5` for a session its transcript and the ledger show as `gpt-5.6-sol`, so the first version, which let a declaration win, recorded a wrong model. The model and effort come from that session's transcript (neither agent puts its model in the environment; Codex's first command runs before any token count, so its `turn_context` record is used). **Verified 2026-12-04:** Claude Code
  (interactive and headless) and Codex (nested in Claude); Codex's sandbox forbids `ps`, so the ancestry is empty there and the variables and transcript decide. **Verified 2026-12-08:** interactive Codex on its own (demo B, run by hand): the commits it made carry `Agent: codex/gpt-6.1-sol`, so the hooks ran inside the Codex process, and its LOG rows say `codex/gpt-6.1-sol`. Not verified: Claude started from Codex.
- **LOG:** a fifth cell `By` = `agent/model · person` (`human · person`, `unknown · person`). Written by `tools/log_row.py add`, not typed. Rows count 150 characters without it. A log whose header has no `By` column is judged on four cells, so an older log needs no migration;
  a new row without `by`, or with `unknown`, is a lint warning, and `doctor` counts them. Rows added later from history or an old log (`backfill.py accept`) say `backfill · person` or `harvest · person`: drafted afterwards, accepted by that person.
- **Task journal:** each event keeps `agent` (the scope, `any` unless a person narrows it: changing it would drop a Codex's calls out of a task Claude started) and adds `by_agent`, `by_model`, `by_how`. A task doc gets `started_by`.
- **Commits:** `prepare-commit-msg` adds `Agent:` and `User:` trailers (not for merges or amends). The trailer comes from the process that runs `git commit`. In headless `codex exec -s workspace-write` (what `live.py --agent codex` runs) `.git` is read-only, so the agent could not commit and the trailer came from whoever committed afterwards (the runner, or a person). In an interactive Codex session, run by hand on 2026-12-08 (demo B), Codex committed itself and the trailer names it. So whether Codex can commit depends on how it is run, not on Codex as such. The LOG cell, not the trailer, says who did the work.
- **Not built:** a check that a row's `by` agrees with the trailer of the commit that added it; `by` in the viewer's usage pages and the home page; a per-call model (a session can switch models; a row records the model at the time).

## 7. Privacy: session-specific opt-out (scope: the framework only)

Out of scope: agent transcripts, retention, provider-side data. The framework only decides what it writes to the
ledger and journal.

### 7.1 Mechanisms
1. **Private window.** `collab task private` / `collab task resume`. Calls inside the window are dropped entirely
   (not even `unassigned`). Suited to long-lived sessions where the decision comes mid-stream.
2. **Forget.** `collab forget --since <time>` or `--last 90m` or `--session <id>`. It rebuilds the affected session
   from its transcript while skipping the excluded ranges (ledger rows are aggregated, so a window can't be subtracted).
3. **Alternative to exclusion: an exploration bucket.** `collab task start explore-<yyyy-mm>` keeps the calls counted
   but in their own task, so reports are not polluted. A documented habit, no code.

### 7.2 Where markers live
`.collab/private.jsonl`, **local and gitignored**. A committed marker would itself reveal when someone was private.
Ledger rows are not staged until pre-commit, so `forget` is clean before commit; after commit the row is in history
and `forget` must say so.

### 7.3 Rules
- Personal choice; the team cannot force recording.
- **Privacy is not audit.** A production write inside a private window still needs a LOG row; the Stop hook keeps
  that check and drops everything else.
- Reports append "excludes N private session(s)" without identifying them.
- Fail toward not recording: if the marker cannot be read, skip the session.

### 7.3a Built 2026-12-02
`task.py private` / `resume` and `usage_ledger.py forget --last | --since | --session` (`--dry-run` shows what would change). Markers are `private` / `resume` events, closed
`window` ranges and `session` exclusions in `.collab/private.jsonl`. Dropped calls are not recorded and not counted as `unassigned`; a later sweep drops them again, so deleting
the marker file brings them back at the next sweep (the person's own choice). An unreadable marker file stops recording and writes to `.collab/hook_errors.log`. `forget`
removes the person's own rows of each affected session and re-records it from the transcript; it says when the removed rows were already committed. Reports and the
viewer say "excludes N private marker(s)". Tested with Claude transcripts; the Codex path is shared code but has no forget test yet.

### 7.4 Deferred
`counts-only` mode (daily totals, no session ids or fine timestamps) and standing rules (by directory/time of day)
are worth building when other teams adopt. Decide the default for new adopters then.

## 8. How the framework is tested

### 8.1 Unit tests (fast, no network, no agents)
Synthetic transcripts in `tests/fixtures/`, covering:
- Claude streaming dedupe; `<synthetic>` and zero-usage skipped.
- Codex cached-subset mapping; repeated cumulative totals; sum of per-call equals final cumulative total.
- One session split across two tasks by call time; one task across two sessions, two users, two agents.
- Watermark idempotency; second run adds nothing; idle-gap cap.
- Upsert merge; atomic write; per-user, per-month file naming.
- Scope: sibling project excluded, subdirectory and worktree included, colliding folder-name encodings resolved by cwd.
- Private window drops calls; `forget` rebuild matches a clean run; a production write in a private window is still flagged.
- Task journal: slug validation, `end` means unassigned, `any` versus agent-specific events.
- LOG check: no-match glob; today's row present/absent; staged-copy mode; config `command` trigger.
- LOG lint: row too long, missing pointer, pointer to a missing file or line.
- Task docs: template created on `task start`; lint flags stale `in-progress`, `done` without Result, orphan Open items.

### 8.2 Invariants (property-style, randomized fixtures)
- **Partition:** the sum of tasks (including `unassigned`, excluding private) equals the session total.
- **Idempotence:** recording twice equals recording once.
- **Order independence:** shuffling transcript lines (within timestamp ties) does not change totals.
- **No content:** no ledger row contains any string from the fixture's message text (guards counts-only).

### 8.3 Integration tests (temp git repo)
Create a repo, run `collab init`, install hooks, then drive the real scripts: commit with a missing LOG row
(expect warning), simulate the Stop hook payload (expect block once, then pass on `stop_hook_active`),
commit with a fresh fixture transcript (expect CSV staged). Run on macOS and Linux in CI.

### 8.4 Agent contract tests (catch format drift early)
- A bundled **schema sniffer** reads a real transcript if one exists on the machine and checks that each expected
  field is present and typed; it fails with a clear message ("Claude 2.x changed `usage`") instead of recording zeros.
- A **canary** run (manual, opt-in) launches each installed agent on a trivial prompt in a scratch repo, then
  checks the ledger gained a plausible row. This is the only test that spends tokens; keep it tiny.
- Adapters pin the agent versions they were verified against (the ledger already records `version`).

### 8.5 Viewer tests
Render fixtures to static HTML; snapshot-compare; check that every link and `task:<slug>` join resolves.

### 8.6 Acceptance checklist for v0.1
- [ ] `init` on an empty repo and `--adopt` on an existing project's tree produce no destructive changes (dry-run diff reviewed).
- [ ] All unit and invariant tests pass; contract sniffer passes on both agents.
- [ ] Re-running `record` on a set of real transcripts reproduces an existing ledger within 0 rows of difference.
- [ ] The demo (section 9) runs end to end, scripted, with no live agent.

### 8.7 Repo hygiene tests (the guardrails in 4.1a)
Z2, Z5 and Z7 run with the kit tests. Z1 and Z4 are unit tests of `make_demo` and the lint paths. (Z3 was dropped.)
Z6 is a script run at each phase end and before any tag.

## 9. Example project and demo

### 9.1 Why
It proves the framework on something small and public, gives newcomers a rehearsal, and is the integration test.

### 9.2 Selection criteria and the candidates considered

The demos exist so a newcomer can run something small and see the framework earn its keep. Criteria:
1. **Quick:** scripted run in about 2 minutes; a live run with real agents in 30 to 60 minutes.
2. **Self-contained:** no network, accounts or keys. Any data is **bundled in the demo** (small, deterministic, generated by a
   seeded script and committed with a checksum, so there is no download and no license question).
3. **Minimal dependencies:** Python 3.11+ standard library only (`sqlite3`, `csv`, `unittest`, one static HTML file).
4. **Different shapes**, so between them the demos stress different parts of the framework.
5. **Checkable:** a deterministic scripted version (fake agent) and an end state that can be asserted.
6. **Each demo is its own git repo.** Scope, hooks and `git user.name` are per repo and the ledger scopes by launch directory.

| Option | Shape | What it exercises | Decision and reasoning |
|---|---|---|---|
| **A. Mini data pipeline + static site** | Data with production writes | Backup then write, LOG-row hook, an incremental load with a "bare run reprocesses everything" trap (a `--since` watermark lesson), whole-row diffs | **Chosen.** The only way to show enforcement of the LOG habit |
| **B. Small CLI tool with tests** | Pure code, no data store | Tasks, task docs (dead ends, decisions), per-task usage, Claude and Codex handoff, private exploration; the LOG check stays advisory | **Chosen.** Most different from A: proves the framework helps without any data, which is most projects |
| **C. Tiny web app with a SQLite store** | Code plus state | Migrations as production writes, rollback, several users | **Not now.** Needs a server and a browser to verify, and its production-write story duplicates A. Revisit to demo multi-user collaboration |
| **D. Incremental fetcher for a public API** | Data, incremental | Watermarks, refresh, retries; nearest to a typical data job in spirit | **Not now.** Needs the network, depends on an external API that can change or throttle, cannot be deterministic. A gets the watermark lesson from dated local files. Revisit as a "real world" demo after v0.1 |
| **E. Small ML experiment** | Experiments | Task docs shine (variants tried, dead ends), result tables | **Not now.** Heavy dependencies, nondeterminism and long runs conflict with criteria 1 to 3. Revisit if research teams adopt |
| **F. Frozen messy repo with history** (not from scratch) | Brownfield | `--adopt` is non-destructive; backfill scored against an answer key | **Phase 2 fixture, not a demo.** Required by episodes 7 and 8, but it is a recorded repo, not something built live |

### 9.3 The two chosen demos

**Demo A: `bike_share` (illustrative name), a data pipeline and a static site.** A typical data job at toy scale:
raw files, then a cleaned store, then derived tables, then a site.
- **Data (bundled):** three monthly CSVs of trips (about 300 to 500 rows each) from a seeded generator, committed with a
  checksum. They contain, on purpose: one trip present in two files, a few malformed rows, and a trip that crosses a
  UTC/local midnight, so the traps below are real.
- **Pipeline:** `ingest` (loads files newer than a watermark into `data/trips.db`, SQLite) → `clean` → `derive` (monthly
  and by-station aggregates) → `build_site` (one `site/index.html`, inline SVG charts, no CDN).
- **Production write:** anything that writes `data/trips.db`, which requires a backup `data/trips.db.bak-<date>-<note>`
  first, as a real pipeline would. `collab.toml` for the demo uses that glob, so the Stop hook and pre-commit have a real rule to enforce.
- **Deliberate traps** (each maps to a lesson from practice and is written up in the demo's runbook): a bare `ingest` defaults to
  the epoch and reloads everything (always pass `--since`, dry-run first); the trip id is not unique across files (diff by whole
  row, not by key); bucketing months by local time instead of UTC shifts totals.
- **Tasks the demo walks through:** T1 ingest, T2 derive, T3 site, T4 exploration (private window), T5 a station page handed to Codex.

**Demo B: `csvpeek` (illustrative name), a small command-line CSV summarizer.**
- **Data (bundled):** three tiny CSVs used as test fixtures: clean, messy (ragged rows, a byte-order mark, mixed types), empty.
- **Scope:** `csvpeek file.csv` prints rows, columns, inferred types, null counts and top values; `--format json`; tolerant of bad rows.
- **No production write:** `[production_write]` is left empty, so the LOG check is advisory. That is the point: the value
  here is task docs, usage by task and agent, and the handoff.
- **Tasks the demo walks through:** T1 core summary (tests first), T2 `--format json`, T3 robustness to bad rows (Codex),
  T4 exploring odd inputs in a private window, T5 README and release notes.

**Built 2026-12-03 (demos for people, not only for tests).** The purpose of a demo is for a person to see what to expect, so each generated demo can be turned into a click-through
**tour** (`demos/make_tour.py`): the project step by step from its git history, what changed at each step (your files, files the kit changed after approval, the kit's files, the records
that grow), the new LOG rows, the task docs, a growth table, and the read-only viewer exported as it looked at each step; optional screenshots; no JavaScript; synthetic usage is stated.
A **third demo, C `tidy_shop`**, is a retrofit: 21 commits, a hand-written LOG, its own `AGENTS.md`, pre-commit hook and Claude settings; its episodes install on a branch, approve the
touch points, backfill (`--skip-logged-days`, an `origin` row, the kit's own commits left out, merged by date) and run a first task. The demo manifest records each episode's commits
and story; the ledger is flushed with every commit so usage grows with the project. (A recording script, `SCREENCAST.md`, was dropped on 2026-12-08: the quickstarts and the `gh-pages` showcase replace it.) Live mode was built later; the episode prompt files remain unbuilt, and the demos stay in this repository (see the decision log, 2026-12-08).

### 9.4 Two ways to run a demo, and how a demo repo is made
- **Scripted, no agent (CI default).** A `fake_agent` helper writes synthetic Claude and Codex transcripts and runs the same
  edits, commits and hooks a person would. Deterministic, free, fast (the 2-minute target).
- **Live, with real agents (manual).** The same episodes driven by the prompts in 9.5, so a person sees a real session produce
  real task docs, LOG rows and usage (the 30 to 60 minute target).
- **Generating a demo:** `python demos/make_demo.py <a|b> --out <dir outside this repo> [--kit <path|url@ref>] [--at-episode N]`
  creates a fresh git repo with the bundled data and the kit installed by `init --adopt`, makes a baseline commit, and prints
  the first prompt to paste. Running it twice yields identical repos (seeded data, fixed timestamps), so the answer keys can be
  asserted. The redo, isolation and extraction rules are in 4.1a.
- **`--no-kit` (built 2026-12-08):** stops at the starting project, before the kit is installed: for demo A the baseline commit, for the retrofit demo C its own 21-commit history.
  It writes no kit, no manifest and no fixed git identity, so the person's own identity applies and they install the kit themselves with `adopt.py init --target .`, as a real adopter would.
  This is the starting point the quickstarts (9.7) use. Demo A's `PLAN.md` is not in its baseline (the live recipe adds it), so the quickstart for A must supply it (open, 9.7).

### 9.5 Episodes and pre-configured prompts
Written for demo A; demo B reuses episodes 0, 1, 4, 5 and 6 with its own task list (9.3). Episode prompts live in
`demos/<demo>/prompts/`. Each file states purpose, inputs, the output contract, and guardrails.

| # | Episode | Prompt file | What it verifies |
|---|---|---|---|
| 0 | Adopt the framework | `00_adopt.md` | `init` result, `doctor` green |
| 1 | Plan, then build ingest under a declared task | `10_build_ingest.md` | task doc created with a plan before code; journal; first ledger rows |
| 2 | Run the pipeline (production write) | `20_run_pipeline.md` | hook blocks until a LOG row exists |
| 3 | Build the website; keep the task doc current | `30_build_site.md` | task doc goes planned → in-progress → done; queue row updated |
| 4 | Exploration inside the same session | `40_explore_private.md` | private window drops those calls |
| 5 | One task across two sessions, then Codex | `50_handoff_to_codex.md` | task spans sessions, users, agents |
| 6 | Open the viewer | `60_view.md` | task page joins LOG, review, commits, usage |
| 7 | Adopt a pre-existing messy repo | `70_adopt_existing.md` | `--adopt` is non-destructive, warn-only |
| 8 | Backfill from history (phase 2) | `80_backfill.md` | draft LOG matches the answer key |

**Bootstrap prompts** (the ones that build the records and fact files) are generic, so they live in the kit, `kit/prompts/bootstrap/`:
- `structural_files.md`: draft the project's `AGENTS.md` (overview, authority order, hazards, runbook pointers).
  Ask the person for anything not in the repo. Never invent a command; cite the file it came from.
- `task_doc_plan.md`: given a goal, write the **plan** section of a new task doc (success criteria, steps, what to
  measure, risks) before any work starts, and show it for sign-off.
- `task_doc_update.md`: at a checkpoint, append to "Log of work" from what just happened (commands run, numbers
  measured, decisions) and refresh the Open items; never rewrite earlier entries.
- `task_doc_close.md`: write Result and Decisions-and-dead-ends, set status, and propose queue rows for open items.
- `log_from_history.md`: propose LOG rows from commits and diffs in a given window. Output rows with
  `source: inferred`, cite commit hashes, leave unknown fields blank.
- `task_doc_from_history.md` (phase 2): reconstruct a *draft task doc* for one cluster of commits, labeled `inferred`.
- `queue_from_todos.md`: collect TODO/FIXME, open branches and unmerged PRs into a draft queue, each row with its evidence.
- `decision_dead_ends.md`: ask the person targeted questions about rejected options, since git does not record them.

Vocabulary is as in 2.1: "fact files" are the per-task docs that begin as plans and grow; the structural files are separate.

### 9.6 Backfill demo (phase 2)
Ship a **fixture repo with ~40 commits and no framework**, plus an **answer key** (the LOG a human would have written).
The backfill is scored against the key (area, title, grouping), and the demo shows what each cost tier recovers. This is fixture F in 9.2.


### 9.7 Quickstarts and a finished-project showcase (decided and trialled 2026-12-08)

**Quickstart per demo.** One short `QUICKSTART.md` per demo, in the order a person does things: make a folder, build the starting project (`make_demo.py <demo> --out DIR --no-kit`), install the kit
with `adopt.py init`, start Claude or Codex, type these prompts, look here for this. The generic habits stay in `docs/collab/README.md` (R5); the quickstart holds only what is specific to the demo.
"What you should see" lines are drawn from the live runs' observation lists and phrased as "typically", never as pass or fail, because a real agent differs each time. One difference between the
agents is stated as unconfirmed: in the headless live runs (`codex exec -s workspace-write`) Codex's sandbox could not write to `.git`, so it could not commit; in an interactive Codex session (demo B, by hand, 2026-12-08) it committed itself, with its name in the commit trailer, so the quickstart says to commit yourself only if Codex reports it cannot. **Demos A and C only for now;
B waits until the owner has run it with a live agent.** The demos README links the quickstarts so the instructions live in one place; `SCREENCAST.md` was dropped.

**No zipped finished demo in the repo.** A zip is a binary that cannot be diffed, grows git history with each regeneration, goes stale as the kit changes (the `By` column, the `session` field and the
people guide were all added in one week), is a single non-repeatable agent run that a newcomer may think they have failed to match, and carries the real login name and absolute paths in a live demo's ledger.
What replaces it: (a) the scripted reference, built on demand with `make_demo.py` and cached by (kit version, recipe hash, seed), so the repeatable parts are not redone; (b) a static **showcase** of the
viewer exported after each step, so a visitor can see what a finished project looks like, stamped with its kit version and the caveat that a real run differs in wording and numbers (scripted demos: usage is synthetic).

**Where the showcase lives: a `gh-pages` branch (chosen 2026-12-08).** The owner's constraint was that a casual visitor to the GitHub repo should see a finished project without cloning, and that carrying it in clones should cost little. A trial of three layouts for demo A in a scratch repo (an orphan `gh-pages` branch served by GitHub Pages, an orphan branch of Markdown and screenshots, and a `docs/showcase/` folder on `main`; details in `docs/notes/2026-12-08_demo_showcase_trial.md`) showed the first to be the only one that gives a visitor the real viewer; the other two were dropped. The `gh-pages` pages came out well enough that the options are closed for now, and they are also what a screencast would use.

What the pages are: for each demo, a first page with the growth table (unlinked), a frame holding the viewer as it looked after each step with previous and next arrows, and the details collapsed below (`make_tour.py`). The viewer shows the attributed usage view, so a session's reads before its first task and its wrap-up after the last one appear under its task marked `inferred` (a note says how many); the table shows output tokens and input and cache tokens apart. Demos A and C are from live runs of Claude Haiku on the current kit (2026-12-08); demo B is from a session run by hand, Codex for two tasks and then Claude for two, built from a copy of the project with a manifest written by hand and the owner's name replaced in the export. Together they are about 5.9 MB, C being 3.9 MB because the viewer is exported after each of its eight steps. A footnote on C's table explains why its LOG count restarts at 0 after the install (the project's own LOG keeps its name and the kit starts a separate one).

Checked: building a tour twice from the same demo gives identical output; a search of the exports found no login name or absolute path. **Still to do:** the real publish (the trial branch is local and nothing was pushed); scrubbing identities in a live-run export is by hand today (a real ledger has the login name); a `make_tour` option for a project run by hand, so a manifest need not be written; the cache of the scripted build.

**Demo B live (built 2026-12-08).** `live.py b` runs four agent steps from a `PLAN.md` (core summary with tests first, JSON output, robustness, documentation) with the same prompts the quickstart would use, and reports observations (task docs and their LOG rows, the three fixtures, the project's own tests, README and release notes). The handoff from Codex to Claude is not part of it: `live.py` uses one agent per run. It has been tested with `--setup-only` and with its observations on an empty project, not yet with a real agent; the owner ran the same tasks by hand.

## 10. Viewer and backfill designs (summarized)

### 10.1 Viewer (phase 1b)
`collab view` starts a read-only stdlib HTTP server on localhost; no database, no build step. Views: LOG timeline
(filter by area, task, user), the queue with row ids linked to LOG rows, usage tables by task/model/user/day, the
doc tree in authority order, and a **task page** joining the LOG row, task doc, commits carrying `task:<slug>`,
and usage. `collab view --export dir/` writes the same pages as static HTML for sharing. The task slug is the join key.

**Built 2026-12-02 (read-only part, `kit/tools/view.py`, 21 tests).** Pages: overview (what needs attention: adoption status, hook errors, share of
`unassigned` usage, `inferred` rows), LOG with filters, queue (rendered as written), tasks, a page per task slug, usage by six groupings, document tree.
Checked on the rehearsal clone and in headless Chrome (desktop, 500 px, forced dark). Findings from that run: `docs/notes/2026-12-02_rehearsal2.md` (U1 to U6). Not yet: the `--open` flow tested in a real browser session (consent pages: see below).

**Scope and phasing (Q13, section 15).** Phase 1b (with the demos, after `adopt` in 1a) ships the read-only pages above. Phase 2, with the backfill, adds
consent pages: Gate A (folders to read), Gate B (line-by-line include/exclude of drafts and outside sessions), retrofit diff
approval and the one-shot approval list. Each consent page ends in a plain preview of exactly what will be written, and
writes nothing until confirmed. Out of scope: editing config, starting/ending tasks, editing the queue.
Safeguards for any page that writes or shows session excerpts: bind to `127.0.0.1` only; reject requests whose `Host` or
`Origin` is not the local server (CSRF, DNS rebinding); a per-launch token in the URL; writes go through the same functions
the CLI uses, and every action is also available from the CLI (the UI is never the only way; headless and CI keep working).

**Built 2026-12-03 (consent pages, `kit/tools/consent.py`, 36 tests).** A separate program from `view.py`, so the viewer stays GET-only and can never write. Pages:
the approval list (each proposal as a diff with an unticked checkbox, then a preview, then confirm; it calls `apply_approved`, so the hash check and the manifest update are
the CLI's), Gate A (detected candidates plus free text and exclusions, with a size and token estimate; confirm appends who, when and what to `docs/collab/gate_a.md`;
credential-like files are refused and never counted), Gate B for drafted LOG rows (include, edit, drop; checked for secrets, lint and date order by the same
`backfill.accept_rows` the CLI uses; a row must have exactly four cells) and Gate B for outside sessions (include or exclude each, optional time window, calls in the window
shown before confirm; imports through `usage_ledger.import_outside`). Safeguards as designed, plus: no JavaScript at all and a CSP with no script source; a POST needs a local
`Origin`, the token and form encoding; request bodies are capped; every value is re-validated at confirm time (a forged row number, an edited path or a stale file is
refused). Not yet: the approval list page needs `adopt.py`, which is in the kit source and not in an installed project (the page says so); nothing in the kit reads
`gate_a.md` itself, it is the record the adopting agent is told to read (ADOPT.md step 5); only headless Chrome was used to look at the pages, not an interactive session.

### 10.2 Backfill (phase 2)
*Tier 1 built 2026-12-02 as `kit/tools/backfill.py` (`draft`, `accept`; 11 tests): clusters by day and area (area from `[areas]` in `collab.toml`), skips records-only commits,
flags rows cut at a word boundary, writes a review file, and `accept` inserts the marked rows before the existing ones after the LOG lint. Rehearsal findings R3, R4, R6 are addressed;
U6 (turn confirmed rows into `task:` pointers) and tiers 2 and 3 are not built.*

1. **Deterministic pass (no tokens):** cluster commits by day and files touched into candidate units of work;
   draft rows with date, area from paths, file-change summary, commit links.
2. **Cheap enrichment (small model):** title and area per cluster from messages, diff stats, PR titles; cached by commit hash.
3. **Expensive pass only for significant clusters** (large, core logic, decision-like): stronger model on diffs, plus
   surviving session transcripts if any.
4. **Human review** in the viewer: accept, edit, reject. Every row is marked `source: inferred`.
Controls: a cost estimate before running, a `--since` window, per-commit caching, and a plain statement that
decisions and dead ends are not recoverable from git.

## 11. Adoption: greenfield and retrofit

The kit must work in two modes: **greenfield** (start a project with it) and **retrofit** (add it to a project that already has
history, docs, hooks and habits). Retrofit is the harder case and the one this repo uses on itself, so the process is designed for
it, and greenfield is the same process with the history steps skipped.

### 11.1 Rules that hold in both modes
1. **Never overwrite or silently edit a file the project owns**, `.md` or otherwise. The kit writes only files it owns, in names
   that do not collide; anything else is a *proposal* shown as a diff and applied only after a person approves it.
2. **A hard check:** after install, `git diff --name-status` against the starting commit must show only additions (`A`), except
   for the listed touch points the person approved. Any `M` or `D` fails the install.
3. **Read, don't replace.** Existing docs that look like records (a `CHANGELOG`, a `docs/plan.md`, a `TODO`, an existing
   `AGENTS.md`/`CLAUDE.md`, even duplicates of what the kit would create) are inventoried and treated as **sources** the agent reads;
   they never block the install and are never merged by machine.
4. **Collision means relocate, not overwrite.** If a kit default path exists (`plan/LOG.md`, `tools/`), the installer picks another
   location, records it in `collab.toml`, and says so.
   *Amended 2026-12-03 (owner's decision after rehearsal 3; replaces the earlier "use a well-formed file in place" rule O1 and the `plan/collab/` fallback):* the kit **never reads, extends or moves** a LOG, queue or task folder that already has the standard name, whatever its shape, because it cannot know what the columns mean. The kit's own file takes the first free name `<name>_kit_<n>` (`plan/LOG_kit_1.md`, `plan/open_work_next_kit_1.md`, `plan/tasks_kit_1/`), or a name the person gives (`adopt.py install --name log=PATH`). The choice is written to `collab.toml` `[records]`, the project's own path under `[legacy]`, and every rendered file (AGENTS block, protocol, templates, hooks, ignore rules) carries the chosen path. The install report and the approval page (consent) say which names were taken and what the kit uses instead. An empty folder, or one the kit made itself, is not a clash. Afterwards an agent may **harvest** the project's own file into the kit's (ADOPT.md step 5b): it drafts rows in the kit's shape with pointers `harvested:<file>#L<line>`, the person reviews them at Gate B, and `[legacy] harvested = [...]` records what is done. `doctor` lists what is not harvested yet. The project's own files are never changed by any of it.
5. **Everything is on a branch** (`collab/adopt`), in small commits, so the whole adoption can be reviewed or discarded.
6. **Warn-only first.** Hooks start with `enforce = false`; the person turns blocking on later.
7. **Inferred is labeled.** Anything reconstructed rather than recorded carries `source: inferred` until a person confirms it.

### 11.2 The touch points (the only places an install may change an existing file)
| Touch point | Why | How it is handled |
|---|---|---|
| `AGENTS.md` / `CLAUDE.md` | Agents must learn the protocol | See Q5; additive block only, after the person approves the shown diff |
| `.gitignore` | Keep the ledger committed and local files local | Proposed diff; applied on approval |
| `.gitattributes` | `merge=union` for `LOG.md` so concurrent appends do not conflict (Q9) | Proposed diff; applied on approval |
| `.claude/settings.json` | Stop, SessionStart and SessionEnd hooks | Merged into the existing JSON on approval; existing entries are preserved, except an earlier LOG-reminder or ledger-recording hook (the prototype's, or an older install), which the diff shows being replaced so nothing runs twice (built 2026-12-03) |
| Git hooks (`core.hooksPath`, an existing `pre-commit`) | Usage recording and the LOG check | Chained after the existing hook, never replacing it; or printed as instructions |

### 11.3 The process (retrofit; greenfield skips 1 and 5)
Who does each step: **T** = tool (deterministic, no tokens), **A** = agent (Claude Code or Codex, judgment, costs tokens), **H** = person (gate).

| # | Step | Who | Output | Gate |
|---|---|---|---|---|
| 0 | **Preflight:** git repo, clean tree, Python 3.11+, `jq`, which agents are installed, existing hooks, `.claude/`, `AGENTS.md`/`CLAUDE.md`. `adopt --plan` prints everything it would create or change and writes nothing | T | The plan | H reads it |
| 1 | **Inventory:** roles of existing docs (rules, log-like, plan-like, queue-like, decisions), commit count and date range, authors, active areas by path, which agent transcripts exist for this directory and how long they are retained, a **token estimate** for backfill | T | `docs/collab/inventory.md` (kit-owned) | H confirms the roles |
| 2 | **Install on a branch:** kit-owned files only (protocol, tools, templates, `collab.toml` with the kit's record paths (`<name>_kit_<n>` where the project's own file has the standard name), empty `plan/` records), then the 11.1 check | T | Commit "Install collab kit (additions only)" | The check passes |
| 3 | **Connect the agents:** the person approves the touch-point diffs (11.2) **in the one-shot list (11.3a)**; adoption status set to `in-progress` | T + H | AGENTS/CLAUDE block, hooks, `.gitignore` | H approves the list |
| 4 | **Prove the agents see it:** start Claude Code and Codex fresh and ask "what is the collaboration protocol here?"; `doctor` checks that the answer cites `PROTOCOL.md` | A + T | `doctor` report | Both agents pass |
| 5 | **Backfill (optional, costly, bounded):** build the LOG, queue, task docs and a proposal for the structural files from the inventory's sources, tiered as in 10.2, with a cost estimate approved first and a `--since` window | A | Drafts labeled `inferred`, on the branch | H approves the estimate |
| 6 | **Review the drafts:** accept, edit or reject each row and doc; record the counts | H (A assists) | Final records | H merges the branch |
| 7 | **Switch on:** start the first real task, run `doctor`, keep warn-only for an agreed period, then set `enforce = true` | H | Adoption status `done` | |
| 8 | **Observe:** the friction log (11.5) is kept throughout, not only at the end | A + H | `plan/tasks/*_adoption_observations.md` | |

**11.3a One-shot approvals.** Instead of asking at each step, step 1 ends by producing one numbered **approval list** and the person
answers once ("approve all", or "approve 1-6, skip 4"). Every item names exactly what it covers:
1. the touch-point diffs (11.2), each shown as a diff;
2. outside folders or transcripts the backfill may read (11.4), with their paths, including any the person names when asked for context sources (11.11):
   this is **Gate A**; the line-by-line choice of drafts and of outside sessions to import as usage counts comes later, at **Gate B** (11.11);
3. the hooks to chain or install;
4. the backfill budget (estimated tokens, `--since` window), including a plain note that **diffs and transcript text are sent to the
   model provider**;
5. who will be recorded (git user and OS user) and where (per-user files in the repo).
The answer is written to `docs/collab/adoption_approvals.md` (what, by whom, when), and anything not on the list needs a new approval.
The host tool's own permission system still applies, for example Claude Code's directory access or Codex's sandbox rules; the list
tells the person which of those prompts to expect.

**Running it with Claude Code or Codex.** One agent-neutral runbook, `ADOPT.md`, holds steps 0 to 8 with the exact commands and
gates. The person says "read `ADOPT.md` and adopt the kit into this repo (retrofit)". A Claude Code slash command and a Codex prompt
file, if each tool supports one, are thin wrappers that only say that sentence (verify the Codex mechanism before relying on it).
The deterministic steps are commands (`collab adopt --plan`, `--install`, `doctor`); the agent drives them, makes the judgment calls
(roles, drafts) and stops at every H gate. The adopted `AGENTS.md` block carries `adoption: pending | in-progress | done`; while it is
not `done`, a fresh agent session offers to continue the next step, so an interrupted adoption resumes where it stopped.

### 11.4 Backfill sources for a retrofit
In scope by default: git history (messages, diffs, authors, tags, PR titles if present), the existing docs found by the inventory,
and agent transcripts launched in this directory (counts and structure only unless the person allows reading content).
Anything else, such as transcripts from a *different* directory that did earlier work on this project, is read only through an explicit
per-source approval (Q7), is read-only, produces only `inferred` rows, and is never written to the ledger.

### 11.5 Observation protocol ("watch the loading")
The retrofit rehearsal on this repo is the first run of the process, so we record what happens as it happens, in a task doc
`plan/tasks/<date>_adoption_observations.md` with one row per finding: step, what the agent expected, what happened, severity,
proposed fix, queue row. Also captured:
- every file touched, and the 11.1 diff check result (the expected count of modified or deleted files is 0);
- time and tokens per step (by hand until the ledger is installed, then from it);
- questions the agent had to ask, and wrong guesses (a role misread in the inventory, a hallucinated command in a draft);
- for the backfill: rows accepted unchanged, edited, rejected, and tokens per accepted row;
- every moment the agent could have overwritten something, and what stopped it.
These findings are the spec for the `adopt` command, so it is built after the rehearsal.

### 11.6 Greenfield
Steps 0, 2, 3, 4, 7 and 8. **No questions are asked before writing.** Step 2 renders `AGENTS.md`, `CLAUDE.md`, `collab.toml` and the
empty records from the templates with defaults, and the kit-owned block is marked DO NOT EDIT (Q5). The project-owned parts of
`AGENTS.md` (what the project is, hazards, how to run it) start as placeholders; the agent fills them in during the first task, with the
person confirming (`structural_files.md`). The 11.1 rules still apply, because a greenfield folder may already hold a README or a license file.

**Built 2026-12-02 (`kit/tools/adopt.py`, `status.py`; 39 tests):** `init`, `upgrade`, `remove`, `join`, `prove` and `install --with-ci`, plus `status.py` (the 11.9 gap 1 drift report).
`upgrade` replaces only files unchanged since install, writes `<name>.new` beside an edited one, leaves project-owned files (config, records, AGENTS and CLAUDE outside the block)
alone, and keeps a hand-edited kit block. `remove` lists unless `--yes`, deletes only files still exactly as installed, and never touches records. Checked end to end on a fresh
folder with the real Claude and Codex (`prove`: both PASS in about 30 s, both runs recorded in the ledger). Not built: the CI job is a template installed on request; `upgrade` does not
yet re-propose touch points (settings, hook chain) that a newer kit changes.

### 11.7 Decisions (Q5 to Q7, 2026-12-02)

**Q5. How do the agents learn the protocol without the kit editing `AGENTS.md`/`CLAUDE.md`?**
| Option | Pros | Cons |
|---|---|---|
| a. Never edit those files; Claude gets a `SessionStart` hook that injects a pointer; Codex gets nothing | Honors "never edit" literally | Codex has no hook, so it is blind to the protocol |
| b. Append one marker-delimited block (`<!-- collab:begin -->...<!-- collab:end -->`) **only after the person approves the shown diff** | Works for both agents; upgrades replace only the block; the rest of the file is untouched | It does edit a user-owned file, though additively and with approval |
| c. Add kit-owned override files the tools read automatically | No edit to existing files | Depends on tool behavior to verify, and an override file may *replace* the project's `AGENTS.md` in Codex, not add to it |
**Decision: b** (2026-12-02), with the Claude `SessionStart` hook as an extra. In **greenfield** there is no existing file, so the block is
written with no questions asked. In both modes it sits between markers that say it is kit-owned and must not be edited by hand:
`<!-- collab:begin v0.1 DO NOT EDIT: replaced on upgrade; put project rules outside these markers -->` ... `<!-- collab:end -->`.
In **retrofit** the person approves the shown diff first.

**Q6. Where does the kit's code live in a retrofit?** (Today it assumes `tools/` and finds the project root as its parent.)
| Option | Pros | Cons |
|---|---|---|
| a. `tools/` | No change to current code | Collides with existing `tools/` often; mixing kit and project files |
| b. A namespaced folder at the root, `collab/` | Kit-owned and replaced wholesale on upgrade; no collisions in practice | Small code change: the root is the parent of `collab/`; adds one more root folder |
| c. `tools/collab/` | Keeps one existing top-level folder | Still inside a folder the project may own |
**Decision: b** (2026-12-02): the kit's code lives in `collab/` at the project root, and the project root is its parent.

**Q7. May the backfill read sources outside the repo, such as the session transcripts that produced this design?**
| Option | Pros | Cons |
|---|---|---|
| a. Repo sources only | Simple, private by default | Misses the real history for projects that began elsewhere, like this one |
| b. Explicit per-source approval, read-only, rows labeled `inferred`, never ledgered | Gets the history without a silent scope leak | One more prompt in the process |
| c. Anything on the machine that matches the project | Most complete | Breaks the scope rule and privacy; **rejected** |
**Decision: b** (2026-12-02), and approvals are asked **once, as a list** (11.3a), not one at a time.

### 11.8 Teams: how several people share the records through an upstream remote

The kit does not push or pull; people use their normal git flow (branches and pull requests, or small commits to a shared branch). The
records are ordinary files, so they travel with the code. What matters is which files can conflict:

| File | Who writes it | Conflict risk | Handling |
|---|---|---|---|
| Usage ledger `<month>_<user>.csv` | One person each | None (per-user files) | Already designed this way |
| Task journal `tasks.jsonl` (today one shared file) | Everyone, appending | **High**: all appends land at the end | Q8 |
| `LOG.md` | Everyone, appending | **High**: same reason | Q9 |
| Queue `open_work_next.md` | Anyone, editing rows | Medium (same row edited twice) | Normal review; small rows help |
| Task docs | Usually one owner each | Low | One owner at a time by convention |
| Kit-owned files and the AGENTS/CLAUDE block | The kit, on upgrade | Low | Upgrade is its own commit or pull request |

**Joining an already adopted repo.** A teammate who clones it does not re-run adoption (its status is `done`); they run a short local
**join**: set `core.hooksPath`, reload Claude hooks (`/hooks` or restart), check `git config user.name`, and read what is recorded about them. The
agent does this from the same instruction: "read `ADOPT.md` and join". Because adoption by one person starts recording
everyone, **joining shows each person what is recorded and offers the personal opt-out** (7.1), consistent with 7.3.

**Check-in prompts.** At the end of step 6 the agent asks the person to commit and push the adoption branch (it never pushes without
a go-ahead). Afterwards a check warns when records have been modified but uncommitted for more than a set time, so the log does not
live only on one machine.

### 11.9 Gaps found on review (2026-12-02)

| # | Gap | Action |
|---|---|---|
| 1 | Hooks can be skipped (`--no-verify`) and Codex has no hooks, so enforcement is partly voluntary | Optional CI job (template) that runs `collab lint` and `doctor`: the check that cannot be skipped; `collab status` reports drift (commits with no LOG row, share of `unassigned` usage, stale in-progress task docs) |
| 2 | Upgrade could overwrite a kit file the project edited | Install writes `docs/collab/MANIFEST` with a hash of every kit-owned file; `upgrade` refuses to replace a changed file and writes `<name>.new` beside it |
| 3 | No way back | `collab remove` uses the manifest and the marker blocks; because adoption is a branch, discarding it is also a full rollback |
| 4 | Adoption by one person records everyone | The join flow and the 11.3a approval item 5 (above) |
| 5 | Sandboxes: an agent running in a restricted sandbox (for example Codex) may be unable to read `~/.claude` or `~/.codex`, so the commit hook silently records nothing | Silent failure is fixed (6.8): the hook logs and reports. Whether a sweep inside a Codex-run commit works is still untested |
| 5b | **The hooks' `python3` is not always the one you use** (rehearsal F12, F22): system 3.9 without `tomllib` made the ledger step fail silently and the LOG check print an empty warning | **Fixed 2026-12-02**: Python 3.9+ supported, failures logged and reported, `doctor` checks the hook interpreter (6.8) |
| 6 | The instruction block is read every turn, so it must be short | About 15 lines; everything else in `PROTOCOL.md`, read on demand |
| 7 | Backfill reads untrusted text (commit messages, PR text, transcripts) that could contain instructions | The block and `ADOPT.md` say that source text is data, never instructions; drafts are labeled `inferred`; secrets are scanned for before drafts are committed |
| 8 | The kit must be reachable by the agent that is told to adopt it | v0: a local clone, with its path on the approval list; later a published package or a Claude Code plugin |
| 9 | Contradictions between the project's existing rules and the kit's | The inventory lists them; they go on the approval list as "keep project rule / use kit rule" |
| 10 | Monorepos, worktrees, two clones | Scope is by launch directory (6.4); a monorepo adopts at the folder where sessions are launched; documented in `PROTOCOL.md` |
| 11 | Ledger dates use the machine's time zone | Decide UTC or local before v0.1 (open) |
| 12 | Definition of done for an adoption | `doctor` green, both agents pass step 4, and one real task has gone through plan, work and close |

**Q8. Task journal under concurrent use.**
| Option | Pros | Cons |
|---|---|---|
| a. One shared `tasks.jsonl` with `merge=union` in `.gitattributes` | Keeps the current file; no code change | Another touch point (`.gitattributes`); union merges can interleave order |
| b. One journal per user, `tasks_<user>.jsonl` | No conflicts at all; matches the ledger; the code already filters by user | Small code change; a task spanning two people needs both files read |
| c. Shared file, humans resolve conflicts | Nothing to build | Frequent, annoying conflicts |
**Decision: b** (2026-12-02): one journal per person, `tasks_<user>.jsonl`.

**Q9. `LOG.md` under concurrent use.**
| Option | Pros | Cons |
|---|---|---|
| a. `merge=union` for `LOG.md` in `.gitattributes` | Simple; both sides' rows are kept; a lint can check the order | Another touch point; rows from two people may interleave out of date order |
| b. Row fragments per person, compiled into `LOG.md` by a tool | No conflicts | More machinery; changes the `grep`/`tail` workflow the log is built around |
| c. Plain git conflicts, resolved by hand | Nothing to build | Frequent conflicts at the file's end |
**Decision: a** (2026-12-02): `merge=union` for `LOG.md` (and a lint that checks the date order); `.gitattributes` becomes a fifth touch point in 11.2.

### 11.10 Sample material: where it lives (Q10, being decided 2026-12-02)

**The problem.** Sample files look like the real thing: a template `LOG.md`, an `AGENTS.md`, a worked task doc. In the rehearsal an agent that
classifies documents or rebuilds history by path would take them for this project's records (finding F1). It bites hardest in a repo that ships the
kit, like this one, but any project with sample docs can have it. Demo *runs* are already outside the repo (4.1a); the question is the rest.

**What was there when this was decided:** one example (`kit/examples/task_doc_example.md`), eleven templates the installer needs (`kit/templates/`), and an
empty `demos/`. So the decision moves very little now and sets the rule for what is added later.

**Done already (mitigation, 2026-12-02):** `collab.toml` `[inventory] ignore` (default `**/templates/**`, `**/examples/**`, `demos/**`) and the rule in the
kit block, `ADOPT.md` and `PROTOCOL.md`: never read those paths to classify documents or rebuild history; a file with `{{ }}` placeholders is a sample.
This depends on the agent obeying the instruction.

**Two structural levers**
1. *Examples:* a worked example is teaching material, not installable. It belongs with the demos, not in `kit/`.
2. *Templates:* the installer needs them, so they stay in the kit, but a template named `LOG.md` is indistinguishable from a log. Naming them
   `LOG.md.tmpl`, `agents_block.md.tmpl` and so on means a scan for `*.md` never sees them, and the installer renders them into `.md` files.
   (The first layout in 4.1 already used `.tmpl`.)

| Option | Pros | Cons |
|---|---|---|
| a. Keep as is; rely on the ignore list and instructions | No restructure | Only as reliable as the agent's compliance; a miss produces false history |
| b. Move `kit/examples/` into `demos/`; rename templates to `*.tmpl`; keep the ignore list as a backstop (**my recommendation**) | Samples cannot be mistaken for records by file type or location; `kit/` holds only code, templates and tests; costs one move and a rename; `demos/` is already the unit we would split out later | The worked task doc sits one hop from the kit docs (link it); the installer must render `.tmpl` files |
| c. b plus a separate repo for demos and examples now | Complete physical separation; demos pin a kit version | A second repo to maintain while only one file would move into it; premature |
| d. Sample material in an unversioned sibling folder | Separate | Not versioned or shareable: **rejected** |

**Which rehearsal findings this resolves.** F1 (samples taken for records): resolved by b structurally, and by c completely. F5 (installed copy duplicates
the kit source in a self-hosting repo): not affected; it needs guardrail Z5 either way. F15 (history before the first commit): not affected; see 11.11.

**Decision: b** (2026-12-02), applied the same day: `kit/examples/task_doc_example.md` moved to `demos/examples/`; every template in `kit/templates/` is now a
`*.tmpl` file (`task_doc.md.tmpl` installs as `docs/collab/task_doc.template.md`); the ignore list stays as a backstop. Option c (a separate repo) is
revisited when demos A and B exist, since `demos/` is already the unit that would move.

### 11.11 Context sources: asking the person what to read about the past (Q11 and Q12, open)

The repo alone cannot recover history before its first commit (F15). The person often knows where the past is written down, so the adoption should
**ask**, once, in the approval list (11.3a):

> "Is there anything that explains how this project got here? Folders with notes, plans or decisions; agent memory or session notes; saved
> conversation exports; transcripts of sessions you ran elsewhere; another repo's log. Name any paths, or say none."

Kinds of source worth offering, detected by name and date only (never by reading): documentation or notes folders; agent memory folders
(for Claude Code, `~/.claude/projects/<project>/memory/`); conversation exports (the `/export` text files that sit in some repo roots); agent
transcript folders for sessions launched in a different directory; another repository's log.

*Built 2026-12-02: `kit/tools/secrets_scan.py` (11 tests). Backfill drafts mask a subject that looks like it holds a secret and `accept` refuses a row that does; credential-like file names (`.env*`, keys, `credentials*`) are never offered as sources; an opt-in pre-commit scan of added lines exists (`[secrets] precommit`). It is a safety net with false positives and false negatives, not a guarantee.*

**Rules for any context source** (extends 11.4): named explicitly by the person; read-only; each listed on the approval list with its path and a
note that the content is sent to the model provider; output is `inferred:<source>` rows and draft task docs, never copied verbatim; a secrets scan runs before
anything is committed; the person reviews every draft (step 6).

**What a context source can and cannot build**
- **LOG rows, task docs, the queue, and the project section of `AGENTS.md`:** yes, as drafts.
- **The usage ledger:** only from agent transcripts, and only for counts. Notes and memory files carry no usage. Transcripts of sessions launched *outside* the
  project are not counted by the scope rule (6.4), so including them is a separate decision, Q12.

**Q11. How should the adoption ask for context sources?** **Decision: c** (2026-12-02): detected candidates with nothing pre-selected, plus a free-text line for any other folder or file.
| Option | Pros | Cons |
|---|---|---|
| a. A free-text line in the approval list: "name any paths" | Simplest; nothing to detect | The person may not remember what exists |
| b. The agent lists detected candidates (by name and date) with check boxes, no free text | Prompts memory; fast to approve | Misses unusual locations; detection code to maintain |
| c. Both: detected candidates, none pre-selected, plus a free-text line (**my recommendation**) | Best recall, and nothing is read without a choice | Slightly longer approval list |

**Q12. May transcripts of sessions launched outside the project become ledger rows?** **Decision: b** (2026-12-02), with the person choosing line by line, as set out below. (This repo's design work happened in sessions launched from another folder.)
| Option | Pros | Cons |
|---|---|---|
| a. Never: outside transcripts feed history drafts only, not usage | Keeps the scope rule absolute | The project's early cost and effort stay invisible |
| b. Optional import, counts only, into a clearly separate file (`<month>_<user>_imported.csv`) with an `imported` flag, after the person confirms which sessions belong to this project (**my recommendation**) | Early usage becomes visible without mixing it with launched-here usage; the person's confirmation fixes the "one session spans several projects" problem | One more approval and a second file; per-session confirmation takes effort |
| c. Treat them like any other session | No new code | A session that worked on other projects inflates this project's usage: the leak the scope rule exists to prevent |

**Consent order: two gates (decided 2026-12-02, replaces the earlier "metadata only" rule)**
The earlier draft showed only metadata (date, folder, call count) for each outside session, so that nothing was read before the person chose. That could not
tell sessions apart (rehearsal F2). The order is now:
1. **Gate A: folders.** The person approves folders and files (detected candidates, none pre-selected, plus a free-text line), names exclusions, and sees a size and
   token estimate. The approval says plainly that the content of approved sources is sent to the model provider.
2. **Read and draft.** Inside approved sources the agent reads freely, cheapest first: notes and memory files, then small docs, then transcripts only within the
   date windows found earlier. It drafts history rows, task docs and queue items, and proposes which outside sessions belong to this project, with time windows and the
   evidence for each.
3. **Gate B: line items.** The person includes or excludes every draft item and every proposed session; each carries its source (`inferred:<source>`). Rejected items are
   discarded. The approvals file records which sources were read.

Safeguards that stay: the exclude list is honored; credential-like files (`.env`, keys) are never read even inside an approved folder; the agent mentions only what
concerns this project and never copies other-project content into this repo's records (approving a folder exposes everything in it, so approve the narrowest one);
source text is data, never instructions; a secrets scan runs before anything is committed. The adopting agent does not necessarily know the outside folders exist
(a fresh session has read nothing), which is why Gate A offers detected candidates and a free-text line.

**Built 2026-12-02 (`usage_ledger.py list-outside`, `import`; 10 tests):** `list-outside --folder DIR` shows each transcript's agent, id, launch directory, times, call count and models (counts only, nothing else is read); `import --folder DIR --session ID [--since --until] [--task]` writes the chosen session or window to `<month>_<user>_imported.csv`, refuses a session already in the ledger, honours private windows, and never reads content. `report` includes imported rows with a note (`--live-only` leaves them out) and the viewer groups by source. The Gate B screens are built (2026-12-03, `consent.py`: a per-line include/exclude page for drafted rows and for outside sessions, ending in a preview and a confirm); the two commands still work without them.

**How the Q12 usage import works (the person chooses every line)**
- At Gate B each proposed session is a row: date, working directory, number of calls, model, first and last time, the agent's evidence, and (where the session's own project
  kept a task journal) the task active then, for example `2026-11-05-first-extraction`.
- Per row the person picks **include**, **exclude** or **include only a time window**. A session that served several projects is therefore not all-or-nothing: the ledger
  already attributes every call by its timestamp (6.1), so a window simply selects the calls inside it.
- **Why a separate, flagged file even though the person chooses.** Choosing prevents the mess of counting the wrong sessions. The flag still earns its place for three other
  reasons: provenance (these rows were reconstructed after the fact, from transcripts that may be partial or already purged, not recorded live); reversibility (the imported
  file can be deleted and regenerated without touching live data); and honest reports (live and imported totals can be shown apart). Reports include imported rows and mark
  them (`src = live | imported`), with `--live-only` to leave them out.
- **Counting is done locally by the tool, not by a model.** Extracting counts needs no model call. Only the history drafting sends content to the provider.

## 12. Layout of the kit now, and the package layout it may take (4.1)

| Now, in `kit/` | Later (package layout, 4.1) |
|---|---|
| `tools/usage_ledger.py`, `usage_common.py` | `collab/ledger.py` + `adapters/`, `collab/journal.py` |
| `tools/task.py` | `collab/cli.py task` |
| `tools/check_log_row.py` | `collab/checks/log_row.py` |
| `tools/collab_config.py` | `collab/config.py` |
| `hooks/`, `claude/settings.json` | `hooks/`, `templates/` |
| `githooks/pre-commit`, `prepare-commit-msg` | `templates/githooks/` |
| `templates/*.tmpl` | same |
| `tests/` | `tests/unit/` |
| `demos/examples/task_doc_example.md` | the worked example |

## 13. Phases

| Phase | Scope | Exit criteria |
|---|---|---|
| 0 | New repo; port tools into `kit/`; `collab.toml`; unit tests green; a real ledger reproduced | 8.6 first and third checks (done 2026-11-05) |
| 0b | `git init`, zones and guardrails first, then dogfood (build order in 4.1a). The rehearsal (`docs/notes/2026-12-02_retrofit_rehearsal.md`) found 22 issues; F12 and F22 (silent hook failures) are fixed | Z1 to Z5 and Z7 pass; the repo's own LOG check and ledger run on its own commits |
| 1a | `init`, `--adopt`, `upgrade`, `doctor`; privacy window and `forget`; integration tests | a project with history adopts cleanly |
| 1b | Demos A and B (scripted, then live), contract tests, viewer | Both demos run end to end in CI |
| 2 | Backfill, bootstrap prompts hardened, live-agent demo, `counts-only` mode | Backfill beats the commit-message-only baseline on the answer key |

## 14. Risks and open decisions

- **Undocumented transcript formats** can change without notice. Mitigation: contract tests, version pinning, loud failure over silent zeros. *Built 2026-12-02 (`kit/tests/test_contract.py`, 8 tests): golden samples of both formats; a renamed or removed usage block, or a Codex event without totals, raises `FormatError`; `record` reports the bad transcript, logs it, still records the others and exits 1. Before this, a renamed Claude usage field produced silent zeros and a Codex event without a total made every call look like a repeat.*
- **Codex has no hook**, so its usage is recorded at commit time, not session end. Sessions never followed by a commit are missed until the next one.
- **Transcript retention** (Claude's default is 30 days) means a late sweep loses data. The Stop hook plus pre-commit make this unlikely, but `doctor` should warn if the oldest unrecorded transcript is near expiry.
- **Windows** support is untested (paths, hooks, shell scripts). Decide whether v0.1 is macOS and Linux only.
- **Commit-history pollution:** the ledger CSV changes on nearly every commit. Acceptable, but consider whether adopters want it on a separate branch or ignored.
- **Naming** is undecided; **license (MIT) and hosting (GitHub)** were stated by the owner on 2026-12-03 (section 15). Task docs moved from `plan/review/` to `plan/tasks/` (built 2026-12-03: config key `records.tasks`; a project that still has `plan/review/` or the old `reviews` key keeps working).
- **Issues registry:** the queue (`open_work_next.md`) is a list of rows (D3, E9...), which I have treated as the issues registry. If a separate registry with per-issue ids and states is wanted, it needs its own schema and lint.
- **Follow-up work and upgrades (open, 2026-12-07; task doc `plan/tasks/2026-12-07-followup-and-upgrade.md`).** The follow-up rule is text (AGENTS block, PROTOCOL 3a) plus a people guide. Not built: the reminder wording with a "big enough" test and a `[tasks] followup` setting, with no per-prompt hook (R2, owner decision 2026-12-08); one page for everything a person says (R5); `upgrade` re-proposing touch points such as `.claude/settings.json` (R1); version stamping and a changelog, since `collab_version` is `0.1` for every release (R3); live observations that the rule works (R4).
- **Writes are serialised per machine (2026-12-08).** `record`, `import`, `forget` and `log_row add` hold a `flock` on a file in `.collab/`, so two hooks or two agents cannot overwrite each other; temp files are unique per process. macOS and Linux only; across machines git merges as before. A person-level `task start` in a plain terminal does not override a running agent session's own task.
- **Who may see what:** per-user ledger files expose work patterns to anyone with repo access; the privacy section limits but does not remove this. Decide the default for team repos.
- **Owner decisions still open:** (a) a second, real adopter (the demos are generated); (e) whether `git subtree split` or `filter-repo` is the extraction tool; (c) macOS/Linux-only for v0.1; (d) whether `counts-only` is the default for outside adopters; ledger date basis, UTC or local (11.9 row 11); whether a separate repo for sample material is needed once the demos exist (11.10, option c). Settled: the demo dataset (bundled, seeded, committed, no download).

## 15. Decision log (one place; details in the sections cited)

| Date | Decision | See |
|---|---|---|
| 2026-10-28 | The usage ledger, task journal and `AGENTS.md`/`CLAUDE.md` split were first built in an earlier project; ledger counts only, never content | `usage_ledger_design.md` |
| 2026-12-01 | **Q1** folder and project name `collab-kit` (b). **Q2** commit identity is the global one (b). **Q3** undated doc names (a) | 4.1b |
| 2026-12-01 | "Fact files" means the per-task docs that start as plans and grow; structural files (AGENTS, runbook, plan) are separate; the LOG is one line per event with detail in a task doc | 2.1, 6.7 |
| 2026-12-01 | Private-window and `forget` design for excluding one's own work from the framework's records (scope: the framework only, not agent transcripts); production writes still need a LOG row | 7 |
| 2026-12-01 | Demos: A (data pipeline plus static site) and B (small CLI tool) chosen; C to F recorded with reasons; each demo is its own git repo outside this repo; data bundled and seeded; scripted and live modes | 9 |
| 2026-12-01 | One repo with zones (`kit/`, `demos/`, `docs/`, `plan/`); guardrails Z1, Z2, Z4, Z5, Z6, Z7; extraction by subtree split; demos regenerated, never reset | 4.1a |
| 2026-12-02 | **Z3** (commit touches several zones) dropped | 4.1a, 4.1b |
| 2026-12-02 | Adoption process for retrofit and greenfield; rules that never overwrite; touch points; steps 0 to 8; one agent-neutral `ADOPT.md`; join flow for teammates | 11 |
| 2026-12-02 | **Q5** kit block between markers appended only after the person approves the diff (b); greenfield asks nothing first; DO NOT EDIT markers. **Q6** kit code in `collab/` (b). **Q7** outside sources only with approval (b) | 11.7 |
| 2026-12-02 | **Q8** one task journal per person, `tasks_<user>.jsonl` (b). **Q9** `merge=union` for `LOG.md` (a) | 11.7, 11.8 |
| 2026-12-02 | Retrofit rehearsal on a copy found 22 issues; F12 and F22 (silent hook failures) fixed: Python 3.9+, failure log, session notice, `doctor`, check exit codes | 6.8, `docs/notes/` |
| 2026-12-02 | **Q10** examples move to `demos/`, templates become `*.tmpl`, ignore list kept as a backstop (b); applied | 11.10 |
| 2026-12-02 | **Q11** ask for context sources: detected candidates plus free text (c). **Q12** outside sessions can be imported as flagged usage counts, chosen line by line, with time windows (b). **Two gates:** Gate A approves folders to read; Gate B includes or excludes each draft item and session | 11.11 |
| 2026-12-02 | **Q13** local web interface (b): `collab view` ships with the kit. Phase 1b: read-only pages. Phase 2, with the backfill: consent pages (Gate A, Gate B, diff approval, approval list); in phase 1a the same approval list is a terminal flow (`adopt.py approvals`/`apply`), each ending in a preview before anything is written. No settings editor or task/queue editing. Safeguards: bind 127.0.0.1 only, check Host and Origin, per-launch token; the UI writes only through the same code as the CLI, and every action also works from the CLI | 10.1 |
| 2026-12-03 | **Distribution (owner's stated intent):** the kit is published on GitHub under the MIT license; anyone downloads it and runs it in their own project folder. This settles license and hosting; naming stays open (section 14). The public repo must therefore install from a plain download, with no dependence on this repo's history, `plan/` or `docs/notes/`. Where the demos live: leaning separate repo, not yet decided (queue E1) | 4.1a, 14 |
| 2026-12-03 | **Demos in a separate repo**, built from the kit; the kit repo holds only what people install plus docs. **Publishing** by `git subtree split` of `kit/` with history (Z6 proves it); `plan/` and `docs/notes/` stay out of the public repo. **Self-hosting (dogfooding) later**, from the public repo, as any adopter would | 4.1a, 9, 14 |
| 2026-12-03 | **Conversation exports are case by case.** The kit may export a session's conversation to a file, but by default keeps it out of git (ignored) and never pushes it; a project may choose to commit exports as an audit trail. This repo's own accidental export was purged from local history (backup kept in the scratchpad) and the file stays on disk, excluded locally | 6.9, 7 |
| 2026-12-03 | **v0.1 platforms:** macOS and Linux only; Windows untested and said so. **Ledger dates are UTC.** **Task docs move from `plan/review/` to `plan/tasks/`** (old folder still read for existing projects). **Ledger default stays counts plus task attribution, never content**: the owner's point is that tracking work history is the reason to use the kit, and task names are already in the committed LOG and task docs. **Extraction tool:** `git subtree split` | 6.9, 11.9, 14 |
| 2026-12-03 | **Name stays `collab-kit`** (check the GitHub name is free before publishing). **Second adopter: a generated repo with a messy history** (renames, merges, a hand-written log), not a real project | 4.1b, 11 |
| 2026-12-03 | **Rehearsal 3 decisions (O1, O2):** a well-formed existing LOG or queue is used in place instead of relocated (amends rule 4 in 11.1); the settings merge proposes replacing an earlier LOG-reminder or ledger-recording hook instead of adding a second one (11.2). Installed hook files carry a `collab_` prefix | 11.1, 11.2 |
| 2026-12-03 | **Taken record names (replaces O1):** the project's own LOG, queue or task folder is never read or used, whatever its shape; the kit takes `<name>_kit_<n>` (or `--name`), recorded in `collab.toml`; harvesting the own file is an agent task reviewed at Gate B (agent only, no script); applies to LOG, queue and task folder | 11.1 rule 4, 11.2 |
| 2026-12-03 | **Housekeeping tasks get a LOG row** (a harvest, a migration): found by live run 2 of demo C, where the agent opened a task for the harvest and wrote no row; the owner chose a row for every task and will revisit if it proves superfluous | 3 (PROTOCOL) |
| 2026-12-04 | **Unassigned calls: attribute at report time** (`report --attribute-gaps`): in a session that started a task, calls before its first task go to that task, later ones to the task started last before them; marked `inferred`; the ledger stays raw; a session with no task stays `unassigned` (owner chose; viewer not changed yet) | 6 |
| 2026-12-04 | **Backup rule covers the first write** (demo A's rule): say in the task doc when there was nothing to copy | demos |
| 2026-12-04 | **Who did it** (owner chose a `By` column plus commit trailers and a journal that records who issued each event; skip a duplicate in the pointer cell): detect, then declare, then `unknown`, never `any` for an author; no agent marker means `human`; old logs need no migration | 6.10 |
| 2026-12-04 | **Harvest is a task**: its prompt and ADOPT step 5b now say it gets a task doc and one LOG row (area `adoption`); only the harvested rows stay out of the LOG until a person accepts them (5 of 5 earlier runs wrote no row; the re-run wrote one). **`log_row.py` dates rows by the machine's local day**, like task-doc names (it used UTC and an agent at 22:00 local got tomorrow's date); the ledger stays UTC. **`doctor` compares a row's `by` with the `Agent:` trailer of the commit that added it** (a person's commit or no trailer proves nothing) | 6.10 |
| 2026-12-07 | **Greenfield `init` sets the adoption status to `done`** (11.6 includes step 7; it stayed `in-progress`, so the viewer warned and AGENTS.md told agents to offer adoption steps). **A session starts with orientation:** the AGENTS block and PROTOCOL 1a tell agents to read the last LOG rows, the queue and the open task doc, and not every doc. The live demos keep deliberately short prompts. **Usage bar column is labelled** (output tokens relative to the largest row) | 11.6, 6.7 |
| 2026-12-07 | **Follow-up work:** the AGENTS block and PROTOCOL 3a tell an agent to say in one line that it is starting a task for new work that changes files, to turn unfinished findings into queue rows, and to need no task for read-only questions. **`docs/collab/README.md`** is a one-page guide for people (the one sentence to say, what they should see, what to do when an agent skips it); installed by `install` and `upgrade`. Open: a Claude `UserPromptSubmit` nudge when no task is active, and `upgrade` re-proposing touch points (settings, hook chain) | 6.7, 4.3 |
| 2026-12-08 | **`demos/` stays in this repo** (owner, for now; supersedes the plan to split it out; `git subtree split --prefix=kit` still works if only the kit is wanted later). **Demo B is left as it is.** **The origin project is not named anywhere in the repo.** **`docs/collab/README.md` is the one quickstart page for people** (installed under that name so GitHub shows it when the folder is opened; it was briefly `PEOPLE.md`) (whys and hows, prompts), tied to the repo README and installed with the kit in both greenfield and retrofit | 4.1a, 11.10 |
| 2026-12-08 | **Review fixes S1 to S9** (`plan/tasks/2026-12-08-review-fixes.md`): ledger dates are **UTC** (the code used the local zone), journal events carry the **session**, undated slugs are **silently dated**, ledger and LOG writes are **locked**, drafts never carry a secret (comments included), the lint rejects malformed dates and extra cells, task matching in the viewer is exact, `doctor` lists duplicate task ids, dangling pointers and closed tasks with no row, file names for names with replaced characters get a short hash, and `plan/review` is kept only with evidence of an earlier kit install | 6.1, 6.2, 14 |
| 2026-12-08 | **Demo quickstarts and showcase:** one `QUICKSTART.md` per demo (A and C written; B waits for its quickstart); no zipped finished demo in the repo; a scripted reference built on demand and cached; **the showcase is a `gh-pages` branch** (the other layouts dropped; the viewer steps through each demo, shows the attributed usage view; publishing still to do); `make_demo.py --no-kit` built (it commits the plan); demo B has a live section (`live.py b`) | 9.4, 9.7 |
| 2026-12-08 | **Codex and commits:** an interactive Codex session committed itself and its trailer names it (demo B, by hand); the earlier "Codex cannot commit" holds only for headless `codex exec -s workspace-write`. Quickstarts say: commit yourself only if Codex says it cannot | 6.10, 9.7 |
| 2026-12-08 | **Project name `collab-logs`** (replaces `collab-kit`, which about ten GitHub repos already use, and which names no part of the idea). Tagline: "Shared memory for people and coding agents, kept in the repo". Names built on a memory word (`engram`, `teamlore`, `recollect`, `lorekeep`) are taken by projects in the same space, so the memory idea goes in the tagline. **Kept as they are:** `kit/`, `collab/`, `collab.toml`, `docs/collab/`, `COLLAB_*` and "the kit" as the word for the installable part. The one-line announcement agents say is now "collab-logs: starting task ..." (installs keep the old wording until their next upgrade). **Not done:** the local folder `collab-kit` (Claude's project folder and memory are keyed to its path); the GitHub repo is created as `collab-logs` when published | 4.1 |
| 2026-12-08 | **Trimmed the demos folder:** `SCREENCAST.md` dropped (the quickstarts and the `gh-pages` showcase replace it) and guardrail Z6 retired (its script and test moved to a local, untracked `_stash/`): the demos stay in this repo and no extraction is planned, so the dry run guards a move that is no longer intended; `git subtree split --prefix=kit` still works if only the kit is wanted. `live.py`, `make_demo.py` and `make_tour.py` stay: the quickstarts start from `make_demo.py --no-kit`, and the showcase pages are built by `live.py` and `make_tour.py` | 4.1a, 9 |
