#!/usr/bin/env python3
"""Matched-horizon tables, macros and records from the per-video score records (CPU, standard library only).

Adapted from the source repository's scripts/build_journal_matched_tables.py: the statistics, the
bootstrap (seed, draw order) and the formatting are unchanged; only the inputs and outputs moved.

Reads (all inside this release)
* scores/matched/<track>/<model>/<scene>/<suite>.json - one compact record per stored SCORE.json
* scores/matched/queue_status.json                    - job count and failed jobs of the render/score queue
* specs/t2v_prompts_v2.json                           - prompt id -> motion regime
* scores/picture/drift_unrelated_scene_control.json   - unrelated-scene band for Background Drift

Writes into OUT (default reproduce/out/matched)
* matched_*.tex, compact_*.tex, matched_macros.tex  - LaTeX tables and number macros
* journal_matched_records.csv                        - per-video long-format records
* journal_matched_summary.json                       - every number quoted in the text, with its population

Nothing is re-scored. Populations, abstentions and missing jobs are counted from the files,
not assumed. Statistics:

* per-system values are regime macro-averages: mean within transport regime, then mean over
  regimes (T2V has one scene per regime, so this equals the scene mean);
* 95% intervals are percentile bootstraps (10,000 draws, fixed seed) that resample scenes with
  replacement, i.e. source-clustered: the 60/120/240 s values of one rollout always move together;
* horizon change is the within-rollout paired difference 240 s minus 60 s;
* metric agreement is Spearman's rho over videos at one horizon, with a scene-clustered bootstrap.

Entrant policy: SceneTether became public on 2026-11-19 (arXiv:2611.28134, code released) and is entered from
then on; --exclude-scenetether restores the earlier tables. It runs in its own released configuration (native, seed
42), not in the adapted wrapper, so it is written as a separate panel and never mixed with the adapted rows.
Steady-Forcing is entered as its public preprint. Both are author-affiliated; --without-affiliated drops them.

    python reproduce/build_matched.py [--out DIR]
"""
import sys
sys.dont_write_bytecode = True   # keep the release folder free of __pycache__
import argparse
import csv
import glob
import json
import math
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, 'scores', 'matched')
QUEUE = os.path.join(ROOT, 'scores', 'matched', 'queue_status.json')
PROMPTS = os.path.join(ROOT, 'specs', 't2v_prompts_v2.json')
UNRELATED = os.path.join(ROOT, 'scores', 'picture', 'drift_unrelated_scene_control.json')
GEN = TAB = os.path.join(ROOT, 'reproduce', 'out', 'matched')   # set from --out in main()
HORIZONS = ('60', '120', '240')
MIN = {'60': '1 min', '120': '2 min', '240': '4 min'}
B, SEED = 10000, 20261118
FAILED_SCORES = []

T2V_NAMES = {
    'causvid': 'CausVid', 'self_forcing': 'Self-Forcing', 'infinite_forcing': 'Infinite-Forcing',
    'rolling_forcing': 'Rolling-Forcing', 'reward_forcing': 'Reward-Forcing', 'causal_forcing': 'Causal-Forcing',
    'longlive': 'LongLive', 'steady_forcing': 'Steady-Forcing$^\\dagger$',
}
I2V_NAMES = {'causvid_i2v': 'CausVid', 'self_forcing_i2v': 'Self-Forcing', 'cfpp_f2s': 'Causal-Forcing++',
             'scenetether': 'SceneTether$^\\dagger$'}
AFFILIATED = {'steady_forcing', 'scenetether'}
NATIVE = {'scenetether'}  # released configuration and seed of the method itself; reported as a separate panel
T2V_ORDER = ['causvid', 'self_forcing', 'infinite_forcing', 'rolling_forcing', 'reward_forcing', 'causal_forcing',
             'longlive', 'steady_forcing']
I2V_ORDER = ['causvid_i2v', 'self_forcing_i2v', 'cfpp_f2s', 'scenetether']
REGIME_TEX = {
    'channel_flow': 'Channel flow', 'falling_water': 'Falling water', 'oscillatory_water': 'Oscillatory water',
    'accumulating_level': 'Rising level', 'falling_precip': 'Precipitation', 'buoyant_plume': 'Buoyant plume',
    'combustion': 'Combustion', 'windborne': 'Wind-borne', 'geothermal': 'Geothermal',
}


def load(path):
    with open(path) as f:
        return json.load(f)


def nbf(rec):
    """NBF = 1000 f_s / W * BFR, f_s the effective sampled rate (metric_spec_v1.1, section 4)."""
    if rec.get('BFR') is None:
        return None
    stride = (rec['n_frames'] - 1) / max(rec['n_frames_sampled'] - 1, 1)
    fs = rec['fps'] / round(stride)
    return 1000.0 * fs / rec['width'] * rec['BFR']


