#!/usr/bin/env python3
"""Known-answer suite for scripts/audio_texture_metrics.py.

Synthesizes four stationary nature-like textures (running water, rain, surf,
fire), applies controlled failures, and reports whether each measure moves in
the intended direction while the healthy texture and nuisance changes (a gain
step, natural surf periodicity) stay quiet. These are synthetic implementation
checks: they show the measures respond to the construct they target, not that
they agree with listeners or behave well on real recordings.
"""

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio_texture_metrics import SR, analyze  # noqa: E402

MOTION_RATE = 10


def _bandnoise(rng, n, lo, hi, order=4):
    sos = signal.butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    return signal.sosfilt(sos, rng.standard_normal(n))


def _slow(rng, n, cutoff):
    k = int(n / SR * 50) + 2
    sos = signal.butter(2, cutoff, "low", fs=50, output="sos")
    m = signal.sosfiltfilt(sos, rng.standard_normal(k))
    return np.interp(np.arange(n) / SR, np.arange(k) / 50, m / m.std())


def _impulses(rng, n, rate_hz, kernel, sigma):
    count = rng.poisson(rate_hz * n / SR)
    train = np.zeros(n)
    np.add.at(train, rng.integers(0, n, count), rng.lognormal(0, sigma, count))
    return signal.fftconvolve(train, kernel)[:n]


def _norm(x, rms=0.1):
    return x * (rms / np.sqrt(np.mean(x ** 2)))


def water(rng, seconds):
    n = int(seconds * SR)
    t = np.arange(int(0.04 * SR)) / SR
    bubble = np.sin(2 * np.pi * 700 * t) * np.exp(-t / 0.008)
    base = _bandnoise(rng, n, 200, 4000) * (1 + 0.35 * _slow(rng, n, 1.5))
    return _norm(_norm(base) + 0.6 * _norm(_impulses(rng, n, 6, bubble, 0.6))), None


def rain(rng, seconds):
    n = int(seconds * SR)
    drop = rng.standard_normal(64) * np.exp(-np.arange(64) / 12)
    drop = signal.sosfilt(signal.butter(2, 1500, "high", fs=SR, output="sos"), drop)
    drops = _impulses(rng, n, 150, drop, 0.8)
    return _norm(_norm(drops) + 0.3 * _norm(_bandnoise(rng, n, 500, 6000))), None


def surf(rng, seconds):
    """Waves every 7-11 s; also returns the whitewater motion envelope at MOTION_RATE."""
    n = int(seconds * SR)
    rate = 100
    env = np.zeros(int(seconds * rate))
    t = np.arange(len(env)) / rate
    crash = rng.uniform(0, 3)
    while crash < seconds:
        amp = rng.lognormal(0, 0.25)
        after = t - crash
        shape = np.where(after < 0, 0, np.where(after < 0.3, after / 0.3, np.exp(-(after - 0.3) / 2.5)))
        env += amp * shape
        crash += rng.uniform(7, 11)
    audio = _bandnoise(rng, n, 100, 5000) * (0.15 + np.interp(np.arange(n) / SR, t, env))
    motion = env.reshape(-1, rate // MOTION_RATE).mean(1)
    motion = motion + 0.05 * motion.std() * rng.standard_normal(len(motion)) + 1.0
    return _norm(audio), motion


def fire(rng, seconds):
    n = int(seconds * SR)
    rumble = _bandnoise(rng, n, 60, 400) * (1 + 0.5 * _slow(rng, n, 0.7))
    crackle = rng.standard_normal(32) * np.exp(-np.arange(32) / 6)
    return _norm(_norm(rumble) + 0.8 * _norm(_impulses(rng, n, 12, crackle, 1.0))), None


TEXTURES = {"water": water, "rain": rain, "surf": surf, "fire": fire}


def _ramp(n, start_s, end_s):
    t = np.arange(n) / SR
    return np.clip((t - start_s) / (end_s - start_s), 0, 1)


def gain_step(x, rng):
    """Nuisance: -6 dB from the midpoint. Level should move, texture drift should not."""
    return x * np.where(np.arange(len(x)) < len(x) // 2, 1.0, 0.5)


def muffle_drift(x, rng):
    """Progressive low-pass (muffling) over the whole clip."""
    muffled = signal.sosfilt(signal.butter(4, 800, "low", fs=SR, output="sos"), x)
    w = _ramp(len(x), 0, len(x) / SR)
    return (1 - w) * x + w * _norm(muffled, np.sqrt(np.mean(x ** 2)))


def fade_out(x, rng):
    seconds = len(x) / SR
    return x * (1 - _ramp(len(x), seconds * 0.25, seconds * 0.83))


def hiss_collapse(x, rng):
    """Texture turns into steady hiss of the same level from 40% to 65% of the clip."""
    seconds = len(x) / SR
    hiss = _norm(_bandnoise(rng, len(x), 100, 7000), np.sqrt(np.mean(x ** 2)))
    w = _ramp(len(x), seconds * 0.42, seconds * 0.67)
    return (1 - w) * x + w * hiss


def exact_loop(x, rng):
    return np.resize(x[: 4 * SR], len(x))


def crossfade_loop(x, rng, tile_s=8.0, fade_s=0.5):
    tile, fade = int(tile_s * SR), int(fade_s * SR)
    piece = x[: tile + fade].copy()
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fade))
    out = np.zeros(len(x) + tile + fade)
    pos = 0
    while pos < len(x):
        p = piece.copy()
        if pos:
            p[:fade] *= ramp
        p[-fade:] *= ramp[::-1]
        out[pos:pos + len(p)] += p
        pos += tile
    return out[: len(x)]


