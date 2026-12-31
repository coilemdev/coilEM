"""Meshes travel from the mesh workers to the solves as finished text, with nothing changed on the way."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from backend import solver, sweep_planning
from backend.magneto2d_adapter import (
    Magneto2DUnsupportedError,
    _validate_non_spm_imported_physics_artifact,
    run_magneto2d_report,
)
from backend.mesh_evidence import _sha256_json, build_solve_mesh_evidence, solve_mesh_text
from backend.models import MotorConfig
from backend.packed_mesh import PackedSolveMesh, unpacked
from backend.steel_flux_metrics import steel_flux_density_rms_from_frames

ROOT = Path(__file__).resolve().parents[1]
SPM = ROOT / "benchmarks/abcd-v1.9/fixtures/spm_8p12s_concentrated__baseline__native.json"
VSHAPE = ROOT / "frontend/src/public/examples/validation_ipm_10p_v_shape_medium.openem"


def config_from(path: Path, **solve) -> MotorConfig:
    data = json.loads(path.read_text(encoding="utf-8"))
    config = MotorConfig.model_validate(data.get("config", data))
    for key, value in {"mesh_density": "coarse", "symmetry": "auto", **solve}.items():
        setattr(config.solve_params, key, value)
    return config


def exact(value) -> str:
    """Text that tells 0.0 from -0.0 and keeps the order of keys."""
    return json.dumps(value)


@pytest.fixture(autouse=True, params=["gmsh", "magnetomesh"])
def mesher(request, monkeypatch):
    """Both meshers hand their meshes over in this one way, so each test runs with both."""
    if request.param == "gmsh":
        pytest.importorskip("gmsh")
    monkeypatch.setenv("COILEM_MESHER", request.param)


def test_text_is_shared_with_the_hashes_but_keeps_every_value():
    signed = [[-0.0, 1.5], [0.0, -0.0]] * 200
    plain = [[1e-05, 1e16], [0.1, -2.0]] * 200
    names = ["magnet 0", 'a:-0.0,"b"', "Läufer"] * 200
    artifact = {
        "zeta": 1, "mesh": {"nodes": signed, "again": plain}, "names": names,
        "contract": {"regions": [{"b": -0.0, "a": None}] * 200}, "empty": [], "none": None,
    }
    cache: dict = {}
    assert _sha256_json(artifact, cache) == _sha256_json(artifact)
    text = solve_mesh_text(artifact, cache)
    assert exact(json.loads(text)) == exact(artifact)
    assert exact(json.loads(solve_mesh_text(artifact, {}))) == exact(artifact)
    # Writing the text leaves the hashes as they were.
    assert _sha256_json(artifact, cache) == _sha256_json(artifact)


@pytest.mark.weekly
@pytest.mark.parametrize("fixture", [SPM, VSHAPE])
def test_worker_packs_the_meshes_it_would_have_returned(fixture):
    config = config_from(fixture)
    payload = config.model_dump(mode="json")
    slot = 360.0 / config.stator.slot_count
    lanes, derived = (True, True), [(2.0 + slot, True, True), (2.0 + 2 * slot, False, True)]
    plain = solver._prepare_gmsh_mesh_group_in_subprocess(payload, 2.0, lanes, derived)

    for reuse in (False, True):
        packed = solver._prepare_packed_mesh_group_in_subprocess(payload, 2.0, lanes, derived, reuse_solutions=reuse)
        assert exact(packed["artifact"].unpack()) == exact(plain["artifact"])
        assert exact(packed["noload_artifact"].unpack()) == exact(
            solver._zero_current_solve_mesh_artifact(plain["artifact"])
        )
        assert packed["evidence"] == plain["evidence"]
        # The evidence describes the very text that is sent.
        assert build_solve_mesh_evidence(packed["artifact"].unpack()) == plain["evidence"][0]
        for (mesh, _ms, evidence, noload, match), (artifact, _plain_ms, plain_evidence) in zip(
            packed["derived"], plain["derived"], strict=True
        ):
            assert exact(mesh.unpack()) == exact(artifact)
            assert evidence == plain_evidence
            if reuse:
                assert noload is None, "a reused no-load solution needs no mesh text"
            else:
                assert exact(noload.unpack()) == exact(solver._zero_current_solve_mesh_artifact(artifact))
                assert match is False
        if reuse:
            assert packed["derived"][0][4] == solver.slot_current_pattern_matches(
                plain["artifact"], plain["derived"][0][0]
            )


def test_packed_mesh_solves_as_the_same_mesh_and_keeps_the_same_files(tmp_path):
    config = config_from(VSHAPE)
    artifact, _ = solver._GmshMeshProducer.build(config, 2.0)
    results = {}
    for name, mesh in (("dict", artifact), ("packed", PackedSolveMesh.pack(artifact))):
        report = run_magneto2d_report(
            config, sweep=False, rotor_angle_deg=2.0, solve_mesh_artifact=mesh,
            persist_artifacts_dir=tmp_path / name, artifact_prefix="p",
        )
        results[name] = report["results"]["torque_nm"]
    assert results["packed"] == pytest.approx(results["dict"], rel=1e-12)
    kept = {name: sorted(path.name for path in (tmp_path / name).iterdir()) for name in results}
    assert kept["packed"] == kept["dict"] and "p_mesh.json" in kept["packed"]
    for file in ("p_mesh.json", "p_provenance.json", "p_input.json"):
        assert json.loads((tmp_path / "packed" / file).read_text()) == json.loads((tmp_path / "dict" / file).read_text())


def test_cache_shares_a_packed_mesh_and_packs_a_plain_one():
    solver.clear_per_angle_gmsh_mesh_cache()
    try:
        plain = {"mesh": {"nodes": [[0.0, -0.0]]}}
        packed = PackedSolveMesh.pack(plain)
        solver._angle_mesh_cache_store("scope", 0, packed)
        solver._angle_mesh_cache_store("scope", 1, plain)
        cached = solver._angle_mesh_cache_take_all("scope", [0, 1])
        assert cached[0] is packed
        assert isinstance(cached[1], PackedSolveMesh) and cached[1].unpack() == plain
        assert exact(unpacked(cached[0])) == exact(unpacked(cached[1])) == exact(plain)
        assert unpacked(packed) is not unpacked(packed), "every reader gets objects of its own"
    finally:
        solver.clear_per_angle_gmsh_mesh_cache()


def test_worker_makes_the_checks_a_solve_makes(monkeypatch):
    """The solving process trusts a packed mesh, so a broken one must stop in the worker."""
    config = config_from(VSHAPE)
    build = solver._GmshMeshProducer.build

    def broken(*args, **kwargs):
        artifact, ms = build(*args, **kwargs)
        index = artifact["mesh"]["regions"].index("Magnet")
        artifact["element_magnetization"][index] = None
        return artifact, ms

    monkeypatch.setattr(solver._GmshMeshProducer, "build", staticmethod(broken))
    with pytest.raises(Magneto2DUnsupportedError, match="magnetization metadata for magnet element"):
        solver._prepare_packed_mesh_group_in_subprocess(config.model_dump(mode="json"), 2.0, (True, False), [])


def test_element_checks_still_name_the_first_bad_element():
    config = config_from(VSHAPE)
    artifact, _ = solver._GmshMeshProducer.build(config, 2.0)
    _validate_non_spm_imported_physics_artifact(config, artifact)
    ids = artifact["element_region_ids"]
    for value, message in (("nowhere", "metadata for element 7 region nowhere"), (None, "metadata for element 7 region missing")):
        changed = {**artifact, "element_region_ids": [*ids[:7], value, *ids[8:]]}
        with pytest.raises(Magneto2DUnsupportedError, match=message):
            _validate_non_spm_imported_physics_artifact(config, changed)
    regions = artifact["mesh"]["regions"]
    wrong = "Airgap" if regions[9] != "Airgap" else "Magnet"
    changed = {**artifact, "mesh": {**artifact["mesh"], "regions": [*regions[:9], wrong, *regions[10:]]}}
    with pytest.raises(Magneto2DUnsupportedError, match="kind mismatch for element 9"):
        _validate_non_spm_imported_physics_artifact(config, changed)


def test_sweep_repeats_from_the_packed_cache(monkeypatch):
    """A second operating point re-bakes the cached meshes and matches a fresh solve of it."""
    monkeypatch.setenv("COILEM_MAGNETO2D_GMSH_PRODUCER_WORKERS", "2")
    solver.clear_per_angle_gmsh_mesh_cache()

    def sweep(angle: float) -> list[float]:
        config = config_from(SPM, current_angle_deg=angle, rotor_step_deg=30.0, rotor_sweep_range_deg=120.0)
        for option in ("cogging_torque", "losses_efficiency", "back_emf", "thd_analysis", "flux_density"):
            setattr(config.solve_options, option, False)
        return list(solver.Magneto2DSolver(visual_outputs=False).solve(config).torque_waveform.torque_Nm)

    try:
        first = sweep(0.0)
        assert solver._PER_ANGLE_GMSH_MESH_CACHE
        assert all(isinstance(mesh, PackedSolveMesh) for mesh in solver._PER_ANGLE_GMSH_MESH_CACHE.values())
        warm = sweep(20.0)
        solver.clear_per_angle_gmsh_mesh_cache()
        assert warm == pytest.approx(sweep(20.0), rel=1e-12)
        assert not math.isclose(warm[0], first[0], rel_tol=1e-3)
    finally:
        solver.clear_per_angle_gmsh_mesh_cache()


@pytest.mark.weekly
@pytest.mark.parametrize(("cogging_only", "positions"), [(False, 2), (True, 2), (False, 1)])
def test_a_solve_that_saves_memory_gives_the_same_numbers(monkeypatch, cogging_only, positions):
    """The benchmark's very fine solves: few positions at once and nothing kept that no later step reads."""
    monkeypatch.setitem(sweep_planning.COGGING_POSITIONS_PER_PERIOD, "custom", 8)
    config = config_from(SPM, rotor_step_deg=30.0, rotor_sweep_range_deg=360.0)
    for option in ("losses_efficiency", "thd_analysis", "flux_density"):
        setattr(config.solve_options, option, False)
    config.solve_options.cogging_torque = True
    config.solve_options.torque_sweep = config.solve_options.back_emf = not cogging_only
    real_aggregate, real_groups = solver._aggregate_per_angle_mesh_sweep, solver._mesh_groups_as_solved
    real_wait = solver._wait_for_mesh_capacity
    swept, limits = [], []

    def aggregate(config, loaded, no_load, *args, **kwargs):
        swept.append((loaded, no_load or []))
        return real_aggregate(config, loaded, no_load, *args, **kwargs)

    def groups(jobs, submit, solve_futures, limit, *args):
        limits.append(limit)
        return real_groups(jobs, submit, solve_futures, limit, *args)

    def one_by_one(futures, workers, check_cancelled):
        limits.append(workers)
        return real_wait(futures, workers, check_cancelled)

    monkeypatch.setattr(solver, "_aggregate_per_angle_mesh_sweep", aggregate)
    monkeypatch.setattr(solver, "_mesh_groups_as_solved", groups)
    monkeypatch.setattr(solver, "_wait_for_mesh_capacity", one_by_one)

    def solve(**options):
        solver.clear_per_angle_gmsh_mesh_cache()
        result = solver.Magneto2DSolver(visual_outputs=False, **options).solve(config.model_copy(deep=True))
        return result.model_dump(mode="json", exclude={"solve_metadata"})

    try:
        usual = solve()
        assert solver._PER_ANGLE_GMSH_MESH_CACHE and not limits
        saving = solve(keep_meshes=False, max_positions=positions)
        different = {key for key in usual if key != "summary" and saving[key] != usual[key]}
        different |= {key for key, value in usual["summary"].items() if saving["summary"][key] != value}
        assert different <= {"solve_time_s"}
        assert set(limits) == {positions}
        assert not solver._PER_ANGLE_GMSH_MESH_CACHE and not solver._NOLOAD_REPORT_CACHE
        assert usual["field_line_plot"]
        if cogging_only:
            # The app's run draws every cogging position. This one reads the same flux densities without drawing them.
            frames = solver.Magneto2DSolver().solve(config.model_copy(deep=True)).field_line_frames
            rms = steel_flux_density_rms_from_frames(frames)
            assert len(frames) > 2 and not usual["field_line_frames"]
            for part in ("teeth", "yoke"):
                assert usual["summary"][f"rms_flux_density_{part}_T"] == pytest.approx(rms[part], rel=1e-9)
        for loaded, no_load in swept:
            pictures = ["field_plot" in report for report in loaded]
            assert pictures[0] and (len(pictures) == 1 or sum(pictures) <= len(pictures) / 2)
            assert not any("field_plot" in report for report in no_load)
    finally:
        solver.clear_per_angle_gmsh_mesh_cache()


