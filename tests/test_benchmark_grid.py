"""Benchmark 2.0: each motor at named operating points, one solve per cell, every value reported."""

from __future__ import annotations

import argparse
import copy
import itertools
import json
import shutil
from pathlib import Path

import pytest

from backend.benchmark_suite import command, design, grid, grid_pdf, grid_picture, grid_run, grid_worker
from backend.benchmark_suite.contract import SPEC, canonical
from backend.benchmark_suite.grid_times import SECONDS
from backend.benchmark_suite.references import load_suite
from tools import verify_snapshot
from tools.release import fixture_changes as fc
from tools.release import fixture_results as fr

REPO_ROOT = Path(__file__).resolve().parents[1]
GEOMETRY = ("topology", "rotor_layout", "stator", "rotor", "winding", "materials")
OPERATING_KEYS = {"current_amplitude_A", "current_angle_deg", "magnet_temperature_C"}
SWEEP_KEYS = {"rotor_step_deg", "rotor_sweep_range_deg"}
OPEN_CIRCUIT_KEYS = OPERATING_KEYS | {"corner_refinement", "mesh_density", "current_amplitude_convention", *grid.SIX_STEP_KEYS}
IDENTITY = {
    "installation": "source", "commit": "a" * 40, "dirty": False, "source_sha256": "c" * 64, "binary_sha256": "d" * 64,
    "python": "3.12.13", "platform": "macOS-27.2-arm64-arm-64bit", "machine": "arm64",
    "dependencies": {"gmsh": "4.15.2", "meshio": "5.3.5"}, "harness_version": "1.12.0", "protocol_version": "1.10.0",
    "source_files": {}, "geometry_drawing": {"builders": "shared", "grid_decimals": 9},
}


@pytest.fixture(scope="module")
def spec():
    return load_suite(SPEC)


@pytest.fixture(scope="module")
def cells(spec):
    return grid.cells(spec)


@pytest.fixture(scope="module")
def plan(spec):
    return grid_run.plan(spec)


def _changed(config, fixture, section):
    return {key for key in set(config[section]) | set(fixture[section]) if config[section].get(key) != fixture[section].get(key)}


def _resolved_motor(config):
    from backend.models import MotorConfig

    resolved = MotorConfig.model_validate(config).model_dump(mode="json")
    return canonical({key: resolved.get(key) for key in GEOMETRY})


def test_a_cell_is_its_fixture_with_only_the_operating_point_sweep_and_mesher_changed(spec, cells) -> None:
    assert len({cell["id"] for cell in cells}) == len(cells)
    for cell in cells:
        fixture = grid.fixture(spec, cell["fixture_case"])
        assert {key: cell["config"].get(key) for key in GEOMETRY} == {key: fixture.get(key) for key in GEOMETRY}, cell["id"]
        allowed = set() if cell["point"] == "six_step" else OPEN_CIRCUIT_KEYS if cell["point"] == "open_circuit" else OPERATING_KEYS | SWEEP_KEYS
        if cell["config"]["winding"]["type"] != "concentrated":
            allowed = allowed | {"mesh_density"}  # for now a distributed winding needs the very fine mesh
        assert cell["config"]["solve_params"]["mesher"] == "magnetomesh", cell["id"]
        assert _changed(cell["config"], fixture, "solve_params") <= allowed | {"mesher"}, cell["id"]
        assert cell["config_sha256"] == canonical(cell["config"])
        assert cell["id"] == f"{cell['motor']}@{cell['point']}" and cell["point"] in grid.POINTS


def test_a_distributed_winding_is_on_the_very_fine_mesh_in_every_cell_and_a_report_says_so(cells) -> None:
    rows = [{"motor": cell["motor"], "operating_point": grid.operating_point(cell["config"])} for cell in cells]
    fine = {row["motor"] for row in rows if row["operating_point"]["mesh"].startswith("very fine")}
    assert fine == {cell["motor"] for cell in cells if cell["config"]["winding"]["type"] != "concentrated"} and len(fine) == 4
    assert grid.distributed_note(rows) == [grid.DISTRIBUTED_NOTE]
    # Results measured before the loaded cells moved to that mesh do not carry the note, and neither do cells without such a motor.
    earlier = [dict(row, operating_point=dict(row["operating_point"])) for row in rows]
    next(row for row in earlier if row["operating_point"]["mesh"] == "very fine")["operating_point"]["mesh"] = "normal"
    assert grid.distributed_note(earlier) == []
    assert grid.distributed_note([row for row in rows if row["motor"] not in fine]) == []


def test_the_operating_points_apply_what_their_names_say(spec, cells) -> None:
    by_id = {cell["id"]: cell for cell in cells}
    rated = by_id["ipm_flat_8p12s_fsae@rated"]["config"]["solve_params"]
    for point, expected in (("angle_30", {"current_angle_deg": 30.0}), ("angle_60", {"current_angle_deg": 60.0}),
                            ("double_current", {"current_amplitude_A": 2 * rated["current_amplitude_A"]}),
                            ("magnet_100C", {"magnet_temperature_C": 100.0})):
        params = by_id[f"ipm_flat_8p12s_fsae@{point}"]["config"]["solve_params"]
        assert {key: value for key, value in params.items() if rated.get(key) != value} == expected
    for cell in cells:
        params, options = cell["config"]["solve_params"], cell["config"]["solve_options"]
        if cell["point"] == "open_circuit":
            assert params["current_amplitude_A"] == 0.0 and params["corner_refinement"] is True
            assert not params.get("excitation_mode")
            assert (options["back_emf"], options["cogging_torque"], options["thd_analysis"], options["torque_sweep"]) == (True, True, True, False)
            assert (params["mesh_density"] == "very_fine") == (cell["config"]["winding"]["type"] != "concentrated")
        elif cell["point"] == "six_step":
            fixture = grid.fixture(spec, grid.SIX_STEP_CASES[cell["motor"]])
            assert cell["config"] == {**fixture, "solve_params": {**fixture["solve_params"], "mesher": "magnetomesh"}}
        else:
            assert params["current_amplitude_A"] > 0 and params["torque_method"] == "weighted_stress"
            # For now a distributed winding needs the very fine mesh under load too; any other motor keeps its fixture's mesh.
            base = grid.fixture(spec, cell["fixture_case"])["solve_params"]["mesh_density"]
            distributed = cell["config"]["winding"]["type"] != "concentrated"
            assert params["mesh_density"] == ("very_fine" if distributed else base)
            assert (options["torque_sweep"], options["back_emf"], options["cogging_torque"]) == (True, False, False)
    # A grid motor's rated point is on the q axis, so its 30 and 60 degree cells are a real change.
    assert all(by_id[f"{motor}@rated"]["config"]["solve_params"]["current_angle_deg"] == 0.0
               for motor, _, points in grid.MOTORS if "angle_30" in points)


def _positions(params):
    span, step = params["rotor_sweep_range_deg"], params["rotor_step_deg"]
    full_cycle = span >= 360.0 - 1e-9
    return [index * step for index in range(round(span / step) + (0 if full_cycle else 1))], full_cycle


