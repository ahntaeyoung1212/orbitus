"""OpenBLAS thread cap on macOS (quantumchem_tus/__init__.py, packaging/launcher.py).

Each check runs in a fresh interpreter, because OpenBLAS reads
OPENBLAS_NUM_THREADS only once, when numpy / scipy load it.
"""
import json
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the cap is applied on macOS only")

PROBE = """
import ctypes, glob, json, os
import quantumchem_tus
import numpy
blas = None
for p in glob.glob(os.path.join(os.path.dirname(numpy.__file__), ".dylibs", "libscipy_openblas64_*.dylib")):
    try:
        f = ctypes.CDLL(p).scipy_openblas_get_num_threads64_
        f.restype = ctypes.c_int
        blas = f()
    except (OSError, AttributeError):
        pass
print(json.dumps({"env": os.environ.get("OPENBLAS_NUM_THREADS"),
                  "cap": quantumchem_tus._MACOS_OPENBLAS_THREADS, "blas": blas}))
"""
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _probe(env_value):
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
    if env_value is not None:
        env["OPENBLAS_NUM_THREADS"] = env_value
    out = subprocess.run([sys.executable, "-c", PROBE], env=env, capture_output=True, text=True,
                         check=True, timeout=120).stdout
    return json.loads(out.strip().splitlines()[-1])


def test_cap_is_set_when_unset():
    r = _probe(None)
    assert r["env"] == r["cap"]
    assert int(r["cap"]) >= 1
    if r["blas"] is not None:          # numpy's OpenBLAS really started that many threads
        assert r["blas"] == int(r["cap"])


def test_user_value_is_respected():
    r = _probe("3")
    assert r["env"] == "3"
    if r["blas"] is not None:
        assert r["blas"] == 3


def test_frozen_launcher_uses_the_same_cap():
    import quantumchem_tus
    with open(os.path.join(ROOT, "packaging", "launcher.py"), encoding="utf-8") as f:
        text = f.read()
    assert f'os.environ.setdefault("OPENBLAS_NUM_THREADS", "{quantumchem_tus._MACOS_OPENBLAS_THREADS}")' in text
