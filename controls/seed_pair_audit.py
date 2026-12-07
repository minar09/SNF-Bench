#!/usr/bin/env python3
"""CPU-only paired seed audit: seed-0 matched panel vs seed-17 study cohort (36 model-scene cells).

Reads only. Writes seed_pair_audit.json next to this file.
"""
import json
import re
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.stats import kendalltau

import os  # noqa: E402
ROOT = Path(os.environ.get('SNF_DATA_ROOT', '.')).resolve()      # holds raw_matched_2026_11_10/ (seed 0)
S17 = Path(os.environ.get('SNF_SEED17_ROOT', str(ROOT / 'work/seed17')))   # seed-17 cohort score tree
# The 36 audited cells (3 systems x 6 scenes per track), as in the stored audit.
OUT = ROOT / 'work' / 'seed_pair_audit.json'
design = {"t2v_models": ["causvid", "self_forcing", "steady_forcing"], "t2v_scenes": ["cf01", "fw01", "ow01", "cb01", "wb01", "gt01"], "i2v_models": ["cfpp_f2s", "causvid_i2v", "self_forcing_i2v"], "i2v_scenes": ["vb161950", "vb11117140", "vb10462563", "vb14357872", "pq0140", "vb1165991"]}
H = ('60', '120', '240')
TRACKS = {
    't2v': dict(models=design['t2v_models'], scenes=design['t2v_scenes'], suites=('snf', 'vbench_long')),
    'i2v': dict(models=design['i2v_models'], scenes=design['i2v_scenes'], suites=('vbench_i2v', 'vbench_long')),
}
METRICS = {
    't2v': [('snf', 'fBD'), ('snf', 'BFR'), ('snf', 'NBF'), ('snf', 'MCFF_late'), ('snf', 'FP'),
            ('vbench_long', 'background_consistency'), ('vbench_long', 'dynamic_degree')],
    'i2v': [('vbench_i2v', 'i2v_background'), ('vbench_long', 'background_consistency')],
}

# Keys whose difference is expected between two seeds of the same protocol (sample-specific content,
# timings, hosts, file hashes and names that embed the seed or a timestamp).
EXPECTED = [r'(^|\.)values\.', r'(^|\.)records\.\d+\.(fBD|BFR|FP|MCFF_early|MCFF_late|DD_raw_late|drift_frac_late|'
            r'DAR_signed|static_frac|similarity_frac|inlier_ratio_mean|rotation_deg_mean|scale_mean|video)$',
            r'sha256$', r'(^|\.)wall_s$', r'gpu', r'(^|\.)written$', r'(^|\.)finished$', r'max_rss_kb',
            r'results_json', r'(^|\.)log$', r'(^|\.)worker_rc$', r'(^|\.)render\.file$', r'(^|\.)inputs\.240\.path$',
            r'(^|\.)render\.seed$', r'split_clips\.clips', r'per_clip', r'(^|\.)notes$', r'(^|\.)abspath$',
            r'(^|\.)host$', r'(^|\.)input\.cmd$', r'(^|\.)command$', r'CUDA_VISIBLE_DEVICES',
            r'horizons\.\d+\.official\.', r'input_sha256', r'horizons\.240\.input\.path$']
# Provenance text only: fields copied from RUN.final.json that the reused 2026-11-09 CausVid runs did not record
# (scripts/run_distinct_t2v_visual.py writes no 'prompt' or 'category' and a shorter 'setting' string).
PROVENANCE_TEXT = ('render_setting', 'render.setting', 'category', 'render.category', 'prompt')


def norm(v):
    """Strip the checkout root and the seed from strings so path moves do not register as differences."""
    if isinstance(v, str):
        v = v.replace(str(S17), '<ROOT>').replace(str(ROOT), '<ROOT>')
    return v


def flatten(d, pre=''):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(flatten(v, f'{pre}.{k}' if pre else str(k)))
    elif isinstance(d, list) and d and all(isinstance(x, (dict, list)) for x in d):
        out[pre] = f'<list of {len(d)}>'
    else:
        out[pre] = norm(d) if not isinstance(d, list) else [norm(x) for x in d]
    return out


def diff(a, b):
    fa, fb = flatten(a), flatten(b)
    exp, sub = [], []
    for k in sorted(set(fa) | set(fb)):
        va, vb = fa.get(k, '<absent>'), fb.get(k, '<absent>')
        if va == vb:
            continue
        row = dict(key=k, seed0=va, seed17=vb)
        (exp if any(re.search(p, k) for p in EXPECTED) else sub).append(row)
    return exp, sub


def nbf(rec):
    """As reproduce/build_matched.py: NBF = 1000 f_s / W * BFR."""
    if rec.get('BFR') is None:
        return None
    stride = (rec['n_frames'] - 1) / max(rec['n_frames_sampled'] - 1, 1)
    return 1000.0 * (rec['fps'] / round(stride)) / rec['width'] * rec['BFR']


