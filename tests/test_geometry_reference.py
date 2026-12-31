"""Outlines and meshes change only together with their versions.

Solve results and sample stamps record the shape, builder drawing and mesh-policy
versions. These tests hold each version to the outlines and mesh sizes pinned in
tests/fixtures/geometry_reference.json, so two results that share a version were
drawn and meshed alike. After a deliberate change, bump the version and run
``python tools/refresh_geometry_reference.py``.

The reference is the default drawing: the shared builders on the coordinate
grid. Its ``fallback`` block holds COILEM_SHARED_GEOMETRY=0 to the outlines and
mesh sizes of 0.6.0, the product's own drawing off the grid.
"""

from __future__ import annotations

import json

import pytest

from tools import refresh_geometry_reference as ref

STORED = json.loads(ref.REFERENCE.read_text(encoding="utf-8"))
BUMP = "bump its version, then run tools/refresh_geometry_reference.py"


@pytest.fixture(autouse=True)
def experimental_shapes(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)
    monkeypatch.delenv("COILEM_GEOMETRY_GRID", raising=False)


# Outline hashes are exact, and one coordinate rounding the other way under another
# math library changes them, so they are compared only on the platform that recorded
# them. Everywhere, the outline's counts and coordinate sums must agree to float noise;
# a drawing change moves them by many orders more.
MEASURE_TOLERANCE = 1.0e-9
OTHER_PLATFORM_MESH_TOLERANCE = 0.03


@pytest.fixture(scope="module")
def geometry():
    import os

    os.environ["COILEM_EXPERIMENTAL_SHAPES"] = "1"
    try:
        return ref.geometry_reference()
    finally:
        os.environ.pop("COILEM_EXPERIMENTAL_SHAPES", None)


def test_reference_schema():
    assert STORED["schema"] == ref.SCHEMA


def test_geometry_ir_version(geometry):
    assert geometry["geometry_ir_version"] == STORED["geometry_ir_version"], "refresh the reference"


def test_product_outlines_change_only_with_shape_versions(geometry):
    assert set(geometry["product"]) == set(STORED["product"])
    for name, found in geometry["product"].items():
        stored = STORED["product"][name]
        if found["shapes"] != stored["shapes"] or found["drawing"] != stored["drawing"]:
            pytest.fail(f"{name}: versions or drawing changed ({stored} -> {found}); run tools/refresh_geometry_reference.py")
        message = f"{name} draws a different outline: {BUMP} (backend/geometry_shapes.py)"
        assert found["measure"] == pytest.approx(stored["measure"], rel=MEASURE_TOLERANCE, abs=MEASURE_TOLERANCE), message
        if geometry["platform"] == STORED["platform"]:
            assert found["sha256"] == stored["sha256"], message


def test_builder_drawings_change_only_with_drawing_versions(geometry):
    assert set(geometry["builders"]) == set(STORED["builders"])
    for key, found in geometry["builders"].items():
        stored = STORED["builders"][key]
        if found["version"] != stored["version"]:
            pytest.fail(f"{key}: version {stored['version']} -> {found['version']}; run tools/refresh_geometry_reference.py")
        message = f"builder {key} draws differently: {BUMP} (DRAWING_VERSIONS in backend/geometry_ir_builders.py)"
        assert found["drawn"] == stored["drawn"], message
        assert found["measure"] == pytest.approx(stored["measure"], rel=MEASURE_TOLERANCE, abs=MEASURE_TOLERANCE), message
        if geometry["platform"] == STORED["platform"]:
            assert found["sha256"] == stored["sha256"], message


def _same_mesh_sizes(found, stored):
    assert found["policy"] == stored["policy"], "mesh policy version changed: run tools/refresh_geometry_reference.py"
    exact = found["platform"] == stored["platform"] and found.get("gmsh") == stored.get("gmsh")
    for case, (nodes, elements) in found["counts"].items():
        want_nodes, want_elements = stored["counts"][case]
        message = f"{case} meshes to {elements} elements, the reference {want_elements}: {BUMP} (backend/mesh_policy.py)"
        if exact:
            assert (nodes, elements) == (want_nodes, want_elements), message
        else:
            # Another platform or Gmsh build can move a mesh by a few elements, not by a sizing rule.
            assert abs(elements - want_elements) <= OTHER_PLATFORM_MESH_TOLERANCE * want_elements, message


@pytest.mark.weekly
def test_mesh_sizes_change_only_with_the_mesh_policy_version():
    import os

    os.environ["COILEM_EXPERIMENTAL_SHAPES"] = "1"
    _same_mesh_sizes(ref.mesh_reference(), STORED["mesh"])


@pytest.mark.weekly
def test_gmsh_mesh_sizes_change_only_with_the_mesh_policy_version(monkeypatch):
    pytest.importorskip("gmsh")
    monkeypatch.delenv("COILEM_MESHER", raising=False)
    _same_mesh_sizes(ref.mesh_reference("gmsh"), STORED["gmsh_mesh"])


