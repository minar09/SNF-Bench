#!/usr/bin/env python3
"""CPU smoke test of the release: picture and sound known answers on synthetic inputs, plus the table check.

    python tests/smoke_test.py          # about 1-2 minutes
    python tests/smoke_test.py --full   # every synthetic sound case as well (about 4-5 minutes)

Synthetic clips and sounds are generated in a temporary folder and deleted; nothing is written into the
release. No GPU is used (CUDA_VISIBLE_DEVICES is cleared for every step).
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

REL = Path(__file__).resolve().parents[1]


def step(name, *args):
    env = dict(os.environ, CUDA_VISIBLE_DEVICES='', PYTHONDONTWRITEBYTECODE='1')
    t0 = time.time()
    print(f'== {name}', flush=True)
    rc = subprocess.run([sys.executable, *args], cwd=REL, env=env).returncode
    print(f'== {name}: {"passed" if rc == 0 else "FAILED"} ({time.time() - t0:.0f} s)\n', flush=True)
    return rc == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--full', action='store_true')
    args = ap.parse_args()
    ok = [step('picture known answer', 'tests/picture_known_answer.py'),
          step('sound known answer', 'tests/sound_known_answer.py', *(['--full'] if args.full else [])),
          step('tables and macros', 'reproduce/check.py')]
    print('smoke test PASSED' if all(ok) else 'smoke test FAILED')
    return 0 if all(ok) else 1


if __name__ == '__main__':
    sys.exit(main())
