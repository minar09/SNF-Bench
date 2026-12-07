#!/usr/bin/env python3
"""Matched controls (2026-12-03): camera drift x material-only freeze, plus lighting.

Question: does a measure respond to the failure it names and not to the other one? From each seed-17
cohort 60 s prefix (18 T2V + 18 I2V parents) we make five clips. Frames before t0 = 30 s are the
parent's own; from t0 on:

  passthrough          unchanged (same decode/encode as every edit: the comparison partner)
  translate            the whole frame slides linearly to (DX, DY) px at the last frame (camera drift)
  matfreeze            inside the material only, frame t0 is held (feathered edge); background untouched
  translate_matfreeze  matfreeze, then translate (both failures)
  lighting             global gain ramps linearly to GAIN at the last frame (nuisance: nothing should flag)

The material region is the parent's opening automatic region (review_opening_masks.py), upsampled
nearest and dilated by DILATE px. Expected directions are fixed before scoring (EXPECTED below) and
are written into every sidecar. Encoding: libx264 CRF 17, yuv420p, 16 fps, for all modes alike.
Nothing is overwritten. CPU only.

    python controls/build_review_controls.py --jobs 12
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np

RELEASE = Path(__file__).resolve().parents[1]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
CTRL = ROOT / 'work/controls'
MASKS = CTRL / 'opening_masks'
OUT = CTRL / 'matched_controls'
FFMPEG = _P.FFMPEG
FPS, H, W = 16, 480, 832
MODES = ('passthrough', 'translate', 'matfreeze', 'translate_matfreeze', 'lighting')
DX, DY = 24.0, 8.0          # px at the last frame (~2.9% of the width), linear from t0
GAIN = 0.75
DILATE, FEATHER = 5, 3      # px
EXPECTED = {
    'background measures (drift, background motion)': 'up under translate and translate_matfreeze; '
                                                     'within tolerance under matfreeze and lighting',
    'material measures (late material motion, motion kept)': 'down under matfreeze and translate_matfreeze; '
                                                            'within tolerance under translate and lighting',
    'VBench-Long background consistency': 'hypothesis: up or flat under matfreeze (rewards stillness)',
    'VBench-Long dynamic degree': 'down under matfreeze',
    'tolerance': 'paired change vs passthrough smaller than the median paired change of the targeted edit',
}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def decode(path):
    raw = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def material_alpha(npz):
    dyn = np.load(npz)['dyn'].astype(np.uint8)
    m = cv2.resize(dyn, (W, H), interpolation=cv2.INTER_NEAREST)
    m = cv2.dilate(m, np.ones((2 * DILATE + 1, 2 * DILATE + 1), np.uint8))
    a = cv2.GaussianBlur(m.astype(np.float32), (2 * FEATHER + 1, 2 * FEATHER + 1), 0)
    return np.clip(a, 0, 1)[..., None]


def edit(mode, frames, alpha, t0):
    T = len(frames)
    out = frames.copy()
    for t in range(t0, T):
        s = (t - t0) / max(1, T - 1 - t0)
        f = frames[t]
        if mode in ('matfreeze', 'translate_matfreeze'):
            f = np.rint(alpha * frames[t0] + (1 - alpha) * f).astype(np.uint8)
        if mode in ('translate', 'translate_matfreeze'):
            M = np.float32([[1, 0, DX * s], [0, 1, DY * s]])
            f = cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        if mode == 'lighting':
            f = np.clip(np.rint(f.astype(np.float32) * (1 - (1 - GAIN) * s)), 0, 255).astype(np.uint8)
        out[t] = f
    return out


def encode(frames, path):
    tmp = path.with_name(path.stem + '.tmp.mp4')
    p = subprocess.Popen([FFMPEG, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                          '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-crf', '17',
                          '-preset', 'medium', '-pix_fmt', 'yuv420p', '-r', str(FPS), str(tmp)], stdin=subprocess.PIPE)
    p.stdin.write(np.ascontiguousarray(frames).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError(f'ffmpeg failed for {path}')
    n = len(decode(tmp))
    if n != len(frames):
        raise RuntimeError(f'{tmp}: {n} frames decoded, {len(frames)} written')
    tmp.replace(path)


def build(parent):
    frames = decode(ROOT / parent['parent'])
    if sha(ROOT / parent['parent']) != parent['parent_sha256']:
        raise RuntimeError(f'{parent["parent"]}: sha256 changed')
    alpha = material_alpha(ROOT / parent['mask'])
    t0 = len(frames) // 2
    rows = []
    for mode in MODES:
        out = OUT / parent['track'] / mode / f'{parent["model"]}__{parent["scene"]}.mp4'
        side = out.with_suffix('.json')
        if side.exists():
            rows.append(json.loads(side.read_text()))
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        encode(edit(mode, frames, alpha, t0), out)
        rec = dict(track=parent['track'], model=parent['model'], scene=parent['scene'], mode=mode,
                   parent=parent['parent'], parent_sha256=parent['parent_sha256'], mask=parent['mask'],
                   mask_sha256=sha(ROOT / parent['mask']), material_share=float(alpha.mean()),
                   t0_frame=t0, frames=len(frames), fps=FPS, params=dict(DX=DX, DY=DY, GAIN=GAIN, DILATE=DILATE,
                   FEATHER=FEATHER), encoder='libx264 crf17 preset medium yuv420p', output=str(out.relative_to(ROOT)),
                   output_sha256=sha(out), builder=str(Path(__file__).resolve().relative_to(RELEASE)),
                   builder_sha256=sha(__file__), expected=EXPECTED)
        side.write_text(json.dumps(rec, indent=1) + '\n')
        rows.append(rec)
    return rows


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--jobs', type=int, default=12)
    args = a.parse_args()
    masks = json.loads((MASKS / 'DONE.json').read_text())
    with ProcessPoolExecutor(args.jobs) as ex:
        rows = [r for rs in ex.map(build, masks['parents']) for r in rs]
    (OUT / 'DONE.json').write_text(json.dumps(dict(status='complete', n=len(rows), modes=MODES,
                                                   expected=EXPECTED, clips=rows), indent=1) + '\n')
    print(f'{len(rows)} clips')


if __name__ == '__main__':
    main()
