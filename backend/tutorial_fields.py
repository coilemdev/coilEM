"""Solver-backed field fixtures used by the fundamentals-first lesson track."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

import numpy as np

from backend import fast_json
from backend.field_lines import generate_contour_levels, generate_contour_segments
from backend.magneto2d_adapter import Magneto2DExecutionError, ensure_magneto2d_binary, run_native_process
from backend.solver_environment import solver_process_environment
from backend.teaching_mesh import Polygon, Ring, SizeField, disk, mesh_drawing, rectangle, rotated

_DOMAIN_X_MIN_MM = -50.0
_DOMAIN_X_MAX_MM = 50.0
_DOMAIN_Y_MIN_MM = -34.0
_DOMAIN_Y_MAX_MM = 34.0
_TEACHING_DEPTH_MM = 10.0
_MAGNET_HALF_WIDTH_MM = 18.0
_MAGNET_HALF_HEIGHT_MM = 6.0
_WIRE_FIELD_REFERENCE_CURRENT_A = 16.0
_WIRE_FIELD_REFERENCE_CONTOUR_COUNT = 16
_FORCE_MAGNET_WIDTH_MM = 24.0
_FORCE_MAGNET_HALF_HEIGHT_MM = 6.0
_FORCE_MIN_POLE_GAP_MM = 0.5
_FORCE_MAX_POLE_GAP_MM = 16.0
_LINEAR_CAPSTONE_MAGNET_CENTERS_MM = (-27.0, -9.0, 9.0, 27.0)
_LINEAR_CAPSTONE_MAGNET_HALF_WIDTH_MM = 7.0
_LINEAR_CAPSTONE_MAGNET_BOTTOM_MM = -8.0
_LINEAR_CAPSTONE_MAGNET_TOP_MM = 0.0
_LINEAR_CAPSTONE_BACK_IRON_BOTTOM_MM = -14.0
_LINEAR_CAPSTONE_BACK_IRON_TOP_MM = -8.0
_LINEAR_CAPSTONE_BACK_IRON_HALF_WIDTH_MM = 39.0
_LINEAR_CAPSTONE_WIRE_RADIUS_MM = 3.0
_LINEAR_CAPSTONE_WORKER_TIMEOUT_S = 110.0
_ROTOR_CHASE_ROTOR_LENGTH_MM = 14.0
_ROTOR_CHASE_ROTOR_THICKNESS_MM = 6.0
_ROTOR_CHASE_COIL_RADIUS_MM = 3.0
_ROTOR_CHASE_COIL_Y_MM = 10.0
_ROTOR_CHASE_COIL_TURNS = 1008
# Distributed solenoid winding for Lesson 5's wound-pole electromagnet:
# 6 small turns evenly spanning each 24 mm iron bar (top ⊙ / bottom ⊗) so the
# field mimics a permanent magnet's uniform bound surface current.
_ROTOR_CHASE_SOLENOID_TURN_OFFSETS_MM = (-10.0, -6.0, -2.0, 2.0, 6.0, 10.0)
_ROTOR_CHASE_SOLENOID_COIL_RADIUS_MM = 1.35
_ROTOR_CHASE_SOLENOID_COIL_Y_MM = 7.75
_ROTOR_CHASE_SOLENOID_TURNS = 990
_ROTOR_CHASE_STEEL_MU_R = 1210.0
_ROTOR_CHASE_MAGNET_BR_T = 1.315
_ROTOR_CHASE_MAGNET_MU_R = 1.05
_ROTATING_FIELD_COIL_RADIUS_MM = 5.0
_ROTATING_FIELD_COIL_OFFSET_MM = 22.0
_ROTATING_FIELD_DOMAIN_HALF_MM = 42.0
# Lesson 6 four-pole two-phase motor with circular steel back-iron ring and
# larger permanent-magnet rotor.
_ROTATING_FIELD_MOTOR_DOMAIN_HALF_MM = 50.0
_ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM = 11.0
_ROTATING_FIELD_MOTOR_CORE_INNER_MM = 13.5
_ROTATING_FIELD_MOTOR_CORE_OUTER_MM = 31.0
_ROTATING_FIELD_MOTOR_YOKE_INNER_MM = 31.0
_ROTATING_FIELD_MOTOR_YOKE_OUTER_MM = 41.0
_ROTATING_FIELD_MOTOR_CORE_HALF_WIDTH_MM = 5.0
_ROTATING_FIELD_MOTOR_COIL_RADIUS_MM = 1.15
_ROTATING_FIELD_MOTOR_COIL_RADII_MM = (16.2, 19.2, 22.2, 25.2, 28.2)
_ROTATING_FIELD_MOTOR_COIL_CENTER_MM = 22.2
_ROTATING_FIELD_MOTOR_COIL_SIDE_MM = 6.75
_ROTATING_FIELD_MOTOR_COIL_TURNS = 360
_ROTATING_FIELD_MOTOR_LAG_DEG = 15.0
# Lesson 7 six-tooth three-phase motor with circular steel back-iron ring,
# distributed tooth windings, and circular diametral N42 PM rotor.
_THREE_PHASE_MOTOR_DOMAIN_HALF_MM = 48.5
_THREE_PHASE_MOTOR_ROTOR_RADIUS_MM = 11.0
_THREE_PHASE_MOTOR_CORE_INNER_MM = 13.5
_THREE_PHASE_MOTOR_CORE_OUTER_MM = 29.0
_THREE_PHASE_MOTOR_YOKE_INNER_MM = 29.0
_THREE_PHASE_MOTOR_YOKE_OUTER_MM = 39.5
_THREE_PHASE_MOTOR_CORE_HALF_WIDTH_MM = 3.9
_THREE_PHASE_MOTOR_COIL_RADIUS_MM = 1.05
_THREE_PHASE_MOTOR_COIL_RADII_MM = (16.2, 19.2, 22.2, 25.2)
_THREE_PHASE_MOTOR_COIL_CENTER_MM = 20.7
_THREE_PHASE_MOTOR_COIL_SIDE_MM = 5.4
_THREE_PHASE_MOTOR_COIL_TURNS = 260
_ROTATING_FIELD_STEP_DEG = 45.0 / 4.0
_ROTATING_FIELD_ANGLES_DEG = tuple(
    index * _ROTATING_FIELD_STEP_DEG
    for index in range(round(360.0 / _ROTATING_FIELD_STEP_DEG))
)
_ROTATING_FIELD_MOTOR_STEP_DEG = 45.0 / 16.0
_ROTATING_FIELD_MOTOR_ANGLES_DEG = tuple(
    index * _ROTATING_FIELD_MOTOR_STEP_DEG
    for index in range(round(360.0 / _ROTATING_FIELD_MOTOR_STEP_DEG))
)
_THREE_PHASE_MOTOR_STEP_DEG = 2.5
_THREE_PHASE_MOTOR_ANGLES_DEG = tuple(
    index * _THREE_PHASE_MOTOR_STEP_DEG
    for index in range(round(360.0 / _THREE_PHASE_MOTOR_STEP_DEG))
)


# Lesson 6 solves the rotor at seven angles per source, then replays them.
_TEACHING_MESH_CACHE_LIMIT = 16
_TEACHING_MESH_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_TEACHING_MESH_CACHE_LOCK = threading.Lock()
_TEACHING_MESH_BUILDS: dict[tuple[Any, ...], threading.Lock] = {}
_ROTATING_MOTOR_BASIS_CACHE: dict[str, dict[str, Any]] = {}
_ROTATING_MOTOR_BASIS_LOCK = threading.Lock()
_THREE_PHASE_MOTOR_BASIS_CACHE: dict[str, dict[str, Any]] = {}
_THREE_PHASE_MOTOR_BASIS_LOCK = threading.Lock()
# The cached meshes are only useful while a lesson is open; let them go after.
_TEACHING_MESH_IDLE_SECONDS = 300.0
_TEACHING_MESH_RELEASE: threading.Timer | None = None
# Per-frame keys that repeat the mesh; a sweep response carries them once.
_SWEEP_SHARED_FRAME_KEYS = ("nodes_mm", "triangles", "regions")
# A lesson only draws and probes a sweep's frames, so the response carries their
# field arrays at display precision. At full precision Lesson 7's 144 frames
# were 538 MB of JSON, and Chrome and Edge cannot hold a string that long.
_SWEEP_ELEMENT_FIELD_KEYS = ("element_b_mag_t", "element_bx_t", "element_by_t")
_SWEEP_SEGMENT_FIELD_KEYS = ("segment_b_mag_t", "segment_bx_t", "segment_by_t")
_SWEEP_FLUX_DENSITY_DECIMALS = 4  # 0.1 mT
_SWEEP_CONTOUR_DECIMALS_MM = 3  # 1 micrometre
_SWEEP_POTENTIAL_SIGNIFICANT_DIGITS = 6  # of the frame's largest |Az|
_SWEEP_FRAME_LIST_KEYS = ("frames", "phase_a_frames", "phase_b_frames")


def _release_teaching_meshes() -> None:
    with _TEACHING_MESH_CACHE_LOCK:
        _TEACHING_MESH_CACHE.clear()
    with _ROTATING_MOTOR_BASIS_LOCK:
        _ROTATING_MOTOR_BASIS_CACHE.clear()
    with _THREE_PHASE_MOTOR_BASIS_LOCK:
        _THREE_PHASE_MOTOR_BASIS_CACHE.clear()


def _keep_teaching_meshes_while_in_use() -> None:
    """Restart the idle countdown; call with the cache lock held."""

    global _TEACHING_MESH_RELEASE
    if _TEACHING_MESH_RELEASE is not None:
        _TEACHING_MESH_RELEASE.cancel()
    _TEACHING_MESH_RELEASE = threading.Timer(_TEACHING_MESH_IDLE_SECONDS, _release_teaching_meshes)
    _TEACHING_MESH_RELEASE.daemon = True
    _TEACHING_MESH_RELEASE.start()


def _cached_teaching_mesh(build: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """Reuse a lesson mesh built with the same arguments; callers must not edit it."""

    def cached(**kwargs: Any) -> dict[str, Any]:
        key = (build.__name__, *sorted(kwargs.items()))
        try:
            hash(key)
        except TypeError:
            return build(**kwargs)
        with _TEACHING_MESH_CACHE_LOCK:
            _keep_teaching_meshes_while_in_use()
            mesh = _TEACHING_MESH_CACHE.get(key)
            if mesh is not None:
                _TEACHING_MESH_CACHE.move_to_end(key)
                return mesh
            # Requests for the same mesh that arrive together wait for one build.
            building = _TEACHING_MESH_BUILDS.setdefault(key, threading.Lock())
        with building:
            with _TEACHING_MESH_CACHE_LOCK:
                mesh = _TEACHING_MESH_CACHE.get(key)
            if mesh is None:
                mesh = build(**kwargs)
                with _TEACHING_MESH_CACHE_LOCK:
                    _TEACHING_MESH_CACHE[key] = mesh
                    while len(_TEACHING_MESH_CACHE) > _TEACHING_MESH_CACHE_LIMIT:
                        _TEACHING_MESH_CACHE.popitem(last=False)
        with _TEACHING_MESH_CACHE_LOCK:
            _TEACHING_MESH_BUILDS.pop(key, None)
        return mesh

    cached.__name__ = build.__name__
    cached.__doc__ = build.__doc__
    return cached


def _rounded(values: Any, decimals: int) -> Any:
    """``values`` rounded to ``decimals`` places, or unchanged when it is not a regular array of finite numbers."""

    try:
        array = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return values
    # A missing value would come back as NaN, which is not JSON.
    if not np.isfinite(array).all():
        return values
    return np.round(array, decimals).tolist()


def _display_precision_fields(frame: dict[str, Any]) -> dict[str, Any]:
    """The frame's field arrays at the precision a lesson draws them with.

    Flux density to 0.1 mT, flux-line coordinates to a micrometre and the
    vector potential to six digits of its largest value in the frame. The
    frame itself is not changed.
    """

    rounded: dict[str, Any] = {}
    for key in _SWEEP_ELEMENT_FIELD_KEYS:
        if frame.get(key):
            rounded[key] = _rounded(frame[key], _SWEEP_FLUX_DENSITY_DECIMALS)
    potential = frame.get("az_nodal")
    if potential:
        try:
            largest = float(np.max(np.abs(np.asarray(potential, dtype=float))))
        except (TypeError, ValueError):
            largest = 0.0
        if math.isfinite(largest) and largest > 0.0:
            decimals = _SWEEP_POTENTIAL_SIGNIFICANT_DIGITS - 1 - math.floor(math.log10(largest))
            # Beyond 15 places a double has nothing left to round.
            if decimals <= 15:
                rounded["az_nodal"] = _rounded(potential, decimals)
    levels = frame.get("contour_levels")
    if levels:
        rounded["contour_levels"] = [_display_precision_level(level) for level in levels]
    return rounded


def _display_precision_level(level: Any) -> Any:
    """One flux line's segments and the flux density along them, at display precision."""

    if not isinstance(level, dict):
        return level
    rounded = dict(level)
    if level.get("segments_mm"):
        rounded["segments_mm"] = _rounded(level["segments_mm"], _SWEEP_CONTOUR_DECIMALS_MM)
    for key in _SWEEP_SEGMENT_FIELD_KEYS:
        if level.get(key):
            rounded[key] = _rounded(level[key], _SWEEP_FLUX_DENSITY_DECIMALS)
    return rounded


def encode_sweep_response(sweep: dict[str, Any]) -> bytes:
    """Encode a lesson sweep as JSON with the mesh every frame shares sent once.

    Each solved frame repeats the mesh it was solved on, which made a 32-frame
    sweep about 200 MB. Keys equal in every frame move to ``shared_frame_data``;
    the lesson client puts them back on each frame. Each frame's field arrays
    are written at display precision, which is a third of their full text.
    """

    frame_lists = [sweep[key] for key in _SWEEP_FRAME_LIST_KEYS if sweep.get(key)]
    frames = [frame for frame_list in frame_lists for frame in frame_list]
    shared: dict[str, Any] = {}
    if frames:
        first = frames[0]
        for key in _SWEEP_SHARED_FRAME_KEYS:
            value = first.get(key)
            if value is not None and all(frame.get(key) == value for frame in frames[1:]):
                shared[key] = value
    compact = dict(sweep)
    for key in _SWEEP_FRAME_LIST_KEYS:
        if sweep.get(key):
            compact[key] = [
                {
                    **{name: value for name, value in frame.items() if name not in shared},
                    **_display_precision_fields(frame),
                }
                for frame in sweep[key]
            ]
    compact["shared_frame_data"] = shared
    return fast_json.dumps_bytes(compact)


def _run_teaching_solver(runner: Any, command: list[str], *, cwd: Path, timeout: float | None = None) -> Any:
    """Run one teaching solve in ``cwd``; the default runner is tracked for shutdown."""

    if runner is subprocess.run:
        return run_native_process(command, cwd=cwd, env=solver_process_environment(), timeout=timeout)
    runner_kwargs: dict[str, Any] = {"cwd": str(cwd), "capture_output": True, "text": True, "check": False}
    if timeout is not None:
        runner_kwargs["timeout"] = timeout
    return runner(command, **runner_kwargs)


def _wire_field_absolute_contour_levels(
    az_nodal: list[float],
    current_a: float,
) -> list[float]:
    """Keep the wire-only contour interval fixed across the lesson current sweep."""

    finite_values = [float(value) for value in az_nodal if math.isfinite(float(value))]
    current_magnitude = abs(current_a)
    if not finite_values or current_magnitude <= 1.0e-9:
        return []

    dominant_extreme = max(finite_values, key=abs)
    amplitude = abs(dominant_extreme)
    if amplitude <= 1.0e-12:
        return []

    reference_amplitude = amplitude * _WIRE_FIELD_REFERENCE_CURRENT_A / current_magnitude
    contour_interval = reference_amplitude / (_WIRE_FIELD_REFERENCE_CONTOUR_COUNT + 1)
    direction = 1.0 if dominant_extreme >= 0.0 else -1.0
    levels = [
        direction * contour_interval * index
        for index in range(1, _WIRE_FIELD_REFERENCE_CONTOUR_COUNT + 1)
        if contour_interval * index < amplitude * (1.0 - 1.0e-9)
    ]
    return sorted(levels)


def _teaching_mesh_sizes(mesh_density: str) -> tuple[float, float, float, float]:
    """Return base, far-field, corner, and corner-influence sizes in mm."""

    # Match the application's regular density ladder.  The original
    # teaching fixture used 2 mm for "normal", which produced only ~3.4k
    # triangles over this 100 x 68 mm domain and made the element-wise |B|
    # map look like a coarse preview.
    base_lc_mm = {"coarse": 2.0, "normal": 1.0, "fine": 0.5}[mesh_density]
    return (
        base_lc_mm,
        base_lc_mm * 1.3,
        max(0.22, base_lc_mm * 0.24),
        max(2.0, base_lc_mm * 2.5),
    )


def _outer_boundary_nodes(
    nodes_mm: list[list[float]],
    *,
    x_min_mm: float = _DOMAIN_X_MIN_MM,
    x_max_mm: float = _DOMAIN_X_MAX_MM,
    y_min_mm: float = _DOMAIN_Y_MIN_MM,
    y_max_mm: float = _DOMAIN_Y_MAX_MM,
) -> list[int]:
    tolerance_mm = 1.0e-6
    return [
        index
        for index, (x_mm, y_mm) in enumerate(nodes_mm)
        if abs(x_mm - x_min_mm) <= tolerance_mm
        or abs(x_mm - x_max_mm) <= tolerance_mm
        or abs(y_mm - y_min_mm) <= tolerance_mm
        or abs(y_mm - y_max_mm) <= tolerance_mm
    ]


def _rotate_fixture_point(
    x_mm: float,
    y_mm: float,
    center_x_mm: float,
    center_y_mm: float,
    angle_deg: float,
) -> tuple[float, float]:
    angle_rad = math.radians(angle_deg)
    cos_angle = math.cos(angle_rad)
    sin_angle = math.sin(angle_rad)
    return (
        center_x_mm + x_mm * cos_angle - y_mm * sin_angle,
        center_y_mm + x_mm * sin_angle + y_mm * cos_angle,
    )


def _rotated_rectangle_corners(
    center_x_mm: float,
    center_y_mm: float,
    half_width_mm: float,
    half_height_mm: float,
    angle_deg: float,
) -> list[tuple[float, float]]:
    return [
        _rotate_fixture_point(
            x_offset,
            y_offset,
            center_x_mm,
            center_y_mm,
            angle_deg,
        )
        for x_offset in (-half_width_mm, half_width_mm)
        for y_offset in (-half_height_mm, half_height_mm)
    ]


