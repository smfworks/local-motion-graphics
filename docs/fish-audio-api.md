# The Speech Engine API (Fish Audio Drama 3 over Imagination Studio)

The reference voice backend is **Fish Audio Drama 3**, served by *Imagination Studio* (keys+Wasserman, powered by TensorFold) on a DGX Spark. It exposes a small FastAPI HTTP surface — no API key needed on the LAN (`GET /api/key` → `{"needed":false,"signed_in":true}`).

Base URL: `http://<TTS_HOST>:7870`

## Health & state

### `GET /api/voice/state`
Returns availability and engine defaults. Fields that matter:

| Field | Meaning | Reference value |
|---|---|---|
| `available` | engine ready to take work | `true` |
| `backend` | compute backend | `"cuda"` |
| `label` | human label | `"TensorFold CUDA · DGX Spark"` |
| `text_limit` | max characters per take | `6000` |
| `reference_seconds` | allowed reference-audio length | `[2.0, 60.0]` |
| `temperature` | range / default | `[0.1, 2.0]` / `1.0` |
| `top_p` | range / default | `[0.1, 1.0]` / `0.9` |
| `top_k` | range / default | `[1, 200]` / `30` |
| `speakers` | **an int**, not a list | `16` |
| `idle_unload_s` | engine unloads after this idle | `300.0` |
| `checks` | built-in ASR verification present | `false`/`true` per build |

⚠️ `speakers` is an integer count. Do not iterate it as a list.

## Rendering a take

### `POST /api/voice/takes`
Request body:
```json
{"text": "[warm, clear documentary narrator voice, steady confident pace] Your narration line here.", "seed": 42}
```
Response: `{"id": "1205-081421-ecdc95", "status": "queued", ...}`

**The voice-direction prefix is the important part.** Prepend a bracketed direction string to every line. There is no reference-audio field that populates by default (`reference`/`speaker` come back `null` on finished takes), so the direction text + a fixed `seed` is your consistency lever across scenes. Use the **same direction string and same seed for every take** in one video.

### `GET /api/voice/takes/{id}`
Poll until the take object has `duration` and/or `finish`. While queued you may get **transient `404`s — catch and retry, don't abort**. Also check an `error` field. Finished takes carry:

- `duration` (seconds), `rtf` (real-time factor)
- `finish` (e.g. `["stop"]`)
- `first_audio_ms`, `load_s` (cold-load cost, ~41 s when cold)
- `reference`, `voice`, `speaker` — `null` unless you supplied a reference
- **`verify`** — built-in ASR check: `verify[0] = {"matched": 21, "words": 21, "heard": "...", "missing": []}`

Judge takes by `matched/words` and `missing`. The ASR mis-hears brand names ("Qwen"→"Quen"/"Quinn"); that's a recognition artifact, not a TTS defect.

### `GET /api/voice/takes/{id}/audio`
Returns the rendered audio: **44.1 kHz, mono, WAV**. Download to `audio/sceneN.wav`.

## Batch discipline

- Cold load ≈ **41 s**; the engine idles out after `idle_unload_s` (300 s). **Render all scenes in ONE process** so you pay cold-load once.
- A 7-scene batch (~79 s of narration) took ~2 min wall-clock warm, including one cold load.
- `src/fish_tts.py` in this repo implements exactly this loop.

## Other endpoints on the same server (discovered, not used by this recipe)

The full OpenAPI surface (~120 paths) includes music (`POST /api/music/takes` with `{caption, lyrics, seconds, seed}`), video jobs (`POST /api/jobs` with `kind: video|long|scout`), voice sheet/cut, slate, brains, nodes, roughcut, loras, nightshift, addons, languages. See `docs/fish-audio-api.md`'s sibling notes or fetch `/openapi.json` from your instance. They are out of scope for narration-only videos.

## Licence

Fish Audio Drama 3 runs under the **Fish Audio Community License v1.0**: research, non-commercial and small-company commercial use are fine; a *hosted* text-to-speech or voice-cloning service needs a licence from Fish Audio; clone a real person's voice only with their consent. Local explainer videos like the reference build are within the licence.