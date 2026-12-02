#!/bin/bash
# Claude Code Stop hook: block the stop once if tools/check_log_row.py finds a production write today without a LOG row.
# stop_hook_active guards against a loop. The check itself is agent-neutral (also run by githooks/pre-commit). Needs jq.
in=$(cat)
[ "$(printf '%s' "$in" | jq -r '.stop_hook_active // false' 2>/dev/null)" = "true" ] && exit 0
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"
msg=$(python3 "$root/tools/check_log_row.py" "$root") && exit 0
jq -n --arg r "$msg" '{decision:"block",reason:$r}'
