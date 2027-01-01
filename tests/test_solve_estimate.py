"""The run-time estimate covers measured runs and follows the planned work."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import solve_estimate
from backend.flux_linkage_map import MapStore, map_grid
from backend.magneto2d_adapter import cache_magneto2d_solve_mesh
from backend.models import MotorConfig
from backend.models.config import TorqueSpeedAnalysisConfig
from backend.models.performance import FluxLinkageMapPoint, dq_currents
from backend.public_main import app
from backend.solve_estimate import estimate_map, estimate_solve, planned_work, prepared_mesh_elements

CALIBRATION = json.loads(Path("tests/fixtures/solve_time_calibration.json").read_text(encoding="utf-8"))
# The UI's plan buttons (frontend/src/public/solvePlan.ts and App.tsx asPublicConfig).
PLAN_SETTINGS = {
    "quick": ("coarse", False),
    "standard": ("normal", True),
    "fine": ("fine", True),
}


def _planned(design: str, plan: str) -> MotorConfig:
    config = deepcopy(CALIBRATION["designs"][design])
    mesh_density, thd_analysis = PLAN_SETTINGS[plan]
    config["solve_params"].update(solve_quality=plan, mesh_density=mesh_density)
    config["solve_options"].update(thd_analysis=thd_analysis, cogging_torque=False)
    return MotorConfig.model_validate(config)


@pytest.fixture(autouse=True)
def _reference_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    # Calibrated with eight mesh producers; keep the test independent of this host.
    monkeypatch.setattr(solve_estimate, "mesh_workers", lambda jobs: min(8, jobs))


# Runs of a plan that has since changed measured different work (#58).
CURRENT_RUNS = [run for run in CALIBRATION["runs"] if "superseded_by" not in run]


@pytest.mark.parametrize("run", CURRENT_RUNS, ids=lambda run: f"{run['design']}-{run['plan']}")
def test_measured_runs_fall_inside_the_estimated_range(run: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    # Gmsh meshed these runs. With its meshing time, the planned work and every other part of the estimate must cover them.
    monkeypatch.setattr(solve_estimate, "_MAGNETOMESH_FACTOR", 1.0)
    estimate = estimate_solve(_planned(run["design"], run["plan"]), mesh_elements=run["mesh_elements"])
    assert estimate.low_s <= run["measured_s"] <= estimate.high_s, (estimate, run["measured_s"])


def _map_settings(preset: str, peak_current_A: float = 40.0) -> TorqueSpeedAnalysisConfig:
    return TorqueSpeedAnalysisConfig.model_validate(
        {"preset": preset, "limits": {"dc_bus_V": 48, "peak_current_A": peak_current_A, "max_speed_rpm": 4800}}
    )


@pytest.mark.parametrize("timed", CALIBRATION["maps"], ids=lambda timed: f"{timed['design']}-{timed['preset']}")
def test_measured_maps_fall_inside_the_estimated_range(timed: dict) -> None:
    estimate = estimate_map(_map_settings(timed["preset"]), mesh_elements=timed["mesh_elements"])
    assert (estimate.solves, estimate.positions_per_point) == (timed["solves"], timed["positions_per_point"])
    assert estimate.low_s <= timed["map_s"] <= estimate.high_s, (estimate, timed["map_s"])


def test_a_map_estimate_adds_the_rotor_positions_of_nine_points_only() -> None:
    settings = _map_settings("preview")
    plain = estimate_map(settings, mesh_elements=14000)
    rotor = estimate_map(settings, mesh_elements=14000, rotor_positions=65)
    assert (rotor.solves, rotor.positions_per_point) == (plain.solves, plain.positions_per_point)
    assert (rotor.rotor_loss_points, rotor.rotor_loss_points_remaining, rotor.rotor_loss_positions_per_point) == (9, 9, 65)
    assert (plain.rotor_loss_points, plain.rotor_loss_points_remaining, plain.rotor_loss_positions_per_point) == (0, 0, 0)
    twice = estimate_map(settings, mesh_elements=14000, rotor_positions=130)
    assert plain.seconds < rotor.seconds < twice.seconds


def test_a_map_estimate_counts_only_the_points_still_to_solve(tmp_path: Path) -> None:
    settings = _map_settings("preview")
    store = MapStore(tmp_path, "scope-key-for-this-test")
    fresh = estimate_map(settings, mesh_elements=14000, store=store)
    assert fresh.solves == fresh.solves_remaining == 29
    currents, gammas = map_grid(40.0, "preview")
    # A cancelled map keeps its finished points: the zero point and four at the first current.
    for current, gamma in [(0.0, gammas[0]), *((currents[1], gamma) for gamma in gammas[:4])]:
        i_d, i_q = dq_currents(current, gamma)
        store.save(FluxLinkageMapPoint(current_peak_A=current, gamma_deg=gamma, i_d_A=i_d, i_q_A=i_q, status="ok",
                                       avg_torque_Nm=1.0, lambda_d_Wb=0.01, lambda_q_Wb=0.0))
    resumed = estimate_map(settings, mesh_elements=14000, store=store)
    assert resumed.solves_remaining == 24
    assert resumed.seconds == pytest.approx(fresh.seconds * 24 / 29)


def test_planned_work_counts_meshes_after_slot_pitch_reuse() -> None:
    # Preview's Back-EMF grid has Standard's 48 angles (#58). Its 8 loaded
    # positions between them get mesh-only jobs at the congruent angles a full
    # cycle at their step meshes for them, so they keep those meshes. 12 slots
    # let angles a slot pitch apart share a mesh; 27 slots with 24 poles share none.
    preview = _planned("spm_8p12s", "quick")
    assert planned_work(preview) == {"loaded": 17, "no_load": 48, "mesh_jobs": 64, "base_meshes": 24}
    # The public solve route streams PM-only frames, so those 8 are solved no-load too.
    streamed = preview.model_copy(
        update={"solve_params": preview.solve_params.model_copy(update={"stream_noload_field_lines": True})}
    )
    assert planned_work(streamed)["no_load"] == 56
    assert planned_work(_planned("spm_24p", "quick"))["base_meshes"] == 52
    assert planned_work(_planned("spm_8p12s", "standard")) == {"loaded": 48, "no_load": 48, "mesh_jobs": 48, "base_meshes": 16}


@pytest.mark.parametrize("design", sorted(CALIBRATION["designs"]))
def test_preview_is_estimated_faster_than_standard(design: str) -> None:
    preview = estimate_solve(_planned(design, "quick"))
    standard = estimate_solve(_planned(design, "standard"))
    # Even its pessimistic end stays below Standard's estimate, as measured (#58).
    assert preview.high_s < standard.seconds


def test_fewer_mesh_workers_lengthen_the_estimate(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _planned("spm_8p12s", "standard")
    eight = estimate_solve(config, mesh_elements=30000)
    monkeypatch.setattr(solve_estimate, "mesh_workers", lambda jobs: min(2, jobs))
    two = estimate_solve(config, mesh_elements=30000)
    assert two.seconds > eight.seconds * 1.05


def test_prepared_mesh_supplies_the_element_count() -> None:
    config = _planned("spm_8p12s", "quick")
    assert prepared_mesh_elements(None, config) is None
    assert prepared_mesh_elements("unknown", config) is None
    key = cache_magneto2d_solve_mesh(config, {"mesh": {"nodes": [[0, 0], [1, 0], [0, 1]], "triangles": [[0, 1, 2]] * 1234}})
    assert prepared_mesh_elements(key, config) == 1234
    assert estimate_solve(config, mesh_elements=1234).mesh_elements_source == "prepared_mesh"
    assert estimate_solve(config).mesh_elements_source == "estimate"


SPM_4P12S = "benchmarks/abcd-v1.9/fixtures/spm_4p12s_simple__baseline__native.json"


def _fixture(path: str, **solve_params) -> MotorConfig:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    raw["solve_params"].update(solve_params)
    return MotorConfig.model_validate(raw)


def test_a_sector_solve_is_estimated_from_the_sector_without_a_prepared_mesh() -> None:
    full = _fixture(SPM_4P12S, mesh_density="coarse")
    sector = _fixture(SPM_4P12S, mesh_density="coarse", symmetry="auto")
    assert solve_estimate.sector_repeats(full) == 1
    assert solve_estimate.sector_repeats(sector) == 4
    full_estimate, sector_estimate = estimate_solve(full), estimate_solve(sector)
    assert sector_estimate.mesh_elements == round(full_estimate.mesh_elements / 4)
    assert sector_estimate.seconds < full_estimate.seconds
    # The planned meshes and field solves do not change.
    assert (sector_estimate.base_meshes, sector_estimate.field_solves) == (full_estimate.base_meshes, full_estimate.field_solves)


def test_a_prepared_sector_mesh_counts_the_solved_sector_not_the_drawn_motor() -> None:
    from backend.magneto2d_adapter import run_magneto2d_mesh_preview

    config = _fixture(SPM_4P12S, mesher="magnetomesh", mesh_density="coarse", symmetry="auto")
    preview = run_magneto2d_mesh_preview(config, rotor_angle_deg=0.0)
    solved = preview["mesh_info"]["num_triangles"]
    assert len(preview["triangles"]) == 4 * solved
    assert prepared_mesh_elements(preview["solve_mesh_key"], config) == solved
    # The full-motor request does not pick up the sector mesh.
    assert prepared_mesh_elements(preview["solve_mesh_key"], _fixture(SPM_4P12S, mesher="magnetomesh", mesh_density="coarse")) is None


def test_validate_returns_a_range() -> None:
    config = _planned("spm_8p12s", "standard").model_dump(mode="json")
    response = TestClient(app, base_url="http://127.0.0.1").post("/solve/validate", json=config)
    assert response.status_code == 200, response.text
    body = response.json()
    low, high = body["estimated_solve_time_range_s"]
    assert low < body["estimated_solve_time_s"] < high
    assert body["estimated_mesh_elements_source"] == "estimate"


@pytest.mark.parametrize("named", ["gmsh", "magnetomesh"])
def test_each_mesh_level_has_its_own_element_guess(named: str) -> None:
    config = _planned(next(iter(CALIBRATION["designs"])), "fine")
    config.solve_params.mesher = named
    guesses = []
    for density in ("coarse", "normal", "fine", "very_fine"):
        config.solve_params.mesh_density = density
        guesses.append(solve_estimate.heuristic_mesh_elements(config))
    assert guesses == sorted(set(guesses)) and guesses[2] > 3 * guesses[0]