def test_a_loaded_sweep_covers_whole_torque_periods_and_no_angle_twice(spec, cells) -> None:
    changed = set()
    for cell in cells:
        if cell["point"] in ("open_circuit", "six_step"):
            continue
        config, params = cell["config"], cell["config"]["solve_params"]
        assert params["solve_quality"] == "custom", cell["id"]
        positions, full_cycle = _positions(params)
        period = grid.torque_period_deg(config)
        assert 360.0 / period == round(360.0 / period), cell["id"]
        # The angles are evenly spaced over whole periods: the next one would repeat the first.
        cover = positions[-1] + params["rotor_step_deg"]
        assert cover / period == pytest.approx(round(cover / period)) and round(cover / period) >= 1, cell["id"]
        assert len({round(angle % 360.0, 9) for angle in positions}) == len(positions), cell["id"]
        steps = round(period / params["rotor_step_deg"], 9)
        if full_cycle:
            fixture = grid.fixture(spec, cell["fixture_case"])["solve_params"]
            assert {key: params[key] for key in SWEEP_KEYS} == {key: fixture[key] for key in SWEEP_KEYS}, cell["id"]
        else:
            changed.add(cell["motor"])
            assert steps == grid.STEPS_PER_PERIOD[config["winding"]["type"]] and cover == pytest.approx(period), cell["id"]
    # The fixtures with a 90 degree sweep: 1.5 periods, its end angle sampled twice.
    assert len(changed) == 16


@pytest.mark.parametrize(("slots", "poles", "period"), [(12, 8, 60.0), (24, 8, 60.0), (48, 8, 60.0), (12, 10, 60.0),
                                                        (27, 30, 60.0), (9, 12, 60.0), (9, 8, 60.0), (8, 6, 180.0),
                                                        (7, 6, 180.0)])
def test_the_torque_period_holds_both_the_current_and_the_slots(slots, poles, period) -> None:
    assert grid.torque_period_deg({"stator": {"slot_count": slots}, "rotor": {"pole_count": poles}}) == period


def test_every_solved_motor_of_the_suite_is_a_motor_once(spec, cells) -> None:
    suite = {_resolved_motor(grid.fixture(spec, case["id"])) for case in spec["cases"]
             if case.get("jobs") and case["id"] != "ornl_prius_2004_ipm"}
    motors = {}
    for cell in cells:
        motors.setdefault(cell["motor"], set()).add(_resolved_motor(cell["config"]))
    assert all(len(found) == 1 for found in motors.values()), "a motor's cells solve one geometry"
    assert {next(iter(found)) for found in motors.values()} == suite
    assert len(motors) == len(suite) == len(grid.MOTORS)


def test_the_grid_motors_hold_every_pair_of_geometry_levels(cells) -> None:
    def pairs(levels):
        return {((a, levels[a]), (b, levels[b])) for a, b in itertools.combinations(grid.GEOMETRY_FACTORS, 2)}

    on_grid = set().union(*(pairs(cell["levels"]) for cell in cells if cell["point"] == "angle_30"))
    sinusoidal = set().union(*(pairs(cell["levels"]) for cell in cells if cell["point"] == "rated"))
    assert on_grid == sinusoidal


def test_every_request_is_one_the_public_solver_accepts(cells) -> None:
    from backend.public_policy import parse_public_solve_request

    for cell in cells:
        _, _, solver = parse_public_solve_request(copy.deepcopy(cell["config"]))
        assert solver == "magneto2d", cell["id"]


ANGLES = [0.0, 7.5, 15.0, 22.5]


def _result(*, torque=2.5, method="weighted_stress"):
    return {
        "summary": {
            "avg_torque_Nm": torque, "avg_torque_energy_fd_Nm": 9.0, "avg_torque_coenergy_fd_Nm": 9.0, "torque_ripple_pct": 12.0,
            "Kt_Nm_per_A": 0.05, "back_emf_fundamental_V": 7.7, "back_emf_thd_pct": 3.5, "Ke_Vs_per_rad_mech": 0.034,
            "lambda_pm_Wb": 0.0086, "peak_flux_density_teeth_T": 1.4, "peak_flux_density_yoke_T": 1.1,
            "dq_flux_linkage": {"lambda_d_Wb": 0.0086, "lambda_q_Wb": 0.0039, "torque_dq_Nm": 9.0, "torque_agreement_pct": 99.0},
            "cogging": {"peak_to_peak_Nm": 0.27, "first_harmonic_Nm": 0.13, "mean_Nm": -0.0002},
        },
        # A solve reports the curves of its own kind; this one result stands in for both kinds.
        "back_emf_waveform": {"electrical_angle_deg": ANGLES, "phase_a_V": [0.0, 7.7, 0.0, -7.7], "phase_b_V": [6.7, -3.8, -6.7, 3.8],
                              "phase_c_V": [-6.7, -3.8, 6.7, 3.8], "line_ab_V": [9.0] * 4},
        "cogging_torque_waveform": {"electrical_angle_deg": ANGLES, "torque_Nm": [0.0, 0.13, 0.0, -0.13]},
        "torque_waveform": {"electrical_angle_deg": ANGLES, "torque_Nm": [torque - 0.1, torque + 0.1, torque - 0.1, torque + 0.1],
                            "torque_energy_fd_Nm": [9.0] * 4, "torque_coenergy_fd_Nm": [9.0] * 4},
        "solve_metadata": {"mesher": "magnetomesh", "torque_method": method, "mesh_element_count": 35434, "solver_name": "magneto2d-rust-0.6.1"},
    }


def test_curves_are_the_back_emf_and_cogging_at_no_current_and_the_stress_torque_under_load(cells) -> None:
    by_id = {cell["id"]: cell for cell in cells}
    loaded = grid.curves(by_id["ipm_flat_8p12s_fsae@rated"], _result())
    # No other torque estimate is published as a curve either.
    assert loaded == {"torque": {"electrical_angle_deg": ANGLES, "torque_Nm": [2.4, 2.6, 2.4, 2.6]}}
    no_current = grid.curves(by_id["ipm_flat_8p12s_fsae@open_circuit"], _result())
    assert set(no_current) == {"back_emf", "cogging_torque"}
    assert set(no_current["back_emf"]) == {"electrical_angle_deg", "phase_a_V", "phase_b_V", "phase_c_V"}
    assert no_current["cogging_torque"] == {"electrical_angle_deg": ANGLES, "torque_Nm": [0.0, 0.13, 0.0, -0.13]}
    assert grid.curve_shapes("six_step") == {"torque": ("torque_Nm",)} and set(grid.curve_shapes("open_circuit")) == set(no_current)
    for broken in (None, {}, {"electrical_angle_deg": ANGLES, "torque_Nm": [2.4]}, {"electrical_angle_deg": [], "torque_Nm": []}):
        with pytest.raises(ValueError, match="did not report its torque curve"):
            grid.curves(by_id["ipm_flat_8p12s_fsae@rated"], {**_result(), "torque_waveform": broken})


def test_values_are_the_weighted_stress_torque_and_what_the_solve_computed(cells) -> None:
    by_id = {cell["id"]: cell for cell in cells}
    loaded = grid.values(by_id["ipm_flat_8p12s_fsae@rated"], _result())
    assert loaded["torque_mean_Nm"] == 2.5 and loaded["flux_linkage_q_Wb"] == 0.0039
    # No other torque estimate is published: not the energy methods, not the d/q product.
    assert 9.0 not in loaded.values() and 99.0 not in loaded.values()
    assert set(loaded) <= {key for key, _, _ in grid.OUTPUTS}
    no_current = grid.values(by_id["ipm_flat_8p12s_fsae@open_circuit"], _result(torque=-0.02))
    assert "torque_mean_Nm" not in no_current and "flux_linkage_d_Wb" not in no_current
    assert no_current["cogging_peak_to_peak_Nm"] == 0.27 and no_current["back_emf_thd_pct"] == 3.5
    assert set(loaded) == set(grid.reports("rated")) == set(grid.reports("magnet_100C"))
    assert set(no_current) == set(grid.reports("open_circuit"))
    assert set(grid.values(by_id["spm_4p12s_simple@six_step"], _result())) == set(grid.reports("six_step")) < set(loaded)
    with pytest.raises(ValueError, match="weighted stress"):
        grid.values(by_id["ipm_flat_8p12s_fsae@rated"], _result(method="coenergy"))
    partial = _result()
    del partial["summary"]["dq_flux_linkage"]
    with pytest.raises(ValueError, match="did not report flux_linkage_d_Wb, flux_linkage_q_Wb"):
        grid.values(by_id["ipm_flat_8p12s_fsae@rated"], partial)


