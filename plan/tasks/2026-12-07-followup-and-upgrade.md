---
task: 2026-12-07-followup-and-upgrade
status: planned
owner: Anindya Roy
queue: R1 R2 R3 R4
opened: 2026-12-07
---
# Follow-up work nudges, and upgrades that can change hook settings

## Goal and success criteria
*(written 2026-12-07, from the owner's questions; nothing here is built except what "Already done" lists)*
1. An agent that is asked for follow-up work in a running session starts (or continues) a task, says so, and leaves unfinished findings as queue rows, without the person having to remember to ask.
2. A project that already has the kit can take a newer kit version without hand-editing settings, and can see what changed.

Success: a live run in which a follow-up prompt ("also fix X") produces a new task doc, a LOG row and a queue row, with no prompt that names the kit; and an upgrade of an older install that proposes the new Claude hook, which the person approves.

## Already done (2026-12-07, commits 8b2b53b and 1afcbec)
- The AGENTS block and PROTOCOL 1a tell agents to orient at session start (last LOG rows, the queue, the open task doc).
- The AGENTS block and PROTOCOL 3a tell agents to say in one line that they start a task for follow-up work, and to turn unfinished findings into queue rows.
- `docs/collab/PEOPLE.md`: a one-page guide for people (the sentence to say, what they should see, what to do when an agent skips it). `install` and `upgrade` both write it.
- `adopt.py upgrade` was tried on copies of two older installs: it finished and `doctor` was clean. A greenfield `init` now sets the adoption status to `done`.

## Plan (each item is a queue row)
**R1. `upgrade` re-proposes touch points.** Today `upgrade` replaces unedited kit files and the kit block, and leaves `.claude/settings.json`, the git hook chain and `.gitattributes` alone, because they are the project's files. A newer kit that needs a new hook entry therefore needs a hand edit. Plan: compute the same touch-point proposals `install` makes, against the installed state; write them to the approvals file; apply only what the person approves (the same hash check and manifest update as `adopt.py apply`). Test on the older-install copies used on 2026-12-07.

**R2. A Claude `UserPromptSubmit` nudge.** While no task is active, add the one-line `task.py hint` text to the prompt's context, so an agent that is asked for new work sees the reminder every time, not only at session start. Reuse `[tasks] nudge = false` to switch it off. Open choices: it adds one line to every prompt while no task is open, including questions; and Codex has no equivalent, so Codex relies on the rule text and the commit-time hook. Depends on R1 for existing installs.

**R3. Version stamping and a changelog.** `collab_version` is `0.1` for every release so far, so a person cannot tell which kit built their files, and `upgrade` cannot say what is new. Plan: bump the version when a release changes installed files, record it in the manifest, print "from X to Y" in `upgrade`, and keep a short `CHANGELOG` in the kit folder.

**R4. Observe the follow-up rule in a live run.** Add observations to the live reports: did step 2 read the LOG tail and the earlier task doc before starting; after a follow-up prompt, was a new task, a LOG row and a queue row created. Needs a follow-up step in demo A (for example "also show the monthly totals as a bar chart"). Compare Claude and Codex.

## Log of work
- 2026-12-07: items written down after the owner asked for them to be recorded for later. No code changed for R1 to R4.

## Result
*(open)*

## Decisions and dead ends
- The nudge hook (R2) was held back until R1 exists, because without R1 an existing install would never receive it.
- The live demos keep deliberately short prompts, to test whether the kit steers an agent without being named; the people guide is where the longer wording lives.

## Open items
- R1 to R4 above.
- Whether the old `By`-less LOG header should be offered a rewrite by `upgrade` (today it keeps working on four cells).
