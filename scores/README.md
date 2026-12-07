# Score records

Every table, macro and statistic in the paper is computed from the files in this folder by the scripts in
`reproduce/`. The records are compact copies of the original score files: file paths, host names, commands,
logs and timings were removed when the release was built (and the free-text `role` strings were shortened); stable ids, settings, input SHA-256 (of every
scored video, prefix cut and recording) and all measured values were kept unchanged. Videos and audio are
not included.

Ids: a T2V scene is a prompt id from `specs/t2v_prompts_v2.json`; an I2V scene is a source id from
`specs/i2v_public_sources.json`; a model id is a system key from `specs/entrants.json`.

## `matched/`: the matched-horizon panel (Tables of the main results)

| File | What | Produced by |
|---|---|---|
| `matched/t2v/<model>/<scene>/snf.json` | SNF v1.1 picture measures at 60, 120 and 240 s for the seed-0 T2V rollouts (7 systems x 9 prompts = 63), with the prefix-cut hashes and the scorer hash | `snfbench/picture/score_matched_t2v.py` |
| `matched/t2v/<model>/<scene>/vbench_long.json` | VBench-Long dimensions on the same prefixes | `snfbench/vbench/score_matched_vbench.py` |
| `matched/i2v/<model>/<scene>/vbench_i2v.json`, `vbench_long.json` | VBench-I2V and VBench-Long on the I2V panel (CausVid, Self-Forcing, Causal-Forcing++, Echo-Forcing port, SceneTether; 12 public sources) | `snfbench/vbench/score_matched_vbench.py` |
| `matched/i2v/echo_forcing/<scene>/snf.json`, `vbench_i2v_windows.json` | SNF picture measures and windowed VBench-I2V for the Echo-Forcing port (paired with SceneTether) | `snfbench/picture/score_matched_t2v.py`, `snfbench/vbench/score_matched_vbench.py` |
| `matched/queue_status.json` | Number of render and score jobs and the jobs that failed (LongLive: wrapper mismatch; one VBench-Long job) | the panel job queue |
| `matched/journal_matched_records.csv`, `journal_matched_summary.json` | One row per (track, model, scene, horizon) and the panel summary; byte copies of the files used for the paper | `reproduce/build_matched.py` |

## `picture/`

| File | What | Produced by |
|---|---|---|
| `drift_unrelated_scene_control.json` | Background Drift between unrelated scenes: the band against which Background Drift is read | `snfbench/picture/check_drift_unrelated_scenes.py` |
| `known_answer_translation_curve.json` | Known-answer curve of Background Drift for synthetic translations | the earlier review release of the frozen scorer (synthetic perturbations); kept for reference |

## `controls/`

| File | What | Produced by |
|---|---|---|
| `control_scores/{t2v,i2v}/*.json` | Matched single-cause controls on 18 + 18 generated seed-17 clips: untouched (`passthrough`), camera drift (`translate`), frozen material (`matfreeze`), both, and a lighting change | `controls/build_review_controls.py`, `controls/score_review_controls.py` |
| `control_scores/SUMMARY_{t2v,i2v}_n18.json` | Per-control summaries with intervals | `controls/summarize_review_controls.py` |
| `fixed_region/t2v/<model>/<scene>.json`, `fixed_region/SUMMARY.json` | Background Drift restricted to a fixed region, as a check on the mask | `controls/score_fixed_region_t2v.py`, `controls/summarize_fixed_region_t2v.py` |
| `seed_pair_audit.json` | Seed 0 against seed 17 on 36 cells: which comparisons are like for like | `controls/seed_pair_audit.py` |
| `real_footage/<video>__<k>.json`, `real_footage_PREP.json` | The picture measures on four-minute segments `k` of two real fixed-camera recordings (the floor of the measures) and how the segments were cut | `controls/score_real_footage_v11.py` |

The seed-17 clips are generated videos that were also used as stimuli in the human rating study. Only their
measured scores are here; no rating, response or study design is included.

## `sound/`

| File | What | Produced by |
|---|---|---|
| `field/<site>.json` | The sound measures on the 4 real recordings of the development set (segments share a site) | `snfbench/sound/score_field_audio.py` |
| `field/cfm_<site>.json` | The same measures on the 18 real recordings of the confirmation set (new sites; sources in `specs/field_confirm_sources.json`). Their `role` string is the scorer's default and says "development"; the `cfm_` prefix marks the set | `snfbench/sound/score_field_audio.py` |
| `field/BAND_dev_n4.json`, `field/BAND_confirm_n18.json` | Per-site summary of each set: flags (Seams, Replay, Sound Drift, level change) and distributions at 60, 120 and 240 s, with sites, not segments, as the units. `inputs_sha256` holds the hash of each original score file (before the release removed its paths), keyed by file name | `snfbench/sound/summarize_field_audio_band.py` |
| `field/COUPLING.json` | Sound-follows-motion on the two real videos with sound | `snfbench/sound/score_field_coupling.py` |
| `generated/{t2v,i2v}/*.json` | The sound measures on 36 MMAudio soundtracks (hard cuts and crossfades) | `snfbench/sound/score_generated_audio.py` |
| `generated/COUPLING_PAIRS_n36.json` | Sound-follows-motion on the 36 generated pairs | `snfbench/sound/score_generated_coupling_pairs.py` |
| `generation/{t2v,i2v}/*.json` | Generation settings of each soundtrack (model, steps, guidance, seeds, windows) | `snfbench/sound/gen_mmaudio_chunked.py` |
| `avbench/PREP.json`, `SCORES.json`, `SUMMARY.json` | av-benchmark scores on 8 s windows of the same tracks | `snfbench/sound/score_avbench_windows.py` |
| `avbench/CLAP_SCORES.json`, `CLAP_SUMMARY.json` | LAION-CLAP prompt scores on the same windows | `snfbench/sound/score_avbench_clap.py` |
| `known_answer_synthetic.json` | The sound measures on synthetic known-answer textures | `snfbench/sound/audio_known_answer_suite.py` (re-run by `tests/sound_known_answer.py`) |

The sound records carry `metrics_sha256`, the hash of `snfbench/sound/audio_texture_metrics.py`
(see `snfbench/picture/FROZEN.md`). Nobody has listened to the 18 confirmation recordings; five of them come
from one broadcast sound-effects archive, and two of those trip Replay as probable looped masters.

## Hashes

`scorer_sha256`, `v11_sha256` and `metrics_sha256` are the SHA-256 of the measure code that produced a
record; `snfbench/picture/FROZEN.md` shows that the shipped files match them. Where a scorer script had
machine paths removed for the release, its recorded hash is the original's and FROZEN.md lists both.
