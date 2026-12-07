#!/usr/bin/env python3
"""Download the public sources of SNF-Bench++ from their original hosts and verify their SHA-256.

Nothing here is redistributed by this release: each file comes from its own host under its own licence
(listed in specs/*.json and DATA_LICENSE.md). What can be fetched:

  i2v     the 12 conditioning images of the scored I2V panel (8 VBench++ Pexels images via the VBench-I2V
          dataset, 4 Physics-IQ frames, CC BY 4.0), from specs/i2v_public_sources.json; --crop also writes
          the 832x480 conditioning crop and reports whether it matches the recorded crop hash
  field   the 4 Wikimedia Commons recordings of the sound development set (CC0, CC BY 3.0, CC0, public
          domain), from specs/field_sources.json
  confirm the 18 Wikimedia Commons recordings of the sound confirmation set (public domain, CC BY, CC BY-SA;
          about 1.9 GB, one WAV alone 1.3 GB), from specs/field_confirm_sources.json; not fetched by default.
          Share-alike (CC BY-SA) files keep that licence and its attribution terms wherever you use them

The 48-scene I2V specification (specs/i2v_scenes_v2.json) is text only: 46 of its images have no verified
redistribution licence and are not fetchable; the two Commons images can be fetched with `--commons-specs`.

    python specs/fetch_sources.py --what i2v field --dest sources/ [--crop]
    python specs/fetch_sources.py --what confirm --dest sources/

A file whose hash differs is kept as <name>.mismatch and reported; the exit status is non-zero.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
UA = 'snf-bench-pp-fetch/1.0 (research benchmark; source verification)'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def fetch(url, dst):
    parts = urllib.parse.urlsplit(url)
    url = urllib.parse.urlunsplit(parts._replace(path=urllib.parse.quote(parts.path, safe='/:%')))
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    tmp = dst.with_suffix(dst.suffix + '.part')
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, 'wb') as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    tmp.replace(dst)


def get(url, dst, expect):
    if dst.exists() and sha256(dst) == expect:
        return 'present'
    fetch(url, dst)
    got = sha256(dst)
    if got != expect:
        dst.replace(dst.with_name(dst.name + '.mismatch'))
        return f'MISMATCH (got {got[:12]}, expected {expect[:12]})'
    return 'ok'


def crop(src, dst, s):
    """Recorded crop: widest 16:9 window at the recorded offset, resized to 832x480, JPEG quality 95."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(src.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    cw, ch = s['crop_wh']
    f = s['crop_offset']
    x, y = int(round((w - cw) * f)), int(round((h - ch) * f))
    interp = cv2.INTER_AREA if cw >= 832 else cv2.INTER_CUBIC
    cv2.imwrite(str(dst), cv2.resize(img[y:y + ch, x:x + cw], (832, 480), interpolation=interp),
                [cv2.IMWRITE_JPEG_QUALITY, 95])
    return sha256(dst) == s['image_sha256']


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--what', nargs='+', choices=('i2v', 'field', 'confirm'), default=['i2v', 'field'])
    ap.add_argument('--dest', type=Path, default=Path('sources'))
    ap.add_argument('--crop', action='store_true', help='also write the 832x480 I2V conditioning crops')
    ap.add_argument('--commons-specs', action='store_true',
                    help='also fetch the two Commons images of the 48-scene specification (no recorded hash of '
                         'the original file; saved without verification)')
    args = ap.parse_args()
    bad = 0
    if 'i2v' in args.what:
        d = args.dest / 'i2v'
        d.mkdir(parents=True, exist_ok=True)
        for s in json.loads((HERE / 'i2v_public_sources.json').read_text())['scenes']:
            ext = Path(urllib.parse.urlsplit(s['origin_url']).path).suffix or '.jpg'
            dst = d / f"{s['id']}_source{ext}"
            status = get(s['origin_url'], dst, s['source_sha256'])
            bad += status.startswith('MISMATCH')
            if args.crop and dst.exists():
                same = crop(dst, d / f"{s['id']}.jpg", s)
                status += '; crop ' + ('identical to the scored image' if same else
                                       'differs from the scored image (JPEG encoder/OpenCV version)')
            print(f"i2v   {s['id']:12s} {s['licence']:12s} {status}")
    if 'field' in args.what:
        d = args.dest / 'field'
        d.mkdir(parents=True, exist_ok=True)
        for s in json.loads((HERE / 'field_sources.json').read_text())['sources']:
            ext = Path(urllib.parse.unquote(urllib.parse.urlsplit(s['download']).path)).suffix
            status = get(s['download'], d / f"{s['id']}{ext}", s['sha256'])
            bad += status.startswith('MISMATCH')
            print(f"field {s['id']:30s} {s['licence']:14s} {status}")
    if 'confirm' in args.what:
        d = args.dest / 'field_confirm'
        d.mkdir(parents=True, exist_ok=True)
        for s in json.loads((HERE / 'field_confirm_sources.json').read_text())['sources']:
            status = get(s['file_url'], d / f"{s['id']}{s['ext']}", s['sha256'])
            bad += status.startswith('MISMATCH')
            print(f"cfm   {s['id']:34s} {s['licence']:14s} {status}")
    if args.commons_specs:
        d = args.dest / 'i2v_spec_commons'
        d.mkdir(parents=True, exist_ok=True)
        for s in json.loads((HERE / 'i2v_scenes_v2.json').read_text())['scenes']:
            if s.get('source_url'):
                name = s['source_file']
                fetch('https://commons.wikimedia.org/wiki/Special:FilePath/' + name, d / name)
                print(f"spec  {s['id']:12s} {s['licence']:12s} saved {name} (crop sha256 {s['crop_sha256'][:12]})")
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
