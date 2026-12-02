#!/usr/bin/env bash
# Experiment runner: N pairs of runs (one with R2_DIRECT_ROUTE=1, one control at the default), each pair started
# together on the PUBLIC set (same time window), pairs one after the other; every run is pinned to the NVIDIA
# provider (LLM_PROVIDER_ORDER=nvidia) so no arm silently fails over to another model. Scored afterwards. Usage: tools/direct_route_eval.sh <out_dir> [N]
# Output: <out_dir>/{ON,CTL}<i>/answers_public.jsonl and score_public.json; analyse with scripts/instability.py.
set -euo pipefail
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"; N="${2:-3}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
Q="$ROOT/docs/round-2/data/questions_public.jsonl"
cd "$ROOT/backend"; export PYTHONPATH="$ROOT/backend/src${PYTHONPATH:+:$PYTHONPATH}"
export LLM_PROVIDER_ORDER="${LLM_PROVIDER_ORDER:-nvidia}"
fail=0
for i in $(seq 1 "$N"); do
  pids=()
  for arm in ON CTL; do
    d="$OUT/$arm$i"; mkdir -p "$d"; rm -f "$d/answers_public.jsonl"
    ( if [ "$arm" = ON ]; then export R2_DIRECT_ROUTE=1; else unset R2_DIRECT_ROUTE; fi
      R2_LLM_CACHE=off python3 -m ogr.cli r2-run --questions "$Q" --out "$d/answers_public.jsonl" \
        --query-log "$d/tg_query_log.jsonl" >"$d/run.log" 2>&1
      python3 -m ogr.cli r2-score --questions "$Q" --answers "$d/answers_public.jsonl" --out "$d/score_public.json" \
        >>"$d/run.log" 2>&1 ) &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait "$p" || fail=1; done
done
exit $fail
