#!/usr/bin/env bash
# Puts per-scene narration audio onto demo.mp4, each clip starting at its scene's start time.
# Usage (from media/video/):  scripts/mux_narration.sh [mp3|wav] [audio_dir] [out.mp4]
#   reads  <audio_dir>/narration_1.<ext> ... narration_N.<ext>   (N = number of scenes in narration.json)
#   writes <out.mp4>                      (default: demo_narrated.mp4; the video stream is copied, not re-encoded)
# Needs ffmpeg, ffprobe and python3. No clip may run into the next scene: the script warns when one does.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
EXT="${1:-mp3}"; DIR="${2:-.}"; OUT="${3:-demo_narrated.mp4}"
command -v ffmpeg >/dev/null || { echo "ffmpeg is required" >&2; exit 1; }
N=$(python3 -c "import json;print(len(json.load(open('narration.json'))))")
INPUTS=(-i demo.mp4); FILTER=""; MIX=""
for i in $(seq 1 "$N"); do
  f="$DIR/narration_${i}.${EXT}"
  [ -f "$f" ] || { echo "missing $f" >&2; exit 1; }
  START_MS=$(python3 -c "import json;print(int(round(json.load(open('narration.json'))[$i-1]['start']*1000)))")
  END_S=$(python3 -c "import json;d=json.load(open('narration.json'));print(d[$i]['start'] if $i<len(d) else 1e9)")
  LEN_S=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")
  python3 - "$i" "$START_MS" "$LEN_S" "$END_S" <<'PY'
import sys
i, start_ms, length, nxt = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
if start_ms / 1000 + length > nxt + 0.05:
    print(f"warning: scene {i} narration ({length:.1f} s from {start_ms/1000:.1f} s) runs into the next scene at {nxt:.1f} s; shorten the text or speed the clip up", file=sys.stderr)
PY
  INPUTS+=(-i "$f")
  FILTER+="[${i}:a]adelay=${START_MS}|${START_MS},apad[a${i}];"
  MIX+="[a${i}]"
done
FILTER+="${MIX}amix=inputs=${N}:normalize=0:duration=longest,alimiter=limit=0.95[aout]"
ffmpeg -loglevel error -y "${INPUTS[@]}" -filter_complex "$FILTER" -map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 128k -shortest "$OUT"
echo "wrote $OUT"
