"""Flux-linkage map: the loaded d/q record over a grid of currents and angles (#139).

Each grid point is an ordinary solve of the design at a peak current |I|
and current angle γ (id = −I·sin γ, iq = I·cos γ), without the no-load sweep
except at zero current. Its loaded λd and λq come
from the solve's d/q record (#113), its torque and ripple from the solve
summary, and its iron loss, at the design's rated speed, from #138. The
geometry does not change between points, so the solver's per-angle mesh cache
serves every point after the first.

Points are written to a store as they finish, keyed by a hash of everything
but the operating point, so a cancelled or failed map resumes without solving
finished points again. The zero-current point is the same at every angle and
is solved once. Assembled maps are kept per largest current, and one that
reaches a lower peak is reused for it.

Rotor iron and magnet loss need many more rotor positions, so a map solves them
at a few of its points and estimates the others from those
(backend.rotor_loss_samples).
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
import os
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

from backend.benchmark_suite.record import installed_physics_hashes
from backend.iron_loss import loss_grade
from backend.magneto2d_adapter import MAGNETOMESH_MANIFEST, ensure_magneto2d_binary
from backend.mesh_generator import effective_mesh_generator
from backend.models import MotorConfig, SolveOptionsConfig
from backend.models.performance import FluxLinkageMap, FluxLinkageMapPoint, dq_currents
from backend.models.slot_field import WindingStrands
from backend.rotor_loss_samples import LossEstimate, sample_keys
from backend.solver_contract import SolveCancelledError
from backend.winding_ac_loss import winding_strands
from backend.winding_resistance import winding_resistance

MapPreset = Literal["preview", "standard"]

# Settings that pick the operating point rather than the machine; the map varies or ignores them.
_OPERATING_POINT_FIELDS = (
    "current_amplitude_A",
    "current_amplitude_convention",
    "current_angle_deg",
    "commutation_advance_deg",
    "winding_temperature_C",
    "mechanical_loss_W",
    "mechanical_reference_speed_rpm",
    "mechanical_air_drag_share",
    "motor_input_dc_bus_V",
    "stream_noload_field_lines",
    "field_composition_source",
    "magneto2d_workers",
)
# Each point sweeps half an electrical cycle in equal steps. Half-wave symmetry,
# B(θ + 180°) = −B(θ) (backend.iron_loss), completes it to a full period for the
# iron loss (#138), torque and the d/q averages repeat every 60°, so this gives the
# full-cycle result of twice the positions at half the solve time.
_PRESETS: dict[str, dict[str, Any]] = {
    # Five currents to the peak and 15° angle steps, 12 rotor positions (24 per cycle): 29 solves.
    "preview": {"currents": 5, "gamma_step_deg": 15.0, "sweep_step_deg": 15.0},
    # Seven currents and 10° angle steps, 24 rotor positions (48 per cycle): 61 solves.
    "standard": {"currents": 7, "gamma_step_deg": 10.0, "sweep_step_deg": 7.5},
}
# A stored map is reused for a lower peak current while its largest current is at
# most this many times the peak; beyond that its current steps are too coarse.
_REUSE_HEADROOM = 2.0

Solve = Callable[[MotorConfig], Any]
Progress = Callable[[int, int, FluxLinkageMapPoint, float | None], None]


def map_grid(peak_current_A: float, preset: MapPreset = "preview") -> tuple[list[float], list[float]]:
    """Currents from zero to the peak, and current angles from 0° to 90°."""

    if not (peak_current_A > 0 and math.isfinite(peak_current_A)):
        raise ValueError("the map needs a positive peak current")
    settings = _PRESETS[preset]
    count = settings["currents"]
    currents = [round(peak_current_A * index / (count - 1), 9) for index in range(count)]
    step = settings["gamma_step_deg"]
    gammas = [round(step * index, 9) for index in range(int(round(90.0 / step)) + 1)]
    return currents, gammas


def map_positions_per_point(preset: MapPreset = "preview") -> int:
    """Rotor positions each map point solves: half an electrical cycle."""

    return int(round(180.0 / _PRESETS[preset]["sweep_step_deg"]))


def map_solve_count(currents: Sequence[float], gammas: Sequence[float]) -> int:
    """Solves the grid needs: the zero-current point once, every other point once."""

    nonzero = sum(1 for current in currents if current > 0)
    return nonzero * len(gammas) + (1 if any(current == 0 for current in currents) else 0)


# These post-processing sources are not part of the benchmark's field-physics
# identity, but determine the flux and loss values persisted in map points.
_MAP_SOURCES = (
    "flux_linkage_map.py", "dq_flux_linkage.py", "iron_loss.py",
    "magnet_temperature.py", "models/performance.py", "rotor_iron_loss.py", "rotor_motion_mesh.py", "rotor_loss_solver.py", "rotor_symmetry.py",
    "magnet_loss.py", "rotor_loss_samples.py", "winding_ac_loss.py", "models/slot_field.py",
)


# The mesher is compiled into the solver, and a source checkout can also load it as a library. The
# benchmark's identity leaves it out: the benchmark measured Gmsh meshes.
_MAGNETOMESH_SOURCES = ("mesh_generator.py", "magnetomesh_shim.py", "magnetomesh_native.py")


@functools.lru_cache(maxsize=4)
def _file_sha256(path: str, _mtime_ns: int, _size: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def magnetomesh_identity() -> dict[str, str]:
    """Hashes of the MagnetoMesh code that makes a map's meshes."""

    root = Path(__file__).resolve().parent
    found = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in _MAGNETOMESH_SOURCES}
    crate = MAGNETOMESH_MANIFEST.parent
    if MAGNETOMESH_MANIFEST.is_file():
        for path in (crate / "Cargo.lock", *sorted((crate / "src").rglob("*.rs"))):
            found[path.relative_to(crate).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    else:
        # An installed package has no mesher sources, so the solver that contains it stands for them.
        solver = ensure_magneto2d_binary()
        stat = solver.stat()
        found["magneto2d"] = _file_sha256(str(solver), stat.st_mtime_ns, stat.st_size)
    return found


def map_computation_identity(config: MotorConfig) -> dict[str, Any]:
    """Identify installed physics and map processing, without Git or frozen guards.

    Wheels use the benchmark's stamped Rust source hashes. A solver override
    is identified by its actual bytes instead. Missing identities fail closed:
    they must never make unrelated computations share a cache namespace.
    """

    physics, solver = installed_physics_hashes()
    if any(value is None for value in physics.values()):
        raise ValueError("Cannot identify map physics: an installed physics source is missing")
    override = os.environ.get("COILEM_MAGNETO2D_BINARY")
    if override:
        solver = {"override_binary": hashlib.sha256(Path(override).expanduser().read_bytes()).hexdigest()}
    if not solver:
        raise ValueError("Cannot identify map physics: solver build identity is missing")
    root = Path(__file__).resolve().parent
    processing = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in _MAP_SOURCES}
    grade = loss_grade(config)
    identity = {
        "physics": physics,
        "solver": solver,
        "map_processing": processing,
        "iron_loss": asdict(grade) if grade is not None else None,
    }
    if effective_mesh_generator(config) == "magnetomesh":
        identity["magnetomesh"] = magnetomesh_identity()
    return identity


