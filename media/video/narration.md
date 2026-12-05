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
| `scripts/make_narration.sh` | Offline route: synthesises the scenes with a local open-source voice and builds `demo_narrated.mp4` |
| `demo_narrated.mp4` | The result of the offline route (ready to watch) |

## 1. The timed script

18 scenes, 423 words, 2,528 characters, paced at about 140 to 150 words per minute (2.4 words
per second). Each scene starts 0.2 s after its first caption appears and ends before the next scene starts; the video
is 4:17.1 long. Numbers are spelled out so a text-to-speech voice reads them naturally. The model that
produced the answers is named on screen in the video (in the trace and on the results card), so the script says "the
model" and does not repeat its name.

| Scene | Starts at | Time available | Words | Spoken text |
|---|---|---|---|---|
| 1 | 0:00.2 | 5.0 s | 9 | Many documents. Conflicting sources. Facts that are not there. |
| 2 | 0:05.3 | 7.3 s | 16 | A typed TigerGraph graph, ten GSQL tools, and one agent loop that plans its own steps. |
| 3 | 0:12.5 | 20.6 s | 28 | This is the Round two page. We ask for Kaori Icho's Olympic titles. The agent plans, then calls installed GSQL queries on TigerGraph, and its steps appear live. |
| 4 | 0:33.1 | 15.6 s | 32 | The answer carries a status and citations: only documents a tool actually returned. Below it, every model call and every TigerGraph call is a trace step, with its query, rows and tokens. |
| 5 | 0:48.7 | 35.0 s | 47 | Now a fact that is not in the corpus: the women's four by one hundred relay at the twenty twenty-eight Games. The agent searches, finds nothing, and says so. The status is not in corpus, the answer is null, and the trace shows how hard it looked. |
| 6 | 1:23.7 | 36.3 s | 37 | A conflicting-source question. A blog posted on July twenty-fourth lists a different result from the athletics jury. Source records carry an authority class, so the signed jury decision stands, and the later blog does not override it. |
| 7 | 2:00.0 | 8.2 s | 17 | A submitted partial answer reports two sources, forty-two and forty, and says the corpus gives no reason. |
| 8 | 2:08.2 | 6.8 s | 15 | A replay re-uses the recorded model responses, with TigerGraph queried live: fifty of fifty identical. |
| 9 | 2:15.0 | 22.0 s | 32 | Switches work per question. With graph traversal off, the agent has only text search, an ablation. The page marks the run as non-default, so it is never mistaken for the submitted configuration. |
| 10 | 2:37.0 | 7.0 s | 14 | Ninety-two point eight percent on the public set, and all fifty hidden questions answered. |
| 11 | 2:44.0 | 9.1 s | 17 | On the same model and graph, GraphRAG scores seventy point five, and basic RAG twenty-nine point one. |
| 12 | 2:53.1 | 14.0 s | 32 | What we tried, and why. We compared each idea per question against controls run at the same time. Thirteen were screened. One made it in: the empty-result probe, seven percent fewer tokens. |
| 13 | 3:07.2 | 14.0 s | 25 | Not adopted for accuracy: compact tool results cost fifteen points, because the answer needed those rows. The other screened ideas showed no gain beyond noise. |
| 14 | 3:21.2 | 13.0 s | 26 | Why Round two uses more tokens. Every question runs the full loop, and each call resends the history. Questions with nothing to find cost the most. |
| 15 | 3:34.2 | 15.0 s | 31 | Two token trials, neither adopted. A direct route lost five point two accuracy points. Compression added three point four percent tokens. Both trials were confounded by failover to a second model. |
| 16 | 3:49.2 | 14.0 s | 27 | Optional, and not the default: vector search, which needs an embedding service; graph traversal off, an ablation; text tool mode; and fallback providers for live demos only. |
| 17 | 4:03.2 | 11.0 s | 13 | At a glance: what we adopted, what stays optional, and what we rejected. |
| 18 | 4:14.3 | 2.8 s | 5 | Code and traces on GitHub. |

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
| ElevenLabs free tier (elevenlabs.io) | Generate each scene, download the MP3 | The free tier has a small monthly character allowance (about 2,528 characters are needed here) and its terms on attribution and commercial use differ from paid plans |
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
media/video/scripts/make_narration.sh        # about 25 seconds after a one-time download
```

It creates a Python virtual environment, installs the open-source Piper text-to-speech (`pip install piper-tts`),
downloads one English voice (`en_US-lessac-medium`, about 63 MB, from the Piper voices repository on Hugging Face) once,
synthesises each scene from `narration.json` on your machine, and runs `scripts/mux_narration.sh` to write
`demo_narrated.mp4`. Set `VOICE=<name>` to try another Piper English voice. Work files go to `media/video/out/narration/`
(git-ignored). Check the voice's licence in its model card before you redistribute the audio.

The committed `demo_narrated.mp4` was made with this script. I did not listen to it: I checked that every clip fits
its scene slot, that the audio is present and not silent in each scene, and that it lines up with the video. Piper's
voice is a neural voice and is intelligible, but it is not a studio voice: for a final cut, a paid or hosted voice
(section 2) will sound more natural, and the offline route stays as the free fallback.
