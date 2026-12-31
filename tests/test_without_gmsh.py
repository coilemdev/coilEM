"""coilEM on a computer where Gmsh cannot load, such as Linux without the system libraries it needs (#77).

The app starts and solves, because MagnetoMesh meshes motors, Halbach arrays and
lessons. Only a run that needs Gmsh stops, and it says what is missing. Each
check runs in its own process, whose ``gmsh`` module fails the way Gmsh does
when a library is missing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from backend import gmsh_solver
from backend.magneto2d_adapter import MAGNETO2D_BINARY
from tools.release.acceptance import LINEAR_HALBACH, MOTOR

REPO_ROOT = Path(__file__).resolve().parents[1]
MISSING_LIBRARY = "libGLU.so.1"
LAUNCH = """
import sys
from pathlib import Path
from backend import gmsh_solver, launcher, resources
assert not gmsh_solver.GMSH_AVAILABLE
resources.ui_bundle_root = lambda: Path(sys.argv[1])
if __name__ == "__main__":
    raise SystemExit(launcher.main(["--no-browser", "--port", sys.argv[2]]))
"""


@pytest.fixture
def environment(tmp_path: Path) -> dict[str, str]:
    modules = tmp_path / "modules"
    modules.mkdir()
    (modules / "gmsh.py").write_text(
        f'raise OSError("{MISSING_LIBRARY}: cannot open shared object file: No such file or directory")\n', encoding="utf-8"
    )
    # The optional package is there, so a Triangle design gets as far as needing Gmsh.
    (modules / "triangle.py").write_text("__version__ = '20250106'\n", encoding="utf-8")
    path = os.pathsep.join([str(modules), str(REPO_ROOT)])
    return {**os.environ, "PYTHONPATH": path, "COILEM_USER_DATA_ROOT": str(tmp_path / "data"), "COILEM_UPDATE_CHECK": "0"}


def _post(url: str, body: dict) -> tuple[int, dict]:
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


@pytest.mark.skipif(not (Path(MAGNETO2D_BINARY).exists() or shutil.which("cargo")), reason="needs Magneto2D")
def test_coilem_starts_and_solves_without_gmsh(tmp_path: Path, environment: dict[str, str]) -> None:
    interface = tmp_path / "ui"
    interface.mkdir()
    (interface / "index.html").write_text("<!doctype html><title>coilEM</title>", encoding="utf-8")
    script = tmp_path / "launch.py"
    script.write_text(LAUNCH, encoding="utf-8")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    log = tmp_path / "server.log"
    with log.open("w", encoding="utf-8") as errors:
        server = subprocess.Popen([sys.executable, str(script), str(interface), port], cwd=tmp_path, env=environment,
                                  stdout=subprocess.PIPE, stderr=errors, text=True)
    try:
        assert server.stdout is not None
        assert any("is running at" in line for line in server.stdout), log.read_text(encoding="utf-8")[-2000:]
        base = f"http://127.0.0.1:{port}"
        design = json.loads(json.dumps(MOTOR))
        design["solve_params"].update(solve_quality="quick", mesh_density="coarse")

        status, motor = _post(f"{base}/solve", design)
        assert status == 200, motor
        assert motor["solve_metadata"]["mesher"] == "magnetomesh"
        status, array = _post(f"{base}/halbach/linear/solve", LINEAR_HALBACH)
        assert status == 200, array

        design["solve_params"]["mesher"] = "triangle"
        status, refused = _post(f"{base}/solve", design)
        assert status == 503 and refused["detail"]["error_code"] == "GMSH_UNAVAILABLE", refused
        assert "This run needs Gmsh" in refused["detail"]["message"]
        if sys.platform.startswith("linux"):
            assert MISSING_LIBRARY in refused["detail"]["message"] and "sudo apt-get install" in refused["detail"]["message"]
    finally:
        server.terminate()
        server.wait(timeout=60)
        if server.stdout is not None:
            server.stdout.close()


def test_a_benchmark_on_gmsh_meshes_says_at_once_that_gmsh_is_missing(tmp_path: Path, environment: dict[str, str]) -> None:
    def benchmark(*options: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "coilem", "benchmark", "--smoke", *options], cwd=tmp_path, env=environment,
                              capture_output=True, text=True, timeout=120, check=False)

    refused = benchmark("--mesher", "gmsh", "--out", str(tmp_path / "out"))
    assert refused.returncode == 2, refused.stderr[-2000:]
    assert "coilem benchmark refused: This run needs Gmsh" in refused.stdout and "--mesher magnetomesh" in refused.stdout
    assert not (tmp_path / "out").exists()
    listed = benchmark("--mesher", "gmsh", "--list")  # a list needs no mesher
    assert listed.returncode == 0 and re.search(r"^\d+ cells, about", listed.stdout, re.M)


def test_the_python_client_passes_the_reason_on() -> None:
    from backend.client._solve import _solve_error

    message = gmsh_solver.gmsh_unavailable_message(OSError(f"{MISSING_LIBRARY}: cannot open shared object file"), platform="linux")
    error = _solve_error(gmsh_solver.GmshUnavailableError(message))
    assert error.error_code == "GMSH_UNAVAILABLE" and MISSING_LIBRARY in str(error)
