#!/bin/bash
# Claude Code SessionStart hook: if earlier hooks failed, tell the agent (and so the person) at the start of the session.
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"; log="$root/.collab/hook_errors.log"
[ -s "$log" ] || exit 0
n=$(wc -l < "$log" | tr -d ' '); last=$(tail -1 "$log" | tr '\t\r' '  ' | tr -d '\000-\037' | cut -c1-200 | sed 's/\\/\\\\/g; s/"/\\"/g')
printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"collab: %s hook error(s) are recorded in .collab/hook_errors.log (usage or the LOG check may not be working). Last: %s. Tell the person and run: python3 tools/doctor.py"}}\n' "$n" "$last"
