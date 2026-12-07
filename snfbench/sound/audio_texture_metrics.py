#!/usr/bin/env python3
"""Development measures for long, fixed-camera ambient audio.

Every measure compares a clip with itself, so none needs a reference recording
and none depends on the overall gain of the track:

* sound drift      -- texture statistics of the late windows against the early
                      windows, tested against a shuffled-window null;
* liveliness       -- slow modulation depth above what featureless noise gives,
                      early and late, and the share kept;
* level            -- late-minus-early level and the share of time more than
                      20 dB below the early level (no fixed dBFS floor);
* repetition       -- each 3 s stretch matched against the whole prefix on
                      fine-grained detail, so crossfaded loops and partial reuse
                      are found and slow natural periodicity (surf) is not;
* seams            -- onset strength at known chunk boundaries against the same
                      boundaries moved into the chunk interior;
* sound and motion -- slow material-region motion against slow loudness,
                      against circularly shifted copies of the same clip, with
                      abstention when either side is steady.

In the terms of docs/SNF_PP_AUDIO_EVAL_DESIGN_2026_11_27.md: drift,
liveliness, level and seams are candidates for "Sound continuity"; repetition
is the near-match stage of "Sound repetition"; the motion check is the
"modulated flow" route of "Sound-motion agreement" (the discrete-event route is
scripts/audio_event_agreement.py).

The texture statistics follow McDermott and Simoncelli (2011): sub-band
envelope moments, modulation power and cross-band correlation. Thresholds in
this file are development values for the known-answer suite in
scripts/audio_known_answer_suite.py, not calibrated benchmark thresholds.
"""

import argparse
from functools import lru_cache
import json
from math import gcd
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d
from scipy.fft import next_fast_len


SCHEMA = "snf-audio-texture-dev-1"
SR = 16000
ENV_SR = 100
N_BANDS = 24
EDGES = np.geomspace(80.0, 7000.0, N_BANDS + 1)
FLOOR = 1e-6            # envelope floor, about -120 dB re full scale
WIN_S = 2.5             # texture window
SEG_S = 20.0            # early and late segment length
DROPOUT_DB = 20.0       # "dropout" = window this far below the early level
REPEAT_SEG_S = 3.0
REPEAT_THRESHOLD = 0.6  # normalized fine-detail match that counts as a repeat
SILENT_REGIMES = {"cloud", "clouds", "fog", "mist", "smoke", "buoyant_plume"}


@lru_cache(maxsize=None)
def _filters(sr):
    bands = [signal.butter(2, [lo, hi], "bandpass", fs=sr, output="sos")
             for lo, hi in zip(EDGES[:-1], EDGES[1:])]
    smooth = signal.butter(4, 40.0, "low", fs=sr, output="sos")
    return bands, smooth


def _lowpass(x, cutoff, fs=ENV_SR):
    sos = signal.butter(2, cutoff, "low", fs=fs, output="sos")
    return signal.sosfiltfilt(sos, x, axis=-1)


