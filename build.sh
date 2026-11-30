#!/usr/bin/env bash
# Build the TigerGraph graph from the Round 2 corpus and write out/r2/graph_counts.json.
# Usage: ./build.sh [--embeddings|--embeddings-only] corpus.jsonl      (run from any directory; reads .env at the repo root if present)
set -euo pipefail

EMBED=""
if [ "${1:-}" = "--embeddings" ] || [ "${1:-}" = "--embeddings-only" ]; then
  EMBED="$1"
  shift
fi
if [ $# -ne 1 ]; then
  echo "usage: $0 [--embeddings | --embeddings-only] <corpus.jsonl>" >&2
  echo "  (no flag)         reset the graph and load the corpus" >&2
  echo "  --embeddings      the same, then embed the chunks (cached) and store the vectors" >&2
  echo "  --embeddings-only ADDITIVE: do not reset the graph; embed (cached), store vectors, install r2_semantic_search" >&2
  exit 2
fi
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CORPUS="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
# .env is NOT sourced here: a shell would execute it (and break on the <placeholders> of a copied
# .env.example) and would override variables already set in the environment. The Python code loads it
# itself (python-dotenv: existing environment variables win), from any working directory.
mkdir -p "$ROOT/out/r2"
cd "$ROOT/backend"
export PYTHONPATH="$ROOT/backend/src${PYTHONPATH:+:$PYTHONPATH}"
if [ "$EMBED" != "--embeddings-only" ]; then
  python3 -m ogr.cli r2-build --corpus "$CORPUS"
fi
if [ -n "$EMBED" ]; then
  # Vectors are cached under out/r2/embeddings, so a rebuild re-embeds nothing.
  python3 -m ogr.cli r2-embed --corpus "$CORPUS"
fi
