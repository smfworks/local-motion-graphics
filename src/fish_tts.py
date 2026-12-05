#!/usr/bin/env python3
"""Render narration takes via Fish Audio Drama 3 (Imagination Studio on a DGX Spark).

Parameterized client for the local-motion-graphics-video skill.
Edit SCENES / DIR / SEED / OUT / API, then:  python3 fish_tts.py

API contract (no key needed on LAN):
  POST /api/voice/takes  {"text": "<DIRECTION> <line>", "seed": N} -> {"id": ...}
  GET  /api/voice/takes/{id}      poll until 'duration'/'finish'; expect transient 404s
  GET  /api/voice/takes/{id}/audio -> 44.1kHz mono WAV
  take['verify'][0] = {matched, words, heard, missing}  (built-in ASR check)
"""
import json, time, urllib.request, sys, wave, os

API = "http://spark-56bc:7870"          # Imagination Studio / Fish Audio Drama 3
OUT = os.path.expanduser("~/workspace/<project>/audio")
DIR = "[warm, clear documentary narrator voice, steady confident pace]"  # voice direction prefix
SEED = 42                                # keep identical across scenes for consistency

SCENES = [
    "Scene one narration line.",
    "Scene two narration line.",
]

def req(path, payload=None, timeout=60):
    url = API + path
    if payload is None:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    data = json.dumps(payload).encode()
    r = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read())

def download(path, dest, timeout=120):
    with urllib.request.urlopen(API + path, timeout=timeout) as r, open(dest, "wb") as f:
        f.write(r.read())

def wav_duration(p):
    with wave.open(p) as w:
        return w.getnframes() / w.getframerate()

os.makedirs(OUT, exist_ok=True)
results = []
for i, text in enumerate(SCENES, 1):
    take = req("/api/voice/takes", {"text": f"{DIR} {text}", "seed": SEED})
    tid = take["id"]
    print(f"[scene {i}] submitted {tid}", flush=True)
    t0, take_obj = time.time(), None
    while time.time() - t0 < 240:
        time.sleep(3)
        try:
            take_obj = req(f"/api/voice/takes/{tid}")
        except Exception as e:
            print(f"  poll err {e}", flush=True)   # transient 404 while queued: keep going
            continue
        if take_obj.get("error"):
            print(f"  ERROR: {take_obj['error']}", flush=True); sys.exit(1)
        if take_obj.get("duration") or take_obj.get("finish"):
            break
    if not take_obj or not take_obj.get("duration"):
        print(f"  TIMEOUT scene {i}", flush=True); sys.exit(1)
    dest = os.path.join(OUT, f"scene{i}.wav")
    download(f"/api/voice/takes/{tid}/audio", dest)
    dur = wav_duration(dest)
    v = (take_obj.get("verify") or [{}])[0]
    print(f"  done: {dur:.2f}s, verify {v.get('matched')}/{v.get('words')} '{str(v.get('heard',''))[:60]}'", flush=True)
    results.append({"scene": i, "id": tid, "wav": dest, "duration": dur,
                    "verify_matched": v.get("matched"), "verify_words": v.get("words"), "text": text})

with open(os.path.join(OUT, "takes.json"), "w") as f:
    json.dump(results, f, indent=1)
print("ALL TAKES DONE:", [(r["scene"], round(r["duration"], 2)) for r in results])
