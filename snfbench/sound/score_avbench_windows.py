#!/usr/bin/env python3
"""Existing audio-visual scores (av-benchmark ImageBind score and DeSync) on fixed 8 s windows.

Question: do the standard short-clip scores notice what the long-horizon sound measures notice (wrong
pairing, late vs early, chunk seams), and what do they read on real synchronous footage?

Comparator: hkchengrex/av-benchmark at f351b9a ($AVBENCH_REPO), unmodified.
Synchformer weights md5 5b2f5594b0730f70e41e549b7c94390c (equals MMAudio's published checksum for the
release file the av-benchmark README links), strict load verified 2026-12-04. Environment:
a Python 3.11 venv for av-benchmark (torch 2.7.1+cu118 read from the MMAudio venv through a .pth file;
av-benchmark and its dependencies installed in its own site-packages; transformers pinned to 4.46.3, since 5.x
removed ASTModel.get_head_mask used by Synchformer's audio branch). Video is decoded with the upstream default
torio backend against FFmpeg 6.1 shared libraries (conda-forge, $FFMPEG6_HOME; LD_LIBRARY_PATH for the
extract step only), not the PyAV fallback. TORCHDYNAMO_DISABLE=1: extract_video's torch.compile wrappers run
eagerly (Triton kernels fail to load with this cu118 build); same functions, float rounding only. Features come from av-benchmark's
own extract (audio) and extract_video (video) code; per-window scores follow av_bench/evaluate.py:
  IB       cosine(ImageBind video, ImageBind audio)
  DeSync   mean |offset| (s) of the Synchformer argmax over the -2..2 s grid, first 14 and last 14
           segments of the 8 s window, averaged (upstream averages these two per sample too)
This applies the upstream 8 s protocol at common windows; it does not replicate a published table.

Windows (start s, 8 s long), fixed before scoring:
  aligned     0, 120, 224   inside one 8 s MMAudio chunk for the hard-cut variant
  straddling  4, 124, 228   centred on a hard-cut seam (8, 128, 232 s)
Pairings for every generated rollout (36 tracks: T2V and I2V seed-17, both variants):
  matched     the rollout's own sound
  wrong       sound of the same model and track for the next scene in sorted order (same window, variant)
Real reference: the two Commons field videos with native sound, segments as in score_field_coupling.py
(240 s each), same windows; windows touching a known edit (hearth title card 0-7.5 s, cuts at 600.5 s
and 1204 s) are dropped. Real wrong pairing: the next segment of the same video.

Video windows are cut 8.5 s long (readers take the first 8 s at their own frame rates); audio windows are
exactly 8.0 s (av-benchmark's ImageBind audio reader uses the whole file; its other readers truncate but
do not pad, so every clip is padded with silence to 8.0 s after its timestamps are reset; this lengthens
three real windows at a source start, whose audio stream yields 7.97-7.98 s there, by <30 ms). Clips live in WORK ($AVBENCH_WORK);
results in work/audio/avbench/ (never overwritten). Development data.

    python snfbench/sound/score_avbench_windows.py prep                # CPU, snfeval python
    HF_HOME=... LD_LIBRARY_PATH=$FFMPEG6_HOME/lib TORCHDYNAMO_DISABLE=1 avbench_py311/bin/python snfbench/sound/score_avbench_windows.py extract --gpu 3
    avbench_py311/bin/python snfbench/sound/score_avbench_windows.py score --gpu 3
    python snfbench/sound/score_avbench_windows.py summary             # CPU
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

RELEASE = Path(__file__).resolve().parents[2]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
AUD = ROOT / 'work/audio'
OUT = AUD / 'avbench'
WORK = Path(_P.env_path('AVBENCH_WORK', 'work/avbench_clips'))
AVB = Path(_P.env_str('AVBENCH_REPO', 'av-benchmark'))
FFMPEG = _P.FFMPEG
ALIGNED, STRADDLING = (0, 120, 224), (4, 124, 228)
WIN, VWIN = 8.0, 8.5
FIELD = AUD / 'field/raw'
REAL = {'santa_rosa_island_waves': 5, 'mount_rainier_holiday_hearth': 8}
REAL_EDITS = {'mount_rainier_holiday_hearth': [(0.0, 7.5), (600.5, 600.5), (1204.0, 1204.0)]}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def cut_video(src, start, dst):
    if not dst.exists():
        tmp = dst.with_name('.' + dst.name)
        subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-y', '-ss', str(start), '-i', str(src), '-t', str(VWIN), '-an',
                        '-c:v', 'libx264', '-crf', '17', '-pix_fmt', 'yuv420p', str(tmp)], check=True)
        tmp.replace(dst)


def cut_audio(src, start, dst):
    if not dst.exists():
        tmp = dst.with_name('.' + dst.name)
        subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-y', '-ss', str(start), '-t', str(WIN), '-i', str(src), '-vn',
                        '-af', f'asetpts=N/SR/TB,apad=whole_dur={WIN}', '-c:a', 'pcm_s16le', '-f', 'wav', str(tmp)],
                       check=True)
        tmp.replace(dst)


def prep():
    (WORK / 'video').mkdir(parents=True, exist_ok=True)
    (WORK / 'audio').mkdir(parents=True, exist_ok=True)
    rows = []
    gens = []
    for g in sorted((AUD / 'generated').glob('*/*/GEN.json')):
        d = json.loads(g.read_text())
        if d.get('status') == 'complete':
            model, scene = g.parent.name.split('__', 1)
            gens.append(dict(track=g.parent.parent.name, model=model, scene=scene, gen=d, gen_path=g))
    for gi in gens:
        peers = sorted(x['scene'] for x in gens if x['track'] == gi['track'] and x['model'] == gi['model'])
        gi['wrong_scene'] = peers[(peers.index(gi['scene']) + 1) % len(peers)] if len(peers) > 1 else None
    by = {(x['track'], x['model'], x['scene']): x for x in gens}
    for gi in gens:
        vid = ROOT / gi['gen']['video']
        for w in ALIGNED + STRADDLING:
            vkey = f"gen__{gi['track']}__{gi['model']}__{gi['scene']}__w{w:03d}"
            cut_video(vid, w, WORK / 'video' / f'{vkey}.mp4')
            for variant, v in gi['gen']['variants'].items():
                for pairing, src in (('matched', gi), ('wrong', by.get((gi['track'], gi['model'], gi['wrong_scene'])))):
                    if src is None:
                        continue
                    akey = f'{vkey}__{variant}__{pairing}'
                    cut_audio(ROOT / src['gen']['variants'][variant]['wav'], w, WORK / 'audio' / f'{akey}.wav')
                    rows.append(dict(kind='generated', track=gi['track'], model=gi['model'], scene=gi['scene'],
                                     window_s=w, window=('aligned' if w in ALIGNED else 'straddling'), variant=variant,
                                     pairing=pairing, audio_from=src['scene'], video_key=vkey, audio_key=akey))
        print(gi['track'], gi['model'], gi['scene'], flush=True)
    for stem, n in REAL.items():
        src = FIELD / f'{stem}.webm'
        for k in range(n):
            for w in ALIGNED + STRADDLING:
                t0 = k * 240 + w
                if any(a < t0 + VWIN and b >= t0 for a, b in REAL_EDITS.get(stem, [])):   # window touches an edit
                    continue
                vkey = f'real__{stem}__{k}__w{w:03d}'
                cut_video(src, t0, WORK / 'video' / f'{vkey}.mp4')
                for pairing, kk in (('matched', k), ('wrong', (k + 1) % n)):
                    akey = f'{vkey}__native__{pairing}'
                    cut_audio(src, kk * 240 + w, WORK / 'audio' / f'{akey}.wav')
                    rows.append(dict(kind='real', video=stem, segment=k, window_s=w,
                                     window=('aligned' if w in ALIGNED else 'straddling'), variant='native',
                                     pairing=pairing, audio_from=f'{stem}#{kk}', video_key=vkey, audio_key=akey))
            print(stem, k, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'PREP.json').write_text(json.dumps(dict(
        role='av-benchmark windows; development data', work=str(WORK), windows=dict(aligned=ALIGNED, straddling=STRADDLING),
        video_window_s=VWIN, audio_window_s=WIN, audio_padded_to_s=WIN, rows=rows, preparer=str(Path(__file__).resolve().relative_to(RELEASE)),
        preparer_sha256=sha(__file__)), indent=1) + '\n')
    print(len(rows), 'pairs;', len(list((WORK / 'video').glob('*.mp4'))), 'videos;',
          len(list((WORK / 'audio').glob('*.wav'))), 'audios')


def extract(gpu):
    os.environ['CUDA_VISIBLE_DEVICES'] = str(gpu)
    os.chdir(WORK)                      # ImageBind downloads its weights to ./.checkpoints
    sys.path.insert(0, str(AVB))
    import torch
    from av_bench.extract import extract as extract_audio
    import extract_video
    cache = WORK / 'cache'
    if not (cache / 'synchformer_audio.pth').exists():
        extract_audio(WORK / 'audio', cache, audio_length=WIN, batch_size=32, num_workers=8, device='cuda',
                      skip_video_related=False, skip_clap=True)
    if not (cache / 'synchformer_video.pth').exists():
        extract_video.extract(argparse.Namespace(video_path=WORK / 'video', gt_audio=None, gt_cache=cache,
                                                 audio_length=WIN, num_workers=8, gt_batch_size=4))
    print('cache:', sorted(p.name for p in cache.iterdir()))


def score(gpu):
    os.environ['CUDA_VISIBLE_DEVICES'] = str(gpu)
    sys.path.insert(0, str(AVB))
    import numpy as np
    import torch
    from av_bench.extraction_models import _syncformer_ckpt_path
    from av_bench.synchformer.synchformer import Synchformer, make_class_grid
    out = OUT / 'SCORES.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    prepd = json.loads((OUT / 'PREP.json').read_text())
    cache = WORK / 'cache'
    ibv = torch.load(cache / 'imagebind_video.pth', weights_only=True)
    iba = torch.load(cache / 'imagebind_audio.pth', weights_only=True)
    sv = torch.load(cache / 'synchformer_video.pth', weights_only=True)
    sa = torch.load(cache / 'synchformer_audio.pth', weights_only=True)
    sync = Synchformer().cuda().eval()
    sync.load_state_dict(torch.load(_syncformer_ckpt_path, weights_only=True))
    grid = make_class_grid(-2, 2, 21)
    rows = []
    with torch.inference_mode():
        for r in prepd['rows']:
            v, a = r['video_key'], r['audio_key']
            if v not in ibv or a not in iba or v not in sv or a not in sa:
                rows.append(dict(r, status='missing_features'))
                continue
            ib = float(torch.cosine_similarity(ibv[v], iba[a], dim=-1))
            x, y = sv[v][None].cuda(), sa[a][None].cuda()
            offs = []
            for sl in (slice(None, 14), slice(-14, None)):
                top = int(torch.argmax(sync.compare_v_a(x[:, sl], y[:, sl]), dim=-1)[0])
                offs.append(float(grid[top]))
            rows.append(dict(r, status='scored', ib=ib, desync=float(np.mean(np.abs(offs))), offsets_s=offs))
    out.write_text(json.dumps(dict(
        role='av-benchmark ImageBind score and DeSync on fixed 8 s windows; development data',
        comparator=dict(repo=str(AVB), commit='f351b9a', synchformer_md5='5b2f5594b0730f70e41e549b7c94390c'),
        prep=str((OUT / 'PREP.json').relative_to(ROOT)), prep_sha256=sha(OUT / 'PREP.json'),
        cache={p.name: sha(p) for p in sorted(cache.glob('*.pth'))}, rows=rows,
        scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__)), indent=1, allow_nan=False) + '\n')
    print(sum(r['status'] == 'scored' for r in rows), 'scored of', len(rows))


def summary():
    """Paired comparisons on SCORES.json -> SUMMARY.json (Wilcoxon signed-rank; 'wins' = share of pairs in the
    stated direction). Pairs share a source video, so they are not independent: read p-values as descriptive."""
    import numpy as np
    from scipy.stats import wilcoxon
    out = OUT / 'SUMMARY.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    d = json.loads((OUT / 'SCORES.json').read_text())
    rows = [r for r in d['rows'] if r['status'] == 'scored']
    key = lambda r: (r['kind'], r.get('track'), r.get('model') or r.get('video'), r.get('scene', r.get('segment')),
                     r['variant'], r['window_s'])
    m = {key(r): r for r in rows if r['pairing'] == 'matched'}
    w = {key(r): r for r in rows if r['pairing'] == 'wrong'}

    def cmp(a, b, direction):
        a, b = np.array(a), np.array(b)
        dl = a - b
        return dict(n=len(a), median_a=float(np.median(a)), median_b=float(np.median(b)),
                    wins=float((dl > 0).mean() if direction == 'higher' else (dl < 0).mean()),
                    ties=float((dl == 0).mean()), p=float(wilcoxon(a, b).pvalue) if np.any(dl != 0) else 1.0)
    groups = {'real': lambda k: k[0] == 'real',
              **{f'{t}/{v}': (lambda t, v: lambda k: k[0] == 'generated' and k[1] == t and k[4] == v)(t, v)
                 for t in ('t2v', 'i2v') for v in ('hard', 'xfade')}}
    res = dict(matched_vs_wrong={}, early_vs_late={}, straddling_vs_aligned={}, levels={})
    for g, f in groups.items():
        ks = [k for k in m if f(k) and k in w]
        res['matched_vs_wrong'][g] = dict(ib=cmp([m[k]['ib'] for k in ks], [w[k]['ib'] for k in ks], 'higher'),
                                          desync=cmp([m[k]['desync'] for k in ks], [w[k]['desync'] for k in ks], 'lower'))
        late = [(m[k], m[k[:5] + (k[5] + 224,)]) for k in m if f(k) and k[5] in (0, 4) and k[:5] + (k[5] + 224,) in m]
        res['early_vs_late'][g] = dict(ib=cmp([a['ib'] for a, _ in late], [b['ib'] for _, b in late], 'higher'),
                                       desync=cmp([a['desync'] for a, _ in late], [b['desync'] for _, b in late], 'lower'))
        st = [(m[k[:5] + (k[5] + 4,)], m[k]) for k in m if f(k) and k[5] in ALIGNED and k[:5] + (k[5] + 4,) in m]
        res['straddling_vs_aligned'][g] = dict(ib=cmp([a['ib'] for a, _ in st], [b['ib'] for _, b in st], 'lower'),
                                               desync=cmp([a['desync'] for a, _ in st], [b['desync'] for _, b in st], 'higher'))
        mm = [m[k] for k in m if f(k)]
        res['levels'][g] = dict(n=len(mm), ib_median=float(np.median([r['ib'] for r in mm])),
                                ib_iqr=[float(np.percentile([r['ib'] for r in mm], q)) for q in (25, 75)],
                                desync_median=float(np.median([r['desync'] for r in mm])),
                                desync_mean=float(np.mean([r['desync'] for r in mm])))
    out.write_text(json.dumps(dict(
        role='av-benchmark window scores: paired comparisons; development data',
        note=('generated wrong pairing = another scene of the same model (different content); real wrong pairing = '
              'another segment of the same video (same content). early_vs_late pairs windows 0/4 with 224/228; '
              'straddling_vs_aligned pairs window w+4 (centred on a hard-cut seam) with w. Wilcoxon p descriptive.'),
        scores=str((OUT / 'SCORES.json').relative_to(ROOT)), scores_sha256=sha(OUT / 'SCORES.json'), results=res,
        summarizer=str(Path(__file__).resolve().relative_to(RELEASE)), summarizer_sha256=sha(__file__)), indent=1) + '\n')
    print(json.dumps(res['levels'], indent=1))


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('step', choices=('prep', 'extract', 'score', 'summary'))
    a.add_argument('--gpu', type=int, choices=(2, 3))
    args = a.parse_args()
    {'prep': lambda: prep(), 'extract': lambda: extract(args.gpu), 'score': lambda: score(args.gpu), 'summary': summary}[args.step]()


if __name__ == '__main__':
    main()
