#!/usr/bin/env python3
"""Synthesises narration.json with Kokoro-82M (Apache-2.0, runs offline once the weights are cached).

Each scene is split into sentences; every sentence is synthesised separately, given 20 ms fades, and joined with a
short silence (0.30 s, 0.38 s after a question), so the pauses are real silences rather than punctuation. Writes
<work>/narration_<n>.wav (24 kHz mono) for scripts/mux_narration.sh.
Usage:  tts_kokoro.py <work_dir> [voice] [speed]       (defaults: af_heart, 0.85)
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline

work = Path(sys.argv[1]); work.mkdir(parents=True, exist_ok=True)
voice = sys.argv[2] if len(sys.argv) > 2 else "af_heart"
speed = float(sys.argv[3]) if len(sys.argv) > 3 else 0.85
SR = 24000
scenes = json.loads((Path(__file__).resolve().parent.parent / "narration.json").read_text())
pipe = KPipeline(lang_code=voice[0])


# words the grapheme-to-phoneme step does not know: spoken from explicit phonemes (Kokoro's [word](/ipa/) syntax);
# the narration text itself stays plain so it can be pasted into any text-to-speech site
PRON = {"Kaori": "[Kaori](/kˈɑɔɹi/)", "Icho's": "[Icho's](/ˈiʧoʊz/)", "queried": "[queried](/kwˈɪɹid/)"}


def say(text: str) -> str:
    for w, r in PRON.items():
        text = text.replace(w, r)
    return text


def trim(a: np.ndarray, thr: float = 0.004, keep_ms: int = 40) -> np.ndarray:
    """drops the silence the model puts before and after each sentence (the real pauses are added back below)"""
    idx = np.flatnonzero(np.abs(a) > thr)
    if not len(idx):
        return a
    k = int(SR * keep_ms / 1000)
    return a[max(0, idx[0] - k): idx[-1] + k]


def fade(a: np.ndarray, ms: int = 20) -> np.ndarray:
    n = int(SR * ms / 1000)
    a = a.copy()
    a[:n] *= np.linspace(0, 1, n)
    a[-n:] *= np.linspace(1, 0, n)
    return a


for s in scenes:
    sents = re.findall(r"[^.!?]+[.!?]+", s["text"]) or [s["text"]]
    parts = []
    for k, sent in enumerate(sents):
        a = np.concatenate([np.asarray(x[2]) for x in pipe(say(sent.strip()), voice=voice, speed=speed)])
        parts.append(fade(trim(a)))
        if k < len(sents) - 1:
            parts.append(np.zeros(int(SR * (0.38 if sent.strip().endswith("?") else 0.30))))
    audio = np.concatenate(parts)
    sf.write(work / f"narration_{s['n']}.wav", audio, SR)
    print(f"scene {s['n']}: {len(audio) / SR:.1f} s (slot {s['slot_s']} s)")
