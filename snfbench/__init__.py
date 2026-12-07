"""SNF-Bench++: long-horizon fixed-camera video and sound measures (release package).

Subfolders
    picture/  frozen SNF v1.1 picture scorer (see picture/FROZEN.md) and the picture scorers around it
    sound/    the five sound measures and the scorers for field, generated and av-benchmark audio
    vbench/   wrapper around the official VBench entry points (GPU; VBench itself is not vendored)

Entry points
    python -m snfbench.score_video VIDEO   picture measures at 1, 2 and 4 minutes
    python -m snfbench.score_audio AUDIO   sound measures at 1, 2 and 4 minutes
"""
