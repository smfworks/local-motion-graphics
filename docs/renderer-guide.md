# The Renderer, Explained

`src/render.py` is a self-contained motion-graphics engine: **Pillow + numpy in, JPEG frames out, ffmpeg last.** No manim, no browser, no GPU required for drawing. It renders 1920×1080 @ 30fps at ~0.15 s/frame on modest hardware.

## Why hand-rolled?

- `manim` is usually not installed, and installing toolchains mid-project is fragile.
- Full control of the neon look (glow, grain, vignette) with ~30 lines of compositing code.
- The renderer *is* the pipeline the video describes — keeping it lightweight is the point.

## Architecture

```
timeline.json ──► frame loop (frame i → scene lookup → scene-local time tl)
                        │
                        ▼
              sceneN(img, tl, D, sa)   ← your creative code, per scene
                        │
                        ▼
        finish_frame: vignette + grain + save JPEG
```

- **Constants:** `W,H = 1920,1080`, `FPS = 30`.
- **Timeline lookup:** for frame `i`, find the scene whose `[start, start+dur)` contains `i/FPS`; `tl = i/FPS − start` (scene-local seconds); `sa` = crossfade alpha (1 inside the scene, ramping at the 0.4 s edges).
- **Easing:** `seg(tl, a, b)` → normalized 0..1 progress of `tl` across `[a,b]` (clamp); `eio` (ease-in-out) and `eob` (overshoot/back) on top. Every animation is a `seg` window — that's the whole timing model.
- **CLI:** `--smoke` (render ~16 sampled frames across scenes into `render/smoke/`), `--range A B` (render frames A..B), default = full render to `frames/f_%05d.jpg`. **Existing frames are skipped**, so re-runs are cheap and interrupts are safe.

## The look (engine layer — keep as-is)

| Element | Technique |
|---|---|
| Background | vertical gradient `#0A0A12` → `#05050A` |
| Palette | cyan `#00F5FF`, magenta `#FF3CAC`, amber `#FFD166`, green `#39FF14`, white `#F2F2F7` |
| Glow | render the element, **blur at half resolution**, composite **additively** — cheap and soft |
| Grain | ONE static full-frame `(H,W)` noise layer (alpha 0–9, fixed seed), composited every frame. A jittered per-frame tile causes flicker *and* size-mismatch crashes. |
| Vignette | baked once at startup, reused |
| Fonts | `/usr/share/fonts/noto/NotoSans-{Black,Bold,Regular}.ttf` (verify with `fc-list`) |

## Scene functions (your creative layer — replace)

Signature: `sceneN(img, tl, D, sa)` — draw onto `img` (an RGB Pillow image), where `tl` = seconds into the scene, `D` = scene duration, `sa` = scene alpha.

Pattern that keeps layouts safe:

1. **Measure before you place.** `make_text(text, font, size, color, glow=...)` returns a sprite; use the *visible* text height (`font_size × line_height`), not the sprite's padded height, when stacking rows — glow padding inflates sprites and pushes headings out of their cards.
2. **Center sprites on row centers**, and wrap destination coords in `int(...)` — `alpha_composite` rejects floats and size mismatches.
3. **Outline colors are RGBA tuples:** `col + (alpha,)`, never `col + alpha`.
4. **No dim→lit crossfades** on diagram labels — draw only the lit sprite during a pop, or you get a ghosted doubled word.
5. **Check the composition at several `tl` values.** Elements that appear late (checks, callouts, revision loops) leave halves of the frame empty mid-scene; stagger early filler content so no beat is dead space.

## Worked example

The seven scenes shipped in `src/render.py` (cold-open title → stack diagram → pipeline loop → struck-through costs → verify grid → shield/ownership → end card) correspond to `examples/script.md` and `examples/timeline.json` from the reference 86-second video. Copy the file, keep the engine, rewrite `scene1..scene7` for your script.

## Output contract

Frames land in `frames/f_%05d.jpg` (5-digit zero-padded, 0-based). Feed straight to:

```bash
ffmpeg -framerate 30 -i frames/f_%05d.jpg -c:v libx264 -preset slow -crf 18 \
  -pix_fmt yuv420p -movflags +faststart render/video.mp4
```

`crf 18` is visually lossless for this style; drop to `crf 20–23` if you need smaller files.