#!/usr/bin/env python3
"""Known-answer test of the frozen SNF v1.1 picture scorer on synthetic clips (CPU, no model weights).

The frozen files in snfbench/picture/ are imported unchanged. RAFT is replaced by a deterministic CPU
optical flow (OpenCV Farneback) behind the same call signature, so the test exercises everything the
scorer does after the flow: masks, similarity compensation, Background Drift (ORB, flow-free), Background
Motion, Late Material Motion and Motion Kept. Paper scores use RAFT; this checks the pipeline, not RAFT.

Clips (832x480, 16 fps, 24 s; written to a temporary folder at run time and deleted afterwards):
  healthy      textured still background, a band of material that scrolls steadily downward
  drift        the same, with the whole frame translated 0.5 px per frame (a camera that drifts)
  freeze       the same as healthy, but the material stops halfway through

Expected answers
  * healthy: no Background Drift (< 0.2 % of the diagonal); Motion Kept close to 1.
  * drift: Background Drift equals the injected displacement over the late window (within 15 %),
    Background Motion rises at least 5x, and Late Material Motion stays within 25 % of healthy
    (compensation removes the camera motion from the material).
  * freeze: Motion Kept below 0.3 and Late Material Motion below 30 % of healthy; no drift.
  * unit checks: masks recover a known moving rectangle; the similarity fit recovers a known rotation
    and scale.

    python tests/picture_known_answer.py
"""
import sys
sys.dont_write_bytecode = True   # keep the release folder free of __pycache__
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import types

os.environ['CUDA_VISIBLE_DEVICES'] = ''
REL = Path(__file__).resolve().parents[1]
PICTURE = REL / 'snfbench' / 'picture'

import cv2  # noqa: E402
import numpy as np  # noqa: E402

W, H, FPS, SECONDS = 832, 480, 16, 24
MATERIAL_ROWS = (180, 300)
SPEED = 3.0          # material, px per frame (downward)
DRIFT = 0.5          # camera, px per frame (to the right)


def install_stubs():
    """Stand-ins for the RAFT source (core.*) and, if absent, easydict and torch."""
    core, raft, uc, ucu = (types.ModuleType(n) for n in ('core', 'core.raft', 'core.utils_core', 'core.utils_core.utils'))

    class RAFT:  # never called: the test passes its own flow model to process_video
        def __init__(self, *a, **k):
            raise RuntimeError('RAFT is stubbed in the smoke test')

    class InputPadder:
        def __init__(self, dims):
            pass

        def pad(self, *xs):
            return xs

        def unpad(self, x):
            return x
    raft.RAFT, ucu.InputPadder = RAFT, InputPadder
    core.raft, core.utils_core, uc.utils = raft, uc, ucu
    sys.modules.update({'core': core, 'core.raft': raft, 'core.utils_core': uc, 'core.utils_core.utils': ucu})
    try:
        import easydict  # noqa: F401
    except ImportError:
        ed = types.ModuleType('easydict')
        ed.EasyDict = dict
        sys.modules['easydict'] = ed
    try:
        import torch  # noqa: F401
        return True
    except ImportError:
        t = types.ModuleType('torch')
        t.no_grad = lambda: (lambda f: f)
        sys.modules['torch'] = t
        return False


class FarnebackFlow:
    """Callable with RAFT's test-mode signature: model(a, b, iters=..., test_mode=True) -> (_, flow[1,2,H,W])."""

    def __call__(self, a, b, iters=20, test_mode=True):
        import torch

        def gray(x):
            rgb = x[0].permute(1, 2, 0).cpu().numpy().clip(0, 255).astype(np.uint8)
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        f = cv2.calcOpticalFlowFarneback(gray(a), gray(b), None, 0.5, 4, 21, 5, 7, 1.5, 0)
        return None, torch.from_numpy(f).permute(2, 0, 1)[None].float()


