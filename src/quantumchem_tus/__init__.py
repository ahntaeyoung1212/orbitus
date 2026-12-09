"""QuantumChem-TUS: a GUI for PySCF and CrystOD, made for the course マテリアル計算科学."""

import os as _os
import sys as _sys

__version__ = "0.2.0"

# macOS only: cap OpenBLAS threads before numpy / scipy are imported (OpenBLAS reads the
# variable once, at load). The macOS numpy / scipy wheels (macosx_11_0 / 12_0 arm64) use
# OpenBLAS; unset, each library starts 32 threads on the 32-core build Mac that spin for
# nothing on the app's small matrices. Measured 2026-12-09, M3 Ultra, median of 8 fresh
# processes, calculation wall / sys CPU time:
#   benzene B3LYP/6-31G(d) SCF  unset 3.99 s / 96.8 s   4 threads 2.11 s / 6.6 s
#   H2O CCSD(T)/cc-pVTZ         unset 2.33 s / 61.1 s   4 threads 0.91 s / 1.1 s
#   benzene HF/6-31G(d) SCF     unset 1.65 s / 25.3 s   4 threads 1.43 s / 2.5 s
# 4 is the smallest count within 5 % of the best wall time in every benchmark; energies
# are bit-identical for all settings. A value set by the user wins (setdefault).
# packaging/launcher.py does the same for the frozen app; spawned workers inherit it.
_MACOS_OPENBLAS_THREADS = "4"
if _sys.platform == "darwin":
    _os.environ.setdefault("OPENBLAS_NUM_THREADS", _MACOS_OPENBLAS_THREADS)