def test_the_run_order_covers_fast_and_tiers_are_its_first_cells(cells, plan) -> None:
    assert set(SECONDS) == {cell["id"] for cell in cells}, "every cell, and only a cell, has a reference run time"
    assert sorted(plan["order"]) == sorted(cell["id"] for cell in cells)
    smoke, quick = plan["tiers"]["smoke"], plan["tiers"]["quick"]
    assert smoke == plan["order"][:len(smoke)] and quick == plan["order"][:len(quick)] and len(smoke) < len(quick) < len(cells)
    for tier, share in design.TIERS.items():
        assert sum(plan["cost"][cell_id] for cell_id in plan["tiers"][tier]) <= share + 1e-9
    # The smoke tier already touches most pairs of factor levels, well ahead of its share of the time.
    assert plan["progress"][smoke[-1]]["pair_share"] > 0.5
    assert plan["progress"][quick[-1]]["pair_share"] > 0.9


def test_selection_by_tier_budget_and_motor(plan) -> None:
    assert grid_run.select(plan) == plan["order"]
    assert grid_run.select(plan, tier="smoke") == plan["tiers"]["smoke"]
    one = grid_run.select(plan, motors=["spm_4p12s_simple"])
    assert {cell_id.split("@")[0] for cell_id in one} == {"spm_4p12s_simple"} and len(one) == 7
    within = grid_run.select(plan, budget_min=3)
    assert within == plan["order"][:len(within)] and sum(plan["seconds"][cell_id] for cell_id in within) <= 180
    assert len(grid_run.select(plan, budget_min=0.001)) == 1


def test_a_motors_cells_run_together_in_the_order_of_the_points(plan) -> None:
    by_id = {cell["id"]: cell for cell in plan["cells"]}
    groups = grid_run.batches(plan["order"], by_id)
    first_seen = list(dict.fromkeys(by_id[cell_id]["motor"] for cell_id in plan["order"]))
    assert [motor for motor, _ in groups] == first_seen
    points = list(grid.POINTS)
    for motor, ids in groups:
        assert [by_id[cell_id]["point"] for cell_id in ids] == sorted((by_id[c]["point"] for c in ids), key=points.index)
    assert sum(len(ids) for _, ids in groups) == len(plan["order"])


def test_the_worker_solves_each_cell_once_and_keeps_no_solve_files(monkeypatch, tmp_path: Path) -> None:
    runtime = tmp_path / "native-runtime"
    solved = []

    def measure(args, *, visual_outputs, keep_meshes):
        assert keep_meshes is False, "no later cell can share the meshes of a request that names none"
        assert visual_outputs is False, "a cell's solve keeps no mesh or report of each rotor position"
        (runtime / "solve_cache").mkdir(parents=True)
        solved.append(args.request.name)
        args.output.write_text("{}", encoding="utf-8")
        return 2 if args.request.name == "b.json" else 0

    monkeypatch.setattr(grid_worker, "measure", measure)
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(runtime))
    (tmp_path / "done").mkdir()
    (tmp_path / "done" / "result.json").write_text("{}", encoding="utf-8")
    jobs = [("a.json", "a"), ("done.json", "done"), ("b.json", "b")]
    for request, folder in jobs:
        (tmp_path / folder).mkdir(exist_ok=True)
        (tmp_path / request).write_text("{}", encoding="utf-8")
    argv = ["grid_worker"] + [part for request, folder in jobs for part in ("--job", str(tmp_path / request), str(tmp_path / folder / "result.json"))]
    monkeypatch.setattr("sys.argv", argv)

    assert grid_worker.main() == 2
    assert solved == ["a.json", "b.json"], "a finished cell is not solved again"
    assert not runtime.exists()


def test_the_worker_keeps_only_meshes_that_a_later_cell_solves_on(cells, monkeypatch, tmp_path: Path) -> None:
    motor = {c["point"]: c for c in cells if c["motor"] == "spm_8p48s_chorded"}
    assert list(motor)[:3] == ["open_circuit", "rated", "angle_30"]
    seen = []

    def measure(args, *, visual_outputs, keep_meshes):
        seen.append((args.request.parent.name, keep_meshes))
        return 0

    monkeypatch.setattr(grid_worker, "measure", measure)
    monkeypatch.setattr("backend.solver.clear_per_angle_gmsh_mesh_cache", lambda: seen.append("clear"))
    monkeypatch.delenv("COILEM_USER_DATA_ROOT", raising=False)

    def run(*points: str, finished: str | None = None) -> list:
        seen.clear()
        argv = ["grid_worker"]
        for point in points:
            folder = tmp_path / "-".join(points) / point
            folder.mkdir(parents=True)
            (folder / "request.json").write_text(json.dumps({"config": motor[point]["config"]}), encoding="utf-8")
            if point == finished:
                (folder / "result.json").write_text("{}", encoding="utf-8")
            argv += ["--job", str(folder / "request.json"), str(folder / "result.json")]
        monkeypatch.setattr("sys.argv", argv)
        assert grid_worker.main() == 0
        return list(seen)

    # The back-EMF and cogging positions are the open-circuit cell's own; the loaded cells share theirs.
    assert run("open_circuit", "rated", "angle_30") == [
        ("open_circuit", False), "clear", ("rated", True), ("angle_30", False), "clear"]
    assert run("rated", "open_circuit", "angle_30") == [
        ("rated", True), ("open_circuit", False), ("angle_30", False), "clear"]
    assert run("rated", "angle_30", finished="angle_30") == [("rated", False), "clear"], "a finished cell needs no mesh"


def _fake_run(monkeypatch, tmp_path: Path, plan, selected, *, fail=()):
    """Run ``execute`` with the solve replaced by a worker that writes each cell's measurement."""

    binary = tmp_path / "magneto2d"
    binary.write_text("", encoding="utf-8")
    calls = []

    def run(command_line, **kwargs):
        jobs = [(Path(command_line[i + 1]), Path(command_line[i + 2])) for i, part in enumerate(command_line) if part == "--job"]
        calls.append([request.parent.name for request, _ in jobs])
        for request, output in jobs:
            cell_request = json.loads(request.read_text(encoding="utf-8"))
            status = "ERROR" if f"{request.parent.parent.name}@{request.parent.name}" in fail else "COMPLETE"
            from backend.benchmark_suite.contract import sha

            output.write_text(json.dumps({
                "status": status, "error": "no convergence" if status == "ERROR" else None, "request_sha256": sha(request),
                "identity_before": cell_request["identity"], "identity_after": cell_request["identity"], "runtime_s": 12.34,
                "result": _result(),
            }), encoding="utf-8")
        return argparse.Namespace(returncode=0)

    monkeypatch.setattr("backend.magneto2d_adapter.ensure_magneto2d_binary", lambda: binary)
    monkeypatch.setattr(grid_run, "identity", lambda binary, protocol_version, configs: dict(IDENTITY))
    monkeypatch.setattr(grid_run, "subprocess", argparse.Namespace(run=run, STDOUT=grid_run.subprocess.STDOUT))
    by_id = {cell["id"]: cell for cell in plan["cells"]}
    # No free-disk floor: the test must not depend on how full this machine's drive is.
    return by_id, calls, lambda **options: grid_run.execute(tmp_path / "out", selected, by_id, **{"min_free_gb": 0, **options})


