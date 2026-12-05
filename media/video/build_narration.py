#!/usr/bin/env python3
"""Builds narration.json, narration.txt and the timed script table in narration.md from the final caption times.

The scene texts live here, so the three files cannot drift apart. A scene starts 0.2 s after its first caption and
must end before the next scene starts: the check below uses 2.4 words per second (about 145 words per minute, the
pace of the offline voice) plus 0.4 s of margin. Run it after assemble.py:   python3 media/video/build_narration.py
"""
import json
import re
from pathlib import Path

here = Path(__file__).resolve().parent
cues = json.loads((here / "out" / "timeline_final.json").read_text())
length = cues["length_s"]
cues = cues["cues"]

# (caption cue indexes, spoken text). Numbers are spelled out for the text-to-speech voice.
SCENES = [
    ([0], "Many documents. Conflicting sources. Facts that are not there."),
    ([1], "A typed TigerGraph graph, ten GSQL tools, and one agent loop that plans its own steps."),
    ([2, 3], "This is the Round two page. We ask for Kaori Icho's Olympic titles. The agent plans, then calls installed "
             "GSQL queries on TigerGraph, and its steps appear live."),
    ([4, 5], "The answer carries a status and citations: only documents a tool actually returned. Below it, every model "
             "call and every TigerGraph call is a trace step, with its query, rows and tokens."),
    ([6, 7], "Now a fact that is not in the corpus: the women's four by one hundred relay at the twenty twenty-eight Games. "
             "The agent searches, finds nothing, and says so. The status is not in corpus, the answer is null, and the "
             "trace shows how hard it looked."),
    ([8, 9], "A conflicting-source question. A blog posted on July twenty-fourth lists a different result from the "
             "athletics jury. Source records carry an authority class, so the signed jury decision stands, and the later "
             "blog does not override it."),
    ([10], "A submitted partial answer reports two sources, forty-two and forty, and says the corpus gives no reason."),
    ([11], "A replay re-uses the recorded model responses, with TigerGraph queried live: fifty of fifty identical."),
    ([12, 13], "Switches work per question. With graph traversal off, the agent has only text search, an ablation. The "
               "page marks the run as non-default, so it is never mistaken for the submitted configuration."),
    ([14], "Ninety-two point eight percent on the public set, and all fifty hidden questions answered."),
    ([15], "On the same model and graph, GraphRAG scores seventy point five, and basic RAG twenty-nine point one."),
    ([16], "What we tried, and why. We compared each idea per question against controls run at the same time. Thirteen were "
           "screened. One made it in: the empty-result probe, seven percent fewer tokens."),
    ([17], "Not adopted for accuracy: compact tool results cost fifteen points, because the answer needed those rows. "
           "The other screened ideas showed no gain beyond noise."),
    ([18], "Why Round two uses more tokens. Every question runs the full loop, and each call resends the history. "
           "Questions with nothing to find cost the most."),
    ([19], "Two token trials, neither adopted. A direct route lost five point two accuracy points. Compression added "
           "three point four percent tokens. Both trials were confounded by failover to a second model."),
    ([20], "Optional, and not the default: vector search, which needs an embedding service; graph traversal off, an "
           "ablation; text tool mode; and fallback providers for live demos only."),
    ([21], "At a glance: what we adopted, what stays optional, and what we rejected."),
    ([], "Code and traces on GitHub."),
]

LEAD = 0.2
scenes, problems = [], []
for n, (idx, text) in enumerate(SCENES, 1):
    start = cues[idx[0]]["start"] + LEAD if idx else cues[-1]["end"] + LEAD
    scenes.append({"n": n, "start": round(start, 2), "text": text, "captions": [cues[i]["text"] for i in idx]})
for i, s in enumerate(scenes):
    end = scenes[i + 1]["start"] if i + 1 < len(scenes) else length
    words = len(re.findall(r"\S+", s["text"]))
    need = words / 2.4 + 0.4
    s["slot_s"] = round(end - s["start"], 1)
    s["words"] = words
    if need > end - s["start"]:
        problems.append(f"scene {s['n']}: about {need:.1f} s of speech for a {end - s['start']:.1f} s slot")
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
print("\n".join(problems) or "every scene fits its slot")
