# Voice narration for the demo video

The video has captions and no sound. This file gives you the spoken script, timed to the video, and three ways to
add a voice with free tools: a free text-to-speech website, a free editor, or a fully offline script that is already
in this folder. Files used here:

| File | What it is |
|---|---|
| `narration.md` | This page: the timed script, the instructions, the commands |
| `narration.txt` | The plain text only, one block per scene, ready to paste into a text-to-speech site |
| `narration.json` | The same scenes with their start times in seconds (read by the scripts) |
| `scripts/mux_narration.sh` | Puts per-scene audio files on the video at the right times (ffmpeg) |
| `scripts/make_narration.sh` | Offline route: synthesises the scenes with the local open-weights voice Kokoro and builds `demo_narrated.mp4` (`scripts/tts_kokoro.py` does the synthesis) |
| `samples/` | The same scene in the old Piper voice and in Kokoro, for comparison |
| `demo_narrated.mp4` | The result of the offline route (ready to watch) |

## 1. The timed script

18 scenes, 468 words, 2,771 characters, paced at about 140 to 150 words per minute (2.4 words
per second). Each scene starts 0.2 s after its first caption appears and ends before the next scene starts; the video
is 4:25.4 long. The text is written to be spoken: short sentences, contractions, numbers and symbols spelled out as a presenter would say them. In the offline route a pause of 0.3 s is inserted between sentences, and where a scene needs more time than the recorded card gives it, the card's last frame is held (the voice is never sped up), which is why some slots are longer than the recorded ones. The model that
produced the answers is named on screen in the video (in the trace and on the results card), so the script says "the
model" and does not repeat its name.

| Scene | Starts at | Time available | Words | Spoken text |
|---|---|---|---|---|
| 1 | 0:00.2 | 5.8 s | 12 | Lots of documents. Sources that disagree. And facts that simply aren't there. |
| 2 | 0:06.0 | 7.3 s | 18 | So we built a typed TigerGraph graph, with ten GSQL tools. One agent loop plans its own steps. |
| 3 | 0:13.3 | 20.6 s | 31 | This is the Round Two page. Let's ask for Kaori Icho's Olympic titles. The agent plans, then calls installed GSQL queries on TigerGraph, and you can watch each step appear live. |
| 4 | 0:33.9 | 15.6 s | 35 | The answer comes with a status and citations. Only documents a tool actually returned. Below it, every model call and every TigerGraph call is a trace step, with its query, its rows, and its tokens. |
| 5 | 0:49.5 | 35.0 s | 48 | Now, a fact that isn't in the corpus. Who won the women's four by one hundred relay at the twenty twenty-eight Games? The agent searches, finds nothing, and says so. The status is not in corpus, the answer is null, and the trace shows how hard it looked. |
| 6 | 1:24.5 | 36.3 s | 37 | Next, a conflict. A blog posted on July twenty-fourth lists a different result from the athletics jury. But source records carry an authority class. So the signed jury decision stands, and the later blog doesn't override it. |
| 7 | 2:00.8 | 8.2 s | 17 | Here's a submitted partial answer. Two sources disagree, forty-two against forty, and the corpus gives no reason. |
| 8 | 2:09.0 | 8.7 s | 16 | A replay reuses the recorded model responses, with TigerGraph queried live. Fifty of fifty answers, identical. |
| 9 | 2:17.7 | 22.0 s | 33 | Switches work per question. With graph traversal off, the agent only has text search. That's an ablation, and the page marks the run as non-default, so it's never mistaken for the submitted configuration. |
| 10 | 2:39.7 | 7.6 s | 19 | The submitted run scores ninety-two point eight percent on the public set. And all fifty hidden questions are answered. |
| 11 | 2:47.3 | 9.1 s | 17 | On the same model and graph, GraphRAG scores seventy point five percent. Basic RAG, twenty-nine point one. |
| 12 | 2:56.4 | 18.3 s | 44 | So, what did we try, and why? Identical code varies by several points, so we compared every idea per question, against controls run at the same time. We screened thirteen ideas. One made it in: the empty-result probe, with about seven percent fewer tokens. |
| 13 | 3:14.7 | 14.0 s | 23 | Not everything worked. Compact tool results cost fifteen points, because the answer needed those rows. The other ideas showed no gain beyond noise. |
| 14 | 3:28.7 | 13.0 s | 27 | Why does Round Two use more tokens? Every question runs the full loop, and each call resends the history. Questions with nothing to find cost the most. |
| 15 | 3:41.7 | 15.1 s | 37 | We also ran two token trials, and adopted neither. A direct route lost five point two accuracy points. Compression added three point four percent tokens. Both trials were confounded, because calls failed over to a second model. |
| 16 | 3:56.8 | 14.7 s | 35 | Some things stay optional. Vector search needs an embedding service. Graph traversal off is an ablation. Text tool mode is for models without native tool calls. And the fallback providers are for live demos only. |
| 17 | 4:11.6 | 11.0 s | 13 | At a glance: what we adopted, what stays optional, and what we rejected. |
| 18 | 4:22.6 | 2.8 s | 6 | Code and traces are on GitHub. |

Scene 1 covers the title card, scene 2 the architecture, scenes 3 to 9 the web page, scenes 10 and 11 the results and the
baselines, scenes 12 to 17 the "What we tried, and why" cards and scene 18 the end card.

## 2. Add a voice with a free text-to-speech website

