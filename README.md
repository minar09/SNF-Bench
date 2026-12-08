# SNF-Bench and SNF-Bench++

Evaluation of long fixed-camera nature video (and, in version 2, its sound): what should stay still, and what
should keep moving.

## The two papers in this repository

| Version | Paper | Where | Status |
|---|---|---|---|
| **v2 (this folder)** | **SNF-Bench++: Evaluating Fixed-Camera Video and Sound Across Sustained Natural Motion and Multi-Minute Horizons** (Minar and Park) | everything outside `v1/`; git tag `v2` | submitted to IEEE Access |
| v1 | **SNF-Bench: Separating Static Drift from Natural Flow in Long-Horizon Fixed-Camera Video Generation** (Minar, Oh, Jeong and Park) | [`v1/`](v1/), git tag `v1` | [arXiv 2608.28694](https://arxiv.org/abs/2608.28694), [project page](https://minar09.github.io/snfbench/) |

Version 1 is kept exactly as it was released; see [`v1/README.md`](v1/README.md) for its own instructions.
Version 2 extends it to multi-minute horizons (one, two and four minutes of the same rollout), to
image-to-video, and to sound. The rest of this page describes version 2.

## What this is

Long video generators are usually judged on short clips. In a fixed-camera nature scene, such as a waterfall,
a shoreline or a fireplace, two different failures can hide behind good short-clip scores: the background
slowly slides away (the "fixed" camera drifts), or the water, smoke or fire slowly stops moving. SNF-Bench++
scores one four-minute rollout at one, two and four minutes and keeps those two questions apart:

* **Background Drift** asks how far the background has moved from the first frame, read against a band
  measured between unrelated scenes.
* **Late Material Motion** asks whether the moving material is still moving at the end, after the camera's
  own motion is taken out. It is read beside reference rows for frozen output and for calm real footage.
  **Motion Kept** (late against early motion) is kept as a secondary diagnostic.
* Long-horizon **sound** diagnostics ask whether a soundtrack drifts, loses its liveliness, replays itself or
  shows seams where it was generated in chunks. None of them needs a reference recording. A fifth one,
  sound-motion coupling, is exploratory.

This repository holds the measures, the scripts that produced every score in the paper, the score records
themselves, and the scripts that rebuild every table and statistic from those records on a CPU.

## What is here

| Folder | Contents |
|---|---|
| `snfbench/picture/` | The frozen SNF v1.1 picture scorer, byte-identical to the version that produced the records (`FROZEN.md` lists the hashes), its specification `METRIC_SPEC_v1.1.md`, and the panel and unrelated-scene scorers around it. |
| `snfbench/sound/` | The five sound measures (`audio_texture_metrics.py`, also byte-identical), the scorers for real recordings, generated soundtracks, sound-motion coupling, av-benchmark and CLAP, and the per-site summary of the real recordings (`summarize_field_audio_band.py`). |
| `snfbench/vbench/` | The wrapper that ran the official VBench / VBench-Long / VBench-I2V entry points (GPU; VBench is not included). |
| `controls/` | Matched single-cause controls, the fixed-region control, the seed-pair audit and the real-footage scorer. |
| `specs/` | The 96 T2V prompts, the 48-scene I2V specification (text, licence status and hashes only), the 12 public I2V sources, the real recordings of the sound development (4 sites) and confirmation (18 sites) sets, the VBench protocol, the settings of every evaluated system, and `fetch_sources.py`. |
| `scores/` | Compact, path-free score records behind every table, macro and statistic (see `scores/README.md`). |
| `reproduce/` | CPU scripts that rebuild the paper's tables and macros from `scores/`, the expected outputs, and `check.py`. |
| `tests/` | A CPU smoke test on synthetic clips and sounds. |
| `release_check.py`, `SHA256SUMS` | The release's own content check and the checksum of every file. |

## Install

Python 3.10 or newer. Rebuilding the tables needs only the standard library; the tests and the scorers need
NumPy, SciPy and OpenCV:

    python -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt

Scoring a video also needs PyTorch, `easydict`, ffmpeg with libx264, and a VBench checkout for the RAFT
optical-flow code and checkpoint (see below). Nothing in the quick start uses a GPU.

## Quick start

**Rebuild the tables and check them against the paper** (CPU, a few seconds):

    python reproduce/check.py

This rebuilds every generated table and macro of the paper into a temporary folder and compares each file
byte for byte with `reproduce/expected/`. `python reproduce/build_access.py --figures DIR` also draws the
score-only figures.

**Run the smoke test** (CPU, about two minutes; `--full` runs every synthetic sound case, about five):

    python tests/smoke_test.py

It scores synthetic clips with a known drift and a known freeze through the frozen picture code (with a
classical optical flow standing in for RAFT), scores synthetic sounds with known answers, and runs the table
check. Everything synthetic is made in a temporary folder and deleted.

**Score your own four-minute video:**

    export SNF_VBENCH_HOME=/path/to/VBench           # provides vbench/third_party/RAFT
    export VBENCH_CACHE_DIR=~/.cache/vbench           # holds raft_model/models/models/raft-things.pth
    python -m snfbench.score_video my_rollout.mp4 --out my_rollout.SCORE.json

The video is cut into one-, two- and four-minute prefixes of the same rollout (lossless, checked frame by
frame) and scored by the frozen scorer. Use a fixed-camera 832x480 rollout for numbers comparable with the
paper. A GPU is used when one is visible; `--device cpu` works but is slow.

**Score a soundtrack:**

    python -m snfbench.score_audio soundtrack.wav --strides 8 --out soundtrack.SOUND.json

`--strides` gives the chunk length of the generator, if known, for the seam measure. Real recordings drift
too (see `scores/sound/field/`): Sound Drift and the level change vary widely on real sound, so compare
groups of tracks with them rather than reading one file against a threshold.

### Real recordings for the sound measures

The sound flags were read on real recordings from 22 sites, all from Wikimedia Commons: a development set of
4 sites (`specs/field_sources.json`) and a confirmation set of 18 further sites that share none of them
(`specs/field_confirm_sources.json`). A site is one recording location and counts once, however many
four-minute segments it gives. Keep in mind:

* Nobody has listened to the confirmation recordings to check them for voices, traffic, splices or edits.
  They were chosen from what their Commons pages say.
* Five of the 18 come from one broadcast sound-effects archive. Their sites are assumed, not verified, to be
  distinct, and two of them look like looped archive masters (the two Replay flags).
* 12 of the 18 are CC BY-SA. Like every recording here, they are listed and scored only, never shipped;
  `python specs/fetch_sources.py --what confirm` downloads all 18 (about 1.9 GB) and checks their hashes.

The score records are in `scores/sound/field/`, with the per-site summaries `BAND_dev_n4.json` and
`BAND_confirm_n18.json`.

### Environment variables

Nothing in the code points at a particular machine. Locations come from these variables:

| Variable | Used for | Default |
|---|---|---|
| `SNF_DATA_ROOT` | Where scorers read inputs and write outputs | current folder |
| `SNF_FFMPEG` | ffmpeg (needs libx264 for prefix cuts) | `ffmpeg` on PATH |
| `SNF_VBENCH_HOME`, `VBENCH_CACHE_DIR` | RAFT source and checkpoint for the picture scorer | unset, `~/.cache/vbench` |
| `VBENCH_ROOT`, `VBENCH_PY`, `TORCH_HUB`, `VBENCH_ENV_RECORDS` | The VBench wrapper | see `snfbench/vbench/` |
| `AVBENCH_REPO`, `AVBENCH_WORK`, `FFMPEG6_HOME` | av-benchmark and CLAP scoring | see the scripts |
| `MMAUDIO_REPO` | Generating soundtracks with MMAudio | see the script |
| `SNF_SEED17_ROOT` | Seed-17 score tree for the seed-pair audit | `work/seed17` |

The panel scorers (`snfbench/picture/score_matched_t2v.py`, `controls/*.py`) are the scripts that produced
the records. They expect the rendered videos under `SNF_DATA_ROOT` in the layout their docstrings describe;
the videos themselves are not part of this release.

## What is not included, and why

* **Videos, images and audio.** Generated rollouts are tens of gigabytes; the release keeps their SHA-256 in
  every score record instead. Source images and recordings belong to their owners:
  `python specs/fetch_sources.py` downloads the public ones from their original hosts and checks their hashes.
  That includes the 22 real recordings behind the sound readouts; the share-alike (CC BY-SA) ones among them
  are listed and scored only.
* **46 of the 48 I2V specification images.** They have no verified redistribution licence, so only their
  text description, crop hash and licence status are given. The scored I2V panel uses the 12 public sources.
* **Generated soundtracks.** They were made with MMAudio, whose weights are licensed for non-commercial use
  only; the release keeps the generation settings and the scores, not the audio.
* **The human rating study.** Individual responses, study items and the study site are kept private, as stated
  in the paper. Score records of the seed-17 cohort (videos that were also shown in the study) are included
  because the controls and the seed audit are computed from them; they contain no ratings.
* **Model checkpoints, VBench, RAFT, av-benchmark, MMAudio.** Third-party code and weights are named and pinned
  (`specs/entrants.json`, `specs/vbench_protocol.json`) but not vendored.
* **Figures built from video frames.** They cannot be rebuilt without the videos. The score-only figures can.
* **Rendering.** Re-rendering the four-minute rollouts needs the third-party generators and their checkpoints;
  the settings of every run are in `specs/entrants.json`.

## Licences

* Code: MIT (`LICENSE`).
* The authors' own prompts, specifications and score records: CC BY 4.0 (`DATA_LICENSE.md`).
* Third-party sources keep their own licences; `DATA_LICENSE.md` lists each one.

## Citation

If you use version 2, please cite SNF-Bench++ (also in `CITATION.cff`):

    @article{snfbenchpp,
      title  = {{SNF-Bench++}: Evaluating Fixed-Camera Video and Sound Across Sustained Natural Motion
                and Multi-Minute Horizons},
      author = {Minar, Matiur Rahman and Park, Unsang},
      note   = {Submitted to IEEE Access},
      year   = {2026}
    }

If you use version 1 (`v1/`), please cite SNF-Bench:

    @article{minar2026snfbench,
      title         = {{SNF-Bench}: Separating Static Drift from Natural Flow in Long-Horizon Fixed-Camera
                       Video Generation},
      author        = {Minar, Matiur Rahman and Oh, Seunghun and Jeong, Ganghyeon and Park, Unsang},
      year          = {2026},
      eprint        = {2608.28694},
      archivePrefix = {arXiv},
      primaryClass  = {cs.CV},
      doi           = {10.48550/arXiv.2608.28694},
      url           = {https://arxiv.org/abs/2608.28694}
    }

## Checking this copy

    python release_check.py

verifies `SHA256SUMS` and that the release holds no media, no machine paths and nothing from the study.
