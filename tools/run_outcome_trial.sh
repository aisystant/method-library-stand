#!/bin/bash
# F31 trial (WP-608): conversations with outcome recording through the substitute library server.
# Usage: CARDS_DIR=<folder with <ID>/METHOD.md and <ID>/ORIGINAL.md> tools/run_outcome_trial.sh <plan file> <out dir>
# Plan file: one run per line, "<stream> <port> <rules patch> <card id> <variant card|original|random> <scenario id> [verify every k]".
# Variant random: the proxy assigns the text (seed = port). k defaults to 2; with 1 every issuance is in the verification sample.
# Runs of one stream go one after another (they share one outcome log); streams run in parallel.
# SHARED_PROXY=1: one proxy per stream serves all its runs, so the verification sample (every k-th issuance) is counted
# across conversations as on the live server; all lines of a stream must then have the same port, rules patch, card,
# variant and k, and tags get the run's number in the stream.
set -euo pipefail
STAND="$(cd "$(dirname "$0")/.." && pwd)"
PLAN="$1"
OUT="$2"
: "${CARDS_DIR:?set CARDS_DIR to the card drafts folder}"
# Keep the historical Opus default for Claude; Codex selects its own default.
if [[ -z "${STAND_OBJECT_MODEL:-}" && "${STAND_OBJECT_CLIENT:-claude}" == claude && "${STAND_OBJECT_AUTH:-subscription}" == subscription ]]; then
  export STAND_OBJECT_MODEL=opus
fi
mkdir -p "${OUT}"

start_proxy() {  # <stream> <port> <patch> <card> <variant> <verify>
  local log="${OUT}/proxy-$1-$2.log" pid tick
  : > "${log}"
  # Card "-": no card is substituted, the live release serves every card (used with PROXY_HIDE).
  local card_args=("$4" "${CARDS_DIR}/$4/METHOD.md" --inject --original "${CARDS_DIR}/$4/ORIGINAL.md")
  [ "$4" = "-" ] && card_args=(- -)
  # PROXY_HIDE=id1,id2: those cards are treated as removed from the release.
  local hide_args=()
  [ -n "${PROXY_HIDE:-}" ] && hide_args=(--hide "${PROXY_HIDE}")
  # PROXY_CARDS_DIR: every card found there replaces its released text (use with card "-").
  [ -n "${PROXY_CARDS_DIR:-}" ] && hide_args+=(--cards-dir "${PROXY_CARDS_DIR}")
  python3 "${STAND}/tools/card_proxy.py" "$2" "${card_args[@]}" ${hide_args[@]+"${hide_args[@]}"} \
    --variant "$5" --seed "$2" --verify-every "$6" \
    --instruction-patch "${STAND}/tools/$3" --records "${OUT}/outcomes-$1.jsonl" \
    < /dev/null >> "${log}" 2>&1 &
  pid=$!
  for ((tick=0; tick<100; tick++)); do
    if grep -q '^proxy on ' "${log}"; then
      echo "${pid}"
      return 0
    fi
    kill -0 "${pid}" 2>/dev/null || break
    sleep 0.1
  done
  kill "${pid}" 2>/dev/null || true
  echo "stream $1: own proxy failed to bind on port $2; see ${log}" >&2
  return 1
}

run_stream() {
  local stream="$1"
  grep -v '^#' "${PLAN}" | awk -v s="${stream}" '$1 == s' | while read -r _ port patch card variant scenario verify; do
    local tag="f31-${patch%.json}-${variant}-p${port}"
    local proxy
    proxy="$(start_proxy "${stream}" "${port}" "${patch}" "${card}" "${variant}" "${verify:-2}")"
    STAND_EVALUATOR="${STAND_EVALUATOR:-quality}" STAND_MCP_URL="http://127.0.0.1:${port}/" \
      STAND_OUTCOME_LOG="${OUT}/outcomes-${stream}.jsonl" \
      "${STAND}/run_stand.sh" "${scenario}" --repeats 1 --tag "${tag}" < /dev/null > "${OUT}/run-${stream}-${port}.log" 2>&1 || true
    kill "${proxy}"
    echo "${stream} ${scenario} ${tag} done"
  done
}


run_stream_shared() {
  local stream="$1" lines
  lines="$(grep -v '^#' "${PLAN}" | awk -v s="${stream}" '$1 == s')"
  if [ "$(printf '%s\n' "${lines}" | awk '{print $2, $3, $4, $5, $7}' | sort -u | wc -l)" -ne 1 ]; then
    echo "stream ${stream}: with SHARED_PROXY all lines need the same port, patch, card, variant and k" >&2
    return 1
  fi
  local port patch card variant verify proxy n=0
  read -r _ port patch card variant _ verify <<< "$(printf '%s\n' "${lines}" | head -1)"
  proxy="$(start_proxy "${stream}" "${port}" "${patch}" "${card}" "${variant}" "${verify:-2}")"
  while read -r _ _ _ _ _ scenario _; do
    n=$((n + 1))
    local tag="f31-${patch%.json}-${variant}-p${port}-n${n}"
    STAND_EVALUATOR="${STAND_EVALUATOR:-quality}" STAND_MCP_URL="http://127.0.0.1:${port}/" \
      STAND_OUTCOME_LOG="${OUT}/outcomes-${stream}.jsonl" \
      "${STAND}/run_stand.sh" "${scenario}" --repeats 1 --tag "${tag}" < /dev/null > "${OUT}/run-${stream}-${port}-n${n}.log" 2>&1 || true
    echo "${stream} ${scenario} ${tag} done"
  done <<< "${lines}"
  kill "${proxy}"
}

workers=()
for stream in $(grep -v '^#' "${PLAN}" | awk '{print $1}' | sort -u); do
  if [ "${SHARED_PROXY:-0}" = 1 ]; then
    run_stream_shared "${stream}" &
  else
    run_stream "${stream}" &
  fi
  workers+=("$!")
done
status=0
for worker in "${workers[@]}"; do
  wait "${worker}" || status=1
done
exit "${status}"
