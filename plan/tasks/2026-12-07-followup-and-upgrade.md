---
task: 2026-12-07-followup-and-upgrade
status: planned
owner: Anindya Roy
queue: R1 R2 R3 R4 R5
opened: 2026-12-07
---
# Follow-up work, one place for what people say, and upgrades that can change hook settings

## Goal and success criteria
*(written 2026-12-07, revised 2026-12-08 after the owner's feedback; nothing here is built except what "Already done" lists)*
1. An agent that is asked for follow-up work in a running session, and the work is big enough, suggests (or starts) a task, says so, and leaves unfinished findings as queue rows, without the person having to remember to ask. The reminder lives in the instruction files the agents read, not in a line added to every prompt.
2. Everything a person should say or do with the agents is on **one page**, not spread over several files.
3. A project that already has the kit can take a newer kit version without hand-editing settings, and can see what changed.

Success: a live run in which a big follow-up prompt ("also add a chart") makes the agent suggest or start a task, and produces a task doc, a LOG row and a queue row, with no prompt that names the kit, while a small tweak does not; the people page is the only place prompts are written down; and an upgrade of an older install proposes any new settings for the person to approve.

## Already done (2026-12-07, commits f1f63b3 and 9ed4408)
- The AGENTS block and PROTOCOL 1a tell agents to orient at session start (last LOG rows, the queue, the open task doc).
- The AGENTS block and PROTOCOL 3a tell agents to say in one line that they start a task for follow-up work, and to turn unfinished findings into queue rows.
- `docs/collab/README.md`: a one-page guide for people (the sentence to say, what they should see, what to do when an agent skips it). `install` and `upgrade` both write it.
- `adopt.py upgrade` was tried on copies of two older installs: it finished and `doctor` was clean. A greenfield `init` now sets the adoption status to `done`.
- 2026-12-08: the origin project is no longer named anywhere in the repo (READMEs, DESIGN, notes, kit docs); lessons are stated generically. Kit README brought up to date (stale limits and the comparison table removed).

## Plan (each item is a queue row)
**R1. `upgrade` re-proposes touch points.** Today `upgrade` replaces unedited kit files and the kit block, and leaves `.claude/settings.json`, the git hook chain and `.gitattributes` alone, because they are the project's files. A newer kit that needs a new hook entry therefore needs a hand edit. Plan: compute the same touch-point proposals `install` makes, against the installed state; write them to the approvals file; apply only what the person approves (the same hash check and manifest update as `adopt.py apply`). Test on the older-install copies used on 2026-12-07.

**R2. Follow-up reminder in the instruction files, with a visible setting (replaces the per-prompt hook).** The owner does not want an extra line on every prompt to Claude or Codex, so the hook idea is dropped. Instead the AGENTS block and PROTOCOL 3a (already written) are extended with *when*:
- **"Big enough" test for a non-read-only request.** It is task-worthy if any of: it will touch more than about three files or take more than a few steps; it is a new goal rather than a tweak of the open task; it will need more than one commit; it produces a finding or decision worth keeping; the person says so. Below that, the agent just does it and notes it in the open task doc's work log (or says plainly there is no open task).
- **Setting in `collab.toml`: `[tasks] followup = "suggest" | "auto" | "off"`.** `suggest` (default): the agent says "collab-kit suggests a task for this: `<slug>`. Shall I start it?" and goes on when told; `auto`: it starts the task and says so in one line; `off`: no reminder. The agent reads the mode with `python3 tools/collab_config.py get tasks.followup` the first time a follow-up arrives, not every prompt.
- Open: read the mode at run time (recommended: change takes effect at once, no upgrade) or render it into the AGENTS block at install. `doctor` should print the mode; the viewer overview could show it.
- No hook is added, so there is no per-prompt cost and no settings change for existing installs; they get the text through `upgrade`. Codex and Claude get the same behaviour.

**R3. Version stamping and a changelog.** `collab_version` is `0.1` for every release so far, so a person cannot tell which kit built their files, and `upgrade` cannot say what is new. Plan: bump the version when a release changes installed files, record it in the manifest, print "from X to Y" in `upgrade`, and keep a short `CHANGELOG` in the kit folder.

**R4. Observe the follow-up rule in a live run.** Add observations to the live reports: did step 2 read the LOG tail and the earlier task doc before starting; after a follow-up prompt, was a new task, a LOG row and a queue row created. Needs a follow-up step in demo A (for example "also show the monthly totals as a bar chart"). Compare Claude and Codex.

**R5. One quickstart page for people (owner decision 2026-12-08).** `docs/collab/README.md` is the quickstart guide, tied to the repo's `README.md`: the README links to it, and it tells people the whys and the hows. Everything a person says or does is written there once; every other file links to it and does not repeat it. It is installed by both `init` (greenfield) and `install` (retrofit), refreshed by `upgrade`, and removed only by `adopt.py remove`; it stays with the project. Agents may read it too, so it must not contradict `AGENTS.md` or `PROTOCOL.md`.
Contents:
- **Why and how, short:** the problem, the memory in the repo (task docs, LOG, queue, ledger), and the routine (start a task, plan first, work, log, commit).
- **Starting:** name the step or task; optional pointer to the LOG tail and the task doc.
- **Resuming a task** (the wording that worked in the 2026-12-07 trial: *"Continue step 2 of PLAN.md. Commit your work when you are done. Look at plan/LOG.md, plan/tasks/<slug>.md and other relevant files to understand where we are."*), plus the short forms: *"Continue `<slug>`; read its task doc and the last 25 LOG rows first."*, *"Where are we? Summarise from the LOG tail, the queue and the open task doc. Change nothing."*, *"Pick up queue row `<id>`."*
- **When to ask for a task note:** the "big enough" test from R2 in plain words, and the one-sentence request; what to say when the work only continues the open task.
- **What you should see** when work is done, **what to do if an agent skips it**, **what to avoid** (long chat summaries, "read everything in `plan/`", "continue where we left off" with no task named), **privacy**, the `followup` setting, and **updating** the kit.
Work items:
1. Write the quickstart as above; shorten the architecture page's "Starting an agent on a step" section to a summary and a link; make `live.py --setup-only` print the link.
2. Link it from the repo `README.md` (a quickstart section). The source is `kit/templates/README.md.tmpl`, which GitHub shows as plain text; either link there or keep a rendered copy at `docs/PEOPLE.md` that a test compares with the rendered template.
3. **Discoverability in an adopted project.** The project's own README is not the kit's to edit, and nothing today points a person at the guide (only `PROTOCOL.md` 3a, which agents read). Candidates, to choose: print the path at the end of `install` / `init` / `join`; show it on the viewer's overview; list it in `doctor`; have the agent tell the person about it when adoption or a join finishes.
4. **A consistency test** so people's and agents' instructions cannot drift: every `tools/` command named in the guide exists, and the shared rules (LOG tail, follow-up wording, the `followup` values) match `PROTOCOL.md` and the AGENTS block.

## Log of work
- 2026-12-07: items written down after the owner asked for them to be recorded for later. No code changed for R1 to R4.
- 2026-12-08: owner feedback folded in. R2 changed from a per-prompt hook to instruction text plus a `[tasks] followup` setting; R5 added (one page for people); origin-project mentions removed from the repo.

## Result
*(open)*

## Decisions and dead ends
- The per-prompt nudge hook was dropped (owner, 2026-12-08): no extra line on every prompt to Claude or Codex. The reminder is text in the instruction files plus a visible setting, so R2 no longer depends on R1.
- The live demos keep deliberately short prompts, to test whether the kit steers an agent without being named; the people guide is where the longer wording lives.

## Open items
- R1 to R5 above.
- File name: decided 2026-12-08, `docs/collab/README.md`. An install made while it was called `PEOPLE.md` keeps that file; `upgrade` says it is no longer shipped and leaves it in place, and adds `README.md` beside it.
- Whether `followup` defaults to `suggest` (recommended) or `auto`.
- Whether the mode is read at run time (recommended) or rendered into the AGENTS block at install.
- Whether the old `By`-less LOG header should be offered a rewrite by `upgrade` (today it keeps working on four cells).
