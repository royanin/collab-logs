# demos/

Recipes that generate small, self-contained demo repos (DESIGN sections 9 and 4.1a): **A** `bike_share`, a seeded data pipeline with a static site (traps: a trip in two
files, malformed rows, local vs UTC month bucketing; a production write behind a backup), and **B** `csvpeek`, a CSV summarizer CLI with tests (task docs, a Codex
handoff, no production write).

    python3 demos/make_demo.py a --out ~/collab-demos/a-1        # outside this repo (guard Z1); a redo is a new directory
    python3 demos/make_demo.py --check ~/collab-demos/a-1        # check_demo: invariants, not exact text
    python3 demos/make_demo.py b --out DIR --at-episode 3        # the repo as it stood before episode 3
    python3 demos/make_demo.py a --out DIR --kit /path/to/kit    # build from any kit source folder (it holds tools/adopt.py)

This is the **scripted** mode: no agent runs; the history is replayed with a fixed clock and identity (the same inputs give an identical repo, guardrail Z7), the
kit is installed with `adopt.py init`, and the usage ledger is **synthetic** (session ids start with `demo-`; the manifest says so). The live mode with real agents
(episode prompts) is not built yet.

A recipe is inputs only: `recipe.py` (the episodes, with the project's code embedded), a seeded data generator where there is data, and `expected/answers.json`
(the answer key). Generated demo repos live **outside** this repository, because the ledger counts sessions by launch directory; this folder must never hold the
output of a run. `examples/` holds a worked task doc with invented content: a sample, not a record.

Tests: `python3 -m unittest discover -s demos/tests` (20 tests: Z1, Z7, safety, check_demo, `--at-episode`). Z6, the extractability dry run
(`python3 demos/z6_extractability.py`, or `COLLAB_SLOW=1` with the tests), clones the committed history, splits `kit/` with `git subtree split`, runs the kit's tests on
the copy and builds both demos from it.
