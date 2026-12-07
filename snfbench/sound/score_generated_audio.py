#!/usr/bin/env python3
"""Sound measures on the chunked MMAudio tracks of the seed-17 cohort (2026-12-03). CPU only.

For every finished generated/<track>/<model>__<scene>/GEN.json without a score, and for each variant (hard
cuts every 8 s, 1 s crossfades every 7 s):
  - snfbench/sound/audio_texture_metrics.analyze at 60 s, 120 s and the video's own end (239.75 s for 3,837-frame
    rollouts: the 240 s horizon is not reachable), seams at 5, 7 and 8 s strides;
  - sound follows motion: `coupling` against the rollout's own material-motion trace.
The motion trace is the mean absolute frame-to-frame luminance change inside the material region of the
60 s opening (opening_masks/<track>/<model>__<scene>.npz, the frozen v1.1 automatic split at 288 px), at
the video's 16 fps; it is saved to traces/ so a wrong-scene pairing can reuse it. Output never overwritten:
generated_scores/<track>/<model>__<scene>.json. Development data.

    python snfbench/sound/score_generated_audio.py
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
AUD = ROOT / 'work/audio'
MASKS = ROOT / 'work/controls/opening_masks'
FFMPEG = _P.FFMPEG
FPS = 16
STRIDES = (5.0, 7.0, 8.0)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def motion_trace(video, mask):
    h, w = mask.shape
    p = subprocess.Popen([FFMPEG, '-nostdin', '-v', 'error', '-i', str(video), '-vf', f'scale={w}:{h}:flags=area',
                          '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE)
    out, prev = [], None
    while True:
        buf = p.stdout.read(h * w)
        if len(buf) < h * w:
            break
        f = np.frombuffer(buf, np.uint8).reshape(h, w).astype(np.float32)
        out.append(0.0 if prev is None else float(np.abs(f - prev)[mask].mean()))
        prev = f
    if p.wait() != 0:
        raise RuntimeError(f'ffmpeg failed on {video}')
    out[0] = out[1]
    return np.array(out)


def main():
    _P.use_code_dirs()
    import audio_texture_metrics as A
    for gen in sorted((AUD / 'generated').glob('*/*/GEN.json')):
        g = json.loads(gen.read_text())
        if g.get('status') != 'complete':
            continue
        track, stem = gen.parent.parent.name, gen.parent.name
        out = AUD / 'generated_scores' / track / f'{stem}.json'
        if out.exists():
            continue
        video = ROOT / g['video']
        if sha(video) != g['video_sha256']:
            raise SystemExit(f'{video}: sha256 differs from GEN.json')
        mask_npz = MASKS / track / f'{stem}.npz'
        tr_path = AUD / 'traces' / track / f'{stem}.npy'
        if tr_path.exists():
            motion = np.load(tr_path)
        else:
            motion = motion_trace(video, np.load(mask_npz)['dyn'].astype(bool))
            tr_path.parent.mkdir(parents=True, exist_ok=True)
            np.save(tr_path, motion)
        end_h = min(240.0, np.floor(g['samples'] / g['sample_rate'] * 4) / 4)
        rep = dict(status='complete', role='sound measures on chunked MMAudio tracks; development data',
                   track=track, stem=stem, gen=str(gen.relative_to(ROOT)), gen_sha256=sha(gen),
                   video=g['video'], mask=str(mask_npz.relative_to(ROOT)), mask_sha256=sha(mask_npz),
                   motion_trace=dict(path=str(tr_path.relative_to(ROOT)), rate=FPS, n=len(motion),
                                     what='mean |frame-to-frame luminance change| inside the 60 s opening material region'),
                   horizons_s=[60, 120, end_h], strides_s=list(STRIDES),
                   scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
                   metrics_sha256=sha(RELEASE / 'snfbench/sound/audio_texture_metrics.py'), variants={})
        for variant, v in g['variants'].items():
            wav = ROOT / v['wav']
            if sha(wav) != v['wav_sha256']:
                raise SystemExit(f'{wav}: sha256 differs from GEN.json')
            x, sr = A.read_wav(wav)
            rep['variants'][variant] = A.analyze(np.asarray(x, np.float64), sr, (60, 120, end_h), STRIDES,
                                                 motion=motion, motion_rate=FPS)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, indent=1, allow_nan=False) + '\n')
        last = {k: next(h for h in r['horizons'] if h['horizon_s'] == end_h) for k, r in rep['variants'].items()}
        print(stem, {k: dict(drift_z=round(h['drift_z'], 1), seams=[round(s['seam_z'], 1) for s in h['seams']],
                             couple=h['sound_motion'].get('percentile', h['sound_motion']['status']))
                     for k, h in last.items()}, flush=True)


if __name__ == '__main__':
    main()
