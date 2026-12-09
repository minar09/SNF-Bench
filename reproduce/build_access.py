#!/usr/bin/env python3
"""Tables and number macros of the IEEE Access manuscript, from the score records in this release (CPU).

Derived by the release builder from the source repository's scripts/build_ieee_access_artifacts.py. The
statistics, bootstrap seeds, draw order and formatting are unchanged; only the inputs moved into scores/
and the figures became optional. Run reproduce/build_matched.py first: this script reads its outputs
(matched_macros.tex, the appendix T2V tables, journal_matched_records.csv and journal_matched_summary.json)
from --matched.

    python reproduce/build_matched.py --out reproduce/out/matched
    python reproduce/build_access.py --matched reproduce/out/matched --out reproduce/out/generated [--figures DIR]

--figures also draws the score-only plots (I2V source similarity over time, with and without the separate
memory-policy panel; matched controls); it needs matplotlib and numpy. Figures that show video frames, and
those drawn by the source repository's journal figure module, are not reproduced here.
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
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORES = os.path.join(ROOT, 'scores')
RAW = os.path.join(SCORES, 'matched')
STAG_CTL = os.path.join(SCORES, 'controls')
STAG_AUD = os.path.join(SCORES, 'sound')
OUT_GEN = os.path.join(ROOT, 'reproduce', 'out', 'generated')   # set from --out
MATCHED = os.path.join(ROOT, 'reproduce', 'out', 'matched')     # set from --matched
OUT_FIG = None                                                  # set from --figures
plt = np = None                                                 # imported only with --figures

# House figure palette
INK, MUTED, GRID, PAPER = '#1F2A36', '#5E6A75', '#E3E7EA', '#F5F7F9'
BLUE, ORANGE, AQUA = '#2a78d6', '#eb6834', '#1baf7a'
PURPLE = '#7c3aed'
GREY = '#A9B2BA'
ONE, TWO = 3.49, 7.16
RC = {
    'font.family': 'DejaVu Sans', 'font.size': 7.5, 'axes.labelsize': 7.5, 'axes.titlesize': 8,
    'xtick.labelsize': 7, 'ytick.labelsize': 7, 'pdf.fonttype': 42, 'axes.spines.top': False,
    'axes.spines.right': False, 'axes.edgecolor': GREY, 'axes.linewidth': 0.6,
    'axes.labelcolor': INK, 'text.color': INK, 'xtick.color': MUTED, 'ytick.color': MUTED,
    'xtick.major.width': 0.5, 'ytick.major.width': 0.5, 'xtick.major.size': 2.5,
    'ytick.major.size': 2.5, 'axes.grid': False, 'lines.solid_capstyle': 'round',
    'lines.solid_joinstyle': 'round',
}

B, SEED = 10000, 20261118
HORIZONS = ('60', '120', '240')

REGIME_LABEL = {
    'channel_flow': 'Channel flow',
    'falling_water': 'Falling water',
    'oscillatory_water': 'Oscillatory water',
    'accumulating_level': 'Rising level',
    'falling_precip': 'Precipitation',
    'buoyant_plume': 'Buoyant plume',
    'combustion': 'Combustion',
    'windborne': 'Wind-borne',
    'geothermal': 'Geothermal',
}

# Known upstream provenance for the 12 public I2V sources
I2V_PROVENANCE = {
    'pq0065': ('Physics-IQ', 'CC BY 4.0'),
    'pq0089': ('Physics-IQ', 'CC BY 4.0'),
    'pq0092': ('Physics-IQ', 'CC BY 4.0'),
    'pq0140': ('Physics-IQ', 'CC BY 4.0'),
    'vb10462563': ('VBench++ (Pexels)', 'Pexels'),
    'vb11117140': ('VBench++ (Pexels)', 'Pexels'),
    'vb1165991': ('VBench++ (Pexels)', 'Pexels'),
    'vb1236906': ('VBench++ (Pexels)', 'Pexels'),
    'vb14357872': ('VBench++ (Pexels)', 'Pexels'),
    'vb161950': ('VBench++ (Pexels)', 'Pexels'),
    'vb2385898': ('VBench++ (Pexels)', 'Pexels'),
    'vb2683365': ('VBench++ (Pexels)', 'Pexels'),
}


def load(path):
    with open(path) as f:
        return json.load(f)


def fmt_num(x, d=2, signed=False):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return '--'
    s = f'{x:+.{d}f}' if signed else f'{x:.{d}f}'
    if s.startswith('-'):
        return r'\ensuremath{-}' + s[1:]
    if s.startswith('+'):
        return r'\ensuremath{+}' + s[1:]
    return s


def fmt_ci(est, lo, hi, d=2, signed=False):
    if est is None:
        return '--'
    return f'{fmt_num(est, d, signed)}\\,{{\\scriptsize[{fmt_num(lo, d, signed)},\\,{fmt_num(hi, d, signed)}]}}'


def mean(xs):
    xs = [x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return sum(xs) / len(xs) if xs else None


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def macro(rows, key):
    by = {}
    for reg, v in rows:
        if v.get(key) is not None:
            by.setdefault(reg, []).append(v[key])
    vals = [mean(v) for v in by.values() if v]
    return mean(vals)


def boot_macro(per_scene, regimes, key, rng):
    scenes = sorted(per_scene)
    est = macro([(regimes[s], per_scene[s]) for s in per_scene], key)
    if est is None:
        return None, None, None
    draws = []
    for _ in range(B):
        smp = [(regimes[s], s) for s in (rng.choice(scenes) for _ in scenes)]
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


def load_scene_regimes():
    rec_path = os.path.join(MATCHED, 'journal_matched_records.csv')
    rows = list(csv.DictReader(open(rec_path)))
    t2v_reg, i2v_reg, i2v_prompts = {}, {}, {}
    for r in rows:
        if r['track'] == 't2v':
            t2v_reg[r['scene']] = r['regime']
        elif r['track'] == 'i2v':
            i2v_reg[r['scene']] = r['regime']
    for sc in sorted(i2v_reg):
        p = os.path.join(RAW, 'i2v', 'echo_forcing', sc, 'vbench_i2v.json')
        if os.path.exists(p):
            i2v_prompts[sc] = load(p).get('prompt', '')
    return t2v_reg, i2v_reg, i2v_prompts


def load_i2v_all(i2v_reg):
    """Load all 5 I2V systems including echo_forcing."""
    models = ['causvid_i2v', 'self_forcing_i2v', 'cfpp_f2s', 'echo_forcing', 'scenetether']
    data = {m: {} for m in models}
    for m in models:
        for scene in sorted(i2v_reg):
            rec = {h: {} for h in HORIZONS}
            for suite, prefix in (('vbench_i2v', 'vbi'), ('vbench_long', 'vbl')):
                p = os.path.join(RAW, 'i2v', m, scene, suite + '.json')
                if not os.path.exists(p):
                    continue
                d = load(p)
                if d.get('status') != 'complete':
                    continue
                vals = d.get('values', {})
                for h in HORIZONS:
                    if h in vals:
                        for k, v in vals[h].items():
                            rec[h][f'{prefix}_{k}'] = v
            data[m][scene] = rec
    return data


def compute_i2v_stats(i2v_data, i2v_reg):
    rng = random.Random(SEED)
    metrics = [
        'vbi_i2v_subject', 'vbi_i2v_background',
        'vbl_subject_consistency', 'vbl_background_consistency',
        'vbl_motion_smoothness', 'vbl_dynamic_degree', 'vbl_imaging_quality',
    ]
    out = {}
    for m, scenes_dict in i2v_data.items():
        out[m] = {}
        for h in HORIZONS:
            out[m][h] = {}
            per_s = {s: scenes_dict[s][h] for s in scenes_dict}
            for k in metrics:
                out[m][h][k] = boot_macro(per_s, i2v_reg, k, rng)
    return out


def compute_echo_vs_scenetether(i2v_data, i2v_reg):
    """Exact paired comparison on all 12 public sources."""
    scenes = sorted(i2v_reg)
    res = {}
    for h in HORIZONS:
        res[h] = {}
        for k in ('vbi_i2v_subject', 'vbi_i2v_background', 'vbl_subject_consistency',
                  'vbl_background_consistency', 'vbl_dynamic_degree', 'vbl_imaging_quality',
                  'vbl_aesthetic_quality'):
            e_vals = [i2v_data['echo_forcing'][s][h][k] for s in scenes]
            st_vals = [i2v_data['scenetether'][s][h][k] for s in scenes]
            st_wins = sum(1 for a, b in zip(st_vals, e_vals) if a > b)
            e_wins = sum(1 for a, b in zip(e_vals, st_vals) if a > b)
            diffs = [a - b for a, b in zip(st_vals, e_vals)]
            res[h][k] = {
                'echo_med': statistics.median(e_vals),
                'st_med': statistics.median(st_vals),
                'echo_mean': mean(e_vals),
                'st_mean': mean(st_vals),
                'st_wins': st_wins,
                'echo_wins': e_wins,
                'med_diff_st_minus_echo': statistics.median(diffs),
                'n': len(scenes),
            }
    return res


def compute_leave_out_affiliated():
    """Verify T2V headline correlations and drift counts excluding steady_forcing."""
    rec_path = os.path.join(MATCHED, 'journal_matched_records.csv')
    rows = list(csv.DictReader(open(rec_path)))
    t2v_no_aff = [r for r in rows if r['track'] == 't2v' and r['model'] != 'steady_forcing' and r['horizon'] == '240']
    def getf(r, k):
        v = r.get(k, '')
        return float(v) if v not in ('', 'None', None) else None
    nbf_v = [getf(r, 'NBF') for r in t2v_no_aff]
    fbd_v = [getf(r, 'fBD') for r in t2v_no_aff]
    mcff_v = [getf(r, 'MCFF_L') for r in t2v_no_aff]
    bg_v = [getf(r, 'vbl_background_consistency') for r in t2v_no_aff]
    dyn_v = [getf(r, 'vbl_dynamic_degree') for r in t2v_no_aff]
    sm_v = [getf(r, 'vbl_motion_smoothness') for r in t2v_no_aff]
    return {
        'n_models': 6,
        'n_videos': len(t2v_no_aff),
        'rho_nbf_bg': spearman(nbf_v, bg_v),
        'rho_fbd_bg': spearman(fbd_v, bg_v),
        'rho_mcff_bg': spearman(mcff_v, bg_v),
        'rho_mcff_sm': spearman(mcff_v, sm_v),
        'rho_mcff_dyn': spearman(mcff_v, dyn_v),
        'rho_nbf_mcff': spearman(nbf_v, mcff_v),
    }


def compute_ceiling_split():
    """Verify post-hoc parent-drift < 10 vs >= 10 split on 18 T2V + 18 I2V translation controls."""
    out = {}
    for trk in ('t2v', 'i2v'):
        base_dir = os.path.join(STAG_CTL, 'control_scores', trk)
        low_up, low_n, high_up, high_n = 0, 0, 0, 0
        parent_drifts, deltas = [], []
        for f in sorted(glob.glob(os.path.join(base_dir, '*.json'))):
            if 'superseded' in os.path.basename(f) or 'partial' in os.path.basename(f):
                continue
            d = load(f)
            if 'modes' not in d:
                continue
            v = d['modes']
            if 'passthrough' not in v or 'translate' not in v:
                continue
            p_fbd = v['passthrough']['snf']['fBD']
            t_fbd = v['translate']['snf']['fBD']
            if p_fbd is None or t_fbd is None:
                continue
            delta = t_fbd - p_fbd
            parent_drifts.append(p_fbd)
            deltas.append(delta)
            if p_fbd < 10.0:
                low_n += 1
                if delta > 0:
                    low_up += 1
            else:
                high_n += 1
                if delta > 0:
                    high_up += 1
        out[trk] = {
            'low_up': low_up, 'low_n': low_n,
            'high_up': high_up, 'high_n': high_n,
            'rho': spearman(parent_drifts, deltas),
            'parent_med': statistics.median(parent_drifts) if parent_drifts else None,
        }
    return out


def load_real_footage():
    """Aggregate real fixed-camera footage floor (13 x 240 s segments)."""
    files = sorted(glob.glob(os.path.join(STAG_CTL, 'real_footage', '*.json')))
    cut_free = []
    edited = []
    abstain_seg = None
    for f in files:
        d = load(f)
        vid = d['video']
        k = d['k']
        r240 = d['records']['240']
        r60 = d['records']['60']
        r120 = d['records']['120']
        entry = {
            'video': vid, 'k': k, 'start_s': d['start_s'],
            'fbd60': r60.get('fBD'), 'fbd120': r120.get('fBD'), 'fbd240': r240.get('fBD'),
            'bfr240': r240.get('BFR'), 'mcffl240': r240.get('MCFF_late'), 'fp240': r240.get('FP'),
            'minutes': d.get('minutes_fixed_regions', {}).get('minutes', []),
        }
        if vid == 'mount_rainier_holiday_hearth' and k == 0:
            abstain_seg = entry
        elif vid == 'mount_rainier_holiday_hearth' and k in (2, 5):
            edited.append(entry)
        else:
            cut_free.append(entry)
    return cut_free, edited, abstain_seg


HEARTH_CUTS_S = (600.5, 1204.0)   # hard cuts in the fireplace video (experimental log, real-footage section)


def load_field_audio(skip_cut_segments=False):
    """Aggregate 4 Wikimedia Commons sites (22 x 240 s segments) + 13 AV coupling segments.

    skip_cut_segments drops the fireplace segments whose 240 s span contains a known video cut."""
    # Development set only (the four sites in field/SOURCES.md); the confirmation set (cfm_*) is read separately.
    site_files = [os.path.join(STAG_AUD, 'field', f'{s}.json') for s in
                  ('mount_rainier_holiday_hearth', 'okanagan_snowmelt', 'santa_rosa_island_waves', 'vojnikov_weir')]
    sites = []
    all_segs_240 = []
    all_rep_flags = {60: 0, 120: 0, 240: 0}
    total_segs = 0
    for f in site_files:
        d = load(f)
        name = os.path.basename(f).replace('.json', '')
        segs = d['segments']
        if skip_cut_segments and name == 'mount_rainier_holiday_hearth':
            segs = [s for s in segs if not any(s['start_s'] <= c < s['start_s'] + 240 for c in HEARTH_CUTS_S)]
        total_segs += len(segs)
        dzs, lks, reps, szs = [], [], [], []
        p_le_05 = 0
        for s in segs:
            for h_obj in s['report']['horizons']:
                hs = int(round(h_obj['horizon_s']))
                rep = h_obj['repetition']['repeated_fraction']
                if rep > 0:
                    all_rep_flags[hs] = all_rep_flags.get(hs, 0) + 1
                if hs == 240:
                    dz = h_obj['drift_z']
                    lk = h_obj['liveliness_kept']
                    sz = max(sm['seam_z'] for sm in h_obj['seams'] if sm.get('seam_z') is not None)
                    dzs.append(dz)
                    lks.append(lk)
                    reps.append(rep)
                    szs.append(sz)
                    if h_obj['p'] <= 0.05:
                        p_le_05 += 1
                    all_segs_240.append({'site': name, 'drift_z': dz, 'p': h_obj['p'],
                                         'lively': lk, 'rep': rep, 'max_seam_z': sz})
        sites.append({
            'site': name, 'n': len(segs),
            'drift_z_med': statistics.median(dzs), 'drift_z_max': max(dzs),
            'p_le_05': p_le_05,
            'lively_min': min(lks), 'lively_max': max(lks),
            'rep_max': max(reps),
            'seam_z_max': max(szs),
        })
    coupling = load(os.path.join(STAG_AUD, 'field', 'COUPLING.json'))
    return sites, all_segs_240, all_rep_flags, total_segs, coupling


FIELD_FLAGS = ('seam', 'replay', 'drift', 'level')   # seam z >= 3 (5 or 8 s), any replay, drift p <= 0.05, |level| > 3 dB


def _field_site_flags(score_path):
    """Per-horizon flags and largest seam z of one site (one score file), with the definitions of
    snfbench/sound/summarize_field_audio_band.py (scored horizons only; seams at the 5 and 8 s strides)."""
    d = load(score_path)
    out = {}
    for H in (60, 120, 240):
        rows = [h for seg in d['segments'] for h in seg['report']['horizons']
                if h['horizon_s'] == H and h.get('status') == 'scored']
        seams = [s['seam_z'] for h in rows for s in h.get('seams', [])
                 if s.get('stride_s') in (5.0, 8.0) and s.get('status') == 'scored']
        reps = [h['repetition'] for h in rows if h.get('repetition', {}).get('status') == 'scored'
                and h['repetition'].get('repeated_fraction') is not None]
        out[H] = {
            'n': len(rows),
            'seam': any(z >= 3.0 for z in seams),
            'seam_max': max(seams) if seams else None,
            'replay': any(r['repeated_fraction'] > 0 for r in reps),
            'drift': any(h['p'] <= 0.05 for h in rows if h.get('p') is not None),
            'level': any(abs(h['level_change_db']) > 3.0 for h in rows if h.get('level_change_db') is not None),
        }
    return out


def load_field_audio_band():
    """False-alarm summary of the sound flags on real recordings, by site: the 4 development sites and the
    18 confirmation sites (cfm_*). Counts come from BAND_dev_n4.json / BAND_confirm_n18.json
    (snfbench/sound/summarize_field_audio_band.py) and are re-derived here from the score files as a check."""
    field = os.path.join(STAG_AUD, 'field')
    dev_files = [os.path.join(field, f'{s}.json') for s in
                 ('mount_rainier_holiday_hearth', 'okanagan_snowmelt', 'santa_rosa_island_waves', 'vojnikov_weir')]
    cfm_files = sorted(glob.glob(os.path.join(field, 'cfm_*.json')))
    assert len(cfm_files) == 18, f'expected 18 confirmation score files, found {len(cfm_files)}'
    out = {}
    for name, band_file, files in (('dev', 'BAND_dev_n4.json', dev_files), ('cfm', 'BAND_confirm_n18.json', cfm_files)):
        band = load(os.path.join(field, band_file))
        band_inputs = sorted(os.path.basename(p) for p in band['inputs_sha256'])
        assert band_inputs == sorted(os.path.basename(p) for p in files), f'{band_file}: input files differ'
        sites = {os.path.basename(f)[:-5]: _field_site_flags(f) for f in files}
        res = {'n_sites': band['n_sites'], 'horizons': {}}
        for H in (60, 120, 240):
            bh = band['horizons'][str(H)]
            flags = bh['sites_with_any_flag']
            ps = bh['pooled_sites']
            seam_max = max(ps['seam_z_5s']['site_max']['max'], ps['seam_z_8s']['site_max']['max'])
            counts = {
                'seam': sum(1 for s in bh['per_site'].values()
                            if s['counts']['seam_z_5s_ge_3']['k'] + s['counts']['seam_z_8s_ge_3']['k'] > 0),
                'replay': flags['replay_flagged'],
                'drift': flags['drift_p_le_0.05'],
                'level': flags['abs_level_change_gt_3db'],
            }
            # Cross-check against the score files themselves.
            for k in FIELD_FLAGS:
                mine = sum(1 for s in sites.values() if s[H][k])
                assert mine == counts[k], f'{name} {H}s {k}: band {counts[k]} vs score files {mine}'
            mine_max = max(s[H]['seam_max'] for s in sites.values() if s[H]['seam_max'] is not None)
            assert abs(mine_max - seam_max) < 1e-9, f'{name} {H}s seam max differs'
            res['horizons'][H] = dict(counts, seam_max=seam_max, n_segments=bh['n_segments'],
                                      n_sites_scored=bh['n_sites_scored'],
                                      drift_sitemed_median=ps['drift_z']['site_median']['median'],
                                      drift_sitemed_max=ps['drift_z']['site_median']['max'],
                                      drift_seg_max=bh['pooled_segments']['drift_z']['max'],
                                      replay_sites=sorted(s for s, v in sites.items() if v[H]['replay']))
        res['seam_any_h'] = sum(1 for s in sites.values() if any(s[H]['seam'] for H in (60, 120, 240)))
        res['seam_max_any_h'] = max(res['horizons'][H]['seam_max'] for H in (60, 120, 240))
        res['n_segments'] = res['horizons'][240]['n_segments']
        out[name] = res
    return out


def load_generated_audio():
    """Aggregate 36 chunked MMAudio tracks (18 T2V + 18 I2V), hard cuts vs 1 s crossfades."""
    by_track = {'t2v': {'hard': [], 'xfade': []}, 'i2v': {'hard': [], 'xfade': []}}
    for trk in ('t2v', 'i2v'):
        for f in sorted(glob.glob(os.path.join(STAG_AUD, 'generated', trk, '*.json'))):
            d = load(f)
            stem = d['stem']
            for var in ('hard', 'xfade'):
                h_last = d['variants'][var]['horizons'][-1]
                seams = {round(sm['stride_s']): sm['seam_z'] for sm in h_last['seams']}
                by_track[trk][var].append({
                    'stem': stem,
                    'drift_z': h_last['drift_z'],
                    'lively': h_last['liveliness_kept'],
                    'rep': h_last['repetition']['repeated_fraction'],
                    'seam_8': seams.get(8),
                    'seam_5': seams.get(5),
                    'seam_7': seams.get(7),
                    'couple_r': h_last['sound_motion']['correlation'],
                    'couple_pct': h_last['sound_motion']['percentile'],
                })
    cp36 = load(os.path.join(STAG_AUD, 'generated', 'COUPLING_PAIRS_n36.json'))
    return by_track, cp36


def write_text(path, content):
    with open(path, 'w') as f:
        f.write(content)


# ------------------------------------------------------------------ Builders
def build_tables_and_macros():
    t2v_reg, i2v_reg, i2v_prompts = load_scene_regimes()
    i2v_data = load_i2v_all(i2v_reg)
    i2v_stats = compute_i2v_stats(i2v_data, i2v_reg)
    echo_cmp = compute_echo_vs_scenetether(i2v_data, i2v_reg)
    no_aff = compute_leave_out_affiliated()
    ctl_t2v = load(os.path.join(STAG_CTL, 'control_scores', 'SUMMARY_t2v_n18.json'))
    ctl_i2v = load(os.path.join(STAG_CTL, 'control_scores', 'SUMMARY_i2v_n18.json'))
    ceiling = compute_ceiling_split()
    fixed_reg = load(os.path.join(STAG_CTL, 'fixed_region', 'SUMMARY.json'))
    seed_aud = load(os.path.join(STAG_CTL, 'seed_pair_audit.json'))
    rf_clean, rf_edit, rf_abst = load_real_footage()
    field_sites, field_all, field_rep_flags, field_n, field_cpl = load_field_audio()
    field_band = load_field_audio_band()
    gen_aud, gen_cpl = load_generated_audio()
    avb = load(os.path.join(STAG_AUD, 'avbench', 'SUMMARY.json'))['results']
    t2v_sum = load(os.path.join(MATCHED, 'journal_matched_summary.json'))

    # 1. Table: Compact T2V main table. Background Motion (NBF) is a secondary diagnostic since the
    #    4 December decision; its scores stay in the appendix tables (matched_t2v_*.tex), not here.
    t2v_order = [
        ('causvid', 'CausVid'),
        ('self_forcing', 'Self-Forcing'),
        ('infinite_forcing', 'Infinite-Forcing'),
        ('rolling_forcing', 'Rolling-Forcing'),
        ('reward_forcing', 'Reward-Forcing'),
        ('causal_forcing', 'Causal-Forcing'),
        ('steady_forcing', r'Steady-Forcing$^\dagger$'),
    ]
    rows_t2v = []
    for m, lbl in t2v_order:
        s60 = t2v_sum['t2v']['stats'][m]['60']
        s240 = t2v_sum['t2v']['stats'][m]['240']
        rows_t2v.append(
            f"{lbl} & {s60['fBD'][0]:.1f} & {s240['fBD'][0]:.1f} & "
            f"{s240['MCFF_L'][0]:.2f} & {s240['FP'][0]:.2f} & "
            f"{s240['vbl_background_consistency'][0]:.3f} & {s240['vbl_dynamic_degree'][0]:.2f} \\\\"
        )
    write_text(os.path.join(OUT_GEN, 'tab_t2v_compact_rows.tex'), '\n'.join(rows_t2v) + '\n')

    # 2. Table: Main I2V table (all 5 systems across 60/120/240 s with 95% source-clustered CIs!)
    i2v_common = [
        ('causvid_i2v', 'CausVid'),
        ('self_forcing_i2v', 'Self-Forcing'),
        ('cfpp_f2s', 'Causal-Forcing++'),
    ]
    i2v_mem = [
        ('echo_forcing', r'Echo-Forcing (port)$^\S$'),
        ('scenetether', r'SceneTether$^\dagger$$^\ddagger$'),
    ]
    def i2v_row_block(model_list):
        lines = []
        for h, hlbl in (('60', '1 min'), ('120', '2 min'), ('240', '4 min')):
            for idx, (m, lbl) in enumerate(model_list):
                st = i2v_stats[m][h]
                hcol = hlbl if idx == 0 else ''
                lines.append(
                    f"{hcol} & {lbl} & "
                    f"{fmt_ci(*st['vbi_i2v_subject'], 3)} & "
                    f"{fmt_ci(*st['vbi_i2v_background'], 3)} & "
                    f"{fmt_ci(*st['vbl_background_consistency'], 3)} & "
                    f"{fmt_ci(*st['vbl_dynamic_degree'], 2)} & "
                    f"{fmt_ci(*st['vbl_imaging_quality'], 3)} \\\\"
                )
            if h != '240':
                lines.append(r'\addlinespace[2pt]')
        return '\n'.join(lines)

    # The separately configured memory-policy panel (Echo-Forcing port, SceneTether) is kept out of the main
    # I2V table and reported in its own appendix table (plan of 3 December: outside the principal tables).
    write_text(os.path.join(OUT_GEN, 'tab_i2v_main_rows.tex'), i2v_row_block(i2v_common) + '\n')
    write_text(os.path.join(OUT_GEN, 'tab_i2v_memory_rows.tex'), i2v_row_block(i2v_mem) + '\n')

    # 3. Table: Paired Echo-Forcing vs SceneTether comparison across 12 sources (medians + win counts)
    echo_lines = []
    for h, hlbl in (('60', '1 min'), ('120', '2 min'), ('240', '4 min')):
        c_sub = echo_cmp[h]['vbi_i2v_subject']
        c_bg = echo_cmp[h]['vbi_i2v_background']
        c_vbg = echo_cmp[h]['vbl_background_consistency']
        c_dyn = echo_cmp[h]['vbl_dynamic_degree']
        c_iq = echo_cmp[h]['vbl_imaging_quality']
        c_aq = echo_cmp[h]['vbl_aesthetic_quality']
        # Every count in parentheses is the number of sources where SceneTether is higher (same direction in each column).
        echo_lines.append(
            f"{hlbl} & "
            f"{c_sub['echo_med']:.3f}/{c_sub['st_med']:.3f} ({c_sub['st_wins']}) & "
            f"{c_bg['echo_med']:.3f}/{c_bg['st_med']:.3f} ({c_bg['st_wins']}) & "
            f"{c_iq['echo_med']:.3f}/{c_iq['st_med']:.3f} ({c_iq['st_wins']}) & "
            f"{c_aq['echo_med']:.3f}/{c_aq['st_med']:.3f} ({c_aq['st_wins']}) \\\\"
        )
    write_text(os.path.join(OUT_GEN, 'tab_echo_paired_rows.tex'), '\n'.join(echo_lines) + '\n')

    # 4. Table: Complete 36-parent (18 T2V + 18 I2V) single-cause matched controls
    edits_meta = [
        ('translate', 'Camera translation'),
        ('matfreeze', 'Material freeze'),
        ('translate_matfreeze', 'Translation + freeze'),
        ('lighting', r'Lighting ($0.75\times$)'),
    ]
    ctl_lines = []
    bm_ctl_lines = []   # Background Motion (secondary) control rows, shown in the appendix table
    for trk, trk_lbl, cdict in (('t2v', 'T2V (18 parents)', ctl_t2v['cells']),
                                ('i2v', 'I2V (18 parents)', ctl_i2v['cells'])):
        ctl_lines.append(f"\\multicolumn{{7}}{{@{{}}l}}{{\\emph{{{trk_lbl}}}}} \\\\")
        for ek, elbl in edits_meta:
            def cell_str(mk, d=2, show_dir='up'):
                c = cdict[f'{ek}/{mk}']
                med = c['median']
                lo, hi = c['ci95']
                cnt = c['n_up'] if show_dir == 'up' else c['n_down']
                arrow = r'$\uparrow$' if show_dir == 'up' else r'$\downarrow$'
                if ek == 'lighting' or (ek == 'matfreeze' and mk == 'fBD') or (ek == 'translate' and mk in ('MCFF_late', 'FP')):
                    return f"\\begin{{tabular}}[t]{{@{{}}c@{{}}}}{fmt_num(med, d, True)}\\\\{{\\tiny[{fmt_num(lo, d, True)},\\,{fmt_num(hi, d, True)}]}}\\end{{tabular}}"
                return f"\\begin{{tabular}}[t]{{@{{}}c@{{}}}}{fmt_num(med, d, True)} ({cnt}/18{arrow})\\\\{{\\tiny[{fmt_num(lo, d, True)},\\,{fmt_num(hi, d, True)}]}}\\end{{tabular}}"

            # Choose direction displayed for counts cleanly
            dir_fbd = 'up'
            dir_bfr = 'down' if ek == 'matfreeze' else 'up'
            dir_mcff = 'down'
            dir_fp = 'down'
            dir_vbg = 'up' if ek == 'matfreeze' else 'down'
            dir_vsm = 'up' if ek == 'matfreeze' else 'down'
            dir_vdyn = 'down'
            bm_ctl_lines.append(f"{trk.upper()}, {elbl[0].lower() + elbl[1:]} & {cell_str('BFR', 3, dir_bfr)} \\\\")
            ctl_lines.append(
                f"{elbl} & "
                f"{cell_str('fBD', 2, dir_fbd)} & "
                f"{cell_str('MCFF_late', 2, dir_mcff)} & "
                f"{cell_str('FP', 2, dir_fp)} & "
                f"{cell_str('background_consistency', 4, dir_vbg)} & "
                f"{cell_str('motion_smoothness', 4, dir_vsm)} & "
                f"{cell_str('dynamic_degree', 3, dir_vdyn)} \\\\"
            )
        if trk == 't2v':
            ctl_lines.append(r'\midrule')
    write_text(os.path.join(OUT_GEN, 'tab_matched_controls_rows.tex'), '\n'.join(ctl_lines) + '\n')
    write_text(os.path.join(OUT_GEN, 'tab_bgmotion_controls_rows.tex'), '\n'.join(bm_ctl_lines) + '\n')

    # 5. Table: Robustness audits (Fixed-region + adjacent minute + seed 0 vs 17 + real footage floor)
    # 5a. Adjacent-minute drift table
    adj_lines = []
    for m, lbl in (('causvid', 'CausVid'), ('self_forcing', 'Self-Forcing'), ('steady_forcing', r'Steady-Forcing$^\dagger$')):
        mins = fixed_reg['minutes'][m]
        adj_vals = [f"{mins[str(i)]['adjacent_median']:.2f}" for i in range(1, 5)]
        cum_4 = mins['4']['cumulative_median']
        in_b = mins['4']['in_band']
        adj_lines.append(f"{lbl} & {' & '.join(adj_vals)} & {cum_4:.2f} & {in_b}/6 \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_adjacent_minute_rows.tex'), '\n'.join(adj_lines) + '\n')

    # 5b. Seed stability table (seed 0 vs seed 17 across 18 T2V + 18 I2V cells at 240 s)
    seed_lines = []
    seed_specs = [
        ('t2v_all3', 'snf:fBD', 'T2V: Background Drift'),
        ('t2v_all3', 'snf:MCFF_late', 'T2V: Late Material Motion'),
        ('t2v_all3', 'snf:FP', 'T2V: Motion Kept'),
        ('t2v_all3', 'vbench_long:background_consistency', 'T2V: VBench-Long bg.\\ consistency'),
        ('i2v_all3', 'vbench_i2v:i2v_background', 'I2V: Source Similarity (bg.)'),
        ('i2v_all3', 'vbench_long:background_consistency', 'I2V: VBench-Long bg.\\ consistency'),
    ]
    for grp, mk, lbl in seed_specs:
        s240 = seed_aud['stability'][grp][mk]['240']
        sg = seed_aud['stability'][grp][mk]['sign_60_to_240']   # sign of the 240 s minus 60 s change, seed 0 vs seed 17
        tau = s240['kendall_tau_b_all_cells']
        same_ord = f"{s240['scenes_same_ordering']}/{s240['n_scenes']}"
        sign_match = f"{sg['agree']}/{sg['total']}"
        seed_lines.append(
            f"{lbl} & {fmt_num(tau, 2)} & {same_ord} & {s240['pairwise_order_agreement']} & {sign_match} \\\\"
        )
    write_text(os.path.join(OUT_GEN, 'tab_seed_audit_rows.tex'), '\n'.join(seed_lines) + '\n')

    # 5c. Real fixed-camera footage vs seed-17 T2V medians (at 240 s)
    # Read seed-17 T2V 240 s values directly from seed_pair_audit paired_values!
    s17_vals = {m: [] for m in ('fBD', 'BFR', 'MCFF_late', 'FP')}
    for pv in seed_aud['paired_values']:
        if pv['track'] == 't2v' and pv['horizon'] == 240 and pv['metric'] in s17_vals:
            s17_vals[pv['metric']].append(pv['seed17'])
    rf_fbd = [x['fbd240'] for x in rf_clean if x['fbd240'] is not None]
    rf_bfr = [x['bfr240'] for x in rf_clean if x['bfr240'] is not None]
    rf_mcff = [x['mcffl240'] for x in rf_clean if x['mcffl240'] is not None]
    rf_fp = [x['fp240'] for x in rf_clean if x['fp240'] is not None]
    # Population: the 10 cut-free segments with a drift score (fireplace segment 0 opens on black and abstains;
    # fireplace segments 2 and 5 contain a hard cut). The experimental log quotes medians over all 13 segments.
    def rf_row(lbl, real, gen):
        return (f"{lbl} & {statistics.median(real):.2f} ({min(real):.2f}--{max(real):.2f}) & "
                f"{statistics.median(gen):.2f} & {sum(v > max(real) for v in gen)}/{len(gen)} \\\\")
    rf_lines = [
        rf_row('Background Drift (\\% diag.)', rf_fbd, s17_vals['fBD']),
        rf_row('Late Material Motion (px/step)', rf_mcff, s17_vals['MCFF_late']),
        rf_row('Motion Kept (late/early)', rf_fp, s17_vals['FP']),
    ]
    write_text(os.path.join(OUT_GEN, 'tab_real_footage_rows.tex'), '\n'.join(rf_lines) + '\n')

    # 5d. Background Motion (secondary diagnostic) in the seed audit and on real footage: appendix only, so the
    #     main seed and real-footage tables carry Background Drift and the material measures alone.
    nbf240 = seed_aud['stability']['t2v_all3']['snf:NBF']['240']
    nbf_sg = seed_aud['stability']['t2v_all3']['snf:NBF']['sign_60_to_240']
    bfr_gen = s17_vals['BFR']
    bgm_lines = [
        r'\multicolumn{2}{@{}l}{\emph{Seed 0 against seed 17 (18 T2V cells)}} \\',
        f"All-cell $\\tau_b$ & {fmt_num(nbf240['kendall_tau_b_all_cells'], 2)} \\\\",
        f"Same scene order & {nbf240['scenes_same_ordering']}/{nbf240['n_scenes']} \\\\",
        f"Pairwise & {nbf240['pairwise_order_agreement']} \\\\",
        f"1$\\to$4\\,min sign & {nbf_sg['agree']}/{nbf_sg['total']} \\\\",
        r'\addlinespace[2pt]',
        r'\multicolumn{2}{@{}l}{\emph{Real footage and generated T2V at 240\,s (px/step)}} \\',
        f"Real, cut-free, median (min--max) & {statistics.median(rf_bfr):.2f} ({min(rf_bfr):.2f}--{max(rf_bfr):.2f}) \\\\",
        f"Generated T2V (18), median & {statistics.median(bfr_gen):.2f} \\\\",
        f"Generated above real max. & {sum(v > max(rf_bfr) for v in bfr_gen)}/{len(bfr_gen)} \\\\",
    ]
    write_text(os.path.join(OUT_GEN, 'tab_bgmotion_audit_rows.tex'), '\n'.join(bgm_lines) + '\n')

    # 6. Table: Real field audio (4 sites, 22 segments) + 36 Generated MMAudio tracks (hard vs xfade)
    site_pretty = {
        'santa_rosa_island_waves': 'Santa Rosa surf (CC0)',
        'mount_rainier_holiday_hearth': 'Mount Rainier hearth (CC BY 3.0)',
        'okanagan_snowmelt': 'Okanagan snowmelt stream (CC0)',
        'vojnikov_weir': 'Vojnikov river weir (Public domain)',
    }
    # Real recordings have no chunk stride: their seam column is the maximum over the candidate strides (5 and 8 s).
    def field_row(s, label=None, n_note=''):
        return (f"{label or site_pretty.get(s['site'], s['site'])} & {s['n']}{n_note} & "
                f"{fmt_num(s['drift_z_med'], 1)} (max {fmt_num(s['drift_z_max'], 1)}) & "
                f"{s['lively_min']:.2f}--{s['lively_max']:.2f} & "
                f"{s['rep_max']:.2f} & "
                f"max {fmt_num(s['seam_z_max'], 1)} & -- \\\\")
    field_sites_cutfree = {s['site']: s for s in load_field_audio(skip_cut_segments=True)[0]}
    aud_lines = [r'\multicolumn{7}{@{}l}{\emph{Real Wikimedia Commons recordings (240\,s segments; development readout, four independent sources)}} \\']
    for s in field_sites:
        aud_lines.append(field_row(s))
        if s['site'] == 'mount_rainier_holiday_hearth':
            aud_lines.append(field_row(field_sites_cutfree[s['site']], label=r'\quad without the 2 segments with a cut'))
    aud_lines.append(r'\midrule')
    aud_lines.append(r'\multicolumn{7}{@{}l}{\emph{Chunked MMAudio-large-44k-v2 soundtracks (8\,s chunks; hard cuts, stride 8\,s; 1\,s crossfades, stride 7\,s)}} \\')
    TRUE_STRIDE = {'hard': 8, 'xfade': 7}   # 8 s chunks overlapped by a 1 s crossfade advance by 7 s
    for trk, trk_lbl in (('t2v', 'T2V'), ('i2v', 'I2V')):
        for var, vlbl in (('hard', 'hard cuts'), ('xfade', 'crossfades')):
            recs = gen_aud[trk][var]
            ts = TRUE_STRIDE[var]
            wrong = [k for k in (5, 7, 8) if k != ts]
            dz_med = statistics.median(r['drift_z'] for r in recs)
            lk_med = statistics.median(r['lively'] for r in recs)
            rep_max = max(r['rep'] for r in recs)
            st = [r[f'seam_{ts}'] for r in recs]
            sw = [max(r[f'seam_{k}'] for k in wrong) for r in recs]
            c_hi = sum(1 for r in recs if r['couple_pct'] >= 0.95)
            aud_lines.append(
                f"{trk_lbl} ({vlbl}) & {len(recs)} & "
                f"{fmt_num(dz_med, 1)} & {lk_med:.2f} & {rep_max:.2f} & "
                f"{fmt_num(statistics.median(st), 1)} ({fmt_num(min(st), 1)} to {fmt_num(max(st), 1)}) & "
                f"{fmt_num(max(sw), 1)} ({'/'.join(str(k) for k in wrong)}\\,s); {c_hi}/{len(recs)} \\\\"
            )
    write_text(os.path.join(OUT_GEN, 'tab_audio_real_gen_rows.tex'), '\n'.join(aud_lines) + '\n')

    # 6b. Table: false alarms of the sound flags on real recordings, by site (4 development vs 18 confirmation
    #     sites, 240 s). Read from BAND_dev_n4.json / BAND_confirm_n18.json, checked against the score files.
    def band_cell(res, key):
        return f"{res['horizons'][240][key]}/{res['horizons'][240]['n_sites_scored']}"
    fb_dev, fb_cfm = field_band['dev'], field_band['cfm']
    band_lines = [
        f"Seams $z \\ge 3$ (5 or 8\\,s stride) & {band_cell(fb_dev, 'seam')} & {band_cell(fb_cfm, 'seam')} \\\\",
        f"Largest Seams $z$ & {fmt_num(fb_dev['horizons'][240]['seam_max'], 1)} & {fmt_num(fb_cfm['horizons'][240]['seam_max'], 1)} \\\\",
        f"Replay flag & {band_cell(fb_dev, 'replay')} & {band_cell(fb_cfm, 'replay')} \\\\",
        f"Sound Drift $p \\le 0.05$ & {band_cell(fb_dev, 'drift')} & {band_cell(fb_cfm, 'drift')} \\\\",
        f"$|$Level change$|$ $>$ 3\\,dB & {band_cell(fb_dev, 'level')} & {band_cell(fb_cfm, 'level')} \\\\",
    ]
    write_text(os.path.join(OUT_GEN, 'tab_audio_field_band_rows.tex'), '\n'.join(band_lines) + '\n')

    # 7. Table: av-benchmark (ImageBind & DeSync) paired comparisons
    avb_groups = [
        ('real', 'Real footage (73 win.)'),
        ('t2v/hard', 'T2V MMAudio, hard cuts (108 win.)'),
        ('t2v/xfade', 'T2V MMAudio, crossfades (108 win.)'),
        ('i2v/hard', 'I2V MMAudio, hard cuts (108 win.)'),
        ('i2v/xfade', 'I2V MMAudio, crossfades (108 win.)'),
    ]
    avb_lines = []
    for gk, glbl in avb_groups:
        mw_ib = avb['matched_vs_wrong'][gk]['ib']
        mw_ds = avb['matched_vs_wrong'][gk]['desync']
        el_ib = avb['early_vs_late'][gk]['ib']
        sa_ds = avb['straddling_vs_aligned'][gk]['desync']
        avb_lines.append(
            f"{glbl} & "
            f"{mw_ib['median_a']:.3f} vs.\\ {mw_ib['median_b']:.3f} ({100*mw_ib['wins']:.0f}\\%) & "
            f"{mw_ds['median_a']:.2f} vs.\\ {mw_ds['median_b']:.2f} ({100*mw_ds['wins']:.0f}\\%) & "
            f"{el_ib['median_a']:.3f} $\\to$ {el_ib['median_b']:.3f} ({100*el_ib['wins']:.0f}\\%) & "
            f"{sa_ds['median_a']:.2f} vs.\\ {sa_ds['median_b']:.2f} ({100*sa_ds['wins']:.0f}\\%) \\\\"
        )
    write_text(os.path.join(OUT_GEN, 'tab_avbench_rows.tex'), '\n'.join(avb_lines) + '\n')

    # 7b. Table: LAION-CLAP prompt score on the same windows (av-benchmark model; CLAP_SUMMARY.json).
    # Generated: matched vs another scene's sound against this scene's prompt. Real: own vs the other video's
    # category sentence (real wrong pairs share the category text, so same-material wrong sound is not scored).
    clap = load(os.path.join(STAG_AUD, 'avbench', 'CLAP_SUMMARY.json'))['results']
    clap_lines = []
    for gk, glbl in avb_groups:
        if gk == 'real':
            mw = clap['real_own_vs_other_text']
            clap_lines.append(
                f"{glbl} & {mw['median_a']:.3f} vs.\\ {mw['median_b']:.3f} ({100*mw['wins']:.0f}\\%)$^\\ast$ & -- & -- & -- \\\\")
            continue
        mw = clap['matched_vs_wrong'][gk]
        el = clap['early_vs_late'][gk]
        sa = clap['aligned_vs_straddling'][gk]   # wins = aligned window higher, i.e. the straddling window scores worse
        clap_lines.append(
            f"{glbl} & "
            f"{mw['median_a']:.3f} vs.\\ {mw['median_b']:.3f} ({100*mw['wins']:.0f}\\%) & -- & "
            f"{el['median_a']:.3f} $\\to$ {el['median_b']:.3f} ({100*el['wins']:.0f}\\%) & "
            f"{sa['median_b']:.3f} vs.\\ {sa['median_a']:.3f} ({100*sa['wins']:.0f}\\%) \\\\"
        )
    write_text(os.path.join(OUT_GEN, 'tab_clap_rows.tex'), '\n'.join(clap_lines) + '\n')

    # 8. Appendix: Updated Entrants table (including Echo-Forcing port, LongLive diagnosis, MMAudio V2A)
    entrants_tex = r"""T2V & CausVid~\cite{yin2025causvid} & \texttt{8b75a848} & 3,837 & 9 (seed 0) \\
