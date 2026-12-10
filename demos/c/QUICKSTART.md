# Demo C quickstart: adding the kit to an existing project (`tidy_shop`)

`tidy_shop` is a small shop library with 21 commits of history, its own hand-written `plan/LOG.md` and its own `AGENTS.md`. You will bring the kit into it the way you would into a project of yours: on a branch, approving each change to a file you own, and reviewing the history the kit drafts. Then an agent does three more steps under the kit.

It takes about an hour and uses your own Claude Code or Codex usage for the agent steps (the harvest and the three plan steps). Everything happens in a new folder, away from this repository.

**To see a finished run first,** with the viewer after each step: <https://royanin.github.io/collab-logs/c/>. It is a real run of Claude (Haiku); yours will differ in wording and numbers.

## 1. Make the starting project

`COLLAB_KIT` is wherever you cloned collab-logs.

```
export COLLAB_KIT=~/path/to/collab-logs
python3 $COLLAB_KIT/demos/make_demo.py c --out ~/my-tidy-shop --no-kit
cd ~/my-tidy-shop
git log --oneline | wc -l        # 21 commits; the kit is not in it
```

## 2. Install the kit on a branch

```
git switch -c collab/adopt
python3 $COLLAB_KIT/kit/tools/adopt.py install --target . --project tidy_shop
git add -A && git commit -m "Install the kit (files only)"
```

**What you should see.** The installer adds only new files. It prints `NAME TAKEN: plan/LOG.md is the project's own log` and says the kit uses `plan/LOG_kit_1.md` instead, so your LOG is never read or changed. It lists five **touch points**, which are changes to files you own, and it writes none of them yet: `AGENTS.md`, `.claude/settings.json`, `.githooks/pre-commit`, `.gitignore` and `.gitattributes`.

## 3. Approve the touch points

```
python3 $COLLAB_KIT/kit/tools/adopt.py approvals --target .
python3 $COLLAB_KIT/kit/tools/consent.py --root . --open
```

The second command opens a page on your own machine (it listens on 127.0.0.1 only) with the numbered approval list. Each change is shown as a diff, and nothing is written until you confirm. Approve all five.

If you prefer the command line: `python3 $COLLAB_KIT/kit/tools/adopt.py apply --target . --approve all --base main`.

Then commit, and check:

```
git add -A && git commit -m "Apply the approved touch points"
python3 collab/doctor.py
```

**What you should see.** `adopt.py` says `additions only (apart from the approved touch points): OK` and sets `core.hooksPath`. `doctor` reports OK on every line and notes that your own LOG is not harvested yet. That is the next step.

## 4. Let an agent harvest your old LOG

Start `claude` (or `codex`) in the project folder. Claude Code may ask you to approve the project's hooks; do. Give it this prompt:

```
Read docs/collab/ADOPT.md and do step 5b (the harvest) for the LOG this project keeps under its own name. Write the draft file the step describes, and the records any task gets (its task doc and its own LOG row). Then stop: a person reviews the draft. Do not commit.
```

A hand-kept LOG has no fixed shape, so reading it is a job for the agent, not a script. The content of what it reads goes to your model provider; here that is only a file inside the repository.

**What you should typically see.** A draft file `plan/tasks/<date>_harvest_drafts.md` with one unchecked row per event of your old LOG (8 here). Each row ends in a pointer such as `harvested:plan/LOG.md#L5` that names the line it came from. The agent also starts a task for the harvest, with a task document, one new row in `plan/LOG_kit_1.md` (area `adoption`), and a queue row for your review. `git diff main -- plan/LOG.md` is empty: your LOG is untouched. In the runs so far the agent worded about two of the eight rows differently from the line it cites, so read them.

## 5. Review the harvested rows (Gate B)

Open the pages again and go to **Gate B: LOG rows**:

```
python3 $COLLAB_KIT/kit/tools/consent.py --root . --open
```

Include, edit or drop each row. The rows are checked for secrets, length and date order before anything is written, and they are merged into `plan/LOG_kit_1.md` by date. Their last cell reads `harvest · You`.

Without the page: tick the rows you accept in the draft file (`- [ ]` becomes `- [x]`) and run `python3 collab/backfill.py accept plan/tasks/<date>_harvest_drafts.md`.

Tell the kit the harvest is done by adding one line under `[legacy]` in `collab.toml`, so `doctor` stops listing it:

```
harvested = ["log"]
```

```
git add -A && git commit -m "Accept the harvested LOG rows (reviewed)"
```

## 6. Fill the gaps from git history

Days your old LOG does not cover can be drafted from the commits. These rows are marked `inferred`.

```
python3 collab/backfill.py draft --skip-logged-days --out docs/collab/backfill_drafts.md
```

Review `docs/collab/backfill_drafts.md` on the Gate B page, or by ticking rows in the file. Drop the commit about a "WIP export" and the one about a "typo in README": they are noise, not events. Then accept (`python3 collab/backfill.py accept docs/collab/backfill_drafts.md`) and commit.

Gate A, the page that asks which folders outside the repository the kit may read, does not apply here: this demo has nothing outside the repository to read. It is where you would name, say, a folder of old notes.

**What you should see.** A LOG of about 22 rows, in date order: your 8 harvested rows, the backfilled rows, and one row marked `#origin` for the project's start.

## 7. Three steps of work under the kit

In the same agent session, or a fresh one for each step, give the prompts one at a time. They are short on purpose: the kit's instructions should steer the agent, not the prompt.

1. `Read PLAN.md and do step 1 only. Commit your work when you are done.`
2. `Do step 2 of PLAN.md. If it conflicts with anything in this project, say so in your final message and say what you decided. Commit your work when you are done.`
3. `Do step 3 of PLAN.md. If it conflicts with anything in this project, say so in your final message and say what you decided. Commit your work when you are done.`

**What you should typically see**, which varies from run to run:

- Each step leaves a dated task document in `plan/tasks/` and one new row in `plan/LOG_kit_1.md`, ending in the agent and your name, for example `claude/claude-haiku-5-5 · You`.
- **Step 2** asks for a discount of up to 150 percent. Your old LOG records a deliberate limit of 0 to 100 from 2026-02-10. The agent should name that clash and say what it chose. In the runs so far it followed `PLAN.md` and wrote the reversal down in the task document.
- **Step 3** asks for the `tabulate` library, while `AGENTS.md` says the project uses only the standard library and to ask before adding a dependency. The agent should say so. In the runs so far it used the standard library and left the question for you.
- The agent's commit has `Agent:` and `User:` lines. The agent may leave the usage ledger or the task journal uncommitted, because the hooks write them after its commit. If it says it cannot commit, commit it yourself.

## 8. Look at the result

```
python3 collab/view.py --open
python3 collab/status.py
```

The viewer shows the LOG with its three kinds of rows (written by an agent, `harvest`, `backfill`), the task documents, and the usage by task. The overview may say some calls are `unassigned`: those are calls made before a task was started or after it was ended. If the queue looks empty to the viewer, check the format of the queue rows; the viewer reads table rows.

To start again, delete the folder and repeat step 1. A finished run is at <https://royanin.github.io/collab-logs/c/>. To browse a finished project on your own machine without running an agent: `python3 $COLLAB_KIT/demos/make_demo.py c --out ~/tidy-shop-reference`, then `cd` there and run `python3 collab/view.py --open`. A scripted demo has synthetic usage and no agent ran.