def test_execute_solves_motor_by_motor_and_reports_every_value(monkeypatch, tmp_path: Path, plan) -> None:
    selected = grid_run.select(plan, motors=["ipm_flat_8p12s_fsae", "spm_8p12s_reference"])
    by_id, calls, execute = _fake_run(monkeypatch, tmp_path, plan, selected, fail={"spm_8p12s_reference@six_step"})

    manifest = execute()

    assert sorted(len(call) for call in calls) == [3, 6], "one worker per motor"
    assert manifest["status"] == "INCOMPLETE"
    found = grid_run.results(tmp_path / "out", manifest, by_id)
    assert found["cells"]["spm_8p12s_reference@six_step"] == {
        "motor": "spm_8p12s_reference", "point": "six_step", "status": "ERROR", "error": "no convergence",
        "config_sha256": by_id["spm_8p12s_reference@six_step"]["config_sha256"],
        "operating_point": grid.operating_point(by_id["spm_8p12s_reference@six_step"]["config"]),
    }
    row = found["cells"]["ipm_flat_8p12s_fsae@double_current"]
    assert row["values"]["torque_mean_Nm"] == 2.5 and row["runtime_s"] == 12.3 and row["mesh_elements"] == 35434
    assert row["operating_point"]["current_A"] == 100.0 and found["solvers"] == ["magneto2d-rust-0.6.1"]
    assert row["curves"] == {"torque": {"electrical_angle_deg": ANGLES, "torque_Nm": [2.4, 2.6, 2.4, 2.6]}}
    assert "curves" not in found["cells"]["spm_8p12s_reference@six_step"], "a failed cell has no curve"
    text = grid_run.markdown(found, "Solved two motors.")
    assert "## ipm_flat_8p12s_fsae" in text and "100 A peak, 0° current angle" in text and "ERROR: no convergence" in text
    assert "no reference value" in text and "weighted stress tensor" in text

    with pytest.raises(ValueError, match="Existing run"):
        execute()
    again = execute(resume=True)
    assert len(calls) == 2 and again["status"] == "INCOMPLETE", "a resumed run solves nothing it already measured"


def test_the_pdf_report_draws_each_motors_curves_and_is_the_same_file_every_time(monkeypatch, tmp_path: Path, plan) -> None:
    selected = grid_run.select(plan, motors=["ipm_flat_8p12s_fsae", "spm_8p12s_reference"])
    by_id, _, execute = _fake_run(monkeypatch, tmp_path, plan, selected, fail={"spm_8p12s_reference@six_step"})
    found = grid_run.results(tmp_path / "out", execute(), by_id)

    charts = dict(grid_pdf.charts([row for row in found["cells"].values() if row["motor"] == "ipm_flat_8p12s_fsae"]))
    assert list(charts) == ["Phase back-EMF (V)", "Cogging torque (N·m)", "Torque (N·m)"]
    assert [name for name, _, _ in charts["Phase back-EMF (V)"]] == ["Phase A", "Phase B", "Phase C"]
    assert charts["Cogging torque (N·m)"][0][1] == list(zip(ANGLES, [0.0, 0.13, 0.0, -0.13]))
    # One line for each loaded cell, each operating point in its own colour whichever motor it is drawn for.
    torque = charts["Torque (N·m)"]
    assert [name for name, _, _ in torque] == ["Rated", "30° current angle", "60° current angle", "Twice the current", "Magnets at 100 °C"]
    assert len({colour.hexval() for _, _, colour in torque}) == len(torque)
    other = dict(grid_pdf.charts([row for row in found["cells"].values() if row["motor"] == "spm_8p12s_reference"]))
    assert [colour.hexval() for _, _, colour in other["Torque (N·m)"]] == [torque[0][2].hexval()], "the failed six-step cell draws no line"

    document = grid_run.pdf(found, "Solved two motors.")
    assert document.startswith(b"%PDF") and document == grid_run.pdf(found, "Solved two motors."), "the same run draws the same file"
    assert document.count(b"/Type /Page\n") == 3, "a first page, then a page for each motor"
    marked = grid_pdf.render("Title", ["A note."], found["cells"].values(), marker="drawn-from-abc", sections=[
        {"heading": "Since 0.6.1", "paragraphs": ["2 cells changed."], "table": [["What", "Cells"], ["Mean torque", "2"]], "after": ["Why."]}])
    assert b"drawn-from-abc" in marked and b"drawn-from-abc" not in document
    # A run's report opens each motor's page with the motor's picture; pages drawn without pictures are smaller.
    assert marked.count(b"/Type /Page\n") == 3 and len(document) > len(marked) + 10_000


def test_every_motor_has_a_picture_of_the_geometry_its_cells_are_solved_on(spec) -> None:
    pictures = grid_picture.registered(spec)
    assert list(pictures) == [motor for motor, _, _ in grid.MOTORS]
    for motor, case_id, _ in grid.MOTORS:
        fixture, found = grid.fixture(spec, case_id), pictures[motor]
        poles, slots = fixture["rotor"]["pole_count"], fixture["stator"]["slot_count"]
        parts = {part: sum(shape["part"] == part for shape in found["shapes"]) for part in grid_picture.PARTS}
        assert all(parts.values()) and {shape["part"] for shape in found["shapes"]} == set(parts), motor
        # A pole has one magnet, or the two of a V; a slot has one coil side, or two layers.
        assert parts["north"] == parts["south"] and parts["north"] + parts["south"] in (poles, 2 * poles), motor
        assert parts["phase_a"] == parts["phase_b"] == parts["phase_c"] and 3 * parts["phase_a"] in (slots, 2 * slots), motor
        assert all(len(loop) >= 3 for shape in found["shapes"] for loop in shape["loops"]), motor
        assert found["facts"][0] == f"{poles} poles, {slots} slots" and (found["pole_count"], found["slot_count"]) == (poles, slots)
        # The enlarged part is on the air gap and inside the picture.
        centre, side = grid_pdf.enlarged(found)
        assert centre - side / 2 < found["gap_radius_mm"] < centre + side / 2 <= 1.02 * found["radius_mm"] + 1e-9, motor
        assert 0.3 * found["radius_mm"] - 1e-9 <= side <= 0.8 * found["radius_mm"] + 1e-9, motor

    vshape, outer = pictures["ipm_vshape_8p12s"], pictures["spm_outer_12p9s_micro"]
    assert vshape["facts"] == ["8 poles, 12 slots", "inner rotor, V-shape interior magnets", "concentrated winding, 1 layer",
                               "outside diameter 160 mm, air gap 1 mm, stack 100 mm"]
    assert (vshape["radius_mm"], vshape["gap_radius_mm"]) == pytest.approx((80.0, 47.5), abs=1e-3)
    assert vshape["pole_axis_deg"] == pytest.approx(0.0, abs=1e-6), "the two magnets of the first V are either side of its axis"
    assert outer["facts"][1:] == ["outer rotor, surface magnets", "concentrated winding, 2 layers",
                                  "outside diameter 23.7 mm, air gap 0.35 mm, stack 6 mm"]
    assert (outer["radius_mm"], outer["gap_radius_mm"]) == pytest.approx((11.85, 9.175), abs=1e-3)
    assert pictures["spm_8p48s_chorded"]["facts"][2] == "distributed winding, 2 layers, coil span 5 slots"
    assert pictures["ipm_flat_8p12s_fsae"]["facts"][1] == "inner rotor, flat interior magnets"
    # What a variant changes shows in its facts or in its outlines.
    assert pictures["spm_4p12s_simple_tight_airgap"]["facts"][3] != pictures["spm_4p12s_simple"]["facts"][3]
    assert pictures["ipm_vshape_8p12s_thin_bridge"]["shapes"] != vshape["shapes"]
    # A motor's six-step fixture is the same motor: one picture stands for every cell of its page.
    for motor, case_id, _ in grid.MOTORS:
        if motor in grid.SIX_STEP_CASES:
            assert grid_picture.picture(grid.fixture(spec, grid.SIX_STEP_CASES[motor]))["shapes"] == pictures[motor]["shapes"], motor


