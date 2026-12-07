#!/usr/bin/env python3
"""Sound follows motion on generated tracks: matched vs wrong pairings (2026-12-03). CPU.

Mirror of score_field_coupling.py for the chunked MMAudio tracks. Every scored track
(generated_scores/<track>/<stem>.json) contributes its sound (each variant, whole track) and its saved
material-motion trace (traces/<track>/<stem>.npy, 16 fps). `coupling` (audio_texture_metrics) is run
for every sound against every motion trace:
  matched            the sound's own rollout
  same_scene         another rollout of the same scene and track (another model): similar content
  other_scene        everything else
If the generator's loudness follows the picture's material motion, matched pairs should sit higher in
their block-shift null than wrong pairs. Output (never overwritten):
generated_scores/COUPLING_PAIRS_n<tracks>.json. Development data.

    python snfbench/sound/score_generated_coupling_pairs.py
"""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

RELEASE = Path(__file__).resolve().parents[2]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
AUD = ROOT / 'work/audio'
FPS = 16


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    _P.use_code_dirs()
    import audio_texture_metrics as A
    scores = sorted((AUD / 'generated_scores').glob('*/*.json'))
    out = AUD / 'generated_scores' / f'COUPLING_PAIRS_n{len(scores):02d}.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    items = []
    for p in scores:
        s = json.loads(p.read_text())
        g = json.loads((ROOT / s['gen']).read_text())
        model, scene = s['stem'].split('__', 1)
        motion = np.load(ROOT / s['motion_trace']['path'])
        envs = {}
        for variant, v in g['variants'].items():
            x, sr = A.read_wav(ROOT / v['wav'])
            envs[variant] = A.band_envelopes(A.to_mono_rate(np.asarray(x, np.float64), sr))
        items.append(dict(track=s['track'], stem=s['stem'], model=model, scene=scene, motion=motion, envs=envs,
                          score=str(p.relative_to(ROOT)), score_sha256=sha(p)))
        print(s['track'], s['stem'], flush=True)
    rows = []
    for a in items:
        for b in items:
            if a is b:
                kind = 'matched'
            elif a['track'] == b['track'] and a['scene'] == b['scene']:
                kind = 'same_scene'
            else:
                kind = 'other_scene'
            for variant, env in a['envs'].items():
                c = A.coupling(env, b['motion'], FPS)
                rows.append(dict(sound=f"{a['track']}/{a['stem']}", motion=f"{b['track']}/{b['stem']}", variant=variant,
                                 kind=kind, **{k: c.get(k) for k in ('status', 'correlation', 'null_mean', 'percentile',
                                                                     'shifts', 'common_window_s')}))
    summary = {}
    for variant in sorted({r['variant'] for r in rows}):
        for kind in ('matched', 'same_scene', 'other_scene'):
            sel = [r for r in rows if r['variant'] == variant and r['kind'] == kind]
            pc = [r['percentile'] for r in sel if r['status'] == 'scored']
            co = [r['correlation'] for r in sel if r['status'] == 'scored']
            summary[f'{variant}/{kind}'] = dict(
                n=len(sel), scored=len(pc), statuses=sorted({r['status'] for r in sel}),
                median_percentile=float(np.median(pc)) if pc else None,
                median_correlation=float(np.median(co)) if co else None,
                at_least_0_95=int(sum(q >= 0.95 for q in pc)),
                frac_at_least_0_95=float(np.mean([q >= 0.95 for q in pc])) if pc else None)
    out.write_text(json.dumps(dict(
        role='generated sound vs material motion, matched and wrong pairings; development data',
        motion='mean |frame-to-frame luminance change| inside the 60 s opening material region, 16 fps',
        tracks=[{k: v for k, v in i.items() if k not in ('motion', 'envs')} for i in items],
        summary=summary, pairs=rows, scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
        metrics_sha256=sha(RELEASE / 'snfbench/sound/audio_texture_metrics.py')), indent=1, allow_nan=False) + '\n')
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
