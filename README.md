# collab-logs

**Shared memory for people and coding agents, kept in the repo.**

collab-logs lets several people and several coding agents (Claude Code, Codex) work in one Git repository with a shared record of what was planned, what was done and why, and what is still open. The record is plain files that travel with the code: a one-line LOG, one task document per task (plan, what was tried, decisions and dead ends, result), a work queue, and a usage ledger of model calls and tokens (counts only). Instructions, small Python programs and hooks keep the routine in place and check for omissions. The project is early; see [Status](#status).

- **See it first:** a click-through showcase of finished demo projects, with the viewer after each step: <https://royanin.github.io/collab-logs/>.
- How it fits together: <https://royanin.github.io/collab-logs/architecture.html> (the source is [`docs/architecture.html`](docs/architecture.html); GitHub shows it as code, so open it in a browser or use the link).
- The full design and its decision log: [`docs/DESIGN.md`](docs/DESIGN.md).

## Install

Requirements: macOS or Linux, Python 3.9 or newer (standard library only), git, and `jq` (used by the Claude Stop hook). Clone this repository and note where it is:

```
git clone <this repository> ~/collab-logs
export COLLAB_KIT=~/collab-logs
```

The installer is run from this folder, against your project. It never overwrites a file.

### A new project

In a git repository of yours:

```
cd ~/your-project
python3 $COLLAB_KIT/kit/tools/adopt.py init --target . --project your-project
git add -A && git commit -m "Install collab-logs"
python3 collab/doctor.py
```

`init` adds the protocol, the tools, the hooks and an empty `plan/` (LOG, queue, task folder), and sets `core.hooksPath`. Then start `claude` or `codex` in the project. A worked example with prompts is [`demos/a/QUICKSTART.md`](demos/a/QUICKSTART.md).

### A project that already exists

Use a branch, and approve each change to a file you own:

```
cd ~/your-project
git switch -c collab/adopt
python3 $COLLAB_KIT/kit/tools/adopt.py install --target . --project your-project   # new files only
git add -A && git commit -m "Install the kit (files only)"
python3 $COLLAB_KIT/kit/tools/adopt.py approvals --target .                        # the list of changes to your own files
python3 $COLLAB_KIT/kit/tools/consent.py --root . --open                           # review each as a diff, then confirm
python3 collab/doctor.py
```

If the project already keeps a LOG, queue or task folder under the standard name, the kit leaves it alone and uses its own (`LOG_kit_1.md`). An agent can then draft your old LOG into the kit's shape for you to review, and Git history can fill the gaps. This is the step where content you approve is sent to your model provider. A worked example, including those steps, is [`demos/c/QUICKSTART.md`](demos/c/QUICKSTART.md).

### Upgrading

On a branch, from this folder: `python3 $COLLAB_KIT/kit/tools/adopt.py upgrade --target ~/your-project --dry-run`, then again without `--dry-run`. Kit files you have not edited are replaced; edited ones get the new version beside them as `<name>.new`. Your records, config and code are never rewritten. More in [`kit/README.md`](kit/README.md).

### Using it

Say what you want done in the agent's own words; the instructions the kit adds tell it to read the recent LOG and the queue, start a task, write the plan first, and add a LOG row when it finishes. The installed one-page guide for people is `docs/collab/README.md` in your project (its source is [`kit/templates/README.md.tmpl`](kit/templates/README.md.tmpl)). `python3 collab/view.py --open` shows the records in a browser.

## Try a demo

Each quickstart builds a small project in a folder of yours, installs the kit, and gives the prompts to type, with what you should typically see.

| Demo | Shows | Finished run (viewer after each step) | Quickstart |
|---|---|---|---|
| A, `bike_share` | A new data pipeline, with two traps in the plan | [royanin.github.io/collab-logs/a/](https://royanin.github.io/collab-logs/a/) | [`demos/a/QUICKSTART.md`](demos/a/QUICKSTART.md) |
| C, `tidy_shop` | Adding the kit to a project with 21 commits and its own LOG | [royanin.github.io/collab-logs/c/](https://royanin.github.io/collab-logs/c/) | [`demos/c/QUICKSTART.md`](demos/c/QUICKSTART.md) |
| B, `csvpeek` | A small command-line tool, built by Codex and then Claude | [royanin.github.io/collab-logs/b/](https://royanin.github.io/collab-logs/b/) | none yet; see [`demos/README.md`](demos/README.md) |

## Repository layout

| Folder | What it is |
|---|---|
| [`kit/`](kit/) | What you install: tools, hooks, templates, the protocol, and the kit's tests. It never refers to `demos/` or `plan/` |
| [`demos/`](demos/) | The demo projects as recipes, the generator, the live runner and the page builder. Generated demos live outside this repository |
| [`docs/`](docs/) | The architecture page, the design and its decision log, and dated notes on what happened when the design was tried |
| [`plan/`](plan/) | This repository's own LOG, queue and task documents, kept by hand following the kit's protocol (the repository has not installed its own hooks or usage ledger) |

## Status

Early. The kit has been tried on three generated demo projects, which Claude and Codex have worked (Claude Haiku and Sonnet, and Codex), and not yet on a real team's project. The design is in [`docs/DESIGN.md`](docs/DESIGN.md); what is still open is in [`plan/open_work_next.md`](plan/open_work_next.md).

**What exists and has been tested** (Python 3.9 and 3.12; macOS; Linux is expected to work and has not been run):

- **Records and usage:** per-person task journals and ledger files; adapters for Claude Code and Codex transcripts with contract tests (a changed transcript format fails loudly in the tests); private windows and `forget`; import of sessions launched outside the project; calls outside a task shown under their session's task, marked `inferred`.
- **Checks:** `lint_log.py`, `doctor.py`, `status.py` (with `--strict` for CI), `secrets_scan.py`, and the Claude and git hooks. They warn by default and block only if `log.enforce` is on.
- **Adoption:** `adopt.py` with `plan`, `inventory`, `install`, `approvals`, `apply`, `check`, `init`, `upgrade`, `remove`, `join` and `prove`; consent pages (`consent.py`) for the approval list, Gate A and Gate B; `backfill.py` for drafting LOG rows from history.
- **Viewer:** `view.py`, read-only pages on 127.0.0.1 for the LOG, queue, tasks, usage and docs, with a static export.
- **Demos:** three recipes, scripted and live modes, quickstarts for A and C, and a page builder for click-through showcases.

**Not built yet:** episode prompt files for the demos; `upgrade` proposing changes to the project's hook settings (queue row R1) and version stamping (R3); a check that detects a renamed Codex transcript event (S7); backfill with a model beyond the deterministic draft; a test for the Codex path of `forget`; `counts-only` mode; Windows support. The known limits are listed in [`kit/README.md`](kit/README.md).

**Developing:** run the kit's tests with `cd kit && python3 -m unittest discover -s tests` and the demos' tests with `python3 -m unittest discover -s demos/tests`; `python3` can resolve to different versions in different shells, so run both a 3.9 and a 3.12 interpreter. The decision log is section 15 of `docs/DESIGN.md`. Dated notes on what happened when the design was tried are in `docs/notes/`.
