---
task: 2026-01-15-add-monthly-aggregate
status: done
owner: ana
queue: B2
opened: 2026-01-15
---
<!-- ILLUSTRATIVE EXAMPLE. The project, names and every number below are invented to show the shape of a task doc over
     its life. It is the generalized counterpart of a real task doc; it is not data. -->

# Add the monthly aggregate step to the pipeline

## Goal and success criteria
*(written 2026-01-15, before any work)*
Add a `monthly` step after `clean` that writes one row per (month, category) to `data/derived.db`.
Done when: (1) the step is in the run script's step list, (2) a rerun with no new input changes no rows, (3) the totals of
`monthly` equal the totals of `clean` for every month, (4) the runbook lists the new step.

## Plan
1. Back up `data/derived.db` (`cp -c`) before the first write. The backup also triggers the LOG-row check.
2. Implement `monthly` as a pure function of `clean`; no state of its own.
3. Dry-run on the 2025 data, then a real run; compare before/after by whole row, not by key (keys are not unique).
4. Measure the step's run time, to size it for the full history.
Risks: months with no data produce no row, which downstream charts may read as zero.

## Log of work
- **2026-01-15** Backup taken: `data/derived.db.bak-2026-01-15-pre-monthly`. Implemented the step. Dry run lists 24 months x 6 categories = 144 rows, as expected.
- **2026-01-15** First real run, rc=0, 3 s. Check (3) failed: December totals differ by 12. Cause: rows dated 31 Dec 23:30 UTC were bucketed by local date. Fixed by bucketing in UTC. Rerun passed.
- **2026-01-16** **Gotcha found:** `ingest --since` defaults to the epoch when omitted, so a bare run re-ingested everything (4,812 rows instead of 40). The dry run showed it; added "always pass `--since`" to the runbook. Not changed in code (queue row B3).
- **2026-01-16** Rerun with no new input: 0 rows changed (check 2 passed). Runtime 3 s for 144 rows; extrapolated to the full history (about 2,000 months x 6) is under a minute.

## Result
Step `monthly` added and run on 2025 data: 144 rows, totals equal `clean` for all 24 months, rerun is a no-op, 3 s.
Runbook updated. LOG row: `| 2026-01-15 | derived | Add monthly aggregate step | task:2026-01-15-add-monthly-aggregate |`.

## Decisions and dead ends
- Rejected a materialized view: the store does not support refreshing it incrementally, so the benefit was lost.
- Rejected bucketing by local date: gives different results on different machines (see the December failure above).

## Open items
- B3: make `ingest` refuse to run without `--since` (a bare run is the whole history).
- Months with no data produce no row; decide whether charts need explicit zeros (B4).
