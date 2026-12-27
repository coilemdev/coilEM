"""Solve one motor's cells in one process, so that they share the meshes of each rotor position."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from backend.benchmark_suite.contract import read, run_lock
from backend.benchmark_suite.worker import measure


def meshes_of(request):
    """Names the meshes a request solves on: two requests with the same name can share them."""

    from backend.models import MotorConfig
    from backend.solver import per_angle_mesh_key

    try:
        return per_angle_mesh_key(MotorConfig.model_validate(read(request)["config"]), launch_surface=True)
    except (KeyError, OSError, ValueError):
        return None  # the measurement says what is wrong with the request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", nargs=2, action="append", required=True, type=Path, metavar=("REQUEST", "OUTPUT"))
    from backend.solver import clear_per_angle_gmsh_mesh_cache

    code = 0
    # A resumed motor keeps the cells it finished.
    jobs = [(request, output, meshes_of(request)) for request, output in parser.parse_args().job if not output.exists()]
    kept = set()
    for index, (request, output, meshes) in enumerate(jobs):
        later = {name for _, _, name in jobs[index + 1:]} - {None}
        with run_lock(output.parent):
            # No cell reads the mesh and the report of each rotor position, and on the very fine mesh they are gigabytes
            # for one cell. A solve without the app's pictures writes none and gives the same values. In memory it keeps
            # only the meshes that a later cell of this motor solves on too.
            code = max(code, measure(argparse.Namespace(request=request, output=output), visual_outputs=False,
                                     keep_meshes=meshes in later))
        kept = (kept | {meshes}) & later
        if not kept:
            clear_per_angle_gmsh_mesh_cache()
        # The shared meshes are in memory. What a solve does leave on disk only fed its measurement.
        if os.environ.get("COILEM_USER_DATA_ROOT"):
            shutil.rmtree(os.environ["COILEM_USER_DATA_ROOT"], ignore_errors=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
