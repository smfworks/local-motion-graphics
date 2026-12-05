#!/usr/bin/env python3
"""Mix Fish Audio narration + synthesized ambient pad into audio/mix.wav (stereo 44.1k)."""
import json, math, os, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SR = 44100
TL = json.load(open(os.path.join(HERE, "timeline.json")))
TOTAL = TL["total"]
N = int(math.ceil(TOTAL * SR)) + SR  # 1s safety tail

def load_wav_mono(path):
    with wave.open(path, "rb") as w:
        assert w.getframerate() == SR, f"{path}: sr={w.getframerate()}"
        assert w.getnchannels() == 1, f"{path}: ch={w.getnchannels()}"
        n = w.getnframes()
        data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float64) / 32768.0
    return data

def place(buf, sig, at_s, fade_s=0.02):
    i0 = int(at_s * SR)
    i1 = min(len(buf), i0 + len(sig))
    seg = sig[: i1 - i0].copy()
    f = int(fade_s * SR)
    if f > 0 and len(seg) > 2 * f:
        ramp = np.linspace(0, 1, f)
        seg[:f] *= ramp
        seg[-f:] *= ramp[::-1]
    buf[i0:i1] += seg

# ---------- narration ----------
narr = np.zeros(N)
TARGET_RMS = 0.115
for s in TL["scenes"]:
    sig = load_wav_mono(s["wav"])
    rms = float(np.sqrt(np.mean(sig ** 2))) + 1e-9
    gain = float(np.clip(TARGET_RMS / rms, 0.45, 3.5))
    place(narr, sig * gain, s["wav_at"])
peak = float(np.max(np.abs(narr)))
if peak > 0.92:
    narr *= 0.92 / peak
print(f"narration peak {peak:.3f}")

# ---------- music bed: 8 ambient pad segments ----------
# progression: Am9 -> Fmaj7 -> Cmaj7 -> Gadd9, twice
CHORDS = [
    [110.00, 164.81, 196.00, 246.94],   # Am9  (A2 E3 G3 B3)
    [87.31, 130.81, 164.81, 220.00],    # Fmaj7 (F2 C3 E3 A3)
    [130.81, 196.00, 246.94, 329.63],   # Cmaj7 (C3 G3 B3 E4)
    [98.00, 146.83, 196.00, 293.66],    # Gadd9 (G2 D3 G3 D4)
]
seg_len = TOTAL / 8.0
OV = 3.0  # crossfade overlap seconds

def pad_segment(freqs, detune, shimmer=True):
    n = int((seg_len + 2 * OV) * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for k, f in enumerate(freqs):
        amp = 1.0 / (1.0 + 0.35 * k)
        out += amp * 0.5 * np.sin(2 * np.pi * f * t)
        out += amp * 0.28 * np.sin(2 * np.pi * f * (1 + detune) * t + 0.7)
        out += amp * 0.10 * np.sin(2 * np.pi * 2 * f * t + 1.3)
    # sub octave-down root
    out += 0.16 * np.sin(2 * np.pi * (freqs[0] / 2) * t)
    # shimmer: high note with slow tremolo
    if shimmer:
        fs = freqs[-1] * 2
        out += 0.02 * np.sin(2 * np.pi * fs * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.11 * t + k_phase(freqs)))
    # envelope: smooth attack/release across overlap
    env = np.ones(n)
    f_n = int(OV * SR)
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, f_n))
    env[:f_n] = ramp
    env[-f_n:] = ramp[::-1]
    return out * env

def k_phase(freqs):
    return sum(freqs) % 6.28

music = np.zeros(N)
ml = np.zeros(N); mr = np.zeros(N)  # stereo pads
for i in range(8):
    ch = CHORDS[i % 4]
    start = i * seg_len - OV
    i0 = max(0, int(start * SR))
    sl = pad_segment(ch, 0.0035)
    sr_ = pad_segment(ch, -0.0035)
    n = min(len(sl), N - i0)
    music[i0:i0 + n] += sl[:n] * 0.5
    ml[i0:i0 + n] += sl[:n] * 0.5
    mr[i0:i0 + n] += sr_[:n] * 0.5

# music loudness target (pre-duck RMS)
m_rms = float(np.sqrt(np.mean(music ** 2))) + 1e-9
music_scale = 0.062 / m_rms
music *= music_scale
mscale = 0.062 / (float(np.sqrt(np.mean(ml ** 2))) + 1e-9)
ml *= mscale * 0.7; mr *= mscale * 0.7

# ---------- ducking ----------
win = int(0.1 * SR)
nw = N // win
env = np.sqrt(np.mean(narr[: nw * win].reshape(nw, win) ** 2, axis=1))
env = np.clip(env / (np.percentile(env, 97) + 1e-9), 0, 1)
# smooth: fast attack, slow release (one-pole)
sm = np.zeros(nw)
a_up, a_dn = 0.35, 0.045
prev = 0.0
for i in range(nw):
    coef = a_up if env[i] > prev else a_dn
    prev = prev + coef * (env[i] - prev)
    sm[i] = prev
duck = 1.0 - 0.58 * np.repeat(sm, win)
if len(duck) < N:
    duck = np.concatenate([duck, np.ones(N - len(duck))])
music *= duck
ml *= duck; mr *= duck

# ---------- master ----------
L = narr + ml
R = narr + mr
# global fades
fi = int(0.3 * SR); fo = int(1.6 * SR)
L[:fi] *= np.linspace(0, 1, fi); R[:fi] *= np.linspace(0, 1, fi)
L[-fo:] *= np.linspace(1, 0, fo); R[-fo:] *= np.linspace(1, 0, fo)
pk = max(float(np.max(np.abs(L))), float(np.max(np.abs(R))))
if pk > 0.89:
    L *= 0.89 / pk; R *= 0.89 / pk

out = np.stack([L, R], axis=1)
out = (out * 32767).astype(np.int16)
dest = os.path.join(ROOT, "audio", "mix.wav")
with wave.open(dest, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(out.tobytes())
print(f"wrote {dest}  {out.shape[0]/SR:.2f}s  peak {pk:.3f}")