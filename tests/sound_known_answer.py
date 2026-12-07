#!/usr/bin/env python3
"""Known-answer test of the five sound measures on synthetic textures (CPU).

Re-synthesizes four-minute textures with snfbench/sound/audio_known_answer_suite.py (seeded, deterministic),
scores them with snfbench/sound/audio_texture_metrics.py, and checks two things:

  * reproduction: every value equals the stored report scores/sound/known_answer_synthetic.json (the source
    of the manuscript's synthetic sound tables) to a relative 1e-6;
  * direction: healthy textures stay quiet; muffling and hiss drift; loops are flagged as replay; clicks every
    5 s give a seam at the 5 s stride.

Default: 8 cases (about 30 s). --full: all 44 cases and the coupling checks (about 3 minutes); it also
rebuilds audio_replay_rows.tex and audio_summary_rows.tex from the fresh report and compares them
byte-for-byte with reproduce/expected/.

    python tests/sound_known_answer.py [--full]
"""
import sys
sys.dont_write_bytecode = True   # keep the release folder free of __pycache__
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REL / 'snfbench' / 'sound'))
import audio_known_answer_suite as K  # noqa: E402

DEFAULT_CASES = ('water/healthy', 'water/muffle_drift', 'water/hiss_collapse', 'water/exact_loop_4s',
                 'water/crossfade_loop_8s', 'water/clicks_every_5s', 'fire/healthy', 'fire/fade_out')


def close(a, b):
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)


def compare(got, ref):
    bad = []
    for hg, hr in zip(got['horizons'], ref['horizons']):
        pairs = [('drift_z', hg['drift_z'], hr['drift_z']), ('liveliness_kept', hg['liveliness_kept'], hr['liveliness_kept']),
                 ('level_change_db', hg['level_change_db'], hr['level_change_db']),
                 ('repeated_fraction', hg['repetition']['repeated_fraction'], hr['repetition']['repeated_fraction'])]
        pairs += [(f'seam_z@{s["stride_s"]}', s['seam_z'], t['seam_z']) for s, t in zip(hg['seams'], hr['seams'])]
        bad += [f'{hg["horizon_s"]}s {k}: {a} vs {b}' for k, a, b in pairs if not close(a, b)]
    return bad


def at240(rep):
    return next(h for h in rep['horizons'] if h['horizon_s'] == 240)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--full', action='store_true')
    args = ap.parse_args()
    ref = json.loads((REL / 'scores/sound/known_answer_synthetic.json').read_text())
    cases = [f'{t}/{c}' for t in K.TEXTURES for c in K.CORRUPTIONS] if args.full else list(DEFAULT_CASES)
    got, failures = {}, []
    for case in cases:
        texture, corruption = case.split('/')
        got[case] = K.run_case(texture, corruption)
        diff = compare(got[case], ref['cases'][case])
        h = at240(got[case])
        print(f'  {"ok  " if not diff else "FAIL"}  {case:28s} drift z {h["drift_z"]:6.1f}  replay '
              f'{h["repetition"]["repeated_fraction"]:.2f}  seam z(5 s) {h["seams"][0]["seam_z"]:5.1f}', flush=True)
        failures += [f'{case}: {d}' for d in diff]

    def h(case):
        return at240(got[case])
    directions = [
        ('healthy water is quiet (drift z < 3, no replay, seam z < 3)',
         h('water/healthy')['drift_z'] < 3 and h('water/healthy')['repetition']['repeated_fraction'] == 0
         and h('water/healthy')['seams'][0]['seam_z'] < 3),
        ('muffling drifts (z > 5)', h('water/muffle_drift')['drift_z'] > 5),
        ('collapse to hiss drifts (z > 5) and loses liveliness (< 0.1)',
         h('water/hiss_collapse')['drift_z'] > 5 and h('water/hiss_collapse')['liveliness_kept'] < 0.1),
        ('exact and crossfaded loops are replay (> 0.9)',
         h('water/exact_loop_4s')['repetition']['repeated_fraction'] > 0.9
         and h('water/crossfade_loop_8s')['repetition']['repeated_fraction'] > 0.9),
        ('clicks every 5 s give a seam (z > 5)', h('water/clicks_every_5s')['seams'][0]['seam_z'] > 5),
        ('fade to silence drifts (z > 5)', h('fire/fade_out')['drift_z'] > 5),
    ]
    for msg, ok in directions:
        print(f'  {"ok  " if ok else "FAIL"}  {msg}')
        if not ok:
            failures.append(msg)

    if args.full:
        coupling = K.coupling_cases()
        for k, v in coupling.items():
            r = ref['coupling'][k]
            if not (v.get('status') == r.get('status') and close(v.get('percentile'), r.get('percentile'))):
                failures.append(f'coupling {k}: {v.get("percentile")} vs {r.get("percentile")}')
        print(f'  coupling: matched surf percentile {coupling["surf_matched_motion"]["percentile"]:.2f} '
              f'over {coupling["surf_matched_motion"]["shifts"]} shifts; other rollout '
              f'{coupling["surf_other_rollout_motion"]["percentile"]:.2f}')
        tmp = Path(tempfile.mkdtemp(prefix='snfbench_sound_'))
        try:
            (tmp / 'report.json').write_text(json.dumps({'cases': got, 'coupling': coupling}, default=float))
            subprocess.run([sys.executable, str(REL / 'reproduce/build_audio_rows.py'), '--report', str(tmp / 'report.json'),
                            '--out', str(tmp)], check=True)
            for name in ('audio_replay_rows.tex', 'audio_summary_rows.tex'):
                same = (tmp / name).read_bytes() == (REL / 'reproduce/expected' / name).read_bytes()
                print(f'  {"ok  " if same else "FAIL"}  {name} rebuilt from fresh synthesis is identical to the manuscript')
                if not same:
                    failures.append(name)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    print(f'sound known answer: {len(cases)} cases, {"all match" if not failures else f"{len(failures)} problems"}')
    for f in failures[:20]:
        print('   ', f)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
