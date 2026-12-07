#!/usr/bin/env python3
"""LAION-CLAP prompt-sound agreement on the same fixed 8 s windows as score_avbench_windows.py (review, 2026-12-06).

Question: does the standard text-audio score (av-benchmark's LAION-CLAP score) notice what the long-horizon
sound measures notice: wrong pairing, late vs early, chunk seams? Completes the set of existing scores
(ImageBind score and DeSync are in avbench/SCORES.json).

Comparator: hkchengrex/av-benchmark at f351b9a, unmodified: its AudioDataset (8 s, 48 kHz, mono, mean removed,
no padding) and its LAION-CLAP module (HTSAT-base, music_speech_audioset_epoch_15_esc_89.98.pt,
enable_fusion=False), as in av_bench/extract.py and extract_text.py. Score = cosine(text, audio), as in
av_bench/evaluate.py. Runs on CPU (no GPU contention).

Inputs: the 1010 audio windows and rows in avbench/PREP.json (clips in $AVBENCH_WORK/audio).
Text, fixed before scoring:
  generated  the scene prompt MMAudio was conditioned on (GEN.json 'prompt' of the video's own scene),
             so a 'wrong' row is another scene's sound scored against this scene's prompt
  real       one category sentence per field video (REAL_TEXT below); each real window is scored against
             its own sentence and the other video's sentence
Output (never overwritten): work/audio/avbench/CLAP_SCORES.json and
CLAP_SUMMARY.json. Development data.

    HF_HOME=... python snfbench/sound/score_avbench_clap.py
"""
import hashlib
import json
from pathlib import Path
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
REAL_TEXT = {'santa_rosa_island_waves': 'The sound of ocean waves breaking on a beach.',
             'mount_rainier_holiday_hearth': 'The sound of a wood fire crackling in a fireplace.'}
ALIGNED = (0, 120, 224)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def score():
    import torch
    from torch.utils.data import DataLoader
    sys.path.insert(0, str(AVB))
    import laion_clap
    from av_bench.data.audio_dataset import AudioDataset
    from av_bench.extraction_models import _clap_ckpt_path
    out = OUT / 'CLAP_SCORES.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    torch.set_num_threads(16)
    prep = json.loads((OUT / 'PREP.json').read_text())
    rows = prep['rows']
    model = laion_clap.CLAP_Module(enable_fusion=False, amodel='HTSAT-base').eval()
    model.load_ckpt(_clap_ckpt_path, verbose=False)
    texts = dict(REAL_TEXT)
    for r in rows:
        if r['kind'] == 'generated':
            k = f"{r['track']}/{r['model']}__{r['scene']}"
            if k not in texts:
                texts[k] = json.loads((AUD / 'generated' / r['track'] / f"{r['model']}__{r['scene']}" / 'GEN.json').read_text())['prompt']
    names = sorted(texts)
    with torch.no_grad():
        temb = model.get_text_embedding([texts[n] for n in names], use_tensor=True).cpu()
    temb = dict(zip(names, temb))
    files = sorted({WORK / 'audio' / f"{r['audio_key']}.wav" for r in rows})
    loader = DataLoader(AudioDataset(files, audio_length=8.0, sr=48_000), batch_size=32, num_workers=8)
    aemb = {}
    with torch.no_grad():
        for wav, fn in loader:
            e = model.get_audio_embedding_from_data(wav.squeeze(1), use_tensor=True).cpu()
            for i, f in enumerate(fn):
                aemb[f] = e[i]
            print(len(aemb), '/', len(files), flush=True)
    cos = lambda a, b: float(torch.cosine_similarity(a[None], b[None])[0])
    res = []
    for r in rows:
        a = aemb.get(r['audio_key'])
        if a is None:
            res.append(dict(r, status='missing_audio'))
            continue
        if r['kind'] == 'generated':
            res.append(dict(r, status='scored', text_key=f"{r['track']}/{r['model']}__{r['scene']}",
                            clap=cos(temb[f"{r['track']}/{r['model']}__{r['scene']}"], a)))
        else:
            own = r['video']
            other = next(v for v in REAL_TEXT if v != own)
            res.append(dict(r, status='scored', text_key=own, clap=cos(temb[own], a), clap_other_text=cos(temb[other], a)))
    out.write_text(json.dumps(dict(
        role='LAION-CLAP prompt-sound score on fixed 8 s windows; development data',
        comparator='hkchengrex/av-benchmark f351b9a, LAION-CLAP HTSAT-base music_speech_audioset_epoch_15_esc_89.98.pt',
        ckpt_sha256=sha(_clap_ckpt_path), texts=texts, prep=str((OUT / 'PREP.json').relative_to(ROOT)),
        prep_sha256=sha(OUT / 'PREP.json'), rows=res, scorer=str(Path(__file__).resolve().relative_to(RELEASE)),
        scorer_sha256=sha(__file__)), indent=1) + '\n')
    print('scored', sum(r['status'] == 'scored' for r in res), 'of', len(res))


