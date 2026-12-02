# demos/

Recipes that generate small, self-contained demo repos: a data pipeline with a static site (demo A) and a CLI tool with tests
(demo B). See `docs/DESIGN.md` sections 9 and 4.1a. **Nothing is built yet.**

A recipe is inputs only: a spec (`PLAN.md`), a seeded data generator with checksums, episode prompts and an answer key.
Generated demo repos live **outside** this repository, because the ledger counts sessions by launch directory. This folder
must never contain the output of a run.
