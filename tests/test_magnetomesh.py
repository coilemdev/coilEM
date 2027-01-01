"""Tests for the native Rust magnetomesh 2D mesher and v0.5.11 backend integration."""

from __future__ import annotations

import json
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend import magneto2d_adapter, magnetomesh_native, mesh_generator, solver
from backend.geometry_shapes import shape_metadata
from backend.gmsh_solver import (
    GMSH_AVAILABLE,
    build_magnetomesh_ir_request,
    run_gmsh_mesh_preview,
)
from backend.magneto2d_adapter import get_magneto2d_support_error, run_magneto2d_batch_reports, run_magneto2d_report
from backend.magnetomesh_native import magnetomesh_cdylib_available
from backend.mesh_generator import effective_mesh_generator, is_magnetomesh_enabled
from backend.models import MotorConfig
from backend.public_policy import GMSH_DESIGN_NOTE
from backend.qualification import BUILD_NOT_PUBLICLY_QUALIFIED_REASON, classify_qualification
from backend.rotor_motion_mesh import FixedMaterialRotorMesh
from backend.solver import Magneto2DSolver
from backend.solver_contract import SolveCancelledError
from backend.topology_provenance import build_mesh_policy_provenance, build_topology_provenance, uses_sliding_airgap

REPO_ROOT = Path(__file__).resolve().parent.parent
SPM_8P12S_FIXTURE = REPO_ROOT / "benchmarks/abcd-v1.9/fixtures/spm_8p12s_concentrated__baseline__native.json"
IPM_VSHAPE_FIXTURE = REPO_ROOT / "frontend/src/public/examples/validation_ipm_10p_v_shape_medium.openem"
PRIUS_FIXTURE = REPO_ROOT / "frontend/src/public/examples/ornl_prius_2004_holem50.coilem"
OUTRUNNER_FIXTURE = REPO_ROOT / "benchmarks/abcd-v1.8/fixtures/spm_outer_14p12s_drone__angle30.json"
SPM_4P12S_FIXTURE = REPO_ROOT / "tests/fixtures/spm_4p12s_simple.json"
STARTER_FIXTURE = REPO_ROOT / "frontend/src/public/examples/joint_outrunner_36s40p.coilem"
FLAT_IPM_LOSS_FIXTURE = REPO_ROOT / "benchmarks/g-v2.0/fixtures/loss_flat_ipm_no_load_1500rpm.json"
# The optional surface-magnet shapes and fields, as changes to the 4-pole design's rotor.
MAGNET_OPTIONS = {
    "bread_loaf": {"magnet_shape": "bread_loaf", "magnet_edge_thickness_mm": 1.5},
    "rectangular": {"magnet_shape": "rectangular"},
    "inset": {"magnet_mounting": "inset"},
    "radial": {"magnetization": "radial"},
}


def _load_config(path: Path, *, symmetry: str | None = None, mesh_density: str | None = None) -> MotorConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cfg = MotorConfig.model_validate(raw.get("config", raw))
    if symmetry is not None and cfg.solve_params is not None:
        cfg.solve_params.symmetry = symmetry
    if mesh_density is not None and cfg.solve_params is not None:
        cfg.solve_params.mesh_density = mesh_density
    return cfg