def test_a_motors_picture_is_drawn_whole_and_enlarged_and_its_page_still_fits(monkeypatch, tmp_path: Path, plan, spec) -> None:
    found = grid_picture.picture(grid.fixture(spec, "ipm_vshape_8p12s_baseline_contract"))
    whole, part = grid_pdf.motor_view(found, 90.0), grid_pdf.motor_view(found, 90.0, grid_pdf.enlarged(found))
    assert (whole.width, whole.height) == (part.width, part.height) == (90.0, 90.0)
    drawn = [shape for shape in whole.contents[0].contents if not shape.isClipPath]
    assert len(drawn) == len(found["shapes"]), "the whole view draws every part of the motor"
    assert 0 < len([shape for shape in part.contents[0].contents if not shape.isClipPath]) < len(drawn), "the enlarged view only what is in it"
    colours = {key: colour.hexval() for key, _, colour in grid_pdf.PARTS}
    assert len(set(colours.values())) == len(colours) == len(grid_picture.PARTS)
    assert [colours[key] for key in ("phase_a", "phase_b", "phase_c")] == [colour.hexval() for colour in grid_pdf.SERIES[:3]], \
        "a coil side has the colour of its phase's back-EMF curve"

    # The motor with the most cells still has its picture, tables and charts on one page.
    selected = grid_run.select(plan, motors=["spm_4p12s_simple"])
    by_id, _, execute = _fake_run(monkeypatch, tmp_path, plan, selected)
    document = grid_run.pdf(grid_run.results(tmp_path / "out", execute(), by_id), "Solved one motor.")
    assert len(selected) == 7 and document.count(b"/Type /Page\n") == 2


def test_the_command_writes_the_pdf_beside_the_markdown(monkeypatch, tmp_path: Path, plan, capsys) -> None:
    _fake_run(monkeypatch, tmp_path, plan, [])
    out = tmp_path / "run"

    assert command.main(["--motor", "spm_14p12s_high_pole", "--out", str(out), "--min-free-gb", "0"]) == 0

    assert (out / grid_run.REPORT).read_text(encoding="utf-8").startswith("# coilEM ")
    assert (out / grid_run.PDF).read_bytes().startswith(b"%PDF")
    assert f"Values and curves: {out.resolve() / grid_run.PDF}" in capsys.readouterr().out


@pytest.mark.parametrize("shared, grid_on", [("1", "0"), ("0", "0"), ("0", "1")])
def test_resume_checks_effective_geometry(monkeypatch, tmp_path, plan, shared, grid_on):
    from backend.benchmark_suite import contract

    selected = grid_run.select(plan, motors=["spm_14p12s_high_pole"])
    _, calls, execute = _fake_run(monkeypatch, tmp_path, plan, selected)
    monkeypatch.setattr(grid_run, "identity", contract.identity)
    monkeypatch.setattr(contract, "git", lambda *args: "")
    monkeypatch.setattr(contract, "source_files", lambda: {})
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", shared)
    monkeypatch.setenv("COILEM_GEOMETRY_GRID", grid_on)
    execute()
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "on" if shared == "1" else "off")
    if shared == "1":
        monkeypatch.setenv("COILEM_GEOMETRY_GRID", "1")  # already implied by the shared builders
    assert execute(resume=True)["status"] == "COMPLETE"
    monkeypatch.setenv("COILEM_SHARED_GEOMETRY", "off")
    monkeypatch.setenv("COILEM_GEOMETRY_GRID", "0" if grid_on == "1" else "1")
    with pytest.raises(ValueError, match="Resume refused"):
        execute(resume=True)
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["result", "request", "identity", "missing_hash", "wrong_request", "status", "mesher"])
def test_report_rechecks_completed_cells(monkeypatch, tmp_path, plan, change):
    from backend.benchmark_suite.contract import read, sha, write

    selected = grid_run.select(plan, motors=["spm_14p12s_high_pole"])
    by_id, _, execute = _fake_run(monkeypatch, tmp_path, plan, selected)
    execute()
    manifest = execute(resume=True)
    item = manifest["cells"][0]
    out = tmp_path / "out"
    if change == "missing_hash":
        item.pop("result_sha256")
    else:
        path = out / item["request" if change == "request" else "result"]
        data = read(path)
        if change == "identity":
            data["identity_after"]["commit"] = "different"
        elif change == "wrong_request":
            data["request_sha256"] = "different"
        elif change == "status":
            data["status"] = "ERROR"
        elif change == "mesher":
            data["result"]["solve_metadata"]["mesher"] = "gmsh"
        else:
            data["extra"] = "changed"
        write(path, data)
        if change in ("identity", "wrong_request", "status", "mesher"):
            item["result_sha256"] = sha(path)
    with pytest.raises(ValueError):
        grid_run.results(out, manifest, by_id)


def test_resume_refuses_changed_artifacts_without_replacing_reports(monkeypatch, tmp_path, plan, capsys):
    _fake_run(monkeypatch, tmp_path, plan, [])
    out = tmp_path / "run"
    assert command.main(["--motor", "spm_14p12s_high_pole", "--out", str(out), "--min-free-gb", "0"]) == 0
    reports = {p: (out / p).read_bytes() for p in (grid_run.RESULTS, grid_run.REPORT, grid_run.PDF)}
    item = grid_run.read(out / grid_run.MANIFEST)["cells"][0]
    (out / item["result"]).write_text("{}", encoding="utf-8")
    assert command.main(["--resume", "--out", str(out)]) == 2
    assert "Registered native evidence changed" in capsys.readouterr().out
    assert all((out / p).read_bytes() == contents for p, contents in reports.items())


def test_execute_refuses_to_resume_another_selection_and_to_write_into_the_checkout(monkeypatch, tmp_path: Path, plan) -> None:
    by_id, _, execute = _fake_run(monkeypatch, tmp_path, plan, grid_run.select(plan, motors=["spm_4p12s_simple"]))
    execute()
    with pytest.raises(ValueError, match="Resume refused"):
        grid_run.execute(tmp_path / "out", grid_run.select(plan, motors=["spm_14p12s_high_pole"]), by_id, resume=True)
    with pytest.raises(ValueError, match="outside the source checkout"):
        grid_run.execute(REPO_ROOT / "benchmark-output", [], by_id)
    with pytest.raises(ValueError, match="No run to resume"):
        grid_run.execute(tmp_path / "other", [], by_id, resume=True)


def test_execute_stops_before_a_motor_when_the_drive_is_nearly_full_and_resumes(monkeypatch, tmp_path: Path, plan) -> None:
    from backend.benchmark_suite.cli import DiskFloorError

    selected = grid_run.select(plan, motors=["spm_4p12s_simple", "spm_14p12s_high_pole"])
    _, calls, execute = _fake_run(monkeypatch, tmp_path, plan, selected)
    free = iter([5e9, 1e9])
    monkeypatch.setattr(grid_run.shutil, "disk_usage", lambda folder: argparse.Namespace(free=next(free, 5e9)))

    with pytest.raises(DiskFloorError, match="below the 3 GB floor.*--resume"):
        execute(min_free_gb=3.0)
    assert len(calls) == 1, "the first motor was solved, the second was not started"
    assert json.loads((tmp_path / "out" / grid_run.MANIFEST).read_text(encoding="utf-8"))["status"] == "STOPPED_LOW_DISK"

    manifest = execute(min_free_gb=3.0, resume=True)
    assert len(calls) == 2 and manifest["status"] == "COMPLETE"