def value(d, suite, metric, h):
    if suite == 'snf':
        r = d['records'][h]
        return nbf(r) if metric == 'NBF' else r.get(metric)
    return d['values'][h].get(metric)


def ordering(vals):
    return tuple(sum(v < x for v in vals) for x in vals)  # competition rank, ties share


def sgn(x, eps=0.0):
    return 0 if abs(x) <= eps else (1 if x > 0 else -1)


cells, comparability, values = [], {}, {}
for track, spec in TRACKS.items():
    for model in spec['models']:
        for scene in spec['scenes']:
            cid = f'{track}/{model}/{scene}'
            rec = dict(cell=cid, files={}, status={}, expected_differences={}, substantive_differences={})
            docs = {}
            for suite in spec['suites']:
                p0 = ROOT / f'raw_matched_2026_11_10/{track}/{model}/{scene}/{suite}/SCORE.json'
                p1 = S17 / f'raw_matched_2026_11_10/{track}/{model}/{scene}/{suite}/SCORE.json'
                rec['files'][suite] = dict(seed0=str(p0), seed17=str(p1))
                d0 = json.loads(p0.read_text()) if p0.is_file() else None
                d1 = json.loads(p1.read_text()) if p1.is_file() else None
                rec['status'][suite] = dict(seed0=d0 and d0.get('status'), seed17=d1 and d1.get('status'))
                docs[suite] = (d0, d1)
                if d0 and d1:
                    e, s = diff(d0, d1)
                    rec['expected_differences'][suite] = [x['key'] for x in e]
                    rec['substantive_differences'][suite] = s
            run17 = S17 / f'videos/journal_matched_2026_11_10/{track}/{model}/{scene}/240s/RUN.final.json'
            r17 = json.loads(run17.read_text()) if run17.is_file() else {}
            rec['seed17_run'] = dict(path=str(run17), seed=r17.get('seed'), use_ema=r17.get('use_ema'),
                                     checkpoint_sha256=r17.get('checkpoint_sha256'),
                                     config_sha256=r17.get('config_sha256'), image_id=r17.get('image_id'),
                                     code_commit=r17.get('code_commit'), inference_sha256=r17.get('inference_sha256'),
                                     patched_model_sha256=r17.get('patched_model_sha256'),
                                     command=[norm(x) for x in r17.get('command', [])])
            # checkpoint/seed as recorded in the score files of each seed
            vb0, vb1 = docs['vbench_long']
            rec['checkpoint_sha256'] = dict(seed0=vb0['render'].get('checkpoint_sha256'),
                                            seed17=vb1['render'].get('checkpoint_sha256'),
                                            seed17_run=r17.get('checkpoint_sha256'))
            rec['seed'] = dict(seed0=vb0['render'].get('seed'), seed17=vb1['render'].get('seed'))
            rec['render_frames'] = dict(seed0=vb0['render']['frames'], seed17=vb1['render']['frames'])
            ok = all(v['seed0'] == 'complete' and v['seed17'] == 'complete' for v in rec['status'].values())
            only_setting = all(x['key'] in PROVENANCE_TEXT
                               for s in rec['substantive_differences'].values() for x in s)
            rec['provenance_text_only_differences'] = sorted({x['key'] for s in rec['substantive_differences'].values()
                                                              for x in s})
            rec['comparable'] = bool(ok and rec['checkpoint_sha256']['seed0'] == rec['checkpoint_sha256']['seed17']
                                     and rec['render_frames']['seed0'] == rec['render_frames']['seed17'] and only_setting)
            comparability[cid] = rec
            for suite, metric in METRICS[track]:
                d0, d1 = docs[suite]
                for h in H:
                    values[(track, model, scene, suite, metric, h)] = (value(d0, suite, metric, h),
                                                                     value(d1, suite, metric, h))

# ---------------------------------------------------------------- paired values and stability
paired, stability = [], {}
for (track, model, scene, suite, metric, h), (a, b) in values.items():
    paired.append(dict(track=track, model=model, scene=scene, suite=suite, metric=metric, horizon=int(h),
                       seed0=a, seed17=b, diff_17_minus_0=None if a is None or b is None else b - a))


