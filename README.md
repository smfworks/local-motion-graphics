# Local Motion Graphics

**Make narrated motion-graphics videos entirely on your own hardware — no cloud services, no subscriptions, no per-frame fees.**

![hero](assets/hero.png)

You know those slick explainer videos — glowing text, animated diagrams, a calm narrator walking you through an idea? Usually making one means a pile of paid services: a cloud text-to-speech API, a render farm, editing software, a subscription to each. This repo is a recipe for making the same kind of video with **machines you already own**.

An AI agent (like [Hermes Agent](https://hermes-agent.nousresearch.com)) does the whole job:

1. **Writes the script** — a short narration, split into scenes.
2. **Voices it locally** — a speech engine running on your own GPU reads each scene aloud. (In our reference build that's [Fish Audio Drama 3](https://fish.audio) on a second machine.)
3. **Draws every frame** — the agent writes a small Python program that renders each scene as images, one frame at a time, with neon-glow motion-graphics styling.
4. **Mixes the audio** — narration is levelled and placed on a timeline, over a soft synthesized music bed that ducks under the voice.
5. **Stitches it together** — `ffmpeg` turns the frames and audio into one MP4.

The result is a finished video file — 1080p, ~90 seconds, ready to post. And because the agent wrote the code *as it went*, the video can honestly say: *this video was made by the very pipeline it describes.*

## What you need

- **A computer with a NVIDIA GPU** (the reference build used two [NVIDIA DGX Spark](https://www.nvidia.com/en-us/products/workstations/dgx-spark/) boxes — one for the AI model, one for the voice — but one strong machine works too; the renderer itself runs on almost anything).
- **A local speech engine.** The recipe is written for Fish Audio Drama 3 served over its simple HTTP API (any FastAPI-style "takes" endpoint works — see [docs/fish-audio-api.md](docs/fish-audio-api.md)). Any TTS server will do; you'd adapt one small script.
- **Python 3** with `Pillow` and `numpy`, plus **ffmpeg**. That's it — no manim, no After Effects, no cloud accounts.
- **An AI agent** to run the recipe for you (optional but that's the point — point Hermes, Claude Code, or any coding agent at [AGENT.md](AGENT.md) and let it work).

## Quick start (for humans)

```bash
git clone https://github.com/smfworks/local-motion-graphics && cd local-motion-graphics

# 1. Voice your script (edit the SCENES list in src/fish_tts.py first)
python3 src/fish_tts.py

# 2. Build the timing plan from the recorded takes
python3 src/build_timeline.py --takes audio/takes.json --out render/timeline.json

# 3. Draw the frames (adapt src/render.py's scene functions to your script first)
python3 src/render.py --smoke     # check a few sample frames
python3 src/render.py             # render everything

# 4. Mix narration + music bed
python3 src/audio_mix.py

# 5. Encode the final MP4
ffmpeg -framerate 30 -i frames/f_%05d.jpg -c:v libx264 -preset slow -crf 18 \
  -pix_fmt yuv420p -movflags +faststart render/video.mp4
ffmpeg -y -i render/video.mp4 -i audio/mix.wav -c:v copy -c:a aac -b:a 192k -shortest out.mp4
```

## Quick start (for agents)

Point your agent at **[AGENT.md](AGENT.md)** — it's the full end-to-end recipe: prerequisite checks, every command, the decision points, the quality gates, and the pitfalls we hit so you don't have to. The worked example this repo was born from lives in [examples/](examples/) (script, timeline, and take records from a real 86-second video).

## What's in the box

| Path | What it is |
|---|---|
| `AGENT.md` | The complete recipe an agent follows, start to finish |
| `src/fish_tts.py` | Records narration from your local speech engine (with built-in accuracy checks) |
| `src/build_timeline.py` | Turns recorded takes into a timing plan (when each scene starts, how long it runs) |
| `src/render.py` | The frame renderer — a reusable neon-motion-graphics engine + 7 example scenes |
| `src/audio_mix.py` | Levels the narration, places it on the timeline, adds a ducked music bed |
| `docs/fish-audio-api.md` | The speech-engine HTTP API, endpoint by endpoint |
| `docs/renderer-guide.md` | How the renderer works: palette, glow, timing, scene functions |
| `examples/` | Real script + timeline + take records from the reference video |
| `assets/hero.png` | This image (source: `assets/hero.html`) |

## The reference video

The first video made with this recipe: **"Hermes × Qwen — Motion Graphics, Made Local"** — 86 seconds, 1920×1080 @ 30fps, 7 scenes, 2,583 frames. Hermes Agent wrote the script and all the rendering code; Qwen4-35B (running locally on a DGX Spark) is the model behind the agent; Fish Audio Drama 3 on a second DGX Spark voiced the narration; ffmpeg assembled the final file. Nothing left the building.

## A note on licenses

The code here is MIT (see [LICENSE](LICENSE)). The voice engine used in the reference build, Fish Audio Drama 3, runs under the **Fish Audio Community License v1.0** — fine for research, non-commercial, and small-company commercial use; a *hosted* TTS service needs a separate licence from Fish Audio. If you clone someone's voice, get their consent first.

---

Built by [SMF Works](https://github.com/smfworks) · Saint Michael's Forge LLC