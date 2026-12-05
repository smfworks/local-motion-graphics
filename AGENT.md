# AGENT.md — End-to-End Recipe: Local Motion Graphics Video

> **How to use this file (agent):** You are building a narrated motion-graphics video that runs entirely on local hardware. Work through Phases 0–7 in order. Each phase has a **gate** — do not proceed until the gate passes. Commands assume the repo root as cwd. Adapt values in `<ANGLE BRACKETS>` to the target environment; never invent endpoints or credentials. If a phase fails its gate twice, stop and report rather than working around it silently.

**Output:** one MP4 (1920×1080 @ 30fps, H.264 + AAC stereo) whose narration was produced by a local speech engine and whose frames were produced by a local renderer you wrote or adapted.

---

## Phase 0 — Prerequisites (gate: all checks pass)

1. **Tools.** `python3 -c "import PIL, numpy"` and `ffmpeg -version` and `fc-list | grep -i noto`. If Pillow/numpy are missing, install them (`pip install pillow numpy`). ffmpeg is required for encoding.
2. **Find the speech engine.** Ask the user which machine serves it, or probe known hosts. Health check:
   ```bash
   curl -s http://<TTS_HOST>:7870/api/voice/state
   ```
   Expect `available: true` and `backend: "cuda"` (or another real backend). Record: `text_limit`, `speakers`, `idle_unload_s`. **Cold load is slow (~40 s) and the engine idles out (~5 min)** — plan to batch all narration in one process (Phase 2).
3. **Find the LLM endpoint** (if the video's story involves a model, or you're delegating creative work to one):
   ```bash
   curl -s http://<LLM_HOST>:8888/v1/models
   ```
   Record the exact model id string — use it verbatim in any on-screen text.
4. **Disk.** `df -h` — you need ~2 GB free (frames + intermediates).
5. **Reference implementation.** This repo's `examples/` holds a real finished project (script, timeline, take records). `src/render.py` is that project's renderer — engine + scenes. Read both before Phase 1.

> **Gate 0:** TTS state returns available; ffmpeg + Pillow + numpy present; you know the exact model-id string; ≥2 GB free.

## Phase 1 — Script (gate: user-approved script)

1. Write `script.md`: one paragraph per scene. **Each scene = one narration line (8–20 words) + one visual beat.** Aim for 6–8 scenes / 60–120 s total.
2. Structure that works: cold-open question → what/who → how it works (the loop) → what it replaces (costs) → quality/verification → ownership/privacy → end card.
3. Pick a **voice direction string** once, e.g. `[warm, clear documentary narrator voice, steady confident pace]`. This prefix goes in front of *every* take and is the main lever for a consistent narrator (see Phase 2).
4. Choose the palette. Default (neon-on-black): bg `#0A0A12`→`#05050A`, cyan `#00F5FF`, magenta `#FF3CAC`, amber `#FFD166`, green `#39FF14`, white `#F2F2F7`. Vary the dominant glow colour per scene.
5. **Gate 1:** show the script + scene plan to the user; get approval before spending GPU time.

## Phase 2 — Narration (gate: every take verified)

1. Edit `src/fish_tts.py`: set `API`, `OUT`, `DIR` (your voice direction string), `SEED` (keep the same seed for all scenes), and the `SCENES` list (your narration lines, no direction prefix — the script adds it).
2. Run it **once** for all scenes: `python3 src/fish_tts.py`. It submits each line, polls (tolerating transient 404s while queued), downloads `audio/sceneN.wav`, and writes `audio/takes.json`.
3. Check the printed verify line per scene: `verify matched/words`. The engine ASRs its own output. **Brand names are often mis-heard** ("Qwen"→"Quen") — judge by `matched/words`, and re-render a take only if words are genuinely missing.
4. Record durations: `python3 -c "import wave,glob; [print(p, wave.open(p).getnframes()/wave.open(p).getframerate()) for p in sorted(glob.glob('audio/scene*.wav'))]"`.
5. **Gate 2:** one WAV per scene, all `matched/words` ≥ 90% with no missing keywords, `takes.json` written.

## Phase 3 — Timeline (gate: timeline.json validated)

1. `python3 src/build_timeline.py --takes audio/takes.json --out render/timeline.json`
2. The rhythm it encodes (adjust via flags if you want a different feel): scene duration = narration + 0.5 s lead + 0.9 s tail; scenes overlap 0.4 s (crossfade); narration starts 0.5 s into its scene.
3. Sanity-check the printed table: scene starts must be monotonic, total ≈ sum of narration + ~1.4 s per scene − overlaps.
4. **Gate 3:** `render/timeline.json` exists; `frames` count looks right for the target duration (e.g. 86 s → ~2,583 frames).

## Phase 4 — Frames (gate: smoke frames pass vision review)

1. **Adapt `src/render.py`.** It has two layers:
   - **Engine (keep):** palette, font cache, `make_text` (with glow), `paste`, grain, vignette, easing helpers `seg/eio/eob`, frame composition, CLI (`--smoke`, `--range A B`, restart-safe skip of existing frames).
   - **Scenes (replace):** `scene1..scene7(img, tl, D, sa)` — one function per scene, drawing onto the frame. `tl` = seconds into the scene, `D` = scene duration, `sa` = scene alpha (crossfade in/out). Rewrite these to match YOUR script's beats; keep the engine's look.
   - Full design notes: [docs/renderer-guide.md](docs/renderer-guide.md).
