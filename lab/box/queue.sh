#!/usr/bin/env bash
# Run AppWorld shard arms one after another on this box, so the box never idles between arms.
# bash queue.sh <DONE file to wait for, or -> <queue file>
# Queue line: <tag> <layer rules> <model file> <config> <total shards> <shards>  (a line whose DONE exists is skipped)
L=/root/lab; W=$1; Q=$2
[ "$W" != - ] && while [ ! -f "$W" ]; do sleep 30; done
while read -r TAG RULES MODEL CONFIG TOTAL SHARDS; do
  [ -z "$TAG" ] || [ -f $L/out/$TAG/DONE ] && continue
  echo "$(date +%T) start $TAG"
  LAYER_RULES=$RULES bash $L/bundle/run_shards.sh $MODEL $CONFIG $TOTAL $SHARDS $TAG > $L/out/$TAG.job.log 2>&1
  echo "$(date +%T) end $TAG"
done < "$Q"
