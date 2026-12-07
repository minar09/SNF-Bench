#!/usr/bin/env python3
"""Rebuild every generated table and macro of the manuscript from scores/ and compare with reproduce/expected/.

Steps (CPU, standard library only, about half a minute):
  1. reproduce/build_matched.py     -> matched tables, matched_macros.tex, records CSV, summary JSON
  2. reproduce/build_access.py      -> the manuscript's generated/*.tex (tables and access_macros.tex)
  3. reproduce/build_audio_rows.py  -> the two synthetic sound known-answer row files

Checks
  * every file in reproduce/expected/ is rebuilt and is byte-for-byte identical;
  * the rebuilt journal_matched_records.csv is byte-for-byte identical to scores/matched/;
  * the rebuilt journal_matched_summary.json equals scores/matched/journal_matched_summary.json, numbers
    compared to a relative 1e-9 (Python 3.12 changed float sum() rounding in the last digit; every
    printed table is unaffected).

    python reproduce/check.py [--keep DIR]

Exit status 0 only if everything matches.
"""
import sys
sys.dont_write_bytecode = True   # keep the release folder free of __pycache__
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / 'reproduce' / 'expected'


def run(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)


def same_json(a, b, path='$'):
    """List of differences between two JSON values; floats compared to a relative 1e-9."""
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return [f'{path}: keys differ']
        return [d for k in a for d in same_json(a[k], b[k], f'{path}.{k}')]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f'{path}: length {len(a)} vs {len(b)}']
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in same_json(x, y, f'{path}[{i}]')]
    if isinstance(a, float) or isinstance(b, float):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            if math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12):
                return []
        return [f'{path}: {a!r} vs {b!r}']
    return [] if a == b else [f'{path}: {a!r} vs {b!r}']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--keep', help='write the rebuilt files here instead of a temporary directory')
    args = ap.parse_args()
    work = Path(args.keep).resolve() if args.keep else Path(tempfile.mkdtemp(prefix='snfbench_check_'))
    matched, generated = work / 'matched', work / 'generated'
    try:
        run('reproduce/build_matched.py', '--out', matched)
        run('reproduce/build_access.py', '--matched', matched, '--out', generated)
        run('reproduce/build_audio_rows.py', '--out', generated)

        rows, bad = [], 0
        for exp in sorted(EXPECTED.glob('*.tex')):
            got = generated / exp.name
            ok = got.exists() and got.read_bytes() == exp.read_bytes()
            bad += not ok
            rows.append((exp.name, 'identical' if ok else ('MISSING' if not got.exists() else 'DIFFERS')))
        extra = sorted(p.name for p in generated.glob('*.tex') if not (EXPECTED / p.name).exists())
        for name in extra:
            rows.append((name, 'not in expected/ (ignored)'))

        csv_ok = (matched / 'journal_matched_records.csv').read_bytes() == \
            (ROOT / 'scores/matched/journal_matched_records.csv').read_bytes()
        bad += not csv_ok
        rows.append(('journal_matched_records.csv', 'identical' if csv_ok else 'DIFFERS'))
        diffs = same_json(json.loads((matched / 'journal_matched_summary.json').read_text()),
                          json.loads((ROOT / 'scores/matched/journal_matched_summary.json').read_text()))
        bad += bool(diffs)
        rows.append(('journal_matched_summary.json', 'equal (rel. 1e-9)' if not diffs else f'DIFFERS ({len(diffs)})'))

        width = max(len(r[0]) for r in rows)
        for name, status in rows:
            print(f'{name:<{width}}  {status}')
        for d in diffs[:10]:
            print('   ', d)
        n_exp = len(list(EXPECTED.glob('*.tex')))
        print(f'\n{n_exp - sum(1 for r in rows[:n_exp] if r[1] != "identical")}/{n_exp} manuscript files identical; '
              f'records CSV {"identical" if csv_ok else "differs"}; summary {"equal" if not diffs else "differs"}')
        print('PASS' if not bad else 'FAIL')
        return 0 if not bad else 1
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
