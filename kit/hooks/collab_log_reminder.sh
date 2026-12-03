#!/bin/bash
# Claude Code Stop hook: block the stop once if tools/check_log_row.py finds a production write today without a LOG row.
# stop_hook_active guards against a loop. The check itself is agent-neutral (also run by githooks/pre-commit). Needs jq.
# Exit codes of the check: 0 fine, 1 problem (message on stdout), anything else = the check could not run: say so, do not block.
in=$(cat)
[ "$(printf '%s' "$in" | jq -r '.stop_hook_active // false' 2>/dev/null)" = "true" ] && exit 0
root="${CLAUDE_PROJECT_DIR:-$(pwd)}"
tmp=$(mktemp); msg=$(python3 "$root/tools/check_log_row.py" "$root" 2>"$tmp"); rc=$?
if [ $rc -eq 0 ]; then rm -f "$tmp"; exit 0; fi
if [ $rc -eq 1 ] && [ -n "$msg" ]; then rm -f "$tmp"; jq -n --arg r "$msg" '{decision:"block",reason:$r}'; exit 0; fi
mkdir -p "$root/.collab"
printf '%s\tcheck-log-row\trc=%s %s\n' "$(date -u +%FT%TZ)" "$rc" "$(tail -3 "$tmp" | tr '\n\t' '  ')" >> "$root/.collab/hook_errors.log"
rm -f "$tmp"
printf '{"systemMessage":"collab: the LOG check could not run (see .collab/hook_errors.log; run: python3 tools/doctor.py)"}\n'