# ---------------------------------------------------------------- statistics
def mean(xs):
    xs = [x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return sum(xs) / len(xs) if xs else None


def macro(rows, key):
    """rows: list of (regime, value-dict). Mean within regime, then over regimes."""
    by = {}
    for reg, v in rows:
        if v.get(key) is not None:
            by.setdefault(reg, []).append(v[key])
    vals = [mean(v) for v in by.values() if v]
    return mean(vals)


def cluster_resample(rng, scenes, regimes):
    """Resample scenes with replacement (source-clustered). Regimes absent from a draw drop out of its
    macro-average; with one scene per regime a within-regime resample would have no variance at all."""
    return [(regimes[s], s) for s in (rng.choice(scenes) for _ in scenes)]


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def boot_macro(per_scene, regimes, key, rng):
    """per_scene: {scene: value-dict}; regimes: {scene: regime}. Returns (estimate, lo, hi)."""
    scenes = sorted(per_scene)
    est = macro([(regimes[s], per_scene[s]) for s in per_scene], key)
    if est is None:
        return None, None, None
    draws = []
    for _ in range(B):
        smp = cluster_resample(rng, scenes, regimes)
        m = macro([(reg, per_scene[s]) for reg, s in smp], key)
        if m is not None:
            draws.append(m)
    return est, pct(draws, 0.025), pct(draws, 0.975)


def rank(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if len(pairs) < 4:
        return None
    ra, rb = rank([p[0] for p in pairs]), rank([p[1] for p in pairs])
    ma, mb = mean(ra), mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else None


def boot_spearman(units, ka, kb, rng):
    """units: list of (scene, value-dict). Resample scenes (all systems of a scene move together)."""
    est = spearman([u[1].get(ka) for u in units], [u[1].get(kb) for u in units])
    scenes = sorted({u[0] for u in units})
    by = {s: [u for u in units if u[0] == s] for s in scenes}
    draws = []
    for _ in range(B // 5):
        smp = [u for s in (rng.choice(scenes) for _ in scenes) for u in by[s]]
        r = spearman([u[1].get(ka) for u in smp], [u[1].get(kb) for u in smp])
        if r is not None:
            draws.append(r)
    return est, pct(draws, 0.025), pct(draws, 0.975), sum(1 for u in units if u[1].get(ka) is not None and u[1].get(kb) is not None)


# ---------------------------------------------------------------- loading
def queue_status():
    """(jobs, failed): the queue's job count and its failed jobs, as recorded at the end of the run."""
    q = load(QUEUE)
    return [None] * q['n_jobs'], q['failed']


def load_track(track):
    """{model: {scene: {'regime':..., h: {metric: value}}}} plus render metadata."""
    data, meta = {}, {}
    for f in sorted(glob.glob(os.path.join(RAW, track, '*', '*', '*.json'))):
        d = load(f)
        kind = os.path.splitext(os.path.basename(f))[0]
        if d.get('status') != 'complete':
            # named as in the original score tree, so the summary matches the paper build
            FAILED_SCORES.append(f"raw_matched_2026_11_10/{track}/{d['model']}/{d['scene']}/{kind}/SCORE.json")
            continue
        model, scene = d['model'], d['scene']
        ent = data.setdefault(model, {}).setdefault(scene, {h: {} for h in HORIZONS})
        if kind == 'snf':
            ent['regime'] = d.get('category')
            for h in HORIZONS:
                r = d['records'][h]
                ent[h].update(fBD=r.get('fBD'), NBF=nbf(r), MCFF_E=r.get('MCFF_early'), MCFF_L=r.get('MCFF_late'),
                              FP=r.get('FP'), DAR=r.get('DAR_signed'), mask=r.get('mask_version'))
            meta.setdefault(model, {})[scene] = dict(frames=d['inputs']['240']['frames'], setting=d.get('render_setting'))
        else:
            ent['regime'] = ent.get('regime') or d['render'].get('category')
            pre = 'vbi2v_' if kind == 'vbench_i2v' else 'vbl_'
            for h in HORIZONS:
                for k, v in d['values'][h].items():
                    ent[h][pre + k] = v
            meta.setdefault(model, {}).setdefault(scene, {}).update(
                frames=d['render']['frames'], fps=d['render']['fps'], setting=d['render'].get('setting'),
                seed=d['render'].get('seed'), ckpt=d['render'].get('checkpoint_sha256'))
    return data, meta


# ---------------------------------------------------------------- formatting
MINUS = '\\ensuremath{-}'


def num(x, nd):
    t = f'{x:.{nd}f}'
    if t.lstrip('-').strip('0.') == '':   # -0.000 prints as 0.000
        t = t.lstrip('-')
    return t.replace('-', MINUS)


def fmt(x, nd):
    return '--' if x is None else num(x, nd)


def cell(e, nd):
    est, lo, hi = e
    if est is None:
        return '--'
    return f'{num(est, nd)}\\,{{\\scriptsize[{num(lo, nd)},{num(hi, nd)}]}}'


def note(text, width='\\columnwidth'):
    """Plain-type note under a table (IEEEtran sets captions in small capitals, so captions stay short)."""
    return f'\\par\\vspace{{2pt}}\\begin{{minipage}}{{{width}}}\\footnotesize\\raggedright {text}\\end{{minipage}}'


def macro_name(*parts):
    s = ''.join(p.replace('_', ' ').title().replace(' ', '') for p in parts)
    return ''.join(c for c in s if c.isalpha())


def main():
    global GEN, TAB
    ap = argparse.ArgumentParser()
    ap.add_argument('--exclude-scenetether', action='store_true')
    ap.add_argument('--without-affiliated', action='store_true')
    ap.add_argument('--out', default=GEN, help='output directory (default: reproduce/out/matched)')
    args = ap.parse_args()
    GEN = TAB = os.path.abspath(args.out)
    rng = random.Random(SEED)
    os.makedirs(GEN, exist_ok=True)
    jobs, failed = queue_status()
    summary = {'source': 'raw_matched_2026_11_10/*/SCORE.json', 'bootstrap': {'B': B, 'seed': SEED},
               'failed_jobs': sorted(failed), 't2v': {}, 'i2v': {}}
    macros = ['% Generated by scripts/build_journal_matched_tables.py; do not edit.']

    def m(name, val):
        macros.append(f'\\newcommand{{\\{name}}}{{{val}}}')

    # ------------------------------------------------------------ T2V
    t2v, t2v_meta = load_track('t2v')
    t2v_models = [k for k in T2V_ORDER if k in t2v and not (args.without_affiliated and k in AFFILIATED)]
    t2v_missing = [k for k in T2V_ORDER if k not in t2v]
    scenes = sorted({s for k in t2v_models for s in t2v[k]})
    pm = {x['id']: x['category'] for x in load(PROMPTS)['scenes']}
    regimes = {s: pm[s] for s in scenes}
    frames = sorted({v['frames'] for k in t2v_models for v in t2v_meta[k].values()})
    m('TtvNModels', len(t2v_models)); m('TtvNScenes', len(scenes)); m('TtvNVideos', len(t2v_models) * len(scenes))
    m('TtvFrames', ','.join(str(f) for f in frames))
    m('TtvLastSecond', f'{(frames[-1] - 1) / 16:.2f}')
    summary['t2v'].update(models=t2v_models, missing_models=t2v_missing, scenes=scenes, regimes=regimes, frames=frames)

    snf_keys = [('fBD', 2, r'\shortstack{Background\\drift\,\down}'),
                ('NBF', 1, r'\shortstack{Background\\motion\,\down}'),
                ('MCFF_E', 2, r'\shortstack{Early material\\motion}'),
                ('MCFF_L', 2, r'\shortstack{Late material\\motion}'),
                ('FP', 2, r'\shortstack{Motion\\retention}')]
    vb_keys = [('vbl_subject_consistency', 3, r'\shortstack{Subject\\consistency}'),
               ('vbl_background_consistency', 3, r'\shortstack{Background\\consistency}'),
               ('vbl_motion_smoothness', 4, r'\shortstack{Motion\\smoothness}'),
               ('vbl_dynamic_degree', 2, r'\shortstack{Dynamic\\degree}'),
               ('vbl_imaging_quality', 3, r'\shortstack{Imaging\\quality}')]
    rows_csv = []
    for k in t2v_models:
        for s in scenes:
            for h in HORIZONS:
                v = t2v[k][s][h]
                rows_csv.append(dict(track='t2v', model=k, scene=s, regime=regimes[s], horizon=h,
                                     **{kk: v.get(kk) for kk in ['fBD', 'NBF', 'MCFF_E', 'MCFF_L', 'FP', 'DAR'] +
                                        [x[0] for x in vb_keys] + ['vbl_aesthetic_quality']}))

    # per-model stats
    stats = {}
    for k in t2v_models:
        stats[k] = {}
        for h in HORIZONS:
            per = {s: t2v[k][s][h] for s in scenes}
            stats[k][h] = {key: boot_macro(per, regimes, key, rng) for key, _, _ in snf_keys + vb_keys}
            stats[k][h]['fBD_n'] = sum(1 for s in scenes if per[s].get('fBD') is not None)
        # within-rollout change 240-60
        per = {s: {key: (t2v[k][s]['240'][key] - t2v[k][s]['60'][key])
                   if t2v[k][s]['240'].get(key) is not None and t2v[k][s]['60'].get(key) is not None else None
                   for key in ['MCFF_L', 'NBF', 'fBD', 'vbl_dynamic_degree', 'vbl_background_consistency']}
               for s in scenes}
        stats[k]['delta'] = {key: boot_macro(per, regimes, key, rng) for key in per[scenes[0]]}
    summary['t2v']['stats'] = {k: {h: {kk: vv for kk, vv in st.items()} for h, st in stats[k].items()} for k in stats}

    def t2v_table(h, label, caption, foot):
        lines = ['\\begin{table*}[t]', f'\\caption{{{caption}}}', f'\\label{{{label}}}', '\\centering',
                 '\\setlength{\\tabcolsep}{2.6pt}', '\\footnotesize', '\\resizebox{\\textwidth}{!}{%',
                 '\\begin{tabular}{@{}l' + 'c' * (len(snf_keys) + len(vb_keys)) + '@{}}', '\\toprule',
                 f'& \\multicolumn{{{len(snf_keys)}}}{{c}}{{SNF v1.1 (this paper)}} & '
                 f'\\multicolumn{{{len(vb_keys)}}}{{c}}{{VBench-Long dimensions~\\cite{{huang2024vbench++}}}} \\\\',
                 f'\\cmidrule(lr){{2-{1 + len(snf_keys)}}}\\cmidrule(l){{{2 + len(snf_keys)}-{1 + len(snf_keys) + len(vb_keys)}}}',
                 'System & ' + ' & '.join(x[2] for x in snf_keys + vb_keys) + ' \\\\', '\\midrule']
        for k in t2v_models:
            st = stats[k][h]
            fbd = cell(st['fBD'], 2)
            if st['fBD_n'] < len(scenes):
                fbd += f'$^{{{st["fBD_n"]}}}$'
            vals = [fbd] + [cell(st[key], nd) for key, nd, _ in snf_keys[1:]] + [cell(st[key], nd) for key, nd, _ in vb_keys]
            lines.append(T2V_NAMES[k] + ' & ' + ' & '.join(vals) + ' \\\\')
        lines += ['\\bottomrule', '\\end{tabular}}', note(foot, '\\textwidth'), '\\end{table*}']
        return '\n'.join(lines) + '\n'

    cap = 'Text-to-Video Results at {m}, With Intervals'
    foot = ('Mean over {n} prompts, one per kind of motion, with 95\\% intervals from resampling prompts. Background drift is in '
            '\\% of the frame diagonal and background motion in $10^{{-3}}$ frame widths per second; \\down\\ marks the direction '
            'of less background change. Material motion and motion retained have no better direction and are not ranked. '
            'A superscript counts eligible videos where drift abstains. All systems use the common rollout of '
            'Section~\\ref{{sec:entrants}}. $^\\dagger$Shares authors with this paper and uses its own wrapper settings.').format(n=len(scenes))
    with open(os.path.join(GEN, 'matched_t2v_240.tex'), 'w') as f:
        f.write(t2v_table('240', 'tab:t2v240', cap.format(m='Four Minutes'), foot))
    with open(os.path.join(GEN, 'matched_t2v_60.tex'), 'w') as f:
        f.write(t2v_table('60', 'tab:t2v60', cap.format(m='One Minute'), foot))

    # horizon-change table
    dkeys = [('MCFF_L', 2, r'\shortstack{Late material\\motion}'),
             ('NBF', 1, r'\shortstack{Background\\motion}'),
             ('fBD', 2, r'\shortstack{Background\\drift}'),
             ('vbl_dynamic_degree', 2, r'\shortstack{Dynamic\\degree}'),
             ('vbl_background_consistency', 3, r'\shortstack{Background\\consistency}')]
    lines = ['\\begin{table}[t]',
             '\\caption{Change From One to Four Minutes, Text-to-Video}',
             '\\label{tab:t2v_delta}', '\\centering', '\\setlength{\\tabcolsep}{2pt}', '\\scriptsize',
             '\\resizebox{\\columnwidth}{!}{%',
             '\\begin{tabular}{@{}l' + 'c' * len(dkeys) + '@{}}', '\\toprule',
             'System & ' + ' & '.join(x[2] for x in dkeys) + ' \\\\', '\\midrule']
    for k in t2v_models:
        lines.append(T2V_NAMES[k] + ' & ' + ' & '.join(cell(stats[k]['delta'][key], nd) for key, nd, _ in dkeys) + ' \\\\')
    lines += ['\\bottomrule', '\\end{tabular}}', note('Four-minute value minus one-minute value of the same video, mean over prompts with 95\\% intervals. The automatic regions and time windows are rebuilt for each prefix, so this describes the scored videos, not one fixed set of pixels.'), '\\end{table}']
    with open(os.path.join(GEN, 'matched_t2v_delta.tex'), 'w') as f:
        f.write('\n'.join(lines) + '\n')

    # agreement between SNF and VBench on the same videos (240 s, then all horizons)
    pairs = [('NBF', 'vbl_background_consistency', 'Background motion vs.\\ background consistency', -1),
             ('fBD', 'vbl_background_consistency', 'Background drift vs.\\ background consistency', -1),
             ('NBF', 'vbl_subject_consistency', 'Background motion vs.\\ subject consistency', -1),
             ('MCFF_L', 'vbl_dynamic_degree', 'Late material motion vs.\\ dynamic degree', 1),
             ('MCFF_L', 'vbl_background_consistency', 'Late material motion vs.\\ background consistency', 0),
             ('MCFF_L', 'vbl_motion_smoothness', 'Late material motion vs.\\ motion smoothness', 0),
             ('NBF', 'MCFF_L', 'Background motion vs.\\ late material motion', 0)]
    agree = {}
    for h in ('60', '240'):
        units = [(s, t2v[k][s][h]) for k in t2v_models for s in scenes]
        agree[h] = {f'{a}|{b}': boot_spearman(units, a, b, rng) for a, b, _, _ in pairs}
    summary['t2v']['agreement'] = agree
    lines = ['\\begin{table}[t]',
             '\\caption{Rank Correlation With VBench on the Same Videos}',
             '\\label{tab:agreement}', '\\centering', '\\setlength{\\tabcolsep}{2pt}', '\\scriptsize',
             '\\resizebox{\\columnwidth}{!}{%',
             '\\begin{tabular}{@{}lccc@{}}', '\\toprule', 'Pair & Expected & One minute & Four minutes \\\\', '\\midrule']
    for a, b, name, sign in pairs:
        e60, e240 = agree['60'][f'{a}|{b}'], agree['240'][f'{a}|{b}']
        lines.append(f'{name} & {"$-$" if sign < 0 else ("+" if sign > 0 else "?")} & '
                     f'{cell(e60[:3], 2)} & {cell(e240[:3], 2)} \\\\')
    lines += ['\\bottomrule', '\\end{tabular}}', note(f'Spearman $\\rho$ over {len(t2v_models) * len(scenes)} text-to-video outputs with 95\\% intervals; all systems of a prompt are resampled together. Expected: the sign if both scores measure the same thing.'), '\\end{table}']
    with open(os.path.join(GEN, 'matched_agreement.tex'), 'w') as f:
        f.write('\n'.join(lines) + '\n')

    # number macros used in prose
    def put(prefix, e, nd):
        m(prefix, fmt(e[0], nd)); m(prefix + 'Lo', fmt(e[1], nd)); m(prefix + 'Hi', fmt(e[2], nd))
    for a, b, _, _ in pairs:
        for h in ('60', '240'):
            put('Rho' + macro_name(a, b, 'h' + {'60': 'sixty', '240': 'twoforty'}[h]), agree[h][f'{a}|{b}'], 2)
    for k in t2v_models:
        for key in ['MCFF_L', 'NBF', 'fBD', 'vbl_dynamic_degree', 'vbl_background_consistency']:
            put('Dl' + macro_name(k, key), stats[k]['delta'][key], 3 if 'consistency' in key else 2)
        for key, nd, _ in snf_keys + vb_keys:
            put('Tt' + macro_name(k, key), stats[k]['240'][key], nd)
    # how many systems lose late motion / gain background change over the horizon
    n_decay = sum(1 for k in t2v_models if stats[k]['delta']['MCFF_L'][2] is not None and stats[k]['delta']['MCFF_L'][2] < 0)
    n_decay_pt = sum(1 for k in t2v_models if stats[k]['delta']['MCFF_L'][0] < 0)
    n_dd_down = sum(1 for k in t2v_models if stats[k]['delta']['vbl_dynamic_degree'][0] < 0)
    n_bc_up = sum(1 for k in t2v_models if stats[k]['delta']['vbl_background_consistency'][0] > 0)
    m('TtvNDecayCI', n_decay); m('TtvNDecayPt', n_decay_pt); m('TtvNDynDown', n_dd_down); m('TtvNBackUp', n_bc_up)
    summary['t2v'].update(n_decay_ci=n_decay, n_decay_point=n_decay_pt, n_dyn_down=n_dd_down, n_back_up=n_bc_up)
    # model-level rank agreement at 240 s
    def mlev(key):
        return [stats[k]['240'][key][0] for k in t2v_models]
    for a, b in [('NBF', 'vbl_background_consistency'), ('MCFF_L', 'vbl_dynamic_degree'),
                 ('MCFF_L', 'vbl_background_consistency')]:
        r = spearman(mlev(a), mlev(b))
        m('Mrho' + macro_name(a, b), fmt(r, 2)); summary['t2v'][f'model_rho_{a}_{b}'] = r
    # fBD abstentions
    n_abst = sum(1 for k in t2v_models for s in scenes for h in HORIZONS if t2v[k][s][h].get('fBD') is None)
    m('TtvFbdAbst', n_abst); m('TtvNRecords', len(t2v_models) * len(scenes) * 3)
    summary['t2v']['fbd_abstentions'] = n_abst

    # ------------------------------------------------------------ I2V
    i2v, i2v_meta = load_track('i2v')
    i2v_models = [k for k in I2V_ORDER if k in i2v and not (k == 'scenetether' and args.exclude_scenetether)
                  and not (args.without_affiliated and k in AFFILIATED)]
    iscenes = sorted({s for k in i2v_models for s in i2v[k]})
    iregimes = {s: i2v[i2v_models[0]][s]['regime'] for s in iscenes}
    iframes = {k: sorted({v['frames'] for v in i2v_meta[k].values()}) for k in i2v_models}
    m('ItvNModels', len([k for k in i2v_models if k not in NATIVE])); m('ItvNScenes', len(iscenes)); m('ItvNRegimes', len(set(iregimes.values())))
    summary['i2v'].update(models=i2v_models, scenes=iscenes, regimes=iregimes, frames=iframes,
                          excluded=[k for k in i2v if k not in i2v_models])
    ikeys = [('vbi2v_i2v_subject', 3, r'\shortstack{Source subject\\consistency}'),
             ('vbi2v_i2v_background', 3, r'\shortstack{Source background\\consistency}'),
             ('vbl_subject_consistency', 3, r'\shortstack{Subject\\consistency}'),
             ('vbl_background_consistency', 3, r'\shortstack{Background\\consistency}'),
             ('vbl_dynamic_degree', 2, r'\shortstack{Dynamic\\degree}'),
             ('vbl_imaging_quality', 3, r'\shortstack{Imaging\\quality}')]
    istats = {}
    for k in i2v_models:
        istats[k] = {}
        for h in HORIZONS:
            per = {s: i2v[k][s][h] for s in iscenes}
            istats[k][h] = {key: boot_macro(per, iregimes, key, rng) for key, _, _ in ikeys}
            istats[k][h]['n_long'] = sum(1 for s in iscenes if per[s].get('vbl_dynamic_degree') is not None)
            for s in iscenes:
                v = i2v[k][s][h]
                rows_csv.append(dict(track='i2v', model=k, scene=s, regime=iregimes[s], horizon=h,
                                     **{key: v.get(key) for key, _, _ in ikeys}))
        per = {s: {key: (i2v[k][s]['240'][key] - i2v[k][s]['60'][key])
                   if i2v[k][s]['240'].get(key) is not None and i2v[k][s]['60'].get(key) is not None else None
                   for key, _, _ in ikeys} for s in iscenes}
        istats[k]['delta'] = {key: boot_macro(per, iregimes, key, rng) for key, _, _ in ikeys}
    summary['i2v']['stats'] = istats
    lines = ['\\begin{table*}[t]',
             '\\caption{Image-to-Video Results, With Intervals}',
             '\\label{tab:i2v}', '\\centering', '\\setlength{\\tabcolsep}{2.6pt}', '\\footnotesize', '\\resizebox{\\textwidth}{!}{%',
             '\\begin{tabular}{@{}ll' + 'c' * len(ikeys) + '@{}}', '\\toprule',
             f'& & \\multicolumn{{2}}{{c}}{{VBench-I2V}} & \\multicolumn{{{len(ikeys) - 2}}}{{c}}{{VBench-Long}} \\\\',
             f'\\cmidrule(lr){{3-4}}\\cmidrule(l){{5-{2 + len(ikeys)}}}',
             'Length & System & ' + ' & '.join(x[2] for x in ikeys) + ' \\\\', '\\midrule']
    for h in HORIZONS:
        for i, k in enumerate(k for k in i2v_models if k not in NATIVE):
            lines.append((MIN[h] if i == 0 else '') + f' & {I2V_NAMES[k]} & ' +
                         ' & '.join(cell(istats[k][h][key], nd) for key, nd, _ in ikeys) + ' \\\\')
        if h != HORIZONS[-1]:
            lines.append('\\addlinespace')
    for k in (k for k in i2v_models if k in NATIVE):
        lines += ['\\midrule', f'\\multicolumn{{{2 + len(ikeys)}}}{{@{{}}l}}{{\\emph{{Separate panel: the method\'s own released settings, seed 42}}}} \\\\']
        lines += [f'{MIN[h]} & {I2V_NAMES[k]} & ' + ' & '.join(cell(istats[k][h][key], nd) for key, nd, _ in ikeys)
                  + ' \\\\' for h in HORIZONS]
    lines += ['\\bottomrule', '\\end{tabular}}', note(
        f'Mean over {len(set(iregimes.values()))} kinds of motion ({len(iscenes)} sources) with 95\\% intervals from resampling sources. VBench-I2V compares the '
        'last minute of each prefix with the source image; VBench-Long compares the prefix with itself. Upper rows: common '
        'image-conditioned rollout, seed 0. Lower rows: a method that shares authors with this paper ($^\\dagger$), in its own released settings with a '
        'different memory policy and seed, so not a like-for-like comparison. Scores on our own inputs, not VBench leaderboard values.'
        + ''.join(f' {I2V_NAMES[k]} VBench-Long covers {istats[k]["240"]["n_long"]} of {len(iscenes)} sources (one scoring job failed).'
                  for k in i2v_models if istats[k]['240']['n_long'] < len(iscenes)), '\\textwidth'), '\\end{table*}']
    with open(os.path.join(GEN, 'matched_i2v.tex'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    for k in i2v_models:
        for key, nd, _ in ikeys:
            put('Iv' + macro_name(k, key), istats[k]['240'][key], nd)
            put('Idl' + macro_name(k, key), istats[k]['delta'][key], nd)
    n_i2v_bg_down = sum(1 for k in i2v_models if k not in NATIVE and istats[k]['delta']['vbi2v_i2v_background'][2] < 0)
    m('ItvNBgDownCI', n_i2v_bg_down)
    m('NFailedScores', len(FAILED_SCORES)); summary['failed_score_records'] = FAILED_SCORES

    # ------------------------------------------------------------ compact main-text tables and rounded prose macros
    def one(track_stats, k, h, key, nd):
        return fmt(track_stats[k][h][key][0], nd)
    L = ['\\begin{table}[t]', '\\caption{Text-to-Video Systems After Four Minutes}', '\\label{tab:t2v}', '\\centering',
         '\\setlength{\\tabcolsep}{3pt}', '\\footnotesize', '\\begin{tabular}{@{}lccccccc@{}}', '\\toprule',
         '& \\multicolumn{3}{c}{\\textbf{Background}} & \\multicolumn{2}{c}{\\textbf{Material}} & \\multicolumn{2}{c}{\\textbf{VBench-Long}} \\\\',
         '\\cmidrule(lr){2-4}\\cmidrule(lr){5-6}\\cmidrule(l){7-8}',
         '& \\multicolumn{2}{c}{drift} & motion & late & kept & backgr. & dyn. \\\\',
         'System & 1\\,min & 4\\,min & & motion & & consist. & degree \\\\', '\\midrule']
    for k in t2v_models:
        L.append(T2V_NAMES[k] + ' & ' + ' & '.join([one(stats, k, '60', 'fBD', 0), one(stats, k, '240', 'fBD', 0),
                 one(stats, k, '240', 'NBF', 0), one(stats, k, '240', 'MCFF_L', 1), one(stats, k, '240', 'FP', 1),
                 one(stats, k, '240', 'vbl_background_consistency', 2), one(stats, k, '240', 'vbl_dynamic_degree', 2)]) + ' \\\\')
    L += ['\\bottomrule', '\\end{tabular}', note('Drift: \\% of the frame diagonal. Motion: background in $10^{-3}$ frame widths per second, material in pixels '
          'per sampled step. Lower drift and background motion mean a stiller background; material motion has no better direction and is not '
          'ranked. Intervals: Table~\\ref{tab:t2v240}. $^\\dagger$Shares authors with this paper.'), '\\end{table}']
    with open(os.path.join(GEN, 'compact_t2v.tex'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    L = ['\\begin{table}[t]', '\\caption{Image-to-Video Systems After One and Four Minutes}', '\\label{tab:i2v_compact}', '\\centering',
         '\\setlength{\\tabcolsep}{4pt}', '\\footnotesize', '\\begin{tabular}{@{}lccccc@{}}', '\\toprule',
         '& \\multicolumn{2}{c}{\\textbf{Like the source?}} & \\multicolumn{2}{c}{\\textbf{Like itself?}} & \\textbf{Dynamic} \\\\',
         '\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}',
         'System & 1\\,min & 4\\,min & 1\\,min & 4\\,min & \\textbf{degree} \\\\', '\\midrule']
    for k in [k for k in i2v_models if k not in NATIVE] + [k for k in i2v_models if k in NATIVE]:
        if k in NATIVE:
            L.append('\\midrule')
        L.append(I2V_NAMES[k] + ('$^\\ddagger$' if k in NATIVE else '') + ' & ' + ' & '.join(
            [one(istats, k, h, key, 2) for key in ('vbi2v_i2v_background', 'vbl_background_consistency') for h in ('60', '240')]
            + [one(istats, k, '240', 'vbl_dynamic_degree', 2)]) + ' \\\\')
    L += ['\\bottomrule', '\\end{tabular}', note('Like the source: VBench-I2V background consistency with the source image over the last minute. Like itself: VBench-Long '
          'background consistency over the whole video so far. Dynamic degree at four minutes. Intervals: Table~\\ref{tab:i2v}. $^\\dagger$Shares authors with this '
          'paper. $^\\ddagger$Own released settings and seed, not a like-for-like comparison with the rows above.'), '\\end{table}']
    with open(os.path.join(GEN, 'compact_i2v.tex'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    for k in t2v_models:
        m('DrOne' + macro_name(k), one(stats, k, '60', 'fBD', 0)); m('DrFour' + macro_name(k), one(stats, k, '240', 'fBD', 0))
    ad = [k for k in i2v_models if k not in NATIVE]
    for h, nm in (('60', 'One'), ('240', 'Four')):
        v = [istats[k][h]['vbi2v_i2v_background'][0] for k in ad]
        m(f'SrcBg{nm}Min', fmt(min(v), 2)); m(f'SrcBg{nm}Max', fmt(max(v), 2))
        m(f'SrcBg{nm}Tether', one(istats, 'scenetether', h, 'vbi2v_i2v_background', 2)) if 'scenetether' in istats else None
    m('TtvMaxConsChange', fmt(max(abs(stats[k]['delta']['vbl_background_consistency'][0]) for k in t2v_models), 3))
    ctl = UNRELATED   # snfbench/picture/check_drift_unrelated_scenes.py
    if os.path.exists(ctl):
        rec = load(ctl)['records']
        un = [r['drift'] for r in rec if r['kind'] == 'unrelated']
        m('UnrelMed', fmt(pct(un, .5), 0)); m('UnrelLo', fmt(pct(un, .25), 0)); m('UnrelHi', fmt(pct(un, .75), 0))
        m('UnrelFive', fmt(pct(un, .05), 0)); m('UnrelN', len(un))
        m('InlierSelf', fmt(100 * pct([r['inlier_share'] for r in rec if r['kind'] == 'self'], .5), 0))
        m('InlierUnrel', fmt(100 * pct([r['inlier_share'] for r in rec if r['kind'] == 'unrelated'], .5), 0))
    m('TtvNDriftUpCI', ['none', 'one', 'two', 'three', 'four', 'five', 'six', 'all'][sum(1 for k in t2v_models if stats[k]['delta']['fBD'][1] > 0)])

    # ------------------------------------------------------------ entrants (provenance read from the records)
    REL = {'causvid': 'yin2025causvid', 'infinite_forcing': 'infinite-forcing', 'reward_forcing': 'lu2025reward',
           'causal_forcing': 'zhu2026causal', 'cfpp_f2s': 'zhao2026causal_pp', 'self_forcing': 'huang2025selfforcing', 'rolling_forcing': 'liu2025rolling',
           'longlive': 'yang2025longlive', 'steady_forcing': 'minar2025steady', 'causvid_i2v': 'yin2025causvid',
           'self_forcing_i2v': 'huang2025selfforcing', 'scenetether': 'scenetether2026'}
    L = ['\\begin{table}[t]',
         '\\caption{Evaluated Systems and Checkpoints}',
         '\\label{tab:entrants}', '\\centering', '\\setlength{\\tabcolsep}{3pt}', '\\scriptsize',
         '\\begin{tabular}{@{}llccc@{}}', '\\toprule', 'Track & System & Checkpoint & Frames & Scored \\\\', '\\midrule']
    for track, models, meta, names, data in (('T2V', T2V_ORDER, t2v_meta, T2V_NAMES, t2v), ('I2V', I2V_ORDER, i2v_meta, I2V_NAMES, i2v)):
        for k in models:
            if track == 'I2V' and k == 'scenetether' and args.exclude_scenetether:
                continue
            md = meta.get(k, {})
            ck = sorted({(v.get('ckpt') or '')[:8] for v in md.values()} - {''})
            fr = sorted({v.get('frames') for v in md.values() if v.get('frames')})
            cite = f'~\\cite{{{REL[k]}}}' if k in REL else ''
            scored = f'{len(md)}' if md else 'failed'
            native_mark = r'$^\ddagger$' if k in NATIVE else ''
            L.append(f'{track} & {names[k]}{native_mark}{cite} & {"/".join(ck) or "--"} & {",".join(f"{x:,}" for x in fr) or "--"} & {scored} \\\\')
        L.append('\\midrule')
    L[-1] = '\\bottomrule'
    L += ['\\end{tabular}', note('Checkpoint: first eight hexadecimal digits of its SHA-256. At 16 frames per second, 3,837 frames end at 239.75\\,s and '
          '3,841 at 240\\,s. One seed per prompt or source: seed 0, except $^\\ddagger$ (own released settings, seed 42). '
          '$^\\dagger$Shares authors with this paper.'), '\\end{table}']
    with open(os.path.join(GEN, 'matched_entrants.tex'), 'w') as f:
        f.write('\n'.join(L) + '\n')

    # ------------------------------------------------------------ coverage
    m('QueueNJobs', len(jobs)); m('QueueNFailed', len(failed))
    with open(os.path.join(GEN, 'matched_macros.tex'), 'w') as f:
        f.write('\n'.join(macros) + '\n')
    keys = sorted({k for r in rows_csv for k in r})
    with open(os.path.join(TAB, 'journal_matched_records.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows_csv)
    with open(os.path.join(TAB, 'journal_matched_summary.json'), 'w') as f:
        json.dump(summary, f, indent=1, default=str)
    print(json.dumps({'t2v_models': t2v_models, 't2v_missing': t2v_missing, 'i2v_models': i2v_models,
                      'failed_jobs': len(failed), 'fbd_abstentions': n_abst}, indent=1))


if __name__ == '__main__':
    main()
