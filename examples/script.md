# HOW HERMES MAKES MOTION GRAPHICS — narration script & scene plan

**Deliverable:** 1920x1080 @ 30fps MP4, ~90s, vivid neon motion-graphics explainer.
**Made by:** Hermes Agent (Pamela) running on Qwen/Qwen4-35B-A3B-FP8 @ http://spark-d369:8888 (DGX Spark #1).
**Voice:** Fish Audio Drama 3 on spark-56bc:7870 (DGX Spark #2), TensorFold CUDA backend.
**Renderer:** custom Python/Pillow/numpy frame engine -> ffmpeg (this video IS the demo of the pipeline it describes).

## Palette (neon tech)
- bg: #0A0A12 -> #05050A gradient, nebula blobs, drifting particles, vignette
- primary cyan #00F5FF | magenta #FF3CAC | amber #FFD166 | green #39FF14 | white #F2F2F7
- Glow = half-res gaussian blur, additive. Per-scene dominant color varies.

## Scenes (duration = narration + 0.5s lead + 0.9s tail)
1. COLD OPEN — particle burst, kicker "A HERMES AGENT EXPLAINER", huge "MOTION GRAPHICS" scale-in + glow, sub "made local · powered by Qwen"
2. THE STACK — node diagram: HERMES AGENT (director: plans/codes/runs/checks) <-> QWEN 4 · 35B (the mind), pulse links, "DGX SPARK" base bar
3. THE LOOP — 4-station ring: STORYBOARD -> CODE -> RENDER -> ASSEMBLE, traveling pulse, station highlight follows narration
4. NO CLOUD — strike-throughs: RENDER FARMS / PER-FRAME FEES / CLOUD QUEUES, then "a director, a model & a machine that never sleeps" + machine glyph w/ blinking lights
5. VERIFY — mini-frame grid + scanline sweep, checkmarks pop, "REVISE -> RE-RUN" loop arrow
6. YOUR HARDWARE — shield glyph draws, two Spark chips (spark-d369 · QWEN 4 / spark-56bc · FISH AUDIO), "PRIVATE · FAST · UNLIMITED"
7. END CARD — "HERMES × QWEN", "Motion graphics, made local.", footer "script · code · render · voice — on two DGX Sparks", "SMF WORKS"

## Narration (voice direction constant across takes, seed 42)
DIR = "[warm, clear documentary narrator voice, steady confident pace]"

1. DIR + " What if one sentence could become a finished motion graphics video? Written, coded, rendered, and voiced, entirely on hardware you own?"
2. DIR + " Meet the crew. Hermes Agent is the director. It plans, it writes code, it runs the tools, and it checks its own work. And the mind behind it is Qwen: thirty-five billion parameters, running locally on a DGX Spark."
3. DIR + " Here's the loop. Qwen writes the storyboard. Qwen writes the code that draws every single frame. Then Hermes runs the renderer, frame by frame, and stitches it all together with ffmpeg."
4. DIR + " No render farms. No per-frame fees. No waiting in a cloud queue. Just a director, a model, and a machine that never sleeps."
5. DIR + " And nothing ships unchecked. Every scene is measured. Every frame is verified. If something's off, Qwen revises, and the loop runs again."
6. DIR + " Because it all runs on hardware you own, your ideas stay yours. Private. Fast. And unlimited, by anyone's quota."
7. DIR + " Hermes, powered by Qwen. This video was made exactly that way: script, code, render, and voice, on two DGX Sparks. Motion graphics, made local."

## Pipeline
takes.json -> Fish Audio (7 takes, seed 42) -> wav per scene -> timeline from wav durations
-> render.py frames (JPEG) -> ffmpeg encode -> music pad (numpy, ducked) + narration mix -> mux -> verify (ffprobe + frames + vision)