def test_the_command_lists_and_checks_the_options_of_suite_2(capsys) -> None:
    assert command.main(["--suite", "2.0", "--smoke", "--list"]) == 0
    listed = capsys.readouterr().out
    assert listed.splitlines()[-1].startswith(f"{len(grid_run.plan(load_suite(SPEC))['tiers']['smoke'])} cells, about ")
    assert command.main(["--suite", "2.0", "--motor", "spm_4p12s_simple", "--list"]) == 0
    assert "7 cells" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        command.main(["--help"])
    help_text = capsys.readouterr().out
    assert "--suite {2.0,2.1}" in help_text and "--phase" not in help_text and "--sector" not in help_text
    with pytest.raises(SystemExit):
        command.main(["--motor", "nothing", "--list"])
    assert "unknown motor" in capsys.readouterr().err


@pytest.mark.parametrize("retired", [["--suite", "1.10"], ["--phase", "A"], ["--sector"]])
def test_retired_options_do_not_launch_a_grid_run(retired, monkeypatch):
    monkeypatch.setattr(grid_run, "run_command", lambda *_: pytest.fail("unexpected solve"))
    with pytest.raises(SystemExit) as exc:
        command.main(retired)
    assert exc.value.code == 2


def test_only_grid_runs_can_resume(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(grid_run, "run_command", lambda args, parser: 17)
    options = tmp_path / grid_run.OPTIONS_FILE
    for given in ([], ["--suite", "2.0"]):
        assert command.main([*given, "--list"]) == 17
        options.write_text(json.dumps({"suite": grid.VERSION}))
        assert command.main([*given, "--resume", "--out", str(tmp_path)]) == 17
        original = json.dumps({"phases": list("ABCDEF"), "tier": None, "budget_min": None})
        options.write_text(original)
        for mode in ([], ["--resume"]):
            with pytest.raises(SystemExit) as exc:
                command.main([*given, *mode, "--out", str(tmp_path)])
            assert exc.value.code == 2 and "another benchmark" in capsys.readouterr().err
            assert options.read_text() == original


def test_legacy_manifest_without_options_is_not_overwritten(tmp_path):
    (tmp_path / "run_manifest.json").write_text("{}")
    with pytest.raises(SystemExit) as exc:
        command.main(["--out", str(tmp_path)])
    assert exc.value.code == 2
    assert not (tmp_path / grid_run.OPTIONS_FILE).exists()


def test_the_page_says_how_every_value_is_computed() -> None:
    from tools import benchmark_design

    assert set(benchmark_design.OUTPUT_DEFINITIONS) == {key for key, _, _ in grid.OUTPUTS}
    page = benchmark_design.current(benchmark_design.GRID_DOCUMENT)
    for key, title, unit in grid.OUTPUTS:
        assert f"| `{key}` | {title} | {unit} | {benchmark_design.OUTPUT_DEFINITIONS[key]} |" in page
    assert "weighted stress tensor" in benchmark_design.OUTPUT_DEFINITIONS["torque_mean_Nm"]


def test_the_pages_that_describe_the_suite_give_its_size(cells) -> None:
    from tools import benchmark_design

    motors, rated = len(grid.MOTORS), sum(cell["point"] == "rated" for cell in cells)
    on_grid = sum(cell["point"] == "angle_30" for cell in cells)
    page = benchmark_design.current(benchmark_design.GRID_DOCUMENT)
    assert f"solves {motors} motors" in page and f"{len(cells)} cells in all" in page and ("estimate" in page or "measured" in page)
    for point, size in (("open_circuit", motors), ("rated", rated), ("angle_30", on_grid)):
        assert f"| `{point}` | {benchmark_design.POINT_REQUESTS[point]} | {size} |" in page
    for path in ("README.md", "RELEASE_NOTES.md"):
        text = " ".join((REPO_ROOT / path).read_text(encoding="utf-8").split())
        assert f"{motors} motors" in text and f"{len(cells)} cells" in text, path


# Fixture results, schema v2: every value of every cell.


def _run_folder(monkeypatch, tmp_path: Path, plan) -> Path:
    by_id, _, execute = _fake_run(monkeypatch, tmp_path, plan, plan["order"])
    manifest = execute()
    found = grid_run.results(tmp_path / "out", manifest, by_id)
    (tmp_path / "out" / "report").mkdir()
    (tmp_path / "out" / grid_run.RESULTS).write_text(json.dumps(found), encoding="utf-8")
    return tmp_path / "out"


def _build(run: Path) -> dict:
    return fr.build_cells(run, root=REPO_ROOT, physics_files={"backend/geometry.py": "b" * 64}, version="0.6.1")


@pytest.fixture(scope="module")
def release_results(tmp_path_factory, plan):
    """Build the same 124 synthetic measurements once. Tests that edit them take their own copy."""
    with pytest.MonkeyPatch.context() as patch:
        return _build(_run_folder(patch, tmp_path_factory.mktemp("grid"), plan))


def test_fixture_results_hold_every_value_of_every_cell_and_nothing_else(release_results, plan) -> None:
    results = release_results

    assert results["schema"] == "coilem.fixture_results/v2" and results["benchmark_version"] == grid.VERSION
    assert set(results["cells"]) == {cell["id"] for cell in plan["cells"]}
    cell = results["cells"]["ipm_flat_8p12s_fsae@magnet_100C"]
    assert cell["fixture"] == "benchmarks/main-20261009-bad71d9/fixtures/ipm_flat_8p12s_fsae_contract.json"
    assert cell["operating_point"]["magnet_temperature_C"] == 100.0 and cell["values"]["torque_mean_Nm"] == 2.5

    def keys(node):
        if isinstance(node, dict):
            for key, value in node.items():
                yield key
                yield from keys(value)

    fields = {key.lower() for key in keys({key: value for key, value in results.items() if key != "physics_files"})}
    assert not [key for key in fields if any(word in key for word in ("femm", "reference", "verdict", "pass", "gate", "tolerance", "error"))
                and "@" not in key]
    assert fr.render(results) == fr.render(json.loads(json.dumps(results)))
    assert f"{len(grid.MOTORS)} motors, {len(plan['cells'])} cells" in fr.render(results) and "coilem benchmark --suite 2.0" in fr.render(results)
    fr.validate(results)

    cell = results["cells"]["ipm_flat_8p12s_fsae@open_circuit"]
    assert set(cell["curves"]) == {"back_emf", "cogging_torque"} and cell["curves"]["back_emf"]["phase_a_V"] == [0.0, 7.7, 0.0, -7.7]
    assert results["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"] == {"torque": {"electrical_angle_deg": ANGLES, "torque_Nm": [2.4, 2.6, 2.4, 2.6]}}
    assert "macos-arm64.pdf" in fr.render(results) and "changes.md" in fr.render(results)
    # A curve's samples are one line of the file, and the file reads back as the same results.
    text = fr.dump(results)
    assert json.loads(text) == results and '"torque_Nm": [2.4, 2.6, 2.4, 2.6]\n' in text and text.endswith("}\n")


@pytest.fixture(scope="module")
def first_release(tmp_path_factory, release_results):
    """Write the real baseline report, including its PDF, once per worker."""
    root = tmp_path_factory.mktemp("first-release")
    fr.write(release_results, root)
    fc.set_baseline(root / fr.FOLDER, "0.6.1", "First release with Benchmark 2.0 results.", "2026-12-19")
    fr.report("0.6.1", root)
    return root


@pytest.fixture
def published(first_release, tmp_path, release_results, monkeypatch):
    # History checks still draw all tables and curves and check each PDF marker.
    # Only the unchanged motor illustrations are omitted after the first release.
    monkeypatch.setattr(grid_picture, "registered", lambda: {})
    # Each comparison changes the baseline history or reasons on disk.
    return shutil.copytree(first_release, tmp_path / "published"), copy.deepcopy(release_results)


def _next_release(results: dict, root: Path, version: str, change=None) -> dict:
    later = copy.deepcopy(results)
    later["coilem_version"] = version
    if change:
        change(later["cells"])
    fr.write(later, root)
    return later


def _reasons(root: Path, version: str, *entries) -> None:
    changes = [{"motors": motors, "reason": reason, "source": "pull request 1"} for motors, reason in entries]
    (root / fr.FOLDER / version / fc.REASONS_FILE).write_text(json.dumps({"schema": fc.REASONS_SCHEMA, "changes": changes}), encoding="utf-8")
    fr.report(version, root)


def test_a_release_publishes_its_table_its_pdf_and_what_changed_and_the_check_holds_them_to_the_results(tmp_path: Path, release_results) -> None:
    results = copy.deepcopy(release_results)
    root = tmp_path / "published"
    target = fr.write(results, root)
    folder = target.parent

    assert sorted(path.name for path in folder.iterdir()) == ["changes.md", "macos-arm64.json", "macos-arm64.md", "macos-arm64.pdf"]
    assert any("no baseline is set" in problem for problem in fr.check(root)), "the first release has to be made the baseline"
    fc.set_baseline(root / fr.FOLDER, "0.6.1", "First release with Benchmark 2.0 results.", "2026-12-19")
    assert any("changes.md" in problem for problem in fr.check(root)), "the page says which release is the baseline"
    fr.report("0.6.1", root)
    assert fr.check(root) == []
    assert "0.6.1 is the baseline" in (folder / "changes.md").read_text(encoding="utf-8")

    # The PDF belongs to these exact results: a changed sample needs it drawn again.
    text = target.read_text(encoding="utf-8")
    moved = json.loads(text)
    moved["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"]["torque"]["torque_Nm"][0] += 1e-12
    target.write_text(fr.dump(moved), encoding="utf-8")
    assert any("macos-arm64.pdf" in problem and "not drawn from these results" in problem for problem in fr.check(root))
    target.write_text(text, encoding="utf-8")
    (folder / "macos-arm64.pdf").unlink()
    assert any("macos-arm64.pdf: is missing" in problem for problem in fr.check(root))
    fr.report("0.6.1", root)
    assert fr.check(root) == []
    # Local report hygiene still applies while release measurements stay private.
    assert "benchmarks/fixture-results/0.6.1/macos-arm64.pdf" not in verify_snapshot.ALLOWED_BINARY_SIGNATURES
    pytest.importorskip("pypdf")
    assert verify_snapshot.pdf_hygiene_failures("macos-arm64.pdf", folder / "macos-arm64.pdf") == []
    assert (folder / "macos-arm64.pdf").read_bytes().rstrip().endswith(b"%%EOF")
    # Nothing else may sit beside them.
    for stray in ("comparison.pdf", "notes.md", "changes.csv"):
        (folder / stray).write_text("FEMM agrees.", encoding="utf-8")
        assert any(stray in problem for problem in fr.check(root)), stray
        (folder / stray).unlink()


def test_any_change_since_the_release_before_needs_a_recorded_reason(published) -> None:
    root, results = published

    def change(cells):
        cells["ipm_flat_8p12s_fsae@rated"]["values"]["torque_mean_Nm"] = 2.5 * (1 + 1e-9)  # far inside any tolerance
        cells["spm_8p12s_reference@open_circuit"]["curves"]["cogging_torque"]["torque_Nm"][1] = 0.14
        cells["spm_4p12s_simple@rated"]["mesh_elements"] += 2
        cells["spm_4p12s_simple@rated"]["runtime_s"] += 30.0  # solve times are not compared
        cells["spm_8p12s_shoed@rated"]["runtime_s"] += 30.0

    later = _next_release(results, root, "0.6.2", change)
    found = fc.differences(later, results)
    assert sorted(found) == ["ipm_flat_8p12s_fsae@rated", "spm_4p12s_simple@rated", "spm_8p12s_reference@open_circuit"]
    assert found["ipm_flat_8p12s_fsae@rated"]["values"] == {"torque_mean_Nm": (2.5, 2.5 * (1 + 1e-9))}
    assert found["spm_8p12s_reference@open_circuit"]["curves"] == {"cogging_torque": pytest.approx(0.01 / 0.26)}
    assert found["spm_4p12s_simple@rated"]["mesh"] == (35434, 35436)

    problems = fr.check(root)
    assert len(problems) == 1 and "0.6.2: these motors changed since the release before" in problems[0]
    assert problems[0].endswith("ipm_flat_8p12s_fsae, spm_4p12s_simple, spm_8p12s_reference")
    page = (root / fr.FOLDER / "0.6.2" / "changes.md").read_text(encoding="utf-8")
    assert "3 of 124 cells changed, in 3 of 29 motors" in page and "No reason is recorded for: ipm_flat_8p12s_fsae" in page
    assert "| Mean torque (N·m) | 1 | 1.00e-07 % | 1.00e-07 % | ipm_flat_8p12s_fsae@rated |" in page
    assert "| Cogging torque curve (N·m) | 1 | 3.85 % of its range | 3.85 % of its range | spm_8p12s_reference@open_circuit |" in page
    assert "| Mesh elements | 1 | 0.00564 % | 0.00564 % | spm_4p12s_simple@rated |" in page

    _reasons(root, "0.6.2", (["ipm_flat_8p12s_fsae", "spm_8p12s_reference"], "The air-gap band is meshed finer."))
    assert [problem.rsplit(": ", 1)[1] for problem in fr.check(root)] == ["spm_4p12s_simple"], "each changed motor needs its reason"
    _reasons(root, "0.6.2", (["ipm_flat_8p12s_fsae", "spm_8p12s_reference"], "The air-gap band is meshed finer."),
             (["spm_4p12s_simple", "spm_8p12s_shoed"], "Gmsh 4.15.3."))
    assert any("gives a reason for motors that did not change: spm_8p12s_shoed" in problem for problem in fr.check(root))
    _reasons(root, "0.6.2", (["ipm_flat_8p12s_fsae", "spm_8p12s_reference"], "The air-gap band is meshed finer."),
             (["spm_4p12s_simple"], "Gmsh 4.15.3."))
    assert fr.check(root) == []
    page = (root / fr.FOLDER / "0.6.2" / "changes.md").read_text(encoding="utf-8")
    assert "- spm_4p12s_simple: Gmsh 4.15.3. (pull request 1)" in page and "No reason is recorded" not in page
    assert "The release before is the baseline" in page
    # A reason written for the page that the results no longer need is refused as well.
    record = root / fr.FOLDER / "0.6.2" / fc.REASONS_FILE
    record.write_text(json.dumps({"schema": fc.REASONS_SCHEMA, "changes": [{"motors": "all", "reason": "Everything moved."}]}), encoding="utf-8")
    assert any("every change needs motors" in problem for problem in fr.check(root))


def test_a_release_is_also_compared_with_a_baseline_that_only_moves_on_purpose(published) -> None:
    root, results = published
    folder = root / fr.FOLDER

    def nudge(cells):
        cells["ipm_flat_8p12s_fsae@rated"]["values"]["torque_mean_Nm"] *= 1.001

    second = _next_release(results, root, "0.6.2", nudge)
    _reasons(root, "0.6.2", (["ipm_flat_8p12s_fsae"], "First nudge."))
    third = _next_release(second, root, "0.6.3", nudge)
    _reasons(root, "0.6.3", ("all", "Second nudge."))
    assert fc.gate(folder, "0.6.2") == [] and fc.gate(folder, "0.6.3") == [] and fr.check(root) == []

    # Each step is 0.1 %; the page also gives the 0.2 % that has built up since the baseline, with every reason on the way.
    page = (folder / "0.6.3" / "changes.md").read_text(encoding="utf-8")
    since_before, since_baseline = page.split("### Since 0.6.1, the baseline set on 2026-12-19")
    assert "### Since 0.6.2, the release before" in since_before and "| Mean torque (N·m) | 1 | 0.1 % | 0.1 % |" in since_before
    assert "| Mean torque (N·m) | 1 | 0.2 % | 0.2 % |" in since_baseline
    assert "- 0.6.2: ipm_flat_8p12s_fsae: First nudge. (pull request 1)" in since_baseline
    assert "- 0.6.3: Every motor: Second nudge. (pull request 1)" in since_baseline
    assert b"coilem-fixture-results sha256:" in (folder / "0.6.3" / "macos-arm64.pdf").read_bytes()

    # A release that changes nothing says so, and still shows the total since the baseline.
    _next_release(third, root, "0.6.4")
    page = (folder / "0.6.4" / "changes.md").read_text(encoding="utf-8")
    assert "No cell changed: every request, value, curve sample and mesh size is identical." in page
    assert "| Mean torque (N·m) | 1 | 0.2 % | 0.2 % |" in page and fr.check(root) == []
    _reasons(root, "0.6.4", ("all", "Nothing happened."))
    assert any("gives a reason for every motor, but none changed" in problem for problem in fr.check(root))
    (folder / "0.6.4" / fc.REASONS_FILE).unlink()
    fr.report("0.6.4", root)

    # The baseline moves only when someone moves it, forward, with a reason; earlier releases keep the one they had.
    with pytest.raises(fc.FixtureChangesError, match="needs a reason"):
        fc.set_baseline(folder, "0.6.3", " ", "2027-02-01")
    with pytest.raises(fc.FixtureChangesError, match="only moves to a later release"):
        fc.set_baseline(folder, "0.6.1", "Again.", "2027-02-01")
    with pytest.raises(fc.FixtureChangesError, match="no fixture results"):
        fc.set_baseline(folder, "0.7.0", "Not run yet.", "2027-02-01")
    record = fc.set_baseline(folder, "0.6.3", "The finer air-gap mesh is the new normal.", "2027-02-01")
    assert record["baseline"] == "0.6.3" and [entry["version"] for entry in record["history"]] == ["0.6.1", "0.6.3"]
    assert fc.baseline_for(record, "0.6.3")["version"] == "0.6.1" and fc.baseline_for(record, "0.6.4")["version"] == "0.6.3"
    assert any("0.6.4/changes.md" in problem for problem in fr.check(root)), "the pages that depend on the baseline are written again"
    fr.report("0.6.4", root)
    assert fr.check(root) == []
    assert "The release before is the baseline" in (folder / "0.6.4" / "changes.md").read_text(encoding="utf-8")
    # A hand-edited baseline record is refused.
    edited = json.loads((folder / fc.BASELINE_FILE).read_text(encoding="utf-8"))
    edited["baseline"] = "0.6.1"
    (folder / fc.BASELINE_FILE).write_text(json.dumps(edited), encoding="utf-8")
    assert any("the baseline must be the last release of its history" in problem for problem in fr.check(root))


def test_cells_that_come_go_or_are_asked_something_else_are_changes_too(release_results) -> None:
    results = release_results

    def change(cells):
        cells["spm_4p12s_simple@rated"]["request_sha256"] = "e" * 64
        cells["spm_8p12s_shoed@elsewhere"] = cells.pop("spm_8p12s_shoed@rated")

    later = copy.deepcopy(results)
    change(later["cells"])
    found = fc.differences(later, results)
    assert {cell: item["kind"] for cell, item in found.items()} == {
        "spm_4p12s_simple@rated": "request", "spm_8p12s_shoed@elsewhere": "added", "spm_8p12s_shoed@rated": "removed"}
    block = fc._against(later, results, [], set())
    assert block["paragraphs"][0].startswith("1 of 124 cells changed, in 2 of 29 motors: spm_4p12s_simple, spm_8p12s_shoed.")
    assert block["paragraphs"][1:] == [
        "Solved from a changed request, so the benchmark asks something else of them (1): spm_4p12s_simple@rated.",
        "New cells (1): spm_8p12s_shoed@elsewhere.", "Cells no longer solved (1): spm_8p12s_shoed@rated."]
    # A curve sampled at other angles has no change to measure sample by sample, and the page says so.
    resampled = copy.deepcopy(results)
    resampled["cells"]["spm_4p12s_simple@rated"]["curves"]["torque"] = {"electrical_angle_deg": [0.0, 15.0], "torque_Nm": [2.4, 2.4]}
    assert fc.table(fc.differences(resampled, results))[1:] == [["Torque curve (N·m)", "1", "—", "—", "1 sampled at other angles than before"]]


@pytest.mark.parametrize("change", [
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["values"].update(reference_torque_Nm=2.4),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["values"].update(torque_dq_Nm=2.4),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"].update(verdict="PASS"),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["operating_point"].update(femm_torque_Nm=2.4),
    lambda r: r.update(reference="FEMM 5"),
    lambda r: r.update(torque_method="coenergy"),
    lambda r: r["cells"].update({"ipm_flat_8p12s_fsae@elsewhere": r["cells"]["ipm_flat_8p12s_fsae@rated"]}),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["values"].update(torque_mean_Nm=float("nan")),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["values"].pop("flux_linkage_q_Wb"),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["values"].update(cogging_peak_to_peak_Nm=0.3),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"].pop("curves"),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"]["torque"].update(torque_energy_fd_Nm=[9.0] * 4),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"]["torque"].update(femm_torque_Nm=[2.4] * 4),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"].update(reference_torque={"electrical_angle_deg": ANGLES, "torque_Nm": [2.4] * 4}),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"].update(back_emf=r["cells"]["ipm_flat_8p12s_fsae@open_circuit"]["curves"]["back_emf"]),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"]["torque"]["torque_Nm"].append(2.4),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@rated"]["curves"]["torque"].update(torque_Nm=[2.4, float("nan"), 2.4, 2.6]),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@open_circuit"]["curves"].pop("cogging_torque"),
    lambda r: r["cells"]["ipm_flat_8p12s_fsae@open_circuit"]["curves"]["back_emf"].pop("phase_c_V"),
])
def test_fixture_results_refuse_anything_beyond_coilems_own_values(release_results, change) -> None:
    results = copy.deepcopy(release_results)
    change(results)
    with pytest.raises(fr.FixtureResultsError):
        fr.validate(results)


