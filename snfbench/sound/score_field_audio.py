#!/usr/bin/env python3
"""Sound measures on real field recordings: the false-alarm side of the sound suite (2026-12-03).

Each recording (any container FFmpeg reads) is decoded to 48 kHz mono 16-bit WAV and cut into
consecutive 240 s segments starting at 0, 240, 480 s, ... (at most --max-segments). Every segment is
scored by snfbench/sound/audio_texture_metrics.analyze at 60, 120 and 240 s, with seam strides 5 and 8 s (a
real recording has no chunk seams, so any seam signal is a false alarm). Segments of one recording
share a site and session: they are within-site replicates, not independent sources. Output:
OUT/<stem>.json, never overwritten.

    python snfbench/sound/score_field_audio.py work/audio/field/raw/*.flac
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

RELEASE = Path(__file__).resolve().parents[2]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
OUT = ROOT / 'work/audio/field/scores'
FFMPEG = _P.FFMPEG
SEG_S, SR = 240, 48000


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def decode(path):
    raw = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(SR),
                          '-f', 's16le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('files', nargs='+', type=Path)
    a.add_argument('--max-segments', type=int, default=8)
    args = a.parse_args()
    _P.use_code_dirs()
    import audio_texture_metrics as A
    OUT.mkdir(parents=True, exist_ok=True)
    for f in args.files:
        out = OUT / f'{f.stem}.json'
        if out.exists():
            print(f'skip {out} (exists)')
            continue
        x = decode(f)
        n = min(args.max_segments, int(len(x) // (SEG_S * SR)))
        segs = []
        for k in range(n):
            seg = x[k * SEG_S * SR:(k + 1) * SEG_S * SR]
            rep = A.analyze(seg, SR, (60, 120, 240), (5.0, 8.0))
            segs.append(dict(start_s=k * SEG_S, rms=float(np.sqrt(np.mean(seg ** 2))), report=rep))
        out.write_text(json.dumps(dict(file=str(f), sha256=sha(f), duration_s=len(x) / SR, segments=segs,
                                       role='real-recording false-alarm readout; development; segments share a site',
                                       scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
                                       metrics_sha256=sha(RELEASE / 'snfbench/sound/audio_texture_metrics.py')),
                                  indent=1, allow_nan=False) + '\n')
        print(f'{f.name}: {n} segments')


if __name__ == '__main__':
    main()