def test_a_failed_reuse_solves_a_mesh_that_is_checked_again(monkeypatch):
    """A worker does not check the meshes it expects to be reused, so their real solves must."""
    monkeypatch.setenv("COILEM_MAGNETO2D_GMSH_PRODUCER_WORKERS", "2")
    config = config_from(SPM, rotor_step_deg=30.0, rotor_sweep_range_deg=360.0)
    for option in ("cogging_torque", "losses_efficiency", "thd_analysis", "flux_density"):
        setattr(config.solve_options, option, False)
    config.solve_options.back_emf = True
    real_solve, real_derive = solver.run_magneto2d_report, solver.derive_congruent_solve_report
    solved: list[tuple[str, tuple[bool, float]]] = []

    def record(config, **kwargs):
        # A position can reuse its no-load solve and still need a loaded one.
        position = (config.solve_params.current_amplitude_A == 0.0, kwargs["rotor_angle_deg"])
        solved.append((type(kwargs["solve_mesh_artifact"]).__name__, position))
        return real_solve(config, **kwargs)

    def run(derive) -> list[float]:
        solved.clear()
        monkeypatch.setattr(solver, "run_magneto2d_report", record)
        monkeypatch.setattr(solver, "derive_congruent_solve_report", derive)
        solver.clear_per_angle_gmsh_mesh_cache()
        return list(solver.Magneto2DSolver(visual_outputs=False).solve(config).torque_waveform.torque_Nm)

    def fail(*args, **kwargs):
        raise ValueError("synthetic synthesis failure")

    try:
        reused = run(real_derive)
        assert solved and {kind for kind, _ in solved} == {"PackedSolveMesh"}
        bases = {position for _, position in solved}
        fallback = run(fail)
        again = [entry for entry in solved if entry[1] not in bases]
        assert {no_load for _, (no_load, _) in again} == {False, True}, "both lanes reuse solutions here"
        assert {kind for kind, _ in again} == {"dict"}
        assert {kind for kind, position in solved if position in bases} == {"PackedSolveMesh"}
        assert fallback == pytest.approx(reused, rel=1e-6)
    finally:
        solver.clear_per_angle_gmsh_mesh_cache()