def test_fixture_results_need_a_complete_clean_run_of_every_cell(monkeypatch, tmp_path: Path, plan) -> None:
    run = _run_folder(monkeypatch, tmp_path, plan)

    def changed(**manifest_changes):
        manifest = json.loads((run / grid_run.MANIFEST).read_text(encoding="utf-8"))
        original = json.dumps(manifest)
        for key, value in manifest_changes.items():
            if key in manifest:
                manifest[key] = value
            else:
                manifest["identity"][key] = value
        (run / grid_run.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        try:
            _build(run)
        finally:
            (run / grid_run.MANIFEST).write_text(original, encoding="utf-8")

    with pytest.raises(fr.FixtureResultsError, match="complete run"):
        changed(status="INCOMPLETE")
    with pytest.raises(fr.FixtureResultsError, match="clean, committed"):
        changed(dirty=True)
    with pytest.raises(fr.FixtureResultsError, match="exactly the cells"):
        changed(selection={"suite_version": grid.VERSION, "cells": {"ipm_flat_8p12s_fsae@rated": "0" * 64}})
    # The curves are read from each solve's own result file, so it has to be the file the run recorded.
    result = run / "jobs" / "ipm_flat_8p12s_fsae" / "rated" / "result.json"
    original = result.read_text(encoding="utf-8")
    edited = json.loads(original)
    edited["result"]["torque_waveform"]["torque_Nm"][0] = 2.41
    result.write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(fr.FixtureResultsError, match="ipm_flat_8p12s_fsae@rated: its result file is not the one the run recorded"):
        _build(run)
    result.write_text(original, encoding="utf-8")
    _build(run)