T2V & Self-Forcing~\cite{huang2025selfforcing} & \texttt{a0413986} & 3,837 & 9 (seed 0) \\
T2V & Infinite-Forcing~\cite{infinite-forcing} & \texttt{52bf11ea} & 3,837 & 9 (seed 0) \\
T2V & Rolling-Forcing~\cite{liu2025rolling} & \texttt{08448992} & 3,837 & 9 (seed 0) \\
T2V & Reward-Forcing~\cite{lu2025reward} & \texttt{88aebf41} & 3,837 & 9 (seed 0) \\
T2V & Causal-Forcing~\cite{zhu2026causal} & \texttt{cf75ee5c} & 3,837 & 9 (seed 0) \\
T2V & LongLive~\cite{yang2025longlive} & -- & -- & 0/9 (wrapper mismatch) \\
T2V & Steady-Forcing$^\dagger$~\cite{minar2025steady} & \texttt{2caeb6ac} & 3,837 & 9 (seed 0) \\
\midrule
I2V & CausVid~\cite{yin2025causvid} & \texttt{8b75a848} & 3,841 & 12 (seed 0) \\
I2V & Self-Forcing~\cite{huang2025selfforcing} & \texttt{a0413986} & 3,841 & 12 (seed 0) \\
I2V & Causal-Forcing++~\cite{zhao2026causal_pp} & \texttt{8f899a01} & 3,837 & 12 (seed 0; 11 VBL) \\
I2V & Echo-Forcing (port)$^\S$~\cite{wu2026echoforcing} & \texttt{8f899a01} & 3,841 & 12 (seed 42) \\
I2V & SceneTether$^\dagger$$^\ddagger$~\cite{scenetether2026} & \texttt{8f899a01} & 3,841 & 12 (seed 42) \\
\midrule
V2A & MMAudio-large-44k-v2~\cite{cheng2025mmaudio} & 44.1\,kHz & 239.75\,s & 36 soundtracks (18 T2V, 18 I2V) \\
"""
    write_text(os.path.join(OUT_GEN, 'tab_entrants_rows.tex'), entrants_tex)

    # 9. Appendix: 12 public I2V sources + licences table
    src_lines = []
    for sc in sorted(i2v_reg):
        reg = REGIME_LABEL.get(i2v_reg[sc], i2v_reg[sc])
        suite, lic = I2V_PROVENANCE[sc]
        short_p = i2v_prompts.get(sc, '').split('.')[0]
        if len(short_p) > 58:
            short_p = short_p[:55] + '...'
        src_lines.append(f"\\texttt{{{sc}}} & {reg} & {suite} & {lic} & {short_p} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_i2v_sources_rows.tex'), '\n'.join(src_lines) + '\n')

    # 10. Copy full T2V appendix tables and agreement table cleanly (without double-table wrappers)
    # Build clean macro file including all matched_macros + new verified macros!
    base_macros = open(os.path.join(MATCHED, 'matched_macros.tex')).read()
    extra_macros = [
        '\n% ---- Extended IEEE Access macros (generated by scripts/build_ieee_access_artifacts.py) ----',
        f"\\newcommand{{\\EchoSubSixtyMed}}{{{echo_cmp['60']['vbi_i2v_subject']['echo_med']:.3f}}}",
        f"\\newcommand{{\\StSubSixtyMed}}{{{echo_cmp['60']['vbi_i2v_subject']['st_med']:.3f}}}",
        f"\\newcommand{{\\EchoBgSixtyMed}}{{{echo_cmp['60']['vbi_i2v_background']['echo_med']:.3f}}}",
        f"\\newcommand{{\\StBgSixtyMed}}{{{echo_cmp['60']['vbi_i2v_background']['st_med']:.3f}}}",
        f"\\newcommand{{\\EchoSubTwoFortyMed}}{{{echo_cmp['240']['vbi_i2v_subject']['echo_med']:.3f}}}",
        f"\\newcommand{{\\StSubTwoFortyMed}}{{{echo_cmp['240']['vbi_i2v_subject']['st_med']:.3f}}}",
        f"\\newcommand{{\\EchoBgTwoFortyMed}}{{{echo_cmp['240']['vbi_i2v_background']['echo_med']:.3f}}}",
        f"\\newcommand{{\\StBgTwoFortyMed}}{{{echo_cmp['240']['vbi_i2v_background']['st_med']:.3f}}}",
        f"\\newcommand{{\\EchoSubTwoFortyWins}}{{{echo_cmp['240']['vbi_i2v_subject']['st_wins']}}}",
        f"\\newcommand{{\\EchoBgTwoFortyWins}}{{{echo_cmp['240']['vbi_i2v_background']['st_wins']}}}",
        f"\\newcommand{{\\EchoIqTwoFortyMed}}{{{echo_cmp['240']['vbl_imaging_quality']['echo_med']:.3f}}}",
        f"\\newcommand{{\\StIqTwoFortyMed}}{{{echo_cmp['240']['vbl_imaging_quality']['st_med']:.3f}}}",
        f"\\newcommand{{\\EchoIqTwoFortyWins}}{{{echo_cmp['240']['vbl_imaging_quality']['echo_wins']}}}",
        f"\\newcommand{{\\NoAffRhoNbfBg}}{{{fmt_num(no_aff['rho_nbf_bg'], 2)}}}",
        f"\\newcommand{{\\NoAffRhoFbdBg}}{{{fmt_num(no_aff['rho_fbd_bg'], 2)}}}",
        f"\\newcommand{{\\NoAffRhoMcffBg}}{{{fmt_num(no_aff['rho_mcff_bg'], 2)}}}",
        f"\\newcommand{{\\NoAffRhoMcffDyn}}{{{fmt_num(no_aff['rho_mcff_dyn'], 2)}}}",
        f"\\newcommand{{\\CeilLowUpTotal}}{{{ceiling['t2v']['low_up'] + ceiling['i2v']['low_up']}}}",
        f"\\newcommand{{\\CeilLowNTotal}}{{{ceiling['t2v']['low_n'] + ceiling['i2v']['low_n']}}}",
        f"\\newcommand{{\\CeilLowUpTtv}}{{{ceiling['t2v']['low_up']}}}",
        f"\\newcommand{{\\CeilLowNTtv}}{{{ceiling['t2v']['low_n']}}}",
        f"\\newcommand{{\\CeilLowUpItv}}{{{ceiling['i2v']['low_up']}}}",
        f"\\newcommand{{\\CeilLowNItv}}{{{ceiling['i2v']['low_n']}}}",
        f"\\newcommand{{\\CeilRhoTtv}}{{{fmt_num(ceiling['t2v']['rho'], 2)}}}",
        f"\\newcommand{{\\CeilRhoItv}}{{{fmt_num(ceiling['i2v']['rho'], 2)}}}",
        f"\\newcommand{{\\FixedTauFbd}}{{{fixed_reg['measures']['fBD']['240']['cell_tau']:.2f}}}",
        f"\\newcommand{{\\FixedTauBfr}}{{{fixed_reg['measures']['BFR']['240']['cell_tau']:.2f}}}",
        f"\\newcommand{{\\FixedTauFp}}{{{fixed_reg['measures']['FP']['240']['cell_tau']:.2f}}}",
        f"\\newcommand{{\\FixedTauMcff}}{{{fixed_reg['measures']['MCFF_late']['240']['cell_tau']:.2f}}}",
        f"\\newcommand{{\\SeedTauFbd}}{{{seed_aud['stability']['t2v_all3']['snf:fBD']['240']['kendall_tau_b_all_cells']:.2f}}}",
        f"\\newcommand{{\\SeedTauItvBg}}{{{seed_aud['stability']['i2v_all3']['vbench_i2v:i2v_background']['240']['kendall_tau_b_all_cells']:.2f}}}",
        f"\\newcommand{{\\RealNSegClean}}{{{len(rf_clean)}}}",
        f"\\newcommand{{\\RealFbdMax}}{{{max(rf_fbd):.2f}}}",
        f"\\newcommand{{\\FieldNSeg}}{{{field_n}}}",
        f"\\newcommand{{\\FieldDriftMed}}{{{statistics.median(x['drift_z'] for x in field_all):.1f}}}",
        f"\\newcommand{{\\FieldDriftMax}}{{{max(x['drift_z'] for x in field_all):.1f}}}",
        f"\\newcommand{{\\FieldDriftSig}}{{{sum(1 for x in field_all if x['p'] <= 0.05)}}}",
        f"\\newcommand{{\\GenHardSeamTtvMed}}{{{statistics.median(r['seam_8'] for r in gen_aud['t2v']['hard']):.1f}}}",
        f"\\newcommand{{\\GenHardSeamItvMed}}{{{statistics.median(r['seam_8'] for r in gen_aud['i2v']['hard']):.1f}}}",
        # Crossfaded tracks are read at their true 7 s stride (8 s chunks, 1 s overlap).
        f"\\newcommand{{\\GenXfadeSeamTtvMed}}{{{fmt_num(statistics.median(r['seam_7'] for r in gen_aud['t2v']['xfade']), 1)}}}",
        f"\\newcommand{{\\GenXfadeSeamItvMed}}{{{fmt_num(statistics.median(r['seam_7'] for r in gen_aud['i2v']['xfade']), 1)}}}",
        f"\\newcommand{{\\StIqTwoFortyWins}}{{{echo_cmp['240']['vbl_imaging_quality']['st_wins']}}}",
        f"\\newcommand{{\\StAqTwoFortyWins}}{{{echo_cmp['240']['vbl_aesthetic_quality']['st_wins']}}}",
        r'\newcommand{\AudCoupleMatchedPct}{1.00}',
        r'\newcommand{\AudCoupleOtherPct}{0.05}',
        r'\newcommand{\AudCoupleShifts}{102}',
        # Sound flags on real recordings by site: development (4 sites) and confirmation (18 sites), 240 s.
        f"\\newcommand{{\\FieldBandDevSites}}{{{field_band['dev']['n_sites']}}}",
        f"\\newcommand{{\\FieldBandDevSegs}}{{{field_band['dev']['n_segments']}}}",
        f"\\newcommand{{\\FieldBandCfmSites}}{{{field_band['cfm']['n_sites']}}}",
        f"\\newcommand{{\\FieldBandCfmSegs}}{{{field_band['cfm']['n_segments']}}}",
        f"\\newcommand{{\\FieldBandAllSites}}{{{field_band['dev']['n_sites'] + field_band['cfm']['n_sites']}}}",
        f"\\newcommand{{\\FieldBandCfmSeamFlagAnyH}}{{{field_band['cfm']['seam_any_h']}}}",
        f"\\newcommand{{\\FieldBandCfmSeamMax}}{{{fmt_num(field_band['cfm']['horizons'][240]['seam_max'], 1)}}}",
        f"\\newcommand{{\\FieldBandCfmSeamMaxAnyH}}{{{fmt_num(field_band['cfm']['seam_max_any_h'], 1)}}}",
        f"\\newcommand{{\\FieldBandDevSeamMax}}{{{fmt_num(field_band['dev']['horizons'][240]['seam_max'], 1)}}}",
        f"\\newcommand{{\\FieldBandCfmReplay}}{{{field_band['cfm']['horizons'][240]['replay']}}}",
        f"\\newcommand{{\\FieldBandCfmDrift}}{{{field_band['cfm']['horizons'][240]['drift']}}}",
        f"\\newcommand{{\\FieldBandCfmLevel}}{{{field_band['cfm']['horizons'][240]['level']}}}",
        f"\\newcommand{{\\FieldBandCfmDriftSiteMed}}{{{fmt_num(field_band['cfm']['horizons'][240]['drift_sitemed_median'], 1)}}}",
        f"\\newcommand{{\\FieldBandCfmDriftSiteMedMax}}{{{fmt_num(field_band['cfm']['horizons'][240]['drift_sitemed_max'], 1)}}}",
        f"\\newcommand{{\\FieldBandCfmDriftSegMax}}{{{fmt_num(field_band['cfm']['horizons'][240]['drift_seg_max'], 1)}}}",
    ]
    write_text(os.path.join(OUT_GEN, 'access_macros.tex'), base_macros + '\n'.join(extra_macros) + '\n')

    # 11. Appendix T2V tables and the VBench agreement table: copied from the journal build with the
    #     measure names used in this manuscript (one name per measure).
    renames = [
        (r'\shortstack{Motion\\retention}', r'\shortstack{Motion\\kept}'),
        ('motion retained have no better direction', 'Motion Kept have no better direction'),
        (r'\shortstack{Background\\motion\,\down}', r'\shortstack{Background\\motion$^\ast$\,\down}'),
        ('SNF v1.1 (this paper)', 'SNF v1.1'),
        ('background motion in $10^{-3}$ frame widths per second;',
         r'background motion ($^\ast$secondary diagnostic, Appendix~\ref{app:bgmotion}) in $10^{-3}$ frame widths per second;'),
        (r' $^\dagger$Shares authors with this paper and uses its own wrapper settings.', r' $^\dagger$Shares authors with this paper.'),
    ]
    for name in ('matched_t2v_240', 'matched_t2v_60', 'matched_t2v_delta', 'matched_agreement'):
        txt = open(os.path.join(MATCHED, name + '.tex')).read()
        for a, b in renames:
            txt = txt.replace(a, b)
        write_text(os.path.join(OUT_GEN, name + '.tex'), txt)

    # Print verification report
    print('=== VERIFICATION SUMMARY ===')
    print('Echo vs SceneTether 240s medians:',
          f"subj {echo_cmp['240']['vbi_i2v_subject']['echo_med']:.3f} vs {echo_cmp['240']['vbi_i2v_subject']['st_med']:.3f} (ST wins {echo_cmp['240']['vbi_i2v_subject']['st_wins']}/12)",
          f"bg {echo_cmp['240']['vbi_i2v_background']['echo_med']:.3f} vs {echo_cmp['240']['vbi_i2v_background']['st_med']:.3f} (ST wins {echo_cmp['240']['vbi_i2v_background']['st_wins']}/12)")
    print('Echo vs SceneTether 240s macro-means:',
          f"subj {i2v_stats['echo_forcing']['240']['vbi_i2v_subject'][0]:.3f} vs {i2v_stats['scenetether']['240']['vbi_i2v_subject'][0]:.3f}",
          f"bg {i2v_stats['echo_forcing']['240']['vbi_i2v_background'][0]:.3f} vs {i2v_stats['scenetether']['240']['vbi_i2v_background'][0]:.3f}")
    print('Leave-out-affiliated T2V correlations:', {k: round(v, 3) if isinstance(v, float) else v for k, v in no_aff.items()})
    print('High-drift ceiling split (<10):', ceiling)
    print('Field audio:', f'{field_n} segs, rep flags={field_rep_flags}, drift_z med={statistics.median(x["drift_z"] for x in field_all):.2f}, p<=0.05={sum(1 for x in field_all if x["p"] <= 0.05)}/{field_n}')
    print('Gen audio hard seam_8 medians:',
          f"T2V={statistics.median(r['seam_8'] for r in gen_aud['t2v']['hard']):.2f} [{min(r['seam_8'] for r in gen_aud['t2v']['hard']):.1f},{max(r['seam_8'] for r in gen_aud['t2v']['hard']):.1f}]",
          f"I2V={statistics.median(r['seam_8'] for r in gen_aud['i2v']['hard']):.2f} [{min(r['seam_8'] for r in gen_aud['i2v']['hard']):.1f},{max(r['seam_8'] for r in gen_aud['i2v']['hard']):.1f}]")
    print('Gen audio xfade seam_8 medians:',
          f"T2V={statistics.median(r['seam_8'] for r in gen_aud['t2v']['xfade']):.2f}, I2V={statistics.median(r['seam_8'] for r in gen_aud['i2v']['xfade']):.2f}")
    print('Gen coupling n36 summary:', json.dumps(gen_cpl['summary'], indent=2))
    print('Field band (240 s, sites flagged):',
          {k: {f: v['horizons'][240][f] for f in FIELD_FLAGS + ('seam_max',)} for k, v in field_band.items()},
          'cfm replay sites:', field_band['cfm']['horizons'][240]['replay_sites'],
          'cfm seam max any horizon:', round(field_band['cfm']['seam_max_any_h'], 2))
    print('Field coupling summary:', json.dumps(field_cpl['summary'], indent=2))

    # ------------------------------------------------------------------ Score-only figures (optional)
    if OUT_FIG:
        build_fig_i2v_echo(i2v_stats)                      # appendix: with the memory-policy panel
        build_fig_i2v_echo(i2v_stats, memory_panel=False)  # main text: the three standard rollouts only
        build_fig_matched_controls(ctl_t2v['cells'], ctl_i2v['cells'])
    build_sound_calibration()
    build_settings_cost()
    build_picture_robustness()
    build_same_clip_baselines()


REVIEW4_SOUND = os.path.join(SCORES, 'review4', 'sound')


REVIEW4_PICTURE = os.path.join(SCORES, 'review4', 'picture')


def build_picture_robustness():
    """Frozen-output reference rows and Background Drift abstention (external reviews, 2026-12-07). Inputs:
    FROZEN_FLAG.json (scripts/review4_frozen_flag.py), static_collapse/VBENCH.json
    (scripts/review4_static_collapse.py) and drift_abstention/SUMMARY.json (scripts/review4_drift_abstention.py)."""
    ff = load(os.path.join(REVIEW4_PICTURE, 'FROZEN_FLAG.json'))
    tb = ff['table']

    def cell(grp, hz, key, d=2):
        v = tb.get(f'{grp}/{hz}s/{key}')
        if not v:
            return '--'
        return f"{fmt_num(v['median'], d)} {{\\tiny[{fmt_num(v['min'], d)}, {fmt_num(v['max'], d)}]}}"

    def n(grp, hz):
        v = tb.get(f'{grp}/{hz}s/MCFF_late')
        return str(v['n']) if v else '--'
    groups = (
        ('Opening frame held, T2V', 'frozen_auto/t2v'),
        ('Opening frame held, I2V', 'frozen_auto/i2v'),
        ('Material frozen at 30\\,s, T2V', 'matfreeze/t2v'),
        ('Material frozen at 30\\,s, I2V', 'matfreeze/i2v'),
        ('Unedited generated, T2V', 'generated_control_passthrough/t2v'),
        ('Unedited generated, I2V', 'generated_control_passthrough/i2v'),
        ('T2V panel, seed 0', 'generated_seed0_panel/t2v'),
        ('Real footage, cut-free', 'real/real'),
    )
    rows = []
    for lbl, g in groups:
        rows.append(f"{lbl} & {n(g, 60)} & {cell(g, 60, 'MCFF_late')} & {cell(g, 60, 'FP')} & "
                    f"{n(g, 240)} & {cell(g, 240, 'MCFF_late')} & {cell(g, 240, 'FP')} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_frozen_ref_rows.tex'), '\n'.join(rows) + '\n')
    fl = ff['flags']
    vb = load(os.path.join(REVIEW4_PICTURE, 'static_collapse', 'VBENCH.json'))['rows']
    vl = [r['vbench']['long']['values'] for r in vb if r['vbench']['long'].get('status') == 'complete']
    da = load(os.path.join(REVIEW4_PICTURE, 'drift_abstention', 'SUMMARY.json'))['summary']
    fb, ef = da['fallback'], da['effects']
    real = [v for k, v in fb.items() if k.startswith('real/')]
    m = [
        ('FrzN', sum(tb[f'frozen_auto/{t}/60s/MCFF_late']['n'] for t in ('t2v', 'i2v'))),
        ('FrzFlagTau', fmt_num(fl['60s']['tau'], 2)),
        ('FrzFlagFrozen', f"{fl['60s']['frozen_frame0_auto']['flagged']}"),
        ('FrzFlagFrozenN', f"{fl['60s']['frozen_frame0_auto']['n']}"),
        ('FrzFlagReal', f"{fl['60s']['real_cut_free']['flagged']}"),
        ('FrzFlagRealN', f"{fl['60s']['real_cut_free']['n']}"),
        ('FrzVbN', len(vl)),
        ('FrzVbBgMin', fmt_num(min(v['background_consistency'] for v in vl), 3)),
        ('FrzVbDynMax', fmt_num(max(v['dynamic_degree'] for v in vl), 1)),
        ('DrFbRealFrames', sum(v['fallback_frames'] for v in real)),
        ('DrRepro', '10^{%d}' % math.ceil(math.log10(da['reproduction']['max_abs_diff_vs_stored']))),
    ]
    for trk in ('t2v', 'i2v'):
        for var, tag in (('abstain_frame', 'Frame'), ('abstain_clip', 'Clip')):
            c = ef[f'{trk}/translate/{var}']
            m += [(f'DrTr{trk.capitalize()}{tag}Up', c['n_up']), (f'DrTr{trk.capitalize()}{tag}N', c['n'])]
    lab ={'real': 'Real footage (13 segments)', 'control/t2v': 'Matched controls, T2V', 'control/i2v': 'Matched controls, I2V',
           'cohort/t2v/60s': 'T2V seed-17 rollouts, 60\\,s', 'cohort/t2v/240s': 'T2V seed-17 rollouts, 240\\,s'}
    agg = {}
    for k, v in fb.items():
        key = 'real' if k.startswith('real/') else ('/'.join(k.split('/')[:2]) if k.startswith('control/') else k)
        if key not in lab:
            continue
        a = agg.setdefault(key, dict(clips=0, any=0, fr=0, late=0, inl=[]))
        a['clips'] += v['clips']; a['any'] += v['clips_with_any_fallback']
        a['fr'] += v['fallback_frames']; a['late'] += v['late_frames']; a['inl'].append(v['median_inliers'])
    rows = []
    for key in lab:
        a = agg[key]
        a['pct'], a['minl'] = 100 * a['fr'] / a['late'], statistics.median(a['inl'])
        rows.append(f"{lab[key]} & {a['any']}/{a['clips']} & {a['pct']:.1f} & {a['minl']:.0f} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_drift_fallback_rows.tex'), '\n'.join(rows) + '\n')
    g = [agg[k] for k in lab if k != 'real']   # text macros use the same aggregates as the table rows
    m += [('DrFbRealInl', f"{agg['real']['minl']:.0f}"),
          ('DrFbGenLo', f"{min(a['pct'] for a in g):.0f}"), ('DrFbGenHi', f"{max(a['pct'] for a in g):.0f}"),
          ('DrFbGenInlLo', f"{min(a['minl'] for a in g):.0f}"), ('DrFbGenInlHi', f"{max(a['minl'] for a in g):.0f}")]
    macros = [f"\\newcommand{{\\{k.replace('T2v', 'Ttv').replace('I2v', 'Itv')}}}{{{v}}}" for k, v in m]
    write_text(os.path.join(OUT_GEN, 'robustness_macros.tex'), '\n'.join(macros) + '\n')
    rows = []
    for var, lbl in (('v11', 'Frozen v1.1 (fallback)'), ('abstain_frame', 'Skip such frames'),
                     ('abstain_clip', 'Drop such clips')):
        cells = []
        for trk in ('t2v', 'i2v'):
            c = ef[f'{trk}/translate/{var}']
            cells.append(f"{fmt_num(c['median'], 2)} {{\\tiny[{fmt_num(c['ci95'][0], 2)}, {fmt_num(c['ci95'][1], 2)}]}} ({c['n_up']}/{c['n']})")
        rows.append(f"{lbl} & {cells[0]} & \\multicolumn{{2}}{{c}}{{{cells[1]}}} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_drift_abstain_rows.tex'), '\n'.join(rows) + '\n')


def build_same_clip_baselines():
    """Simple baselines on the same clips (peer suggestions, 2026-12-08 and 12-09). Inputs: same_clip_baselines/
    SUMMARY.json and SPECIFIC.json (scripts/review4_same_clip_baselines.py): counts against each control's own unedited
    copy, translation against the sham warp on the same parent, held opening frame against cut-free real footage, and
    Spearman rho with Background Drift over the seed-17 T2V rollouts."""
    d = os.path.join(REVIEW4_PICTURE, 'same_clip_baselines')
    s, sp = load(os.path.join(d, 'SUMMARY.json')), load(os.path.join(d, 'SPECIFIC.json'))
    c, hv, ro = s['controls'], s['held_vs_real'], s['rollouts']
    tv, mr, fz, hv2, ro2 = sp['translate_vs_sham'], sp['material_residual'], sp['freeze'], sp['held_vs_real'], sp['rollouts']

    def held(m):
        v = hv2.get(f'{m}@60') or hv.get(f'{m}@60')
        return f"{v['held_inside_real_range']}/{v['held_n']}" if v else '--'

    def rho(m):
        v = ro2.get(f't2v/{m}') or ro.get(f't2v/{m}')
        return fmt_num(v['spearman_with_fBD_240'], 2) if v and v.get('spearman_with_fBD_240') is not None else '--'
    bg_rows = (('Background Drift (ours)', 'fBD'), ('VBench-Long bg.\\ inconsistency', 'vbench_bg_drop'),
               ('CLIP, whole frame', 'clip_first'), ('DreamSim, whole frame', 'ds_first'),
               ('DINO, whole-frame token', 'dino_cls_first'), ('DINO patches, whole frame', 'dino_all_first'),
               ('DINO patches, background only', 'dino_bg_first'))
    rows = []
    for lbl, m in bg_rows:
        cells = []
        for trk in ('t2v', 'i2v'):
            v = tv.get(f'{trk}/{m}')
            cells.append(str(v['translate_up']) if v else str(c[f'{trk}/translate/{m}']['up']))
        for trk in ('t2v', 'i2v'):
            v = tv.get(f'{trk}/{m}')
            cells.append(str(v['translate_gt_sham']) if v else '--')
        for trk in ('t2v', 'i2v'):
            v = fz.get(f'{trk}/{m}')
            cells.append(str(v['down']) if v else str(c[f'{trk}/matfreeze/{m}']['down']))
        for trk in ('t2v', 'i2v'):
            v = tv.get(f'{trk}/{m}')
            cells.append(str(v['lighting_up']) if v else str(c[f'{trk}/lighting/{m}']['up']))
        cells += [held(m) if m != 'fBD' else '--', rho(m) if m != 'fBD' else '--']
        rows.append(f"{lbl} & " + ' & '.join(cells) + ' \\\\')
    write_text(os.path.join(OUT_GEN, 'tab_baselines_bg_rows.tex'), '\n'.join(rows) + '\n')
    rows = []
    for lbl, m in (('Late Material Motion (ours)', 'MCFF_late'), ('Material flow, uncompensated', 'DD_raw_late')):
        cells = [str(mr[f'{trk}/{m}']['translate_down']) for trk in ('t2v', 'i2v')]
        cells += [str(mr[f'{trk}/{m}']['residual_below_zero']) for trk in ('t2v', 'i2v')]
        cells += [str(c[f'{trk}/matfreeze/{m}']['down']) for trk in ('t2v', 'i2v')]
        cells += [str(mr[f'{trk}/{m}']['lighting_down']) for trk in ('t2v', 'i2v')]
        cells += [held(m), '--']
        rows.append(f"{lbl} & " + ' & '.join(cells) + ' \\\\')
    write_text(os.path.join(OUT_GEN, 'tab_baselines_mat_rows.tex'), '\n'.join(rows) + '\n')
    m = []
    for trk in ('t2v', 'i2v'):
        T = 'Ttv' if trk == 't2v' else 'Itv'
        r = mr[f'{trk}/MCFF_late']
        m += [(f'BlRes{T}Below', r['residual_below_zero']), (f'BlRes{T}N', r['n']),
              (f'BlRes{T}Share', f"{round(100 * r['sham_share_of_translate_dip']):d}")]
    m += [('BlHeldRealN', hv['ds_first@60']['real_n']), ('BlHeldN', hv['ds_first@60']['held_n']),
          ('BlRolloutN', ro['t2v/ds_first']['n'])]
    macros = [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in m]
    write_text(os.path.join(OUT_GEN, 'baselines_macros.tex'), '\n'.join(macros) + '\n')

def build_settings_cost():
    """Main-text settings and cost table (external reviews, 2026-12-07). Input: COMPUTE.json
    (scripts/review4_compute_profile.py), which reads every value from existing run and score records."""
    c = load(os.path.join(REVIEW4_PICTURE, 'COMPUTE.json'))
    cfg, rw, sc = c['configs'], c['render_wall_clock_s'], c['scoring']

    def steps(k):
        x = cfg[k]
        n = x['nfe_per_block']
        f = x.get('first_chunk_steps')
        return f"{n} ({len(f)} first)" if f else str(n)

    def mins(keys):
        v = [rw[k]['median'] for k in keys]
        return f"{statistics.median(v) / 60:.0f}"
    groups = (
        ('T2V, 7 systems', '69410d1b5f37', '3,837', '0', mins(['t2v/causvid/seed17', 't2v/self_forcing/seed17', 't2v/steady_forcing/seed17'])),
        ('I2V CausVid, Self-Forcing', '9ef976300dd2', '3,841', '0', mins(['i2v/causvid_i2v/seed17', 'i2v/self_forcing_i2v/seed17'])),
        ('I2V Causal-Forcing++', 'caef58f0aedb', '3,837', '0', mins(['i2v/cfpp_f2s/seed17'])),
    )
    rows = []
    for lbl, k, fr, seed, m in groups:
        x = cfg[k]
        rows.append(f"{lbl} & {fr} & {x['frames_per_block']} & {steps(k)} & {x['sink_frames']} / {x['local_attention_frames']} & {seed} & {m} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_settings_rows.tex'), '\n'.join(rows) + '\n')
    macros = [
        f"\\newcommand{{\\CostSnfMin}}{{{sc['snf_v11_per_rollout_all_three_prefixes_s']['median'] / 60:.0f}}}",
        f"\\newcommand{{\\CostVblMin}}{{{sc['vbench_long_per_rollout_s']['median'] / 60:.0f}}}",
        f"\\newcommand{{\\CostVblGiB}}{{{sc['vbench_long_gpu_peak_mib']['median'] / 1024:.1f}}}",
        f"\\newcommand{{\\CostEchoMin}}{{{rw['i2v/echo_forcing/seed42']['median'] / 60:.0f}}}",
    ]
    write_text(os.path.join(OUT_GEN, 'settings_macros.tex'), '\n'.join(macros) + '\n')


def build_sound_calibration():
    """Seams without a known stride and real-recording reference bands (external reviews, 2026-12-07).
    Inputs: SEAM_SWEEP.json (scripts/review4_seam_stride_sweep.py) and REFERENCE_BANDS.json
    (scripts/review4_sound_reference_bands.py). Both at the 240 s horizon."""
    sw = load(os.path.join(REVIEW4_SOUND, 'SEAM_SWEEP.json'))['summary']
    rb = load(os.path.join(REVIEW4_SOUND, 'REFERENCE_BANDS.json'))
    r, g = sw['real'], sw['generated']
    rows = []
    for key, lbl in (('dev', 'Real, development'), ('confirm', 'Real, confirmation')):
        c = r[key]
        rows.append(f"{lbl} & {c['sites']} sites & {c['naive_max_over_sweep_z_ge_3']['sites']} & "
                    f"{c['corrected_p_le_0_05']['sites']} & {c['corrected_p_le_0_01']['sites']} \\\\")
    for key, lbl in (('hard', 'MMAudio, 8\\,s hard cuts'), ('xfade', 'MMAudio, 1\\,s crossfades')):
        c = g[key]
        rows.append(f"{lbl} & {c['soundtracks']} tracks & -- & {c['corrected_p_le_0_05']} & {c['corrected_p_le_0_01']} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_seam_sweep_rows.tex'), '\n'.join(rows) + '\n')
    hard8 = g['hard']['argmax_stride_counts'].get('8.0', 0)
    band = rb['bands']['240']
    loso = rb['real_leave_one_site_out']['240']
    ka = [x for x in rb['known_answer_240']]
    defects = ('muffle_drift', 'fade_out', 'hiss_collapse')
    clean = ('healthy', 'gain_step')
    gen = [x for x in rb['generated'] if x['horizon_s'] == 240]
    meas = (('drift_z', 'Sound Drift $z$', 2, lambda x, b: x > b['p95']),
            ('liveliness_kept', 'Liveliness Kept', 2, lambda x, b: x < b['p5']),
            ('abs_level_change_db', '$|$Level change$|$ (dB)', 1, lambda x, b: x > b['p95']))
    rows = []
    for k, lbl, d, outside in meas:
        b = band[k]['site_balanced']
        nd = sum(k in x['outside'] for x in ka if x['case'].split('/')[1] in defects)
        td = sum(1 for x in ka if x['case'].split('/')[1] in defects)
        nc = sum(k in x['outside'] for x in ka if x['case'].split('/')[1] in clean)
        tc = sum(1 for x in ka if x['case'].split('/')[1] in clean)
        gh = [x for x in gen if x['variant'] == 'hard' and x.get(k) is not None]
        gx = [x for x in gen if x['variant'] == 'xfade' and x.get(k) is not None]
        oh = sum(outside(x[k], b) for x in gh)
        ox = sum(outside(x[k], b) for x in gx)
        rows.append(f"{lbl} & {fmt_num(b['p5'], d)} / {fmt_num(b['p50'], d)} / {fmt_num(b['p95'], d)} & "
                    f"{loso[k]['site_median_outside_loso_band']}/{loso[k]['sites']} & {nd}/{td} & {nc}/{tc} & {oh}/{len(gh)}, {ox}/{len(gx)} \\\\")
    write_text(os.path.join(OUT_GEN, 'tab_sound_band_rows.tex'), '\n'.join(rows) + '\n')
    return dict(hard8=hard8)


def build_fig_i2v_echo(i2v_stats, memory_panel=True):
    """Figure: I2V source similarity & within-video consistency over 1/2/4 min. With memory_panel (appendix,
    i2v_time_echo.pdf) it adds the separate seed-42 Echo-Forcing port and SceneTether lines; without it
    (main text, i2v_time.pdf) it shows the three standard seed-0 rollouts only."""
    fig, axes = plt.subplots(1, 2, figsize=(ONE, 2.28), sharey=True)
    plt.subplots_adjust(left=0.14, right=0.98, top=0.83, bottom=0.14, wspace=0.14)
    xs = np.array([1, 2, 4], dtype=float)
    series = [
        ('causvid_i2v', 'CausVid (s0)', BLUE, 'o', '-', 1.6),
        ('self_forcing_i2v', 'Self-Forcing (s0)', ORANGE, 's', '-', 1.6),
        ('cfpp_f2s', 'Causal-Forcing++ (s0)', AQUA, '^', '-', 1.6),
        ('echo_forcing', 'Echo-Forcing port (s42)', PURPLE, 'P', '--', 1.4),
        ('scenetether', 'SceneTether† (s42)', INK, 'D', '--', 1.4),
    ]
    if not memory_panel:
        series = series[:3]
    panels = [
        (axes[0], 'vbi_i2v_background', '(a) Source similarity', 'VBench-I2V bg. (last min)'),
        (axes[1], 'vbl_background_consistency', '(b) Within-video', 'VBench-Long bg. (prefix)'),
    ]
    for ax, metric, t_main, t_sub in panels:
        ax.set_ylim(0.75, 1.005)
        ax.set_yticks([0.75, 0.80, 0.85, 0.90, 0.95, 1.00])
        ax.set_xticks([1, 2, 4])
        ax.set_xticklabels(['1', '2', '4 min'])
        ax.set_xlim(0.75, 4.25)
        for yv in [0.80, 0.85, 0.90, 0.95, 1.00]:
            ax.axhline(yv, color=GRID, lw=0.5, zorder=0)
        for m, lbl, col, mk, ls, lw in series:
            ys = [i2v_stats[m][h][metric][0] for h in HORIZONS]
            lo = [i2v_stats[m][h][metric][1] for h in HORIZONS]
            hi = [i2v_stats[m][h][metric][2] for h in HORIZONS]
            ax.fill_between(xs, lo, hi, color=col, alpha=0.10, lw=0, zorder=1)
            mfc = 'white' if ls == '--' else col
            ax.plot(xs, ys, color=col, ls=ls, lw=lw, marker=mk, ms=4.2,
                    mfc=mfc, mec=col, mew=1.0, label=lbl, zorder=3)
        ax.annotate(t_main, (0, 1), (0, 10), xycoords='axes fraction',
                    textcoords='offset points', weight='bold', size=7.8, color=INK)
        ax.annotate(t_sub, (0, 1), (0, 1.5), xycoords='axes fraction',
                    textcoords='offset points', size=6.4, color=MUTED)
    axes[1].legend(frameon=False, loc='lower left', fontsize=6.0, handlelength=2.0,
                   borderaxespad=0.2, labelspacing=0.28)
    if memory_panel:
        fig.savefig(os.path.join(OUT_FIG, 'i2v_time_echo.pdf'), dpi=300, metadata={'CreationDate': None})
        fig.savefig(os.path.join(OUT_FIG, 'i2v_time_echo.png'), dpi=180)
    else:
        fig.savefig(os.path.join(OUT_FIG, 'i2v_time.pdf'), dpi=300, metadata={'CreationDate': None})
    plt.close(fig)


def build_fig_matched_controls(ct_t2v, ct_i2v):
    """Figure: 36-parent (18 T2V + 18 I2V) single-cause matched controls showing drift selectivity, NBF leak, and VBench freeze reward."""
    fig, axes = plt.subplots(1, 3, figsize=(TWO, 2.55))
    plt.subplots_adjust(left=0.17, right=0.985, top=0.80, bottom=0.19, wspace=0.26)

    edits = [
        ('translate', 'Camera\ntranslation'),
        ('matfreeze', 'Material\nfreeze'),
        ('translate_matfreeze', 'Translation\n+ freeze'),
        ('lighting', 'Lighting\n(0.75×)'),
    ]
    y_pos = np.arange(len(edits))[::-1]
    off = 0.14

    panels = [
        (axes[0], 'fBD', '(a) Background Drift', 'Δ (% frame diag.); camera target', 'Δ drift'),
        (axes[1], 'BFR', '(b) Background Motion', 'secondary; Δ (px/step); falls under freeze', 'Δ background motion'),
        (axes[2], 'background_consistency', '(c) VBench-Long bg.', 'Δ consistency; rises on freeze', 'Δ VBench bg.'),
    ]
    for idx, (ax, mk, t_main, t_sub, xlabel) in enumerate(panels):
        ax.axvline(0, color=MUTED, ls=':', lw=0.8, zorder=1)
        for yv in y_pos:
            ax.axhline(yv, color=GRID, lw=0.45, zorder=0)
        for i, (ek, _) in enumerate(edits):
            for trk_idx, (cdict, col, marker, lbl, dy) in enumerate([
                (ct_t2v, BLUE, 'o', 'T2V (n=18)', +off),
                (ct_i2v, ORANGE, 's', 'I2V (n=18)', -off),
            ]):
                c = cdict[f'{ek}/{mk}']
                med = c['median']
                lo, hi = c['ci95']
                y = y_pos[i] + dy
                ax.plot([lo, hi], [y, y], color=col, lw=1.4, zorder=2)
                ax.plot(med, y, marker=marker, color=col, ms=4.5, mec='white', mew=0.6,
                        label=lbl if (i == 0 and idx == 0) else None, zorder=3)
        ax.set_yticks(y_pos)
        if idx == 0:
            ax.set_yticklabels([e[1] for e in edits], fontsize=7.0, color=INK)
        else:
            ax.set_yticklabels([])
        ax.set_ylim(-0.6, len(edits) - 0.4)
        ax.set_xlabel(xlabel, fontsize=7.0)
        ax.annotate(t_main, (0, 1), (0, 11), xycoords='axes fraction',
                    textcoords='offset points', weight='bold', size=7.6, color=INK)
        ax.annotate(t_sub, (0, 1), (0, 2), xycoords='axes fraction',
                    textcoords='offset points', size=6.5, color=MUTED)
        # Highlight key failure findings cleanly in whitespace
        if mk == 'BFR':
            ax.annotate('18/18 drop\n(both tracks)', xy=(-0.117, y_pos[1] - off),
                        xytext=(-0.21, y_pos[0] - 0.28), fontsize=6.0, color=ORANGE, weight='bold',
                        arrowprops=dict(arrowstyle='->', color=ORANGE, lw=0.7))
        elif mk == 'background_consistency':
            ax.set_xlim(-0.0012, 0.0034)
            ax.annotate('17/18 T2V, 18/18 I2V\nscore the frozen\nclip higher', xy=(0.0018, y_pos[1] - off),
                        xytext=(0.0009, y_pos[3] - 0.25), fontsize=5.8, color=ORANGE, weight='bold',
                        arrowprops=dict(arrowstyle='->', color=ORANGE, lw=0.7, connectionstyle='arc3,rad=0.18'))

    axes[0].legend(frameon=False, loc='lower right', fontsize=6.5, handlelength=1.2)
    fig.savefig(os.path.join(OUT_FIG, 'matched_controls.pdf'), dpi=300, metadata={'CreationDate': None})
    fig.savefig(os.path.join(OUT_FIG, 'matched_controls.png'), dpi=180)
    plt.close(fig)


def main():
    global OUT_GEN, MATCHED, OUT_FIG, plt, np
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--matched', default=MATCHED, help='output directory of reproduce/build_matched.py')
    ap.add_argument('--out', default=OUT_GEN, help='where the .tex tables and macros are written')
    ap.add_argument('--figures', default=None, help='also draw the score-only figures into this directory')
    args = ap.parse_args()
    OUT_GEN, MATCHED = os.path.abspath(args.out), os.path.abspath(args.matched)
    os.makedirs(OUT_GEN, exist_ok=True)
    if args.figures:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as _plt
        import numpy as _np
        plt, np = _plt, _np
        plt.rcParams.update(RC)
        OUT_FIG = os.path.abspath(args.figures)
        os.makedirs(OUT_FIG, exist_ok=True)
    build_tables_and_macros()


if __name__ == '__main__':
    main()
