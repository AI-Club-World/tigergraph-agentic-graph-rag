#!/usr/bin/env python3
"""Turns out/demo.webm + out/timeline.json (written by record_demo.mjs) into demo.mp4 and captions.srt.

Optionally cuts scenes out of the recording: --drop-cues REGEX removes every caption whose text matches, together
with the stretch of video it covers (adjacent matching captions form one cut). Caption times are remapped to the
shortened video. Example, as used for the committed video, which was recorded with a command-line segment that was
later removed:   python3 media/video/assemble.py --drop-cues '^Run it|^The replay matches'
Usage (repository root): python3 media/video/assemble.py [--drop-cues REGEX]
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--drop-cues", default=None, help="regex: captions (and the video they cover) to cut out")
args = ap.parse_args()

tl = json.loads((here / "out" / "timeline.json").read_text())
total, cues = tl["total_s"], tl["cues"]

# cut ranges (merged runs of matching captions), then the kept segments between them
cuts = []
if args.drop_cues:
    rx = re.compile(args.drop_cues)
    for c in cues:
        if rx.search(c["text"]):
            if cuts and abs(cuts[-1][1] - c["start"]) < 0.05:
                cuts[-1][1] = c["end"]
            else:
                cuts.append([c["start"], c["end"]])
kept, t = [], 0.0
for a, b in cuts:
    if a > t:
        kept.append((t, a))
    t = b
if total > t:
    kept.append((t, total))


def remap(x: float) -> float:
    out = 0.0
    for a, b in kept:
        if x >= b:
            out += b - a
        elif x > a:
            return out + (x - a)
        else:
            break
    return out


parts = [f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]" for i, (a, b) in enumerate(kept)]
filt = ";".join(parts) + f";{''.join(f'[v{i}]' for i in range(len(kept)))}concat=n={len(kept)}:v=1:a=0,scale=1280:720,format=yuv420p[out]"
out_len = remap(total)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(here / "out" / "demo.webm"), "-filter_complex", filt,
                "-map", "[out]", "-t", f"{out_len:.2f}", "-c:v", "libx264", "-preset", "slow", "-crf", "26",
                "-movflags", "+faststart", "-an", str(here / "demo.mp4")], check=True)


def inside_cut(c) -> bool:
    return any(a - 0.05 <= c["start"] and c["end"] <= b + 0.05 for a, b in cuts)


def ts(s: float) -> str:
    ms = round(s * 1000)
    p = lambda n, w=2: str(n).zfill(w)
    return f"{p(ms // 3600000)}:{p(ms // 60000 % 60)}:{p(ms // 1000 % 60)},{p(ms % 1000, 3)}"


mapped = [{"start": remap(c["start"]), "end": remap(c["end"]), "text": c["text"]} for c in cues if not inside_cut(c)]
(here / "captions.srt").write_text("\n".join(
    f"{i}\n{ts(c['start'])} --> {ts(c['end'])}\n{c['text']}\n" for i, c in enumerate(mapped, 1)))
(here / "out" / "timeline_final.json").write_text(json.dumps({"length_s": out_len, "cues": mapped}, indent=2))
print(f"demo.mp4: {out_len:.1f} s, {len(mapped)} captions, {len(cuts)} scene cut(s) removed")