def to_mono_rate(x, sr):
    """Return (channels, samples) float64 at SR."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[None]
    elif x.shape[0] > x.shape[1]:
        x = x.T
    if sr != SR:
        g = gcd(int(sr), SR)
        x = signal.resample_poly(x, SR // g, int(sr) // g, axis=-1)
    return x


def band_envelopes(x):
    """Sub-band amplitude envelopes, (bands, frames) at ENV_SR.

    Channels are combined by envelope power, so opposite-phase stereo stays
    audible to every measure.
    """
    x = to_mono_rate(x, SR)
    hop = SR // ENV_SR
    n = x.shape[1] // hop
    bands, smooth = _filters(SR)
    power = np.zeros((N_BANDS, n))
    for channel in x:
        for b, sos in enumerate(bands):
            e = signal.sosfilt(smooth, np.abs(signal.sosfilt(sos, channel)))
            power[b] += e[: n * hop : hop] ** 2
    return np.sqrt(np.maximum(power / x.shape[0], FLOOR ** 2))


def window_features(env):
    """Texture statistics per non-overlapping window.

    Returns (features, level_db, depth): features exclude overall level, so a
    gain change is not drift; depth is the slow (< 8 Hz) modulation depth per
    band.
    """
    w = int(WIN_S * ENV_SR)
    n = env.shape[1] // w
    slow = np.maximum(_lowpass(env, 8.0), FLOOR)
    freqs = np.fft.rfftfreq(w, 1 / ENV_SR)
    octaves = [0.5, 1, 2, 4, 8, 16, 32]
    taper = np.hanning(w)
    feats, levels, depths = [], [], []
    for i in range(n):
        seg = env[:, i * w:(i + 1) * w]
        s = slow[:, i * w:(i + 1) * w]
        band_power = (seg ** 2).mean(1)
        level = 10 * np.log10(band_power.sum())
        shape = 10 * np.log10(band_power) - level
        depth = s.std(1) / s.mean(1)
        z = seg / seg.mean(1, keepdims=True) - 1
        spec = np.abs(np.fft.rfft(z * taper, axis=1)) ** 2
        total = spec[:, 1:].sum(1) + 1e-12
        mod = np.array([spec[:, (freqs >= lo) & (freqs < hi)].sum(1) / total
                        for lo, hi in zip(octaves[:-1], octaves[1:])])
        mod = mod.reshape(len(octaves) - 1, 4, N_BANDS // 4).mean(2)
        with np.errstate(invalid="ignore", divide="ignore"):
            corr = np.nan_to_num(np.corrcoef(np.log(seg)))
        cross = [np.mean(np.diagonal(corr, k)) for k in (1, 2, 4, 8)]
        feats.append(np.concatenate([shape, np.log(depth + 1e-4), mod.ravel(), cross]))
        levels.append(level)
        depths.append(depth)
    return np.array(feats), np.array(levels), np.array(depths)


def _effect(a, b):
    sd = np.sqrt((a.var(0, ddof=1) + b.var(0, ddof=1)) / 2)
    d = np.abs(a.mean(0) - b.mean(0)) / np.maximum(sd, 1e-3)
    return float(np.mean(np.minimum(d, 10.0)))


def drift_test(early, late, permutations=500, seed=0):
    """Mean standardized texture difference, with a shuffled-window null."""
    observed = _effect(early, late)
    pooled = np.vstack([early, late])
    rng = np.random.default_rng(seed)
    null = np.empty(permutations)
    for i in range(permutations):
        order = rng.permutation(len(pooled))
        null[i] = _effect(pooled[order[:len(early)]], pooled[order[len(early):]])
    spread = null.std() or 1e-9
    return {
        "drift": observed,
        "null_mean": float(null.mean()),
        "drift_z": float((observed - null.mean()) / spread),
        "p": float((1 + np.sum(null >= observed)) / (1 + permutations)),
    }


def segment_depth(env):
    """Slow (< 8 Hz) modulation depth per band over a whole segment."""
    slow = np.maximum(_lowpass(env, 8.0), FLOOR)
    return slow.std(1) / slow.mean(1)


@lru_cache(maxsize=None)
def _noise_depth():
    rng = np.random.default_rng(12345)
    env = band_envelopes(0.1 * rng.standard_normal(int(SR * (SEG_S + 2))))
    return segment_depth(env[:, ENV_SR:ENV_SR + int(SEG_S * ENV_SR)])


def liveliness(env):
    """Slow modulation depth above featureless noise, averaged over bands.

    Measured over a whole segment, so slow natural cycles such as 10 s surf
    count as liveliness rather than as window-to-window variation.
    """
    return float(np.maximum(segment_depth(env) - _noise_depth(), 0).mean())


def fine_detail(env):
    """Standardized fine envelope detail, zeroed where the track is near silent.

    Slow change (< 2 Hz), such as the swell of a wave, is removed so only
    fine structure can match. Frames more than DROPOUT_DB below the early
    level are excluded so that silence never counts as a repeat.
    """
    log_env = np.log(env)
    level = log_env.mean(0)
    early = level[: int(SEG_S * ENV_SR)]
    active = level > np.median(early) - DROPOUT_DB / 20 * np.log(10)
    detail = log_env - _lowpass(log_env, 2.0)
    if active.sum() < 2:
        return np.zeros_like(detail), active
    mu = detail[:, active].mean(1, keepdims=True)
    sd = detail[:, active].std(1, keepdims=True) + 1e-9
    z = (detail - mu) / sd
    z[:, ~active] = 0.0
    return z, active


def repetition(env, seg_s=REPEAT_SEG_S, threshold=REPEAT_THRESHOLD, detail=False):
    """Match every stretch against the rest of the prefix on fine detail.

    detail=True adds each scored stretch's start time and best match (for figures).
    """
    z, active = fine_detail(env)
    bands, frames = z.shape
    seg = int(seg_s * ENV_SR)
    n_seg = frames // seg
    if n_seg < 3:
        return {"status": "too_short"}
    nfft = next_fast_len(frames + seg)
    spectrum = np.fft.rfft(z, nfft, axis=1)
    cum = np.concatenate([[0.0], np.cumsum((z ** 2).sum(0))])
    window_energy = cum[seg:] - cum[:-seg]
    starts = np.arange(frames - seg + 1)
    best, lags, times = [], [], []
    for k in range(n_seg):
        if active[k * seg:(k + 1) * seg].mean() < 0.5:
            continue
        times.append(k * seg_s)
        q = z[:, k * seg:(k + 1) * seg]
        q_energy = float((q ** 2).sum())
        cross = np.fft.irfft((spectrum * np.conj(np.fft.rfft(q, nfft, axis=1))).sum(0), nfft)
        cross = cross[:frames - seg + 1]
        ncc = np.where(window_energy > 1e-6 * bands * seg,
                       cross / np.sqrt(q_energy * np.maximum(window_energy, 1e-9)), 0.0)
        ncc[np.abs(starts - k * seg) < seg] = -np.inf
        t = int(np.argmax(ncc))
        best.append(float(ncc[t]))
        lags.append((t - k * seg) / ENV_SR)
    best = np.array(best)
    matched = best > threshold
    lag_counts = {}
    for lag in np.abs(np.array(lags))[matched]:
        key = round(float(lag), 1)
        lag_counts[key] = lag_counts.get(key, 0) + 1
    common = sorted(lag_counts.items(), key=lambda kv: -kv[1])[:3]
    extra = {"stretch_start_s": times, "best_match": best.tolist()} if detail else {}
    return {**extra,
        "status": "scored",
        "stretches": int(len(best)),
        "silent_stretches_skipped": int(n_seg - len(best)),
        "repeated_fraction": float(matched.mean()) if len(best) else None,
        "median_best_match": float(np.median(best)) if len(best) else None,
        "max_best_match": float(best.max()) if len(best) else None,
        "common_lags_s": [[lag, count] for lag, count in common],
    }


def seam_traces(env, step_s=0.1):
    """Two traces that peak at a seam: onsets (clicks) and level/timbre steps."""
    log_env = np.log(env)
    rise = np.diff(log_env, axis=1, prepend=log_env[:, :1])
    onset = np.maximum(rise, 0).mean(0)
    w = int(step_s * ENV_SR)
    cum = np.concatenate([np.zeros((log_env.shape[0], 1)), np.cumsum(log_env, axis=1)], axis=1)
    step = np.zeros(log_env.shape[1])
    t = np.arange(w, log_env.shape[1] - w)
    after = (cum[:, t + w] - cum[:, t]) / w
    before = (cum[:, t] - cum[:, t - w]) / w
    step[t] = np.abs(after - before).mean(0)
    return {"onset": onset, "step": step}


def seam_score(env, stride_s, phase_s=0.0, tolerance_s=0.03, detail=False):
    """Is the chunk boundary special, averaged over every boundary in the prefix?

    Each trace is folded at the known stride and averaged over chunks. The
    value at the boundary phase is compared with every phase at least
    2 * tolerance away from it. A seam repeats at every boundary, so it adds
    up; natural crackles, drops and gusts fall at random phases and average
    out.
    """
    period = int(round(stride_s * ENV_SR))
    tol = int(round(tolerance_s * ENV_SR))
    offset = int(round(phase_s * ENV_SR))
    result = {"stride_s": stride_s}
    for name, trace in seam_traces(env).items():
        # Start one tolerance before the first boundary after the clip start,
        # so the start-up transient is excluded and each boundary sits at
        # column `tol` of its row.
        # A boxcar mean, not a maximum: chunk boundaries come from the
        # generator's own clock, so they need little tolerance, and a mean lets
        # a small but consistent seam add up over boundaries.
        peak = uniform_filter1d(trace, 2 * tol + 1)[offset + period - tol:]
        chunks = len(peak) // period
        if chunks < 4:
            return {"stride_s": stride_s, "status": "too_few_boundaries"}
        folded = peak[: chunks * period].reshape(chunks, period).mean(0)
        phase = np.arange(period)
        far = np.abs(phase - tol) > 2 * tol
        at_boundary = folded[tol]
        spread = folded[far].std() or 1e-9
        result[name] = {
            "boundary_z": float((at_boundary - folded[far].mean()) / spread),
            "boundary_rank": float(np.mean(folded[far] < at_boundary)),
        }
        if detail:   # folded trace; the boundary sits at index tol
            result[name]["folded"] = folded.tolist()
            result[name]["boundary_index"] = tol
    result["status"] = "scored"
    result["boundaries"] = chunks
    result["seam_z"] = max(result["onset"]["boundary_z"], result["step"]["boundary_z"])
    return result


def coupling(env, motion, motion_rate, band=(0.05, 1.0), max_lag_s=1.0,
             min_shift_s=10.0, rate=10, regime=None, detail=False):
    """Slow material motion against slow loudness, with a non-wrapping block-shift null."""
    if regime in SILENT_REGIMES:
        return {"status": "abstain_silent_material"}
    loudness = np.log((env ** 2).sum(0))
    hop = ENV_SR // rate
    loudness = loudness[: len(loudness) // hop * hop].reshape(-1, hop).mean(1)
    motion = np.asarray(motion, dtype=np.float64)
    t = np.arange(len(loudness)) / rate
    motion = np.interp(t, np.arange(len(motion)) / motion_rate, motion,
                       right=np.nan)
    keep = ~np.isnan(motion)
    motion, loudness = motion[keep], loudness[keep]
    n = len(motion)
    max_lag = int(max_lag_s * rate)
    min_shift = int(min_shift_s * rate)
    max_shift = min(n // 4, n // 2 - max_lag - 1)
    if max_shift < min_shift or n - 2 * (max_shift + max_lag) < min_shift:
        return {"status": "too_short"}
    sos = signal.butter(2, band, "bandpass", fs=rate, output="sos")
    m = signal.sosfiltfilt(sos, motion)
    a = signal.sosfiltfilt(sos, loudness)
    if m.std() < 0.05 * max(abs(motion.mean()), 1e-9):
        return {"status": "abstain_steady_motion"}
    if a.std() < 0.05:   # log power, about 0.2 dB
        return {"status": "abstain_steady_sound"}
    margin = max_shift + max_lag
    m_win = m[margin:n - margin]
    m_sd = m_win.std()
    if m_sd < 1e-9:
        return {"status": "abstain_steady_motion"}
    m_win = (m_win - m_win.mean()) / m_sd

    def stat(shift):
        best = -np.inf
        for lag in range(-max_lag, max_lag + 1):
            a_win = a[margin + shift + lag:n - margin + shift + lag]
            a_sd = a_win.std()
            if a_sd < 1e-9:
                continue
            corr = float(np.mean(m_win * ((a_win - a_win.mean()) / a_sd)))
            if corr > best:
                best = corr
        return best

    observed = stat(0)
    shifts = list(range(-max_shift, -min_shift + 1, rate)) + list(
        range(min_shift, max_shift + 1, rate)
    )
    null = np.array([stat(s) for s in shifts])
    extra = {"null": null.tolist(), "slow_motion": m.tolist(), "slow_loudness": a.tolist(), "rate": rate} if detail else {}
    return {**extra,
        "status": "scored",
        "null_method": "non_wrapping_block_shift",
        "common_window_s": float(len(m_win) / rate),
        "correlation": observed,
        "null_mean": float(null.mean()),
        "percentile": float(np.mean(null < observed)),
        "shifts": int(len(null)),
    }


def analyze(x, sr=SR, horizons=(60, 120, 240), strides=(), motion=None,
            motion_rate=None, regime=None, seed=0):
    env = band_envelopes(to_mono_rate(x, sr))
    available_s = env.shape[1] / ENV_SR
    w = int(WIN_S * ENV_SR)
    n_seg = int(SEG_S / WIN_S)
    report = {"schema": SCHEMA, "available_s": available_s, "horizons": []}
    for horizon in horizons:
        frames = int(horizon * ENV_SR)
        row = {"horizon_s": horizon}
        if env.shape[1] < frames:
            row["status"] = "audio_shorter_than_horizon"
            report["horizons"].append(row)
            continue
        prefix = env[:, :frames]
        feats, levels, depths = window_features(prefix)
        n_win = frames // w
        early, late = slice(0, n_seg), slice(n_win - n_seg, n_win)
        seg_frames = int(SEG_S * ENV_SR)
        live_early = liveliness(prefix[:, :seg_frames])
        live_late = liveliness(prefix[:, frames - seg_frames:])
        early_level = float(np.median(levels[early]))
        row.update(drift_test(feats[early], feats[late], seed=seed))
        row["level_change_db"] = float(np.median(levels[late]) - early_level)
        row["dropout_fraction"] = float(np.mean(levels < early_level - DROPOUT_DB))
        row["liveliness_early"] = live_early
        row["liveliness_late"] = live_late
        row["liveliness_kept"] = live_late / live_early if live_early > 0.01 else None
        row["repetition"] = repetition(prefix)
        row["seams"] = [seam_score(prefix, s) for s in strides]
        if motion is not None:
            row["sound_motion"] = coupling(prefix, motion, motion_rate, regime=regime)
        row["status"] = "scored"
        report["horizons"].append(row)
    return report


def read_wav(path):
    from scipy.io import wavfile
    sr, data = wavfile.read(path)
    if data.dtype.kind == "i":
        data = data / float(np.iinfo(data.dtype).max)
    elif data.dtype.kind == "u":
        data = (data - 128.0) / 128.0
    return data, sr


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("wav", type=Path, help="decoded audio (use FFmpeg for other containers)")
    parser.add_argument("--horizons", nargs="+", type=int, default=[60, 120, 240])
    parser.add_argument("--strides", nargs="*", type=float, default=[],
                        help="known chunk strides in seconds")
    parser.add_argument("--motion", type=Path, help=".npy material-region motion envelope")
    parser.add_argument("--motion-rate", type=float)
    parser.add_argument("--regime")
    args = parser.parse_args()
    data, sr = read_wav(args.wav)
    motion = np.load(args.motion) if args.motion else None
    report = analyze(data, sr, args.horizons, args.strides, motion, args.motion_rate, args.regime)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
