#!/usr/bin/env python3
"""Synthetic sound known-answer rows of the manuscript (audio_replay_rows.tex, audio_summary_rows.tex).

Adapted from the audio part of the authors' original table builder; formatting unchanged, and the 20 s
reuse case carries the manuscript's final label ("pasted stretch").
Reads the synthetic known-answer report (scores/sound/known_answer_synthetic.json, written by
snfbench/sound/audio_known_answer_suite.py --out) and writes the two row files into --out.

    python reproduce/build_audio_rows.py [--report scores/sound/known_answer_synthetic.json] [--out DIR]
"""
import sys
sys.dont_write_bytecode = True   # keep the release folder free of __pycache__
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

AUDIO_CONTROLS = (
    ("healthy", "Unchanged"), ("fade_out", "Fade to silence"),
    ("exact_loop_4s", "Exact 4 s loop"), ("crossfade_loop_8s", "Crossfaded 8 s loop"),
    ("partial_reuse_20s", "20 s pasted stretch"),
)


def tex_rows(rows):
    return "".join(" & ".join(row) + r" \\" + "\n" for row in rows) + "\\bottomrule\n"


def audio_rows(report):
    groups = sorted({key.split("/", 1)[0] for key in report["cases"]})
    if groups != ["fire", "rain", "surf", "water"]:
        raise ValueError("Expected synthetic fire, rain, surf and water cases")
    for key, label in AUDIO_CONTROLS:
        cells = []
        for group in groups:
            horizons = report["cases"][f"{group}/{key}"]["horizons"]
            row, = (row for row in horizons if row["horizon_s"] == 240)
            repeat = row["repetition"]
            if repeat["status"] != "scored" or "silent_stretches_skipped" not in repeat:
                raise ValueError("The audio input must use the low-signal-gated replay scorer")
            fraction = repeat["repeated_fraction"]
            cells.append("—" if fraction is None else f"{fraction:.2f}")
        yield [label, *cells]


# Sound known answers at 240 s: one row per control, the range over the four
# synthetic textures for each measure.
AUDIO_SUMMARY = (
    ("healthy", "Unchanged"), ("gain_step", "Gain $-$6\\,dB at 2\\,min"),
    ("muffle_drift", "Progressive muffling"), ("fade_out", "Fade to silence"),
    ("hiss_collapse", "Collapse to hiss"), ("exact_loop_4s", "Exact 4\\,s loop"),
    ("crossfade_loop_8s", "Crossfaded 8\\,s loop"), ("jittered_loop_8s", "Speed-jittered 8\\,s loop"),
    ("partial_reuse_20s", "20\\,s pasted stretch"), ("clicks_every_5s", "Click every 5\\,s"),
    ("level_seams_5s", "Level step every 5\\,s"),
)


def _num(value, digits):
    text = f"{value:.{digits}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    return text.replace("-", "$-$")


def _span(values, digits):
    lo, hi = _num(min(values), digits), _num(max(values), digits)
    return lo if lo == hi else f"{lo} to {hi}"


def audio_summary_rows(report):
    for key, label in AUDIO_SUMMARY:
        rows = []
        for group in ("fire", "rain", "surf", "water"):
            case = report["cases"].get(f"{group}/{key}")
            if case is None:
                break
            row, = (r for r in case["horizons"] if r["horizon_s"] == 240)
            rows.append(row)
        if len(rows) != 4:
            continue
        kept = [r["liveliness_kept"] for r in rows if r["liveliness_kept"] is not None]
        yield [label,
               _span([r["drift_z"] for r in rows], 0),
               _span(kept, 2) if kept else "---",
               _span([r["repetition"]["repeated_fraction"] for r in rows], 2),
               _span([r["seams"][0]["seam_z"] for r in rows], 0)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", type=Path, default=ROOT / "scores/sound/known_answer_synthetic.json")
    ap.add_argument("--out", type=Path, default=ROOT / "reproduce/out/generated")
    args = ap.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "audio_replay_rows.tex").write_text(tex_rows(audio_rows(report)), encoding="utf-8")
    (args.out / "audio_summary_rows.tex").write_text(tex_rows(audio_summary_rows(report)), encoding="utf-8")


if __name__ == "__main__":
    main()
