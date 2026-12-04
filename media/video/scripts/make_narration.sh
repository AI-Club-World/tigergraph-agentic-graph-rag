#!/usr/bin/env bash
# Fully offline narration: synthesises each scene of narration.json with the open-source Piper text-to-speech
# (local model, no account, no upload), then aligns the clips with scripts/mux_narration.sh into demo_narrated.mp4.
# Usage (from anywhere):  media/video/scripts/make_narration.sh
# Needs: python3 (with venv), ffmpeg, curl, about 80 MB of disk and network access ONCE (pip install and the voice
# download from the Piper voices repository). Set VOICE (default en_US-lessac-medium) to try another English voice;
# check the voice's licence in its model card before redistributing the audio.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
VOICE="${VOICE:-en_US-lessac-medium}"
WORK="${NARRATION_WORK:-$HERE/out/narration}"
VENV="$WORK/venv"; MODELS="$WORK/voices"; mkdir -p "$WORK" "$MODELS"
[ -x "$VENV/bin/python" ] || { python3 -m venv "$VENV"; "$VENV/bin/pip" install -q piper-tts; }
LANG_DIR="${VOICE%%-*}"; LANG_FAMILY="${LANG_DIR%%_*}"; NAME="${VOICE#*-}"; QUALITY="${NAME##*-}"; SPEAKER="${NAME%-*}"
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/${LANG_FAMILY}/${LANG_DIR}/${SPEAKER}/${QUALITY}"
for f in "${VOICE}.onnx" "${VOICE}.onnx.json"; do
  [ -f "$MODELS/$f" ] || curl -sSL -o "$MODELS/$f" "$BASE/$f"
done
N=$(python3 -c "import json;print(len(json.load(open('narration.json'))))")
for i in $(seq 1 "$N"); do
  python3 -c "import json;print(json.load(open('narration.json'))[$i-1]['text'])" \
    | "$VENV/bin/python" -m piper -m "$MODELS/${VOICE}.onnx" -f "$WORK/narration_${i}.wav" >/dev/null 2>&1
  echo "scene $i: $(ffprobe -v error -show_entries format=duration -of csv=p=0 "$WORK/narration_${i}.wav") s"
done
scripts/mux_narration.sh wav "$WORK" demo_narrated.mp4
