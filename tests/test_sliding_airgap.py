"""The material mesh must stay rigid at every actual solve angle."""
import math

import numpy as np
import pytest

from backend import gmsh_solver, solver_environment
from backend.rotor_motion_mesh import _radial_strip, _ring_sizes, validate_conforming_disk
from backend.topology_provenance import SLIDING_AIRGAP, build_mesh_signature_payload, uses_sliding_airgap
from tools.shape_benchmark import config_for


@pytest.fixture(autouse=True)
def opt_in(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")


@pytest.mark.parametrize("layout", ["inner", "outer"])
def test_pose_uses_one_rigid_mesh_and_only_reconnects_the_seam(layout, monkeypatch):
    pytest.importorskip("gmsh")
    c = config_for(layout, "bread_loaf", 10)
    c.solve_params.mesh_density = "coarse"
    monkeypatch.setattr(gmsh_solver, "_sliding_template", None)
    calls = []
    build = gmsh_solver._run_gmsh_ir_mesh_preview

    def trace(*args, **kwargs):
        calls.append(kwargs["rotor_angle_deg"])
        return build(*args, **kwargs)

    monkeypatch.setattr(gmsh_solver, "_run_gmsh_ir_mesh_preview", trace)

    def solve_mesh(angle):
        preview = gmsh_solver.run_gmsh_mesh_preview(c, rotor_angle_deg=angle)
        artifact = preview["solve_mesh_artifact"]
        assert preview["mesh_qa"]["status"] == "pass"
        assert artifact["physics_contract"]["motion"]["rotor_angle_mech_deg"] == angle
        assert preview["triangles"] == artifact["mesh"]["triangles"]
        return artifact

    angle = -7.31023
    turned = solve_mesh(angle)
    initial = solve_mesh(0.0)
    pose = turned["mesh"]
    base = initial["mesh"]
    metadata = pose["info"]["material_motion_mesh"]
    assert metadata == turned["physics_contract"]["provenance"]["material_motion_mesh"]
    assert metadata["method"] == SLIDING_AIRGAP
    assert metadata["template_sha256"] == base["info"]["material_motion_mesh"]["template_sha256"]
    seam = metadata["sliding_cells"]
    assert base["triangles"][:-seam] == pose["triangles"][:-seam]
    assert base["triangles"][-seam:] != pose["triangles"][-seam:]
    assert pose["boundary_nodes"] == base["boundary_nodes"]
    assert initial["element_region_ids"] == turned["element_region_ids"]
    assert set(pose["regions"][-seam:]) == {"Airgap"}
    motion = {r["id"]: r["motion_group"] for r in initial["physics_contract"]["regions"]}
    theta = math.radians(angle)
    rot = np.array([[math.cos(theta), math.sin(theta)], [-math.sin(theta), math.cos(theta)]])
    old, new = np.asarray(base["nodes"]), np.asarray(pose["nodes"])
    for group in ["rotor", "stationary"]:
        mask = [motion[r] == group for r in initial["element_region_ids"]]
        indices = np.unique(np.asarray(base["triangles"])[mask])
        assert len(indices)
        expected = old[indices] @ rot if group == "rotor" else old[indices]
        np.testing.assert_allclose(new[indices], expected, atol=1e-12, rtol=0)
    # The mesher's graded air next to the stator is kept and stays with the stator.
    # The uniform strip stops at the split, so the cells at each slot corner keep
    # the size the corner refinement asked for.
    fixed = metadata["fixed_material_cells"]
    kept_air = np.asarray(base["triangles"])[:fixed][[r == "Airgap" for r in base["regions"][:fixed]]]
    assert len(kept_air) and metadata["airgap_cells"] == len(base["triangles"]) - fixed
    np.testing.assert_array_equal(new[np.unique(kept_air)], old[np.unique(kept_air)])
    split = metadata["stator_air_radius_mm"]
    radius = np.hypot(*old[kept_air].mean(axis=1).T)
    assert base["info"]["airgap_inner_radius_mm"] < split < base["info"]["airgap_outer_radius_mm"]
    assert (radius < split).all() if layout == "outer" else (radius > split).all()
    corners = old[kept_air]
    longest = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2).max(axis=1)
    assert longest.min() <= 1.5 * min(0.02, base["info"]["gmsh_base_lc_mm"] / 30)
    for a, b in zip(initial["element_magnetization"], turned["element_magnetization"], strict=True):
        if a is not None:
            assert math.remainder(b - a - angle, 360) == pytest.approx(0, abs=1e-10)
    assert turned["element_current_density_a_per_m2"] != initial["element_current_density_a_per_m2"]
    pose["nodes"][0][0] += 10
    assert solve_mesh(360)["mesh"] == base
    assert calls == [0.0]
    c.rotor.magnet_width_mm *= 0.98
    assert solve_mesh(0)["mesh"]["info"]["material_motion_mesh"]["template_sha256"] != metadata["template_sha256"]
    assert calls == [0.0, 0.0]


