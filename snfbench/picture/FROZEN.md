# Frozen SNF v1.1 picture scorer (and the sound measures)

The files below are copied **byte-identical** from the source repository. For the two picture files that
run the scorer, the SHA-256 below equals the hash recorded inside the stored score records (verified by
the release builder on every build); `snf_task_metrics.py` (the v1.0 RAFT/ORB/mask machinery that v1.1
imports unchanged) carries no recorded hash, so it is checked against the frozen-scorer release commit
`78158ae` named in the manuscript. The sound measures (`snfbench/sound/audio_texture_metrics.py`)
are listed here too: their hash equals `metrics_sha256` in every field and generated-audio record.

| File | SHA-256 | Recorded in | Matching records | Identical at 78158ae |
|---|---|---|---|---|
| `snfbench/picture/metric_worker.py` | `922cb5d923e559d5d5db247110df369a2cf63ebf342a7003d2f61a50aefad12e` | `scorer_sha256` of the 63 T2V SNF records (scores/matched/t2v/*/*/snf.json) | 63 | no (see note) |
| `snfbench/picture/snf_metrics_v11.py` | `b0c5ea7391d4b7d46f9c8c11c6cbd4323d9b449f0afa80f84fd207754ae4f70d` | `v11_sha256` of the control, fixed-region and real-footage records | 67 | no (see note) |
| `snfbench/picture/snf_task_metrics.py` | `1aec11b74bd8e2517a3dcf8552129d04f1aa09bce4948b3e8bda5785b3b294b4` | not recorded | -- | yes |
| `snfbench/sound/audio_texture_metrics.py` | `2e8226e1adf376fb6073011585605ebe3b15b3128b0b5c33c9b949df1d8786f9` | `metrics_sha256` of the field and generated sound records | 60 | n/a (sound measures came later) |

**Note on the commit.** `metric_worker.py` and `snf_metrics_v11.py` differ from their state at
`78158ae`: a later commit replaced two hard-coded machine paths with the `_paths` lookup and added an
opt-in `external_masks` argument that is never used by the default call. The default scoring path (masks,
similarity compensation, every formula) is unchanged, and the stored records were scored with exactly the
versions shipped here, as their recorded hashes show.

## Configuration shim

Both frozen scripts import `_paths` from their own directory. The source repository's `_paths.py` read a
git-ignored file of machine-local locations, so it is **not** shipped; `snfbench/picture/_paths.py` is a
thin replacement with the same three functions that reads only environment variables
(`SNF_VBENCH_HOME`, `VBENCH_CACHE_DIR`). SHA-256 of the shim: `a29cde5dfec28a6a9d845c2d906ea788b9880844ec1a6289314589cd8b80671e`. It changes where Python
looks for RAFT, never a measurement. RAFT itself (source and `raft-things.pth`) comes from a VBench
checkout and is not vendored.

## Scorers whose hash is recorded but that are shipped with path edits

These scripts produced stored records and their original hash is recorded there. They contained
absolute machine paths, so the release copies differ from the recorded hash **only** by path
rewrites: hard-coded locations became environment variables or paths under `$SNF_DATA_ROOT`, and
mentions of other scripts point at their place in this release; the name of an earlier submission was
dropped from docstrings and `role` strings. No formula, constant or default changed.
The rewrite list is kept with the release builder in the authors' repository.

| Release file | Recorded (original) SHA-256 | Release copy SHA-256 |
|---|---|---|
| `snfbench/sound/summarize_field_audio_band.py` | `a72ba8ce23080325739a453718816f0b7c234375cc9f005fe16b6b97645e2151` | `a25ab904017701466407f208c760868bc2e664d6add8696bdb8eef47421ef1bd` |
| `controls/build_review_controls.py` | `b8628a4e444cd985ed58a2eda0f1319f974eccb3c46f77b56202f180865df542` | `fcd521a1604c79f4f9082f2413975f58c6530312ec20b4d2d33b10a8511cf2a9` |
| `controls/score_review_controls.py` | `2033ebe99ddb004bb9482567cd2a8343ba3579807d412b35ac20d28d5e9813d7` | `a72c91762142e978c247a18d79de4460a19cbec030d150fad57e960ac72623ea` |
| `controls/score_fixed_region_t2v.py` | `63cec50eca98300ff4e70edaa1b6f3ecca33abaebd3bc8886b0304fb20c200e4` | `0a324118d96f063824263d874ddec3b452f7083780d183ef4c2807e4c0d950c8` |
| `controls/score_real_footage_v11.py` | `295970ccee2a2e7664cee9cea7e3fb876e0c7049b74458e58592b0d6e655f3b6` | `1435e168d868b66a4da354819218b4fedc95630c0215f03fde9b21608ea14a8a` |

The specification of every measure is in `METRIC_SPEC_v1.1.md` beside this file.
