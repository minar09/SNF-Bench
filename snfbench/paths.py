"""Where the release scripts find data, tools and each other.

Nothing here is machine-specific. Every location comes from an environment variable with a
relative default, so a fresh checkout runs without editing any file.

Code
    RELEASE   the checkout this file lives in
    PICTURE   snfbench/picture (frozen SNF v1.1 picture scorer)
    SOUND     snfbench/sound   (sound measures and sound scorers)
    VBENCH    snfbench/vbench  (wrapper around the official VBench entry points)

Data
    SNF_DATA_ROOT  root under which the scorers read inputs and write outputs (default: the current
                   directory). Relative paths stored in manifests and score records resolve here.
                   Working outputs go to <SNF_DATA_ROOT>/work/{audio,controls,seed17,...}.

Tools
    SNF_FFMPEG     ffmpeg executable (default: `ffmpeg` on PATH). Prefix cuts need libx264.
"""
import os
from pathlib import Path
import shutil
import sys

RELEASE = Path(__file__).resolve().parents[1]
PICTURE = RELEASE / 'snfbench' / 'picture'
SOUND = RELEASE / 'snfbench' / 'sound'
VBENCH = RELEASE / 'snfbench' / 'vbench'

DATA_ROOT = Path(os.environ.get('SNF_DATA_ROOT', '.')).resolve()
FFMPEG = os.environ.get('SNF_FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'


def env_path(name, default):
    """$name if set, else `default` resolved under SNF_DATA_ROOT."""
    value = os.environ.get(name)
    return value if value else str(DATA_ROOT / default)


def env_str(name, default):
    """$name if set, else `default` unchanged."""
    return os.environ.get(name) or default


def use_code_dirs():
    """Put the picture, sound and VBench code directories on sys.path (idempotent)."""
    for p in (VBENCH, SOUND, PICTURE):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


use_code_dirs()
