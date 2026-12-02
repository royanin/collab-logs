---
task: {{task}}
status: planned          # planned | in-progress | done | abandoned | superseded
owner: {{user}}          # people and agents who touched it are derived from the usage ledger, not typed here
queue:                   # queue row id(s) this task serves, e.g. D3
opened: {{date}}
---
# <title>

## Goal and success criteria
<!-- Written FIRST, before any work. What will be true when this is done, and how it will be checked. -->

## Plan
<!-- Steps, risks, what will be measured. Show it to the owner for sign-off if the work changes data or behavior. -->

## Log of work
<!-- Dated and appended while the work runs: what was run, what was measured, what was decided, commit links.
     Do not rewrite earlier entries; add a new one. -->

## Result
<!-- Filled at close: what changed, before/after numbers. -->

## Decisions and dead ends
<!-- What was considered and rejected, and why. Git cannot recover this. -->

## Open items
<!-- Each item becomes, or links to, a row in the queue. -->