def summary():
    import numpy as np
    from scipy.stats import wilcoxon
    out = OUT / 'CLAP_SUMMARY.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    d = json.loads((OUT / 'CLAP_SCORES.json').read_text())
    rows = [r for r in d['rows'] if r['status'] == 'scored']
    key = lambda r: (r['kind'], r.get('track'), r.get('model') or r.get('video'), r.get('scene', r.get('segment')),
                     r['variant'], r['window_s'])
    m = {key(r): r for r in rows if r['pairing'] == 'matched'}
    w = {key(r): r for r in rows if r['pairing'] == 'wrong'}

    def cmp(a, b, direction='higher'):
        a, b = np.array(a), np.array(b)
        dl = a - b
        return dict(n=len(a), median_a=float(np.median(a)), median_b=float(np.median(b)),
                    wins=float((dl > 0).mean() if direction == 'higher' else (dl < 0).mean()),
                    p=float(wilcoxon(a, b).pvalue) if np.any(dl != 0) else 1.0)
    res = dict(matched_vs_wrong={}, early_vs_late={}, aligned_vs_straddling={}, levels={})
    for t in ('t2v', 'i2v'):
        for v in ('hard', 'xfade'):
            g = f'{t}/{v}'
            f = lambda k: k[0] == 'generated' and k[1] == t and k[4] == v
            ks = [k for k in m if f(k) and k in w]
            res['matched_vs_wrong'][g] = cmp([m[k]['clap'] for k in ks], [w[k]['clap'] for k in ks])
            late = [(m[k], m[k[:5] + (k[5] + 224,)]) for k in m if f(k) and k[5] in (0, 4) and k[:5] + (k[5] + 224,) in m]
            res['early_vs_late'][g] = cmp([a['clap'] for a, _ in late], [b['clap'] for _, b in late])
            st = [(m[k], m[k[:5] + (k[5] + 4,)]) for k in m if f(k) and k[5] in ALIGNED and k[:5] + (k[5] + 4,) in m]
            res['aligned_vs_straddling'][g] = cmp([a['clap'] for a, _ in st], [b['clap'] for _, b in st])
            mm = [m[k]['clap'] for k in m if f(k)]
            res['levels'][g] = dict(n=len(mm), median=float(np.median(mm)),
                                    iqr=[float(np.percentile(mm, q)) for q in (25, 75)])
    real = [r for r in rows if r['kind'] == 'real' and r['pairing'] == 'matched']
    res['real_own_vs_other_text'] = cmp([r['clap'] for r in real], [r['clap_other_text'] for r in real])
    res['levels']['real'] = dict(n=len(real), median=float(np.median([r['clap'] for r in real])),
                                 iqr=[float(np.percentile([r['clap'] for r in real], q)) for q in (25, 75)])
    out.write_text(json.dumps(dict(
        role='LAION-CLAP window scores: paired comparisons; development data',
        note=('generated wrong = another scene of the same model scored against this scene prompt; early_vs_late pairs '
              'windows 0/4 with 224/228; aligned_vs_straddling pairs window w with w+4 (centred on a hard-cut seam); '
              'real: own category sentence vs the other video sentence. Pairs share source videos: p descriptive.'),
        scores=str((OUT / 'CLAP_SCORES.json').relative_to(ROOT)), scores_sha256=sha(OUT / 'CLAP_SCORES.json'),
        results=res, summarizer=str(Path(__file__).resolve().relative_to(RELEASE)), summarizer_sha256=sha(__file__)), indent=1) + '\n')
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    {'score': score, 'summary': summary}[sys.argv[1] if len(sys.argv) > 1 else 'score']()
