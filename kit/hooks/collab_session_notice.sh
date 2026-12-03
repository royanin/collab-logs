#!/bin/bash
# Claude Code SessionStart hook: tell the agent (and so the person) at the start of the session if (1) earlier hooks failed, or
# (2) no task is active, so usage would land under 'unassigned' (set `[tasks] nudge = false` in collab.toml to stop (2)).
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"; log="$root/.collab/hook_errors.log"
esc() { tr '\t\r\n' '   ' | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'; }
msg=""
if [ -s "$log" ]; then
  n=$(wc -l < "$log" | tr -d ' '); last=$(tail -1 "$log" | cut -c1-200 | esc)
  msg="collab: $n hook error(s) are recorded in .collab/hook_errors.log (usage or the LOG check may not be working). Last: $last. Tell the person and run: python3 tools/doctor.py"
fi
if [ -f "$root/tools/task.py" ]; then
  err=$(mktemp); h=$(python3 "$root/tools/task.py" hint --agent claude 2>"$err"); rc=$?
  if [ $rc -ne 0 ]; then
    mkdir -p "$root/.collab"; printf '%s\ttask-hint\trc=%s %s\n' "$(date -u +%FT%TZ)" "$rc" "$(tail -3 "$err" | tr '\n\t' '  ')" >> "$log"
  elif [ -n "$h" ]; then
    h=$(printf '%s' "$h" | esc); msg="${msg:+$msg }$h"
  fi
  rm -f "$err"
fi
[ -n "$msg" ] || exit 0
printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$msg"
