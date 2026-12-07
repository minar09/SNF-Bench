#!/usr/bin/env python3
"""Real-recording reference band for the sound measures, per site and pooled (2026-12-06).

Reads score JSONs written by snfbench/sound/score_field_audio.py (one file = one recording = one site; the
240 s segments of a recording are within-site replicates). For each horizon (60, 120, 240 s) it reports
the distribution of: sound-drift z, seam z at the 5 s and 8 s strides, replay (repeated fraction and
whether any stretch is flagged), level change in dB, dropout fraction and liveliness kept.

Units: sites, not segments. "per_site" gives each site's median, 90th percentile, max (and min for
liveliness kept, whose failure direction is low) over its segments. "pooled_sites" summarises the
per-site statistics across sites (e.g. median / p90 / max of the per-site maxima), so a site with
8 segments counts once. "pooled_segments" is the segment-level distribution, given for reference only.
Percentiles use numpy's linear interpolation; with few sites the p90 is an interpolation, not an order
statistic.

Output: work/audio/field/BAND_<set>_n<sites>.json, never overwritten.

    python snfbench/sound/summarize_field_audio_band.py --set dev work/audio/field/scores/{a,b}.json
"""
import argparse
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
OUT_DIR = ROOT / 'work/audio/field'
HORIZONS = (60, 120, 240)
STRIDES = (5.0, 8.0)
SEAM_FLAG_Z = 3.0
LEVEL_FLAG_DB = 3.0
DRIFT_P = 0.05


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def stats(values, with_min=False):
    v = np.array([x for x in values if x is not None], float)
    if not len(v):
        return dict(n=0)
    out = dict(n=int(len(v)), median=float(np.median(v)), p90=float(np.percentile(v, 90)), max=float(v.max()))
    if with_min:
        out['min'] = float(v.min())
    return out


def seam(h, stride):
    for s in h.get('seams', []):
        if s.get('stride_s') == stride and s.get('status') == 'scored':
            return s['seam_z']
    return None


def measures(h):
    """Flat per-segment values at one horizon (None where not scored)."""
    rep = h.get('repetition', {})
    rep_scored = rep.get('status') == 'scored' and rep.get('repeated_fraction') is not None
    return {
        'drift_z': h.get('drift_z'),
        'drift_p': h.get('p'),
        'seam_z_5s': seam(h, 5.0),
        'seam_z_8s': seam(h, 8.0),
        'replay_repeated_fraction': rep.get('repeated_fraction') if rep_scored else None,
        'replay_max_best_match': rep.get('max_best_match') if rep_scored else None,
        'replay_flag': (rep['repeated_fraction'] > 0) if rep_scored else None,
        'level_change_db': h.get('level_change_db'),
        'abs_level_change_db': abs(h['level_change_db']) if h.get('level_change_db') is not None else None,
        'dropout_fraction': h.get('dropout_fraction'),
        'liveliness_kept': h.get('liveliness_kept'),
    }


CONT = ('drift_z', 'seam_z_5s', 'seam_z_8s', 'replay_repeated_fraction', 'replay_max_best_match',
        'level_change_db', 'abs_level_change_db', 'dropout_fraction', 'liveliness_kept')


