#!/usr/bin/env python3
"""Builds demo.mp4 and captions.srt from the recordings in out/.

Inputs: out/demo.webm + out/timeline.json (record_demo.mjs: the UI scenes, results and baselines cards) and
out/cards.webm + out/cards_timeline.json (record_cards.mjs: "What we tried, and why" cards and the end card). The second
recording is appended to the first and its caption times are shifted by the length of the first.
Usage (repository root): python3 media/video/assemble.py
"""
import json
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
out = here / "out"

parts = [("demo.webm", "timeline.json"), ("cards.webm", "cards_timeline.json")]
videos, cues, offset = [], [], 0.0
for vid, tl in parts:
    d = json.loads((out / tl).read_text())
    videos.append((out / vid, d["total_s"]))
    cues += [{"start": c["start"] + offset, "end": c["end"] + offset, "text": c["text"]} for c in d["cues"]]
    offset += d["total_s"]
length = offset

# out/holds.json (written by build_narration.py --fit): {cue index: extra seconds}. The last frame of that caption is held
# so the narration of the scene fits without being sped up. Only cards and still pages are held (their last frame is static).
holds_file = out / "holds.json"
holds = {int(k): v for k, v in json.loads(holds_file.read_text()).items()} if holds_file.exists() else {}
shift = 0.0
for i, c in enumerate(cues):
    c["start"] += shift
    c["end"] += shift
    if i in holds:
        shift += holds[i]
        c["end"] += holds[i]
length += shift

inputs = []
for v, _ in videos:
    inputs += ["-i", str(v)]
filt = "".join(f"[{i}:v]scale=1280:720,setpts=PTS-STARTPTS[v{i}];" for i in range(len(videos)))
filt += "".join(f"[v{i}]" for i in range(len(videos))) + f"concat=n={len(videos)}:v=1:a=0[cat];"
# pieces of the concatenated recording, with a frozen last frame inserted at every hold
raw_cues = []
points, off = [], 0.0
for vid, tl in parts:
    d = json.loads((out / tl).read_text())
    raw_cues += [off + c["end"] for c in d["cues"]]
    off += d["total_s"]
for idx, h in sorted(holds.items()):
    points.append((raw_cues[idx], h))
pieces, prev = [], 0.0
for t, h in points:
    pieces.append(("run", prev, t))
    pieces.append(("hold", t, h))
    prev = t
pieces.append(("run", prev, None))
filt += f"[cat]split={len(pieces)}" + "".join(f"[s{i}]" for i in range(len(pieces))) + ";"
labels = []
for i, (kind, a, b) in enumerate(pieces):
    if kind == "run":
        end = "" if b is None else f":end={b:.3f}"
        filt += f"[s{i}]trim=start={a:.3f}{end},setpts=PTS-STARTPTS[p{i}];"
    else:
        filt += f"[s{i}]trim=start={a - 0.05:.3f}:end={a:.3f},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={b:.3f}[p{i}];"
    labels.append(f"[p{i}]")
filt += "".join(labels) + f"concat=n={len(pieces)}:v=1:a=0,format=yuv420p[out]"
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", filt, "-map", "[out]",
                "-t", f"{length:.2f}", "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-movflags", "+faststart",
                "-an", str(here / "demo.mp4")], check=True)


def ts(s: float) -> str:
    ms = round(s * 1000)
    p = lambda n, w=2: str(n).zfill(w)
    return f"{p(ms // 3600000)}:{p(ms // 60000 % 60)}:{p(ms // 1000 % 60)},{p(ms % 1000, 3)}"


(here / "captions.srt").write_text("\n".join(
    f"{i}\n{ts(c['start'])} --> {ts(c['end'])}\n{c['text']}\n" for i, c in enumerate(cues, 1)))
(out / "timeline_final.json").write_text(json.dumps({"length_s": length, "cues": cues}, indent=2))
print(f"demo.mp4: {length:.1f} s, {len(cues)} captions")