@pytest.mark.parametrize("shift", [0, 1e-14, -1e-14, 0.047, -0.002, math.tau])
def test_wrap_and_simultaneous_diagonal_flips_are_conforming(shift):
    def ring(r, n, angle):
        a = math.tau * (np.arange(n) + 0.5) / n + angle
        return r * np.column_stack([np.cos(a), np.sin(a)])

    xy = np.vstack([ring(10, 96, shift), ring(10.6, 120, 0)])
    indices = np.arange(len(xy))
    triangles = _radial_strip(xy, indices[:96], indices[96:])
    qa = validate_conforming_disk(xy, triangles, indices, holes=1)
    assert qa["boundary_edges"] == len(xy)


def test_ring_pitch_and_mesh_cache_policy(monkeypatch):
    c = config_for("inner", "bread_loaf", 10)
    assert uses_sliding_airgap(c)
    active = build_mesh_signature_payload(c)
    assert uses_sliding_airgap(c.model_dump())
    for density in ["coarse", "normal", "fine", "very_fine"]:
        ns, nr = _ring_sizes("gmsh_" + density, 18, 16)
        assert ns != nr and ns % 18 == nr % 16 == 0
    monkeypatch.setenv("COILEM_SLIDING_AIRGAP", "0")
    assert uses_sliding_airgap(c)
    monkeypatch.setattr(solver_environment, "ISOLATED_RUNTIME", False)
    assert not uses_sliding_airgap(c)
    assert build_mesh_signature_payload(c) != active
    monkeypatch.delenv("COILEM_SLIDING_AIRGAP")
    c.solve_params.symmetry = "auto"
    assert not uses_sliding_airgap(c)
    c.solve_params.symmetry = "full"
    for shape in ["rectangular", "arc"]:
        data = c.model_dump()
        data["rotor"].update(magnet_shape=shape, magnet_edge_thickness_mm=None, magnet_seat=None)
        assert not uses_sliding_airgap(type(c).model_validate(data))


@pytest.mark.parametrize("layout", ["inner", "outer"])
def test_a_plain_dict_without_a_mesher_gets_the_same_mesh_policy(layout):
    """A request dict may omit the mesher. It is MagnetoMesh then, so its mesh signature is the model's."""
    from backend.topology_provenance import build_mesh_policy_provenance

    config = config_for(layout, "bread_loaf", 10)
    # Gmsh turns this rotor on a sliding band. MagnetoMesh meshes the whole motor again at each position.
    assert uses_sliding_airgap(config)
    assert build_mesh_policy_provenance(config)["motion_interface"] == SLIDING_AIRGAP
    config.solve_params.mesher = "magnetomesh"
    raw = config.model_dump(mode="json")
    del raw["solve_params"]["mesher"]
    assert not uses_sliding_airgap(raw) and not uses_sliding_airgap(config)
    assert build_mesh_policy_provenance(raw) == build_mesh_policy_provenance(config)
    raw["solve_params"]["mesher"] = None
    assert not uses_sliding_airgap(raw)
