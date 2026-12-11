#!/bin/bash
# F31 trial (WP-608): conversations with outcome recording through the substitute library server.
# Usage: CARDS_DIR=<folder with <ID>/METHOD.md and <ID>/ORIGINAL.md> tools/run_outcome_trial.sh <plan file> <out dir>
# Plan file: one run per line, "<stream> <port> <rules patch> <card id> <variant card|original> <scenario id>".
# Runs of one stream go one after another (they share one outcome log); streams run in parallel.
set -euo pipefail
STAND="$(cd "$(dirname "$0")/.." && pwd)"
PLAN="$1"
OUT="$2"
: "${CARDS_DIR:?set CARDS_DIR to the card drafts folder}"
mkdir -p "${OUT}"

run_stream() {
  local stream="$1"
  grep -v '^#' "${PLAN}" | awk -v s="${stream}" '$1 == s' | while read -r _ port patch card variant scenario; do
    local tag="f31-${patch%.json}-${variant}"
    python3 "${STAND}/tools/card_proxy.py" "${port}" "${card}" "${CARDS_DIR}/${card}/METHOD.md" --inject \
      --original "${CARDS_DIR}/${card}/ORIGINAL.md" --variant "${variant}" --verify-every 2 \
      --instruction-patch "${STAND}/tools/${patch}" --records "${OUT}/outcomes-${stream}.jsonl" \
      < /dev/null > "${OUT}/proxy-${stream}-${port}.log" 2>&1 &
    local proxy=$!
    sleep 2
    STAND_EVALUATOR=quality STAND_OBJECT_MODEL=opus STAND_MCP_URL="http://127.0.0.1:${port}/" \
      STAND_OUTCOME_LOG="${OUT}/outcomes-${stream}.jsonl" \
      "${STAND}/run_stand.sh" "${scenario}" --repeats 1 --tag "${tag}" < /dev/null > "${OUT}/run-${stream}-${port}.log" 2>&1 || true
    kill "${proxy}"
    echo "${stream} ${scenario} ${tag} done"
  done
}

for stream in $(grep -v '^#' "${PLAN}" | awk '{print $1}' | sort -u); do
  run_stream "${stream}" &
done
wait
