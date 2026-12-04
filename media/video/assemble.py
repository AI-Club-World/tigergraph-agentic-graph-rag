#!/usr/bin/env python3
"""Turns out/demo.webm + out/timeline.json (written by record_demo.mjs) into demo.mp4 and captions.srt.

The stretches listed in timeline.json "speedups" (waiting for live commands) are played faster (setpts); every such
stretch is named in its caption ("sped up xN"). Caption times are remapped to the shortened video.
Usage (repository root): python3 media/video/assemble.py
"""
import json
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
tl = json.loads((here / "out" / "timeline.json").read_text())
total, cues, speed = tl["total_s"], tl["cues"], sorted(tl.get("speedups", []), key=lambda s: s["start"])

# cut points: (start, end, factor) covering [0, total]
segs, t = [], 0.0
for s in speed:
    if s["start"] > t:
        segs.append((t, s["start"], 1.0))
    segs.append((s["start"], s["end"], float(s["factor"])))
    t = s["end"]
if total > t:
    segs.append((t, total, 1.0))


def remap(x: float) -> float:
    out = 0.0
    for a, b, f in segs:
        if x >= b:
            out += (b - a) / f
        elif x > a:
            return out + (x - a) / f
        else:
            break
    return out


parts, labels = [], []
for i, (a, b, f) in enumerate(segs):
    parts.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=(PTS-STARTPTS)/{f}[v{i}]")
    labels.append(f"[v{i}]")
filt = ";".join(parts) + f";{''.join(labels)}concat=n={len(segs)}:v=1:a=0,scale=1280:720,format=yuv420p[out]"
out_len = remap(total)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(here / "out" / "demo.webm"), "-filter_complex", filt,
                "-map", "[out]", "-t", f"{out_len:.2f}", "-c:v", "libx264", "-preset", "slow", "-crf", "26",
                "-movflags", "+faststart", "-an", str(here / "demo.mp4")], check=True)


def ts(s: float) -> str:
    ms = round(s * 1000)
    p = lambda n, w=2: str(n).zfill(w)
    return f"{p(ms // 3600000)}:{p(ms // 60000 % 60)}:{p(ms // 1000 % 60)},{p(ms % 1000, 3)}"


srt = []
mapped = []
for i, c in enumerate(cues, 1):
    a, b = remap(c["start"]), remap(c["end"])
    srt.append(f"{i}\n{ts(a)} --> {ts(b)}\n{c['text']}\n")
    mapped.append({"start": a, "end": b, "text": c["text"]})
(here / "captions.srt").write_text("\n".join(srt))
(here / "out" / "timeline_final.json").write_text(json.dumps({"length_s": out_len, "cues": mapped}, indent=2))
print(f"demo.mp4: {out_len:.1f} s, {len(cues)} captions, {len(speed)} sped-up stretches")
