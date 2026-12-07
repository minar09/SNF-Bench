"""Configuration shim for the frozen SNF v1.1 picture scorer (release copy).

`metric_worker.py` and `snf_metrics_v11.py` are shipped byte-identical to the files whose SHA-256 is
recorded in the score records (see FROZEN.md). Both import `_paths` from their own directory and call
`_paths.bootstrap_metric_imports()` and `_paths.vbench_cache()`. In the source repository `_paths` read
a git-ignored file of machine-local locations; this shim keeps the same three functions but reads only
environment variables, so the frozen files run unchanged on any machine.

Environment
    SNF_VBENCH_HOME   a VBench checkout that contains vbench/third_party/RAFT (RAFT source code;
                      not vendored here, it is third-party code under its own licence)
    VBENCH_CACHE_DIR  directory holding raft_model/models/models/raft-things.pth
                      (default ~/.cache/vbench, as in VBench)

Nothing in this file changes a measurement: it only decides where Python looks for RAFT.
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
METRIC_CODE = HERE                      # snf_task_metrics.py ships beside this file
RAFT_REL = "raft_model/models/models/raft-things.pth"   # as snf_task_metrics.load_raft builds it
ENV = {"vbench_home": "SNF_VBENCH_HOME", "vbench_cache": "VBENCH_CACHE_DIR"}


def resolve(key, required=True):
    """Path for `key` from the environment."""
    if key not in ENV:
        raise KeyError(f"unknown path key {key!r}; known: {sorted(ENV)}")
    value = os.environ.get(ENV[key])
    if value and os.path.exists(value):
        return value
    if not required:
        return None
    raise SystemExit(f"path {key!r} is not configured or does not exist; set ${ENV[key]}")


def vbench_cache():
    """Directory holding VBench's RAFT checkpoint (not checked here; load_raft fails clearly if absent)."""
    return os.environ.get("VBENCH_CACHE_DIR") or os.path.expanduser("~/.cache/vbench")


def metric_source():
    return os.path.join(METRIC_CODE, "snf_task_metrics.py")


def _raft_importable():
    if "core.raft" in sys.modules:
        return True
    try:
        return importlib.util.find_spec("core.raft") is not None
    except (ImportError, ValueError):
        return False


def bootstrap_metric_imports():
    """Make `import snf_task_metrics` work: RAFT source from $SNF_VBENCH_HOME, metric code from here."""
    home = os.environ.get("SNF_VBENCH_HOME")
    paths = [METRIC_CODE]
    if home:
        raft = os.path.join(home, "vbench", "third_party", "RAFT")
        if not os.path.isdir(raft):
            raise SystemExit(f"$SNF_VBENCH_HOME does not contain vbench/third_party/RAFT: {raft}")
        paths.insert(0, raft)
    for p in paths:
        if p not in sys.path:
            sys.path.insert(0, p)
    if not home and not _raft_importable():
        sys.stderr.write("note: RAFT source not found; set SNF_VBENCH_HOME to a VBench checkout "
                         "to score videos (see README).\n")
    return METRIC_CODE
