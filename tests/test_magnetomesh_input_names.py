"""MagnetoMesh ignores a name it does not know, so a misspelled setting changes nothing and nobody is told.

These tests read the names from the mesher's own Rust code and compare every name coilEM sends. Nothing is meshed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from backend import magnetomesh_native
from backend.gmsh_solver import run_gmsh_mesh_preview
from backend.halbach import solve_halbach, solve_linear_halbach
from backend.halbach.linear_models import LinearHalbachArrayConfig
from backend.halbach.models import HalbachArrayConfig
from backend.models import MotorConfig
from backend.teaching_mesh import SizeField, disk, mesh_drawing, rectangle

ROOT = Path(__file__).resolve().parent.parent
MOTORS = {
    "surface": ROOT / "tests/fixtures/spm_4p12s_simple.json",
    "v_shape": ROOT / "frontend/src/public/examples/validation_ipm_10p_v_shape_medium.openem",
    "outrunner": ROOT / "benchmarks/abcd-v1.8/fixtures/spm_outer_14p12s_drone__angle30.json",
    "drawn reference with its own sizes": ROOT / "frontend/src/public/examples/prius-gen4-energies-2024.coilem",
}
HALBACH = {
    "round": ("halbach_array_16_segment.json", HalbachArrayConfig, solve_halbach),
    "linear": ("linear_halbach_array_4_period.json", LinearHalbachArrayConfig, solve_linear_halbach),
}
#: The Rust struct each entry point reads its input into.
INPUTS = {"magnetomesh_generate_json": "Model", "magnetomesh_build_artifact_json": "MeshRequest"}


def _structs() -> dict[str, dict[str, str]]:
    """Every struct of the mesher's input files, as ``{struct: {name: Rust type}}``."""
    source = "".join((ROOT / "solvers/magnetomesh/src" / name).read_text(encoding="utf-8") for name in ("model.rs", "artifact.rs"))
    return {
        struct: dict(re.findall(r"^\s*pub (\w+):\s*(.+?),?$", body, re.MULTILINE))
        for struct, body in re.findall(r"pub struct (\w+) \{\n(.*?)\n\}", source, re.DOTALL)
    }


STRUCTS = _structs()


def _inner(rust_type: str) -> str | None:
    """The struct inside a type such as ``Vec<PointDef>``."""
    return next((word for word in re.findall(r"\w+", rust_type) if word in STRUCTS), None)


def _compare(sent: Any, struct: str, reached: set[str]) -> set[str]:
    """The names in ``sent`` that ``struct`` does not read, and in ``reached`` the structs that were filled."""
    if isinstance(sent, list):
        return set().union(*(_compare(one, struct, reached) for one in sent))
    if sent is None:
        return set()
    reached.add(struct)
    names = STRUCTS[struct]
    unread = {f"{struct}.{name}" for name in sent if name not in names}
    for name, value in sent.items():
        inner = _inner(names.get(name, ""))
        if inner:
            unread |= _compare(value, inner, reached)
    return unread


class _Sent(Exception):
    """Stops a run once its input is on the way to the mesher."""


@pytest.fixture
def unread_names(monkeypatch: pytest.MonkeyPatch) -> Callable[..., tuple[set[str], set[str]]]:
    """Run something up to the mesher; return the names it sent that the mesher does not read, and the structs it filled."""
    requests: list[tuple[str, dict[str, Any]]] = []

    def stop(_library: object, entry_point: str, request: dict[str, Any]) -> None:
        requests.append((INPUTS[entry_point], request))
        raise _Sent

    monkeypatch.setattr(magnetomesh_native, "_load_cdylib", object)
    monkeypatch.setattr(magnetomesh_native, "_call_cdylib_json", stop)

    def run(function: Callable[..., Any], *args: Any, **kwargs: Any) -> tuple[set[str], set[str]]:
        requests.clear()
        with pytest.raises(_Sent):
            function(*args, **kwargs)
        [(struct, request)] = requests
        reached: set[str] = set()
        return _compare(request, struct, reached), reached

    return run


def _motor(path: Path, **solve: Any) -> MotorConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw = raw.get("config", raw)
    raw["solve_params"].update(mesher="magnetomesh", **solve)
    return MotorConfig.model_validate(raw)


def test_the_mesher_reads_every_name_of_a_motor(unread_names) -> None:
    filled: set[str] = set()
    for motor, path in MOTORS.items():
        for symmetry, refined in (("full", False), ("auto", True)):
            config = _motor(path, symmetry=symmetry, corner_refinement=refined)
            unread, reached = unread_names(run_gmsh_mesh_preview, config, rotor_angle_deg=3.0)
            assert not unread, f"{motor}, {symmetry}"
            filled |= reached
    # The motors above use every part of the input, so no part goes unchecked.
    parts = {"MeshRequest"}
    while more := {inner for part in parts for rust_type in STRUCTS[part].values() if (inner := _inner(rust_type))} - parts:
        parts |= more
    assert filled == parts


@pytest.mark.parametrize("array", HALBACH)
def test_the_mesher_reads_every_name_of_a_halbach_array(array: str, unread_names) -> None:
    example, model, solve = HALBACH[array]
    config = model.model_validate(json.loads((ROOT / "schemas/v1/examples" / example).read_text(encoding="utf-8")))
    assert unread_names(solve, config)[0] == set()


def test_the_mesher_reads_every_name_of_a_lesson_drawing(unread_names) -> None:
    bar = rectangle(-18.0, -6.0, 36.0, 12.0)
    size = SizeField(edge_mm=1.0, far_mm=3.0, near_mm=1.0, reach_mm=6.0)
    for one in (size, replace(size, points=bar.points)):
        assert unread_names(mesh_drawing, rectangle(-50.0, -34.0, 100.0, 68.0), [[bar], [disk(30.0, 0.0, 5.0)]], one)[0] == set()


def test_a_name_the_mesher_does_not_read_is_found() -> None:
    drawing = {"points": [{"id": 1, "x": 0.0, "y": 0.0, "size": 0.5}], "options": {"size_max": 2.0, "sizemax": 2.0}}
    assert _compare(drawing, "Model", set()) == {"PointDef.size", "Options.sizemax"}
