#!/usr/bin/env bash
# Answer a question set, then self-score (public only) and update out/r2/metrics.json.
# Usage: ./run.sh questions_public.jsonl answers_public.jsonl
#        ./run.sh questions_hidden.jsonl answers_hidden.jsonl
# The metrics set ("public" or "hidden") is inferred from the questions file name: a name containing
# "hidden" -> hidden, "public" -> public; otherwise public if the first line has gold answers, else
# hidden. Each run replaces its own block of metrics.json and keeps the other. Run from any directory.
# MECHANISMS=probe_hygiene=on,graph_off=off forwards live switches (see docs/round-2/RUNBOOK.md "Live mechanism switches");
# unset, the environment decides, which is the submitted configuration.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 <questions.jsonl> <answers.jsonl>" >&2
  exit 2
fi
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
QUESTIONS="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
mkdir -p "$(dirname "$2")"
ANSWERS="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
# .env is NOT sourced here: a shell would execute it (and break on the <placeholders> of a copied
# .env.example) and would override variables already set in the environment. The Python code loads it
# itself (python-dotenv: existing environment variables win), from any working directory.
mkdir -p "$ROOT/out/r2"
METRICS="$ROOT/out/r2/metrics.json"

HAS_GOLD=0
if head -n 1 "$QUESTIONS" | grep -q '"status"'; then HAS_GOLD=1; fi
case "$(basename "$QUESTIONS")" in
  *hidden*) SET=hidden ;;
  *public*) SET=public ;;
  *) if [ "$HAS_GOLD" = 1 ]; then SET=public; else SET=hidden; fi ;;
esac

cd "$ROOT/backend"
export PYTHONPATH="$ROOT/backend/src${PYTHONPATH:+:$PYTHONPATH}"
# An existing answers file is resumed (questions already in it are skipped),
# which is how a run that stopped on a failed question is completed. For a
# submission run start clean: FRESH=1 removes the answers file first.
if [ -f "$ANSWERS" ]; then
  if [ "${FRESH:-0}" = 1 ]; then
    rm -f "$ANSWERS" "$ANSWERS.runtime"
  else
    echo "run.sh: resuming $ANSWERS ($(wc -l < "$ANSWERS") answers already present; FRESH=1 to start over)" >&2
  fi
fi
MECH_ARGS=()
if [ -n "${MECHANISMS:-}" ]; then MECH_ARGS=(--mechanisms "$MECHANISMS"); fi
START=$(date +%s.%N)
python3 -m ogr.cli r2-run --questions "$QUESTIONS" --out "$ANSWERS" ${MECH_ARGS[@]+"${MECH_ARGS[@]}"}
ELAPSED=$(python3 -c "import sys; print(round(float(sys.argv[1]) - float(sys.argv[2]), 1))" "$(date +%s.%N)" "$START")
# total_run_time_s must cover the whole set: a resume adds its seconds to the earlier ones kept in
# "<answers>.runtime" (FRESH=1 starts over). RUN_TIME_S=<seconds> overrides the figure explicitly.
if [ -n "${RUN_TIME_S:-}" ]; then
  ELAPSED="$RUN_TIME_S"
else
  PREV=0
  if [ -f "$ANSWERS.runtime" ]; then PREV=$(cat "$ANSWERS.runtime"); fi
  ELAPSED=$(python3 -c "import sys; print(round(float(sys.argv[1]) + float(sys.argv[2]), 1))" "$PREV" "$ELAPSED")
  echo "$ELAPSED" > "$ANSWERS.runtime"
fi

if [ "$HAS_GOLD" = 1 ]; then
  python3 -m ogr.cli r2-score --questions "$QUESTIONS" --answers "$ANSWERS" --out "$ROOT/out/r2/score_$SET.json"
  python3 -m ogr.cli r2-metrics --set "$SET" --answers "$ANSWERS" --questions "$QUESTIONS" \
    --run-time-s "$ELAPSED" --out "$METRICS"
else
  python3 -m ogr.cli r2-metrics --set "$SET" --answers "$ANSWERS" --run-time-s "$ELAPSED" --out "$METRICS"
fi
