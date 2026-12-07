#!/usr/bin/env python3
"""Score a soundtrack with the five SNF-Bench++ sound measures at 1, 2 and 4 minutes (CPU).

The track (any container ffmpeg reads; WAV is read directly) is decoded to 48 kHz mono and scored by
snfbench/sound/audio_texture_metrics.analyze on its first 60, 120 and 240 s: Sound Drift (late against
early texture statistics, with a shuffled-window null), Liveliness Kept, level change and dropouts,
Replay (repeated 3 s stretches) and, if you give the generator's chunk strides, Seams. Every measure
compares the track with itself; none needs a reference recording.

    python -m snfbench.score_audio soundtrack.wav --strides 8 --out soundtrack.SOUND.json

Reading the numbers: the thresholds are development values from synthetic known answers. On real
recordings from 22 sites (scores/sound/field/), Seams and Replay stayed nearly quiet, but Sound Drift and
the level change varied widely, so use those two to compare cohorts, not to flag one file. For sound-follows-motion against the
picture, see snfbench/sound/score_generated_audio.py.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

REL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REL))
from snfbench import paths as P  # noqa: E402
import audio_texture_metrics as A  # noqa: E402  (snfbench/sound, put on sys.path by snfbench.paths)

SR = 48000


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def decode(path):
    import numpy as np
    if path.suffix.lower() == '.wav':
        x, sr = A.read_wav(path)
        x = np.asarray(x, np.float64)
        return (x.mean(1) if x.ndim == 2 else x), sr
    raw = subprocess.run([P.FFMPEG, '-nostdin', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(SR),
                          '-f', 's16le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0, SR


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('audio', type=Path, help='audio file, or a video with a sound track')
    ap.add_argument('--horizons', type=float, nargs='+', default=[60, 120, 240])
    ap.add_argument('--strides', type=float, nargs='*', default=[], help='known chunk strides in seconds (seams)')
    ap.add_argument('--out', type=Path, help='output JSON (default: <audio>.SOUND.json)')
    args = ap.parse_args()
    x, sr = decode(args.audio)
    dur = len(x) / sr
    horizons = [h for h in args.horizons if h <= dur + 1e-6] or [round(dur * 4) / 4]
    rep = A.analyze(x, sr, tuple(horizons), tuple(args.strides))
    rep.update(input_sha256=sha(args.audio), duration_s=dur, measures='snfbench/sound/audio_texture_metrics.py',
               measures_sha256=sha(P.SOUND / 'audio_texture_metrics.py'))
    out = args.out or args.audio.with_name(args.audio.name + '.SOUND.json')
    out.write_text(json.dumps(rep, indent=1, allow_nan=False, default=float) + '\n')
    for h in rep['horizons']:
        if 'drift_z' not in h:
            print(f'{h["horizon_s"]:6.1f} s  {h.get("status")}')
            continue
        seams = ', '.join(f'{s["stride_s"]:g} s: {s["seam_z"]:.1f}' for s in h.get('seams', []))
        lk = h['liveliness_kept']
        print(f'{h["horizon_s"]:6.1f} s  Sound Drift z {h["drift_z"]:.1f} (p {h["p"]:.3f})  Liveliness Kept '
              f'{"--" if lk is None else f"{lk:.2f}"}  level {h["level_change_db"]:+.1f} dB  Replay '
              f'{h["repetition"]["repeated_fraction"]:.2f}' + (f'  Seams z [{seams}]' if seams else ''))
    print(f'wrote {out}')


if __name__ == '__main__':
    main()
