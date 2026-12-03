# Recording a screencast of the kit

Purpose: show a person what to expect. They download the kit, install it in a project, do some work, and watch the project's records grow. Two ways to get the picture,
one you can show now and one you record.

## 1. The tour (nothing to record)
`demos/make_tour.py` turns a generated demo into a click-through page: the project step by step, what changed at each step (your files, files the kit changed after you approved
them, the kit's own files, the records that grow), the new LOG rows, the task docs, a table of the growth, and the read-only viewer as it looked at each step.

    python3 demos/make_demo.py a --out ~/collab-demos/a-1          # or b, or c (a project that already has history)
    python3 demos/make_tour.py ~/collab-demos/a-1 --out ~/collab-demos/a-1-tour --screenshots
    open ~/collab-demos/a-1-tour/index.html

Demo **A** (data pipeline, two agents, a production write with a backup, a bug found and fixed) and demo **B** (a small CLI) start from nothing. Demo **C** starts from a project with
21 commits, its own hand-written LOG, `AGENTS.md`, a pre-commit hook and Claude settings, and shows adoption: install on a branch, approve the touch points, backfill, first task.
Usage numbers are synthetic (no agent ran) and the page says so.

## 2. A recording (about 5 minutes), scene by scene
Record the terminal and a browser window side by side. Use a fresh folder; `make_demo.py c` gives you a realistic project to adopt.

| Scene | You do | The viewer sees |
|---|---|---|
| 1. The project | `python3 demos/make_demo.py c --out ~/collab-demos/c-1 --at-episode 1`; `cd` there; `git log --oneline \| head`; `cat plan/LOG.md` | an ordinary project with a history and a hand-written log |
| 2. Look first | `python3 <kit>/tools/adopt.py plan --target .` | what the kit found, what it would add, what it would ask about; nothing written |
| 3. Install | `git switch -c collab/adopt`; `python3 <kit>/tools/adopt.py install --target .`; `git status --short` | only new files; "NAME TAKEN: plan/LOG.md ... the kit uses plan/LOG_kit_1.md" |
| 4. Approve | `python3 <kit>/tools/adopt.py approvals --target .`; then `python3 <kit>/tools/consent.py --root . --open` | each change to a file you own as a diff with a checkbox, a preview, a confirm button |
| 5. Backfill | `python3 collab/backfill.py draft --skip-logged-days --out docs/collab/backfill_drafts.md`; tick rows in the consent page (Gate B) | history becomes draft rows; you drop the noise; accepted rows slot into your own log by date |
| 6. Work | start the agent in the folder; ask for a small change; `python3 collab/task.py status` | a task doc written before the code, a LOG row, a queue row |
| 7. See it | `python3 collab/view.py --open`; click Overview, LOG, a task, Usage | everything above on one page, read-only |
| 8. Time passes | open the tour page for demo A and scroll | the same records after four tasks |

Tips: use a large terminal font; run `clear` between scenes; the consent pages and the viewer are plain HTML and read well at 1280 px wide; leave the usage tab for last, since
the numbers are the only thing that differs between a demo and a real run.
