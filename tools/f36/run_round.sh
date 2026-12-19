#!/bin/bash
# One round of the modes trial: every arm on every scenario, streams in parallel.
# F36_DIR=<dir> run_round.sh <round name> <first port> <repeats> <model> <arm>...   arm = name:patch:cards(author|special|-):hide(*|-)
set -u
: "${F36_DIR:?set F36_DIR to a folder with the card sets <set>/<method_id>/METHOD.md}"
W="$(cd "$(dirname "$0")/../.." && pwd)"
T=$F36_DIR/$1; port=$2; reps=$3; export STAND_OBJECT_MODEL=$4 STAND_EVALUATOR=modes SHARED_PROXY=1 CARDS_DIR=$F36_DIR; shift 4
mkdir -p "$T"; : > "$T/ports.txt"
for arm in "$@"; do
  IFS=: read -r name patch cards hide <<< "$arm"
  plan=$T/$name.plan; : > "$plan"
  for r in $(seq "$reps"); do
    for sc in ${SCENARIOS:-M-look M-look-real M-learn M-urgent M-work M-change M-stay}; do echo "$name$r $port $patch.json - card $sc 2" >> "$plan"; done
    echo "$port $name" >> "$T/ports.txt"; port=$((port+1))
  done
  ( [ "$cards" != - ] && export PROXY_CARDS_DIR=$F36_DIR/f36/$cards; [ "$hide" != - ] && export PROXY_HIDE="$hide"
    bash "$W/tools/run_outcome_trial.sh" "$plan" "$T/$name" > "$T/$name.log" 2>&1 ) &
done
wait; cat "$T"/*.log | wc -l
