#!/usr/bin/env python3
"""Score your own fixed-camera video with the frozen SNF v1.1 picture measures at 1, 2 and 4 minutes.

Like the benchmark's own records, every horizon is a *prefix of one rollout*: the first 16*H+1 frames
(at the file's frame rate) are cut losslessly (libx264 -qp 0), verified frame by frame against the source
with framemd5, and scored unchanged by the frozen scorer (snfbench/picture/metric_worker.py --spec 1.1).
A horizon at or beyond the end of the file scores the whole file.

    python -m snfbench.score_video my_rollout.mp4 --out my_rollout.SCORE.json [--device cpu]

Requirements: PyTorch, OpenCV, easydict, ffmpeg with libx264 ($SNF_FFMPEG), a VBench checkout for the
RAFT source ($SNF_VBENCH_HOME) and VBench's RAFT checkpoint under $VBENCH_CACHE_DIR
(raft_model/models/models/raft-things.pth). A GPU is used when visible; --device cpu forces the CPU
(slow: RAFT runs on every sampled frame pair, about 1,900 pairs for four minutes).

Output: one JSON record with the input hashes and, per horizon, the frozen scorer's fields plus
Background Motion as NBF (10^-3 frame widths per second). Background Drift above the unrelated-scene
band (scores/picture/drift_unrelated_scene_control.json) means the background no longer matches the
opening frame better than an unrelated scene would.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REL))
from snfbench import paths as P  # noqa: E402

HORIZONS = (60, 120, 240)
WORKER = P.PICTURE / 'metric_worker.py'


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def framemd5(path, n=None):
    cmd = [P.FFMPEG, '-nostdin', '-v', 'error', '-i', str(path), '-map', '0:v:0']
    if n:
        cmd += ['-frames:v', str(n)]
    out = subprocess.run(cmd + ['-f', 'framemd5', '-'], capture_output=True, text=True, check=True).stdout
    return [line.split(',')[-1].strip() for line in out.splitlines() if line and not line.startswith('#')]


def frame_rate(path):
    import cv2
    c = cv2.VideoCapture(str(path))
    fps = float(c.get(cv2.CAP_PROP_FPS))
    c.release()
    return fps


def cut_prefix(src, n, dst):
    subprocess.run([P.FFMPEG, '-nostdin', '-hide_banner', '-v', 'error', '-y', '-i', str(src), '-map', '0:v:0',
                    '-frames:v', str(n), '-an', '-sn', '-dn', '-c:v', 'libx264', '-preset', 'veryfast', '-qp', '0',
                    '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough', str(dst)], check=True)
    a, b = framemd5(src, n), framemd5(dst, n)
    if len(b) != n or a != b:
        raise SystemExit(f'prefix of {n} frames is not frame-identical to the source')
    return dict(frames=n, sha256=sha(dst), verified='framemd5 identical to source')


def nbf(rec):
    """NBF = 1000 f_s / W * BFR, f_s the effective sampled rate (METRIC_SPEC v1.1, section 4)."""
    if rec.get('BFR') is None:
        return None
    stride = (rec['n_frames'] - 1) / max(rec['n_frames_sampled'] - 1, 1)
    return 1000.0 * (rec['fps'] / round(stride)) / rec['width'] * rec['BFR']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('video', type=Path)
    ap.add_argument('--out', type=Path, help='output JSON (default: <video>.SCORE.json)')
    ap.add_argument('--horizons', type=int, nargs='+', default=list(HORIZONS))
    ap.add_argument('--device', choices=('auto', 'cpu'), default='auto')
    ap.add_argument('--keep', type=Path, help='keep the prefix cuts and worker outputs in this folder')
    args = ap.parse_args()
    src = args.video.resolve()
    out = args.out or src.with_name(src.name + '.SCORE.json')
    work = Path(args.keep).resolve() if args.keep else Path(tempfile.mkdtemp(prefix='snfbench_video_'))
    work.mkdir(parents=True, exist_ok=True)
    fps = frame_rate(src)
    total = len(framemd5(src))
    inputs, files = {}, {}
    for h in args.horizons:
        n = int(round(fps * h)) + 1
        if n >= total:
            inputs[h], files[h] = dict(frames=total, sha256=sha(src), verified='original file'), src
        else:
            files[h] = work / f'p{h:03d}.mp4'
            inputs[h] = cut_prefix(src, n, files[h])
    listing = work / 'videos.txt'
    listing.write_text('\n'.join(str(files[h]) for h in args.horizons) + '\n')
    env = dict(os.environ)
    if args.device == 'cpu':
        env['CUDA_VISIBLE_DEVICES'] = ''
    rc = subprocess.run([sys.executable, str(WORKER), '--videos', str(listing), '--staging', str(work / 'staging'),
                         '--spec', '1.1', '--gpu', env.get('CUDA_VISIBLE_DEVICES', '0') or ''], env=env).returncode
    records = {}
    for h in args.horizons:
        f = work / 'staging' / (files[h].name + '.json')
        r = json.loads(f.read_text()) if f.exists() else None
        if r:
            r.pop('video', None)
            r['NBF'] = nbf(r)
        records[str(h)] = r
    band = json.loads((REL / 'scores/picture/drift_unrelated_scene_control.json').read_text())
    unrel = sorted(r['drift'] for r in band['records'] if r['kind'] == 'unrelated')
    rep = dict(status='complete' if rc == 0 and all(records.values()) else 'failed', metric_spec='1.1',
               scorer='snfbench/picture/metric_worker.py', scorer_sha256=sha(WORKER),
               window_policy='prefix: first fps*H+1 frames of one rollout; a horizon at or past the end = whole file',
               input_sha256=sha(src), fps=fps, frames=total,
               inputs={str(h): inputs[h] for h in args.horizons}, records=records,
               unrelated_scene_band_pct_diag=dict(lower_quartile=unrel[len(unrel) // 4], median=unrel[len(unrel) // 2],
                                                  n=len(unrel)))
    out.write_text(json.dumps(rep, indent=1) + '\n')
    for h in args.horizons:
        r = records[str(h)] or {}
        print(f'{h:4d} s  Background Drift {r.get("fBD")}  Late Material Motion {r.get("MCFF_late")}  '
              f'Motion Kept {r.get("FP")}  Background Motion (NBF) {r.get("NBF")}')
    print(f'wrote {out}')
    if not args.keep:
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    return 0 if rep['status'] == 'complete' else 1


if __name__ == '__main__':
    sys.exit(main())
