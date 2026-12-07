#!/usr/bin/env python3
"""What does background drift (fBD) read when the late frames come from an unrelated scene?

fBD matches ORB features of frame 0 to late frames, keeps homography inliers, and reports their median
displacement. If a video has been redrawn, matches can be chance matches. This control measures that case on the
18 seed-17 T2V cohort renders, with the matching steps of metric_code/snf_task_metrics.orb_drift:

  self       frame 0 of a video against late frames of the same video
  unrelated  frame 0 of a video against late frames of every other scene by the same system

The flow partition is not recomputed: both cases use one mask (full frame minus the 4 % border), so `self` values
are not the scored fBD values and are compared only with `unrelated` here. Also records the inlier share.

    SNF_DATA_ROOT=<data root> python snfbench/picture/check_drift_unrelated_scenes.py
"""
import glob
import json
import os
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

import sys  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from snfbench import paths as _P  # noqa: E402
ROOT = str(_P.DATA_ROOT)
MAX_H = 288   # as in metric_code/snf_task_metrics.py (not imported: it needs the RAFT package)
SRC = os.path.join(ROOT, 'work', 'seed17', 'videos', 'journal_matched_2026_11_10', 't2v')


def orb_pairs(g0, lates, mask):
    """Same steps as snf_task_metrics.orb_drift, also returning the inlier share of each frame pair."""
    H, W = g0.shape
    orb = cv2.ORB_create(nfeatures=1500)
    m = mask.astype(np.uint8) * 255
    kp0, d0 = orb.detectAndCompute(g0, m)
    bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    out = []
    for g in lates:
        kp1, d1 = orb.detectAndCompute(g, m)
        if d0 is None or d1 is None or len(kp0) < 12 or len(kp1) < 12:
            continue
        ms = bf.match(d0, d1)
        if len(ms) < 12:
            continue
        p0 = np.float32([kp0[x.queryIdx].pt for x in ms]); p1 = np.float32([kp1[x.trainIdx].pt for x in ms])
        _, inl = cv2.findHomography(p0, p1, cv2.RANSAC, 3.0)
        d = np.linalg.norm(p1 - p0, axis=1)
        share = 0. if inl is None else float(inl.mean())
        if inl is not None and inl.sum() >= 8:
            d = d[inl.ravel().astype(bool)]
        out.append((float(np.median(d)) / np.hypot(H, W) * 100, share))
    return (float(np.mean([a for a, _ in out])), float(np.mean([b for _, b in out]))) if out else None


def load(path, late_frac=.12, n_late=24):
    """Frame 0 and evenly spaced late-window grey frames at the size the scorer uses."""
    cap = cv2.VideoCapture(path); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    want = set(np.linspace(int(n * (1 - late_frac)), n - 1, n_late).astype(int)) | {0}
    fr = {}
    for i in range(n):
        ok = cap.grab()
        if i in want and ok:
            f = cap.retrieve()[1]
            f = cv2.resize(f, (round(f.shape[1] * MAX_H / f.shape[0]), MAX_H), interpolation=cv2.INTER_AREA)
            fr[i] = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    idx = sorted(fr)
    return fr[0], [fr[i] for i in idx if i]


def main():
    vids = {tuple(p[len(SRC) + 1:].split('/')[:2]): p for p in glob.glob(os.path.join(SRC, '*', '*', '240s', '*.mp4'))}
    with ProcessPoolExecutor(8) as ex:
        data = dict(zip(vids, ex.map(load, vids.values())))
    cv2.setNumThreads(4)
    H, W = next(iter(data.values()))[0].shape
    mask = np.zeros((H, W), bool); mask[int(.04 * H):H - int(.04 * H), int(.04 * W):W - int(.04 * W)] = True
    rec = []
    for (m, s), (g0, _) in data.items():
        for (m2, s2), (_, late) in data.items():
            if m2 == m:
                r = orb_pairs(g0, late, mask)
                if r:
                    rec.append(dict(model=m, scene=s, late_scene=s2, kind='self' if s == s2 else 'unrelated',
                                    drift=r[0], inlier_share=r[1]))
    out = os.path.join(ROOT, 'work', 'drift_unrelated_scene_control.json')
    json.dump(dict(n_videos=len(data), size=[H, W], records=rec), open(out, 'w'), indent=1)
    for k in ('self', 'unrelated'):
        x = np.array([r['drift'] for r in rec if r['kind'] == k]); y = np.array([r['inlier_share'] for r in rec if r['kind'] == k])
        print(k, len(x), 'drift pct 5/25/50/75/95', np.round(np.percentile(x, [5, 25, 50, 75, 95]), 1), 'inlier share median', round(float(np.median(y)), 3))
    for r in rec:
        if r['kind'] == 'self':
            print(r['scene'], r['model'], round(r['drift'], 1), round(r['inlier_share'], 2))


if __name__ == '__main__':
    main()