def _mesh_teaching_drawing(
    title: str,
    regions: list[list[Any]],
    size: SizeField,
    detail: str,
    *,
    half_size_mm: float | None = None,
) -> dict[str, Any]:
    """Mesh a lesson fixture with MagnetoMesh, in the usual domain or a square of ``half_size_mm``."""

    x_mm, y_mm = (_DOMAIN_X_MAX_MM, _DOMAIN_Y_MAX_MM) if half_size_mm is None else (half_size_mm, half_size_mm)
    try:
        nodes_mm, triangles = mesh_drawing(rectangle(-x_mm, -y_mm, 2.0 * x_mm, 2.0 * y_mm), regions, size)
    except (OSError, RuntimeError, ValueError) as exc:
        raise Magneto2DExecutionError(f"{title} meshing with MagnetoMesh failed: {exc}") from exc
    boundary_nodes = _outer_boundary_nodes(nodes_mm, x_min_mm=-x_mm, x_max_mm=x_mm, y_min_mm=-y_mm, y_max_mm=y_mm)
    if not triangles or not boundary_nodes:
        raise Magneto2DExecutionError(f"The {title} mesh is missing triangles or outer boundary nodes.")
    return {
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "boundary_nodes": boundary_nodes,
        "source": "magnetomesh",
        "source_detail": f"MagnetoMesh {detail}",
        "corner_refinement": True,
    }


def _facing_magnets(inner_x_mm: float, width_mm: float, half_height_mm: float) -> list[list[Any]]:
    """Two bars facing each other across the center, their inner faces at ``inner_x_mm``."""

    return [
        [rectangle(left_mm, -half_height_mm, width_mm, 2.0 * half_height_mm)]
        for left_mm in (-inner_x_mm - width_mm, inner_x_mm)
    ]


def _wound_motor_regions(
    *,
    rotor_radius_mm: float,
    yoke_inner_mm: float,
    yoke_outer_mm: float,
    tooth_tip_mm: float,
    tooth_half_width_mm: float,
    tooth_angles_deg: tuple[float, ...],
    coil_radius_mm: float,
    coil_radii_mm: tuple[float, ...],
    coil_side_mm: float,
) -> list[list[Any]]:
    """The rotor, one steel stator of a ring and straight teeth, and round coil sides beside each tooth."""

    tooth = rectangle(
        tooth_tip_mm, -tooth_half_width_mm, yoke_inner_mm + 1.5 - tooth_tip_mm, 2.0 * tooth_half_width_mm
    )
    coils = []
    for angle_deg in tooth_angles_deg:
        axis_x, axis_y = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
        coils.extend(
            [disk(r_mm * axis_x - side_mm * axis_y, r_mm * axis_y + side_mm * axis_x, coil_radius_mm)]
            for r_mm in coil_radii_mm
            for side_mm in (-coil_side_mm, coil_side_mm)
        )
    return [
        [disk(0.0, 0.0, rotor_radius_mm)],
        [Ring((0.0, 0.0), yoke_outer_mm, yoke_inner_mm), *(rotated(tooth, angle_deg) for angle_deg in tooth_angles_deg)],
        *coils,
    ]


def _wound_motor_sizes(mesh_density: str) -> SizeField:
    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    motor_edge_lc_mm = max(0.48, edge_lc_mm * 1.15)
    return SizeField(
        edge_mm=motor_edge_lc_mm,
        far_mm=far_lc_mm,
        near_mm=motor_edge_lc_mm,
        reach_mm=influence_mm * 1.8,
        min_circle_nodes=28,
    )


@_cached_teaching_mesh
def _build_follow_flux_mesh(
    *,
    steel_return: bool,
    steel_shape: str,
    steel_center_x_mm: float,
    steel_center_y_mm: float,
    magnet_center_x_mm: float,
    magnet_center_y_mm: float,
    mesh_density: str,
    magnet_angle_deg: float = 0.0,
    steel_angle_deg: float = 0.0,
    magnet2_enabled: bool = False,
    magnet2_center_x_mm: float = 44.0,
    magnet2_center_y_mm: float = 0.0,
    magnet2_angle_deg: float = 0.0,
) -> dict[str, Any]:
    """Build the fixed teaching domain with a corner-refined mesh."""

    _, far_lc_mm, corner_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)

    def magnet(center_x_mm: float, center_y_mm: float, angle_deg: float) -> list[list[Polygon]]:
        # Its south and north halves, so mesh edges also follow the line between them.
        return [
            [rotated(rectangle(left_mm, center_y_mm - 6.0, 18.0, 12.0), angle_deg, (center_x_mm, center_y_mm))]
            for left_mm in (center_x_mm - 18.0, center_x_mm)
        ]

    regions: list[list[Any]] = magnet(magnet_center_x_mm, magnet_center_y_mm, magnet_angle_deg)
    refinement_corners = _rotated_rectangle_corners(
        magnet_center_x_mm, magnet_center_y_mm, 18.0, 6.0, magnet_angle_deg
    )
    if magnet2_enabled:
        regions.extend(magnet(magnet2_center_x_mm, magnet2_center_y_mm, magnet2_angle_deg))
        refinement_corners.extend(
            _rotated_rectangle_corners(magnet2_center_x_mm, magnet2_center_y_mm, 18.0, 6.0, magnet2_angle_deg)
        )
    if steel_return and steel_shape == "circuit":
        inner_x_mm, outer_x_mm = 18.0 + steel_center_x_mm, 26.0 + steel_center_x_mm
        regions.append([
            rectangle(-outer_x_mm, -6.0, 8.0, 26.0),
            rectangle(inner_x_mm, -6.0, 8.0, 26.0),
            rectangle(-outer_x_mm, 12.0, 2.0 * outer_x_mm, 8.0),
        ])
        refinement_corners.extend(
            (side * x_mm, y_mm)
            for side in (-1.0, 1.0)
            for x_mm, y_mm in (
                (inner_x_mm, -6.0), (outer_x_mm, -6.0), (inner_x_mm, 12.0), (outer_x_mm, 12.0), (outer_x_mm, 20.0)
            )
        )
    elif steel_return and steel_shape == "puck":
        regions.append([disk(steel_center_x_mm, steel_center_y_mm, 8.0)])
    elif steel_return:
        width_mm, height_mm = (8.0, 28.0) if steel_shape == "bar" else (28.0, 8.0)
        regions.append([rotated(
            rectangle(steel_center_x_mm - width_mm / 2.0, steel_center_y_mm - height_mm / 2.0, width_mm, height_mm),
            steel_angle_deg,
            (steel_center_x_mm, steel_center_y_mm),
        )])
        refinement_corners.extend(
            _rotated_rectangle_corners(
                steel_center_x_mm, steel_center_y_mm, width_mm / 2.0, height_mm / 2.0, steel_angle_deg
            )
        )
    return _mesh_teaching_drawing(
        "Follow-the-flux",
        regions,
        SizeField(
            edge_mm=corner_lc_mm,
            far_mm=far_lc_mm,
            near_mm=max(0.6, corner_lc_mm * 1.5),
            reach_mm=influence_mm,
            points=tuple(refinement_corners),
        ),
        f"{mesh_density} teaching domain with magnet/steel corner refinement",
    )


