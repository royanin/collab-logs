#!/bin/bash
# Run a kit command for a hook; never fail the caller, never fail silently.
#   collab_run_guarded.sh <name> <command...>      (stdin passes through to the command)
# On a non-zero exit the stderr tail goes to .collab/hook_errors.log and one line to this hook's stderr. Exit is always 0.
name=$1; shift
root="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
tmp=$(mktemp); "$@" 2>"$tmp"; rc=$?
if [ $rc -ne 0 ]; then
  mkdir -p "$root/.collab"
  printf '%s\t%s\trc=%s %s\n' "$(date -u +%FT%TZ)" "$name" "$rc" "$(tail -3 "$tmp" | tr '\n\t' '  ')" >> "$root/.collab/hook_errors.log"
  echo "collab: $name could not run (see .collab/hook_errors.log; run: python3 tools/doctor.py)" >&2
fi
rm -f "$tmp"; exit 0