def analyse(track, models, label):
    spec = TRACKS[track]
    res = {}
    for suite, metric in METRICS[track]:
        key = f'{suite}:{metric}'
        res[key] = {}
        for h in H + ('change_60_to_240',):
            x0, x1, same_order, within_tau, per_scene, pair_agree, pair_total = [], [], 0, [], {}, 0, 0
            for scene in spec['scenes']:
                v0, v1 = [], []
                for m in models:
                    if h == 'change_60_to_240':
                        a60, b60 = values[(track, m, scene, suite, metric, '60')]
                        a240, b240 = values[(track, m, scene, suite, metric, '240')]
                        v0.append(a240 - a60); v1.append(b240 - b60)
                    else:
                        a, b = values[(track, m, scene, suite, metric, h)]
                        v0.append(a); v1.append(b)
                x0 += v0; x1 += v1
                o0, o1 = ordering(v0), ordering(v1)
                same = o0 == o1
                same_order += same
                for i, j in combinations(range(len(models)), 2):
                    s0, s1 = sgn(v0[i] - v0[j]), sgn(v1[i] - v1[j])
                    pair_total += 1
                    pair_agree += s0 == s1
                t = kendalltau(v0, v1).statistic if len(set(v0)) > 1 and len(set(v1)) > 1 else None
                within_tau.append(t)
                per_scene[scene] = dict(seed0=dict(zip(models, v0)), seed17=dict(zip(models, v1)),
                                        same_ordering=same, ordering_seed0=o0, ordering_seed17=o1)
            x0a, x1a = np.array(x0, float), np.array(x1, float)
            d = x1a - x0a
            tau = kendalltau(x0a, x1a)
            # between-system spread for scale: mean |difference| between systems in the same scene and seed
            between = [abs(per_scene[s][sd][mi] - per_scene[s][sd][mj]) for s in per_scene for sd in ('seed0', 'seed17')
                       for mi, mj in combinations(models, 2)]
            wt = [t for t in within_tau if t is not None and not np.isnan(t)]
            res[key][h] = dict(
                n_cells=len(x0), n_scenes=len(spec['scenes']), scenes_same_ordering=int(same_order),
                pairwise_order_agreement=f'{pair_agree}/{pair_total}',
                kendall_tau_b_all_cells=None if np.isnan(tau.statistic) else float(tau.statistic),
                kendall_p=None if np.isnan(tau.pvalue) else float(tau.pvalue),
                mean_within_scene_tau=float(np.mean(wt)) if wt else None, n_within_scene_tau=len(wt),
                mean_seed0=float(x0a.mean()), mean_seed17=float(x1a.mean()),
                mean_paired_diff=float(d.mean()), median_paired_diff=float(np.median(d)),
                mean_abs_paired_diff=float(np.abs(d).mean()),
                mean_abs_between_system_diff=float(np.mean(between)) if between else None,
                ties_seed0=int(len(x0a) - len(set(x0a))), ties_seed17=int(len(x1a) - len(set(x1a))),
                per_scene=per_scene)
        # sign of the 60->240 change, per cell
        agree, zero, tot, rows = 0, 0, 0, []
        for scene in spec['scenes']:
            for m in models:
                a60, b60 = values[(track, m, scene, suite, metric, '60')]
                a240, b240 = values[(track, m, scene, suite, metric, '240')]
                s0, s1 = sgn(a240 - a60), sgn(b240 - b60)
                tot += 1; agree += s0 == s1; zero += (s0 == 0 or s1 == 0)
                rows.append(dict(model=m, scene=scene, change_seed0=a240 - a60, change_seed17=b240 - b60,
                                 sign_seed0=s0, sign_seed17=s1, agree=s0 == s1))
        up0 = sum(r['sign_seed0'] > 0 for r in rows); up1 = sum(r['sign_seed17'] > 0 for r in rows)
        res[key]['sign_60_to_240'] = dict(agree=agree, total=tot, cells_with_zero_change=zero,
                                          increases_seed0=up0, increases_seed17=up1, cells=rows)
    return res


stability['t2v_all3'] = analyse('t2v', TRACKS['t2v']['models'], 'all')
stability['t2v_without_steady_forcing'] = analyse('t2v', [m for m in TRACKS['t2v']['models'] if m != 'steady_forcing'], 'noSF')
stability['i2v_all3'] = analyse('i2v', TRACKS['i2v']['models'], 'all')

out = dict(
    purpose='Paired seed audit: seed-0 matched panel vs seed-17 study cohort, 36 model-scene cells (CPU only)',
    written_by=str(Path(__file__).resolve()),
    sources=dict(seed0=str(ROOT / 'raw_matched_2026_11_10'), seed17=str(S17 / 'raw_matched_2026_11_10'),
                 seed17_runs=str(S17 / 'videos/journal_matched_2026_11_10')),
    notes=['NBF is derived from BFR exactly as reproduce/build_matched.py nbf().',
           'Ordering = competition ranks of the three (or two) systems within a scene; ties share a rank.',
           'Kendall tau_b across all cells pools scene and system differences; within-scene tau isolates system order.',
           'Expected differences (values, file hashes, timings, names embedding the seed) are listed by key only.'],
    comparability=comparability, paired_values=paired, stability=stability)
OUT.write_text(json.dumps(out, indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o)) + '\n')
print('wrote', OUT)