@_cached_teaching_mesh
def _build_current_wire_mesh(
    *,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build a circular conductor in the fixed teaching domain with edge refinement."""

    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    return _mesh_teaching_drawing(
        "Current-field",
        [[disk(0.0, 0.0, 5.0)]],
        SizeField(
            edge_mm=edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=max(0.4, edge_lc_mm),
            reach_mm=influence_mm * 2.0,
            min_circle_nodes=20,
        ),
        f"{mesh_density} teaching domain with conductor-boundary refinement",
    )


@_cached_teaching_mesh
def _build_current_force_mesh(
    *,
    pole_gap_mm: float = 8.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build two permanent-magnet poles and a central current conductor."""

    if not _FORCE_MIN_POLE_GAP_MM <= pole_gap_mm <= _FORCE_MAX_POLE_GAP_MM:
        raise ValueError("pole_gap_mm must be between 0.5 and 16 mm")

    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    wire_radius_mm = 4.0
    magnet_inner_x_mm = wire_radius_mm + pole_gap_mm
    # Keep several elements across the narrowest teaching gap so the
    # 0.5 mm view remains a resolved field solve, not just valid input.
    force_edge_lc_mm = min(max(0.3, edge_lc_mm * 1.35), max(0.12, pole_gap_mm / 3.0))
    return _mesh_teaching_drawing(
        "Field-force",
        [*_facing_magnets(magnet_inner_x_mm, _FORCE_MAGNET_WIDTH_MM, _FORCE_MAGNET_HALF_HEIGHT_MM), [disk(0.0, 0.0, wire_radius_mm)]],
        SizeField(
            edge_mm=force_edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=force_edge_lc_mm,
            reach_mm=influence_mm * 1.6,
        ),
        f"{mesh_density} teaching force fixture with magnet and conductor-boundary refinement",
    )


@_cached_teaching_mesh
def _build_linear_motor_capstone_mesh(
    *,
    airgap_mm: float = 8.0,
    winding_spacing_mm: float = 18.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Mesh the capstone's magnet array, steel return, and four coil sides."""

    if not 2.0 <= airgap_mm <= 10.0:
        raise ValueError("airgap_mm must be between 2 and 10 mm")
    if not 12.0 <= winding_spacing_mm <= 22.0:
        raise ValueError("winding_spacing_mm must be between 12 and 22 mm")
    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    wire_center_y_mm = _LINEAR_CAPSTONE_MAGNET_TOP_MM + airgap_mm + _LINEAR_CAPSTONE_WIRE_RADIUS_MM
    capstone_edge_lc_mm = min(max(0.16, airgap_mm / 5.0), max(0.28, edge_lc_mm * 1.4))
    return _mesh_teaching_drawing(
        "Linear-capstone",
        [
            [rectangle(
                -_LINEAR_CAPSTONE_BACK_IRON_HALF_WIDTH_MM,
                _LINEAR_CAPSTONE_BACK_IRON_BOTTOM_MM,
                2.0 * _LINEAR_CAPSTONE_BACK_IRON_HALF_WIDTH_MM,
                _LINEAR_CAPSTONE_BACK_IRON_TOP_MM - _LINEAR_CAPSTONE_BACK_IRON_BOTTOM_MM,
            )],
            *(
                [rectangle(
                    center_x_mm - _LINEAR_CAPSTONE_MAGNET_HALF_WIDTH_MM,
                    _LINEAR_CAPSTONE_MAGNET_BOTTOM_MM,
                    2.0 * _LINEAR_CAPSTONE_MAGNET_HALF_WIDTH_MM,
                    _LINEAR_CAPSTONE_MAGNET_TOP_MM - _LINEAR_CAPSTONE_MAGNET_BOTTOM_MM,
                )]
                for center_x_mm in _LINEAR_CAPSTONE_MAGNET_CENTERS_MM
            ),
            *(
                [disk(factor * winding_spacing_mm, wire_center_y_mm, _LINEAR_CAPSTONE_WIRE_RADIUS_MM)]
                for factor in (-1.5, -0.5, 0.5, 1.5)
            ),
        ],
        SizeField(
            edge_mm=capstone_edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=capstone_edge_lc_mm,
            reach_mm=influence_mm * 1.8,
        ),
        f"{mesh_density} four-pole linear-capstone fixture with winding and airgap refinement",
    )


@_cached_teaching_mesh
def _build_rotor_chase_mesh(
    *,
    rotor_angle_deg: float,
    pole_gap_mm: float = 8.0,
    source_kind: Literal["pm", "electromagnet"] = "pm",
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build two fixed field sources and a split, rotatable PM rotor."""

    if not 2.0 <= pole_gap_mm <= 16.0:
        raise ValueError("pole_gap_mm must be between 2 and 16 mm")
    if source_kind not in {"pm", "electromagnet"}:
        raise ValueError("source_kind must be pm or electromagnet")
    if not math.isfinite(rotor_angle_deg):
        raise ValueError("rotor_angle_deg must be finite")
    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    rotor_half_length_mm = _ROTOR_CHASE_ROTOR_LENGTH_MM / 2.0
    rotor_half_height_mm = _ROTOR_CHASE_ROTOR_THICKNESS_MM / 2.0
    stator_inner_x_mm = rotor_half_length_mm + pole_gap_mm
    wound = source_kind == "electromagnet"
    regions: list[list[Any]] = [
        *_facing_magnets(stator_inner_x_mm, _FORCE_MAGNET_WIDTH_MM, _FORCE_MAGNET_HALF_HEIGHT_MM),
        *(
            [rotated(rectangle(left_mm, -rotor_half_height_mm, rotor_half_length_mm, 2.0 * rotor_half_height_mm), rotor_angle_deg)]
            for left_mm in (-rotor_half_length_mm, 0.0)
        ),
    ]
    if wound:
        pole_center_x_mm = stator_inner_x_mm + _FORCE_MAGNET_WIDTH_MM / 2.0
        regions.extend(
            [disk(side * pole_center_x_mm + dx_mm, y_mm, _ROTOR_CHASE_SOLENOID_COIL_RADIUS_MM)]
            for side in (-1.0, 1.0)
            for dx_mm in _ROTOR_CHASE_SOLENOID_TURN_OFFSETS_MM
            for y_mm in (-_ROTOR_CHASE_SOLENOID_COIL_Y_MM, _ROTOR_CHASE_SOLENOID_COIL_Y_MM)
        )
    chase_edge_lc_mm = max(0.42, edge_lc_mm * 1.45) if wound else max(0.26, edge_lc_mm * 1.2)
    return _mesh_teaching_drawing(
        "Rotor-chase",
        regions,
        SizeField(
            edge_mm=chase_edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=chase_edge_lc_mm,
            reach_mm=influence_mm * 1.8,
            min_circle_nodes=14 if wound else 24,
        ),
        f"{mesh_density} rotor-chase fixture with {'wound iron stator poles' if wound else 'PM stator sources'} "
        "and rotating-rotor PM boundary refinement",
    )


@_cached_teaching_mesh
def _build_rotating_field_mesh(
    *,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build four conductor cross-sections for the two-phase rotating-field lab."""

    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    offset_mm = _ROTATING_FIELD_COIL_OFFSET_MM
    coil_edge_lc_mm = max(0.32, edge_lc_mm * 1.35)
    return _mesh_teaching_drawing(
        "Rotating-field",
        [
            [disk(x_mm, y_mm, _ROTATING_FIELD_COIL_RADIUS_MM)]
            for x_mm, y_mm in ((0.0, offset_mm), (0.0, -offset_mm), (-offset_mm, 0.0), (offset_mm, 0.0))
        ],
        SizeField(
            edge_mm=coil_edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=coil_edge_lc_mm,
            reach_mm=influence_mm * 1.7,
        ),
        f"{mesh_density} two-phase fixture with four conductor boundaries refined",
        half_size_mm=_ROTATING_FIELD_DOMAIN_HALF_MM,
    )


@_cached_teaching_mesh
def _build_rotating_field_motor_mesh(
    *,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build four wound M350-50A poles joined to a circular steel back-iron ring and PM rotor."""

    return _mesh_teaching_drawing(
        "Rotating-field motor",
        _wound_motor_regions(
            rotor_radius_mm=_ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM,
            yoke_inner_mm=_ROTATING_FIELD_MOTOR_YOKE_INNER_MM,
            yoke_outer_mm=_ROTATING_FIELD_MOTOR_YOKE_OUTER_MM,
            tooth_tip_mm=_ROTATING_FIELD_MOTOR_CORE_INNER_MM,
            tooth_half_width_mm=_ROTATING_FIELD_MOTOR_CORE_HALF_WIDTH_MM,
            tooth_angles_deg=(0.0, 90.0, 180.0, 270.0),
            coil_radius_mm=_ROTATING_FIELD_MOTOR_COIL_RADIUS_MM,
            coil_radii_mm=_ROTATING_FIELD_MOTOR_COIL_RADII_MM,
            coil_side_mm=_ROTATING_FIELD_MOTOR_COIL_SIDE_MM,
        ),
        _wound_motor_sizes(mesh_density),
        f"{mesh_density} Lesson 6 motor fixture with four wound M350-50A poles, "
        "circular steel back-iron ring, eight copper winding sides, and a circular PM rotor",
        half_size_mm=_ROTATING_FIELD_MOTOR_DOMAIN_HALF_MM,
    )


@_cached_teaching_mesh
def _build_three_phase_motor_mesh(
    *,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build six wound M350-50A teeth fused into a circular back-iron ring around a circular PM rotor."""

    return _mesh_teaching_drawing(
        "Three-phase motor",
        _wound_motor_regions(
            rotor_radius_mm=_THREE_PHASE_MOTOR_ROTOR_RADIUS_MM,
            yoke_inner_mm=_THREE_PHASE_MOTOR_YOKE_INNER_MM,
            yoke_outer_mm=_THREE_PHASE_MOTOR_YOKE_OUTER_MM,
            tooth_tip_mm=_THREE_PHASE_MOTOR_CORE_INNER_MM,
            tooth_half_width_mm=_THREE_PHASE_MOTOR_CORE_HALF_WIDTH_MM,
            tooth_angles_deg=(0.0, 60.0, 120.0, 180.0, 240.0, 300.0),
            coil_radius_mm=_THREE_PHASE_MOTOR_COIL_RADIUS_MM,
            coil_radii_mm=_THREE_PHASE_MOTOR_COIL_RADII_MM,
            coil_side_mm=_THREE_PHASE_MOTOR_COIL_SIDE_MM,
        ),
        _wound_motor_sizes(mesh_density),
        f"{mesh_density} Lesson 7 fixture with six wound M350-50A teeth, "
        "circular steel back-iron ring, distributed copper coils, and a circular N42 PM rotor",
        half_size_mm=_THREE_PHASE_MOTOR_DOMAIN_HALF_MM,
    )


@_cached_teaching_mesh
def _build_iron_saturation_mesh(
    *,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Build a conductor and M350-50A annulus with refinement on every material boundary."""

    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    ring_edge_lc_mm = max(0.36, edge_lc_mm * 1.5)
    return _mesh_teaching_drawing(
        "Iron-saturation",
        [[disk(0.0, 0.0, 5.0)], [Ring((0.0, 0.0), 23.0, 11.0)]],
        SizeField(
            edge_mm=ring_edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=ring_edge_lc_mm,
            reach_mm=influence_mm * 1.5,
        ),
        f"{mesh_density} teaching domain with conductor and M350-50A ring refinement",
    )


@_cached_teaching_mesh
def _build_iron_saturation_tooth_mesh(
    *,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    surface_magnet: bool = False,
) -> dict[str, Any]:
    """Build a concentrated winding, nonlinear tooth, airgap, and rotor pole."""

    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)

    def curve(half_width_mm: float, center_y_mm: float, sag_mm: float) -> list[tuple[float, float]]:
        """A shallow arch through 17 points: annular-looking, without a full motor sector."""

        return [
            (half_width_mm * step / 8.0, center_y_mm - sag_mm * (step / 8.0) ** 2)
            for step in range(-8, 9)
        ]

    def curved_band(half_width_mm: float, lower_y_mm: float, upper_y_mm: float, sag_mm: float) -> Polygon:
        return Polygon((
            *curve(half_width_mm, lower_y_mm, sag_mm),
            *reversed(curve(half_width_mm, upper_y_mm, sag_mm)),
        ))

    # Curved rotor bridge leaves a 2 mm centerline airgap.
    rotor_regions = [[curved_band(34.0, -20.0, -10.0, 1.6)]]
    if surface_magnet:
        # The N42 pole follows the same shallow rotor curvature as its M350-50A
        # back iron and sits on the iron's own points, so no sliver of air is left
        # between them. Its north face points across the 2 mm centerline airgap
        # toward the wound stator tooth.
        iron_top = curve(34.0, -15.0, 1.6)
        seat_x_mm = [-9.0, *(x_mm for x_mm, _ in iron_top if abs(x_mm) < 9.0), 9.0]
        seat = [(x_mm, float(np.interp(x_mm, *zip(*iron_top)))) for x_mm in seat_x_mm]
        rotor_regions = [
            [Polygon((*seat, *reversed(curve(9.0, -10.0, 1.6 * (9.0 / 34.0) ** 2))))],
            [curved_band(34.0, -23.0, -15.0, 1.6)],
        ]
    tooth_edge_lc_mm = max(0.28, edge_lc_mm * 1.15)
    return _mesh_teaching_drawing(
        "Iron-tooth",
        [
            # One steel part: a shallow curved yoke that keeps the fixture
            # recognizable as a stator segment, the energized center tooth, and the
            # two adjacent teeth that return its flux.
            [
                curved_band(32.0, 16.0, 26.0, 1.8),
                rectangle(-6.0, -8.0, 12.0, 24.0),
                rectangle(-32.0, -8.0, 8.0, 24.0),
                rectangle(24.0, -8.0, 8.0, 24.0),
            ],
            *rotor_regions,
            # Opposite current directions are the two sides of one tooth coil.
            [rectangle(-20.0, -2.0, 11.0, 15.0)],
            [rectangle(9.0, -2.0, 11.0, 15.0)],
        ],
        SizeField(
            edge_mm=tooth_edge_lc_mm,
            far_mm=far_lc_mm,
            near_mm=tooth_edge_lc_mm,
            reach_mm=influence_mm * 1.5,
        ),
        f"{mesh_density} Lesson 4 concentrated tooth winding with "
        f"curved M350-50A yoke and {'N42 SPM pole on rotor back iron' if surface_magnet else 'rotor segment'}, "
        "three tooth faces, and a 2 mm centerline airgap",
    )


def _contour_payload(contour: object) -> dict[str, Any]:
    if hasattr(contour, "model_dump"):
        return contour.model_dump()  # type: ignore[no-any-return, union-attr]
    if hasattr(contour, "dict"):
        return contour.dict()  # type: ignore[no-any-return, union-attr]
    if isinstance(contour, dict):
        return contour
    raise TypeError(f"Unsupported contour payload: {type(contour)!r}")


def _fixture_local_point(
    x_mm: float,
    y_mm: float,
    center_x_mm: float,
    center_y_mm: float,
    angle_deg: float,
) -> tuple[float, float]:
    """Transform a solved mesh point into the permanent magnet's frame."""

    angle_rad = math.radians(angle_deg)
    dx_mm = x_mm - center_x_mm
    dy_mm = y_mm - center_y_mm
    return (
        math.cos(angle_rad) * dx_mm + math.sin(angle_rad) * dy_mm,
        -math.sin(angle_rad) * dx_mm + math.cos(angle_rad) * dy_mm,
    )


def _integrate_magnet_face_flux_per_depth(
    payload: dict[str, Any],
    *,
    region_label: str,
    local_face_x_mm: float,
    outward_normal_sign: float,
) -> tuple[float, float]:
    """Integrate signed normal B over one magnet face in a 2D solved mesh.

    The returned values are flux per unit out-of-plane depth in Wb/m and the
    integrated face length in m. Element B is piecewise constant for the
    first-order triangles used by this teaching fixture.
    """

    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    regions = payload.get("regions") or []
    element_bx_t = payload.get("element_bx_t") or []
    element_by_t = payload.get("element_by_t") or []
    if not (len(regions) == len(triangles) and len(element_bx_t) == len(triangles) and len(element_by_t) == len(triangles)):
        return 0.0, 0.0

    center_x_mm = float(payload.get("magnet_center_x_mm", 0.0))
    center_y_mm = float(payload.get("magnet_center_y_mm", 0.0))
    angle_deg = float(payload.get("magnet_angle_deg", 0.0))
    angle_rad = math.radians(angle_deg)
    normal_x = outward_normal_sign * math.cos(angle_rad)
    normal_y = outward_normal_sign * math.sin(angle_rad)
    tolerance_mm = 1.0e-5
    flux_per_depth_wb_per_m = 0.0
    face_length_m = 0.0

    for triangle_index, triangle in enumerate(triangles):
        if regions[triangle_index] != region_label:
            continue
        bx_t = float(element_bx_t[triangle_index])
        by_t = float(element_by_t[triangle_index])
        normal_b_t = bx_t * normal_x + by_t * normal_y
        triangle_edges = (
            (triangle[0], triangle[1]),
            (triangle[1], triangle[2]),
            (triangle[2], triangle[0]),
        )
        for first_index, second_index in triangle_edges:
            first = nodes_mm[first_index]
            second = nodes_mm[second_index]
            first_local = _fixture_local_point(
                float(first[0]),
                float(first[1]),
                center_x_mm,
                center_y_mm,
                angle_deg,
            )
            second_local = _fixture_local_point(
                float(second[0]),
                float(second[1]),
                center_x_mm,
                center_y_mm,
                angle_deg,
            )
            if (
                abs(first_local[0] - local_face_x_mm) > tolerance_mm
                or abs(second_local[0] - local_face_x_mm) > tolerance_mm
                or abs(first_local[1]) > _MAGNET_HALF_HEIGHT_MM + tolerance_mm
                or abs(second_local[1]) > _MAGNET_HALF_HEIGHT_MM + tolerance_mm
            ):
                continue
            edge_length_m = (
                math.hypot(
                    float(second[0]) - float(first[0]),
                    float(second[1]) - float(first[1]),
                )
                * 1.0e-3
            )
            flux_per_depth_wb_per_m += normal_b_t * edge_length_m
            face_length_m += edge_length_m

    return flux_per_depth_wb_per_m, face_length_m


def _add_follow_flux_gate_metrics(payload: dict[str, Any]) -> None:
    """Add solver-derived B-versus-total-flux teaching measurements."""

    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        return

    north_per_depth, north_length_m = _integrate_magnet_face_flux_per_depth(
        payload,
        region_label="magnet_n",
        local_face_x_mm=_MAGNET_HALF_WIDTH_MM,
        outward_normal_sign=1.0,
    )
    south_out_per_depth, south_length_m = _integrate_magnet_face_flux_per_depth(
        payload,
        region_label="magnet_s",
        local_face_x_mm=-_MAGNET_HALF_WIDTH_MM,
        outward_normal_sign=-1.0,
    )
    if north_length_m <= 0.0 or south_length_m <= 0.0:
        return

    teaching_depth_m = _TEACHING_DEPTH_MM * 1.0e-3
    north_flux_wb = north_per_depth * teaching_depth_m
    south_in_flux_wb = -south_out_per_depth * teaching_depth_m
    metrics.update(
        {
            "teaching_depth_mm": _TEACHING_DEPTH_MM,
            "north_face_area_mm2": north_length_m * 1.0e3 * _TEACHING_DEPTH_MM,
            "north_face_mean_bn_t": north_per_depth / north_length_m,
            "north_face_flux_wb": north_flux_wb,
            "south_face_flux_wb": south_in_flux_wb,
        }
    )


def run_follow_flux_fixture(
    *,
    steel_return: bool,
    steel_shape: Literal["bar", "plate", "puck"] = "bar",
    steel_center_x_mm: float = 28.0,
    steel_center_y_mm: float = 0.0,
    magnet_center_x_mm: float = 0.0,
    magnet_center_y_mm: float = 0.0,
    magnet_angle_deg: float = 0.0,
    steel_angle_deg: float = 0.0,
    magnet2_enabled: bool = False,
    magnet2_center_x_mm: float = 44.0,
    magnet2_center_y_mm: float = 0.0,
    magnet2_angle_deg: float = 0.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    solve: bool = True,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Mesh and optionally solve the Lesson 1 permanent-magnet teaching fixture."""

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request = {
        "fixture": "follow_flux",
        "steel_return": steel_return,
        "steel_shape": steel_shape,
        "steel_center_x_mm": steel_center_x_mm,
        "steel_center_y_mm": steel_center_y_mm,
        "magnet_center_x_mm": magnet_center_x_mm,
        "magnet_center_y_mm": magnet_center_y_mm,
        "magnet_angle_deg": magnet_angle_deg,
        "magnet2_enabled": magnet2_enabled,
        "magnet2_center_x_mm": magnet2_center_x_mm,
        "magnet2_center_y_mm": magnet2_center_y_mm,
        "magnet2_angle_deg": magnet2_angle_deg,
        "steel_angle_deg": steel_angle_deg,
        "mesh_density": mesh_density,
        "solve": solve,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_follow_flux_mesh(
            steel_return=steel_return,
            steel_shape=steel_shape,
            steel_center_x_mm=steel_center_x_mm,
            steel_center_y_mm=steel_center_y_mm,
            magnet_center_x_mm=magnet_center_x_mm,
            magnet_center_y_mm=magnet_center_y_mm,
            mesh_density=mesh_density,
            magnet_angle_deg=magnet_angle_deg,
            steel_angle_deg=steel_angle_deg,
            magnet2_enabled=magnet2_enabled,
            magnet2_center_x_mm=magnet2_center_x_mm,
            magnet2_center_y_mm=magnet2_center_y_mm,
            magnet2_angle_deg=magnet2_angle_deg,
        )
    with tempfile.TemporaryDirectory(prefix="openem_follow_flux_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        command = [
            str(executable or "magneto2d"),
            str(input_path),
            "--mode",
            "teaching",
            "-o",
            str(output_path),
        ]
        completed = _run_teaching_solver(
            runner,
            command,
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Follow-the-flux fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Follow-the-flux fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Follow-the-flux fixture returned invalid JSON") from exc

    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if solve and az_nodal and nodes_mm and triangles:
        _add_follow_flux_gate_metrics(payload)
        levels = generate_contour_levels(
            az_nodal,
            nodes_mm=nodes_mm,
            triangles=triangles,
        )
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def run_airgap_tax_fixture(
    *,
    airgap_mm: float = 4.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve the Lesson 2 magnet, two-airgap, and steel return-path fixture."""

    if not 0.5 <= airgap_mm <= 8.0:
        raise ValueError("airgap_mm must be between 0.5 and 8.0 mm")

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": "magnetic_circuit",
        "steel_return": True,
        "steel_shape": "circuit",
        # The teaching solver uses this otherwise-unused placement field as
        # the circuit's two equal airgap lengths.
        "steel_center_x_mm": airgap_mm,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_follow_flux_mesh(
            steel_return=True,
            steel_shape="circuit",
            steel_center_x_mm=airgap_mm,
            steel_center_y_mm=0.0,
            magnet_center_x_mm=0.0,
            magnet_center_y_mm=0.0,
            mesh_density=mesh_density,
        )

    with tempfile.TemporaryDirectory(prefix="openem_airgap_tax_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Airgap-tax fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Airgap-tax fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Airgap-tax fixture returned invalid JSON") from exc

    payload["airgap_mm"] = airgap_mm
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        _add_follow_flux_gate_metrics(payload)
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def run_current_field_fixture(
    *,
    current_a: float = 8.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve the Lesson 3 straight-conductor magnetic-field fixture."""

    if not -20.0 <= current_a <= 20.0:
        raise ValueError("current_a must be between -20 and 20 A")

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": "current_wire",
        "steel_return": False,
        "steel_shape": "bar",
        "steel_center_x_mm": 0.0,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "wire_current_a": current_a,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_current_wire_mesh(mesh_density=mesh_density)

    with tempfile.TemporaryDirectory(prefix="openem_current_field_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Current-field fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Current-field fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Current-field fixture returned invalid JSON") from exc

    payload["current_a"] = current_a
    payload["wire_radius_mm"] = 5.0
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def run_iron_saturation_fixture(
    *,
    current_a: float = 100.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve the Lesson 4 nonlinear M350-50A ring at the requested current."""

    if not 0.0 <= current_a <= 1_200.0:
        raise ValueError("current_a must be between 0 and 1200 A")

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": "iron_saturation",
        "steel_return": False,
        "steel_shape": "bar",
        "steel_center_x_mm": 0.0,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "wire_current_a": current_a,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_iron_saturation_mesh(mesh_density=mesh_density)

    with tempfile.TemporaryDirectory(prefix="openem_iron_saturation_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Iron-saturation fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Iron-saturation fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Iron-saturation fixture returned invalid JSON") from exc

    payload["current_a"] = current_a
    payload["wire_radius_mm"] = 5.0
    payload["iron_ring_inner_radius_mm"] = 11.0
    payload["iron_ring_outer_radius_mm"] = 23.0
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def _run_iron_saturation_tooth_fixture(
    *,
    current_a: float = 8.0,
    surface_magnet: bool,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve Lesson 4's wound tooth against steel or an N42 SPM pole."""

    if not 0.0 <= current_a <= 20.0:
        raise ValueError("current_a must be between 0 and 20 A")

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": (
            "iron_saturation_spm_tooth"
            if surface_magnet
            else "iron_saturation_tooth"
        ),
        "steel_return": False,
        "steel_shape": "bar",
        "steel_center_x_mm": 0.0,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "wire_current_a": current_a,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_iron_saturation_tooth_mesh(
            mesh_density=mesh_density,
            surface_magnet=surface_magnet,
        )

    fixture_name = "SPM-tooth" if surface_magnet else "Iron-tooth"
    with tempfile.TemporaryDirectory(
        prefix=(
            "openem_iron_saturation_spm_tooth_"
            if surface_magnet
            else "openem_iron_saturation_tooth_"
        )
    ) as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"{fixture_name} fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError(f"{fixture_name} fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError(
                f"{fixture_name} fixture returned invalid JSON"
            ) from exc

    payload["current_a"] = current_a
    payload["coil_turns"] = 400
    payload["airgap_mm"] = 2.0
    payload["tooth_width_mm"] = 12.0
    payload["surface_magnet"] = surface_magnet
    if surface_magnet:
        payload["magnet_grade"] = "N42"
        payload["magnet_thickness_mm"] = 5.0
        payload["magnet_width_mm"] = 18.0
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def run_iron_saturation_tooth_fixture(
    *,
    current_a: float = 8.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve Lesson 4's wound tooth against a curved M350-50A rotor return."""

    return _run_iron_saturation_tooth_fixture(
        current_a=current_a,
        surface_magnet=False,
        mesh_density=mesh_density,
        runner=runner,
    )


def run_iron_saturation_spm_tooth_fixture(
    *,
    current_a: float = 0.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve Lesson 4's wound tooth facing an N42 surface magnet."""

    return _run_iron_saturation_tooth_fixture(
        current_a=current_a,
        surface_magnet=True,
        mesh_density=mesh_density,
        runner=runner,
    )


def run_field_force_fixture(
    *,
    current_a: float = 8.0,
    pole_gap_mm: float = 8.0,
    wire_only: bool = False,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve the Lesson 5 combined field or its current-only FEM component."""

    if not -20.0 <= current_a <= 20.0:
        raise ValueError("current_a must be between -20 and 20 A")
    if not _FORCE_MIN_POLE_GAP_MM <= pole_gap_mm <= _FORCE_MAX_POLE_GAP_MM:
        raise ValueError("pole_gap_mm must be between 0.5 and 16 mm")

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": "current_force_wire" if wire_only else "current_force",
        "steel_return": False,
        "steel_shape": "bar",
        # The force fixtures do not contain steel. This otherwise-unused teaching
        # request coordinate carries the symmetric surface gap into Magneto2D.
        "steel_center_x_mm": pole_gap_mm,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "wire_current_a": current_a,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_current_force_mesh(pole_gap_mm=pole_gap_mm, mesh_density=mesh_density)

    with tempfile.TemporaryDirectory(prefix="openem_field_force_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Field-force fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Field-force fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Field-force fixture returned invalid JSON") from exc

    payload["current_a"] = current_a
    payload["pole_gap_mm"] = pole_gap_mm
    payload["wire_only"] = wire_only
    payload["wire_radius_mm"] = 4.0
    payload["teaching_depth_mm"] = 10.0
    payload["magnet_inner_x_mm"] = 4.0 + pole_gap_mm
    payload["magnet_outer_x_mm"] = 4.0 + pole_gap_mm + _FORCE_MAGNET_WIDTH_MM
    payload["magnet_half_height_mm"] = _FORCE_MAGNET_HALF_HEIGHT_MM
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = (
            _wire_field_absolute_contour_levels(az_nodal, current_a)
            if wire_only
            else generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        )
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    if wire_only:
        payload["contour_reference_current_a"] = _WIRE_FIELD_REFERENCE_CURRENT_A
        payload["contour_interval_is_fixed"] = True
    return payload


def run_linear_motor_capstone_fixture(
    *,
    current_a: float = 0.0,
    airgap_mm: float = 8.0,
    magnet_orientations: tuple[int, int, int, int] = (1, 1, 1, 1),
    winding_spacing_mm: float = 18.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    timeout_s: float = _LINEAR_CAPSTONE_WORKER_TIMEOUT_S,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve the Chapter 1 moving-coil capstone with PM and winding sources."""

    if not -20.0 <= current_a <= 20.0:
        raise ValueError("current_a must be between -20 and 20 A")
    if not 2.0 <= airgap_mm <= 10.0:
        raise ValueError("airgap_mm must be between 2 and 10 mm")
    if not 12.0 <= winding_spacing_mm <= 22.0:
        raise ValueError("winding_spacing_mm must be between 12 and 22 mm")
    if timeout_s <= 0.0:
        raise ValueError("timeout_s must be positive")
    if len(magnet_orientations) != 4 or any(
        orientation not in {-1, 1} for orientation in magnet_orientations
    ):
        raise ValueError("magnet_orientations must contain four values of -1 or 1")

    deadline = time.monotonic() + timeout_s
    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": "linear_motor_capstone",
        "steel_return": False,
        "steel_shape": "bar",
        # The capstone owns its fixed steel return. This otherwise-unused
        # coordinate carries the pole-face-to-conductor clearance to Magneto2D.
        "steel_center_x_mm": airgap_mm,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "wire_current_a": current_a,
        "capstone_magnet_orientations": list(magnet_orientations),
        "capstone_winding_spacing_mm": winding_spacing_mm,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _build_linear_motor_capstone_mesh(
            airgap_mm=airgap_mm,
            winding_spacing_mm=winding_spacing_mm,
            mesh_density=mesh_density,
        )

    with tempfile.TemporaryDirectory(prefix="openem_linear_capstone_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        command = [
            str(executable or "magneto2d"),
            str(input_path),
            "--mode",
            "teaching",
            "-o",
            str(output_path),
        ]
        remaining_s = deadline - time.monotonic()
        if remaining_s <= 0.0:
            raise TimeoutError(f"Linear-capstone fixture timed out after {timeout_s:g}s")
        try:
            completed = _run_teaching_solver(
                runner,
                command,
                cwd=tmp_path,
                timeout=remaining_s,
            )
        except subprocess.TimeoutExpired as exc:
            # subprocess.run terminates and waits for the child before raising,
            # so the API cannot return while Magneto2D is still running.
            raise TimeoutError(
                f"Linear-capstone fixture timed out after {timeout_s:g}s"
            ) from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Linear-capstone fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Linear-capstone fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Linear-capstone fixture returned invalid JSON") from exc

    payload["current_a"] = current_a
    payload["airgap_mm"] = airgap_mm
    payload["magnet_orientations"] = list(magnet_orientations)
    payload["winding_signs"] = [1, -1, 1, -1]
    payload["winding_spacing_mm"] = winding_spacing_mm
    payload["winding_turns"] = 3
    payload["wire_radius_mm"] = _LINEAR_CAPSTONE_WIRE_RADIUS_MM
    payload["wire_center_y_mm"] = (
        _LINEAR_CAPSTONE_MAGNET_TOP_MM
        + airgap_mm
        + _LINEAR_CAPSTONE_WIRE_RADIUS_MM
    )
    payload["teaching_depth_mm"] = _TEACHING_DEPTH_MM
    metrics = payload.get("metrics") or {}
    force_x_n = metrics.get("wire_force_x_n")
    force_y_n = metrics.get("wire_force_y_n")
    force_magnitude_n = metrics.get("wire_force_magnitude_n")
    payload["net_force_x_n"] = float(force_x_n) if force_x_n is not None else None
    payload["net_force_y_n"] = float(force_y_n) if force_y_n is not None else None
    payload["net_force_magnitude_n"] = (
        float(force_magnitude_n) if force_magnitude_n is not None else None
    )
    payload["force_method"] = "volume_lorentz_j_cross_b"
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = generate_contour_levels(
            az_nodal,
            nodes_mm=nodes_mm,
            triangles=triangles,
        )
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


_MOTOR_LOOP_RADIUS_MM = 7.5
_MOTOR_LOOP_WIRE_RADIUS_MM = 2.5
_MOTOR_LOOP_MAGNET_WIDTH_MM = 18.0
_MOTOR_LOOP_MAGNET_HALF_HEIGHT_MM = 22.0
_MOTOR_LOOP_MAGNET_BR_T = 1.28
_MOTOR_LOOP_MAGNET_MU_R = 1.05


def _motor_loop_side_centers_mm(loop_angle_deg: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Return active conductor centers ((x1, y1), (x2, y2)) in mm for loop angle delta.

    At delta = 90 deg the loop is horizontal (side 1 on the left carrying +I out,
    side 2 on the right carrying -I in), matching the 2D schematic and 3D viewer.
    """

    phi = math.radians(loop_angle_deg - 90.0)
    x1 = -_MOTOR_LOOP_RADIUS_MM * math.cos(phi)
    y1 = -_MOTOR_LOOP_RADIUS_MM * math.sin(phi)
    return (x1, y1), (-x1, -y1)


@_cached_teaching_mesh
def _build_field_force_motor_mesh(
    *,
    geometry_angle_deg: float = 90.0,
    pole_gap_mm: float = 8.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Mesh two N42 poles and BOTH rotating copper conductors of the motor loop."""

    if not _FORCE_MIN_POLE_GAP_MM <= pole_gap_mm <= _FORCE_MAX_POLE_GAP_MM:
        raise ValueError("pole_gap_mm must be between 0.5 and 16 mm")
    _, far_lc_mm, edge_lc_mm, influence_mm = _teaching_mesh_sizes(mesh_density)
    size_min = max(0.95, edge_lc_mm * 1.9)
    return _mesh_teaching_drawing(
        "Motor-loop",
        [
            *_facing_magnets(12.0 + pole_gap_mm * 0.5, _MOTOR_LOOP_MAGNET_WIDTH_MM, _MOTOR_LOOP_MAGNET_HALF_HEIGHT_MM),
            *([disk(x_mm, y_mm, _MOTOR_LOOP_WIRE_RADIUS_MM)] for x_mm, y_mm in _motor_loop_side_centers_mm(geometry_angle_deg)),
        ],
        SizeField(
            edge_mm=size_min,
            far_mm=max(4.8, far_lc_mm * 1.15),
            near_mm=0.9,
            reach_mm=influence_mm * 1.5,
            min_circle_nodes=18,
        ),
        f"{mesh_density} 2-conductor rotating motor-loop mesh at {geometry_angle_deg:.1f}°",
    )


def run_field_force_motor_fixture(
    *,
    current_a: float = 8.0,
    loop_angle_deg: float = 90.0,
    pole_gap_mm: float = 8.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve the real 2-conductor rotating motor loop between N42 poles in Magneto2D.

    Places BOTH active loop sides (+I and -I) at their true coordinates for
    ``loop_angle_deg``, solves the coupled 2D magnetostatic field through
    Magneto2D ``--mode field``, and integrates J x B force on each conductor
    and total shaft torque about the origin.
    """

    if not math.isfinite(loop_angle_deg) or not 0.0 <= loop_angle_deg <= 360.0:
        raise ValueError("loop_angle_deg must be between 0 and 360 degrees")
    if not -20.0 <= current_a <= 20.0:
        raise ValueError("current_a must be between -20 and 20 A")
    if not _FORCE_MIN_POLE_GAP_MM <= pole_gap_mm <= _FORCE_MAX_POLE_GAP_MM:
        raise ValueError("pole_gap_mm must be between 0.5 and 16 mm")

    resolved_angle_deg = float(loop_angle_deg)
    # Disk geometry repeats every 180 deg (sides swap signs when crossing 180 deg)
    geometry_angle_deg = round(resolved_angle_deg % 180.0, 1)
    if geometry_angle_deg >= 180.0:
        geometry_angle_deg = 0.0

    t0 = time.perf_counter()
    mesh = _build_field_force_motor_mesh(
        geometry_angle_deg=geometry_angle_deg,
        pole_gap_mm=round(pole_gap_mm, 3),
        mesh_density=mesh_density,
    )
    nodes_mm: list[list[float]] = mesh["nodes_mm"]
    triangles: list[list[int]] = mesh["triangles"]

    mag_inner_x = 12.0 + pole_gap_mm * 0.5
    mag_outer_x = mag_inner_x + _MOTOR_LOOP_MAGNET_WIDTH_MM
    mag_hh = _MOTOR_LOOP_MAGNET_HALF_HEIGHT_MM
    (x1, y1), (x2, y2) = _motor_loop_side_centers_mm(resolved_angle_deg)
    r_w2 = (_MOTOR_LOOP_WIRE_RADIUS_MM + 1.0e-4) ** 2
    area_wire_m2 = math.pi * (_MOTOR_LOOP_WIRE_RADIUS_MM * 1.0e-3) ** 2
    j_mag = current_a / area_wire_m2

    regions: list[str] = []
    elements: list[dict[str, Any]] = []
    side_tag: list[int] = []  # 1 = side1 (+I), -1 = side2 (-I), 0 = other
    for a, b, c in triangles:
        cx = (nodes_mm[a][0] + nodes_mm[b][0] + nodes_mm[c][0]) / 3.0
        cy = (nodes_mm[a][1] + nodes_mm[b][1] + nodes_mm[c][1]) / 3.0
        if -mag_outer_x <= cx <= -mag_inner_x and -mag_hh <= cy <= mag_hh:
            regions.append("force_magnet_n")
            side_tag.append(0)
            elements.append({
                "material_id": 1,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [_MOTOR_LOOP_MAGNET_BR_T, 0.0],
            })
        elif mag_inner_x <= cx <= mag_outer_x and -mag_hh <= cy <= mag_hh:
            regions.append("force_magnet_s")
            side_tag.append(0)
            elements.append({
                "material_id": 1,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [_MOTOR_LOOP_MAGNET_BR_T, 0.0],
            })
        elif (cx - x1) ** 2 + (cy - y1) ** 2 <= r_w2:
            regions.append("tooth_coil_out" if current_a >= 0.0 else "tooth_coil_in")
            side_tag.append(1)
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": j_mag,
                "remanence_t": [0.0, 0.0],
            })
        elif (cx - x2) ** 2 + (cy - y2) ** 2 <= r_w2:
            regions.append("tooth_coil_in" if current_a >= 0.0 else "tooth_coil_out")
            side_tag.append(-1)
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": -j_mag,
                "remanence_t": [0.0, 0.0],
            })
        else:
            regions.append("air")
            side_tag.append(0)
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })

    problem = {
        "kind": "magnetostatic_problem",
        "version": "1.0",
        "units": {"length": "mm"},
        "mesh": {"nodes": nodes_mm, "triangles": triangles},
        "materials": [
            {"kind": "linear", "mu_r": 1.0},
            {"kind": "linear", "mu_r": _MOTOR_LOOP_MAGNET_MU_R},
        ],
        "elements": elements,
        "boundaries": {"dirichlet_az_zero_nodes": mesh["boundary_nodes"]},
    }

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    with tempfile.TemporaryDirectory(prefix="openem_field_force_motor_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "problem.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(problem))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "field",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Motor-loop solve failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Motor-loop solve produced no report")
        try:
            report: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Motor-loop solve returned invalid JSON") from exc

    solution = report["solution"]
    az_nodal: list[float] = solution["az_nodal"]
    fields: list[dict[str, float]] = solution["element_fields"]
    if len(az_nodal) != len(nodes_mm) or len(fields) != len(triangles):
        raise Magneto2DExecutionError("Motor-loop solve returned a field that does not match its mesh")

    depth_m = _TEACHING_DEPTH_MM * 1.0e-3
    f1x = f1y = f2x = f2y = torque_nm = 0.0
    center_bx_samples: list[float] = []
    for (a, b, c), s_tag, fld in zip(triangles, side_tag, fields):
        xa, ya = nodes_mm[a]
        xb, yb = nodes_mm[b]
        xc, yc = nodes_mm[c]
        cx_mm = (xa + xb + xc) / 3.0
        cy_mm = (ya + yb + yc) / 3.0
        if cx_mm * cx_mm + cy_mm * cy_mm <= 9.0:
            center_bx_samples.append(fld["bx"])
        if s_tag == 0:
            continue
        area_m2 = 0.5 * abs((xb - xa) * (yc - ya) - (xc - xa) * (yb - ya)) * 1.0e-6
        jz = s_tag * j_mag
        fx = -jz * fld["by"] * area_m2 * depth_m
        fy = +jz * fld["bx"] * area_m2 * depth_m
        torque_nm += (cx_mm * 1.0e-3) * fy - (cy_mm * 1.0e-3) * fx
        if s_tag > 0:
            f1x += fx
            f1y += fy
        else:
            f2x += fx
            f2y += fy

    center_bx_t = sum(center_bx_samples) / len(center_bx_samples) if center_bx_samples else 0.0
    side_force_magnitude_n = 0.5 * (math.hypot(f1x, f1y) + math.hypot(f2x, f2y))
    side_force_bil_n = abs(center_bx_t * current_a * depth_m)
    loop_spacing_m = 2.0 * _MOTOR_LOOP_RADIUS_MM * 1.0e-3
    torque_max_nm = loop_spacing_m * max(side_force_magnitude_n, side_force_bil_n)

    levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
    contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
    elapsed_ms = int(round((time.perf_counter() - t0) * 1000.0))

    return {
        "schema_version": "openem.teaching_field.v1",
        "fixture": "current_force_motor",
        "solved": True,
        "motor_effect_solve": True,
        "current_a": current_a,
        "pole_gap_mm": pole_gap_mm,
        "wire_radius_mm": _MOTOR_LOOP_WIRE_RADIUS_MM,
        "loop_radius_mm": _MOTOR_LOOP_RADIUS_MM,
        "teaching_depth_mm": _TEACHING_DEPTH_MM,
        "magnet_inner_x_mm": mag_inner_x,
        "magnet_outer_x_mm": mag_outer_x,
        "magnet_half_height_mm": mag_hh,
        "loop_angle_deg": resolved_angle_deg,
        "fem_reference_angle_deg": 90.0,
        "side1_x_mm": x1,
        "side1_y_mm": y1,
        "side2_x_mm": x2,
        "side2_y_mm": y2,
        "side1_force_x_n": f1x,
        "side1_force_y_n": f1y,
        "side2_force_x_n": f2x,
        "side2_force_y_n": f2y,
        "active_side_force_y_n": f1y,
        "opposite_side_force_y_n": f2y,
        "side_force_magnitude_n": side_force_magnitude_n,
        "side_force_bil_n": side_force_bil_n,
        "net_force_y_n": f1y + f2y,
        "loop_active_side_spacing_mm": 2.0 * _MOTOR_LOOP_RADIUS_MM,
        "torque_max_nm": torque_max_nm,
        "torque_nm": torque_nm,
        "projection_method": "two_conductor_2d_fem_loop",
        "config_summary": {
            "topology": "Two-conductor rotating motor loop between N42 poles",
            "slots": 0,
            "poles": 2,
            "stator_od_mm": _DOMAIN_X_MAX_MM - _DOMAIN_X_MIN_MM,
            "rotor_od_mm": 2.0 * _MOTOR_LOOP_RADIUS_MM,
            "magnet_thickness_mm": _MOTOR_LOOP_MAGNET_WIDTH_MM,
        },
        "mesh_info": {
            "num_nodes": len(nodes_mm),
            "num_triangles": len(triangles),
            "pole_pitch_deg": 360.0,
            "n_pole_pitches": 1,
            "total_span_deg": 360.0,
            "mesh_source": "magnetomesh",
            "mesh_source_detail": mesh["source_detail"],
        },
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "n_pole_pitches": 1,
        "total_span_deg": 360.0,
        "generation_time_ms": elapsed_ms,
        "az_nodal": az_nodal,
        "element_b_mag_t": [fld["b_mag"] for fld in fields],
        "element_bx_t": [fld["bx"] for fld in fields],
        "element_by_t": [fld["by"] for fld in fields],
        "contour_levels": [_contour_payload(contour) for contour in contours],
        "az_min": min(az_nodal),
        "az_max": max(az_nodal),
        "metrics": {
            "wire_force_x_n": f1x + f2x,
            "wire_force_y_n": f1y,
            "wire_force_magnitude_n": side_force_magnitude_n,
            "wire_force_bil_n": side_force_bil_n,
            "wire_mean_bx_t": center_bx_t,
            "airgap_bx_center_t": center_bx_t,
            "torque_nm": torque_nm,
        },
    }


def _mirror_mesh_left_right(mesh: dict[str, Any]) -> dict[str, Any]:
    """Return ``mesh`` reflected in the vertical axis, triangles still anticlockwise."""

    return {
        **mesh,
        "nodes_mm": [[-x_mm, y_mm, *rest] for x_mm, y_mm, *rest in mesh["nodes_mm"]],
        "triangles": [[a, c, b] for a, b, c in mesh["triangles"]],
    }


def _rotor_chase_mesh(*, rotor_angle_deg: float, **mesh_options: Any) -> dict[str, Any]:
    """Return the Lesson 6 mesh for a rotor angle, meshing only 0 to 90 degrees.

    The bar rotor outlines the same shape every half turn, and the fixture is
    symmetric left to right, so the mesh at an angle past 90 degrees is the
    mirror image of the mesh at 180 degrees minus that angle. Which half of
    the bar is north is the solver's business, not the mesh's.
    """

    half_turn_deg = round(rotor_angle_deg % 180.0, 6)
    if half_turn_deg <= 90.0:
        return _build_rotor_chase_mesh(rotor_angle_deg=half_turn_deg, **mesh_options)
    return _mirror_mesh_left_right(
        _build_rotor_chase_mesh(rotor_angle_deg=round(180.0 - half_turn_deg, 6), **mesh_options)
    )


def _run_rotor_chase_solenoid_field(
    *,
    field_source: Literal["stator", "rotor", "combined"],
    normalized_angle_deg: float,
    pole_gap_mm: float,
    source_current_a: float,
    mesh_density: Literal["coarse", "normal", "fine"],
    runner: Any,
) -> dict[str, Any]:
    """Solve Lesson 5's distributed-solenoid electromagnet through Magneto2D --mode field."""

    t0 = time.perf_counter()
    mesh = _rotor_chase_mesh(
        rotor_angle_deg=normalized_angle_deg,
        pole_gap_mm=pole_gap_mm,
        source_kind="electromagnet",
        mesh_density=mesh_density,
    )
    nodes_mm: list[list[float]] = mesh["nodes_mm"]
    triangles: list[list[int]] = mesh["triangles"]

    rotor_hl = _ROTOR_CHASE_ROTOR_LENGTH_MM / 2.0
    rotor_hh = _ROTOR_CHASE_ROTOR_THICKNESS_MM / 2.0
    stator_inner_x = rotor_hl + pole_gap_mm
    stator_outer_x = stator_inner_x + _FORCE_MAGNET_WIDTH_MM
    pole_center_x = 0.5 * (stator_inner_x + stator_outer_x)
    stator_hh = _FORCE_MAGNET_HALF_HEIGHT_MM

    stator_enabled = field_source != "rotor"
    rotor_enabled = field_source != "stator"
    n_turns_per_pole = len(_ROTOR_CHASE_SOLENOID_TURN_OFFSETS_MM)
    turns_per_disk = _ROTOR_CHASE_SOLENOID_TURNS / float(n_turns_per_pole)
    disk_area_m2 = math.pi * (_ROTOR_CHASE_SOLENOID_COIL_RADIUS_MM * 1.0e-3) ** 2
    j_mag = (source_current_a * turns_per_disk / disk_area_m2) if stator_enabled else 0.0
    r_coil2 = (_ROTOR_CHASE_SOLENOID_COIL_RADIUS_MM + 1.0e-4) ** 2

    coil_disks: list[tuple[float, float, float]] = []
    for side in (-1.0, 1.0):
        px = side * pole_center_x
        for dx_mm in _ROTOR_CHASE_SOLENOID_TURN_OFFSETS_MM:
            cx_w = px + dx_mm
            coil_disks.append((cx_w, _ROTOR_CHASE_SOLENOID_COIL_Y_MM, +1.0))
            coil_disks.append((cx_w, -_ROTOR_CHASE_SOLENOID_COIL_Y_MM, -1.0))

    ang_rad = math.radians(normalized_angle_deg)
    cos_a = math.cos(ang_rad)
    sin_a = math.sin(ang_rad)
    rotor_br = (
        [_ROTOR_CHASE_MAGNET_BR_T * cos_a, _ROTOR_CHASE_MAGNET_BR_T * sin_a]
        if rotor_enabled
        else [0.0, 0.0]
    )

    regions: list[str] = []
    elements: list[dict[str, Any]] = []
    centroids_areas: list[tuple[float, float, float]] = []
    for a, b, c in triangles:
        xa, ya = nodes_mm[a]
        xb, yb = nodes_mm[b]
        xc, yc = nodes_mm[c]
        cx = (xa + xb + xc) / 3.0
        cy = (ya + yb + yc) / 3.0
        area_m2 = 0.5 * abs((xb - xa) * (yc - ya) - (xc - xa) * (yb - ya)) * 1.0e-6
        centroids_areas.append((cx, cy, area_m2))

        lx = cx * cos_a + cy * sin_a
        ly = -cx * sin_a + cy * cos_a
        if -rotor_hl <= lx <= rotor_hl and -rotor_hh <= ly <= rotor_hh:
            regions.append("magnet_s" if lx < 0.0 else "magnet_n")
            elements.append({
                "material_id": 1,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": rotor_br,
            })
            continue

        hit_sign: float | None = None
        if abs(cy) >= _ROTOR_CHASE_SOLENOID_COIL_Y_MM - _ROTOR_CHASE_SOLENOID_COIL_RADIUS_MM - 0.1:
            for wx, wy, y_sign in coil_disks:
                dx = cx - wx
                dy = cy - wy
                if dx * dx + dy * dy <= r_coil2:
                    hit_sign = y_sign
                    break
        if hit_sign is not None:
            regions.append("wire")
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": hit_sign * j_mag,
                "remanence_t": [0.0, 0.0],
            })
        elif (-stator_outer_x <= cx <= -stator_inner_x or stator_inner_x <= cx <= stator_outer_x) and -stator_hh <= cy <= stator_hh:
            regions.append("stator_yoke")
            elements.append({
                "material_id": 2,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })
        else:
            regions.append("air")
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })

    problem = {
        "kind": "magnetostatic_problem",
        "version": "1.0",
        "units": {"length": "mm"},
        "mesh": {"nodes": nodes_mm, "triangles": triangles},
        "materials": [
            {"kind": "linear", "mu_r": 1.0},
            {"kind": "linear", "mu_r": _ROTOR_CHASE_MAGNET_MU_R},
            {"kind": "linear", "mu_r": _ROTOR_CHASE_STEEL_MU_R},
        ],
        "elements": elements,
        "boundaries": {"dirichlet_az_zero_nodes": mesh["boundary_nodes"]},
    }

    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    with tempfile.TemporaryDirectory(prefix="openem_rotor_chase_solenoid_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "problem.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(problem))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "field",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Rotor-chase solenoid solve failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Rotor-chase solenoid solve produced no report")
        try:
            report: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Rotor-chase solenoid solve returned invalid JSON") from exc

    solution = report["solution"]
    az_nodal: list[float] = solution["az_nodal"]
    fields: list[dict[str, float]] = solution["element_fields"]
    if len(az_nodal) != len(nodes_mm) or len(fields) != len(triangles):
        raise Magneto2DExecutionError("Rotor-chase solenoid solve returned mismatched mesh fields")

    element_bx_t = [float(f["bx"]) for f in fields]
    element_by_t = [float(f["by"]) for f in fields]
    element_b_mag_t = [float(f["b_mag"]) for f in fields]

    center_bx_num = center_by_num = center_area = 0.0
    working_gap_b: list[tuple[float, float]] = []
    outside_b: list[tuple[float, float]] = []
    iron_b: list[tuple[float, float]] = []
    for (cx, cy, area_m2), reg, bx, by, bm in zip(
        centroids_areas, regions, element_bx_t, element_by_t, element_b_mag_t
    ):
        if reg == "air":
            r = math.hypot(cx, cy)
            if r <= 6.0:
                center_bx_num += bx * area_m2
                center_by_num += by * area_m2
                center_area += area_m2
                working_gap_b.append((bm, area_m2))
        elif reg == "stator_yoke":
            iron_b.append((bm, area_m2))
        if abs(cx) >= 36.0 or abs(cy) >= 27.0:
            outside_b.append((bm, area_m2))

    center_bx = center_bx_num / center_area if center_area > 0.0 else 0.0
    center_by = center_by_num / center_area if center_area > 0.0 else 0.0
    center_b = math.hypot(center_bx, center_by)
    center_angle_deg = (math.degrees(math.atan2(center_by, center_bx)) + 360.0) % 360.0
    solve_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
    contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)

    return {
        "schema_version": "openem.teaching_field.v1",
        "fixture": f"rotor_chase_coil_{field_source}",
        "steel_return": False,
        "steel_shape": "bar",
        "steel_center_x_mm": pole_gap_mm,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": normalized_angle_deg,
        "magnet2_enabled": False,
        "magnet2_center_x_mm": 44.0,
        "magnet2_center_y_mm": 0.0,
        "magnet2_angle_deg": 0.0,
        "steel_angle_deg": 0.0,
        "wire_current_a": source_current_a,
        "solved": True,
        "config_summary": {
            "topology": "Wound M350-50A stator poles with a free PM rotor",
            "slots": 0,
            "poles": 4,
            "stator_od_mm": 100.0,
            "rotor_od_mm": _ROTOR_CHASE_ROTOR_LENGTH_MM,
            "magnet_thickness_mm": _ROTOR_CHASE_ROTOR_THICKNESS_MM,
            "stack_length_mm": 10.0,
        },
        "mesh_info": {
            "num_nodes": len(nodes_mm),
            "num_triangles": len(triangles),
            "pole_pitch_deg": 360.0,
            "n_pole_pitches": 1,
            "total_span_deg": 360.0,
            "mesh_source_detail": mesh.get("source_detail", ""),
            "mesh_source": "magnetomesh",
            "corner_refinement": True,
            "mesh_density": mesh_density,
        },
        "n_pole_pitches": 1,
        "total_span_deg": 360.0,
        "generation_time_ms": int(round(solve_ms)),
        "field_source": field_source,
        "source_kind": "electromagnet",
        "source_current_a": source_current_a,
        "rotor_angle_deg": normalized_angle_deg,
        "pole_gap_mm": pole_gap_mm,
        "rotor_length_mm": _ROTOR_CHASE_ROTOR_LENGTH_MM,
        "rotor_thickness_mm": _ROTOR_CHASE_ROTOR_THICKNESS_MM,
        "stator_magnet_width_mm": _FORCE_MAGNET_WIDTH_MM,
        "stator_magnet_half_height_mm": _FORCE_MAGNET_HALF_HEIGHT_MM,
        "coil_radius_mm": _ROTOR_CHASE_SOLENOID_COIL_RADIUS_MM,
        "coil_y_mm": _ROTOR_CHASE_SOLENOID_COIL_Y_MM,
        "coil_turns": _ROTOR_CHASE_SOLENOID_TURNS,
        "coil_turn_offsets_mm": list(_ROTOR_CHASE_SOLENOID_TURN_OFFSETS_MM),
        "magnet_only": False,
        "bh_curve": None,
        "mesh_density": mesh_density,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "az_nodal": az_nodal,
        "az_min": min(az_nodal) if az_nodal else 0.0,
        "az_max": max(az_nodal) if az_nodal else 0.0,
        "element_bx_t": element_bx_t,
        "element_by_t": element_by_t,
        "element_b_mag_t": element_b_mag_t,
        "contour_levels": [_contour_payload(c) for c in contours],
        "metrics": {
            "working_gap_mean_b_t": _area_mean(working_gap_b),
            "outside_field_mean_b_t": _area_mean(outside_b),
            "return_path_mean_b_t": None,
            "peak_b_t": max(element_b_mag_t) if element_b_mag_t else 0.0,
            "probe_tangential_b_t": None,
            "iron_mean_b_t": _area_mean(iron_b),
            "center_bx_t": center_bx,
            "center_by_t": center_by,
            "center_b_t": center_b,
            "center_field_angle_deg": center_angle_deg,
            "triangle_count": len(triangles),
            "node_count": len(nodes_mm),
            "solve_ms": solve_ms,
        },
    }


def run_rotor_chase_fixture(
    *,
    field_source: Literal["stator", "rotor", "combined"] = "combined",
    rotor_angle_deg: float = 90.0,
    pole_gap_mm: float = 8.0,
    source_kind: Literal["pm", "electromagnet"] = "pm",
    source_current_a: float = 0.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve Lesson 6 with permanent-magnet or wound-pole field sources."""

    if field_source not in {"stator", "rotor", "combined"}:
        raise ValueError("field_source must be stator, rotor, or combined")
    if source_kind not in {"pm", "electromagnet"}:
        raise ValueError("source_kind must be pm or electromagnet")
    if not math.isfinite(source_current_a) or abs(source_current_a) > 20.0:
        raise ValueError("source_current_a must be finite and between -20 and 20 A")
    if not math.isfinite(rotor_angle_deg):
        raise ValueError("rotor_angle_deg must be finite")
    if not 2.0 <= pole_gap_mm <= 16.0:
        raise ValueError("pole_gap_mm must be between 2 and 16 mm")

    normalized_angle_deg = rotor_angle_deg % 360.0
    if source_kind == "electromagnet":
        return _run_rotor_chase_solenoid_field(
            field_source=field_source,
            normalized_angle_deg=normalized_angle_deg,
            pole_gap_mm=pole_gap_mm,
            source_current_a=source_current_a,
            mesh_density=mesh_density,
            runner=runner,
        )
    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": (
            f"rotor_chase_coil_{field_source}"
            if source_kind == "electromagnet"
            else f"rotor_chase_{field_source}"
        ),
        "steel_return": False,
        "steel_shape": "bar",
        # This otherwise-unused coordinate carries the rotor-to-stator gap.
        "steel_center_x_mm": pole_gap_mm,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": normalized_angle_deg,
        "steel_angle_deg": 0.0,
        "wire_current_a": source_current_a if source_kind == "electromagnet" else 0.0,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if runner is subprocess.run:
        request["imported_mesh"] = _rotor_chase_mesh(
            rotor_angle_deg=normalized_angle_deg,
            pole_gap_mm=pole_gap_mm,
            source_kind=source_kind,
            mesh_density=mesh_density,
        )

    with tempfile.TemporaryDirectory(prefix="openem_rotor_chase_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Rotor-chase fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Rotor-chase fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Rotor-chase fixture returned invalid JSON") from exc

    payload["field_source"] = field_source
    payload["source_kind"] = source_kind
    payload["source_current_a"] = source_current_a if source_kind == "electromagnet" else 0.0
    payload["rotor_angle_deg"] = normalized_angle_deg
    payload["pole_gap_mm"] = pole_gap_mm
    payload["rotor_length_mm"] = _ROTOR_CHASE_ROTOR_LENGTH_MM
    payload["rotor_thickness_mm"] = _ROTOR_CHASE_ROTOR_THICKNESS_MM
    payload["stator_magnet_width_mm"] = _FORCE_MAGNET_WIDTH_MM
    payload["stator_magnet_half_height_mm"] = _FORCE_MAGNET_HALF_HEIGHT_MM
    payload["coil_radius_mm"] = _ROTOR_CHASE_COIL_RADIUS_MM
    payload["coil_y_mm"] = _ROTOR_CHASE_COIL_Y_MM
    payload["coil_turns"] = _ROTOR_CHASE_COIL_TURNS
    payload["magnet_only"] = source_kind == "pm"
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def run_rotating_field_fixture(
    *,
    electrical_angle_deg: float = 0.0,
    peak_current_a: float = 8.0,
    field_component: Literal["combined", "phase_a", "phase_b"] = "combined",
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    imported_mesh: dict[str, Any] | None = None,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Solve one two-phase quadrature-current frame for Lesson 6."""

    if not 0.0 <= peak_current_a <= 20.0:
        raise ValueError("peak_current_a must be between 0 and 20 A")
    if not math.isfinite(electrical_angle_deg):
        raise ValueError("electrical_angle_deg must be finite")
    if field_component not in {"combined", "phase_a", "phase_b"}:
        raise ValueError("field_component must be combined, phase_a, or phase_b")

    normalized_angle_deg = electrical_angle_deg % 360.0
    angle_rad = math.radians(normalized_angle_deg)
    quadrature_phase_a_current_a = peak_current_a * math.cos(angle_rad)
    quadrature_phase_b_current_a = peak_current_a * math.sin(angle_rad)
    phase_a_current_a = 0.0 if field_component == "phase_b" else quadrature_phase_a_current_a
    phase_b_current_a = 0.0 if field_component == "phase_a" else quadrature_phase_b_current_a
    fixture_name = {
        "combined": "rotating_field",
        "phase_a": "rotating_field_phase_a",
        "phase_b": "rotating_field_phase_b",
    }[field_component]
    executable = ensure_magneto2d_binary() if runner is subprocess.run else None
    request: dict[str, Any] = {
        "fixture": fixture_name,
        "steel_return": False,
        "steel_shape": "bar",
        "steel_center_x_mm": 0.0,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        # This fixture contains no permanent magnet. Magneto2D uses this existing
        # angle field as the electrical phase angle for the two current pairs.
        "magnet_angle_deg": normalized_angle_deg,
        "steel_angle_deg": 0.0,
        "wire_current_a": peak_current_a,
        "mesh_density": mesh_density,
        "solve": True,
    }
    if imported_mesh is not None:
        request["imported_mesh"] = imported_mesh
    elif runner is subprocess.run:
        request["imported_mesh"] = _build_rotating_field_mesh(mesh_density=mesh_density)

    with tempfile.TemporaryDirectory(prefix="openem_rotating_field_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(request))
        completed = _run_teaching_solver(
            runner,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "teaching",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Rotating-field fixture failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Rotating-field fixture produced no report")
        try:
            payload: dict[str, Any] = fast_json.loads(output_path.read_bytes())
        except json.JSONDecodeError as exc:
            raise Magneto2DExecutionError("Rotating-field fixture returned invalid JSON") from exc

    payload["electrical_angle_deg"] = normalized_angle_deg
    payload["peak_current_a"] = peak_current_a
    payload["phase_a_current_a"] = phase_a_current_a
    payload["phase_b_current_a"] = phase_b_current_a
    payload["field_component"] = field_component
    payload["fixture"] = "rotating_field"
    payload["coil_radius_mm"] = _ROTATING_FIELD_COIL_RADIUS_MM
    payload["coil_offset_mm"] = _ROTATING_FIELD_COIL_OFFSET_MM
    az_nodal = payload.get("az_nodal") or []
    nodes_mm = payload.get("nodes_mm") or []
    triangles = payload.get("triangles") or []
    if az_nodal and nodes_mm and triangles:
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        payload["contour_levels"] = [_contour_payload(contour) for contour in contours]
        payload["az_min"] = min(az_nodal)
        payload["az_max"] = max(az_nodal)
    else:
        payload["contour_levels"] = []
        payload["az_min"] = 0.0
        payload["az_max"] = 0.0
    return payload


def run_rotating_field_sweep(
    *,
    peak_current_a: float = 8.0,
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
) -> dict[str, Any]:
    """Solve one electrical revolution while reusing a single mesh."""

    if not 0.0 < peak_current_a <= 20.0:
        raise ValueError("peak_current_a must be greater than 0 and at most 20 A")
    imported_mesh = _build_rotating_field_mesh(mesh_density=mesh_density)
    components = ("combined", "phase_a", "phase_b")
    jobs = [
        (component, float(angle_deg))
        for component in components
        for angle_deg in _ROTATING_FIELD_ANGLES_DEG
    ]

    def solve_job(job: tuple[str, float]) -> dict[str, Any]:
        component, angle_deg = job
        return run_rotating_field_fixture(
            electrical_angle_deg=angle_deg,
            peak_current_a=peak_current_a,
            field_component=component,  # type: ignore[arg-type]
            mesh_density=mesh_density,
            imported_mesh=imported_mesh,
        )

    with ThreadPoolExecutor(max_workers=6) as executor:
        solved = list(executor.map(solve_job, jobs))
    frame_count = len(_ROTATING_FIELD_ANGLES_DEG)
    frames = solved[:frame_count]
    phase_a_frames = solved[frame_count:2 * frame_count]
    phase_b_frames = solved[2 * frame_count:]
    return {
        "schema_version": "openem.rotating_field_sweep.v2",
        "fixture": "rotating_field",
        "peak_current_a": peak_current_a,
        "frame_count": len(frames),
        "electrical_angles_deg": list(_ROTATING_FIELD_ANGLES_DEG),
        "frames": frames,
        "phase_a_frames": phase_a_frames,
        "phase_b_frames": phase_b_frames,
    }


RotatingFieldMotorComponent = Literal["combined", "stator", "rotor", "phase_a", "phase_b"]


def _area_mean(samples: list[tuple[float, float]]) -> float:
    """Mean of ``(value, area)`` samples. Triangles are smallest where the field is strongest, so each counts by its area."""

    area = sum(weight for _, weight in samples)
    return sum(value * weight for value, weight in samples) / area if area > 0.0 else 0.0


def _masked_area_mean(values: np.ndarray, areas: np.ndarray, mask: np.ndarray) -> float:
    """The same mean over the triangles of ``mask``."""

    area = float(areas[mask].sum())
    return float(np.dot(values[mask], areas[mask])) / area if area > 0.0 else 0.0


def _basis_element_areas(basis_bundle: dict[str, Any]) -> np.ndarray:
    """The triangle areas of a basis mesh, worked out once for all its frames."""

    areas = basis_bundle.get("element_areas_mm2")
    if areas is None:
        a, b, c = np.moveaxis(np.asarray(basis_bundle["mesh"]["nodes_mm"])[np.asarray(basis_bundle["mesh"]["triangles"])], 1, 0)
        areas = 0.5 * np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))
        basis_bundle["element_areas_mm2"] = areas
    return areas


def _classify_rotating_field_motor_regions(
    nodes_mm: list[list[float]],
    triangles: list[list[int]],
) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray]:
    """Classify Lesson 6 four-pole back-iron motor triangles and precompute probe masks."""

    coil_side = _ROTATING_FIELD_MOTOR_COIL_SIDE_MM
    coil_defs: list[tuple[str, float, float]] = []
    for r_mm in _ROTATING_FIELD_MOTOR_COIL_RADII_MM:
        coil_defs.extend((
            ("phase_a_left_top", -r_mm, coil_side),
            ("phase_a_left_bottom", -r_mm, -coil_side),
            ("phase_a_right_top", r_mm, coil_side),
            ("phase_a_right_bottom", r_mm, -coil_side),
            ("phase_b_top_left", -coil_side, r_mm),
            ("phase_b_top_right", coil_side, r_mm),
            ("phase_b_bottom_left", -coil_side, -r_mm),
            ("phase_b_bottom_right", coil_side, -r_mm),
        ))
    r_coil2 = (_ROTATING_FIELD_MOTOR_COIL_RADIUS_MM + 1.0e-4) ** 2
    rotor_r = _ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM
    core_inner = _ROTATING_FIELD_MOTOR_CORE_INNER_MM
    yoke_inner = _ROTATING_FIELD_MOTOR_YOKE_INNER_MM
    yoke_outer = _ROTATING_FIELD_MOTOR_YOKE_OUTER_MM
    core_hw = _ROTATING_FIELD_MOTOR_CORE_HALF_WIDTH_MM

    regions: list[str] = []
    center_weights = np.zeros(len(triangles), dtype=np.float64)
    outside_mask = np.zeros(len(triangles), dtype=bool)
    iron_mask = np.zeros(len(triangles), dtype=bool)
    for idx, (a, b, c) in enumerate(triangles):
        xa, ya = nodes_mm[a]
        xb, yb = nodes_mm[b]
        xc, yc = nodes_mm[c]
        cx = (xa + xb + xc) / 3.0
        cy = (ya + yb + yc) / 3.0
        r = math.hypot(cx, cy)
        area_m2 = 0.5 * abs((xb - xa) * (yc - ya) - (xc - xa) * (yb - ya)) * 1.0e-6
        if r <= 6.0:
            center_weights[idx] = area_m2
        if r >= yoke_outer + 1.0:
            outside_mask[idx] = True

        if r <= rotor_r:
            regions.append("motor_rotor_magnet")
            continue

        hit_coil: str | None = None
        for name, wx, wy in coil_defs:
            dx = cx - wx
            dy = cy - wy
            if dx * dx + dy * dy <= r_coil2:
                hit_coil = name
                break
        if hit_coil is not None:
            regions.append(hit_coil)
        elif yoke_inner <= r <= yoke_outer:
            regions.append("motor_stator_yoke")
            iron_mask[idx] = True
        elif (
            (core_inner <= abs(cx) <= yoke_inner and abs(cy) <= core_hw)
            or (core_inner <= abs(cy) <= yoke_inner and abs(cx) <= core_hw)
        ):
            regions.append("motor_stator_pole")
            iron_mask[idx] = True
        else:
            regions.append("air")

    return regions, center_weights, outside_mask, iron_mask


def _solve_rotating_field_motor_basis_case(
    *,
    mesh: dict[str, Any],
    regions: list[str],
    ia_a: float,
    ib_a: float,
    rotor_br_t: tuple[float, float],
    executable: Any,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve one linear basis state of the four-pole back-iron motor via Magneto2D --mode field."""

    coil_area_m2 = (
        len(_ROTATING_FIELD_MOTOR_COIL_RADII_MM)
        * math.pi
        * (_ROTATING_FIELD_MOTOR_COIL_RADIUS_MM * 1.0e-3) ** 2
    )
    turns = float(_ROTATING_FIELD_MOTOR_COIL_TURNS)
    coil_j = {
        "phase_a_left_top": ia_a * turns / coil_area_m2,
        "phase_a_left_bottom": -ia_a * turns / coil_area_m2,
        "phase_a_right_top": ia_a * turns / coil_area_m2,
        "phase_a_right_bottom": -ia_a * turns / coil_area_m2,
        "phase_b_top_left": ib_a * turns / coil_area_m2,
        "phase_b_top_right": -ib_a * turns / coil_area_m2,
        "phase_b_bottom_left": ib_a * turns / coil_area_m2,
        "phase_b_bottom_right": -ib_a * turns / coil_area_m2,
    }
    br_vec = [rotor_br_t[0], rotor_br_t[1]]
    elements: list[dict[str, Any]] = []
    for reg in regions:
        if reg == "motor_rotor_magnet":
            elements.append({
                "material_id": 1,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": br_vec,
            })
        elif reg in coil_j:
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": coil_j[reg],
                "remanence_t": [0.0, 0.0],
            })
        elif reg in ("motor_stator_pole", "motor_stator_yoke"):
            elements.append({
                "material_id": 2,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })
        else:
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })

    problem = {
        "kind": "magnetostatic_problem",
        "version": "1.0",
        "units": {"length": "mm"},
        "mesh": {"nodes": mesh["nodes_mm"], "triangles": mesh["triangles"]},
        "materials": [
            {"kind": "linear", "mu_r": 1.0},
            {"kind": "linear", "mu_r": _ROTOR_CHASE_MAGNET_MU_R},
            {"kind": "linear", "mu_r": _ROTOR_CHASE_STEEL_MU_R},
        ],
        "elements": elements,
        "boundaries": {"dirichlet_az_zero_nodes": mesh["boundary_nodes"]},
    }
    with tempfile.TemporaryDirectory(prefix="openem_rotating_motor_basis_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "problem.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes(problem))
        completed = _run_teaching_solver(
            subprocess.run,
            [
                str(executable or "magneto2d"),
                str(input_path),
                "--mode",
                "field",
                "-o",
                str(output_path),
            ],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Rotating-field motor solve failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Rotating-field motor solve produced no report")
        report: dict[str, Any] = fast_json.loads(output_path.read_bytes())

    solution = report["solution"]
    az = np.asarray(solution["az_nodal"], dtype=np.float64)
    fields = solution["element_fields"]
    bx = np.fromiter((float(f["bx"]) for f in fields), dtype=np.float64, count=len(fields))
    by = np.fromiter((float(f["by"]) for f in fields), dtype=np.float64, count=len(fields))
    return az, bx, by


def _get_rotating_field_motor_basis(
    *,
    mesh_density: Literal["coarse", "normal", "fine"],
    imported_mesh: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return cached unit-1A linear Magneto2D basis fields (Phase A, Phase B, Rotor X, Rotor Y)."""

    cache_key = mesh_density
    if imported_mesh is None:
        with _ROTATING_MOTOR_BASIS_LOCK:
            cached = _ROTATING_MOTOR_BASIS_CACHE.get(cache_key)
            if cached is not None:
                return cached

    t0 = time.perf_counter()
    mesh = imported_mesh or _build_rotating_field_motor_mesh(mesh_density=mesh_density)
    nodes_mm = mesh["nodes_mm"]
    triangles = mesh["triangles"]
    regions, center_weights, outside_mask, iron_mask = _classify_rotating_field_motor_regions(
        nodes_mm, triangles
    )
    executable = ensure_magneto2d_binary()

    # Exact linear superposition: the circular rotor (isotropic mu_r = 1.05),
    # stator poles + back-iron ring (isotropic linear M350-50A), and coils have
    # an identical stiffness matrix at every angle and amplitude, so 4 unit
    # basis solves (1 A per phase, Br per rotor axis) produce machine-precision
    # FEA solutions for all angles, phase amplitudes, and source components.
    basis_specs = (
        ("phase_a", 1.0, 0.0, (0.0, 0.0)),
        ("phase_b", 0.0, 1.0, (0.0, 0.0)),
        ("rotor_x", 0.0, 0.0, (_ROTOR_CHASE_MAGNET_BR_T, 0.0)),
        ("rotor_y", 0.0, 0.0, (0.0, _ROTOR_CHASE_MAGNET_BR_T)),
    )
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            name: executor.submit(
                _solve_rotating_field_motor_basis_case,
                mesh=mesh,
                regions=regions,
                ia_a=ia_a,
                ib_a=ib_a,
                rotor_br_t=br_t,
                executable=executable,
            )
            for name, ia_a, ib_a, br_t in basis_specs
        }
        solved = {name: fut.result() for name, fut in futures.items()}

    basis_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    bundle = {
        "mesh": mesh,
        "regions": regions,
        "center_weights": center_weights,
        "center_weight_sum": float(center_weights.sum()),
        "outside_mask": outside_mask,
        "iron_mask": iron_mask,
        "basis": solved,
        "basis_ms": basis_ms,
    }
    if imported_mesh is None:
        with _ROTATING_MOTOR_BASIS_LOCK:
            if len(_ROTATING_MOTOR_BASIS_CACHE) >= 6:
                _ROTATING_MOTOR_BASIS_CACHE.pop(next(iter(_ROTATING_MOTOR_BASIS_CACHE)))
            _ROTATING_MOTOR_BASIS_CACHE[cache_key] = bundle
    return bundle


def _compose_rotating_field_motor_frame(
    *,
    basis_bundle: dict[str, Any],
    electrical_angle_deg: float,
    rotor_angle_deg: float,
    peak_current_a: float,
    phase_a_peak_a: float | None = None,
    phase_b_peak_a: float | None = None,
    field_component: RotatingFieldMotorComponent,
    mesh_density: Literal["coarse", "normal", "fine"],
    solve: bool,
) -> dict[str, Any]:
    """Compose one exact FEA frame for the four-pole circular-back-iron motor."""

    mesh = basis_bundle["mesh"]
    nodes_mm = mesh["nodes_mm"]
    triangles = mesh["triangles"]
    regions = basis_bundle["regions"]

    normalized_angle_deg = electrical_angle_deg % 360.0
    normalized_rotor_angle_deg = rotor_angle_deg % 360.0
    angle_rad = math.radians(normalized_angle_deg)
    rotor_rad = math.radians(normalized_rotor_angle_deg)
    cos_e = math.cos(angle_rad)
    sin_e = math.sin(angle_rad)
    cos_r = math.cos(rotor_rad)
    sin_r = math.sin(rotor_rad)

    ia_peak = float(peak_current_a if phase_a_peak_a is None else phase_a_peak_a)
    ib_peak = float(peak_current_a if phase_b_peak_a is None else phase_b_peak_a)
    phase_a_current_a = ia_peak * cos_e
    phase_b_current_a = ib_peak * sin_e

    w_a = phase_a_current_a if field_component in ("combined", "stator", "phase_a") else 0.0
    w_b = phase_b_current_a if field_component in ("combined", "stator", "phase_b") else 0.0
    w_r = 1.0 if field_component in ("combined", "rotor") else 0.0

    if math.isclose(ia_peak, ib_peak, abs_tol=1e-9) and ia_peak > 0.0:
        field_target_angle_deg = normalized_angle_deg
    elif math.hypot(phase_a_current_a, phase_b_current_a) > 1e-9:
        field_target_angle_deg = (
            math.degrees(math.atan2(phase_b_current_a, phase_a_current_a)) + 360.0
        ) % 360.0
    else:
        field_target_angle_deg = normalized_angle_deg

    if solve:
        az_a, bx_a, by_a = basis_bundle["basis"]["phase_a"]
        az_b, bx_b, by_b = basis_bundle["basis"]["phase_b"]
        az_rx, bx_rx, by_rx = basis_bundle["basis"]["rotor_x"]
        az_ry, bx_ry, by_ry = basis_bundle["basis"]["rotor_y"]

        az_arr = w_a * az_a + w_b * az_b + w_r * (cos_r * az_rx + sin_r * az_ry)
        bx_arr = w_a * bx_a + w_b * bx_b + w_r * (cos_r * bx_rx + sin_r * bx_ry)
        by_arr = w_a * by_a + w_b * by_b + w_r * (cos_r * by_rx + sin_r * by_ry)
        bmag_arr = np.hypot(bx_arr, by_arr)

        cw = basis_bundle["center_weights"]
        cw_sum = basis_bundle["center_weight_sum"]
        center_bx = float(np.dot(bx_arr, cw) / cw_sum) if cw_sum > 0.0 else 0.0
        center_by = float(np.dot(by_arr, cw) / cw_sum) if cw_sum > 0.0 else 0.0
        center_b = math.hypot(center_bx, center_by)
        center_angle_deg = (math.degrees(math.atan2(center_by, center_bx)) + 360.0) % 360.0

        az_nodal = az_arr.tolist()
        element_bx_t = bx_arr.tolist()
        element_by_t = by_arr.tolist()
        element_b_mag_t = bmag_arr.tolist()

        outside_mask = basis_bundle["outside_mask"]
        iron_mask = basis_bundle["iron_mask"]
        working_mask = cw > 0.0
        areas = _basis_element_areas(basis_bundle)
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        contour_levels = [_contour_payload(c) for c in contours]
        az_min = float(az_arr.min()) if az_arr.size else 0.0
        az_max = float(az_arr.max()) if az_arr.size else 0.0
        metrics: dict[str, Any] = {
            "working_gap_mean_b_t": _masked_area_mean(bmag_arr, areas, working_mask),
            "outside_field_mean_b_t": _masked_area_mean(bmag_arr, areas, outside_mask),
            "return_path_mean_b_t": _masked_area_mean(bmag_arr, areas, iron_mask),
            "peak_b_t": float(bmag_arr.max()) if bmag_arr.size else 0.0,
            "probe_tangential_b_t": None,
            "iron_mean_b_t": _masked_area_mean(bmag_arr, areas, iron_mask),
            "center_bx_t": center_bx,
            "center_by_t": center_by,
            "center_b_t": center_b,
            "center_field_angle_deg": center_angle_deg,
        }
    else:
        az_nodal = []
        element_bx_t = []
        element_by_t = []
        element_b_mag_t = []
        contour_levels = []
        az_min = 0.0
        az_max = 0.0
        metrics = {}

    return {
        "schema_version": "openem.teaching_field.v1",
        "fixture": "rotating_field_motor",
        "field_component": field_component,
        "electrical_angle_deg": normalized_angle_deg,
        "field_target_angle_deg": field_target_angle_deg,
        "rotor_angle_deg": normalized_rotor_angle_deg,
        "torque_angle_deg": (
            field_target_angle_deg - normalized_rotor_angle_deg + 180.0
        ) % 360.0 - 180.0,
        "peak_current_a": max(ia_peak, ib_peak),
        "phase_a_peak_a": ia_peak,
        "phase_b_peak_a": ib_peak,
        "phase_a_current_a": phase_a_current_a,
        "phase_b_current_a": phase_b_current_a,
        "rotor_radius_mm": _ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM,
        "core_inner_mm": _ROTATING_FIELD_MOTOR_CORE_INNER_MM,
        "core_outer_mm": _ROTATING_FIELD_MOTOR_CORE_OUTER_MM,
        "yoke_inner_mm": _ROTATING_FIELD_MOTOR_YOKE_INNER_MM,
        "yoke_outer_mm": _ROTATING_FIELD_MOTOR_YOKE_OUTER_MM,
        "core_half_width_mm": _ROTATING_FIELD_MOTOR_CORE_HALF_WIDTH_MM,
        "coil_radius_mm": _ROTATING_FIELD_MOTOR_COIL_RADIUS_MM,
        "coil_radii_mm": list(_ROTATING_FIELD_MOTOR_COIL_RADII_MM),
        "coil_center_mm": _ROTATING_FIELD_MOTOR_COIL_CENTER_MM,
        "coil_side_mm": _ROTATING_FIELD_MOTOR_COIL_SIDE_MM,
        "coil_turns": _ROTATING_FIELD_MOTOR_COIL_TURNS,
        "steel_return": True,
        "steel_shape": "ring",
        "steel_center_x_mm": 0.0,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": normalized_rotor_angle_deg,
        "steel_angle_deg": normalized_angle_deg,
        "wire_current_a": peak_current_a,
        "solved": solve,
        "config_summary": {
            "topology": "Four-pole M350-50A two-phase stator with circular back-iron and PM rotor",
            "slots": 4,
            "poles": 2,
            "stator_od_mm": 2.0 * _ROTATING_FIELD_MOTOR_YOKE_OUTER_MM,
            "rotor_od_mm": 2.0 * _ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM,
            "magnet_thickness_mm": 2.0 * _ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM,
            "stack_length_mm": _TEACHING_DEPTH_MM,
        },
        "mesh_info": {
            "num_nodes": len(nodes_mm),
            "num_triangles": len(triangles),
            "pole_pitch_deg": 360.0,
            "n_pole_pitches": 1,
            "total_span_deg": 360.0,
            "mesh_source_detail": mesh.get("source_detail", ""),
            "mesh_source": "magnetomesh",
            "corner_refinement": True,
            "mesh_density": mesh_density,
        },
        "n_pole_pitches": 1,
        "total_span_deg": 360.0,
        "generation_time_ms": int(round(basis_bundle.get("basis_ms", 0.0))),
        "bh_curve": None,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "az_nodal": az_nodal,
        "az_min": az_min,
        "az_max": az_max,
        "element_bx_t": element_bx_t,
        "element_by_t": element_by_t,
        "element_b_mag_t": element_b_mag_t,
        "contour_levels": contour_levels,
        "metrics": metrics,
    }


def run_rotating_field_motor_fixture(
    *,
    electrical_angle_deg: float = 0.0,
    rotor_angle_deg: float = -_ROTATING_FIELD_MOTOR_LAG_DEG,
    peak_current_a: float = 8.0,
    field_component: RotatingFieldMotorComponent = "combined",
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    imported_mesh: dict[str, Any] | None = None,
    solve: bool = True,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Build or solve one four-pole, two-phase back-iron stator frame with its PM rotor."""

    if not 0.0 <= peak_current_a <= 20.0:
        raise ValueError("peak_current_a must be between 0 and 20 A")
    if field_component not in {"combined", "stator", "rotor", "phase_a", "phase_b"}:
        raise ValueError("field_component must be combined, stator, rotor, phase_a, or phase_b")
    if not math.isfinite(electrical_angle_deg) or not math.isfinite(rotor_angle_deg):
        raise ValueError("electrical_angle_deg and rotor_angle_deg must be finite")

    if runner is subprocess.run:
        if not solve:
            mesh = imported_mesh or _build_rotating_field_motor_mesh(mesh_density=mesh_density)
            regions, center_weights, outside_mask, iron_mask = _classify_rotating_field_motor_regions(
                mesh["nodes_mm"], mesh["triangles"]
            )
            geometry_bundle = {
                "mesh": mesh,
                "regions": regions,
                "center_weights": center_weights,
                "center_weight_sum": float(center_weights.sum()),
                "outside_mask": outside_mask,
                "iron_mask": iron_mask,
                "basis": {},
                "basis_ms": 0.0,
            }
            return _compose_rotating_field_motor_frame(
                basis_bundle=geometry_bundle,
                electrical_angle_deg=electrical_angle_deg,
                rotor_angle_deg=rotor_angle_deg,
                peak_current_a=peak_current_a,
                field_component=field_component,
                mesh_density=mesh_density,
                solve=False,
            )
        basis_bundle = _get_rotating_field_motor_basis(
            mesh_density=mesh_density,
            imported_mesh=imported_mesh,
        )
        return _compose_rotating_field_motor_frame(
            basis_bundle=basis_bundle,
            electrical_angle_deg=electrical_angle_deg,
            rotor_angle_deg=rotor_angle_deg,
            peak_current_a=peak_current_a,
            field_component=field_component,
            mesh_density=mesh_density,
            solve=True,
        )

    # Stand-in runner path used by unit tests (no solver/mesher invocation).
    normalized_angle_deg = electrical_angle_deg % 360.0
    normalized_rotor_angle_deg = rotor_angle_deg % 360.0
    angle_rad = math.radians(normalized_angle_deg)
    phase_a_current_a = peak_current_a * math.cos(angle_rad)
    phase_b_current_a = peak_current_a * math.sin(angle_rad)
    with tempfile.TemporaryDirectory(prefix="openem_rotating_field_motor_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes({"fixture": "rotating_field_motor"}))
        completed = _run_teaching_solver(
            runner,
            ["magneto2d", str(input_path), "--mode", "teaching", "-o", str(output_path)],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Rotating-field motor fixture failed: {detail}")
        payload: dict[str, Any] = fast_json.loads(output_path.read_bytes()) if output_path.exists() else {}

    payload["fixture"] = "rotating_field_motor"
    payload["field_component"] = field_component
    payload["electrical_angle_deg"] = normalized_angle_deg
    payload["field_target_angle_deg"] = normalized_angle_deg
    payload["rotor_angle_deg"] = normalized_rotor_angle_deg
    payload["torque_angle_deg"] = (
        normalized_angle_deg - normalized_rotor_angle_deg + 180.0
    ) % 360.0 - 180.0
    payload["peak_current_a"] = peak_current_a
    payload["phase_a_current_a"] = phase_a_current_a
    payload["phase_b_current_a"] = phase_b_current_a
    payload["rotor_radius_mm"] = _ROTATING_FIELD_MOTOR_ROTOR_RADIUS_MM
    payload["core_inner_mm"] = _ROTATING_FIELD_MOTOR_CORE_INNER_MM
    payload["core_outer_mm"] = _ROTATING_FIELD_MOTOR_CORE_OUTER_MM
    payload["yoke_inner_mm"] = _ROTATING_FIELD_MOTOR_YOKE_INNER_MM
    payload["yoke_outer_mm"] = _ROTATING_FIELD_MOTOR_YOKE_OUTER_MM
    payload["core_half_width_mm"] = _ROTATING_FIELD_MOTOR_CORE_HALF_WIDTH_MM
    payload["coil_radius_mm"] = _ROTATING_FIELD_MOTOR_COIL_RADIUS_MM
    payload["coil_radii_mm"] = list(_ROTATING_FIELD_MOTOR_COIL_RADII_MM)
    payload["coil_center_mm"] = _ROTATING_FIELD_MOTOR_COIL_CENTER_MM
    payload["coil_side_mm"] = _ROTATING_FIELD_MOTOR_COIL_SIDE_MM
    payload["coil_turns"] = _ROTATING_FIELD_MOTOR_COIL_TURNS
    payload.setdefault("contour_levels", [])
    payload.setdefault("az_min", 0.0)
    payload.setdefault("az_max", 0.0)
    return payload


PhaseSequence = Literal["forward", "reverse"]


def _sequence_solver_angles(angle_deg: float, phase_sequence: str) -> tuple[float, float]:
    """Return the solver's electrical angle and the rotor angle for one frame.

    The solver's currents are fixed functions of its electrical angle
    (two-phase: cos θ, sin θ; three-phase: cos θ, cos(θ - 120°), cos(θ + 120°)).
    Solving at -θ gives exactly the reversed sequence at θ: Phase B becomes
    -sin θ, or Phases B and C trade places. The field target is then at -θ and
    moves clockwise as θ grows, so the rotor that trails it sits 15° further
    counterclockwise.
    """

    if phase_sequence == "reverse":
        return -angle_deg, -angle_deg + _ROTATING_FIELD_MOTOR_LAG_DEG
    return angle_deg, angle_deg - _ROTATING_FIELD_MOTOR_LAG_DEG


def _label_sequence_frame(
    frame: dict[str, Any], angle_deg: float, phase_sequence: str
) -> dict[str, Any]:
    """Report a frame at the electrical angle the student asked for."""

    frame["phase_sequence"] = phase_sequence
    if phase_sequence == "reverse":
        frame["electrical_angle_deg"] = angle_deg % 360.0
        # Keep "how far the rotor trails the target" positive in both sequences.
        frame["torque_angle_deg"] = -float(frame["torque_angle_deg"])
    return frame


def run_rotating_field_motor_sweep(
    *,
    peak_current_a: float = 8.0,
    phase_a_peak_a: float | None = None,
    phase_b_peak_a: float | None = None,
    field_component: RotatingFieldMotorComponent = "combined",
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    phase_sequence: PhaseSequence = "forward",
) -> dict[str, Any]:
    """Solve one source view while the PM rotor follows the field by 15 degrees.

    ``phase_sequence="reverse"`` makes Phase B lead Phase A (B = -Ipk sin θ),
    so the field target turns clockwise and the rotor trails it clockwise.
    """

    if not 0.0 < peak_current_a <= 20.0:
        raise ValueError("peak_current_a must be greater than 0 and at most 20 A")
    ia_peak = float(peak_current_a if phase_a_peak_a is None else phase_a_peak_a)
    ib_peak = float(peak_current_a if phase_b_peak_a is None else phase_b_peak_a)
    if not (0.0 <= ia_peak <= 20.0 and 0.0 <= ib_peak <= 20.0):
        raise ValueError("phase_a_peak_a and phase_b_peak_a must be between 0 and 20 A")
    if field_component not in {"combined", "stator", "rotor", "phase_a", "phase_b"}:
        raise ValueError("field_component must be combined, stator, rotor, phase_a, or phase_b")
    if phase_sequence not in {"forward", "reverse"}:
        raise ValueError("phase_sequence must be forward or reverse")
    basis_bundle = _get_rotating_field_motor_basis(
        mesh_density=mesh_density,
    )
    jobs = [float(angle_deg) for angle_deg in _ROTATING_FIELD_MOTOR_ANGLES_DEG]
    equal_peaks = math.isclose(ia_peak, ib_peak, abs_tol=1e-9) and ia_peak > 0.0

    def solve_job(angle_deg: float) -> dict[str, Any]:
        solver_angle_deg, rotor_angle_deg = _sequence_solver_angles(angle_deg, phase_sequence)
        if not equal_peaks:
            if ia_peak > 0.0 and ib_peak > 0.0:
                rad = math.radians(solver_angle_deg)
                target_deg = (
                    math.degrees(math.atan2(ib_peak * math.sin(rad), ia_peak * math.cos(rad)))
                    + 360.0
                ) % 360.0
                rotor_angle_deg = (
                    target_deg + _ROTATING_FIELD_MOTOR_LAG_DEG
                    if phase_sequence == "reverse"
                    else target_deg - _ROTATING_FIELD_MOTOR_LAG_DEG
                )
            else:
                rotor_angle_deg = 90.0 if (ib_peak > 0.0 and ia_peak == 0.0) else 0.0
        frame = _compose_rotating_field_motor_frame(
            basis_bundle=basis_bundle,
            electrical_angle_deg=solver_angle_deg,
            rotor_angle_deg=rotor_angle_deg,
            peak_current_a=max(ia_peak, ib_peak),
            phase_a_peak_a=ia_peak,
            phase_b_peak_a=ib_peak,
            field_component=field_component,
            mesh_density=mesh_density,
            solve=True,
        )
        return _label_sequence_frame(frame, angle_deg, phase_sequence)

    with ThreadPoolExecutor(max_workers=6) as executor:
        frames = list(executor.map(solve_job, jobs))
    return {
        "schema_version": "openem.rotating_field_motor_sweep.v2",
        "fixture": "rotating_field_motor",
        "field_component": field_component,
        "phase_sequence": phase_sequence,
        "peak_current_a": max(ia_peak, ib_peak),
        "phase_a_peak_a": ia_peak,
        "phase_b_peak_a": ib_peak,
        "frame_count": len(frames),
        "electrical_angles_deg": list(_ROTATING_FIELD_MOTOR_ANGLES_DEG),
        "rotor_motion_default": ia_peak > 0.0 and ib_peak > 0.0,
        "rotor_lag_deg": _ROTATING_FIELD_MOTOR_LAG_DEG,
        "frames": frames,
    }


ThreePhaseFieldComponent = Literal[
    "combined",
    "stator",
    "rotor",
    "phase_a",
    "phase_b",
    "phase_c",
    "open_c",
]


def _classify_three_phase_motor_regions(
    nodes_mm: list[list[float]],
    triangles: list[list[int]],
) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray]:
    """Classify Lesson 7 six-tooth back-iron motor triangles and precompute probe masks."""

    coil_side = _THREE_PHASE_MOTOR_COIL_SIDE_MM
    phase_axes = (
        ("phase_a", 0.0),
        ("phase_b", 120.0),
        ("phase_c", 240.0),
    )
    axis_vectors = [
        (name, math.cos(math.radians(deg)), math.sin(math.radians(deg)))
        for name, deg in phase_axes
    ]
    coil_defs: list[tuple[str, float, float]] = []
    for name, ux, uy in axis_vectors:
        nx, ny = -uy, ux
        for pole_sign in (-1.0, 1.0):
            for r_mm in _THREE_PHASE_MOTOR_COIL_RADII_MM:
                coil_defs.append((
                    f"{name}_pos",
                    pole_sign * r_mm * ux + coil_side * nx,
                    pole_sign * r_mm * uy + coil_side * ny,
                ))
                coil_defs.append((
                    f"{name}_neg",
                    pole_sign * r_mm * ux - coil_side * nx,
                    pole_sign * r_mm * uy - coil_side * ny,
                ))

    r_coil2 = (_THREE_PHASE_MOTOR_COIL_RADIUS_MM + 1.0e-4) ** 2
    rotor_r = _THREE_PHASE_MOTOR_ROTOR_RADIUS_MM
    core_inner = _THREE_PHASE_MOTOR_CORE_INNER_MM
    yoke_inner = _THREE_PHASE_MOTOR_YOKE_INNER_MM
    yoke_outer = _THREE_PHASE_MOTOR_YOKE_OUTER_MM
    core_hw = _THREE_PHASE_MOTOR_CORE_HALF_WIDTH_MM

    regions: list[str] = []
    center_weights = np.zeros(len(triangles), dtype=np.float64)
    outside_mask = np.zeros(len(triangles), dtype=bool)
    iron_mask = np.zeros(len(triangles), dtype=bool)
    for idx, (a, b, c) in enumerate(triangles):
        xa, ya = nodes_mm[a]
        xb, yb = nodes_mm[b]
        xc, yc = nodes_mm[c]
        cx = (xa + xb + xc) / 3.0
        cy = (ya + yb + yc) / 3.0
        r = math.hypot(cx, cy)
        area_m2 = 0.5 * abs((xb - xa) * (yc - ya) - (xc - xa) * (yb - ya)) * 1.0e-6
        if r <= 6.0:
            center_weights[idx] = area_m2
        if r >= yoke_outer + 1.0:
            outside_mask[idx] = True

        if r <= rotor_r:
            regions.append("three_phase_rotor_magnet")
            continue

        hit_coil: str | None = None
        for name, wx, wy in coil_defs:
            dx = cx - wx
            dy = cy - wy
            if dx * dx + dy * dy <= r_coil2:
                hit_coil = name
                break
        if hit_coil is not None:
            regions.append(hit_coil)
        elif yoke_inner <= r <= yoke_outer:
            regions.append("three_phase_stator_yoke")
            iron_mask[idx] = True
        else:
            in_tooth = False
            for _name, ux, uy in axis_vectors:
                proj_u = abs(cx * ux + cy * uy)
                proj_n = abs(-cx * uy + cy * ux)
                if core_inner <= proj_u <= yoke_inner and proj_n <= core_hw:
                    in_tooth = True
                    break
            if in_tooth:
                regions.append("three_phase_stator_pole")
                iron_mask[idx] = True
            else:
                regions.append("air")

    return regions, center_weights, outside_mask, iron_mask


def _solve_three_phase_motor_basis_case(
    *,
    mesh: dict[str, Any],
    regions: list[str],
    ia_a: float,
    ib_a: float,
    ic_a: float,
    rotor_br_t: tuple[float, float],
    executable: Any,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Solve one linear basis state of the six-tooth circular-back-iron motor via Magneto2D --mode field."""

    coil_area_m2 = (
        len(_THREE_PHASE_MOTOR_COIL_RADII_MM)
        * math.pi
        * (_THREE_PHASE_MOTOR_COIL_RADIUS_MM * 1.0e-3) ** 2
    )
    turns = float(_THREE_PHASE_MOTOR_COIL_TURNS)
    coil_j = {
        "phase_a_pos": ia_a * turns / coil_area_m2,
        "phase_a_neg": -ia_a * turns / coil_area_m2,
        "phase_b_pos": ib_a * turns / coil_area_m2,
        "phase_b_neg": -ib_a * turns / coil_area_m2,
        "phase_c_pos": ic_a * turns / coil_area_m2,
        "phase_c_neg": -ic_a * turns / coil_area_m2,
    }
    br_vec = [rotor_br_t[0], rotor_br_t[1]]
    elements: list[dict[str, Any]] = []
    for reg in regions:
        if reg == "three_phase_rotor_magnet":
            elements.append({
                "material_id": 1,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": br_vec,
            })
        elif reg in coil_j:
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": coil_j[reg],
                "remanence_t": [0.0, 0.0],
            })
        elif reg in ("three_phase_stator_pole", "three_phase_stator_yoke"):
            elements.append({
                "material_id": 2,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })
        else:
            elements.append({
                "material_id": 0,
                "current_density_z_a_per_m2": 0.0,
                "remanence_t": [0.0, 0.0],
            })

    problem = {
        "kind": "magnetostatic_problem",
        "version": "1.0",
        "units": {"length": "mm"},
        "mesh": {"nodes": mesh["nodes_mm"], "triangles": mesh["triangles"]},
        "materials": [
            {"kind": "linear", "mu_r": 1.0},
            {"kind": "linear", "mu_r": _ROTOR_CHASE_MAGNET_MU_R},
            {"kind": "linear", "mu_r": _ROTOR_CHASE_STEEL_MU_R},
        ],
        "elements": elements,
        "boundaries": {"dirichlet_az_zero_nodes": mesh["boundary_nodes"]},
    }
    with tempfile.TemporaryDirectory(prefix="openem_three_phase_motor_basis_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        mesh_path = tmp_path / "problem.json"
        output_path = tmp_path / "report.json"
        mesh_path.write_bytes(fast_json.dumps_bytes(problem))
        completed = _run_teaching_solver(
            subprocess.run,
            [str(executable), str(mesh_path), "--mode", "field", "-o", str(output_path)],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Three-phase motor solve failed: {detail}")
        if not output_path.exists():
            raise Magneto2DExecutionError("Three-phase motor solve produced no report")
        report: dict[str, Any] = fast_json.loads(output_path.read_bytes())

    solution = report["solution"]
    az = np.asarray(solution["az_nodal"], dtype=np.float64)
    fields = solution["element_fields"]
    bx = np.fromiter((float(f["bx"]) for f in fields), dtype=np.float64, count=len(fields))
    by = np.fromiter((float(f["by"]) for f in fields), dtype=np.float64, count=len(fields))
    return az, bx, by


def _get_three_phase_motor_basis(
    *,
    mesh_density: Literal["coarse", "normal", "fine"],
    imported_mesh: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return cached unit-1A linear Magneto2D basis fields (Phase A, B, C, Rotor X, Rotor Y)."""

    cache_key = mesh_density
    if imported_mesh is None:
        with _THREE_PHASE_MOTOR_BASIS_LOCK:
            cached = _THREE_PHASE_MOTOR_BASIS_CACHE.get(cache_key)
            if cached is not None:
                return cached

    t0 = time.perf_counter()
    mesh = imported_mesh or _build_three_phase_motor_mesh(mesh_density=mesh_density)
    nodes_mm = mesh["nodes_mm"]
    triangles = mesh["triangles"]
    regions, center_weights, outside_mask, iron_mask = _classify_three_phase_motor_regions(
        nodes_mm, triangles
    )
    executable = ensure_magneto2d_binary()

    # Exact linear superposition over 5 unit states: 1 A per phase (A, B, C)
    # plus N42 remanence along +X and +Y for any circular PM rotor orientation.
    basis_specs = (
        ("phase_a", 1.0, 0.0, 0.0, (0.0, 0.0)),
        ("phase_b", 0.0, 1.0, 0.0, (0.0, 0.0)),
        ("phase_c", 0.0, 0.0, 1.0, (0.0, 0.0)),
        ("rotor_x", 0.0, 0.0, 0.0, (_ROTOR_CHASE_MAGNET_BR_T, 0.0)),
        ("rotor_y", 0.0, 0.0, 0.0, (0.0, _ROTOR_CHASE_MAGNET_BR_T)),
    )
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            name: executor.submit(
                _solve_three_phase_motor_basis_case,
                mesh=mesh,
                regions=regions,
                ia_a=ia_a,
                ib_a=ib_a,
                ic_a=ic_a,
                rotor_br_t=br_t,
                executable=executable,
            )
            for name, ia_a, ib_a, ic_a, br_t in basis_specs
        }
        solved = {name: fut.result() for name, fut in futures.items()}

    basis_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    bundle = {
        "mesh": mesh,
        "regions": regions,
        "center_weights": center_weights,
        "center_weight_sum": float(center_weights.sum()),
        "outside_mask": outside_mask,
        "iron_mask": iron_mask,
        "basis": solved,
        "basis_ms": basis_ms,
    }
    if imported_mesh is None:
        with _THREE_PHASE_MOTOR_BASIS_LOCK:
            if len(_THREE_PHASE_MOTOR_BASIS_CACHE) >= 6:
                _THREE_PHASE_MOTOR_BASIS_CACHE.pop(next(iter(_THREE_PHASE_MOTOR_BASIS_CACHE)))
            _THREE_PHASE_MOTOR_BASIS_CACHE[cache_key] = bundle
    return bundle


def _compose_three_phase_motor_frame(
    *,
    basis_bundle: dict[str, Any],
    electrical_angle_deg: float,
    rotor_angle_deg: float,
    peak_current_a: float,
    field_component: ThreePhaseFieldComponent,
    mesh_density: Literal["coarse", "normal", "fine"],
    solve: bool,
) -> dict[str, Any]:
    """Compose one exact FEA frame for the six-tooth circular-back-iron three-phase motor."""

    mesh = basis_bundle["mesh"]
    nodes_mm = mesh["nodes_mm"]
    triangles = mesh["triangles"]
    regions = basis_bundle["regions"]

    normalized_angle_deg = electrical_angle_deg % 360.0
    normalized_rotor_angle_deg = rotor_angle_deg % 360.0
    angle_rad = math.radians(normalized_angle_deg)
    rotor_rad = math.radians(normalized_rotor_angle_deg)
    cos_r = math.cos(rotor_rad)
    sin_r = math.sin(rotor_rad)

    phase_a_current_a = peak_current_a * math.cos(angle_rad)
    phase_b_current_a = peak_current_a * math.cos(angle_rad - 2.0 * math.pi / 3.0)
    phase_c_current_a = peak_current_a * math.cos(angle_rad + 2.0 * math.pi / 3.0)
    if field_component == "open_c":
        phase_b_current_a = -phase_a_current_a
        phase_c_current_a = 0.0

    w_a = phase_a_current_a if field_component in ("combined", "stator", "phase_a", "open_c") else 0.0
    w_b = phase_b_current_a if field_component in ("combined", "stator", "phase_b", "open_c") else 0.0
    w_c = phase_c_current_a if field_component in ("combined", "stator", "phase_c") else 0.0
    w_r = 1.0 if field_component in ("combined", "rotor", "open_c") else 0.0

    stator_vector_x = w_a + w_b * math.cos(2.0 * math.pi / 3.0) + w_c * math.cos(4.0 * math.pi / 3.0)
    stator_vector_y = w_b * math.sin(2.0 * math.pi / 3.0) + w_c * math.sin(4.0 * math.pi / 3.0)
    stator_vector_magnitude = math.hypot(stator_vector_x, stator_vector_y)
    if field_component == "rotor":
        field_target_angle_deg = normalized_rotor_angle_deg
    elif stator_vector_magnitude > 1.0e-9:
        field_target_angle_deg = math.degrees(
            math.atan2(stator_vector_y, stator_vector_x)
        ) % 360.0
    else:
        field_target_angle_deg = normalized_angle_deg

    if solve:
        az_a, bx_a, by_a = basis_bundle["basis"]["phase_a"]
        az_b, bx_b, by_b = basis_bundle["basis"]["phase_b"]
        az_c, bx_c, by_c = basis_bundle["basis"]["phase_c"]
        az_rx, bx_rx, by_rx = basis_bundle["basis"]["rotor_x"]
        az_ry, bx_ry, by_ry = basis_bundle["basis"]["rotor_y"]

        az_arr = w_a * az_a + w_b * az_b + w_c * az_c + w_r * (cos_r * az_rx + sin_r * az_ry)
        bx_arr = w_a * bx_a + w_b * bx_b + w_c * bx_c + w_r * (cos_r * bx_rx + sin_r * bx_ry)
        by_arr = w_a * by_a + w_b * by_b + w_c * by_c + w_r * (cos_r * by_rx + sin_r * by_ry)
        bmag_arr = np.hypot(bx_arr, by_arr)

        cw = basis_bundle["center_weights"]
        cw_sum = basis_bundle["center_weight_sum"]
        center_bx = float(np.dot(bx_arr, cw) / cw_sum) if cw_sum > 0.0 else 0.0
        center_by = float(np.dot(by_arr, cw) / cw_sum) if cw_sum > 0.0 else 0.0
        center_b = math.hypot(center_bx, center_by)
        center_angle_deg = (math.degrees(math.atan2(center_by, center_bx)) + 360.0) % 360.0

        az_nodal = az_arr.tolist()
        element_bx_t = bx_arr.tolist()
        element_by_t = by_arr.tolist()
        element_b_mag_t = bmag_arr.tolist()

        outside_mask = basis_bundle["outside_mask"]
        iron_mask = basis_bundle["iron_mask"]
        working_mask = cw > 0.0
        areas = _basis_element_areas(basis_bundle)
        levels = generate_contour_levels(az_nodal, nodes_mm=nodes_mm, triangles=triangles)
        contours = generate_contour_segments(nodes_mm, triangles, az_nodal, levels)
        contour_levels = [_contour_payload(contour) for contour in contours]
        az_min = float(az_arr.min()) if az_arr.size else 0.0
        az_max = float(az_arr.max()) if az_arr.size else 0.0
        metrics: dict[str, Any] = {
            "working_gap_mean_b_t": _masked_area_mean(bmag_arr, areas, working_mask),
            "outside_field_mean_b_t": _masked_area_mean(bmag_arr, areas, outside_mask),
            "return_path_mean_b_t": _masked_area_mean(bmag_arr, areas, iron_mask),
            "peak_b_t": float(bmag_arr.max()) if bmag_arr.size else 0.0,
            "probe_tangential_b_t": None,
            "iron_mean_b_t": _masked_area_mean(bmag_arr, areas, iron_mask),
            "center_bx_t": center_bx,
            "center_by_t": center_by,
            "center_b_t": center_b,
            "center_field_angle_deg": center_angle_deg,
        }
    else:
        az_nodal = []
        element_bx_t = []
        element_by_t = []
        element_b_mag_t = []
        contour_levels = []
        az_min = 0.0
        az_max = 0.0
        metrics = {}

    return {
        "schema_version": "openem.teaching_field.v1",
        "fixture": "three_phase_motor",
        "field_component": field_component,
        "electrical_angle_deg": normalized_angle_deg,
        "field_target_angle_deg": field_target_angle_deg,
        "rotor_angle_deg": normalized_rotor_angle_deg,
        "torque_angle_deg": (
            field_target_angle_deg - normalized_rotor_angle_deg + 180.0
        ) % 360.0 - 180.0,
        "peak_current_a": peak_current_a,
        "phase_a_current_a": phase_a_current_a,
        "phase_b_current_a": phase_b_current_a,
        "phase_c_current_a": phase_c_current_a,
        "phase_current_sum_a": phase_a_current_a + phase_b_current_a + phase_c_current_a,
        "phase_c_open": field_component == "open_c",
        "rotor_radius_mm": _THREE_PHASE_MOTOR_ROTOR_RADIUS_MM,
        "core_inner_mm": _THREE_PHASE_MOTOR_CORE_INNER_MM,
        "core_outer_mm": _THREE_PHASE_MOTOR_CORE_OUTER_MM,
        "yoke_inner_mm": _THREE_PHASE_MOTOR_YOKE_INNER_MM,
        "yoke_outer_mm": _THREE_PHASE_MOTOR_YOKE_OUTER_MM,
        "core_half_width_mm": _THREE_PHASE_MOTOR_CORE_HALF_WIDTH_MM,
        "coil_radius_mm": _THREE_PHASE_MOTOR_COIL_RADIUS_MM,
        "coil_radii_mm": list(_THREE_PHASE_MOTOR_COIL_RADII_MM),
        "coil_center_mm": _THREE_PHASE_MOTOR_COIL_CENTER_MM,
        "coil_side_mm": _THREE_PHASE_MOTOR_COIL_SIDE_MM,
        "coil_turns": _THREE_PHASE_MOTOR_COIL_TURNS,
        "steel_return": True,
        "steel_shape": "ring",
        "steel_center_x_mm": 0.0,
        "steel_center_y_mm": 0.0,
        "magnet_center_x_mm": 0.0,
        "magnet_center_y_mm": 0.0,
        "magnet_angle_deg": normalized_rotor_angle_deg,
        "steel_angle_deg": normalized_angle_deg,
        "wire_current_a": peak_current_a,
        "solved": solve,
        "config_summary": {
            "topology": "Six-tooth M350-50A three-phase stator with circular back-iron and PM rotor",
            "slots": 6,
            "poles": 2,
            "stator_od_mm": 2.0 * _THREE_PHASE_MOTOR_YOKE_OUTER_MM,
            "rotor_od_mm": 2.0 * _THREE_PHASE_MOTOR_ROTOR_RADIUS_MM,
            "magnet_thickness_mm": 2.0 * _THREE_PHASE_MOTOR_ROTOR_RADIUS_MM,
            "stack_length_mm": _TEACHING_DEPTH_MM,
        },
        "mesh_info": {
            "num_nodes": len(nodes_mm),
            "num_triangles": len(triangles),
            "pole_pitch_deg": 360.0,
            "n_pole_pitches": 1,
            "total_span_deg": 360.0,
            "mesh_source_detail": mesh.get("source_detail", ""),
            "mesh_source": "magnetomesh",
            "corner_refinement": True,
            "mesh_density": mesh_density,
        },
        "n_pole_pitches": 1,
        "total_span_deg": 360.0,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "az_nodal": az_nodal,
        "element_bx_t": element_bx_t,
        "element_by_t": element_by_t,
        "element_b_mag_t": element_b_mag_t,
        "contour_levels": contour_levels,
        "az_min": az_min,
        "az_max": az_max,
        "metrics": metrics,
        "solver": {
            "engine": "magneto2d",
            "mode": "field",
            "basis_ms": basis_bundle.get("basis_ms", 0.0),
        },
    }


def run_three_phase_motor_fixture(
    *,
    electrical_angle_deg: float = 0.0,
    rotor_angle_deg: float = -_ROTATING_FIELD_MOTOR_LAG_DEG,
    peak_current_a: float = 8.0,
    field_component: ThreePhaseFieldComponent = "combined",
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    imported_mesh: dict[str, Any] | None = None,
    solve: bool = True,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Build or solve one six-tooth, three-phase circular-back-iron teaching-motor frame."""

    supported_components = {
        "combined",
        "stator",
        "rotor",
        "phase_a",
        "phase_b",
        "phase_c",
        "open_c",
    }
    if not 0.0 <= peak_current_a <= 20.0:
        raise ValueError("peak_current_a must be between 0 and 20 A")
    if field_component not in supported_components:
        raise ValueError("unsupported three-phase field component")
    if not math.isfinite(electrical_angle_deg) or not math.isfinite(rotor_angle_deg):
        raise ValueError("electrical_angle_deg and rotor_angle_deg must be finite")

    if runner is subprocess.run:
        if not solve:
            mesh = imported_mesh or _build_three_phase_motor_mesh(mesh_density=mesh_density)
            regions, cw, outside_mask, iron_mask = _classify_three_phase_motor_regions(
                mesh["nodes_mm"], mesh["triangles"]
            )
            basis_bundle = {
                "mesh": mesh,
                "regions": regions,
                "center_weights": cw,
                "center_weight_sum": float(cw.sum()),
                "outside_mask": outside_mask,
                "iron_mask": iron_mask,
                "basis": {},
                "basis_ms": 0.0,
            }
        else:
            basis_bundle = _get_three_phase_motor_basis(
                mesh_density=mesh_density,
                imported_mesh=imported_mesh,
            )
        return _compose_three_phase_motor_frame(
            basis_bundle=basis_bundle,
            electrical_angle_deg=electrical_angle_deg,
            rotor_angle_deg=rotor_angle_deg,
            peak_current_a=peak_current_a,
            field_component=field_component,
            mesh_density=mesh_density,
            solve=solve,
        )

    normalized_angle_deg = electrical_angle_deg % 360.0
    normalized_rotor_angle_deg = rotor_angle_deg % 360.0
    angle_rad = math.radians(normalized_angle_deg)
    phase_a_current_a = peak_current_a * math.cos(angle_rad)
    phase_b_current_a = peak_current_a * math.cos(angle_rad - 2.0 * math.pi / 3.0)
    phase_c_current_a = peak_current_a * math.cos(angle_rad + 2.0 * math.pi / 3.0)
    if field_component == "open_c":
        phase_b_current_a = -phase_a_current_a
        phase_c_current_a = 0.0
    with tempfile.TemporaryDirectory(prefix="openem_three_phase_motor_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_path = tmp_path / "request.json"
        output_path = tmp_path / "report.json"
        input_path.write_bytes(fast_json.dumps_bytes({"fixture": "three_phase_motor"}))
        completed = _run_teaching_solver(
            runner,
            ["magneto2d", str(input_path), "--mode", "teaching", "-o", str(output_path)],
            cwd=tmp_path,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "unknown solver failure").strip()
            raise Magneto2DExecutionError(f"Three-phase motor fixture failed: {detail}")
        payload: dict[str, Any] = fast_json.loads(output_path.read_bytes()) if output_path.exists() else {}

    payload["fixture"] = "three_phase_motor"
    payload["field_component"] = field_component
    payload["electrical_angle_deg"] = normalized_angle_deg
    payload["rotor_angle_deg"] = normalized_rotor_angle_deg
    active_phase_currents = {
        "phase_a": phase_a_current_a if field_component != "rotor" else 0.0,
        "phase_b": phase_b_current_a if field_component != "rotor" else 0.0,
        "phase_c": phase_c_current_a if field_component != "rotor" else 0.0,
    }
    if field_component == "phase_a":
        active_phase_currents["phase_b"] = 0.0
        active_phase_currents["phase_c"] = 0.0
    elif field_component == "phase_b":
        active_phase_currents["phase_a"] = 0.0
        active_phase_currents["phase_c"] = 0.0
    elif field_component == "phase_c":
        active_phase_currents["phase_a"] = 0.0
        active_phase_currents["phase_b"] = 0.0
    stator_vector_x = active_phase_currents["phase_a"]
    stator_vector_y = 0.0
    for phase_name, phase_axis_deg in (("phase_b", 120.0), ("phase_c", 240.0)):
        phase_axis_rad = math.radians(phase_axis_deg)
        stator_vector_x += active_phase_currents[phase_name] * math.cos(phase_axis_rad)
        stator_vector_y += active_phase_currents[phase_name] * math.sin(phase_axis_rad)
    stator_vector_magnitude = math.hypot(stator_vector_x, stator_vector_y)
    if field_component == "rotor":
        field_target_angle_deg = normalized_rotor_angle_deg
    elif stator_vector_magnitude > 1.0e-9:
        field_target_angle_deg = math.degrees(
            math.atan2(stator_vector_y, stator_vector_x)
        ) % 360.0
    else:
        field_target_angle_deg = normalized_angle_deg
    payload["field_target_angle_deg"] = field_target_angle_deg
    payload["torque_angle_deg"] = (
        field_target_angle_deg - normalized_rotor_angle_deg + 180.0
    ) % 360.0 - 180.0
    payload["peak_current_a"] = peak_current_a
    payload["phase_a_current_a"] = phase_a_current_a
    payload["phase_b_current_a"] = phase_b_current_a
    payload["phase_c_current_a"] = phase_c_current_a
    payload["phase_current_sum_a"] = (
        phase_a_current_a + phase_b_current_a + phase_c_current_a
    )
    payload["phase_c_open"] = field_component == "open_c"
    payload["rotor_radius_mm"] = _THREE_PHASE_MOTOR_ROTOR_RADIUS_MM
    payload["core_inner_mm"] = _THREE_PHASE_MOTOR_CORE_INNER_MM
    payload["core_outer_mm"] = _THREE_PHASE_MOTOR_CORE_OUTER_MM
    payload["yoke_inner_mm"] = _THREE_PHASE_MOTOR_YOKE_INNER_MM
    payload["yoke_outer_mm"] = _THREE_PHASE_MOTOR_YOKE_OUTER_MM
    payload["core_half_width_mm"] = _THREE_PHASE_MOTOR_CORE_HALF_WIDTH_MM
    payload["coil_radius_mm"] = _THREE_PHASE_MOTOR_COIL_RADIUS_MM
    payload["coil_radii_mm"] = list(_THREE_PHASE_MOTOR_COIL_RADII_MM)
    payload["coil_center_mm"] = _THREE_PHASE_MOTOR_COIL_CENTER_MM
    payload["coil_side_mm"] = _THREE_PHASE_MOTOR_COIL_SIDE_MM
    payload["coil_turns"] = _THREE_PHASE_MOTOR_COIL_TURNS
    payload.setdefault("contour_levels", [])
    payload.setdefault("az_min", 0.0)
    payload.setdefault("az_max", 0.0)
    return payload


def run_three_phase_motor_sweep(
    *,
    peak_current_a: float = 8.0,
    field_component: ThreePhaseFieldComponent = "combined",
    mesh_density: Literal["coarse", "normal", "fine"] = "normal",
    phase_sequence: PhaseSequence = "forward",
) -> dict[str, Any]:
    """Solve one Lesson 7 source view over a complete electrical revolution.

    ``phase_sequence="reverse"`` swaps the currents of Phases B and C
    (A-C-B), so the field target and the rotor turn clockwise. The open-phase
    view has no sequence (B = -A, C = 0) and is always solved as "forward".
    """

    if not 0.0 < peak_current_a <= 20.0:
        raise ValueError("peak_current_a must be greater than 0 and at most 20 A")
    if phase_sequence not in {"forward", "reverse"}:
        raise ValueError("phase_sequence must be forward or reverse")
    if field_component == "open_c":
        phase_sequence = "forward"

    basis_bundle = _get_three_phase_motor_basis(mesh_density=mesh_density)
    angles_deg = [float(angle_deg) for angle_deg in _THREE_PHASE_MOTOR_ANGLES_DEG]

    def compose_job(angle_deg: float) -> dict[str, Any]:
        solver_angle_deg, rotor_angle_deg = _sequence_solver_angles(angle_deg, phase_sequence)
        frame = _compose_three_phase_motor_frame(
            basis_bundle=basis_bundle,
            electrical_angle_deg=solver_angle_deg,
            rotor_angle_deg=(
                -_ROTATING_FIELD_MOTOR_LAG_DEG
                if field_component == "open_c"
                else rotor_angle_deg
            ),
            peak_current_a=peak_current_a,
            field_component=field_component,
            mesh_density=mesh_density,
            solve=True,
        )
        return _label_sequence_frame(frame, angle_deg, phase_sequence)

    with ThreadPoolExecutor(max_workers=6) as executor:
        frames = list(executor.map(compose_job, angles_deg))
    return {
        "schema_version": "openem.three_phase_motor_sweep.v1",
        "fixture": "three_phase_motor",
        "field_component": field_component,
        "phase_sequence": phase_sequence,
        "peak_current_a": peak_current_a,
        "frame_count": len(frames),
        "electrical_angles_deg": angles_deg,
        "rotor_motion_default": True,
        "rotor_lag_deg": _ROTATING_FIELD_MOTOR_LAG_DEG,
        "frames": frames,
    }
