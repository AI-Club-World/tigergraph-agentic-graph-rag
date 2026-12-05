#!/usr/bin/env python3
"""Builds narration.json, narration.txt and the timed script table in narration.md from the final caption times.

The scene texts live here, so the three files cannot drift apart. A scene starts 0.2 s after its first caption and
must end before the next scene starts: the check below uses 2.4 words per second (about 145 words per minute, the
pace of the offline voice) plus 0.4 s of margin. Run it after assemble.py:   python3 media/video/build_narration.py
"""
import json
import re
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
cues = json.loads((here / "out" / "timeline_final.json").read_text())
length = cues["length_s"]
cues = cues["cues"]

# (caption cue indexes, spoken text). Numbers are spelled out for the text-to-speech voice.
SCENES = [
    ([0], "Lots of documents. Sources that disagree. And facts that simply aren't there."),
    ([1], "So we built a typed TigerGraph graph, with ten GSQL tools. One agent loop plans its own steps."),
    ([2, 3], "This is the Round Two page. Let's ask for Kaori Icho's Olympic titles. The agent plans, then calls installed "
             "GSQL queries on TigerGraph, and you can watch each step appear live."),
    ([4, 5], "The answer comes with a status and citations. Only documents a tool actually returned. Below it, every model "
             "call and every TigerGraph call is a trace step, with its query, its rows, and its tokens."),
    ([6, 7], "Now, a fact that isn't in the corpus. Who won the women's four by one hundred relay at the twenty twenty-eight "
             "Games? The agent searches, finds nothing, and says so. The status is not in corpus, the answer is null, and "
             "the trace shows how hard it looked."),
    ([8, 9], "Next, a conflict. A blog posted on July twenty-fourth lists a different result from the athletics jury. But "
             "source records carry an authority class. So the signed jury decision stands, and the later blog doesn't "
             "override it."),
    ([10], "Here's a submitted partial answer. Two sources disagree, forty-two against forty, and the corpus gives no reason."),
    ([11], "A replay reuses the recorded model responses, with TigerGraph queried live. Fifty of fifty answers, identical."),
    ([12, 13], "Switches work per question. With graph traversal off, the agent only has text search. That's an ablation, "
               "and the page marks the run as non-default, so it's never mistaken for the submitted configuration."),
    ([14], "The submitted run scores ninety-two point eight percent on the public set. And all fifty hidden questions are answered."),
    ([15], "On the same model and graph, GraphRAG scores seventy point five percent. Basic RAG, twenty-nine point one."),
    ([16], "So, what did we try, and why? Identical code varies by several points, so we compared every idea per question, "
           "against controls run at the same time. We screened thirteen ideas. One made it in: the empty-result probe, "
           "with about seven percent fewer tokens."),
    ([17], "Not everything worked. Compact tool results cost fifteen points, because the answer needed those rows. "
           "The other ideas showed no gain beyond noise."),
    ([18], "Why does Round Two use more tokens? Every question runs the full loop, and each call resends the history. "
           "Questions with nothing to find cost the most."),
    ([19], "We also ran two token trials, and adopted neither. A direct route lost five point two accuracy points. "
           "Compression added three point four percent tokens. Both trials were confounded, because calls failed over to "
           "a second model."),
    ([20], "Some things stay optional. Vector search needs an embedding service. Graph traversal off is an ablation. "
           "Text tool mode is for models without native tool calls. And the fallback providers are for live demos only."),
    ([21], "At a glance: what we adopted, what stays optional, and what we rejected."),
    ([], "Code and traces are on GitHub."),
]

LEAD = 0.2
scenes, problems = [], []
for n, (idx, text) in enumerate(SCENES, 1):
    start = cues[idx[0]]["start"] + LEAD if idx else cues[-1]["end"] + LEAD
    scenes.append({"n": n, "start": round(start, 2), "text": text, "captions": [cues[i]["text"] for i in idx]})
for i, s in enumerate(scenes):
    end = scenes[i + 1]["start"] if i + 1 < len(scenes) else length
    words = len(re.findall(r"\S+", s["text"]))
    sentences = len(re.findall(r"[.!?](?:\s|$)", s["text"]))
    need = words / 2.4 + 0.3 * (sentences - 1) + 0.4
    s["slot_s"] = round(end - s["start"], 1)
    s["words"] = words
    if not (here / "out" / "holds.json").exists() and need > end - s["start"]:
        problems.append(f"scene {s['n']}: about {need:.1f} s of speech for a {end - s['start']:.1f} s slot")
# --fit <wav_dir>: measure the synthesised clips and write out/holds.json (extra seconds to hold the last frame of the
# scene's last caption, so a scene never has to be spoken faster). assemble.py applies it; then run this script again.
if "--fit" in sys.argv:
    wav_dir = Path(sys.argv[sys.argv.index("--fit") + 1])
    holds = {}
    for i, sc in enumerate(scenes):
        length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                                "csv=p=0", str(wav_dir / f"narration_{sc['n']}.wav")]))
        end = scenes[i + 1]["start"] if i + 1 < len(scenes) else cues[-1]["end"] + 3.0
        need = length + 0.35
        extra = need - (end - sc["start"])
        if extra > 0 and SCENES[i][0]:
            holds[str(SCENES[i][0][-1])] = round(extra, 2)
        elif extra > 0:
            print(f"scene {sc['n']} (end card) needs {extra:.1f} s more")
    (here / "out" / "holds.json").write_text(json.dumps(holds, indent=2))
    print(f"holds written for {len(holds)} scene(s): {holds}")
    raise SystemExit(0)
(here / "narration.json").write_text(json.dumps(scenes, indent=2, ensure_ascii=False))
(here / "narration.txt").write_text("\n\n".join(f"Scene {s['n']}\n{s['text']}" for s in scenes) + "\n", encoding="utf-8")


def t(x: float) -> str:
    return f"{int(x // 60)}:{x % 60:04.1f}"


rows = "\n".join(
    f"| {s['n']} | {t(s['start'])} | {s['slot_s']} s | {s['words']} | {s['text']} |" for s in scenes)
total_words = sum(s["words"] for s in scenes)
total_chars = sum(len(s["text"]) for s in scenes)
(here / "out" / "narration_table.md").write_text(rows + "\n")
(here / "out" / "narration_stats.json").write_text(json.dumps(
    {"scenes": len(scenes), "words": total_words, "chars": total_chars, "length_s": length, "problems": problems}))
print(f"{len(scenes)} scenes, {total_words} words, {total_chars} characters, video {length:.1f} s")
print("\n".join(problems) or "every scene fits its slot (or the card is held for the measured clip: out/holds.json)")
