#!/usr/bin/env bash
# Run the two baselines (rag, graphrag) on the PUBLIC questions against the live TigerGraph graph, with the agent's
# model (the NVIDIA provider, pinned: no failover to another model), recording the model responses, then score
# them and write metrics.json. Output: submission/round-2/baselines/{rag,graphrag}/.
# Usage: tools/run_baselines.sh [pipeline ...]   (default: rag graphrag)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
Q="$ROOT/docs/round-2/data/questions_public.jsonl"
cd "$ROOT/backend"; export PYTHONPATH="$ROOT/backend/src${PYTHONPATH:+:$PYTHONPATH}"
export LLM_PROVIDER_ORDER="${LLM_PROVIDER_ORDER:-nvidia}"
for p in ${@:-rag graphrag}; do
  D="$ROOT/submission/round-2/baselines/$p"; mkdir -p "$D"
  rm -f "$D"/answers_public.jsonl "$D"/llm_cache_public.jsonl "$D"/tg_query_log.jsonl "$D"/metrics.json \
        "$D"/metrics_notes.json "$D"/score_public.json
  START=$(date +%s.%N)
  R2_LLM_CACHE=record R2_LLM_CACHE_FILE="$D/llm_cache_public.jsonl" python3 -m ogr.cli r2-run --pipeline "$p" \
    --questions "$Q" --out "$D/answers_public.jsonl" --query-log "$D/tg_query_log.jsonl"
  ELAPSED=$(python3 -c "import sys; print(round(float(sys.argv[1]) - float(sys.argv[2]), 1))" "$(date +%s.%N)" "$START")
  python3 -m ogr.cli r2-score --questions "$Q" --answers "$D/answers_public.jsonl" --out "$D/score_public.json"
  python3 -m ogr.cli r2-metrics --set public --answers "$D/answers_public.jsonl" --questions "$Q" \
    --run-time-s "$ELAPSED" --out "$D/metrics.json"
done