def counts(rows):
    def c(pred, key):
        vals = [r for r in rows if r[key] is not None]
        return dict(k=sum(1 for r in vals if pred(r)), n=len(vals))
    return {
        'drift_p_le_0.05': c(lambda r: r['drift_p'] <= DRIFT_P, 'drift_p'),
        f'seam_z_5s_ge_{SEAM_FLAG_Z:g}': c(lambda r: r['seam_z_5s'] >= SEAM_FLAG_Z, 'seam_z_5s'),
        f'seam_z_8s_ge_{SEAM_FLAG_Z:g}': c(lambda r: r['seam_z_8s'] >= SEAM_FLAG_Z, 'seam_z_8s'),
        'replay_flagged': c(lambda r: r['replay_flag'], 'replay_flag'),
        f'abs_level_change_gt_{LEVEL_FLAG_DB:g}db': c(lambda r: r['abs_level_change_db'] > LEVEL_FLAG_DB,
                                                      'abs_level_change_db'),
        'any_dropout': c(lambda r: r['dropout_fraction'] > 0, 'dropout_fraction'),
    }


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--set', required=True, help='set label used in the output name, e.g. dev or confirm')
    a.add_argument('files', nargs='+', type=Path, help='score JSONs from score_field_audio.py, one per site')
    args = a.parse_args()

    sites, inputs = {}, {}
    for f in args.files:
        d = json.loads(f.read_text())
        site = f.stem
        if site in sites:
            sys.exit(f'duplicate site {site}')
        inputs[str(f.resolve().relative_to(ROOT) if f.resolve().is_relative_to(ROOT) else f)] = sha(f)
        per_h = {}
        for H in HORIZONS:
            rows = []
            for seg in d['segments']:
                for h in seg['report']['horizons']:
                    if h['horizon_s'] == H and h.get('status') == 'scored':
                        rows.append(dict(start_s=seg['start_s'], **measures(h)))
            per_h[H] = rows
        sites[site] = dict(source=d['file'], source_sha256=d['sha256'], duration_s=d['duration_s'],
                           segments=len(d['segments']), rows=per_h)
    if not sites:
        sys.exit('no sites')

    out = OUT_DIR / f'BAND_{args.set}_n{len(sites)}.json'
    if out.exists():
        sys.exit(f'{out} exists; not overwriting')

    result = dict(set=args.set, n_sites=len(sites), units='sites (recordings); segments are within-site replicates',
                  flags=dict(seam_z_ge=SEAM_FLAG_Z, abs_level_change_gt_db=LEVEL_FLAG_DB, drift_p_le=DRIFT_P,
                             replay='repeated_fraction > 0 (any 3 s stretch matched above the scorer threshold)'),
                  percentile='numpy linear interpolation', horizons={})
    for H in HORIZONS:
        per_site = {}
        for s, info in sites.items():
            rows = info['rows'][H]
            per_site[s] = dict(segments=len(rows),
                               **{k: stats([r[k] for r in rows], with_min=(k == 'liveliness_kept')) for k in CONT},
                               counts=counts(rows))
        scored = [s for s in per_site if per_site[s]['segments']]
        pooled_sites = {}
        for k in CONT:
            entry = {}
            for stat in ('median', 'max') + (('min',) if k == 'liveliness_kept' else ()):
                entry[f'site_{stat}'] = stats([per_site[s][k].get(stat) for s in scored], with_min=True)
            pooled_sites[k] = entry
        all_rows = [r for s in sites for r in sites[s]['rows'][H]]
        result['horizons'][str(H)] = dict(
            n_sites_scored=len(scored),
            n_segments=len(all_rows),
            sites_with_any_flag={name: sum(1 for s in scored if per_site[s]['counts'][name]['k'] > 0)
                                 for name in counts(all_rows)} if all_rows else {},
            pooled_sites=pooled_sites,
            pooled_segments=dict(**{k: stats([r[k] for r in all_rows], with_min=(k == 'liveliness_kept'))
                                    for k in CONT}, counts=counts(all_rows)),
            per_site=per_site)
    result['sites'] = {s: {k: v for k, v in info.items() if k != 'rows'} for s, info in sites.items()}
    result['inputs_sha256'] = inputs
    result['script'] = str(Path(__file__).resolve().relative_to(RELEASE))
    result['script_sha256'] = sha(__file__)
    out.write_text(json.dumps(result, indent=1, allow_nan=False) + '\n')
    print(out)
    for H in HORIZONS:
        h = result['horizons'][str(H)]
        print(f'{H:>4} s  sites {h["n_sites_scored"]}  segs {h["n_segments"]}')
        for s, ps in h['per_site'].items():
            if not ps['segments']:
                continue
            g = lambda k, st='max': ps[k].get(st, float('nan'))
            print(f'   {s[:34]:34s} n={ps["segments"]} drift z med {g("drift_z","median"):5.2f} max {g("drift_z"):5.2f}'
                  f' | seam5 max {g("seam_z_5s"):5.2f} seam8 max {g("seam_z_8s"):5.2f}'
                  f' | replay {ps["counts"]["replay_flagged"]["k"]} | |dL| max {g("abs_level_change_db"):4.1f}'
                  f' | kept {g("liveliness_kept","min"):.2f}-{g("liveliness_kept"):.2f}')


if __name__ == '__main__':
    main()
