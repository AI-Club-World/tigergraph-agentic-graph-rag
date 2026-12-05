#!/usr/bin/env bash
# Puts per-scene narration audio onto demo.mp4, each clip starting at its scene's start time.
# Usage (from media/video/):  scripts/mux_narration.sh [mp3|wav] [audio_dir] [out.mp4]
#   reads  <audio_dir>/narration_1.<ext> ... narration_N.<ext>   (N = number of scenes in narration.json)
#   writes <out.mp4>                      (default: demo_narrated.mp4; the video stream is copied, not re-encoded)
# The mix gets an 80 Hz high-pass, light compression and loudness normalisation to about -16 LUFS (two-pass, linear; limiter at -2 dBFS).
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
FILTER+="${MIX}amix=inputs=${N}:normalize=0:duration=longest,highpass=f=80,acompressor=threshold=-20dB:ratio=2.5:attack=20:release=250:makeup=2[mix]"
# pass 1: mix and measure; pass 2: linear loudness normalisation with the measured values, then a limiter
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
ffmpeg -loglevel error -y "${INPUTS[@]}" -filter_complex "$FILTER" -map "[mix]" -ac 1 -ar 48000 -t "$(ffprobe -v error -show_entries format=duration -of csv=p=0 demo.mp4)" "$TMP/mix.wav"
M=$(ffmpeg -hide_banner -i "$TMP/mix.wav" -af loudnorm=I=-16:TP=-2:LRA=7:print_format=json -f null - 2>&1 | sed -n '/^{/,/^}/p')
g() { echo "$M" | python3 -c "import sys,json;print(json.load(sys.stdin)['$1'])"; }
LN="loudnorm=I=-16:TP=-2:LRA=7:measured_I=$(g input_i):measured_TP=$(g input_tp):measured_LRA=$(g input_lra):measured_thresh=$(g input_thresh):offset=$(g target_offset):linear=true,aresample=48000,alimiter=limit=0.8:level=disabled"
ffmpeg -loglevel error -y -i demo.mp4 -i "$TMP/mix.wav" -af "$LN" -map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -shortest "$OUT"
echo "wrote $OUT"