@pytest.mark.weekly
def test_the_fallback_keeps_the_outlines_and_mesh_sizes_of_0_6_0():
    """COILEM_SHARED_GEOMETRY=0 is the product's own drawing off the grid: the pins are the ones 0.6.0 shipped with."""
    pytest.importorskip("gmsh")
    from backend.mesh_policy import GMSH_OFF_GRID_MESH_POLICY_VERSION

    found, stored = ref.fallback_reference(), STORED["fallback"]
    assert set(found["product"]) == set(stored["product"]) == set(ref.MESH_CASES)
    for name, drawn in found["product"].items():
        pinned = stored["product"][name]
        message = f"{name} draws a different outline with COILEM_SHARED_GEOMETRY=0: the fallback must not change"
        assert (drawn["shapes"], drawn["drawing"]) == (pinned["shapes"], "analytic"), message
        assert drawn["measure"] == pytest.approx(pinned["measure"], rel=MEASURE_TOLERANCE, abs=MEASURE_TOLERANCE), message
        if ref.platform_key() == STORED["platform"]:
            assert drawn["sha256"] == pinned["sha256"], message
    assert stored["mesh"]["policy"] == GMSH_OFF_GRID_MESH_POLICY_VERSION
    _same_mesh_sizes(found["mesh"], stored["mesh"])


def test_results_record_shape_drawing_and_mesh_versions(monkeypatch):
    from pydantic import TypeAdapter

    from backend.geometry_shapes import SHAPES, shape_metadata
    from backend.mesh_policy import (
        GMSH_MESH_POLICY_VERSION,
        GMSH_OFF_GRID_MESH_POLICY_VERSION,
        MAGNETOMESH_MESH_POLICY_VERSION,
        triangle_mesh_method,
    )
    from backend.models.result import SolveMetadata

    configs = ref.product_configs()
    found = shape_metadata(configs["inner_spm_arc"])
    assert found == {
        "slot": {"id": "parallel_tooth", "status": "qualified", "version": SHAPES["parallel_tooth"].version, "drawing": "builders"},
        "magnet": {"id": "arc", "status": "qualified", "version": SHAPES["arc"].version, "drawing": "builders"},
        "mesh": {"id": "magnetomesh", "status": "qualified", "version": MAGNETOMESH_MESH_POLICY_VERSION},
    }
    field = SolveMetadata.model_fields["geometry_shapes"].annotation
    assert TypeAdapter(field).validate_python(found) == found
    # The fallback names the drawing and, for a Gmsh mesh, the mesh rules 0.6.0 results carry.
    configs["inner_spm_arc"].solve_params.mesher = "gmsh"
    assert GMSH_OFF_GRID_MESH_POLICY_VERSION != GMSH_MESH_POLICY_VERSION
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "0")
    fallback = shape_metadata(configs["inner_spm_arc"])
    assert {part: fallback[part].get("drawing") for part in fallback} == {"slot": "analytic", "magnet": "analytic", "mesh": None}
    assert fallback["mesh"]["version"] == GMSH_OFF_GRID_MESH_POLICY_VERSION
    # The grid alone, the like-for-like baseline for the builders, meshes as the default does.
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY")
    monkeypatch.setenv("COILEM_GEOMETRY_GRID", "1")
    assert shape_metadata(configs["inner_spm_arc"])["mesh"]["version"] == GMSH_MESH_POLICY_VERSION
    monkeypatch.delenv("COILEM_GEOMETRY_GRID")
    triangle = configs["inner_spm_bread_loaf"].model_copy(deep=True)
    triangle.solve_params.mesher = "triangle"
    triangle.solve_params.mesh_density = "fine"
    assert shape_metadata(triangle)["mesh"] == {"id": "triangle", "status": "experimental", "version": triangle_mesh_method("fine")}
    assert shape_metadata(triangle)["magnet"]["drawing"] == "builders"


@pytest.mark.parametrize("shared", [False, True])
def test_recorded_drawing_is_the_one_build_geometry_ir_used(monkeypatch, shared):
    from backend import geometry_ir_from_config
    from backend.geometry_ir_from_config import draws_with_shared_builders
    from backend.geometry_ir_motor import build_geometry_ir

    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "1" if shared else "0")
    used = []
    original = geometry_ir_from_config.build_product_geometry_ir

    def recording(config, **kwargs):
        drawn = original(config, **kwargs)
        used.append(True)
        return drawn

    monkeypatch.setattr(geometry_ir_from_config, "build_product_geometry_ir", recording)
    configs = dict(ref.product_configs())
    triangle = configs["inner_spm_arc"].model_copy(deep=True)
    triangle.solve_params.mesher = "triangle"
    configs["inner_spm_arc_triangle"] = triangle
    for name, config in configs.items():
        used.clear()
        build_geometry_ir(config)
        assert bool(used) == draws_with_shared_builders(config), name
