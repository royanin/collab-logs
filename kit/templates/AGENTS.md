# {{project}}: standing instructions (for every agent and person)

> Single source of rules. Codex reads this file; Claude Code reads `CLAUDE.md`, which imports it. Per-tool preferences
> and permissions stay in each tool's own config. Durable lessons go in the repo, not only in a private agent memory.

<!-- STRUCTURAL SECTION: written once at adoption, edited on purpose. Replace every <...>. -->

## What this project is
<two or three sentences: purpose, main components, where code and data live>

## Read, in this order of authority
<most authoritative first, e.g. live data and code > runbook > plan > queue > log. Name anything superseded and say never to cite it.>

## Hazards and rules for this project
<what can hurt: destructive steps, backups required, long jobs, secrets not to read, branches not to merge/push without approval>

## Running things
<the commands that matter, with the traps that have bitten before>

## Working habits
- Re-measure a queue row's claim before acting on it. A value-changing fix needs a run plus a before/after comparison.
- Classify any proposal as root fix vs cleanup, and check downstream impact, before asking for sign-off.
- Use they/them for anyone whose pronouns are unstated.

## Collaboration protocol
How we log work, track tasks and record usage: **[docs/collab/PROTOCOL.md](docs/collab/PROTOCOL.md)**. Short form:
declare the task (`python3 tools/task.py start <slug>`), plan in its task doc, keep the LOG and queue current in the same
commit as the work. Enable the git hooks once per clone: `git config core.hooksPath .githooks`.
