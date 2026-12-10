# Trying install and upgrade on copies of real projects (queue rows W1 and W2)

Date: 2026-12-08. Instructions for the owner. The point is to find what is unclear or wrong when the kit meets a project it has not seen, so write down every surprise. Work only on copies, and take the remote out of each copy.

```
export COLLAB_KIT=~/Sites/fun/collab-kit      # the kit's source folder (this repo)
mkdir -p ~/collab-trials
```

## W1: install into an existing project

**1. Make a safe copy.**

```
cp -R ~/path/to/your-project ~/collab-trials/your-project
cd ~/collab-trials/your-project
git remote remove origin 2>/dev/null; git remote -v     # nothing left to push to
git status --short                                       # commit or stash anything pending, so the diffs below are only the kit's
```

You need Python 3.9 or newer, git and `jq`. The kit never pushes, but the copy has no remote anyway.

**2. Look before installing.** This writes nothing:

```
python3 $COLLAB_KIT/kit/tools/adopt.py plan --target .
```

Read the preflight and the inventory. Note: which of your files it found, whether it says a LOG, queue or task folder name is taken (then the kit uses `<name>_kit_1` and leaves yours alone), and which files are touch points.

**3. Install on a branch.**

```
git switch -c collab/adopt
python3 $COLLAB_KIT/kit/tools/adopt.py install --target . --project your-project
git add -A && git commit -m "Install the kit (files only)"
```

Only new files should appear (`git show --stat`). Anything that changes or deletes a file of yours is a finding.

**4. Approve the touch points.** These are changes to files you own (`AGENTS.md`, `CLAUDE.md`, the Claude settings, the git hooks, `.gitignore`, `.gitattributes`).

```
python3 $COLLAB_KIT/kit/tools/adopt.py approvals --target .
python3 $COLLAB_KIT/kit/tools/consent.py --root . --open      # each change as a diff; nothing is written until you confirm
# or: python3 $COLLAB_KIT/kit/tools/adopt.py apply --target . --approve all --base main
```

Use your real default branch name for `--base`. Decline one proposal on purpose, to see what happens. Then check and commit:

```
python3 $COLLAB_KIT/kit/tools/adopt.py check --target . --base main     # additions only, apart from the approved touch points
python3 collab/doctor.py
git diff main --stat
```

**5. See whether an agent learns the protocol (optional, spends usage).**

```
python3 $COLLAB_KIT/kit/tools/adopt.py prove --target . --agents claude
```

**6. Bring in history (only if the project has its own LOG or notes).** In `claude` or `codex` inside the copy, use the harvest prompt from `demos/c/QUICKSTART.md` step 4. Review the draft on the Gate B page, then `python3 collab/backfill.py draft --skip-logged-days` for git history. Gate A asks which folders outside the repo may be read: **the content of what you approve goes to the model provider**, so for a real project approve only folders you are happy to send, or none.

**7. Do one small real task** with an agent and look at what it leaves: a task document, a LOG row with a `By` cell, a queue entry, the usage ledger. `python3 collab/view.py --open`.

**8. Take it out** (optional): `python3 $COLLAB_KIT/kit/tools/adopt.py remove --target .` lists what the manifest says it installed; add `--yes` to remove it.

**Write down:** each point where you were unsure what to do or what a message meant; anything the installer touched that you did not expect; whether the touch-point diffs were understandable; how long it took; whether `doctor` and `status` were clear.

## W2: upgrade a project that has an older kit

Run the upgrade from the kit's source folder, on a branch, with `--dry-run` first.

**A. The quick way: an older demo install.** `~/collab-demos/live-a-claude` was installed on 2026-12-06 with kit `ed4873e`, before the session field, the stricter lint, the locked writes and the people guide.

```
cp -R ~/collab-demos/live-a-claude ~/collab-trials/old-a && cd ~/collab-trials/old-a
git remote remove origin 2>/dev/null
git switch -c collab/upgrade
python3 $COLLAB_KIT/kit/tools/adopt.py upgrade --target . --dry-run      # lists what would change; writes nothing
python3 $COLLAB_KIT/kit/tools/adopt.py upgrade --target .
git diff --stat; python3 collab/doctor.py; python3 collab/status.py
```

**B. Your own project with an older kit.** Install an older kit into a copy first, then upgrade it with the current one.

```
git -C $COLLAB_KIT worktree add ~/collab-logs-old bb2d754          # the kit as of this morning, before the review fixes
cd ~/collab-trials/your-project                                    # the W1 copy, or a fresh copy
python3 ~/collab-logs-old/kit/tools/adopt.py init --target . --project your-project    # or the install, approve, apply steps from W1
git add -A && git commit -m "Older kit"
git switch -c collab/upgrade
python3 $COLLAB_KIT/kit/tools/adopt.py upgrade --target . --dry-run
python3 $COLLAB_KIT/kit/tools/adopt.py upgrade --target .
```

When done: `git -C $COLLAB_KIT worktree remove ~/collab-logs-old`.

**C. An edited kit file.** Before the upgrade, add a comment to `collab/task.py` in the copy. The upgrade should leave your edit alone and write the new version beside it as `task.py.new`.

**What to look for.** Unchanged kit files are replaced and new ones added. Your records (LOG, queue, task docs, ledger), your config and your code are never rewritten. The kit's block in `AGENTS.md` is replaced only if you did not edit it. Known gaps, so they are not a surprise: upgrade does not yet propose changes to `.claude/settings.json`, the git hook chain or `.gitattributes` (queue row R1), and `collab_version` stays `0.1` with no changelog (R3), so upgrade cannot say from which version to which. Also check that the viewer, `doctor` and `status` still read the old records. One wording point already seen: the dry run prints `updated ...` for each file, not `would update`, although it writes nothing (checked: the working tree is unchanged afterwards).

**Write down:** whether the dry run was clear enough to decide on; anything it replaced that you had changed; the `.new` files and whether it was obvious how to merge them; whether the project works afterwards (its own tests, a small task with an agent).