def texture(rng, h, w, block):
    small = rng.integers(30, 226, size=(h // block + 2, w // block + 2)).astype(np.uint8)
    big = cv2.resize(small, (small.shape[1] * block, small.shape[0] * block), interpolation=cv2.INTER_NEAREST)
    big = cv2.GaussianBlur(big, (3, 3), 0)
    return big[:h, :w]


def write_clip(path, kind):
    rng = np.random.default_rng(7)
    bg = texture(rng, H, W, 12)
    r0, r1 = MATERIAL_ROWS
    strip = texture(np.random.default_rng(11), (r1 - r0) + int(SPEED * FPS * SECONDS) + 8, W, 6)
    n = FPS * SECONDS
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
    for t in range(n):
        frame = bg.copy()
        tt = t if kind != 'freeze' else min(t, n // 2)
        off = int(round(SPEED * tt))
        # scrolling downward: content moves to larger y over time, so the window moves up the strip
        top = strip.shape[0] - (r1 - r0) - off - 1
        frame[r0:r1] = strip[top:top + (r1 - r0)]
        if kind == 'drift':
            M = np.float32([[1, 0, DRIFT * t], [0, 1, 0]])
            frame = cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        vw.write(cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR))
    vw.release()


def expected_drift(S, F, win):
    """Mean displacement over the late window, % of the scored frame diagonal (the scorer's own geometry)."""
    interval = max(1, round(FPS / S.SAMPLE_FPS))
    scale = S.MAX_H / H
    w_s = int(round(W * scale))
    diag = math.hypot(S.MAX_H, w_s)
    late = range(F - win, F)
    return float(np.mean([DRIFT * interval * j * scale for j in late]) / diag * 100.0)


def check(cond, msg, results):
    results.append((bool(cond), msg))
    print(('  ok    ' if cond else '  FAIL  ') + msg, flush=True)


def main():
    have_torch = install_stubs()
    sys.path.insert(0, str(PICTURE))
    import snf_task_metrics as S
    import snf_metrics_v11 as V11
    results = []

    # ---- unit: masks recover a known moving rectangle
    early = np.full((288, 512), 0.05, np.float32)
    early[100:200, 150:400] = 3.0
    dyn, static = S.build_masks(early)
    truth = np.zeros_like(dyn)
    truth[100:200, 150:400] = True
    iou = (dyn & truth).sum() / (dyn | truth).sum()
    check(iou > 0.9 and not (static & truth).any(), f'masks: moving rectangle recovered (IoU {iou:.3f})', results)

    # ---- unit: similarity fit recovers rotation and scale
    hh, ww = 288, 512
    gx, gy = np.meshgrid(np.arange(ww, dtype=np.float32), np.arange(hh, dtype=np.float32))
    th, sc, tx, ty = math.radians(0.5), 1.01, 1.5, -0.7
    xw = sc * (math.cos(th) * gx - math.sin(th) * gy) + tx
    yw = sc * (math.sin(th) * gx + math.cos(th) * gy) + ty
    flow = np.stack([xw - gx, yw - gy], -1).astype(np.float32)
    d, mode, ratio, rot, scale = V11.estimate_similarity(flow, np.ones((hh, ww), bool), np.random.default_rng(0))
    check(mode == 'similarity' and abs(rot - 0.5) < 0.02 and abs(scale - sc) < 1e-3 and np.abs(d - flow).max() < 0.05,
          f'similarity fit: rotation {rot:.3f} deg (0.5), scale {scale:.4f} (1.01), inliers {ratio:.2f}', results)

    # ---- unit: Background Drift (ORB, flow-free) reads a known translation
    rng = np.random.default_rng(3)
    g0 = texture(rng, 288, 499, 8)
    shift = 6.0
    g1 = cv2.warpAffine(g0, np.float32([[1, 0, shift], [0, 1, 0]]), (499, 288), borderMode=cv2.BORDER_REFLECT)
    st = np.zeros((288, 499), bool)
    st[20:268, 30:469] = True
    fbd = S.orb_drift([g0, g1], st, [1])
    exp = shift / math.hypot(288, 499) * 100
    check(fbd is not None and abs(fbd - exp) < 0.05, f'Background Drift on a {shift:.0f} px shift: {fbd:.3f} (expected {exp:.3f}) % diag', results)

    if not have_torch:
        print('  skip  end-to-end clips: PyTorch is not installed (pip install torch --index-url '
              'https://download.pytorch.org/whl/cpu)')
    else:
        tmp = Path(tempfile.mkdtemp(prefix='snfbench_picture_'))
        try:
            model = FarnebackFlow()
            res = {}
            for kind in ('healthy', 'drift', 'freeze'):
                p = tmp / f'{kind}.mp4'
                write_clip(p, kind)
                res[kind] = V11.process_video(model, str(p), 'cpu')
                r = res[kind]
                print(f'  {kind:8s} fBD {r["fBD"]:.3f}  BFR {r["BFR"]:.3f}  MCFF_late {r["MCFF_late"]:.3f}  '
                      f'FP {r["FP"]:.3f}  static {r["static_frac"]:.2f}', flush=True)
            h, dr, fr = res['healthy'], res['drift'], res['freeze']
            F = h['n_frames_sampled']
            win = max(S.MIN_WIN, int(F * S.WIN_FRAC))
            exp = expected_drift(S, F, win)
            check(h['fBD'] is not None and h['fBD'] < 0.2, f'healthy: no Background Drift ({h["fBD"]:.3f} % diag)', results)
            check(0.85 <= h['FP'] <= 1.15, f'healthy: Motion Kept near 1 ({h["FP"]:.3f})', results)
            check(dr['fBD'] is not None and abs(dr['fBD'] - exp) / exp < 0.15,
                  f'drift: Background Drift {dr["fBD"]:.2f} vs injected {exp:.2f} % diag', results)
            check(dr['BFR'] > 5 * h['BFR'], f'drift: Background Motion rises {dr["BFR"] / max(h["BFR"], 1e-9):.1f}x', results)
            check(abs(dr['MCFF_late'] - h['MCFF_late']) / h['MCFF_late'] < 0.25,
                  f'drift: Late Material Motion unchanged ({dr["MCFF_late"]:.2f} vs {h["MCFF_late"]:.2f})', results)
            check(fr['FP'] < 0.3 and fr['MCFF_late'] < 0.3 * h['MCFF_late'],
                  f'freeze: Motion Kept {fr["FP"]:.3f}, Late Material Motion {fr["MCFF_late"]:.2f}', results)
            check(fr['fBD'] is not None and fr['fBD'] < 0.2, f'freeze: no Background Drift ({fr["fBD"]:.3f})', results)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    failed = [m for ok, m in results if not ok]
    print(f'picture known answer: {len(results) - len(failed)}/{len(results)} checks passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