def jittered_loop(x, rng, tile_s=8.0, fade_s=0.5, max_speed_jitter=0.015):
    """Crossfaded 8 s loop with slight per-tile speed jitter (+-1.5% by default)."""
    base_len = int((tile_s + fade_s) * SR)
    piece = x[:base_len].copy()
    fade = int(fade_s * SR)
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fade))
    out = np.zeros(len(x) + int(base_len * 1.1))
    pos = 0
    first = True
    while pos < len(x):
        speed = 1.0 if first else float(rng.uniform(1.0 - max_speed_jitter, 1.0 + max_speed_jitter))
        target_len = max(2 * fade + 1, int(round(base_len / speed)))
        p = np.interp(np.linspace(0, base_len - 1, target_len), np.arange(base_len), piece)
        if not first:
            p[:fade] *= ramp
        p[-fade:] *= ramp[::-1]
        end = pos + len(p)
        if end > len(out):
            out = np.pad(out, (0, end - len(out)))
        out[pos:end] += p
        pos += max(fade, target_len - fade)
        first = False
    return out[: len(x)]


def partial_reuse(x, rng):
    """A 20 s stretch from early in the clip is pasted back in late."""
    seconds = len(x) / SR
    y = x.copy()
    src, dst = int(seconds * 0.125 * SR), int(seconds * 0.75 * SR)
    y[dst:dst + 20 * SR] = x[src:src + 20 * SR]
    return y


def clicks(x, rng, stride_s=5.0):
    y = x.copy()
    click = 0.6 * rng.standard_normal(80) * np.exp(-np.arange(80) / 20)
    for start in range(int(stride_s * SR), len(x) - 80, int(stride_s * SR)):
        y[start:start + 80] += click
    return y


def level_seams(x, rng, stride_s=5.0):
    """Each 5 s chunk at a random level within +-4 dB, with hard steps between."""
    chunk = int(stride_s * SR)
    gains = 10 ** (rng.uniform(-4, 4, len(x) // chunk + 1) / 20)
    return x * np.repeat(gains, chunk)[: len(x)]


CORRUPTIONS = {
    "healthy": lambda x, rng: x,
    "gain_step": gain_step,
    "muffle_drift": muffle_drift,
    "fade_out": fade_out,
    "hiss_collapse": hiss_collapse,
    "exact_loop_4s": exact_loop,
    "crossfade_loop_8s": crossfade_loop,
    "jittered_loop_8s": jittered_loop,
    "partial_reuse_20s": partial_reuse,
    "clicks_every_5s": clicks,
    "level_seams_5s": level_seams,
}


def run_case(texture, corruption, seconds=240, horizons=(60, 120, 240), seed=0):
    rng = np.random.default_rng(seed)
    x, motion = TEXTURES[texture](rng, seconds)
    x = CORRUPTIONS[corruption](x, np.random.default_rng(seed + 1))
    return analyze(x, SR, horizons, strides=(5.0,), motion=motion,
                   motion_rate=MOTION_RATE if motion is not None else None)


def coupling_cases(seconds=240, seed=0):
    """Surf with its own motion, surf with another rollout's motion, steady motion."""
    x, motion = surf(np.random.default_rng(seed), seconds)
    _, other = surf(np.random.default_rng(seed + 7), seconds)
    w, _ = water(np.random.default_rng(seed), seconds)
    steady = 1.0 + 0.001 * np.random.default_rng(seed).standard_normal(seconds * MOTION_RATE)
    out = {}
    for name, audio, mot in (("surf_matched_motion", x, motion),
                             ("surf_other_rollout_motion", x, other),
                             ("water_steady_motion", w, steady)):
        out[name] = analyze(audio, SR, (seconds,), motion=mot, motion_rate=MOTION_RATE)["horizons"][0]["sound_motion"]
    out["surf_regime_fog"] = analyze(x, SR, (seconds,), motion=motion, motion_rate=MOTION_RATE,
                                     regime="fog")["horizons"][0]["sound_motion"]
    return out


def summarize(report):
    rows = []
    for h in report["horizons"]:
        rep = h["repetition"]
        seam = h["seams"][0] if h["seams"] else {}
        rows.append({
            "horizon_s": h["horizon_s"],
            "drift_z": round(h["drift_z"], 1),
            "level_change_db": round(h["level_change_db"], 1),
            "dropout_fraction": round(h["dropout_fraction"], 2),
            "liveliness_kept": None if h["liveliness_kept"] is None else round(h["liveliness_kept"], 2),
            "repeated_fraction": round(rep["repeated_fraction"], 2),
            "seam_z_5s": round(seam.get("seam_z", float("nan")), 1),
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, help="write the full JSON here")
    parser.add_argument("--seconds", type=int, default=240)
    args = parser.parse_args()
    horizons = tuple(h for h in (60, 120, 240) if h <= args.seconds)
    full = {"cases": {}, "coupling": coupling_cases(args.seconds)}
    for texture in TEXTURES:
        for corruption in CORRUPTIONS:
            report = run_case(texture, corruption, args.seconds, horizons)
            full["cases"][f"{texture}/{corruption}"] = report
            for row in summarize(report):
                print(texture, corruption, json.dumps(row), flush=True)
    for name, result in full["coupling"].items():
        print("coupling", name, json.dumps(result))
    if args.out:
        args.out.write_text(json.dumps(full, indent=1, allow_nan=False, default=float))


if __name__ == "__main__":
    main()
