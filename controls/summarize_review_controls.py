#!/usr/bin/env python3
"""Matched controls (2026-12-03): paired changes vs passthrough, read against the fixed directions.

Reads every complete control_scores/<track>/<model>__<scene>.json (score_review_controls.py) and, for each
edit and measure, the paired change edit - passthrough per parent. Reported per (edit, measure): median,
a 95% interval from a scene-clustered bootstrap (scenes resampled with replacement, every parent of a
drawn scene kept; 4000 draws, seed 0), and how many parents move up. Verdicts use the directions and
tolerance fixed in build_review_controls.EXPECTED before scoring:

  targeted pairs     background measures under translate / translate_matfreeze should go up,
                     material measures under matfreeze / translate_matfreeze should go down:
                     'responds' when the interval excludes 0 on the expected side
  off-target pairs   background measures under matfreeze / lighting, material measures under
                     translate / lighting: 'within tolerance' when |median| is below the |median|
                     change of the targeted edit on that measure, else 'leak'
  MCFF_early         read from the first 12%, before the edit starts at 30 s: should not move at all

VBench-Long dimensions are reported with the same intervals and no verdict except the two fixed
hypotheses (background consistency up or flat under matfreeze; dynamic degree down under matfreeze).
Output (never overwritten): control_scores/SUMMARY_<track>_n<parents>.{json,md}. Development data.

    python controls/summarize_review_controls.py --track t2v
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

RELEASE = Path(__file__).resolve().parents[1]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
CS = ROOT / 'work/controls/control_scores'
EDITS = ('translate', 'matfreeze', 'translate_matfreeze', 'lighting')
BACKGROUND = ('fBD', 'BFR')
MATERIAL = ('MCFF_late', 'FP', 'DD_raw_late')
SNF = BACKGROUND + MATERIAL + ('MCFF_early',)
VB = ('subject_consistency', 'background_consistency', 'motion_smoothness', 'dynamic_degree',
      'aesthetic_quality', 'imaging_quality')
NAMES = dict(fBD='drift (fBD)', BFR='background motion (NBF)', MCFF_late='late material motion',
             FP='motion kept (FP)', DD_raw_late='late raw motion', MCFF_early='opening material motion')
DRAWS = 4000


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def target(measure, edit):
    """'up', 'down', 'off' (off-target, tolerance applies), 'none' (before the edit), or None (no verdict)."""
    if measure in BACKGROUND:
        return 'up' if edit in ('translate', 'translate_matfreeze') else 'off'
    if measure in MATERIAL:
        return 'down' if edit in ('matfreeze', 'translate_matfreeze') else 'off'
    if measure == 'MCFF_early':
        return 'none'
    if measure == 'background_consistency' and edit == 'matfreeze':
        return 'up_or_flat'
    if measure == 'dynamic_degree' and edit == 'matfreeze':
        return 'down'
    return None


def load(track):
    rows = []
    for p in sorted((CS / track).glob('*.json')):
        if '.partial' in p.name:
            continue
        d = json.loads(p.read_text())
        if d.get('status') != 'complete':
            continue
        vals = {}
        for mode, m in d['modes'].items():
            v = {k: m['snf'].get(k) for k in SNF}
            vb = m.get('vbench', {}).get('long', {})
            if vb.get('status') == 'complete':
                v.update({k: vb['values'].get(k) for k in VB})
            vals[mode] = v
        rows.append(dict(path=p, model=d['model'], scene=d['scene'], vals=vals))
    return rows


def interval(delta, scenes, rng):
    uniq = sorted(set(scenes))
    by = {s: np.array([x for x, t in zip(delta, scenes) if t == s]) for s in uniq}
    meds = []
    for _ in range(DRAWS):
        pick = rng.choice(len(uniq), len(uniq), replace=True)
        meds.append(np.median(np.concatenate([by[uniq[i]] for i in pick])))
    return [float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5))]


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--track', choices=('t2v', 'i2v'), required=True)
    args = a.parse_args()
    rows = load(args.track)
    n = len(rows)
    out = CS / f'SUMMARY_{args.track}_n{n:02d}'
    if out.with_suffix('.json').exists():
        raise SystemExit(f'{out}.json exists')
    rng = np.random.default_rng(0)
    cells = {}
    for edit in EDITS:
        for k in SNF + VB:
            pairs = [(r['vals'][edit].get(k), r['vals']['passthrough'].get(k), r['scene'], r['model']) for r in rows
                     if edit in r['vals'] and r['vals'][edit].get(k) is not None
                     and r['vals']['passthrough'].get(k) is not None]
            if not pairs:
                continue
            delta = np.array([e - p for e, p, _, _ in pairs])
            scenes = [s for _, _, s, _ in pairs]
            cells[f'{edit}/{k}'] = dict(
                edit=edit, measure=k, n=len(delta), median=float(np.median(delta)), ci95=interval(delta, scenes, rng),
                n_up=int((delta > 0).sum()), n_down=int((delta < 0).sum()),
                passthrough_median=float(np.median([p for _, p, _, _ in pairs])),
                by_model={m: float(np.median([e - p for e, p, _, mm in pairs if mm == m]))
                          for m in sorted({mm for *_, mm in pairs})},
                expected=target(k, edit))
    for c in cells.values():
        e, k = c['expected'], c['measure']
        lo, hi = c['ci95']
        if e == 'up':
            c['verdict'] = 'responds' if lo > 0 else 'does not respond'
        elif e == 'down':
            c['verdict'] = 'responds' if hi < 0 else 'does not respond'
        elif e == 'up_or_flat':
            c['verdict'] = 'supported' if hi > 0 else 'not supported'
        elif e == 'off':
            ref_edit = 'translate' if k in BACKGROUND else 'matfreeze'
            tol = abs(cells[f'{ref_edit}/{k}']['median'])
            c['tolerance'] = tol
            c['verdict'] = 'within tolerance' if abs(c['median']) < tol else 'leak'
        elif e == 'none':
            c['verdict'] = 'unchanged' if lo <= 0 <= hi else 'moved before the edit'
    rep = dict(role='matched controls: paired changes vs passthrough; development data', track=args.track,
               parents=[f"{r['model']}__{r['scene']}" for r in rows], n_parents=n,
               n_scenes=len({r['scene'] for r in rows}), models=sorted({r['model'] for r in rows}),
               inputs={str(r['path'].relative_to(ROOT)): sha(r['path']) for r in rows},
               interval=f'scene-clustered bootstrap of the median, {DRAWS} draws, seed 0, 2.5/97.5 percentiles',
               cells=cells, summarizer=str(Path(__file__).resolve().relative_to(RELEASE)), summarizer_sha256=sha(__file__))
    out.with_suffix('.json').write_text(json.dumps(rep, indent=1, allow_nan=False) + '\n')
    lines = [f'# Matched controls, {args.track.upper()}: {n} parents, {rep["n_scenes"]} scenes, models {", ".join(rep["models"])}',
             '', 'Paired change edit - passthrough. Median [scene-clustered 95% interval], parents up / down.', '']
    for edit in EDITS:
        lines += [f'## {edit}', '', '| measure | passthrough | change | interval | up/down | expected | verdict |',
                  '|---|---|---|---|---|---|---|']
        for k in SNF + VB:
            c = cells.get(f'{edit}/{k}')
            if c is None:
                continue
            tol = f" (tol {c['tolerance']:.3g})" if 'tolerance' in c else ''
            lines.append(f"| {NAMES.get(k, k)} | {c['passthrough_median']:.4g} | {c['median']:+.3g} | "
                         f"[{c['ci95'][0]:+.3g}, {c['ci95'][1]:+.3g}] | {c['n_up']}/{c['n_down']} | "
                         f"{c['expected'] or ''} | {c.get('verdict', '')}{tol} |")
        lines.append('')
    out.with_suffix('.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
