#!/usr/bin/env bash
# Reap + hunt every 5 minutes. Stops only when two listings in a row (5 minutes apart) show no boxes and the worklist
# is empty: a failed listing (API error) is not "no boxes".
# bash tools/lab_loop.sh   (from the repo root)
export PYTHONIOENCODING=utf-8
empty=0
while true; do
  out=$( { python tools/lab.py reap 600; python tools/lab.py hunt; } 2>&1 )
  [ -n "$out" ] && echo "$(date +%H:%M) $out"
  if ls_out=$(python tools/lab.py ls 2>&1); then
    n=$(printf '%s\n' "$ls_out" | grep -c '^gabu-')
    w=$(grep -cv '^\s*\(#\|$\)' lab/worklist.txt 2>/dev/null); w=${w:-0}  # grep -c prints 0 and exits 1 on no match
    if [ "$n" -eq 0 ] && [ "$w" -eq 0 ]; then empty=$((empty + 1)); else empty=0; fi
    [ "$empty" -ge 2 ] && { echo "$(date +%H:%M) no boxes and no work left on two checks, loop stops"; break; }
  else
    echo "$(date +%H:%M) ls failed, loop continues"
  fi
  sleep 300
done
