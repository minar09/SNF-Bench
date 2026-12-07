#!/usr/bin/env python3
"""Sound follows motion on real fixed-camera footage: matched vs wrong pairings (2026-12-03). CPU.

For each real video with its own synchronous sound (the two Commons recordings in field/raw), cut into
consecutive 240 s segments as in score_field_audio.py:
  - motion trace at 16 fps: mean |frame-to-frame luminance change| inside the material region, at 288 px
    high. The region is the frozen v1.1 split (snf_task_metrics.build_masks: Otsu, morphology) applied to
    the mean frame difference over the segment's first 12% (frame difference stands in for RAFT flow);
  - `coupling` (audio_texture_metrics) of each segment's sound against (a) its own motion, (b) the motion
    of every other segment of the same video, (c) every segment of the other video.
(a) should sit high in its block-shift null; (b) and (c) are wrong pairings and should not. Segments of one
video share a site: these are 2 sources, not independent samples. Output: field/coupling/COUPLING.json
(never overwritten) and traces in field/coupling/traces/. Development data.

    python snfbench/sound/score_field_coupling.py
"""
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
FIELD = ROOT / 'work/audio/field'
OUT = FIELD / 'coupling'
FFMPEG = _P.FFMPEG
VIDEOS = ('santa_rosa_island_waves.webm', 'mount_rainier_holiday_hearth.webm')
SEG_S, FPS, H, W, SR = 240, 16, 288, 512, 48000
MAX_SEG = 8


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def segment_frames(path, start):
    raw = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-ss', str(start), '-i', str(path), '-t', str(SEG_S),
                          '-an', '-vf', f'fps={FPS},scale={W}:{H}:flags=area', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32)


def decode_audio(path):
    raw = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(SR),
                          '-f', 's16le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def main():
    _P.use_code_dirs()
    import _paths
    _paths.bootstrap_metric_imports()
    import snf_task_metrics as S
    import audio_texture_metrics as A
    done = OUT / 'COUPLING.json'
    if done.exists():
        raise SystemExit(f'{done} exists')
    (OUT / 'traces').mkdir(parents=True, exist_ok=True)
    segs = []
    for name in VIDEOS:
        path = FIELD / 'raw' / name
        x = decode_audio(path)
        n = min(MAX_SEG, int(len(x) // (SEG_S * SR)))
        for k in range(n):
            fr = segment_frames(path, k * SEG_S)
            d = np.abs(np.diff(fr, axis=0))
            win = max(S.MIN_WIN, int(len(fr) * S.WIN_FRAC))
            dyn, static = S.build_masks(d[:win].mean(0))
            motion = np.concatenate([[d[0][dyn].mean()], d[:, dyn].mean(1)])
            tr = OUT / 'traces' / f'{Path(name).stem}__{k}.npy'
            np.save(tr, motion)
            env = A.band_envelopes(A.to_mono_rate(x[k * SEG_S * SR:(k + 1) * SEG_S * SR], SR))
            segs.append(dict(video=name, k=k, start_s=k * SEG_S, env=env, motion=motion, trace=str(tr.relative_to(ROOT)),
                             dyn_frac=float(dyn.mean()), frames=len(fr)))
            print(f'{name} segment {k}: frames {len(fr)} material {dyn.mean():.3f}', flush=True)
            del fr, d
    rows = []
    for a in segs:
        for b in segs:
            kind = 'matched' if a is b else ('same_video_other_time' if a['video'] == b['video'] else 'other_video')
            c = A.coupling(a['env'], b['motion'], FPS)
            rows.append(dict(sound=f'{a["video"]}#{a["k"]}', motion=f'{b["video"]}#{b["k"]}', kind=kind,
                             **{k: c.get(k) for k in ('status', 'correlation', 'null_mean', 'percentile', 'shifts')}))
    summary = {}
    for kind in ('matched', 'same_video_other_time', 'other_video'):
        for name in VIDEOS:
            p = [r['percentile'] for r in rows if r['kind'] == kind and r['sound'].startswith(name) and r['status'] == 'scored']
            st = [r['status'] for r in rows if r['kind'] == kind and r['sound'].startswith(name)]
            summary[f'{kind}/{name}'] = dict(n=len(st), scored=len(p),
                                             median_percentile=float(np.median(p)) if p else None,
                                             at_least_0_95=int(sum(q >= 0.95 for q in p)),
                                             statuses=sorted(set(st)))
    done.write_text(json.dumps(dict(
        role='real-footage reference for sound follows motion; development; segments of one video share a site',
        sources={n: dict(path=str((FIELD / 'raw' / n).relative_to(ROOT)), sha256=sha(FIELD / 'raw' / n)) for n in VIDEOS},
        motion='mean |frame difference| in the material region (v1.1 build_masks on the mean frame difference of the '
               'first 12%), 16 fps, 288x512 gray',
        segments=[{k: v for k, v in s.items() if k not in ('env', 'motion')} for s in segs],
        summary=summary, pairs=rows, scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
        metrics_sha256=sha(RELEASE / 'snfbench/sound/audio_texture_metrics.py')), indent=1, allow_nan=False) + '\n')
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