2. Point the renderer at your timeline (`render/timeline.json`) and output dir (`frames/f_%05d.jpg`).
3. **Smoke test:** `python3 src/render.py --smoke` — renders ~16 sample frames covering every scene's critical beats into `render/smoke/`.
4. **Vision-review every smoke frame** (use your vision tool / hand them to the user). Look for: text overflowing containers, clipped ascenders, overlapping elements, doubled/ghosted labels, empty compositions. Fix, re-smoke. **Never full-render unreviewed scenes** — a layout bug baked into 500 frames is a wasted render.
5. Full render: `python3 src/render.py` (~0.15 s/frame; ~2,600 frames ≈ 4 min). It skips existing frames, so interrupting is safe.
6. **Gate 4:** `ls frames | wc -l` equals the timeline's `frames` count; spot-check 2–3 full-render frames.

## Phase 5 — Audio mix (gate: levels in range)

1. `python3 src/audio_mix.py` (edit its `ROOT`/paths if needed). It: loads each scene WAV, **RMS-levels every scene to a common target** (fixes quiet takes), places them at `wav_at` with 20 ms fades, synthesizes a soft ambient pad (chord progression, stereo-detuned), **ducks the pad ~58% under the narration**, and master-fades.
2. Verify: `ffmpeg -i audio/mix.wav -af volumedetect -f null -` → target ≈ **−20 dB mean, −1 dB max**.
3. **Gate 5:** `audio/mix.wav` exists, duration ≈ timeline total + 1 s safety tail, levels in range.

## Phase 6 — Encode + mux (gate: ffprobe confirms streams)

```bash
ffmpeg -framerate 30 -i frames/f_%05d.jpg -c:v libx264 -preset slow -crf 18 \
  -pix_fmt yuv420p -movflags +faststart render/video.mp4
ffmpeg -y -i render/video.mp4 -i audio/mix.wav -c:v copy -c:a aac -b:a 192k -shortest <NAME>.mp4
```

1. `ffprobe -v error -show_entries format=duration -show_entries stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels -of default=noprint_wrappers=1 <NAME>.mp4`
2. **Gate 6:** video = h264 1920×1080 30/1; audio = aac 44100 stereo; duration ≈ timeline total.

## Phase 7 — Final verification (gate: frames from the FINAL file pass)

1. Extract 3–4 frames **from the finished MP4** — one per `-ss` invocation (a multi-output ffmpeg maps every output to input 0 — classic trap):
   ```bash
   ffmpeg -ss <t1> -i <NAME>.mp4 -frames:v 1 render/check_a.jpg
   ffmpeg -ss <t2> -i <NAME>.mp4 -frames:v 1 render/check_b.jpg
   ```
2. Vision-review them: no encoding artifacts, text legible, timing matches narration (pick timestamps inside known scene beats).
3. Deliver: path, duration, resolution, size, and what was verified. Clean up `render/smoke/` and `check_*.jpg` if desired (they're gitignored).

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `ValueError: images do not match` (PIL) | `alpha_composite` source/dest size mismatch, or float dest coords. Build overlays at full frame size; wrap dest in `int(...)`. |
| `TypeError: object of type 'int' has no len()` | You concatenated an int onto an RGB tuple. RGBA needs `col + (alpha,)`. |
| Headings overflow their card | Glow padding inflates measured text height. Lay out on visible-text rows (`font_size * line_height`), center sprites on row centers. |
| Doubled/ghosted word on a ring/diagram | You crossfaded dim→lit sprites. Draw only the lit sprite during the pop. |
| `404` while polling a take | Normal while queued — retry, don't abort. |
| First take takes ~40 s | Engine cold load after idle. Batch all takes in one process. |
| ASR hears brand names wrong | Recognition artifact, not a TTS defect — trust `matched/words`. |
| All extracted check frames look identical | Multi-output ffmpeg reused input 0 — one `-ss -i` per output. |
| Narration quiet vs other scenes | Per-scene take levels vary — RMS-level each scene (audio_mix.py does this). |

## Adapting beyond this environment

- **Different TTS server:** replace `src/fish_tts.py`'s three calls (submit → poll → download audio) with your server's equivalents; keep the batch + verify discipline.
- **Different resolution/length:** change `W/H/FPS` in `render.py` and the `--fps` flag in `build_timeline.py`; scene functions use pixel coords, so rescale or re-lay them out.
- **No GPU for TTS:** any TTS works as long as you can batch it and get WAVs at 44.1 kHz mono; the mixer doesn't care where the voice came from.
- **Different visual style:** the engine's glow/grain/vignette are style-agnostic; swap the palette constants and scene functions.

## Reference build (what "done" looked like)

" Hermes × Qwen — Motion Graphics, Made Local" — 86.07 s, 2,583 frames, 7 scenes, 1920×1080@30, H.264 crf18 + AAC 192k, 10.4 MB. Narration: 7 Fish Audio Drama 3 takes on a DGX Spark (ASR 179/180 words), RMS-leveled, over a synthesized Am9–Fmaj7–Cmaj7–Gadd9 pad ducked 58%. Model: Qwen4-35B-A3B-FP8 on a second DGX Spark. See `examples/` for the script, timeline, and take records.