1. Open `narration.txt`. Each scene is a short block headed "Scene n".
2. In a free text-to-speech tool, choose an English voice at a normal speaking rate and paste **one scene at a time**
   (the clips must stay separate so they can be placed at their start times). Download each as `narration_1.mp3`,
   `narration_2.mp3`, ... `narration_12.mp3`, in scene order, into one folder.
3. Listen to each clip: if a clip is longer than the "Time available" in the table above, lower the speaking rate's
   slowness or shorten the sentence; `scripts/mux_narration.sh` prints a warning when a clip runs into the next scene.
4. Put the clips on the video with `scripts/mux_narration.sh` (section 4) or in a free editor (section 3).

Tools you can use (all of them have free plans or free tiers; their limits and licence terms change, so **check the
site's current terms before you rely on a limit or publish the audio**):

| Tool | How it is used here | Things to check |
|---|---|---|
| TTSMaker (ttsmaker.com), free web tool | Paste a scene, pick an English voice, download the MP3 | Characters allowed per request and per day; whether the licence allows your use and whether it asks for credit |
| Microsoft Clipchamp (clipchamp.com), free editor | Its editor has a text-to-speech feature: add a text-to-speech item, paste a scene, pick a voice; it can also place the clips on the timeline | Which voices and export resolution your plan includes; sign-in is needed |
| ElevenLabs free tier (elevenlabs.io) | Generate each scene, download the MP3 | The free tier has a small monthly character allowance (about 2,771 characters are needed here) and its terms on attribution and commercial use differ from paid plans |
| Canva free plan (canva.com) | Its text-to-speech or voiceover features, where your plan offers them, can produce each scene's audio | Whether the feature is available on the free plan and any limits on audio length |

## 3. Align the audio in a free editor

Import `demo.mp4` and the `narration_<n>` files, put each clip on the audio track at the start time in the table (for
example scene 3 at 0:12.5), and export at 1280x720.

- Clipchamp (free in the browser): drag the clips under the video and nudge them to their start times.
- CapCut (free desktop and mobile app): add audio, then move each clip; check the export options of your plan.
- Shotcut (free, open source): add an audio track, place each clip at its time with the timeline's position field.

## 4. Align the audio with one ffmpeg command

With the clips in a folder (`narration_1.mp3` ... `narration_12.mp3`), from `media/video/`:

```bash
scripts/mux_narration.sh mp3 /path/to/your/clips demo_narrated.mp4      # use "wav" instead of "mp3" for WAV files
```

The script reads `narration.json`, delays each clip to its scene start with `adelay`, mixes them and copies the
video stream unchanged. The exact filter it builds is, for the first three clips (it generates all 12):

```bash
ffmpeg -y -i demo.mp4 -i narration_1.mp3 -i narration_2.mp3 -i narration_3.mp3 \
  -filter_complex "[1:a]adelay=START1|START1,apad[a1];[2:a]adelay=START2|START2,apad[a2];[3:a]adelay=START3|START3,apad[a3];\
[a1][a2][a3]amix=inputs=3:normalize=0:duration=longest,alimiter=limit=0.95[aout]" \
  -map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 128k -shortest demo_narrated.mp4
```

where `STARTn` is the scene's start time in milliseconds (`start` in `narration.json` times 1000; for example scene 3
starts at 12.54 s, so `adelay=12540|12540`). ffmpeg and ffprobe must be installed.

## 5. Fully offline route (no account, no upload)

```bash
media/video/scripts/make_narration.sh        # a few minutes on CPU after a one-time download
```

It creates a Python virtual environment, installs the open-weights neural voice **Kokoro-82M** (Apache-2.0;
`pip install kokoro soundfile`, with a bundled eSpeak NG loader for unknown words; PyTorch makes the environment about
2 GB, the voice weights about 330 MB come from Hugging Face on first use), and synthesises `narration.json` sentence by
sentence on your machine (`scripts/tts_kokoro.py`): each sentence has 20 ms fades and is followed by 0.3 s of silence
(0.38 s after a question). A few words the pronunciation step does not know (Kaori, Icho, queried) are spoken from
explicit phonemes, in that script only. Where a scene needs more time than its card gives it, the card's last frame is
held (`out/holds.json`, applied by `assemble.py`; the voice is never sped up). `scripts/mux_narration.sh` then places
each scene at its start time and applies an 80 Hz high-pass, light compression and loudness normalisation to about
-16 LUFS, and writes `demo_narrated.mp4`. Settings: `VOICE` (default `af_heart`; also try `af_bella`, `am_michael`,
`bm_george`), `SPEED` (default 0.85, about 145 words per minute), `NARRATION_WORK` (reuse a venv and cache). Work files
go to `media/video/out/narration/` (git-ignored). `ENGINE=piper` runs the older Piper voice instead, as a fallback.
`samples/` has the same scene in the old Piper voice and in Kokoro (the texts differ: the Piper clips use the earlier,
written-style narration), with the same polish applied.

The committed `demo_narrated.mp4` was made with this script, voice `af_heart`. I did not listen to it: I checked that
every clip fits its scene slot, that nothing clips (true peak -1.9 dBFS), the integrated loudness (-16.2 LUFS)
and that the audio lines up with the video. The voice is a neural voice and clearly smoother than Piper's, but not a
studio voice: for a final cut, a paid or hosted voice (section 2) will sound more natural.