def test_mesh_generator_selection_and_provenance(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _load_config(SPM_8P12S_FIXTURE)

    monkeypatch.delenv("COILEM_MESHER", raising=False)
    assert effective_mesh_generator(cfg) == "gmsh"
    assert not is_magnetomesh_enabled(cfg)
    assert "mesh_generator" not in build_mesh_policy_provenance(cfg)

    for alias in ("magnetomesh", "rust", "native", "magneto"):
        monkeypatch.setenv("COILEM_MESHER", alias)
        assert effective_mesh_generator(cfg) == "magnetomesh"
        assert is_magnetomesh_enabled(cfg)
        assert build_mesh_policy_provenance(cfg)["mesh_generator"] == "magnetomesh"
        # The public record measured Gmsh: a fact about the record, which the app shows no label for.
        assert classify_qualification(cfg)["reason"] == BUILD_NOT_PUBLICLY_QUALIFIED_REASON

    monkeypatch.setenv("COILEM_MESHER", "invalid_mesher_name")
    with pytest.raises(ValueError, match="Unknown COILEM_MESHER"):
        effective_mesh_generator(cfg)


def test_an_installed_app_ignores_the_mesher_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _load_config(SPM_8P12S_FIXTURE)
    for value in ("magnetomesh", "magnetomsh"):
        monkeypatch.setenv("COILEM_MESHER", value)
        with monkeypatch.context() as installed:
            installed.setattr(mesh_generator, "source_checkout_root", lambda: None)
            assert effective_mesh_generator(cfg) == "gmsh"
            chosen = cfg.model_copy(deep=True)
            chosen.solve_params.mesher = "magnetomesh"
            assert effective_mesh_generator(chosen) == "magnetomesh"


def test_a_misspelt_mesher_stops_the_backend_at_start(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.public_main import create_app

    monkeypatch.setenv("COILEM_MESHER", "magnetomsh")
    with pytest.raises(ValueError, match="Unknown COILEM_MESHER='magnetomsh'; expected 'gmsh' or 'magnetomesh'"):
        create_app()


def test_results_name_the_mesher_that_ran_and_its_version(monkeypatch: pytest.MonkeyPatch) -> None:
    import tomllib

    crate = tomllib.loads((REPO_ROOT / "solvers/magnetomesh/Cargo.toml").read_text(encoding="utf-8"))["package"]
    expected = {"id": "magnetomesh", "status": "qualified", "version": f"magnetomesh/{crate['version']}"}
    cfg = _load_config(SPM_8P12S_FIXTURE)
    monkeypatch.delenv("COILEM_MESHER", raising=False)
    assert shape_metadata(cfg)["mesh"]["id"] == "gmsh"
    assert shape_metadata(cfg)["mesh"]["status"] == "qualified"
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    assert shape_metadata(cfg)["mesh"] == expected
    monkeypatch.delenv("COILEM_MESHER")
    cfg.solve_params.mesher = "magnetomesh"
    assert shape_metadata(cfg)["mesh"] == expected


def _built_library(crate: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    library = crate / "target/release" / magnetomesh_native._shared_lib_filename()
    library.parent.mkdir(parents=True)
    (crate / "src").mkdir()
    for path in (library, crate / "Cargo.toml", crate / "src/size.rs"):
        path.write_text("")
        os.utime(path, (100, 100))
    monkeypatch.setattr(magnetomesh_native, "_CRATE", crate)
    monkeypatch.setattr(magnetomesh_native, "_LIB_CHECKED", False)
    monkeypatch.setattr(magnetomesh_native, "_LOADED_LIB", None)
    monkeypatch.delenv("COILEM_MAGNETOMESH_LIB", raising=False)
    return library


def test_a_library_older_than_its_sources_is_not_used(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog) -> None:
    library = _built_library(tmp_path, monkeypatch)
    assert magnetomesh_native._candidate_library_paths() == [library]
    os.utime(tmp_path / "src/size.rs", (200, 200))
    assert magnetomesh_native._candidate_library_paths() == []
    assert "older than its sources" in caplog.text
    # A library named on purpose is taken as it is.
    monkeypatch.setenv("COILEM_MAGNETOMESH_LIB", str(library))
    assert magnetomesh_native._candidate_library_paths() == [library]


def test_a_library_without_a_function_leaves_the_mesh_to_the_solver(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _built_library(tmp_path, monkeypatch)
    monkeypatch.setattr(magnetomesh_native.ctypes, "CDLL", lambda path: SimpleNamespace())
    assert magnetomesh_native._load_cdylib() is None


def test_the_mesher_program_runs_where_cancel_and_exit_can_stop_it(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []
    run = magneto2d_adapter.run_native_process
    monkeypatch.setattr(magneto2d_adapter, "run_native_process", lambda *args, **kw: (calls.append(kw), run(*args, **kw))[1])
    monkeypatch.setattr(magnetomesh_native, "_load_cdylib", lambda: None)
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="coarse")
    cfg.solve_params.mesher = "magnetomesh"
    assert run_gmsh_mesh_preview(cfg, rotor_angle_deg=0.0)["mesh_qa"]["status"] == "pass"
    assert [call["motor"] for call in calls] == [True]


def test_a_mesh_group_stops_between_meshes_once_its_solve_is_over(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="full", mesh_density="coarse")
    cfg.solve_params.mesher = "magnetomesh"
    stopped = threading.Event()
    rotate, rotated = solver._rotate_gmsh_artifact_for_config, []

    def rotate_and_stop(artifact, config, angle):
        rotated.append(angle)
        stopped.set()
        return rotate(artifact, config, angle)

    monkeypatch.setattr(solver, "_rotate_gmsh_artifact_for_config", rotate_and_stop)
    derived = [(30.0, True, False), (60.0, True, False), (90.0, True, False)]
    with pytest.raises(SolveCancelledError):
        solver._prepare_magnetomesh_group_in_thread(cfg, 0.0, (True, False), derived, stopped=stopped)
    assert rotated == [30.0]


def test_cdylib_is_built_and_thread_safe_concurrent_meshing(monkeypatch: pytest.MonkeyPatch) -> None:
    assert magnetomesh_cdylib_available(), (
        "Build the mesher library first: cargo build --release --manifest-path solvers/magnetomesh/Cargo.toml"
    )
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="normal")
    angles = [0.0, 2.5, 5.0, 7.5, 10.0, 12.5]

    with ThreadPoolExecutor(max_workers=len(angles)) as pool:
        previews = list(
            pool.map(lambda ang: run_gmsh_mesh_preview(cfg, rotor_angle_deg=ang), angles)
        )

    assert len(previews) == len(angles)
    for ang, preview in zip(angles, previews):
        assert preview["mesh_qa"]["status"] == "pass"
        assert preview["mesh_qa"]["connected_components"] == 1
        assert preview["mesh_qa"]["min_triangle_quality"] > 0.5
        art = preview["solve_mesh_artifact"]
        assert art["rotor_angle_mech_deg"] == pytest.approx(ang)
        assert art["mesh"]["info"]["mesh_source_detail"] == "geometry_ir_magnetomesh"
        assert art["mesh"]["sector_edge_pairs"]


# Weighted-stress torque [N·m] at rotor angle 0 from finer reference meshes
# with 12 layers in the gap. Use the same regression targets for both meshers.
CONVERGED_TORQUE_NM = {
    SPM_8P12S_FIXTURE: 2.21693,
    IPM_VSHAPE_FIXTURE: 2.88341,
    PRIUS_FIXTURE: 380.7815,
    OUTRUNNER_FIXTURE: -0.0453498,
}


@pytest.mark.weekly
@pytest.mark.parametrize(
    ("fixture", "symmetry"),
    [
        (SPM_8P12S_FIXTURE, "full"),
        (SPM_8P12S_FIXTURE, "auto"),
        (IPM_VSHAPE_FIXTURE, "full"),
        (IPM_VSHAPE_FIXTURE, "auto"),
        (PRIUS_FIXTURE, "auto"),
        (OUTRUNNER_FIXTURE, "full"),
        (OUTRUNNER_FIXTURE, "auto"),
    ],
)
def test_magnetomesh_reaches_the_converged_torque(monkeypatch: pytest.MonkeyPatch, fixture: Path, symmetry: str) -> None:
    cfg_mm = _load_config(fixture, symmetry=symmetry, mesh_density="normal")
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    mm_prev = run_gmsh_mesh_preview(cfg_mm, rotor_angle_deg=0.0)
    mm_rep = run_magneto2d_report(
        cfg_mm,
        sweep=False,
        rotor_angle_deg=0.0,
        solve_mesh_artifact=mm_prev["solve_mesh_artifact"],
    )

    assert mm_prev["mesh_qa"]["status"] == "pass"
    assert mm_prev["mesh_qa"]["connected_components"] == 1
    assert mm_prev["mesh_qa"]["max_region_area_delta_pct"] < 1.0

    torque = mm_rep["results"]["torque_weighted_stress_nm"]
    assert torque == pytest.approx(CONVERGED_TORQUE_NM[fixture], rel=5e-3)
    # The V-shape contour integral is more sensitive to mesh resolution at Normal.
    contour_limit = 4e-2 if fixture == IPM_VSHAPE_FIXTURE else 1e-2
    assert mm_rep["results"]["torque_nm"] == pytest.approx(CONVERGED_TORQUE_NM[fixture], rel=contour_limit)


def _magnet_option_config(option: str | None, *, mesher: str = "gmsh") -> MotorConfig:
    data = json.loads(SPM_4P12S_FIXTURE.read_text(encoding="utf-8"))
    data["rotor"].update(MAGNET_OPTIONS.get(option, {}))
    data["solve_params"].update(mesher=mesher, rotor_rotation_model="remesh_per_step", mesh_density="normal")
    return MotorConfig.model_validate(data)


@pytest.mark.weekly
@pytest.mark.parametrize("option", MAGNET_OPTIONS)
@pytest.mark.parametrize("chosen_by", ["design", "environment"])
def test_magnet_options_match_gmsh(monkeypatch: pytest.MonkeyPatch, option: str, chosen_by: str) -> None:
    """A magnet option must change the solved motor as it does with Gmsh, not be dropped."""
    if not GMSH_AVAILABLE:
        pytest.skip("Gmsh not installed for reference comparison")
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_MESHER", raising=False)

    def solved(config: MotorConfig) -> tuple[float, list[float]]:
        # Off the pole axis, where the direction inside the magnets matters most.
        artifact = run_gmsh_mesh_preview(config, rotor_angle_deg=11.0)["solve_mesh_artifact"]
        found = run_magneto2d_report(config, sweep=False, rotor_angle_deg=11.0, solve_mesh_artifact=artifact)["results"]
        # The contour torque: at one position the weighted-stress torque also moves with the mesh
        # itself, for either mesher, and the two meshers agree once it is refined.
        return found["torque_nm"], [found[f"flux_linkage_{phase}_wb"] for phase in "abc"]

    plain_torque, plain_flux = solved(_magnet_option_config(None))
    gmsh_torque, gmsh_flux = solved(_magnet_option_config(option))
    if chosen_by == "environment":
        monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    config = _magnet_option_config(option, mesher="magnetomesh" if chosen_by == "design" else "gmsh")
    config.solve_params.mesh_density = "fine"  # about as many elements as Gmsh's Normal here
    assert effective_mesh_generator(config) == "magnetomesh"
    assert get_magneto2d_support_error(config) is None
    torque, flux = solved(config)

    assert torque == pytest.approx(gmsh_torque, rel=2e-3)
    assert flux == pytest.approx(gmsh_flux, abs=2e-3 * max(map(abs, gmsh_flux)))
    # The option itself moves the answer by far more than the meshers differ.
    moved = max(abs(gmsh_torque / plain_torque - 1.0), max(abs(a - b) for a, b in zip(gmsh_flux, plain_flux)) / max(map(abs, plain_flux)))
    assert moved > 6e-3


@pytest.mark.parametrize("option", MAGNET_OPTIONS)
def test_magnet_options_still_need_a_mesh_at_each_position(monkeypatch: pytest.MonkeyPatch, option: str) -> None:
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    config = _magnet_option_config(option, mesher="magnetomesh")
    assert get_magneto2d_support_error(config) is None
    config.solve_params.rotor_rotation_model = "fixed_mesh"
    assert "MagnetoMesh and rotor_rotation_model='remesh_per_step'" in get_magneto2d_support_error(config)


def test_magnetomesh_never_claims_the_sliding_band(monkeypatch: pytest.MonkeyPatch) -> None:
    """Gmsh turns a bread-loaf rotor in a sliding band; MagnetoMesh meshes every position again."""
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_MESHER", raising=False)
    config = _magnet_option_config("bread_loaf")
    assert uses_sliding_airgap(config)
    assert not uses_sliding_airgap(_magnet_option_config("bread_loaf", mesher="magnetomesh"))
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    assert not uses_sliding_airgap(config)
    assert "motion_interface" not in build_mesh_policy_provenance(config)


@pytest.mark.parametrize("symmetry", ["full", "auto"])
def test_solver_program_builds_the_same_mesh_as_the_library(monkeypatch: pytest.MonkeyPatch, symmetry: str) -> None:
    """An installed coilEM has no mesher library; the solver program then builds the mesh."""
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry=symmetry, mesh_density="coarse")

    def mesh() -> tuple[str, dict]:
        preview = run_gmsh_mesh_preview(cfg, rotor_angle_deg=7.5)
        return json.dumps(preview["solve_mesh_artifact"], sort_keys=True), preview["mesh_qa"]

    with_library, library_qa = mesh()
    monkeypatch.setattr(magnetomesh_native, "_load_cdylib", lambda: None)
    without_library, program_qa = mesh()
    assert program_qa["status"] == library_qa["status"] == "pass"
    assert without_library == with_library


def test_solver_program_meshes_a_plain_drawing_like_the_library(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drawings without a motor, such as a lesson's, must also mesh in an installed coilEM."""
    corners = [(-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0), (-5.0, 0.0), (5.0, 0.0)]
    drawing = {
        "points": [{"id": tag, "x": x, "y": y} for tag, (x, y) in enumerate([*corners, (0.0, 0.0)], 1)],
        "curves": [
            *({"id": side, "kind": "line", "start": side, "end": side % 4 + 1} for side in range(1, 5)),
            {"id": 5, "kind": "arc", "start": 5, "end": 6, "center": 7},
            {"id": 6, "kind": "arc", "start": 6, "end": 5, "center": 7},
        ],
        "loops": [{"id": 1, "curves": [1, 2, 3, 4]}, {"id": 2, "curves": [5, 6]}],
        "surfaces": [{"id": 1, "loops": [1, 2]}, {"id": 2, "loops": [2]}],
        "options": {"size_max": 3.0},
    }

    def mesh() -> dict:
        made = magnetomesh_native.generate_raw_mesh_native(drawing)
        return {key: value for key, value in made.items() if key != "stats"}

    with_library = mesh()
    monkeypatch.setattr(magnetomesh_native, "_load_cdylib", lambda: None)
    assert mesh() == with_library
    assert set(with_library["triangle_surface"]) == {1, 2}

    drawing["curves"][0]["end"] = 99
    with pytest.raises(RuntimeError, match="--mesh-drawing failed"):
        magnetomesh_native.generate_raw_mesh_native(drawing)


def test_solver_program_saves_the_mesh_it_solved(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import subprocess

    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="coarse")
    config, request, saved, report = (tmp_path / f"{name}.json" for name in ("config", "request", "saved", "report"))
    config.write_text(cfg.model_dump_json(), encoding="utf-8")
    request.write_text(json.dumps(build_magnetomesh_ir_request(cfg, rotor_angle_deg=0.0)), encoding="utf-8")
    subprocess.run(
        [str(magneto2d_adapter.ensure_magneto2d_binary()), str(config), "-o", str(report),
         "--mesh-request", str(request), "--save-mesh", str(saved)],
        check=True, capture_output=True, timeout=120,
    )
    assert json.loads(saved.read_text(encoding="utf-8"))["solve_mesh_artifact"]["mesh"]["triangles"]


def test_a_mesher_change_rebuilds_the_solver(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The solver compiles the mesher in, so a newer mesher source makes its program stale."""
    for crate in ("magneto2d", "magnetomesh"):
        (tmp_path / crate / "src").mkdir(parents=True)
        for name in ("Cargo.toml", "src/lib.rs"):
            (tmp_path / crate / name).write_text("")
            os.utime(tmp_path / crate / name, (100, 100))
    monkeypatch.setattr(magneto2d_adapter, "MAGNETO2D_MANIFEST", tmp_path / "magneto2d/Cargo.toml")
    monkeypatch.setattr(magneto2d_adapter, "MAGNETOMESH_MANIFEST", tmp_path / "magnetomesh/Cargo.toml")
    assert magneto2d_adapter._latest_magneto2d_source_mtime() == 100
    os.utime(tmp_path / "magnetomesh/src/lib.rs", (200, 200))
    assert magneto2d_adapter._latest_magneto2d_source_mtime() == 200


def _edge_lengths_mm(preview: dict) -> dict[str, np.ndarray]:
    """The longest edge of every element, for each part of the motor."""
    corners = np.asarray(preview["nodes_mm"])[np.asarray(preview["triangles"])]
    longest = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2).max(axis=1)
    regions = np.asarray(preview["element_region_ids"])
    return {part: longest[np.char.startswith(regions, part)]
            for part in ("airgap", "stator_tooth", "magnet", "rotor_core", "stator_yoke")}


def test_rotor_loss_mesh_and_corner_refinement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")

    cfg_base = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="normal")
    base_prev = run_gmsh_mesh_preview(cfg_base, rotor_angle_deg=0.0, rotor_loss_mesh=False)
    rloss_prev = run_gmsh_mesh_preview(cfg_base, rotor_angle_deg=0.0, rotor_loss_mesh=True)
    assert rloss_prev["mesh_qa"]["status"] == "pass"
    assert len(rloss_prev["triangles"]) > len(base_prev["triangles"])

    # In the mesh itself, the usual element of the gap, the teeth and the magnets is half as long. The big ones of the bulk stay.
    base_mm, rloss_mm = _edge_lengths_mm(base_prev), _edge_lengths_mm(rloss_prev)
    for part in ("airgap", "stator_tooth", "magnet"):
        assert 0.4 < np.median(rloss_mm[part]) / np.median(base_mm[part]) < 0.6, part
    for part in ("rotor_core", "stator_yoke"):
        assert np.percentile(rloss_mm[part], 99) > 0.85 * np.percentile(base_mm[part], 99), part

    cfg_cr = _load_config(SPM_8P12S_FIXTURE, symmetry="full", mesh_density="normal")
    cfg_cr.solve_params.corner_refinement = True
    cr_prev = run_gmsh_mesh_preview(cfg_cr, rotor_angle_deg=0.0)
    assert cr_prev["mesh_qa"]["status"] == "pass"
    assert cr_prev["mesh_qa"]["min_triangle_quality"] > 0.15


@pytest.mark.weekly
@pytest.mark.parametrize("path", [STARTER_FIXTURE, FLAT_IPM_LOSS_FIXTURE], ids=["starter", "flat_ipm"])
def test_the_rotor_loss_mesh_keeps_the_exact_dimensions_and_turns(path: Path) -> None:
    """The mesher's JSON reader changes the last digit of a dimension of both motors."""
    cfg = _load_config(path, symmetry="full")
    cfg.solve_params.mesher = "magnetomesh"
    cfg.solve_params.corner_refinement = False
    artifact = run_gmsh_mesh_preview(cfg, rotor_angle_deg=0.0, rotor_loss_mesh=True)["solve_mesh_artifact"]
    assert artifact["mesh"]["info"]["mesher"] == "magnetomesh"

    exact = build_topology_provenance(cfg)
    assert artifact["topology_provenance"] == exact
    assert artifact["mesh"]["info"]["topology_provenance"] == exact
    assert artifact["physics_contract"]["provenance"]["topology_provenance"] == exact

    turned = FixedMaterialRotorMesh(artifact).at_angle(cfg, -0.9375)
    assert turned["rotor_angle_mech_deg"] == -0.9375


def test_direct_mesh_request_single_and_batch_solve(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="normal")

    # Single-angle direct --mesh-request (no Python mesh JSON round-trip)
    direct_rep = run_magneto2d_report(cfg, sweep=False, rotor_angle_deg=0.0)

    # Compare against pre-built cdylib artifact
    prev = run_gmsh_mesh_preview(cfg, rotor_angle_deg=0.0)
    art_rep = run_magneto2d_report(
        cfg,
        sweep=False,
        rotor_angle_deg=0.0,
        solve_mesh_artifact=prev["solve_mesh_artifact"],
    )
    assert direct_rep["results"]["torque_nm"] == pytest.approx(art_rep["results"]["torque_nm"], rel=1e-9)
    assert direct_rep["results"]["torque_weighted_stress_nm"] == pytest.approx(
        art_rep["results"]["torque_weighted_stress_nm"], rel=1e-9
    )

    # Batch solve with embedded mesh_request jobs (parallel in-memory Rust mesh + solve)
    angles = [0.0, 2.5, 5.0]
    batch_jobs = [
        {
            "rotor_angle_deg": ang,
            "mesh_request": build_magnetomesh_ir_request(cfg, rotor_angle_deg=ang),
        }
        for ang in angles
    ]
    batch_reports = run_magneto2d_batch_reports(cfg, batch_jobs, keep_first_field_plot=True)
    assert len(batch_reports) == len(angles)
    assert batch_reports[0]["results"]["torque_nm"] == pytest.approx(
        direct_rep["results"]["torque_nm"], rel=1e-9
    )


@pytest.mark.weekly
def test_magnetomesh_full_sweep_matches_gmsh(monkeypatch: pytest.MonkeyPatch) -> None:
    if not GMSH_AVAILABLE:
        pytest.skip("Gmsh not installed for reference comparison")

    # Avoid ProcessPoolExecutor semaphore errors inside restricted sandboxes for the Gmsh baseline.
    monkeypatch.setenv("COILEM_MAGNETO2D_ALLOW_PY_PROCESS_POOL", "0")

    def _run_sweep(mesher: str, mesh_density: str):
        monkeypatch.setenv("COILEM_MESHER", mesher)
        cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density=mesh_density)
        cfg.solve_params.rotor_step_deg = 30.0
        cfg.solve_params.rotor_sweep_range_deg = 120.0
        cfg.solve_options.cogging_torque = False
        cfg.solve_options.losses_efficiency = False
        cfg.solve_options.back_emf = False
        cfg.solve_options.thd_analysis = False
        cfg.solve_options.flux_density = False
        return Magneto2DSolver().solve(cfg)

    # Use the finer Gmsh mesh as the reference for this sector.
    gmsh_res = _run_sweep("gmsh", "very_fine")
    mm_res = _run_sweep("magnetomesh", "normal")

    g_tq = gmsh_res.summary.avg_torque_Nm
    m_tq = mm_res.summary.avg_torque_Nm
    assert g_tq is not None and m_tq is not None
    assert abs(m_tq - g_tq) / max(abs(g_tq), 1e-6) * 100.0 < 0.5
    assert mm_res.solve_metadata.mesher == "magnetomesh"
    assert mm_res.solve_metadata.mesh_source_detail == "geometry_ir_magnetomesh"


@pytest.mark.parametrize(
    ("fixture", "rotor_angle_deg"),
    [
        ("bldc_spm_14p12s_high_pole_native-standard.json", -3.0),
        ("spm_8p24s_distributed_femm_validation__cogging.json", 0.0),
        ("spm_8p24s_distributed_femm_validation__cogging.json", -6.25),
        ("spm_outer_28p24s_multirotor__baseline.json", -10.625),
    ],
)
def test_corners_a_rounding_error_apart_are_one_point(
    monkeypatch: pytest.MonkeyPatch, fixture: str, rotor_angle_deg: float
) -> None:
    """A magnet edge meeting an air-gap corner used to leave a sub-nanometre gap the mesher rejected."""
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    path = next(REPO_ROOT.glob(f"benchmarks/*/fixtures/{fixture}"))
    preview = run_gmsh_mesh_preview(_load_config(path), rotor_angle_deg=rotor_angle_deg)
    assert preview["mesh_qa"]["status"] == "pass"
    assert preview["mesh_qa"]["connected_components"] == 1


HIGH_POLE_FIXTURE = next(REPO_ROOT.glob("benchmarks/*/fixtures/bldc_spm_14p12s_high_pole_native-standard.json"))
HIGH_POLE_COGGING_NM = 0.0667  # the Fine solve of 31 December 2026; Normal gives 0.0676


@pytest.mark.parametrize(
    ("fixture", "radius_mm"),
    [(HIGH_POLE_FIXTURE, 35.5), (IPM_VSHAPE_FIXTURE, None)],
    ids=["mid_gap_circle", "rotor_surface"],
)
def test_no_two_poles_or_slots_meet_a_gap_circle_at_the_same_offset(
    monkeypatch: pytest.MonkeyPatch, fixture: Path, radius_mm: float | None
) -> None:
    """Poles or slots that share an offset make the same mesh error, and the errors add up in the cogging torque."""
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(fixture, symmetry="full", mesh_density="normal")
    radius = radius_mm or cfg.rotor.OD_mm / 2.0
    for rotor_angle_deg in (0.0, 1.7):
        mesh = run_gmsh_mesh_preview(cfg, rotor_angle_deg=rotor_angle_deg)["solve_mesh_artifact"]["mesh"]
        on_circle = [(x, y) for x, y in mesh["nodes"] if abs(math.hypot(x, y) - radius) < 1e-6]
        assert len(on_circle) > 100
        assert math.gcd(len(on_circle), cfg.rotor.pole_count) == 1
        assert math.gcd(len(on_circle), cfg.stator.slot_count) == 1
        if radius_mm is not None:
            angles = sorted(math.atan2(y, x) for x, y in on_circle)
            steps = [b - a for a, b in zip(angles, angles[1:])]
            assert max(steps) == pytest.approx(min(steps), rel=1e-4)


def _high_pole_cogging(monkeypatch: pytest.MonkeyPatch, mesh_density: str) -> float:
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(HIGH_POLE_FIXTURE, mesh_density=mesh_density)
    cfg.solve_params.current_amplitude_A = 0.0
    cfg.solve_params.nonlinear_solver = "newton"
    cfg.solve_options = cfg.solve_options.model_copy(
        # With the losses on, this would also solve 96 loaded positions.
        update={"torque_sweep": False, "back_emf": False, "thd_analysis": False, "losses_efficiency": False, "cogging_torque": True}
    )
    # Drawing the field of every position takes longer than solving them all.
    return Magneto2DSolver(visual_outputs=False).solve(cfg).summary.cogging.peak_to_peak_Nm


# All 14 poles used to share one offset to the mid-gap circle, which overstated the cogging torque. The finer meshes
# hardly show that any more; at Coarse it still adds 16 %. Each mesh level has a test of its own, so that CI can run
# them side by side. Their limits keep any two within 15 % of each other.
def test_cogging_of_a_high_pole_motor_is_not_mesh_noise_at_coarse(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _high_pole_cogging(monkeypatch, "coarse") == pytest.approx(HIGH_POLE_COGGING_NM, rel=0.07)


@pytest.mark.weekly
def test_cogging_of_a_high_pole_motor_is_not_mesh_noise_at_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _high_pole_cogging(monkeypatch, "normal") == pytest.approx(HIGH_POLE_COGGING_NM, rel=0.07)


@pytest.mark.weekly
def test_cogging_of_a_high_pole_motor_is_not_mesh_noise_at_fine(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _high_pole_cogging(monkeypatch, "fine") == pytest.approx(HIGH_POLE_COGGING_NM, rel=0.07)


def test_worker_process_builds_the_same_meshes_as_a_worker_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    """Meshes and evidence do not depend on the worker kind or on its share of the cores."""
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="full", mesh_density="coarse")
    derived = [(37.5, True, True), (67.5, True, False)]
    in_thread = solver._prepare_magnetomesh_group_in_thread(cfg, 7.5, (True, False), derived, mesh_threads=1)
    payload = cfg.model_dump(mode="json")

    with solver.gmsh_mesh_process_pool(2) as pool:
        groups = [
            pool.submit(
                solver._prepare_gmsh_mesh_group_in_subprocess, payload, 7.5, (True, False), derived,
                magnetomesh_threads=threads,
            )
            for threads in (1, 4)
        ]
        in_processes = [group.result(timeout=60) for group in groups]

    def exact(group: dict) -> str:
        # Generation times differ; -0.0 and 0.0 must not.
        meshes = [(artifact, evidence) for artifact, _ms, evidence in group["derived"]]
        return json.dumps([group["artifact"], group["evidence"], meshes], sort_keys=True)

    assert in_thread["artifact"]["mesh"]["triangles"]
    assert [exact(group) for group in in_processes] == [exact(in_thread)] * 2


def test_sweep_uses_worker_processes_unless_they_are_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hashing meshes in threads queues on the GIL, so threads are only the fallback."""
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    monkeypatch.setenv("COILEM_MAGNETO2D_ANGLE_MESH_CACHE", "0")
    monkeypatch.setenv("COILEM_MAGNETO2D_GMSH_PRODUCER_WORKERS", "2")
    used: list[str] = []
    process_pool, thread_group = solver.gmsh_mesh_process_pool, solver._prepare_magnetomesh_group_in_thread
    monkeypatch.setattr(
        solver, "gmsh_mesh_process_pool", lambda *args, **kw: (used.append("process"), process_pool(*args, **kw))[1]
    )
    monkeypatch.setattr(
        solver,
        "_prepare_magnetomesh_group_in_thread",
        lambda *args, **kw: (used.append("thread"), thread_group(*args, **kw))[1],
    )

    def sweep(processes: str) -> tuple[set[str], float, list[float]]:
        used.clear()
        monkeypatch.setenv("COILEM_MAGNETO2D_ALLOW_MESH_PROCESS_POOL", processes)
        cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="coarse")
        cfg.solve_params.rotor_step_deg = 30.0
        cfg.solve_params.rotor_sweep_range_deg = 120.0
        for option in ("cogging_torque", "losses_efficiency", "back_emf", "thd_analysis", "flux_density"):
            setattr(cfg.solve_options, option, False)
        result = Magneto2DSolver().solve(cfg)
        assert result.solve_metadata.mesher == "magnetomesh"
        return set(used), result.summary.avg_torque_Nm, list(result.torque_waveform.torque_Nm)

    with_processes, with_threads = sweep("1"), sweep("0")
    assert with_processes[0] == {"process"}
    assert with_threads[0] == {"thread"}
    # The meshes are identical; the multithreaded solver's own sums vary in the last digits between runs.
    assert with_processes[1] == pytest.approx(with_threads[1], rel=1e-12)
    assert with_processes[2] == pytest.approx(with_threads[2], rel=1e-12)


def test_public_routes_and_config_mesher_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Selecting solve_params.mesher='magnetomesh' works end-to-end via the public API without env vars."""
    from copy import deepcopy

    from fastapi.testclient import TestClient

    from backend.public_main import app

    monkeypatch.delenv("COILEM_MESHER", raising=False)
    monkeypatch.setenv("COILEM_MAGNETO2D_ALLOW_PY_PROCESS_POOL", "0")
    base_cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="normal")
    base_cfg.solve_params.rotor_rotation_model = "remesh_per_step"
    base_cfg.solve_params.corner_refinement = True
    base_payload = base_cfg.model_dump(mode="json")

    mm_payload = deepcopy(base_payload)
    mm_payload["solve_params"]["mesher"] = "magnetomesh"

    client = TestClient(app, base_url="http://127.0.0.1")

    # 1. Mesh preview via public route with mesher='magnetomesh'
    preview_resp = client.post("/solver/mesh-preview", json=mm_payload)
    assert preview_resp.status_code == 200, preview_resp.text
    preview = preview_resp.json()
    assert preview["mesh_info"]["mesher"] == "magnetomesh"
    assert preview["mesh_info"]["mesh_source_detail"] == "geometry_ir_magnetomesh"
    assert preview["mesh_info"]["corner_refinement"] is True
    assert preview["mesh_info"]["num_triangles"] > 5000
    assert isinstance(preview.get("solve_mesh_key"), str) and preview["solve_mesh_key"]

    # A design that names Gmsh gets the same answers, and a note that MagnetoMesh meshes it.
    monkeypatch.setattr("backend.qualification.evidence_matches_runtime", lambda: False)
    full_gmsh_payload = deepcopy(base_payload)
    full_gmsh_payload["solve_params"]["symmetry"] = "full"
    full_mm_payload = deepcopy(full_gmsh_payload)
    full_mm_payload["solve_params"]["mesher"] = "magnetomesh"

    mm_val_resp = client.post("/solve/validate", json={"config": full_mm_payload, "solver": "magneto2d"})
    assert mm_val_resp.status_code == 200, mm_val_resp.text
    mm_val = mm_val_resp.json()
    assert mm_val["valid"] is True
    assert mm_val["qualification"]["status"] == "experimental"
    assert mm_val["qualification"]["reason"] == BUILD_NOT_PUBLICLY_QUALIFIED_REASON

    gmsh_val_resp = client.post("/solve/validate", json={"config": full_gmsh_payload, "solver": "magneto2d"})
    assert gmsh_val_resp.status_code == 200, gmsh_val_resp.text
    gmsh_val = gmsh_val_resp.json()
    assert gmsh_val["qualification"]["reason"] == BUILD_NOT_PUBLICLY_QUALIFIED_REASON
    assert mm_val["estimated_solve_time_s"] == gmsh_val["estimated_solve_time_s"]
    assert GMSH_DESIGN_NOTE in gmsh_val["input_notes"] and GMSH_DESIGN_NOTE not in mm_val["input_notes"]

    # 3. Unknown mesher is rejected with field='solve_params.mesher'
    bad_payload = deepcopy(base_payload)
    bad_payload["solve_params"]["mesher"] = "spade"
    bad_resp = client.post("/solver/mesh-preview", json=bad_payload)
    assert bad_resp.status_code == 400
    assert bad_resp.json()["detail"]["field"] == "solve_params.mesher"

    # 4. Direct MotorConfig solve with mesher='magnetomesh' (no COILEM_MESHER env var)
    mm_cfg = _load_config(SPM_8P12S_FIXTURE, symmetry="auto", mesh_density="coarse")
    mm_cfg.solve_params.mesher = "magnetomesh"
    mm_cfg.solve_params.rotor_step_deg = 30.0
    mm_cfg.solve_params.rotor_sweep_range_deg = 60.0
    mm_cfg.solve_options.cogging_torque = False
    mm_cfg.solve_options.losses_efficiency = False
    mm_cfg.solve_options.back_emf = False
    mm_cfg.solve_options.thd_analysis = False
    mm_cfg.solve_options.flux_density = False
    res = Magneto2DSolver().solve(mm_cfg)
    assert res.solve_metadata.mesher == "magnetomesh"
    assert res.solve_metadata.mesh_source_detail == "geometry_ir_magnetomesh"
    assert res.summary.avg_torque_Nm is not None and res.summary.avg_torque_Nm > 1.5