def map_scope_key(config: MotorConfig, preset: MapPreset = "preview") -> str:
    """Hash of everything that would invalidate the map's points."""

    raw = config.model_dump(mode="json")
    raw.pop("torque_speed_analysis", None)
    # Analysis selections and drive limits do not change a map point's fields.
    # Use the same dependency flags for map-only and combined requests.
    raw["solve_options"] = {
        "torque_sweep": True, "back_emf": True, "flux_density": True,
        "cogging_torque": False, "losses_efficiency": True,
        "thd_analysis": False, "torque_speed_envelope": False,
    }
    if config.solve_options and config.solve_options.rotor_iron_loss:
        raw["solve_options"]["rotor_iron_loss"] = True
    solve_params = dict(raw.get("solve_params") or {})
    for name in _OPERATING_POINT_FIELDS:
        solve_params.pop(name, None)
    # COILEM_MESHER can override a design that names Gmsh; the map is keyed by the mesher that runs.
    solve_params["mesher"] = effective_mesh_generator(config)
    raw["solve_params"] = solve_params
    raw.pop("name", None)
    raw["__map_preset__"] = {"name": preset, **_PRESETS[preset]}
    raw["__computation__"] = map_computation_identity(config)
    payload = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def point_config(
    config: MotorConfig, current_peak_A: float, gamma_deg: float, preset: MapPreset = "preview", *, no_load_sweep: bool | None = None,
    rotor_loss: bool = True,
) -> MotorConfig:
    """The design at one map point: sinusoidal peak current at angle γ.

    Only the zero-current point runs the no-load sweep (by default); the others
    place their d-axis from the applied currents and the commanded angle,
    which is most of the solve time saved (#113). Without ``rotor_loss`` the
    point leaves out rotor iron and magnet loss, even when the design asks for them.
    """

    solve_params = config.solve_params
    if solve_params is None:
        raise ValueError("the map needs the design's solve settings")
    update: dict[str, Any] = {
        "current_amplitude_A": current_peak_A,
        "current_amplitude_convention": "peak",
        "current_angle_deg": gamma_deg,
        "excitation_mode": "sinusoidal",
        "commutation_advance_deg": 0.0,
        "stream_noload_field_lines": False,
    }
    step = _PRESETS[preset]["sweep_step_deg"]
    # A partial sweep includes its end angle, so stop one step short of 180°.
    update.update(solve_quality="custom", rotor_sweep_range_deg=180.0 - step, rotor_step_deg=step)
    options = (config.solve_options or SolveOptionsConfig()).model_copy(
        update={
            "back_emf": current_peak_A == 0 if no_load_sweep is None else no_load_sweep,
            "cogging_torque": False,
            "torque_sweep": True,
            "losses_efficiency": True,
            "flux_density": True,
            "thd_analysis": False,
            "torque_speed_envelope": False,
            **({} if rotor_loss else {"rotor_iron_loss": False}),
        }
    )
    return config.model_copy(update={"solve_params": solve_params.model_copy(update=update), "solve_options": options})


