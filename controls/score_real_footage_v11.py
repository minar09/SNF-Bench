#!/usr/bin/env python3
"""Frozen SNF v1.1 on real fixed-camera footage: the healthy floor for picture drift (2026-12-03).

The two Commons videos in the sound field set (surf, fireplace; fixed camera, synchronous sound) are cut
into consecutive 240 s segments. For each segment, 60, 120 and 240 s prefixes are re-encoded like the cohort
(16 fps, 832 px wide, libx264 CRF 17) and scored exactly as the stored cohort records are: the frozen v1.1
automatic path, regions from each prefix's own first 12%. The minute-by-minute view of
score_fixed_region_t2v.py (fixed 60 s regions; adjacent and cumulative ORB drift) is added on the 240 s
prefix. A real fixed camera should give small drift at every horizon; the cohort's values are read
against this floor. Segments of one video share a site (2 sources).

    python controls/score_real_footage_v11.py --prep                       # CPU: cut and encode all prefixes
    python controls/score_real_footage_v11.py --video santa_rosa_island_waves --k 0 --gpu 3
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

RELEASE = Path(__file__).resolve().parents[1]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
RAW = ROOT / 'work/audio/field/raw'
OUT = ROOT / 'work/controls/real_footage'
FFMPEG = _P.FFMPEG
VIDEOS = {'santa_rosa_island_waves': 'santa_rosa_island_waves.webm',
          'mount_rainier_holiday_hearth': 'mount_rainier_holiday_hearth.webm'}
SEGMENTS = {'santa_rosa_island_waves': 5, 'mount_rainier_holiday_hearth': 8}
SEG_S = 240
HORIZONS = (60, 120, 240)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def prep():
    index = []
    for stem, name in VIDEOS.items():
        src = RAW / name
        for k in range(SEGMENTS[stem]):
            d = OUT / f'{stem}__{k}'
            d.mkdir(parents=True, exist_ok=True)
            for h in HORIZONS:
                p = d / f'p{h:03d}.mp4'
                if not p.exists():
                    tmp = d / f'.p{h:03d}.mp4'
                    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-y', '-ss', str(k * SEG_S), '-i', str(src),
                                    '-t', str(h), '-an', '-vf', 'fps=16,scale=832:-2:flags=area', '-c:v', 'libx264',
                                    '-crf', '17', '-pix_fmt', 'yuv420p', str(tmp)], check=True)
                    tmp.replace(p)
                index.append(dict(video=stem, k=k, start_s=k * SEG_S, horizon_s=h, path=str(p.relative_to(ROOT)),
                                  sha256=sha(p)))
            print(stem, k, flush=True)
    (OUT / 'PREP.json').write_text(json.dumps(dict(
        sources={s: dict(path=str((RAW / n).relative_to(ROOT)), sha256=sha(RAW / n)) for s, n in VIDEOS.items()},
        encode='ffmpeg -ss start -t horizon, fps=16, scale=832:-2 (area), libx264 CRF 17 yuv420p, no audio',
        prefixes=index, preparer=str(Path(__file__).resolve().relative_to(RELEASE)), preparer_sha256=sha(__file__)), indent=1) + '\n')


def score(stem, k, gpu):
    os.environ['CUDA_VISIBLE_DEVICES'] = str(gpu)
    _P.use_code_dirs()
    import numpy as np
    import torch
    import _paths
    _paths.bootstrap_metric_imports()
    os.environ.setdefault('VBENCH_CACHE_DIR', _paths.vbench_cache())
    import snf_task_metrics as S
    import snf_metrics_v11 as V11
    from score_fixed_region_t2v import BAND, orb_drift_ref
    prepd = json.loads((OUT / 'PREP.json').read_text())
    rows = {r['horizon_s']: r for r in prepd['prefixes'] if r['video'] == stem and r['k'] == k}
    for h, r in rows.items():
        if sha(ROOT / r['path']) != r['sha256']:
            raise SystemExit(f'{r["path"]}: sha256 differs from PREP.json')
    out = OUT / f'{stem}__{k}' / 'SCORE.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    band = json.loads(BAND.read_text())
    unrelated = sorted(r['drift'] for r in band['records'] if r['kind'] == 'unrelated' and r['drift'] is not None)
    band_lo = float(np.percentile(unrelated, 25))
    t0 = time.time()
    raft = S.load_raft('cuda')
    records = {}
    for h in HORIZONS:
        with torch.no_grad():
            records[str(h)] = V11.process_video(raft, str(ROOT / rows[h]['path']), 'cuda')
        torch.cuda.empty_cache()
    tens, _ = S.read_frames(str(ROOT / rows[60]['path']), 'cuda')
    win = max(S.MIN_WIN, int(len(tens) * S.WIN_FRAC))
    with torch.no_grad():
        early = np.mean([S.flow_mag(raft, tens[i], tens[i + 1]).astype(np.float32)
                         for i in range(min(win, len(tens) - 1))], 0)
    dyn, static = S.build_masks(early)
    del tens
    torch.cuda.empty_cache()
    _, g240 = S.read_frames(str(ROOT / rows[240]['path']), 'cpu')
    per_min = len(g240) // 4
    w = max(S.MIN_WIN, int(per_min * S.WIN_FRAC))
    minutes = []
    for m in range(4):
        start, end = m * per_min, min((m + 1) * per_min, len(g240))
        late = list(range(end - w, end))
        cum = orb_drift_ref(S, g240, static, 0, late)
        minutes.append(dict(minute=m + 1, adjacent_drift=orb_drift_ref(S, g240, static, start, late),
                            cumulative_drift=cum, in_unrelated_band=None if cum is None else bool(cum >= band_lo)))
    out.write_text(json.dumps(dict(
        status='complete', role='real fixed-camera footage under the frozen v1.1 scorer; development; 2 sites',
        video=stem, k=k, start_s=k * SEG_S, inputs={str(h): rows[h] for h in HORIZONS}, records=records,
        minutes_fixed_regions=dict(mask_dyn_frac=float(dyn.mean()), mask_static_frac=float(static.mean()), minutes=minutes),
        scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
        v11_sha256=sha(RELEASE / 'snfbench/picture/snf_metrics_v11.py'), wall_s=round(time.time() - t0), gpu=gpu),
        indent=1, allow_nan=False) + '\n')
    print(json.dumps({h: {q: records[h][q] for q in ('fBD', 'BFR', 'FP', 'static_frac')} for h in records}))


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--prep', action='store_true')
    a.add_argument('--video', choices=tuple(VIDEOS))
    a.add_argument('--k', type=int)
    a.add_argument('--gpu', type=int, choices=(2, 3))
    args = a.parse_args()
    if args.prep:
        prep()
    else:
        score(args.video, args.k, args.gpu)


if __name__ == '__main__':
    main()
