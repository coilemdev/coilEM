"""Benchmark 2.1: Benchmark 2.0 with the shape motors, a motor of 2.0 with one magnet or slot shape changed."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path

import pytest

from backend.benchmark_suite import command, design, grid, grid_pdf, grid_picture, grid_run
from backend.benchmark_suite.contract import SPEC, sha
from backend.benchmark_suite.grid_times import FOLLOW_UP_SECONDS, SECONDS, SHAPE_SECONDS
from backend.benchmark_suite.references import load_suite
from backend.geometry_shapes import SHAPES

ANGLES = [0.0, 7.5, 15.0, 22.5]
# The cells of 2.0, those of the shape motors and the second cogging solves of the motors with a small cogging torque.
CELLS = 124 + sum(len(points) for *_, points in grid.SHAPE_MOTORS) + len(grid.SMALL_COGGING_MOTORS)
IDENTITY = {
    "installation": "source", "commit": "a" * 40, "dirty": False, "source_sha256": "c" * 64, "binary_sha256": "d" * 64,
    "python": "3.12.13", "platform": "macOS-27.2-arm64-arm-64bit", "machine": "arm64",
    "dependencies": {"gmsh": "4.15.2", "meshio": "5.3.5"}, "harness_version": "1.12.0", "protocol_version": "1.10.0",
    "source_files": {}, "geometry_drawing": {"builders": "shared", "grid_decimals": 9},
}
BREAD_LOAF = {"magnet": {"id": "bread_loaf", "status": "experimental", "version": "1", "drawing": "builders"},
              "slot": {"id": "parallel_tooth", "status": "qualified", "version": "1", "drawing": "builders"}}


@pytest.fixture(scope="module")
def spec():
    return load_suite(SPEC)


@pytest.fixture(scope="module")
def cells(spec):
    return grid.cells(spec, version=grid.SHAPES_VERSION)


@pytest.fixture(scope="module")
def plan(spec):
    return grid_run.plan(spec, version=grid.SHAPES_VERSION)


@pytest.fixture
def experimental(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.delenv("COILEM_SHARED_GEOMETRY", raising=False)


def test_benchmark_2_0_keeps_its_cells_requests_and_order(spec, cells, plan) -> None:
    before = grid.cells(spec)
    assert len(before) == 124 and grid.VERSION == "2.0.0" and grid.SUITES == {"2.0": "2.0.0", "2.1": "2.1.3"}
    gmsh = grid.cells(spec, version=grid.SHAPES_VERSION, mesher="gmsh")
    assert [(c["id"], c["config_sha256"]) for c in gmsh[:len(before)]] == [(c["id"], c["config_sha256"]) for c in before], \
        "a cell of 2.0 is the same request in 2.1 with the same mesher"
    assert all(set(c["levels"]) == {key for key, _, _, _ in grid.FACTORS} for c in before)
    assert grid_run.plan(spec)["order"] != plan["order"] and set(grid_run.plan(spec)["order"]) < set(plan["order"])
    with pytest.raises(ValueError, match="Unknown benchmark version"):
        grid.cells(spec, version="3.0.0")


def test_a_shape_motor_is_its_base_motor_with_only_the_shape_changed(spec, cells) -> None:
    by_id = {c["id"]: c for c in cells}
    names = [motor for motor, *_ in grid.SHAPE_MOTORS]
    assert len(names) == len(set(names)) and not set(names) & {motor for motor, _, _ in grid.MOTORS}
    for motor, base, change, points in grid.SHAPE_MOTORS:
        assert set(change) <= {"rotor", "stator"} and change, motor
        for point in points:
            cell, origin = by_id[f"{motor}@{point}"], by_id[f"{base}@{point}"]
            for section in cell["config"]:
                changed = {key for key in set(cell["config"][section]) | set(origin["config"][section])
                           if cell["config"][section].get(key) != origin["config"][section].get(key)} \
                    if isinstance(cell["config"][section], dict) else set()
                assert changed == set(change.get(section, {})), f"{cell['id']}: {section} differs from the base motor in {changed}"
            for key, _, _, _ in grid.FACTORS:
                assert cell["levels"][key] == origin["levels"][key], f"{cell['id']}: {key}"
        assert grid.motor_fixture(spec, motor)["stator"].get("slot_shape") == change.get("stator", {}).get("slot_shape")


def test_every_shape_without_a_record_is_solved_where_it_can_be_built(cells) -> None:
    """Each magnet shape on an inner and an outer rotor (inset magnets are inner only); each slot shape on both,
    with and without tooth tips, under surface and interior magnets, and with both kinds of winding."""

    def where(factor, level, *others):
        return {tuple(c["levels"][key] for key in others) for c in cells if c["levels"][factor] == level}

    inner, outer = "surface magnets, inner rotor", "surface magnets, outer rotor"
    for level in ("bread loaf", "rectangular", "arc, radial magnetization"):
        assert where("magnet_shape", level, "rotor") == {(inner,), (outer,)}, level
    assert where("magnet_shape", "inset arc", "rotor") == {(inner,)}
    slots = {"constant-width tooth", "parallel slot", "round bottom, parallel walls", "round bottom, tapered walls"}
    assert {c["levels"]["slot_shape"] for c in cells} == slots | {"tapered tooth"}
    for level in slots:
        assert {rotor for rotor, in where("slot_shape", level, "rotor")} >= {inner, outer}, level
    for level in ("constant-width tooth", "parallel slot", "round bottom, parallel walls"):
        assert {tip for tip, in where("slot_shape", level, "tooth_tip")} == {"none", "shoe"}, level
        assert any(rotor.startswith("interior magnets") for rotor, in where("slot_shape", level, "rotor")), level
    assert {w for w, in where("slot_shape", "parallel slot", "winding")} == {"concentrated", "distributed, full pitch"}
    # A new magnet and a new slot are also solved together.
    assert ("constant-width tooth",) in where("magnet_shape", "bread loaf", "slot_shape")
    # Every motor of the shape motors has a shape that no motor of 2.0 has, and both points every variant is solved at.
    shape_motors = {motor for motor, *_ in grid.SHAPE_MOTORS}
    old = {(c["levels"]["magnet_shape"], c["levels"]["slot_shape"]) for c in cells if c["motor"] not in shape_motors}
    assert old == {("arc", "tapered tooth"), ("interior slab", "tapered tooth")}
    for motor, _, _, points in grid.SHAPE_MOTORS:
        assert set(grid.BASE) <= set(points), motor


def test_the_shape_motors_cover_every_experimental_shape_of_the_registry(spec, experimental) -> None:
    from backend.geometry_shapes import shape_metadata
    from backend.models import MotorConfig

    found = set()
    for motor, *_ in grid.SHAPE_MOTORS:
        entry = shape_metadata(MotorConfig.model_validate(grid.motor_fixture(spec, motor)))
        for part in ("magnet", "slot"):
            if part in entry and entry[part]["status"] == "experimental":
                found.add(entry[part]["id"] + ("+radial" if entry[part].get("magnetization") == "radial" else ""))
    experimental_shapes = {name for name, shape in SHAPES.items() if shape.status == "experimental"}
    assert found == experimental_shapes | {"arc+radial"}, "a shape with no record has no shape motor, or one is no longer experimental"


def _mouth_and_narrowest_tooth(model):
    """Chord of the slot mouth and of the tooth at its narrowest, from the wall the builders draw (mm)."""

    from backend import geometry_ir_builders as builders
    from backend.geometry_ir_from_config import slot_spec_from_config

    stator, pitch = slot_spec_from_config(model), math.tau / model.stator.slot_count
    wall = {
        "parallel_tooth": builders.tapered_slot_wall, "constant_width_tooth": builders.parallel_tooth_wall,
        "parallel_slot": builders.parallel_slot_wall, "round_bottom": lambda spec, angle: builders.rounded_slot_wall(spec, angle)[0],
    }[model.stator.slot_shape](stator, pitch)
    return 2 * wall[0][0] * math.sin(wall[0][1]), min(2 * radius * math.sin(pitch / 2 - half) for radius, half in wall)


def test_every_shape_motor_validates_draws_with_the_builders_and_keeps_its_clearance(spec, experimental) -> None:
    from backend.geometry_drawer import compute_geometry
    from backend.geometry_ir_motor import build_geometry_ir
    from backend.geometry_shapes import profile_for, shape_metadata
    from backend.models import MotorConfig

    limits = {motor for motor, *_ in grid.LIMIT_MOTORS}
    for motor, base, change, _ in grid.SHAPE_MOTORS:
        model = MotorConfig.model_validate(grid.motor_fixture(spec, motor))
        drawn = build_geometry_ir(model)
        assert not drawn.validation_report().issues, motor
        assert shape_metadata(model)["slot"]["drawing"] == "builders", motor
        mouth, tooth = _mouth_and_narrowest_tooth(model)
        # The request is accepted from a 0.1 mm mouth, so the benchmark keeps its own motors buildable, but for those at the limits.
        assert mouth >= (0.099 if motor in limits else 1.0) and tooth >= 1.5, f"{motor}: a {mouth:.3g} mm slot mouth and a {tooth:.3g} mm tooth"
        if model.rotor.magnet_shape != "arc":
            # A flat-backed magnet reaches as far towards the stator as the arc magnet it replaces.
            origin = MotorConfig.model_validate(grid.motor_fixture(spec, base))
            rotor = origin.rotor
            if origin.rotor_layout == "outer":
                reach, bore = rotor.ID_mm / 2 - rotor.magnet_thickness_mm, origin.stator.OD_mm / 2
                assert profile_for(model).envelope == pytest.approx(reach) and reach - bore == pytest.approx(compute_geometry(model).airgap_mm)
            else:
                reach, bore = rotor.OD_mm / 2 + rotor.magnet_thickness_mm, origin.stator.ID_mm / 2
                assert profile_for(model).envelope == pytest.approx(reach) and bore - reach == pytest.approx(compute_geometry(model).airgap_mm)


def test_the_ring_motor_is_a_ring(spec, cells, experimental) -> None:
    """Magnets that share their corners divide the rotor surface; no other motor here has them."""
    from backend.geometry_ir_motor import build_geometry_ir
    from backend.models import MotorConfig

    def shared(motor):
        config = MotorConfig.model_validate(next(c for c in cells if c["motor"] == motor)["config"])
        magnets = [{(round(p.x_mm, 6), round(p.y_mm, 6)) for loop in region.loops for p in loop.points_mm}
                   for region in build_geometry_ir(config).regions if region.kind == "Magnet"]
        return sum(len(one & other) for i, one in enumerate(magnets) for other in magnets[i + 1:])

    assert {motor: found for motor in dict.fromkeys(c["motor"] for c in cells) if (found := shared(motor))} \
        == {"spm_4p12s_simple_touching_ring": 8}


def test_a_shape_motor_is_refused_where_experimental_shapes_are_off(spec, monkeypatch) -> None:
    from backend.models import MotorConfig

    monkeypatch.delenv("COILEM_EXPERIMENTAL_SHAPES", raising=False)
    for motor, *_ in grid.SHAPE_MOTORS:
        with pytest.raises(ValueError, match="experimental"):
            MotorConfig.model_validate(grid.motor_fixture(spec, motor))


def test_the_run_order_of_2_1_brings_the_shapes_in_early(cells, plan) -> None:
    order, by_id = plan["order"], {c["id"]: c for c in cells}
    assert sorted(order) == sorted(by_id) and len(order) == CELLS
    for name in design.TIERS:
        assert plan["tiers"][name] == order[:len(plan["tiers"][name])]
    smoke = {(by_id[i]["levels"]["magnet_shape"], by_id[i]["levels"]["slot_shape"]) for i in plan["tiers"]["smoke"]}
    assert len({magnet for magnet, _ in smoke}) >= 4 and len({slot for _, slot in smoke}) >= 4, "the smoke tier solves several new shapes"
    quick = {by_id[i]["levels"][key] for i in plan["tiers"]["quick"] for key in ("magnet_shape", "slot_shape")}
    assert quick == {c["levels"][key] for c in cells for key in ("magnet_shape", "slot_shape")}, "the quick tier solves every shape"
    # Every shape cell, and only a shape cell, has a run time of its own; the times of 2.0 are as they were.
    shape_motors = {motor for motor, *_ in grid.SHAPE_MOTORS}
    first = [c for c in cells if c["point"] != grid.FOLLOW_UP]
    assert set(SHAPE_SECONDS) == {c["id"] for c in first if c["motor"] in shape_motors} and not set(SHAPE_SECONDS) & set(SECONDS)
    assert set(FOLLOW_UP_SECONDS) == {c["id"] for c in cells if c["point"] == grid.FOLLOW_UP}
    assert all(value > 0 for value in (*SHAPE_SECONDS.values(), *FOLLOW_UP_SECONDS.values()))
    assert grid_run.reference_seconds(cells) == {**SECONDS, **SHAPE_SECONDS, **FOLLOW_UP_SECONDS}
    with pytest.raises(ValueError, match="No reference run time for new_motor@rated"):
        grid_run.reference_seconds([{"id": "new_motor@rated"}])


def _result(shapes, mesher="magnetomesh"):
    return {
        "summary": {
            "avg_torque_Nm": 2.5, "torque_ripple_pct": 12.0, "Kt_Nm_per_A": 0.05, "back_emf_fundamental_V": 7.7, "back_emf_thd_pct": 3.5,
            "Ke_Vs_per_rad_mech": 0.034, "lambda_pm_Wb": 0.0086, "peak_flux_density_teeth_T": 1.4, "peak_flux_density_yoke_T": 1.1,
            "dq_flux_linkage": {"lambda_d_Wb": 0.0086, "lambda_q_Wb": 0.0039},
            "cogging": {"peak_to_peak_Nm": 0.27, "first_harmonic_Nm": 0.13, "mean_Nm": -0.0002},
        },
        "back_emf_waveform": {"electrical_angle_deg": ANGLES, "phase_a_V": [0.0, 7.7, 0.0, -7.7], "phase_b_V": [6.7, -3.8, -6.7, 3.8],
                              "phase_c_V": [-6.7, -3.8, 6.7, 3.8]},
        "cogging_torque_waveform": {"electrical_angle_deg": ANGLES, "torque_Nm": [0.0, 0.13, 0.0, -0.13]},
        "torque_waveform": {"electrical_angle_deg": ANGLES, "torque_Nm": [2.4, 2.6, 2.4, 2.6]},
        "solve_metadata": {"mesher": mesher, "torque_method": "weighted_stress", "mesh_element_count": 35434, "solver_name": "magneto2d-rust-0.6.1",
                           "mesh_source_detail": "geometry_ir_magnetomesh" if mesher == "magnetomesh" else None, "geometry_shapes": shapes},
    }


def _fake_run(monkeypatch, tmp_path: Path, environments, mesher=None):
    """Replace the solve by a worker that writes a measurement, meshed as its request asks or by ``mesher``."""

    binary = tmp_path / "magneto2d"
    binary.write_text("", encoding="utf-8")

    def run(command_line, **kwargs):
        environments.append(kwargs["env"])
        for index, part in enumerate(command_line):
            if part == "--job":
                request, output = Path(command_line[index + 1]), Path(command_line[index + 2])
                cell_request = json.loads(request.read_text(encoding="utf-8"))
                output.write_text(json.dumps({
                    "status": "COMPLETE", "error": None, "request_sha256": sha(request), "identity_before": cell_request["identity"],
                    "identity_after": cell_request["identity"], "runtime_s": 12.34,
                    "result": _result(BREAD_LOAF if "bread_loaf" in str(request) else {"slot": BREAD_LOAF["slot"]},
                                      mesher or cell_request["config"]["solve_params"]["mesher"]),
                }), encoding="utf-8")
        return argparse.Namespace(returncode=0)

    monkeypatch.setattr("backend.magneto2d_adapter.ensure_magneto2d_binary", lambda: binary)
    monkeypatch.setattr(grid_run, "identity", lambda binary, protocol_version: dict(IDENTITY))
    monkeypatch.setattr(grid_run, "subprocess", argparse.Namespace(run=run, STDOUT=grid_run.subprocess.STDOUT))


def test_a_run_of_2_1_solves_experimental_shapes_and_says_which(monkeypatch, tmp_path: Path, spec, plan) -> None:
    monkeypatch.delenv("COILEM_EXPERIMENTAL_SHAPES", raising=False)
    environments = []
    _fake_run(monkeypatch, tmp_path, environments)
    by_id = {cell["id"]: cell for cell in plan["cells"]}
    selected = grid_run.select(plan, motors=["spm_8p12s_concentrated_bread_loaf", "spm_8p12s_concentrated"])

    manifest = grid_run.execute(tmp_path / "out", selected, by_id, min_free_gb=0, version=grid.SHAPES_VERSION)
    found = grid_run.results(tmp_path / "out", manifest, by_id)

    assert environments and all(env["COILEM_EXPERIMENTAL_SHAPES"] == "1" for env in environments)
    assert manifest["selection"]["suite_version"] == found["suite_version"] == "2.1.3"
    assert found["cells"]["spm_8p12s_concentrated_bread_loaf@rated"]["geometry_shapes"] == BREAD_LOAF
    text = grid_run.markdown(found, "Solved two motors.")
    assert "coilEM" in text and "benchmark 2.1.3" in text and "The meshes are made by MagnetoMesh." in text
    assert "Experimental geometry, with no qualification record yet: bread_loaf (1 motor)." in text
    assert "## spm_8p12s_concentrated_bread_loaf" in text and "no reference value" in text

    # A run of 2.0 passes the caller's setting through as it is, and its results name no shapes.
    environments.clear()
    old = grid_run.plan(spec)
    old_by_id = {cell["id"]: cell for cell in old["cells"]}
    again = grid_run.execute(tmp_path / "old", grid_run.select(old, motors=["spm_8p12s_concentrated"]), old_by_id, min_free_gb=0)
    assert all("COILEM_EXPERIMENTAL_SHAPES" not in env for env in environments)
    rows = grid_run.results(tmp_path / "old", again, old_by_id)
    assert rows["suite_version"] == "2.0.0" and all("geometry_shapes" not in row for row in rows["cells"].values())
    text = grid_run.markdown(rows, "Solved one motor.")
    assert "Experimental" not in text and "The meshes are made by Gmsh." in text


def test_2_1_is_meshed_by_magnetomesh_and_2_0_by_gmsh_unless_a_run_names_the_other(spec, cells) -> None:
    def meshers(found):
        return {c["config"]["solve_params"]["mesher"] for c in found}

    assert meshers(cells) == {"magnetomesh"} and meshers(grid.cells(spec)) == {"gmsh"}
    for version in grid.SUITES.values():
        gmsh, native = (grid.cells(spec, version=version, mesher=name) for name in ("gmsh", "magnetomesh"))
        assert (meshers(gmsh), meshers(native)) == ({"gmsh"}, {"magnetomesh"})
        for one, other in zip(gmsh, native, strict=True):
            # The mesher is all that differs, and the request hash says so. The order and the tiers do not depend on it.
            assert one["config_sha256"] != other["config_sha256"] and one["levels"] == other["levels"]
            assert {**one["config"], "solve_params": {**one["config"]["solve_params"], "mesher": "magnetomesh"}} == other["config"]
        assert grid_run.plan(spec, version=version, mesher="gmsh")["order"] == grid_run.plan(spec, version=version, mesher="magnetomesh")["order"]
    with pytest.raises(ValueError, match="Unknown mesher 'triangle'"):
        grid.cells(spec, mesher="triangle")


def test_the_public_solver_accepts_every_request_with_either_mesher(spec, experimental) -> None:
    import copy

    from backend.public_policy import parse_public_solve_request

    for mesher in grid.MESHERS:
        for cell in grid.cells(spec, version=grid.SHAPES_VERSION, mesher=mesher):
            config, _, solver = parse_public_solve_request(copy.deepcopy(cell["config"]))
            assert solver == "magneto2d" and config.solve_params.mesher == mesher, cell["id"]


def test_candidate_checks_every_level_and_operating_point_without_changing_the_grid(plan):
    by_id = {cell["id"]: cell for cell in plan["cells"]}
    selected = grid_run.select(plan, tier="candidate")
    assert len(selected) == len(set(selected)) == 20
    assert grid_run.select(plan) == plan["order"] and len(plan["order"]) == 207
    with pytest.raises(ValueError, match="complete 2.1 plan"):
        grid_run.select({**plan, "order": [k for k in plan["order"] if k != selected[0]]}, tier="candidate")
    assert len(grid_run.select(plan, tier="smoke")) == 27
    assert {by_id[k]["point"] for k in selected} == set(grid.POINTS)
    for key, *_ in grid.factors(grid.SHAPES_VERSION):
        assert {by_id[k]["levels"][key] for k in selected} == {cell["levels"][key] for cell in plan["cells"]}, key
    for rotor in {cell["levels"]["rotor"] for cell in plan["cells"]}:
        assert {by_id[k]["levels"]["excitation"] == "zero current" for k in selected
                if by_id[k]["levels"]["rotor"] == rotor} == {True, False}


def test_candidate_command_and_resume_keep_the_same_cases(tmp_path, capsys, experimental):
    args = ["--suite", "2.1", "--candidate", "--mesher", "magnetomesh", "--list"]
    assert command.main(args) == 0
    first = capsys.readouterr().out
    assert "20 candidate cases" in first and "20 cells, about " in first
    for wrong in (["--candidate", "--list"], [*args, "--motor", "spm_4p12s_simple"],
                  [*args, "--budget", "12"], [*args, "--smoke"]):
        with pytest.raises(SystemExit):
            command.main(wrong)
    options = {"suite": grid.SHAPES_VERSION, "tier": "candidate", "budget_min": None,
               "motors": [], "mesher": "magnetomesh"}
    resume = ["--resume", "--out", str(tmp_path), "--list"]
    path = tmp_path / grid_run.OPTIONS_FILE
    path.write_text(json.dumps(options), encoding="utf-8")
    assert command.main(resume) == 0
    assert capsys.readouterr().out == first
    with pytest.raises(SystemExit):
        command.main([*resume, "--quick"])
    path.write_text(json.dumps({**options, "tier": None}), encoding="utf-8")
    with pytest.raises(SystemExit):
        command.main([*resume, "--candidate"])


def test_the_command_picks_the_mesher(monkeypatch, tmp_path: Path, capsys) -> None:
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")  # the command sets it for its own process
    monkeypatch.delenv("COILEM_MESHER", raising=False)

    def listed(*arguments):
        assert command.main(["--motor", "spm_4p12s_simple", "--list", *arguments]) == 0
        return capsys.readouterr().out.split("meshed by ", 1)[1].split(".", 1)[0]

    assert listed("--suite", "2.1") == "MagnetoMesh" and listed("--suite", "2.0") == listed() == "Gmsh"
    assert listed("--suite", "2.1", "--mesher", "gmsh") == "Gmsh" and listed("--mesher", "magnetomesh") == "MagnetoMesh"
    # A source checkout's COILEM_MESHER is the mesher of a run that names none, and an installed coilEM ignores it.
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    assert listed() == "MagnetoMesh" and listed("--mesher", "gmsh") == "Gmsh"
    monkeypatch.setenv("COILEM_MESHER", "gmsh")
    assert listed("--suite", "2.1") == "Gmsh"
    monkeypatch.setattr(grid_run, "source_checkout_root", lambda: None)
    assert listed("--suite", "2.1") == "MagnetoMesh"
    with pytest.raises(SystemExit):
        command.main(["--mesher", "triangle", "--list"])
    assert "invalid choice" in capsys.readouterr().err

    # A stopped run keeps its mesher, and one from before the option was meshed by Gmsh.
    for saved, name in (({"mesher": "magnetomesh"}, "MagnetoMesh"), ({}, "Gmsh")):
        options = {"suite": grid.SHAPES_VERSION, "tier": None, "budget_min": None, "motors": ["spm_4p12s_simple"], **saved}
        (tmp_path / grid_run.OPTIONS_FILE).write_text(json.dumps(options), encoding="utf-8")
        assert command.main(["--resume", "--out", str(tmp_path), "--list"]) == 0
        assert f"meshed by {name}." in capsys.readouterr().out
        same, other = ("magnetomesh", "gmsh") if saved else ("gmsh", "magnetomesh")
        assert command.main(["--resume", "--out", str(tmp_path), "--mesher", same, "--list"]) == 0
        capsys.readouterr()
        with pytest.raises(SystemExit):
            command.main(["--resume", "--out", str(tmp_path), "--mesher", other, "--list"])
        assert f"is meshed by {name}" in capsys.readouterr().err


@pytest.mark.parametrize("mesher, detail", [("gmsh", "geometry_ir"), ("magnetomesh", "geometry_ir_magnetomesh")])
def test_mesher_is_explicit_even_when_source_detail_is_absent(mesher, detail):
    cell = {"id": "motor@rated", "config": {"solve_params": {"mesher": mesher}}}
    grid_run.check_mesher(cell, {"solve_metadata": {"mesher": mesher}})
    grid_run.check_mesher(cell, {"solve_metadata": {"mesher": mesher, "mesh_source_detail": detail,
                                                     "geometry_shapes": {"mesh": {"id": mesher}}}})


@pytest.mark.parametrize("metadata, message", [
    (None, "solve_metadata.mesher"),
    ({}, "solve_metadata.mesher"),
    ({"mesh_source_detail": "geometry_ir"}, "solve_metadata.mesher"),
    ({"mesher": "triangle"}, "solve_metadata.mesher"),
    ({"mesher": "magnetomesh"}, "meshed by MagnetoMesh"),
    ({"mesher": "gmsh", "mesh_source_detail": "triangle_stator_gmsh_rotor"}, "mesh_source_detail"),
    ({"mesher": "gmsh", "mesh_source_detail": "geometry_ir_magnetomesh"}, "mesh_source_detail"),
    ({"mesher": "gmsh", "geometry_shapes": {"mesh": {"id": "magnetomesh"}}}, "geometry_shapes.mesh"),
])
def test_missing_unknown_or_contradictory_metadata_cannot_pass_as_gmsh(metadata, message):
    cell = {"id": "motor@rated", "config": {"solve_params": {"mesher": "gmsh"}}}
    with pytest.raises(ValueError, match=message):
        grid_run.check_mesher(cell, {"solve_metadata": metadata})


def test_a_cell_meshed_by_the_other_mesher_is_an_error_not_a_result(monkeypatch, tmp_path: Path, spec) -> None:
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    monkeypatch.setenv("COILEM_MESHER", "magnetomesh")
    for asked, made in (("gmsh", "MagnetoMesh"), ("magnetomesh", "Gmsh")):
        environments = []
        _fake_run(monkeypatch, tmp_path, environments, mesher=made.lower())
        plan_ = grid_run.plan(spec, version=grid.SHAPES_VERSION, mesher=asked)
        by_id = {cell["id"]: cell for cell in plan_["cells"]}
        out = tmp_path / asked
        manifest = grid_run.execute(out, ["spm_4p12s_simple@rated"], by_id, min_free_gb=0, version=grid.SHAPES_VERSION)
        assert all("COILEM_MESHER" not in env for env in environments), "the request names the mesher, not the environment"
        row = grid_run.results(out, manifest, by_id)["cells"]["spm_4p12s_simple@rated"]
        assert manifest["status"] == "INCOMPLETE" and row["status"] == "ERROR" and "values" not in row
        assert row["error"] == f"spm_4p12s_simple@rated: meshed by {made}, but the run asked for {grid.MESHERS[asked]}"


def test_a_small_cogging_torque_is_solved_on_both_meshes_and_a_report_gives_both(monkeypatch, tmp_path: Path, spec, cells) -> None:
    from backend.models import MotorConfig
    from backend.sweep_planning import loaded_angle_grid

    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")  # as the command sets it: the PDF draws every motor
    by_id = {cell["id"]: cell for cell in cells}
    again = [cell for cell in cells if cell["point"] == grid.FOLLOW_UP]
    assert sorted(cell["motor"] for cell in again) == sorted(grid.SMALL_COGGING_MOTORS) and len(again) == 6
    assert not any(cell["point"] == grid.FOLLOW_UP for cell in grid.cells(spec)), "Benchmark 2.0 is unchanged"
    for cell in again:
        first = by_id[f"{cell['motor']}@open_circuit"]["config"]
        assert (first["solve_params"]["mesh_density"], cell["config"]["solve_params"]["mesh_density"]) == ("normal", "very_fine")
        # Only the mesh differs, and the outputs: the cogging torque alone, so the solve needs only its positions.
        outputs = {**first["solve_options"], "back_emf": False, "thd_analysis": False, "losses_efficiency": False}
        assert cell["config"] == {**first, "solve_params": {**first["solve_params"], "mesh_density": "very_fine"}, "solve_options": outputs}
        assert len(loaded_angle_grid(MotorConfig.model_validate(cell["config"]))) == 1, "no loaded sweep beside the cogging sweep"
    assert set(grid.reports(grid.FOLLOW_UP)) == {name for name in grid.reports("open_circuit") if name.startswith("cogging_")}
    assert grid.curve_shapes(grid.FOLLOW_UP) == {"cogging_torque": ("torque_Nm",)}

    _fake_run(monkeypatch, tmp_path, [])
    motor = "spm_outer_30p27s_hub"
    selected = [f"{motor}@{point}" for point in ("open_circuit", "rated", grid.FOLLOW_UP)]
    manifest = grid_run.execute(tmp_path / "out", selected, by_id, min_free_gb=0, version=grid.SHAPES_VERSION)
    found = grid_run.results(tmp_path / "out", manifest, by_id)
    text = grid_run.markdown(found, "Solved one motor.")
    speed = f"| Back-EMF at {found['cells'][selected[0]]['operating_point']['speed_rpm']:g} rpm"
    assert grid.SMALL_COGGING_NOTE in text and f"{speed} |" in text and "| Cogging torque, very fine mesh |" in text
    rows = [found["cells"][cell_id] for cell_id in reversed(selected)]
    # One chart holds both cogging curves, and the overview has the loaded value of the loaded solve.
    charts = dict(grid_pdf.charts(rows))
    assert list(charts) == ["Phase back-EMF (V)", "Cogging torque (N·m)", "Torque (N·m)"]
    assert [label for label, _, _ in charts["Cogging torque (N·m)"]] == ["Normal mesh", "Very fine mesh"]
    alone = dict(grid_pdf.charts(rows[:1]))
    assert list(alone) == ["Cogging torque (N·m)"] and [label for label, _, _ in alone["Cogging torque (N·m)"]] == ["Cogging torque"]
    fine, loaded, first = rows
    fine = {**fine, "values": {"cogging_peak_to_peak_Nm": 0.04542}}
    first = {**first, "values": {**first["values"], "cogging_peak_to_peak_Nm": 0.04988}}
    header, overview = grid_pdf._overview({motor: [fine, loaded, first]})
    assert header[2:4] == ["Cogging torque, peak to peak (N·m)", "Very fine cogging, peak to peak (N·m)"]
    assert overview[1:6] == ["7.7", "0.04988", "0.04542", "2.5", "12"]
    # A quick tier can select only the retest. Neither solve can stand in for the other.
    assert grid_pdf._overview({motor: [fine]})[1][1:5] == ["", "", "0.04542", ""]
    failed = {"point": grid.FOLLOW_UP, "status": "ERROR"}
    assert grid_pdf._overview({motor: [first, failed]})[1][1:5] == ["7.7", "0.04988", "", ""]
    assert grid_pdf._overview({motor: [first, loaded]})[1][1:5] == ["7.7", "0.04988", "2.5", "12"]
    assert grid_run.pdf(found, "Solved one motor.").startswith(b"%PDF")
    assert grid.small_cogging_note([row for row in rows if row["point"] != grid.FOLLOW_UP]) == []
    # The second solve does not hide the note on the distributed windings, which are on that mesh in every cell.
    every = [{"motor": c["motor"], "point": c["point"], "operating_point": grid.operating_point(c["config"])} for c in cells]
    assert grid.distributed_note(every) == [grid.DISTRIBUTED_NOTE]


def test_the_experimental_note_names_radial_magnets_and_counts_motors() -> None:
    radial = {"magnet": {"id": "arc", "status": "experimental", "magnetization": "radial"}, "slot": {"id": "round_bottom", "status": "experimental"}}
    rows = [{"motor": "a", "geometry_shapes": radial}, {"motor": "a", "geometry_shapes": radial},
            {"motor": "b", "geometry_shapes": {"slot": {"id": "round_bottom", "status": "experimental"}}},
            {"motor": "c", "geometry_shapes": {"slot": {"id": "parallel_tooth", "status": "qualified"}}}, {"motor": "d"}]
    assert grid.experimental_note(rows) == [
        "Experimental geometry, with no qualification record yet: arc with radial magnetization (1 motor); round_bottom (2 motors)."]
    assert grid.experimental_note(rows[3:]) == []


def test_a_shape_motors_picture_shows_and_names_its_shape(spec, experimental) -> None:
    base = grid_picture.picture(grid.motor_fixture(spec, "spm_8p12s_concentrated"))
    assert base["facts"][1] == "inner rotor, surface magnets" and base["facts"][2] == "concentrated winding, 1 layer"
    loaf = grid_picture.picture(grid.motor_fixture(spec, "spm_outer_14p12s_drone_bread_loaf_constant_tooth"))
    assert loaf["facts"][1] == "outer rotor, bread-loaf surface magnets"
    assert loaf["facts"][2] == "concentrated winding, 2 layers, teeth of constant width"
    # A flat-backed magnet keeps the air gap of the arc magnet it replaces, and the picture says so.
    for motor, origin, change, _ in grid.SHAPE_MOTORS:
        gap = grid_picture.picture(grid.motor_fixture(spec, motor))["facts"][3].split(", ")[1]
        assert gap == grid_picture.picture(grid.motor_fixture(spec, origin))["facts"][3].split(", ")[1], motor
    radial = grid_picture.picture(grid.motor_fixture(spec, "spm_8p12s_concentrated_radial"))
    assert radial["facts"][1] == "inner rotor, surface magnets, magnetized radially"
    assert [shape["loops"] for shape in radial["shapes"]] == [shape["loops"] for shape in base["shapes"]], "the same outline"
    slot = grid_picture.picture(grid.motor_fixture(spec, "ipm_vshape_8p12s_u_slot"))
    assert slot["facts"][1:3] == ["inner rotor, V-shape interior magnets", "concentrated winding, 1 layer, round-bottom slots"]
    assert list(grid_picture.registered(spec)) == [motor for motor, _, _ in grid.MOTORS]
    every = grid_picture.registered(spec, version=grid.SHAPES_VERSION)
    assert list(every) == [motor for motor, *_ in grid.motors(grid.SHAPES_VERSION)] and len(every) == len(grid.MOTORS) + len(grid.SHAPE_MOTORS)


def test_the_page_about_the_shape_motors_gives_the_size_of_2_1_and_every_motor(cells) -> None:
    from tools import benchmark_design

    page = benchmark_design.current(benchmark_design.SHAPES_DOCUMENT)
    assert f"with {len(grid.SHAPE_MOTORS)} more motors" in page and f"{len(cells)} cells in all" in page
    assert "COILEM_EXPERIMENTAL_SHAPES=1" in page and "no reference value and no verdict" in page
    for motor, base, _, points in grid.SHAPE_MOTORS:
        assert f"| `{motor}` | `{base}` |" in page and all(f"`{motor}@{point}`" in page for point in points), motor
    assert benchmark_design.check() == [], "the committed pages are the generated ones"
    # The page of Benchmark 2.0 says nothing of the shape motors: its suite is unchanged.
    assert "bread_loaf" not in benchmark_design.current(benchmark_design.GRID_DOCUMENT)
    assert all(f"`{motor}`" in page for motor in grid.SMALL_COGGING_MOTORS) and f"@{grid.FOLLOW_UP}`" in page
    assert "is meshed by MagnetoMesh" in page and "`--mesher gmsh`" in page
    old = benchmark_design.current(benchmark_design.GRID_DOCUMENT)
    assert "Benchmark 2.0 is meshed by Gmsh" in old and grid.FOLLOW_UP not in old
    assert "BENCHMARK_2_1.md" in (Path(__file__).resolve().parents[1] / "docs" / "COMMAND_LINE.md").read_text(encoding="utf-8")


def test_the_command_lists_2_1_and_keeps_a_folder_to_its_version(monkeypatch, tmp_path: Path, capsys) -> None:
    # The command switches experimental shapes on for its own process: put the setting back after this test.
    monkeypatch.delenv("COILEM_EXPERIMENTAL_SHAPES", raising=False)
    assert command.main(["--suite", "2.1", "--motor", "spm_8p12s_concentrated_inset", "--list"]) == 0
    assert os.environ["COILEM_EXPERIMENTAL_SHAPES"] == "1"
    listed = capsys.readouterr().out
    assert "spm_8p12s_concentrated_inset" in listed and "angle_30" in listed and "3 cells" in listed
    with pytest.raises(SystemExit):
        command.main(["--suite", "2.0", "--motor", "spm_8p12s_concentrated_inset", "--list"])
    assert "unknown motor" in capsys.readouterr().err
    assert command.main(["--suite", "2.1", "--list"]) == 0
    assert f"{CELLS} cells" in capsys.readouterr().out

    (tmp_path / grid_run.OPTIONS_FILE).write_text(json.dumps({"suite": "2.1.0"}))
    with pytest.raises(SystemExit):
        command.main(["--suite", "2.0", "--out", str(tmp_path)])
    assert "belongs to another benchmark" in capsys.readouterr().err
