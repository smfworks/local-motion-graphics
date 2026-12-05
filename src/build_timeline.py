#!/usr/bin/env python3
"""Compute timeline.json from takes.json.

Layout rules (the rhythm of the video):
  - each scene lasts: narration length + LEAD (silence before voice) + TAIL (breath after)
  - scenes overlap by XFADE seconds (crossfade between scenes)
  - narration starts LEAD seconds into its scene
  - total = last scene start + last scene duration
  - frames = ceil(total * fps)

Usage:
  python3 build_timeline.py --takes ../audio/takes.json --out timeline.json
"""
import argparse, json, math, os

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--takes", required=True, help="takes.json from fish_tts.py")
    ap.add_argument("--out", required=True, help="destination timeline.json")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--w", type=int, default=1920)
    ap.add_argument("--h", type=int, default=1080)
    ap.add_argument("--lead", type=float, default=0.5, help="silence before narration (s)")
    ap.add_argument("--tail", type=float, default=0.9, help="breath after narration (s)")
    ap.add_argument("--xfade", type=float, default=0.4, help="scene crossfade overlap (s)")
    a = ap.parse_args()

    takes = json.load(open(a.takes))
    takes = sorted(takes, key=lambda t: t["scene"])

    scenes, cursor = [], 0.0
    for t in takes:
        dur = t["duration"] + a.lead + a.tail
        start = cursor
        scenes.append({
            "scene": t["scene"],
            "start": round(start, 3),
            "dur": round(dur, 3),
            "wav_at": round(start + a.lead, 3),
            "wav_dur": t["duration"],  # keep full precision (matches reference timeline)
            "wav": t["wav"],
        })
        cursor = start + dur - a.xfade  # next scene starts before this one ends

    total = scenes[-1]["start"] + scenes[-1]["dur"]
    tl = {
        "fps": a.fps, "w": a.w, "h": a.h,
        "xfade": a.xfade, "lead": a.lead, "tail": a.tail,
        "total": round(total, 3),
        "frames": math.ceil(total * a.fps - 1e-9),
        "scenes": scenes,
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(tl, f, indent=1)
    print(f"timeline: {len(scenes)} scenes, {tl['total']}s, {tl['frames']} frames -> {a.out}")
    for s in scenes:
        print(f"  S{s['scene']}: {s['start']:>7.2f} -> {s['start']+s['dur']:>7.2f}  (voice @ {s['wav_at']:.2f})")

if __name__ == "__main__":
    main()