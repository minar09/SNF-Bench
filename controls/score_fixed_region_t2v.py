#!/usr/bin/env python3
"""Fixed-region control for one matched 240 s T2V rollout (2026-12-03).

The frozen v1.1 T2V scorer builds its background/material regions from the first 12% of each scored
file, so the 60, 120 and 240 s prefixes of one rollout are measured on different regions (opening
windows of about 7, 14 and 29 s). This control removes that: it builds the regions once, exactly as
the 60 s score does (Otsu on mean RAFT flow over the first 12% of the 60 s prefix's sampled pairs),
and reuses them unchanged for all three prefixes. The 60 s result is therefore a parity check against
the stored record; only 120 s and 240 s can change.

It also reports, on the 240 s file and the same fixed background region:
  * minute-by-minute drift: ORB/RANSAC median displacement (% of the diagonal, as fBD) between the
    first sampled frame of each minute and the last 12% of that minute (does the view keep moving?);
  * cumulative drift from frame 0 at the end of every minute, and the first minute whose value
    enters the empirical unrelated-scene band (tables/drift_unrelated_scene_control.json).

Stored scores are never modified; output goes to OUT/<model>/<scene>/SCORE.json.

    python controls/score_fixed_region_t2v.py --model causvid --scene cf01 --gpu 3
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

RELEASE = Path(__file__).resolve().parents[1]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
STAGE = ROOT / 'work/seed17'
OUT = ROOT / 'work/controls/fixed_region/t2v'
BAND = ROOT / 'tables/drift_unrelated_scene_control.json'
HORIZONS = ('60', '120', '240')
PARITY_KEYS = ('fBD', 'BFR', 'FP', 'MCFF_early', 'MCFF_late', 'static_frac')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def orb_drift_ref(S, grays, static, ref, idx):
    """S.orb_drift with an arbitrary reference frame (ref=0 reproduces S.orb_drift)."""
    import cv2
    import numpy as np
    H, W = grays[0].shape
    diag = np.sqrt(H ** 2 + W ** 2)
    orb = cv2.ORB_create(nfeatures=1500)
    mask = static.astype(np.uint8) * 255
    kp0, des0 = orb.detectAndCompute(grays[ref], mask)
    if des0 is None or len(kp0) < 12:
        return None
    bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    disps = []
    for i in idx:
        kp1, des1 = orb.detectAndCompute(grays[i], mask)
        if des1 is None or len(kp1) < 12:
            continue
        matches = bf.match(des0, des1)
        if len(matches) < 12:
            continue
        p0 = np.float32([kp0[m.queryIdx].pt for m in matches])
        p1 = np.float32([kp1[m.trainIdx].pt for m in matches])
        Hm, inl = cv2.findHomography(p0, p1, cv2.RANSAC, 3.0)
        if inl is None or inl.sum() < 8:
            d = np.linalg.norm(p1 - p0, axis=1)
        else:
            inl = inl.ravel().astype(bool)
            d = np.linalg.norm(p1[inl] - p0[inl], axis=1)
        disps.append(np.median(d))
    return float(np.mean(disps) / diag * 100.0) if disps else None


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--model', required=True)
    a.add_argument('--scene', required=True)
    a.add_argument('--gpu', required=True, type=int, choices=(2, 3))
    args = a.parse_args()
    os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    _P.use_code_dirs()
    import numpy as np
    import torch
    import _paths
    _paths.bootstrap_metric_imports()
    import snf_task_metrics as S
    import snf_metrics_v11 as V11

    src = STAGE / 'raw_matched_2026_11_10/t2v' / args.model / args.scene / 'snf/SCORE.json'
    stored = json.loads(src.read_text())
    if stored.get('status', 'complete') != 'complete' or stored.get('metric_spec') != '1.1':
        raise SystemExit(f'{src}: not a complete v1.1 record')
    out = OUT / args.model / args.scene / 'SCORE.json'
    if out.exists():
        raise SystemExit(f'{out} exists; refusing to overwrite')
    paths = {}
    for h in HORIZONS:
        p = STAGE / stored['inputs'][h]['path']
        if sha(p) != stored['inputs'][h]['sha256']:
            raise SystemExit(f'{p}: sha256 differs from the stored record')
        paths[h] = p
    band = json.loads(BAND.read_text())
    unrelated = sorted(r['drift'] for r in band['records'] if r['kind'] == 'unrelated' and r['drift'] is not None)
    band_lo, band_hi = (float(np.percentile(unrelated, q)) for q in (25, 75))

    t0 = time.time()
    device = 'cuda'
    raft = S.load_raft(device)
    # Regions: exactly the frozen 60 s automatic regions.
    tens, grays = S.read_frames(str(paths['60']), device)
    F = len(tens)
    win = max(S.MIN_WIN, int(F * S.WIN_FRAC))
    with torch.no_grad():
        early = np.mean([S.flow_mag(raft, tens[i], tens[i + 1]).astype(np.float32) for i in range(min(win, F - 1))], 0)
    dyn, static = S.build_masks(early)
    del tens
    torch.cuda.empty_cache()
    prov = dict(mask_source='fixed opening: frozen v1.1 automatic regions of the 60 s prefix '
                            f'(Otsu on mean RAFT flow over its first {win} sampled pairs, ~{win / 8:.1f} s)',
                mask_dyn_frac=float(dyn.mean()), mask_static_frac=float(static.mean()))
    records, parity = {}, {}
    for h in HORIZONS:
        with torch.no_grad():
            r = V11.process_video(raft, str(paths[h]), device, external_masks=(dyn, static), mask_provenance=prov)
        r['metric_spec_version'] = '1.1-fixed-region-control'
        records[h] = r
        torch.cuda.empty_cache()
    old60 = stored['records']['60']
    parity = {k: dict(stored=old60[k], fixed=records['60'][k],
                      abs_diff=None if old60[k] is None or records['60'][k] is None
                      else abs(old60[k] - records['60'][k])) for k in PARITY_KEYS}

    # Minute-by-minute and cumulative drift on the 240 s file, fixed background region.
    _, g240 = S.read_frames(str(paths['240']), 'cpu')
    per_min = len(g240) // 4
    w = max(S.MIN_WIN, int(per_min * S.WIN_FRAC))
    minutes = []
    for k in range(4):
        start, end = k * per_min, min((k + 1) * per_min, len(g240))
        late = list(range(end - w, end))
        cum = orb_drift_ref(S, g240, static, 0, late)
        minutes.append(dict(minute=k + 1, adjacent_drift=orb_drift_ref(S, g240, static, start, late),
                            cumulative_drift=cum,
                            in_unrelated_band=None if cum is None else bool(cum >= band_lo)))
    first_in_band = next((m['minute'] for m in minutes if m['in_unrelated_band']), None)
    result = dict(status='complete', role='control: fixed regions across prefixes; development data',
                  track='t2v', model=args.model, scene=args.scene, seed=17, source_record=str(src.relative_to(ROOT)),
                  source_record_sha256=sha(src), inputs={h: stored['inputs'][h] for h in HORIZONS},
                  scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
                  v11_sha256=sha(RELEASE / 'snfbench/picture/snf_metrics_v11.py'), mask=prov, records=records,
                  stored_records={h: stored['records'][h] for h in HORIZONS}, parity_60=parity,
                  minutes=minutes, unrelated_band=dict(lo=band_lo, hi=band_hi, n=len(unrelated), source=str(BAND.relative_to(ROOT))),
                  first_minute_in_band=first_in_band, n_sampled_240=len(g240), wall_s=round(time.time() - t0),
                  gpu=args.gpu)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, indent=1, allow_nan=False) + '\n')
    tmp.replace(out)
    print(json.dumps(dict(out=str(out), parity_fBD=parity['fBD'], minutes=minutes), default=str))


if __name__ == '__main__':
    main()
