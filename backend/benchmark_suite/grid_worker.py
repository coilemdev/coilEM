"""Solve one motor's cells in one process, so that they share the meshes of each rotor position."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from backend.benchmark_suite.contract import run_lock
from backend.benchmark_suite.worker import measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", nargs=2, action="append", required=True, type=Path, metavar=("REQUEST", "OUTPUT"))
    code = 0
    for request, output in parser.parse_args().job:
        with run_lock(output.parent):
            if not output.exists():  # a resumed motor keeps the cells it finished
                code = max(code, measure(argparse.Namespace(request=request, output=output)))
        # The shared meshes are in memory. The solve's files only fed its measurement, and
        # a motor's cells would otherwise pile up gigabytes of them.
        if os.environ.get("COILEM_USER_DATA_ROOT"):
            shutil.rmtree(os.environ["COILEM_USER_DATA_ROOT"], ignore_errors=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
