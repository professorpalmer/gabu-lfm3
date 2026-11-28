#!/usr/bin/env bash
# Wait for finished V-* / S-* / A2-* arms on the lab boxes that are not pulled yet; pull and re-score them; exit after
# the first pass that pulled something (so the session wakes up). bash tools/bench_collect.sh [max minutes]
cd /c/Users/owner/Projects/tinnin; export PYTHONIOENCODING=utf-8
D=docs/research/specialist-20261028/data; A=docs/research/lab-20261028/data
for i in $(seq 1 $(( ${1:-240} / 3 ))); do
  got=""
  for l in $(python tools/lab.py ls 2>/dev/null | awk '$3=="running"{print substr($1,6)}'); do
    for t in $(timeout 40 python tools/lab.py sh $l "for d in /root/lab/out/V-* /root/lab/out/S-* /root/lab/out/D-* /root/lab/out/A2-*; do [ -f \$d/DONE ] && basename \$d; done" 2>/dev/null | tr -d '\r'); do
      case $t in A2-*) dest=$A ;; *) dest=$D ;; esac
      [ -d $dest/$t ] && continue
      timeout 600 python tools/lab.py pull $l $t $dest > /dev/null && got="$got $t"
    done
  done
  if [ -n "$got" ]; then
    echo "$(date +%H:%M) pulled:$got"
    python tools/bench_rescore.py $(ls -d $D/V-* $D/S-* $D/D-* 2>/dev/null)
    exit 0
  fi
  sleep 180
done
echo "nothing new in ${1:-240} min"
