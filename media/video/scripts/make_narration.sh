#!/usr/bin/env bash
# Fully offline narration. Synthesises narration.json with Kokoro-82M (Apache-2.0 open-weights neural voice, local, no
# account, no upload), sentence by sentence with real pauses, fits each scene to its slot by holding the last frame of
# still cards (the voice is never sped up), and mixes it into demo_narrated.mp4 with scripts/mux_narration.sh
# (80 Hz high-pass, light compression, loudness normalised to about -16 LUFS).
# Usage (from anywhere):  media/video/scripts/make_narration.sh
# Needs: python3 (with venv), ffmpeg, about 2 GB of disk (PyTorch) and network access ONCE (pip install; the voice
# weights, about 330 MB, from Hugging Face). Set VOICE (default af_heart; try af_bella, am_michael, bm_george) and SPEED
# (default 0.85, about 145 words per minute). Set NARRATION_WORK to reuse a venv and the voice cache.
# ENGINE=piper uses the older, more robotic Piper voice instead (fallback; no hold-fitting, see narration.md).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"
VOICE="${VOICE:-af_heart}"; SPEED="${SPEED:-0.85}"
WORK="${NARRATION_WORK:-$HERE/out/narration}"
VENV="$WORK/venv"; mkdir -p "$WORK"
if [ "${ENGINE:-kokoro}" = piper ]; then
  PV="${VOICE_PIPER:-en_US-lessac-medium}"; MODELS="$WORK/voices"; mkdir -p "$MODELS"
  [ -x "$WORK/pvenv/bin/python" ] || { python3 -m venv "$WORK/pvenv"; "$WORK/pvenv/bin/pip" install -q piper-tts; }
  for f in "$PV.onnx" "$PV.onnx.json"; do
    [ -f "$MODELS/$f" ] || curl -sSL -o "$MODELS/$f" "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/${PV#en_US-}/$f" 2>/dev/null || true
  done
  echo "Piper route: download the voice files into $MODELS by hand if the automatic download failed" >&2
  N=$(python3 -c "import json;print(len(json.load(open('narration.json'))))")
  for i in $(seq 1 "$N"); do
    python3 -c "import json;print(json.load(open('narration.json'))[$i-1]['text'])" \
      | "$WORK/pvenv/bin/python" -m piper -m "$MODELS/$PV.onnx" -f "$WORK/narration_${i}.wav" >/dev/null 2>&1
  done
  scripts/mux_narration.sh wav "$WORK" demo_narrated.mp4
  exit 0
fi
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q --only-binary=:all: kokoro soundfile espeakng-loader phonemizer-fork
fi
rm -f out/holds.json
python3 assemble.py                                  # video without holds, so the scene slots are the recorded ones
python3 build_narration.py                           # narration.json from those caption times
"$VENV/bin/python" scripts/tts_kokoro.py "$WORK" "$VOICE" "$SPEED"
python3 build_narration.py --fit "$WORK"             # hold the last frame of a card where its scene needs more time
python3 assemble.py                                  # video and captions.srt with the holds
python3 build_narration.py                           # final start times, narration.md table input
scripts/mux_narration.sh wav "$WORK" demo_narrated.mp4