def _finite(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def point_from_result(current_peak_A: float, gamma_deg: float, result: Any) -> FluxLinkageMapPoint:
    """The map point a solve result gives; failed when it has no d/q record."""

    i_d, i_q = dq_currents(current_peak_A, gamma_deg)
    summary = result.summary
    dq = summary.dq_flux_linkage
    metadata = result.solve_metadata
    base = dict(current_peak_A=current_peak_A, gamma_deg=gamma_deg, i_d_A=i_d, i_q_A=i_q)
    if dq is None or _finite(summary.avg_torque_Nm) is None:
        return FluxLinkageMapPoint(**base, status="failed", error="The solve returned no loaded d/q flux linkage.")
    iron = summary.iron_loss
    ripple = _finite(summary.torque_ripple_pct)
    return FluxLinkageMapPoint(
        **base,
        status="ok",
        avg_torque_Nm=float(summary.avg_torque_Nm),
        torque_ripple_pct=abs(ripple) if ripple is not None else None,
        lambda_d_Wb=dq.lambda_d_Wb,
        lambda_q_Wb=dq.lambda_q_Wb,
        iron_loss_W=_finite(getattr(iron, "iron_loss_W", None)),
        iron_hysteresis_loss_W=_finite(getattr(iron, "iron_hysteresis_loss_W", None)),
        iron_eddy_loss_W=_finite(getattr(iron, "iron_eddy_loss_W", None)),
        rotor_iron_loss=getattr(summary, "rotor_iron_loss", None),
        slot_field=getattr(getattr(summary, "winding_ac_loss", None), "slot_field", None),
        nonlinear_iterations_max=getattr(metadata, "nonlinear_max_iterations_used", None),
        nonlinear_residual_max=_finite(getattr(metadata, "nonlinear_worst_final_mismatch", None)),
    )


class MapStore:
    """Finished points of one map on disk, one JSON file each."""

    def __init__(self, root: Path, scope_key: str) -> None:
        self.directory = root / scope_key
        self.scope_key = scope_key

    @staticmethod
    def _name(current: float, gamma: float) -> str:
        return f"I{current:.9g}_g{gamma:.9g}.json".replace("-", "m")

    def load(self, current: float, gamma: float, *, require_rotor_loss: bool = False) -> FluxLinkageMapPoint | None:
        path = self.directory / self._name(current, gamma)
        try:
            point = FluxLinkageMapPoint.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        rotor = point.rotor_iron_loss
        if (require_rotor_loss and rotor is None) or (rotor is not None and rotor.status == "unavailable"):
            return None
        return point if point.status == "ok" else None

    def save(self, point: FluxLinkageMapPoint) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / self._name(point.current_peak_A, point.gamma_deg)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(point.model_dump_json(), encoding="utf-8")
        temporary.replace(path)

    def save_map(self, flux_map: FluxLinkageMap) -> None:
        """Keep one assembled map per largest current, so a later lower peak can reuse it."""

        self.directory.mkdir(parents=True, exist_ok=True)
        name = f"map_I{flux_map.current_peak_A[-1]:.9g}.json"
        temporary = self.directory / f"{name}.tmp"
        temporary.write_text(flux_map.model_dump_json(), encoding="utf-8")
        temporary.replace(self.directory / name)

    def stored_maps(self) -> list[FluxLinkageMap]:
        maps = []
        for path in sorted(self.directory.glob("map*.json")):
            try:
                maps.append(FluxLinkageMap.model_validate_json(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return maps

    def covering_map(self, peak_current_A: float) -> FluxLinkageMap | None:
        """The smallest stored map without failed points that reaches the peak, if its steps are fine enough."""

        usable = [
            flux_map for flux_map in self.stored_maps()
            if all(point.status == "ok" for point in flux_map.points)
            and (not flux_map.rotor_iron_loss_requested or all(point.rotor_loss_known for point in flux_map.points))
            and peak_current_A * (1 - 1e-9) <= flux_map.current_peak_A[-1] <= _REUSE_HEADROOM * peak_current_A
        ]
        return min(usable, key=lambda flux_map: flux_map.current_peak_A[-1], default=None)

    def load_map(self) -> FluxLinkageMap | None:
        """The most recently assembled map, if any."""

        paths = sorted(self.directory.glob("map*.json"), key=lambda path: path.stat().st_mtime)
        for path in reversed(paths):
            try:
                return FluxLinkageMap.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return None


def _map_strands(config: MotorConfig) -> WindingStrands | None:
    try:
        return winding_strands(config, winding_resistance(config))
    except (ValueError, KeyError):
        return None


def run_flux_linkage_map(
    config: MotorConfig,
    *,
    solve: Solve,
    peak_current_A: float,
    preset: MapPreset = "preview",
    store: MapStore | None = None,
    progress: Progress | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> FluxLinkageMap:
    """Solve every grid point not already in the store, then assemble the map.

    A point whose solve fails is recorded as failed and the map goes on; a
    cancellation stops it, keeping the finished points for a resume.

    With rotor iron loss the points that solve it come first. The others then
    leave it out if the estimate from those passes its check, and solve it if not.
    """

    solve_params = config.solve_params
    if solve_params is None:
        raise ValueError("the map needs the design's solve settings")
    if solve_params.rated_speed_rpm <= 0:
        raise ValueError("the map needs a rated speed above 0 rpm for its iron loss")
    currents, gammas = map_grid(peak_current_A, preset)
    total = map_solve_count(currents, gammas)
    points: dict[tuple[float, float], FluxLinkageMapPoint] = {}
    done = 0
    # Seconds of the points solved so far, with the rotor's losses and without.
    solve_seconds: dict[bool, list[float]] = {True: [], False: []}
    positions = 0
    rotor_requested = bool(config.solve_options and config.solve_options.rotor_iron_loss)
    fit, check = sample_keys(currents, gammas) if rotor_requested else ([], [])
    samples = [*fit, *check]

    def finish(point: FluxLinkageMapPoint, *, solved: bool) -> None:
        nonlocal done
        done += 1
        if store is not None and solved and point.status == "ok":
            store.save(point)
        if progress is not None:
            rotor_left = max(0, len(samples) - done)
            left = {True: rotor_left, False: total - done - rotor_left}
            if every_rotor:
                left = {True: total - done, False: 0}
            known = solve_seconds[True] or solve_seconds[False]
            eta = sum(count * sum(times) / len(times) for count, times in (
                (count, solve_seconds[rotor] or known) for rotor, count in left.items())) if known else None
            progress(done, total, point, eta)

    def solve_point(current: float, gamma: float, rotor: bool) -> FluxLinkageMapPoint:
        nonlocal positions
        if should_stop():
            raise SolveCancelledError("Map cancelled.")
        started = time.perf_counter()
        try:
            result = solve(point_config(config, current, gamma, preset, rotor_loss=rotor))
        except SolveCancelledError:
            raise
        except Exception as exc:  # one failed point should not lose the rest of the map
            i_d, i_q = dq_currents(current, gamma)
            return FluxLinkageMapPoint(
                current_peak_A=current, gamma_deg=gamma, i_d_A=i_d, i_q_A=i_q, status="failed",
                error=str(exc) or type(exc).__name__,
            )
        solve_seconds[rotor].append(time.perf_counter() - started)
        positions = max(positions, int(getattr(result.solve_metadata, "rotor_positions", 0) or 0))
        return point_from_result(current, gamma, result)

    def settle(current: float, gamma: float, rotor: bool) -> None:
        stored = store.load(current, gamma, require_rotor_loss=rotor) if store is not None else None
        point = stored or solve_point(current, gamma, rotor)
        if current > 0:
            points[(current, gamma)] = point
        else:
            for angle in gammas:
                points[(current, angle)] = point.model_copy(update={"gamma_deg": angle})
            if store is not None and stored is None and point.status == "ok":
                for angle in gammas[1:]:
                    store.save(points[(current, angle)])
        finish(points[(current, gamma)], solved=stored is None)

    every_rotor = False
    for key in samples:
        settle(*key, True)
    estimate = LossEstimate(points, fit, check) if samples else None
    every_rotor = estimate is not None and estimate.available and not estimate.accepted
    for current in currents:
        for gamma in gammas:
            if (current, gamma) not in points:
                settle(current, gamma, every_rotor)

    sampling = None
    if estimate is not None and estimate.available:
        # A point that an earlier run solved the rotor at keeps that record.
        estimated = [key for key, point in points.items() if point.status == "ok" and not point.rotor_loss_known] if estimate.accepted else []
        for key in estimated:
            points[key] = points[key].model_copy(update={"rotor_loss_interpolated": estimate.at(points[key])})
        sampling = estimate.record(estimated=len(estimated))

    flux_map = FluxLinkageMap(
        scope_key=map_scope_key(config, preset),
        pole_pairs=config.rotor.pole_count // 2,
        current_peak_A=currents,
        gamma_deg=gammas,
        reference_speed_rpm=solve_params.rated_speed_rpm,
        magnet_temperature_C=solve_params.magnet_temperature_C,
        # A map assembled entirely from saved points still uses the preset's loaded sweep.
        rotor_positions=positions or map_positions_per_point(preset),
        mesh_density=str(solve_params.mesh_density),
        torque_method=solve_params.torque_method,
        rotor_iron_loss_requested=rotor_requested,
        rotor_loss_sampling=sampling,
        winding_strands=_map_strands(config),
        points=[points[(current, gamma)] for current in currents for gamma in gammas],
    )
    if store is not None:
        store.save_map(flux_map)
    return flux_map


def map_agreement_pct(flux_map: FluxLinkageMap, *, floor_share: float = 0.05) -> list[float | None]:
    """Each point's FEM torque as a percentage of its d/q torque.

    None where there is nothing meaningful to compare: failed points, zero
    current, and points whose d/q torque is under floor_share of the map's
    largest (near 90°, where both torques are close to zero).
    """

    torques: list[float | None] = []
    for point in flux_map.points:
        if point.status != "ok" or point.current_peak_A == 0:
            torques.append(None)
            continue
        torques.append(1.5 * flux_map.pole_pairs * (point.lambda_d_Wb * point.i_q_A - point.lambda_q_Wb * point.i_d_A))
    largest = max((abs(value) for value in torques if value is not None), default=0.0)
    return [
        100.0 * point.avg_torque_Nm / torque if torque is not None and largest > 0 and abs(torque) >= floor_share * largest else None
        for point, torque in zip(flux_map.points, torques)
    ]
