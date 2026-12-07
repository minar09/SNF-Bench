#!/usr/bin/env python3
"""Release gate: refuse to ship media, study material, secrets or machine-specific paths.

Run from the release root (no arguments). Exit status 0 only if every check passes:

1. no file with a media, model-weight or archive extension (video, audio, images, arrays, checkpoints, PDFs);
2. no file larger than 20 MB;
3. no forbidden directory (caches, study folders, response exports, internal review folders);
4. every file is UTF-8 text and contains none of the forbidden patterns: absolute machine paths, host and
   user names, e-mail addresses, the study site, tokens and private keys, internal folder and repository names;
5. SHA256SUMS lists exactly the files present (except itself and .git/) and every hash matches.

Patterns are assembled from fragments so that this file passes its own scan. Two citation keys of the
manuscript's bibliography (e.g. `\\cite{<family name>2025steady}`) are allowed; they appear in the expected
LaTeX outputs that reproduce/check.py compares against. The public repository handle is allowed only inside
the repository URL and the v1 project-page URL.
"""
import hashlib
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 20 * 1024 * 1024

FORBIDDEN_EXT = {
    '.mp4', '.webm', '.mkv', '.mov', '.avi', '.m4v', '.gif',                       # video
    '.wav', '.flac', '.ogg', '.oga', '.mp3', '.m4a', '.aac', '.opus',             # audio
    '.png', '.jpg', '.jpeg', '.webp', '.avif', '.bmp', '.tif', '.tiff', '.heic',  # images and frames
    '.npy', '.npz', '.pt', '.pth', '.ckpt', '.safetensors', '.bin', '.onnx', '.pkl', '.pickle', '.h5',
    '.pdf', '.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz', '.7z', '.pyc', '.so',
    '.pem', '.key', '.p12',
}
FORBIDDEN_DIRS = {'__pycache__', '.ipynb_checkpoints', 'orches' + 'tra', 'human' + '_study', 'responses', 'exports',
                  'private', 'out'}
FORBIDDEN_DIR_PREFIX = ('human' + '_eval_web', 'public' + '_study', 'study' + '_rebuild')

_h, _d, _t = '/ho' + 'me/', '/da' + 'ta1', '/tm' + 'p/'
_user = 'min' + 'ar'
PATTERNS = [
    ('absolute home path', re.escape(_h)),
    ('data volume path', re.escape(_d)),
    ('temporary path', re.escape(_t)),
    ('user name', _user + r'(?!20(?:25steady|26snfbench)\b|09/SNF-Bench\b|09\.github\.io/snfbench/)'),  # case-sensitive;
    # two citation keys and the public repository handle in its two public URLs are allowed
    ('host name', r'(?i)\bsg' + r'17\b'),
    ('lab host', r'(?i)cvip' + 'lab'),
    ('e-mail address', r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}'),
    ('institution mail domain', r'(?i)sogang\.ac' + r'\.kr'),
    ('study site', r'(?i)chatgpt' + r'\.site'),
    ('study export token', r'(?i)export' + '_token'),
    ('study config', r'(?i)snf-' + 'study'),
    ('private key', r'-----BEGIN [A-Z ]*PRIV' + 'ATE KEY-----'),
    ('secret token', r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b'),
    ('study rebuild folder', r'study' + '_rebuild'),
    ('staging folder', r'\.metric' + '_staging'),
    ('study design file', 'STUDY' + '_DESIGN'),
    ('human-eval folder', r'human' + r'_eval_web|public' + r'_study_|human' + r'_study\b'),
    ('study role maps', r'(?i)role' + r'_maps?\b'),
    ('internal repository', r'(?i)region[-_]' + 'forcing|static[-_]' + 'forcing|ar[-_]image[-_]' + 'animation|\\bregfor:'),
    ('internal harness name', r'\bA' + r'IA\b'),
    ('internal review folder', r'(?i)\borches' + r'tra\b'),
]
RX = [(name, re.compile(p)) for name, p in PATTERNS]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def files():
    for p in sorted(ROOT.rglob('*')):
        rel = p.relative_to(ROOT)
        if rel.parts[0] == '.git':
            continue
        if rel.parts[0] == 'v1' and (ROOT / 'v1').is_dir():
            continue   # the earlier SNF-Bench release, published separately and kept unchanged (tag v1)
        yield p, rel


def main():
    problems = []
    n = 0
    for p, rel in files():
        if p.is_symlink():
            problems.append(f'{rel}: symbolic link')
            continue
        if p.is_dir():
            if p.name in FORBIDDEN_DIRS or p.name.startswith(FORBIDDEN_DIR_PREFIX):
                problems.append(f'{rel}/: forbidden directory')
            continue
        n += 1
        if p.suffix.lower() in FORBIDDEN_EXT:
            problems.append(f'{rel}: forbidden file type {p.suffix}')
            continue
        if p.stat().st_size > MAX_BYTES:
            problems.append(f'{rel}: larger than 20 MB')
            continue
        data = p.read_bytes()
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError:
            problems.append(f'{rel}: not UTF-8 text (binary files are not shipped)')
            continue
        for name, rx in RX:
            for m in rx.finditer(text):
                line = text.count('\n', 0, m.start()) + 1
                problems.append(f'{rel}:{line}: {name}: {m.group(0)[:60]!r}')
                break

    sums = ROOT / 'SHA256SUMS'
    if not sums.exists():
        problems.append('SHA256SUMS missing')
    else:
        listed = {}
        for line in sums.read_text(encoding='utf-8').splitlines():
            digest, _, name = line.partition('  ')
            listed[name] = digest
        present = {rel.as_posix() for p, rel in files() if p.is_file() and rel.as_posix() != 'SHA256SUMS'}
        for name in sorted(present - set(listed)):
            problems.append(f'{name}: not listed in SHA256SUMS')
        for name in sorted(set(listed) - present):
            problems.append(f'{name}: listed in SHA256SUMS but missing')
        for name in sorted(present & set(listed)):
            if sha256(ROOT / name) != listed[name]:
                problems.append(f'{name}: SHA-256 differs from SHA256SUMS')

    if problems:
        print(f'release gate FAILED ({len(problems)} problems in {n} files):')
        for x in problems[:200]:
            print('  ' + x)
        return 1
    print(f'release gate passed: {n} files, no media, no file over 20 MB, no forbidden pattern, SHA256SUMS verified')
    return 0


if __name__ == '__main__':
    sys.exit(main())
