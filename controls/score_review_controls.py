#!/usr/bin/env python3
"""Score the matched controls of one parent (all five modes) with SNF v1.1 and official VBench.

SNF: the frozen v1.1 automatic path (snfbench/picture/snf_metrics_v11.process_video, regions from each clip's own
first 12%, which lies before the edit at 30 s). VBench: the official entrypoints through the helpers of
snfbench/vbench/score_matched_vbench.py, one fresh stage dir per clip: suite `long` (all six dimensions) for both
tracks, and suite `i2v` (i2v_subject, i2v_background) against the conditioning image for I2V parents.

    python controls/score_review_controls.py --track t2v --model causvid --scene cf01 --gpu 3
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

RELEASE = Path(__file__).resolve().parents[1]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
CTRL = ROOT / 'work/controls'
STAGE = ROOT / 'work/seed17'
MODES = ('passthrough', 'translate', 'matfreeze', 'translate_matfreeze', 'lighting')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--track', required=True, choices=('t2v', 'i2v'))
    a.add_argument('--model', required=True)
    a.add_argument('--scene', required=True)
    a.add_argument('--gpu', required=True, type=int, choices=(2, 3))
    args = a.parse_args()
    _P.use_code_dirs()
    import score_matched_vbench as VB
    out = CTRL / 'control_scores' / args.track / f'{args.model}__{args.scene}.json'
    if out.exists():
        raise SystemExit(f'{out} exists')
    # A failed run leaves <stem>.partial.json (never the done file): a rerun keeps its finished pieces (SNF
    # rows, complete VBench suites) for clips whose sha256 is unchanged, and redoes only the rest.
    partial = out.with_suffix('.partial.json')
    prev = json.loads(partial.read_text())['modes'] if partial.exists() else {}
    work = CTRL / 'control_vbench' / args.track / f'{args.model}__{args.scene}-{time.strftime("%Y%m%d-%H%M%S")}'
    vb_rev, weights, probs = VB.vbench_checks()
    if probs:
        raise SystemExit('refused: ' + '; '.join(probs))
    image = None
    if args.track == 'i2v':
        rec = json.loads((STAGE / 'raw_matched_2026_11_10/i2v' / args.model / args.scene / 'vbench_i2v/SCORE.json').read_text())
        image = rec['conditioning_image']
        if sha(image['abspath']) != image['sha256']:
            raise SystemExit('conditioning image sha256 differs')

    os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    import torch
    import _paths
    _paths.bootstrap_metric_imports()
    import snf_task_metrics as S
    import snf_metrics_v11 as V11
    raft = S.load_raft('cuda')

    t_start = time.time()
    rows = {}
    for mode in MODES:
        side = CTRL / 'matched_controls' / args.track / mode / f'{args.model}__{args.scene}.json'
        clip = json.loads(side.read_text())
        path = ROOT / clip['output']
        if sha(path) != clip['output_sha256']:
            raise SystemExit(f'{path}: sha256 differs from its sidecar')
        old = prev.get(mode) if prev.get(mode, {}).get('clip_sha256') == clip['output_sha256'] else None
        if old and old.get('snf'):
            snf = old['snf']
        else:
            with torch.no_grad():
                snf = V11.process_video(raft, str(path), 'cuda')
            torch.cuda.empty_cache()
        row = dict(clip=clip['output'], clip_sha256=clip['output_sha256'], snf=snf, vbench={})
        suites = ('long', 'i2v') if args.track == 'i2v' else ('long',)
        for suite in suites:
            if old and old.get('vbench', {}).get(suite, {}).get('status') == 'complete':
                row['vbench'][suite] = dict(old['vbench'][suite], reused_from_partial=True)
                continue
            udir = work / mode / suite
            udir.parent.mkdir(parents=True, exist_ok=True)
            vp, imgf, staged = VB.stage_unit(udir, suite, args.scene, dict(path=str(path)), image)
            cmd = VB.build_cmd(suite, vp, imgf, udir / 'out')
            u = VB.run_unit(f'{mode}_{suite}', cmd, args.gpu, udir / 'logs')
            rj = VB.results_json(udir / 'out')
            if u['rc'] != 0 or rj is None:
                row['vbench'][suite] = dict(status='failed', unit=u,
                                            reason=VB.failure_reason(ROOT / u['log'], u['rc']) if u['rc'] else 'no results')
                continue
            res = json.loads(rj.read_text())
            if suite == 'long':
                vals, det, clips, nt = VB.flatten_long(res, staged[:-4], clip['frames'])
            else:
                vals, det, nt = VB.flatten_i2v(res, staged[:-4])
            row['vbench'][suite] = dict(status='complete', values=vals, notes=nt, unit=dict(
                wall_s=u['wall_s'], gpu_peak_mib_child=u['gpu_peak_mib_child'], log=u['log']))
        rows[mode] = row
        partial.parent.mkdir(parents=True, exist_ok=True)   # progress so far, kept if a later mode crashes
        merged = {**prev, **rows}
        partial.with_suffix('.tmp').write_text(json.dumps(dict(status='partial', modes=merged), indent=1,
                                                           allow_nan=False, default=str) + '\n')
        partial.with_suffix('.tmp').replace(partial)
        print(f'{args.track} {args.model} {args.scene} {mode}: fBD={snf and snf["fBD"]} '
              f'MCFF_late={snf and snf["MCFF_late"]} vbench={ {k: v.get("status") for k, v in row["vbench"].items()} }',
              flush=True)
    ok = all(r['snf'] and all(v['status'] == 'complete' for v in r['vbench'].values()) for r in rows.values())
    result = dict(status='complete' if ok else 'failed', track=args.track, model=args.model, scene=args.scene,
                  role='matched controls; development data', modes=rows,
                  vbench_revision=vb_rev, scorer=str(Path(__file__).resolve().relative_to(RELEASE)), scorer_sha256=sha(__file__),
                  v11_sha256=sha(RELEASE / 'snfbench/picture/snf_metrics_v11.py'), wall_s=round(time.time() - t_start), gpu=args.gpu)
    out.parent.mkdir(parents=True, exist_ok=True)
    dest = out if ok else partial
    tmp = dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, indent=1, allow_nan=False, default=str) + '\n')
    tmp.replace(dest)
    if not ok:
        reasons = [v.get('reason', '') for r in rows.values() for v in r['vbench'].values() if v['status'] != 'complete']
        if any('OOM' in r for r in reasons):
            print('CUDA out of memory in a VBench unit (shared GPU); partial result kept for the retry', flush=True)
        raise SystemExit(f'incomplete: {reasons}; partial result in {partial}')
    if partial.exists():   # kept as a record of the failed attempt, under a name a rerun does not read
        partial.replace(partial.with_name(f'{out.stem}.partial.superseded-{time.strftime("%Y%m%d-%H%M%S")}.json'))


if __name__ == '__main__':
    main()
