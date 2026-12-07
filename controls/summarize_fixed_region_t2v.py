#!/usr/bin/env python3
"""Summary of the fixed-region control for the T2V seed-17 cohort (2026-12-03).

Reads the 18 SCORE.json files written by controls/score_fixed_region_t2v.py, which rescored the 120 and
240 s prefixes with the regions fixed to the 60 s opening instead of recomputed per prefix. Reports, per
measure: how far the per-cell values move (stored vs fixed), whether the per-cell order and the model
order survive (Kendall tau), and whether the 60 -> 240 s change keeps its sign. Also the minute-by-minute
background drift. Writes SUMMARY.json and SUMMARY.md next to the scores; development data.

    python controls/summarize_fixed_region_t2v.py
"""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.stats import kendalltau

RELEASE = Path(__file__).resolve().parents[1]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
BASE = ROOT / 'work/controls/fixed_region'
MEASURES = ('fBD', 'BFR', 'FP', 'MCFF_early', 'MCFF_late', 'DD_raw_late', 'drift_frac_late', 'static_frac')
MODELS = ('causvid', 'self_forcing', 'steady_forcing')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    files = sorted((BASE / 't2v').glob('*/*/SCORE.json'))
    cells = [json.loads(f.read_text()) for f in files]
    if len(cells) != 18 or any(c['status'] != 'complete' for c in cells):
        raise SystemExit(f'expected 18 complete scores, found {len(cells)}')
    parity = max(v['abs_diff'] for c in cells for k, v in c['parity_60'].items() if k in MEASURES)
    out = dict(role='control: fixed regions vs per-prefix regions, T2V seed-17 cohort; development data',
               n_cells=len(cells), parity_60_max_abs_diff=parity, measures={},
               inputs={str(f.relative_to(ROOT)): sha(f) for f in files},
               summarizer=str(Path(__file__).resolve().relative_to(RELEASE)), summarizer_sha256=sha(__file__))
    for m in MEASURES:
        r = {}
        for h in ('120', '240'):
            s = np.array([c['stored_records'][h][m] for c in cells])
            x = np.array([c['records'][h][m] for c in cells])
            ms = {mo: float(np.mean([c['stored_records'][h][m] for c in cells if c['model'] == mo])) for mo in MODELS}
            mx = {mo: float(np.mean([c['records'][h][m] for c in cells if c['model'] == mo])) for mo in MODELS}
            r[h] = dict(stored_median=float(np.median(s)), fixed_median=float(np.median(x)),
                        median_abs_change=float(np.median(np.abs(x - s))),
                        cell_tau=float(kendalltau(s, x).statistic),
                        model_means_stored=ms, model_means_fixed=mx,
                        model_order_stored=sorted(MODELS, key=ms.get), model_order_fixed=sorted(MODELS, key=mx.get))
        d_s = np.array([c['stored_records']['240'][m] - c['stored_records']['60'][m] for c in cells])
        d_x = np.array([c['records']['240'][m] - c['records']['60'][m] for c in cells])
        r['change_60_to_240'] = dict(stored_median=float(np.median(d_s)), fixed_median=float(np.median(d_x)),
                                     sign_agrees=int(np.sum(np.sign(d_s) == np.sign(d_x))),
                                     stored_positive=int(np.sum(d_s > 0)), fixed_positive=int(np.sum(d_x > 0)))
        out['measures'][m] = r
    mins = {}
    for c in cells:
        for row in c['minutes']:
            mins.setdefault(c['model'], {}).setdefault(row['minute'], []).append(row)
    out['minutes'] = {mo: {str(k): dict(adjacent_median=float(np.median([r['adjacent_drift'] for r in v])),
                                         adjacent_max=float(np.max([r['adjacent_drift'] for r in v])),
                                         cumulative_median=float(np.median([r['cumulative_drift'] for r in v])),
                                         cumulative_max=float(np.max([r['cumulative_drift'] for r in v])),
                                         in_band=int(sum(r['in_unrelated_band'] for r in v)))
                           for k, v in sorted(rows.items())} for mo, rows in mins.items()}
    out['first_minute_in_band'] = {f'{c["model"]}/{c["scene"]}': c['first_minute_in_band'] for c in cells
                                   if c['first_minute_in_band'] is not None}
    out['unrelated_band'] = cells[0]['unrelated_band']
    (BASE / 'SUMMARY.json').write_text(json.dumps(out, indent=1, allow_nan=False) + '\n')

    lines = ['# Fixed-region control, T2V seed-17 cohort (18 rollouts)', '',
             f'Parity at 60 s: largest difference from the stored record {parity:.2g}.', '',
             '| measure | horizon | stored median | fixed median | median abs change | cell tau | model order stored | model order fixed |',
             '|---|---|---|---|---|---|---|---|']
    for m, r in out['measures'].items():
        for h in ('120', '240'):
            q = r[h]
            lines.append(f'| {m} | {h} | {q["stored_median"]:.3f} | {q["fixed_median"]:.3f} | {q["median_abs_change"]:.3f} | '
                         f'{q["cell_tau"]:.2f} | {" < ".join(q["model_order_stored"])} | {" < ".join(q["model_order_fixed"])} |')
    lines += ['', '| measure | 60->240 change, stored median | fixed median | sign agrees (of 18) | rising stored | rising fixed |',
              '|---|---|---|---|---|---|']
    for m, r in out['measures'].items():
        q = r['change_60_to_240']
        lines.append(f'| {m} | {q["stored_median"]:+.3f} | {q["fixed_median"]:+.3f} | {q["sign_agrees"]} | '
                     f'{q["stored_positive"]} | {q["fixed_positive"]} |')
    lines += ['', f'Unrelated-scene band {out["unrelated_band"]["lo"]:.1f}-{out["unrelated_band"]["hi"]:.1f}; '
              f'rollouts entering it: {len(out["first_minute_in_band"])} of 18.', '',
              '| model | minute | adjacent drift median (max) | cumulative drift median (max) |', '|---|---|---|---|']
    for mo, rows in out['minutes'].items():
        for k, q in rows.items():
            lines.append(f'| {mo} | {k} | {q["adjacent_median"]:.2f} ({q["adjacent_max"]:.2f}) | '
                         f'{q["cumulative_median"]:.2f} ({q["cumulative_max"]:.2f}) |')
    (BASE / 'SUMMARY.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
