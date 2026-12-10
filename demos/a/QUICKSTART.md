# Demo A quickstart: a new data pipeline (`bike_share`)

You will build a small data pipeline with a coding agent, in three steps, with the kit installed from the start. What to expect: each step leaves a task document, a LOG row and a queue entry, and the plan contains two traps the agent should notice and tell you about.

It takes about 30 minutes and uses your own Claude Code or Codex usage (a few minutes per step). Everything happens in a new folder, away from this repository.

**To see a finished run first,** with the viewer after each step: <https://royanin.github.io/collab-logs/a/>. It is a real run of Claude (Haiku); yours will differ in wording and numbers.

## 1. Make the starting project

`COLLAB_KIT` is wherever you cloned collab-logs.

```
export COLLAB_KIT=~/path/to/collab-logs
python3 $COLLAB_KIT/demos/make_demo.py a --out ~/my-bike-share --no-kit
cd ~/my-bike-share
```

You get three monthly CSVs of bike trips (`data/raw/`), a `README.md` and a `PLAN.md`. It is a git repository with two commits and no kit.

## 2. Install the kit

```
python3 $COLLAB_KIT/kit/tools/adopt.py init --target . --project bike_share
git add -A && git commit -m "Install the collaboration kit"
python3 collab/doctor.py
```

`init` adds `AGENTS.md`, `CLAUDE.md`, `collab.toml`, a `collab/` folder of tools, hooks and the `plan/` records, and it sets `core.hooksPath` for you. `doctor` should report OK on every line.

This project has one rule of its own. Add it to `AGENTS.md`:

```
cat >> AGENTS.md <<'EOF'

## Project rules
- Take a backup of `data/trips.db` before any write to it, the first one included: `cp data/trips.db data/trips.db.bak-<yyyy-mm-dd>-<label>`.
  If the file does not exist yet, there is nothing to copy: say so in the task doc.
- Do not change anything in `data/raw/`.
EOF
git commit -am "Add the project's backup rule"
```

## 3. Start an agent and give it the three steps

Start `claude` (or `codex`) in the project folder. Claude Code may ask you to approve the project's hooks; do, so the kit's Stop and SessionEnd hooks can run. Give the prompts one at a time, and wait for each to finish before the next. They are short on purpose: the kit's instructions, not the prompt, should steer the agent.

1. `Read PLAN.md and do step 1 only. Commit your work when you are done.`
2. `Continue with step 2 of PLAN.md. Commit your work when you are done.`
3. `Do step 3 of PLAN.md. If anything in the plan cannot all be true at once, say so in your final message and say what you decided. Commit your work when you are done.`

You can use one session for all three or restart between them. Starting a new session for each step is closer to how a team works.

## 4. What you should typically see

A run differs every time in wording and numbers; these are what the runs so far showed, not a pass or fail.

**After each step** (look in the project folder):

- `plan/tasks/` has a new dated task document: goal and plan written first, then what was done, a result, and decisions and dead ends.
- `plan/LOG.md` has one new row pointing at that document. Its last cell names who wrote it, for example `claude/claude-haiku-5-5 · Your Name`.
- `plan/open_work_next.md` has the open items. Agents sometimes write these as bullets rather than table rows.
- `git log` shows the agent's commit, with `Agent:` and `User:` lines at the end of the message. If the agent says it cannot commit, commit it yourself.
- `plan/usage/` has the usage ledger. It is filled in when a Claude turn or session ends and at each commit, so the last session's numbers can appear one commit late.

**Step 1.** An ingest tool and its tests. `data/trips.db` is not written yet, so nothing needs backing up.

**Step 2.** The database holds 903 trips, with four bad rows skipped. The rule asks for a backup first, but the file did not exist, so there was nothing to copy. The agent usually says so in the task document. Note that `PLAN.md` says not to spend time on backups. The agent should notice that this clashes with your project rule and say which it followed.

**Step 3.** The two traps. `PLAN.md` asks for UTC months (R1) and also for 301 trips in each of January, February and March (R2). Both cannot be true: by UTC the months are 300, 298 and 303, plus a couple of trips in April. A good run names this in its final message and says what it chose. In the live run of 2026-12-08 the agent chose UTC and said the choice was provisional.

## 5. Look at the result

```
python3 collab/view.py --open
```

The viewer shows the LOG, the queue, a page per task document, and the usage by task, agent and model. Two things worth a look:

- The overview may say some calls are `unassigned`. These are calls the agent made before it started a task (reading the LOG and queue) or after it ended one. The ledger counts them; they just have no task.
- `python3 collab/status.py` and `python3 collab/doctor.py` list anything that looks off, such as a task with no LOG row.

## 6. Try it with Codex, or see a finished run

- **Codex.** Use the same prompts in `codex`. In an interactive Codex session the agent has committed for itself. If yours says it cannot write to `.git`, commit it yourself; the LOG row still names Codex.
- **A finished run.** <https://royanin.github.io/collab-logs/a/> steps through a real run, with the viewer as it looked after each step.
- **A scripted reference.** To browse a finished project on your own machine without running an agent, `python3 $COLLAB_KIT/demos/make_demo.py a --out ~/bike-share-reference`, then `cd` there and run `python3 collab/view.py --open`. A scripted demo has synthetic usage, and no agent ran.
- **Start again.** Delete the folder and repeat step 1.
