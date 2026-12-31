"""Motor solver orchestration, cached report mapping and cancellation."""

import gc
import hashlib
import inspect
import json
import math
import os
import shutil
import sys
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, as_completed, wait
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Literal, Protocol, cast, overload

from backend import demag_screening, fast_json, field_artifacts, solve_memory, solve_profile
from backend.cogging import cogging_record
from backend.dq_flux_linkage import dq_flux_linkage_from_sweep
from backend.field_lines import build_field_line_plot, element_flux_density
from backend.geometry_drawer import (
    compute_3phase_slot_ampere_turns_for_rotor_elec,
)
from backend.gmsh_mesh_rotation import (
    copy_json_like,
    derive_congruent_solve_report,
    full_cycle_congruent_bases,
    gmsh_mesh_reuse_enabled,
    gmsh_solve_reuse_enabled,
    rebake_solve_mesh_artifact_currents,
    rotate_solve_mesh_artifact,
    slot_congruence_groups,
    slot_current_pattern_matches,
)
from backend.gmsh_solver import run_gmsh_mesh_preview
from backend.iron_loss import (
    StatorFieldSample,
    estimate_iron_loss_and_density,
    iron_loss_unavailable_reason,
    stator_field_sample,
)
from backend.loss_breakdown import iron_loss_density_on_plot, operating_point_losses
from backend.machine_constants import compute_machine_constants
from backend.magnet_temperature import magnet_temperature_record
from backend.magneto2d_adapter import (
    Magneto2DUnsupportedError,
    _validate_non_spm_imported_physics_artifact,
    build_magneto2d_payload,
    cancel_active_magneto2d_processes,
    estimate_magneto2d_cogging_positions,
    estimate_magneto2d_sweep_angle_grid,
    estimate_magneto2d_sweep_positions,
    get_cached_solve_mesh_artifact,
    require_magneto2d_supported,
    run_magneto2d_batch_reports,
    run_magneto2d_report,
)
from backend.mesh_evidence import CanonicalTextCache, build_solve_mesh_evidence
from backend.mesh_generator import is_magnetomesh_enabled
from backend.models import (
    BackEMFWaveform,
    IronLoss,
    IronLossDensity,
    MotorConfig,
    PhaseCurrentWaveform,
    RotorIronLoss,
    SolveMetadata,
    SolveOptionsConfig,
    SolveResult,
    SolveSummary,
    TorqueWaveform,
)
from backend.models.magnet_reverse_field import MagnetReverseFieldRecord
from backend.models.winding_ac import SlotFieldHarmonics, WindingAcLoss
from backend.packed_mesh import PackedSolveMesh, unpacked
from backend.reference_models import reference_model
from backend.rotor_layout import is_outer_rotor
from backend.solver._mesh_pool import (
    check_mesh_worker_cancelled,
    completed_mesh_futures,
    gmsh_mesh_process_pool,
)
from backend.solver._process_pool import (
    cancellable_process_pool,
    cancellable_thread_pool,
    check_process_worker_cancelled,
    completed_process_futures,
)
from backend.solver_contract import SolveCancelledError, Solver
from backend.solver_environment import public_process_pool_disabled, solver_setting
from backend.steel_flux_metrics import (
    finalize_steel_flux_density_rms,
    merge_steel_flux_density_rms_accumulator,
    new_steel_flux_density_rms_accumulator,
    steel_flux_density_rms_from_frames,
    update_steel_flux_density_rms_accumulator,
)
from backend.sweep_planning import (
    cogging_angle_grid as shared_cogging_angle_grid,
)
from backend.sweep_planning import (
    full_cycle_back_emf_angle_grid as shared_full_cycle_back_emf_angle_grid,
)
from backend.sweep_planning import is_uniform_full_cycle_grid, no_load_field_frame_angles
from backend.topology_provenance import build_mesh_signature_payload, build_topology_geometry_provenance, uses_sliding_airgap
from backend.torque_metrics import torque_at_q_axis_nm as _torque_at_q_axis_nm
from backend.winding_ac_loss import covers_electrical_cycle, slot_field_harmonics, slot_field_sample, winding_ac_loss_record
from backend.winding_resistance import winding_resistance

# The solver interface is core-owned; private implementations share it.

REPO_ROOT = Path(__file__).resolve().parents[1]








def _full_cycle_back_emf_angle_grid(
    config: MotorConfig,
    loaded_angles_elec_deg: list[float],
) -> list[float]:
    """Full-cycle no-load angle grid for per-angle mesh Back-EMF signoff."""
    return shared_full_cycle_back_emf_angle_grid(config, loaded_angles_elec_deg)


def _cogging_angle_grid(config: MotorConfig) -> list[float]:
    """One electrical cogging period for per-angle no-load torque extraction.

    The preset's positions per period, unless MAGNETO2D_COGGING_STEP_DEG sets a
    diagnostic step.
    """
    raw_step = solver_setting("MAGNETO2D_COGGING_STEP_DEG")
    try:
        step_deg = float(raw_step) if raw_step is not None else None
    except ValueError:
        step_deg = None
    return shared_cogging_angle_grid(config, step_deg=step_deg)


def _env_bool(name: str) -> bool | None:
    value = solver_setting(name)
    if value is None:
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_positive_int(name: str) -> int | None:
    value = solver_setting(name)
    if value is None:
        return None
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _magneto2d_python_process_pool_enabled() -> bool:
    if public_process_pool_disabled():
        return False
    explicit = _env_bool("COILEM_MAGNETO2D_ALLOW_PY_PROCESS_POOL")
    if explicit is not None:
        return explicit
    return True


def _gmsh_mesh_process_pool_enabled() -> bool:
    """Gmsh mesh workers support Windows independently of frame/playback pools."""
    if public_process_pool_disabled("mesh"):
        return False
    explicit = _env_bool("COILEM_MAGNETO2D_ALLOW_MESH_PROCESS_POOL")
    if explicit is not None:
        return explicit
    return _env_bool("COILEM_MAGNETO2D_ALLOW_PY_PROCESS_POOL") is not False


def _playback_process_pool_enabled() -> bool:
    """Playback workers support Windows independently of field-frame pools."""
    if public_process_pool_disabled("playback"):
        return False
    explicit = _env_bool("COILEM_MAGNETO2D_ALLOW_PLAYBACK_PROCESS_POOL")
    if explicit is not None:
        return explicit
    return _env_bool("COILEM_MAGNETO2D_ALLOW_PY_PROCESS_POOL") is not False


def _field_frame_process_pool_enabled() -> bool:
    """Field-frame workers use the same approved defaults on every platform."""
    if public_process_pool_disabled("frames"):
        return False
    explicit = _env_bool("COILEM_MAGNETO2D_ALLOW_FIELD_FRAME_PROCESS_POOL")
    if explicit is not None:
        return explicit
    return _magneto2d_python_process_pool_enabled()



def _magneto2d_persist_raw_artifacts() -> bool:
    """Keep raw per-angle Magneto2D reports/meshes only for local/debug runs."""

    explicit = _env_bool("COILEM_MAGNETO2D_PERSIST_RAW_ARTIFACTS")
    if explicit is not None:
        return explicit
    explicit = _env_bool("COILEM_MAGNETO2D_PERSIST_ARTIFACTS")
    if explicit is not None:
        return explicit
    return True


def _magneto2d_persist_summary_artifacts() -> bool:
    explicit = _env_bool("COILEM_MAGNETO2D_PERSIST_SUMMARY_ARTIFACTS")
    if explicit is not None:
        return explicit
    explicit = _env_bool("COILEM_MAGNETO2D_PERSIST_ARTIFACTS")
    if explicit is not None:
        return explicit
    if _env_bool("COILEM_MAGNETO2D_COMPACT_QA_REPORT"):
        return True
    return True


def _magneto2d_prepare_cache_dir() -> bool:
    return _magneto2d_persist_raw_artifacts() or _magneto2d_persist_summary_artifacts()


SOLVE_CACHE_DIR_PREFIX = "magneto2d-"
SOLVE_CACHE_KEEP_LATEST = 10
DEFAULT_SOLVE_CACHE_MAX_BYTES = 2 * 1024 * 1024 * 1024


def _solve_cache_max_bytes() -> int:
    configured = os.environ.get("COILEM_SOLVE_CACHE_MAX_BYTES")
    try:
        parsed = int(configured) if configured else DEFAULT_SOLVE_CACHE_MAX_BYTES
    except ValueError:
        return DEFAULT_SOLVE_CACHE_MAX_BYTES
    return parsed if parsed > 0 else DEFAULT_SOLVE_CACHE_MAX_BYTES


def _cache_dir_size_bytes(path: Path) -> int:
    total = 0
    for candidate in path.rglob("*"):
        try:
            if candidate.is_file() and not candidate.is_symlink():
                total += candidate.stat().st_size
        except OSError:
            continue
    return total


def _prune_solve_cache(cache_root: Path) -> None:
    """Trim old Magneto2D cache dirs to the count and byte budgets.

    The newest dir is always kept: a failed or cancelled solve restores the
    previous result in the UI, and its field frames still live there.
    """

    caches = sorted(
        (path for path in cache_root.iterdir() if path.is_dir() and path.name.startswith(SOLVE_CACHE_DIR_PREFIX)),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    budget = _solve_cache_max_bytes()
    retained_bytes = 0
    for index, cache_dir in enumerate(caches):
        size = _cache_dir_size_bytes(cache_dir)
        if index == 0 or field_artifacts.solve_cache_is_protected(cache_dir) or (
            index < SOLVE_CACHE_KEEP_LATEST and retained_bytes + size <= budget
        ):
            retained_bytes += size
            continue
        shutil.rmtree(cache_dir, ignore_errors=True)


def _magneto2d_raw_cache_dir(solve_cache_dir: Path | None) -> Path | None:
    if solve_cache_dir is None or not _magneto2d_persist_raw_artifacts():
        return None
    return solve_cache_dir


def _magneto2d_summary_cache_dir(solve_cache_dir: Path | None) -> Path | None:
    if solve_cache_dir is None or not _magneto2d_persist_summary_artifacts():
        return None
    return solve_cache_dir


def _emit_solver_timing(
    on_progress: Any,
    key: str,
    label: str,
    elapsed_ms: float,
    *,
    position: int = 0,
    total: int = 0,
    angle_elec_deg: float | None = None,
) -> None:
    if on_progress is None or not math.isfinite(elapsed_ms) or elapsed_ms <= 0:
        return
    try:
        signature = inspect.signature(on_progress)
    except (TypeError, ValueError):
        signature = None
    if signature is not None:
        positional_params = [
            parameter
            for parameter in signature.parameters.values()
            if parameter.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        ]
        accepts_varargs = any(
            parameter.kind == inspect.Parameter.VAR_POSITIONAL
            for parameter in signature.parameters.values()
        )
        if not accepts_varargs and len(positional_params) < 10:
            return
    on_progress(
        position,
        total,
        None,
        "solver_timing",
        angle_elec_deg,
        None,
        None,
        None,
        None,
        {
            "timing_key": key,
            "timing_label": label,
            "timing_elapsed_ms": round(float(elapsed_ms), 3),
        },
    )


# Helpers live in a sibling module so this file
# can stay focused on the three Solver classes + dispatch. Star-import
# preserves the bare-name references used inside class bodies.
from backend.solver._helpers import *  # noqa: F401, F403, E402
from backend.solver._helpers import (  # noqa: E402, F401  (re-exports for tests + class bodies)
    _aggregate_per_angle_mesh_sweep,
    _aligned_number_list,
    _attach_field_frame_artifacts,
    _back_emf_from_flux_linkage,
    _close_enough,
    _cogging_sweep_series,
    _config_with_phase_current,
    _energy_series,
    _estimate_live_back_emf_at_angle,
    _estimate_nonuniform_derivative,
    _field_line_frame_from_report,
    _field_line_frame_json,
    _field_line_frames_from_cache,
    _field_line_frames_from_reports,
    _finite_difference_waveform,
    _finite_number,
    _finite_number_list,
    _fundamental_peak,
    _live_curve_grid,
    _LiveBackEmf,
    _optional_result_series,
    _per_angle_grid_key,
    _requested_phase_current_peak_a,
    _require_cached_torque_method_available,
    _result_float,
    _select_magneto2d_cogging_series,
    _select_magneto2d_torque_series,
    _slim_captured_field_frame,
    _slim_progress_field_frame,
    _slot_excitation_frame_from_report,
    _slot_excitation_frames_from_cache,
    _slot_excitation_frames_from_reports,
    _torque_ripple_pct,
    _validate_magneto2d_postprocess_cache_matches_config,
    _validated_field_line_frames,
    _validated_slot_excitation_frames,
    _waveform_mean,
)

# --- Imported-mesh per-angle sweep: producer protocol + shared helper ------
#
# FEMM and Gmsh per-angle remesh sweeps used to be two ~170-line near-duplicate
# functions on Magneto2DSolver. The only differences were which mesh preview
# call to invoke, how the artifact was extracted, the progress-label string,
# the cogging/THD rejection message, and the `mesh_label` passed to the
# aggregator. Everything else (no_load grid handling, progress callback shape,
# artifact prefixes, cache-file layout) was identical.
#
# We collapse them behind a small `_MeshProducer` protocol and one shared
# `_solve_with_per_angle_producer_meshes` helper. A welcome side effect is
# that the defense-in-depth "did Rust actually consume the imported mesh?"
# guard — previously FEMM-only — now applies to every producer by
# construction.


class _MeshProducer(Protocol):
    """Per-angle imported-mesh producer.

    Implementations return a `solve_mesh_artifact` dict ready to hand to the
    Rust binary, plus the wall-clock cost of generating it. `source` is the
    label that flows into `mesh_label` for the aggregator and is also the
    substring that the consumed-by-Rust guard expects to see in the report's
    `mesh_info.mesh_density` field — keeping these the same string is what
    lets the guard work across producers.
    """

    source: str
    display_name: str

    def build(
        self,
        config: MotorConfig,
        rotor_angle_mech_deg: float,
    ) -> tuple[dict[str, Any], int]:
        ...




class _GmshMeshProducer:
    source = "gmsh"
    display_name = "Mesh generation"

    @staticmethod
    def build(
        config: MotorConfig,
        rotor_angle_mech_deg: float,
        *,
        magnetomesh_threads: int = 0,
    ) -> tuple[dict[str, Any], int]:
        mesh_preview = run_gmsh_mesh_preview(
            config, rotor_angle_deg=rotor_angle_mech_deg, magnetomesh_threads=magnetomesh_threads
        )
        artifact = mesh_preview.get("solve_mesh_artifact")
        if not isinstance(artifact, dict):
            raise ValueError("The mesh preview did not include a solve mesh artifact")
        generation_time_ms = int(mesh_preview.get("generation_time_ms", 0) or 0)
        return artifact, generation_time_ms


def _clockwise_excitation_config(config: MotorConfig) -> MotorConfig:
    """Mirror the q-axis excitation into Magneto2D's native CCW frame.

    A launch-surface clockwise position ``theta_ui`` is solved at the native
    position ``-theta_ui``. Mirroring only that rotor position is incomplete:
    the native CCW motoring source angle ``theta - 90 + gamma`` would still
    produce CCW torque. The full coordinate reflection is

        -(theta_ui - 90 + gamma) = theta_native + 90 - gamma

    Existing mesh producers resolve source angle as ``theta - 90 + gamma``,
    so the equivalent internal gamma is ``180 - gamma`` modulo 360 degrees.
    Keep this transform isolated to the current-bearing mesh artifact; the
    user config and reported gamma remain unchanged.
    """

    mirrored = config.model_copy(deep=True)
    if mirrored.solve_params is None:
        raise ValueError("magneto2d solve requires solve_params")
    reference = reference_model(config)
    if reference is not None and reference.excitation_sample is not None:
        return mirrored
    if mirrored.solve_params.excitation_mode == "ideal_six_step_120":
        # Six-step source synthesis is rotor-position based; gamma is not an
        # input. Mark the public frame explicitly and leave the ignored legacy
        # current angle untouched for stable persistence/cache identity.
        mirrored.solve_params.excitation_rotation_convention = "clockwise_positive_ui"
        return mirrored
    gamma_deg = float(mirrored.solve_params.current_angle_deg)
    mirrored_gamma_deg = 180.0 - gamma_deg
    while mirrored_gamma_deg > 180.0:
        mirrored_gamma_deg -= 360.0
    while mirrored_gamma_deg < -180.0:
        mirrored_gamma_deg += 360.0
    mirrored.solve_params.current_angle_deg = mirrored_gamma_deg
    return mirrored


_NATIVE_DIRECTION_TORQUE_METRICS = {
    "contour",
    "arkkio",
    "coenergy_fd",
    "energy_fd",
    "field_fd",
    "pm_source_work_fd",
    "current_source_work_fd",
    "mst",
    "selected",
    "weighted_stress",
    "weighted_stress_centered",
}
# Field integrals across the air gap give the torque on the body inside it: the
# rotor of an inner rotor, the stator of an outer rotor. Energy derivatives
# with respect to rotor angle are rotor torque for either layout.
_INNER_BODY_TORQUE_METRICS = {
    "contour",
    "arkkio",
    "mst",
    "selected",
    "weighted_stress",
    "weighted_stress_centered",
}

_SolveMetadataTorqueMethod = Literal[
    "arkkio",
    "contour",
    "mst",
    "energy_fd",
    "coenergy_fd",
    "weighted_stress",
    "weighted_stress_centered",
]


def _solve_metadata_torque_method(metric: str) -> _SolveMetadataTorqueMethod | None:
    """Narrow a selected torque metric to the persisted metadata contract."""

    if metric == "missing":
        return None
    allowed = {
        "arkkio",
        "contour",
        "mst",
        "energy_fd",
        "coenergy_fd",
        "weighted_stress",
        "weighted_stress_centered",
    }
    if metric not in allowed:
        raise ValueError(f"Unsupported selected torque metric: {metric!r}")
    return cast(_SolveMetadataTorqueMethod, metric)


@overload
def _torque_in_ui_direction(
    value: None,
    *,
    clockwise_positive: bool,
    metric: str = "contour",
    outer_rotor: bool = False,
) -> None: ...


@overload
def _torque_in_ui_direction(
    value: float,
    *,
    clockwise_positive: bool,
    metric: str = "contour",
    outer_rotor: bool = False,
) -> float: ...


def _torque_in_ui_direction(
    value: float | None,
    *,
    clockwise_positive: bool,
    metric: str = "contour",
    outer_rotor: bool = False,
) -> float | None:
    """Map native CCW-positive torque to the rotor's torque in the launch UI convention."""

    if value is not None and _ui_torque_flips(metric, clockwise_positive=clockwise_positive, outer_rotor=outer_rotor):
        return -float(value)
    return value


def _position_torque_nm(report: dict[str, Any], config: MotorConfig, *, clockwise_positive: bool) -> float | None:
    """The torque of one solved position as the result will show it, for the progress of a running solve.

    A method that needs the whole sweep shows the contour torque until the result is there.
    """

    results = report.get("results", {})
    contour = results.get("torque_contour_nm")
    one_position = {
        "rotor_positions_elec_deg": [0.0],
        "torque_nm": [contour if contour is not None else results.get("torque_nm")],
        "torque_mst_nm": [results.get("torque_area_mst_nm")],
        "torque_arkkio_nm": [results.get("torque_arkkio_nm")],
        "torque_weighted_stress_nm": [results.get("torque_weighted_stress_nm")],
    }
    method = config.solve_params.torque_method if config.solve_params is not None else "contour"
    values, _, metric = _select_magneto2d_torque_series(one_position, method)
    return _torque_in_ui_direction(
        values[0] if values else None, clockwise_positive=clockwise_positive, metric=metric, outer_rotor=is_outer_rotor(config),
    )


def _ui_torque_flips(metric: str, *, clockwise_positive: bool, outer_rotor: bool) -> bool:
    flip = clockwise_positive and metric in _NATIVE_DIRECTION_TORQUE_METRICS
    if outer_rotor and metric in _INNER_BODY_TORQUE_METRICS:
        flip = not flip
    return flip


def _build_gmsh_mesh_in_subprocess(
    config_payload: dict[str, Any],
    rotor_angle_mech_deg: float,
) -> tuple[dict[str, Any], int, float]:
    """Build one Gmsh mesh in a separate Python process."""

    check_mesh_worker_cancelled()
    config = MotorConfig.model_validate(config_payload)
    started = time.perf_counter()
    artifact, generation_time_ms = _GmshMeshProducer.build(config, rotor_angle_mech_deg)
    check_mesh_worker_cancelled()
    return artifact, generation_time_ms, (time.perf_counter() - started) * 1000.0


def _rotate_gmsh_artifact_for_config(
    artifact: dict[str, Any],
    config: MotorConfig,
    target_rotor_angle_mech_deg: float,
) -> dict[str, Any]:
    """Derive a congruent Gmsh solve-mesh artifact at a new rotor angle.

    The electrical-angle mapping must match the producer exactly
    (see gmsh_solver._current_density_by_ir_region) so a rotated artifact's
    slots carry the same ampere-turns as a freshly meshed one, each coil side
    spread over its own meshed area.
    """
    return rotate_solve_mesh_artifact(
        artifact,
        slot_count=config.stator.slot_count,
        target_rotor_angle_mech_deg=target_rotor_angle_mech_deg,
        phase_ampere_turns=lambda elec_deg: compute_3phase_slot_ampere_turns_for_rotor_elec(
            config, elec_deg
        ),
        current_angle_elec_deg_for_mech=lambda rotor_angle_mech_deg: (
            float(rotor_angle_mech_deg) * max(1, int(config.rotor.pole_count) // 2)
        ),
    )


def _rebake_gmsh_artifact_for_config(
    artifact: dict[str, Any],
    config: MotorConfig,
) -> dict[str, Any]:
    """Re-bake a cached Gmsh artifact's slot currents for this config.

    Same-angle companion to _rotate_gmsh_artifact_for_config: the electrical
    angle mapping and phase-density computation must match the producer
    exactly (gmsh_solver._current_density_by_ir_region) so a cache-reused
    artifact's currents are bit-comparable to a freshly meshed one.
    """
    rebaked = rebake_solve_mesh_artifact_currents(
        artifact,
        phase_ampere_turns=lambda elec_deg: compute_3phase_slot_ampere_turns_for_rotor_elec(
            config, elec_deg
        ),
        current_angle_elec_deg_for_mech=lambda rotor_angle_mech_deg: (
            float(rotor_angle_mech_deg) * max(1, int(config.rotor.pole_count) // 2)
        ),
    )
    reference = reference_model(config)
    if reference is not None and reference.exact_currents is not None:
        reference.exact_currents(rebaked, config, float(rebaked["rotor_angle_mech_deg"]))
    return rebaked


# ── Per-angle Gmsh mesh cache (reuse across operating points) ────────
#
# A per-angle solve-mesh artifact depends on geometry + mesh policy + debug
# flags + materials + rotor angle — NOT on current amplitude or advance angle
# (gamma), which are baked as slot current densities and can be rewritten by
# _rebake_gmsh_artifact_for_config. Caching the artifacts lets an MTPA gamma
# sweep (or any repeat solve of unchanged geometry) mesh each rotor angle
# once: gamma point N>1 skips gmsh entirely and only re-bakes currents.
#
# The cache key extends build_mesh_signature_payload (which is deliberately
# current-agnostic, see backend/topology_provenance.py) with config.materials,
# because the artifact's physics contract embeds material keys.
#
# Reuse is ALL-OR-NOTHING per sweep: either every angle in the sweep grid is
# cached (skip the producer entirely) or the sweep builds normally and
# populates the cache. Partial reuse would have to interleave with the
# slot-pitch congruence grouping; all-or-nothing keeps the two mechanisms
# composable and covers the MTPA case exactly.

_PER_ANGLE_GMSH_MESH_CACHE: OrderedDict[tuple[str, int], PackedSolveMesh] = OrderedDict()
_PER_ANGLE_GMSH_MESH_CACHE_LOCK = threading.Lock()


def _angle_mesh_cache_enabled() -> bool:
    return solver_setting("COILEM_MAGNETO2D_ANGLE_MESH_CACHE", "1") != "0"


def _angle_mesh_cache_max_entries() -> int:
    raw = solver_setting("COILEM_MAGNETO2D_ANGLE_MESH_CACHE_ENTRIES", "96")
    try:
        return max(0, int(raw))
    except ValueError:
        return 96


def _angle_mesh_cache_scope_key(
    config: MotorConfig,
    *,
    clockwise_positive: bool = False,
) -> str:
    """Hash of everything a cached per-angle mesh depends on except the angle."""
    materials = config.materials
    payload = {
        "signature": build_mesh_signature_payload(config),
        "materials": materials.model_dump(mode="json") if materials is not None else None,
        # Clockwise-positive launch sweeps solve the mirrored rotor positions
        # inside Magneto2D. Keep those artifacts isolated from the native
        # counterclockwise-positive validation cache.
        "rotation_convention": (
            "clockwise_positive_ui"
            if clockwise_positive
            else "counterclockwise_positive_solver"
        ),
        # A rotated artifact cached with reuse on is not an independently
        # meshed position when a developer later disables reuse.
        "slot_pitch_mesh_reuse": gmsh_mesh_reuse_enabled(),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _planned_mesh_elements(config: MotorConfig) -> int:
    """Roughly how many elements each rotor position's mesh will have, before any is built."""
    from backend.solve_estimate import heuristic_mesh_elements, sector_repeats

    return max(1, round(heuristic_mesh_elements(config) / sector_repeats(config)))


def _meshes_with_each_position(config: MotorConfig, work: dict[str, int]) -> float:
    """Meshes that come with each position a sweep builds: for its loaded and its no-load solve, and for its turned copies."""

    copies = work["mesh_jobs"] / max(1, work["base_meshes"]) - 1
    # A copy takes its reports from the solved position, except in six-step mode: there it has both solves of its own.
    six_step = config.solve_params is not None and config.solve_params.excitation_mode == "ideal_six_step_120"
    return 2 + copies * (2 if six_step else 1)


def per_angle_mesh_key(config: MotorConfig, *, launch_surface: bool = False) -> str:
    """Names the meshes a sweep of ``config`` solves on. Sweeps with the same name can share them."""
    return _angle_mesh_cache_scope_key(config, clockwise_positive=launch_surface)


def _angle_mesh_cache_store(scope: str, angle_key: int, artifact: dict[str, Any] | PackedSolveMesh) -> None:
    max_entries = _angle_mesh_cache_max_entries()
    if max_entries <= 0:
        return
    # Packed BEFORE the artifact is handed to solve threads so the cached
    # entry can never see downstream mutation. A packed mesh is immutable
    # text that the cache and the solves share, and takes a fraction of the
    # memory of the same mesh as Python objects.
    packed = artifact if isinstance(artifact, PackedSolveMesh) else PackedSolveMesh.pack(artifact)
    max_bytes = solve_memory.kept_meshes_limit_bytes()
    with _PER_ANGLE_GMSH_MESH_CACHE_LOCK:
        _PER_ANGLE_GMSH_MESH_CACHE[(scope, angle_key)] = packed
        _PER_ANGLE_GMSH_MESH_CACHE.move_to_end((scope, angle_key))
        kept_bytes = sum(len(mesh.text) for mesh in _PER_ANGLE_GMSH_MESH_CACHE.values())
        while _PER_ANGLE_GMSH_MESH_CACHE and (
            len(_PER_ANGLE_GMSH_MESH_CACHE) > max_entries or (max_bytes is not None and kept_bytes > max_bytes)
        ):
            _, dropped = _PER_ANGLE_GMSH_MESH_CACHE.popitem(last=False)
            kept_bytes -= len(dropped.text)
        # A new mesh for this angle: no-load reports solved on the old one go.
        for key in [key for key in _NOLOAD_REPORT_CACHE if key[0] == scope and key[1] == angle_key]:
            del _NOLOAD_REPORT_CACHE[key]


# ── No-load solve reuse across operating points ───────────────────────
#
# A no-load solve has no stator current, so its report depends on the mesh,
# the materials and the solve settings but not on the operating point's
# current amplitude or current angle. A current or current-angle sweep with
# Back-EMF would otherwise repeat the same no-load solves at every point.
# Reports are kept per (mesh cache scope, rotor angle, no-load settings) and
# dropped whenever the mesh cached for that angle is replaced, so a reused
# report always belongs to the mesh this solve's loaded lane uses. Only solves
# that keep no solve files use it (Magneto2DSolver(visual_outputs=False), as
# scripted solves do): the app's runs keep every no-load report on disk.
_NOLOAD_REPORT_CACHE: OrderedDict[tuple[str, int, str], dict[str, Any]] = OrderedDict()


def _noload_reuse_signature(noload_config: MotorConfig) -> str:
    """Hash of the no-load solve's settings, without the current angle (no current flows)."""

    payload = noload_config.model_dump(mode="json")
    params = payload.get("solve_params")
    if isinstance(params, dict):
        params.pop("current_angle_deg", None)
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _report_value_copy(report: dict[str, Any]) -> dict[str, Any]:
    # Reports are values once produced (see derive_congruent_solve_report):
    # copy the levels the pipeline assigns into and share the field arrays.
    copied = dict(report)
    if isinstance(copied.get("results"), dict):
        copied["results"] = dict(copied["results"])
    if isinstance(copied.get("solve_info"), dict):
        copied["solve_info"] = copy_json_like(copied["solve_info"])
    return copied


def _noload_report_cache_get(key: tuple[str, int, str]) -> dict[str, Any] | None:
    with _PER_ANGLE_GMSH_MESH_CACHE_LOCK:
        report = _NOLOAD_REPORT_CACHE.get(key)
        if report is None:
            return None
        _NOLOAD_REPORT_CACHE.move_to_end(key)
    return _report_value_copy(report)


def _noload_report_cache_store(key: tuple[str, int, str], report: dict[str, Any]) -> None:
    max_entries = _angle_mesh_cache_max_entries()
    if max_entries <= 0:
        return
    stored = _report_value_copy(report)
    with _PER_ANGLE_GMSH_MESH_CACHE_LOCK:
        if (key[0], key[1]) not in _PER_ANGLE_GMSH_MESH_CACHE:
            return  # only reports whose mesh is cached can be matched to it later
        _NOLOAD_REPORT_CACHE[key] = stored
        _NOLOAD_REPORT_CACHE.move_to_end(key)
        while len(_NOLOAD_REPORT_CACHE) > max_entries:
            _NOLOAD_REPORT_CACHE.popitem(last=False)


def _angle_mesh_cache_take_all(
    scope: str,
    angle_keys: list[int],
) -> dict[int, PackedSolveMesh] | None:
    """Return cached base artifacts for EVERY requested angle, or None."""
    with _PER_ANGLE_GMSH_MESH_CACHE_LOCK:
        entries: dict[int, PackedSolveMesh] = {}
        for angle_key in angle_keys:
            entry = _PER_ANGLE_GMSH_MESH_CACHE.get((scope, angle_key))
            if entry is None:
                return None
            entries[angle_key] = entry
        for angle_key in angle_keys:
            _PER_ANGLE_GMSH_MESH_CACHE.move_to_end((scope, angle_key))
    return entries


def clear_per_angle_gmsh_mesh_cache(*, except_scope: str | None = None) -> None:
    """Drop every mesh kept for a later solve, and the no-load reports kept with them.

    ``except_scope`` keeps the ones of the design about to be solved.
    """
    with _PER_ANGLE_GMSH_MESH_CACHE_LOCK:
        for cache in (_PER_ANGLE_GMSH_MESH_CACHE, _NOLOAD_REPORT_CACHE):
            for key in [key for key in cache if key[0] != except_scope]:
                del cache[key]


def _assert_imported_mesh_consumed_by_rust(
    producer: _MeshProducer,
    loaded_report: dict[str, Any],
    *,
    idx: int,
) -> None:
    """Defense-in-depth check that the Rust binary actually consumed the
    imported mesh artifact we sent. If the `--mesh-input` handshake regresses
    or the artifact is malformed, the binary silently falls back to its
    internal mesher and the report's mesh_density reverts to an internal
    label. Without this guard a 3-way config #2 run is silently
    identical to config #3 with mislabeled provenance. Checked only on the
    first sweep position to avoid log noise across the per-angle loop.

    Previously this only protected the FEMM lane; pulling it into the shared
    helper means every producer is covered automatically.
    """
    density = str((loaded_report.get("mesh_info") or {}).get("mesh_density") or "").lower()
    if producer.source not in density:
        raise ValueError(
            f"Magneto2D did not consume the imported "
            f"mesh artifact at sweep position {idx}: expected mesh_density "
            f"containing {producer.source!r}, got {density!r}. The "
            f"--mesh-input handshake with the magneto2d Rust binary may have "
            f"regressed (rebuild with `cd solvers/magneto2d && cargo build "
            f"--release`) or the imported mesh artifact was malformed. This "
            f"guard prevents the 3-way config #2 lane from silently "
            f"producing config #3 (internal mesher) output with mislabeled "
            f"provenance."
        )


def _zero_current_solve_mesh_artifact(solve_mesh_artifact: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of an imported mesh artifact with slot current metadata zeroed.

    Only the containers that change are copied. The mesh, magnetization and
    other arrays are shared with the input: artifacts are treated as values
    here (rotation, re-baking and caching copy before changing anything, and
    solve and evidence code only read them), and deep-copying the whole 8 MB
    artifact for every no-load solve cost ~75 ms of GIL-bound time each.
    """

    artifact = dict(solve_mesh_artifact)
    current_density = artifact.get("element_current_density_a_per_m2")
    if isinstance(current_density, list):
        artifact["element_current_density_a_per_m2"] = [
            0.0 if value is not None else None
            for value in current_density
        ]

    contract = artifact.get("physics_contract")
    regions = contract.get("regions") if isinstance(contract, dict) else None
    if isinstance(regions, list):
        zeroed_regions: list[Any] = []
        for region in regions:
            if not isinstance(region, dict) or region.get("kind") != "SlotWinding":
                zeroed_regions.append(region)
                continue
            region = dict(region)
            if "current_density_a_per_m2" in region:
                region["current_density_a_per_m2"] = 0.0
            winding = region.get("winding")
            if isinstance(winding, dict) and "current_density_a_per_m2" in winding:
                region["winding"] = {**winding, "current_density_a_per_m2": 0.0}
            zeroed_regions.append(region)
        artifact["physics_contract"] = {**contract, "regions": zeroed_regions}
        provenance = contract.get("provenance")
        if isinstance(provenance, dict) and "phase_current_A" in provenance:
            artifact["physics_contract"]["provenance"] = {**provenance, "phase_current_A": [0.0, 0.0, 0.0]}

    return artifact


def _solve_mesh_evidence_pair(
    solve_mesh_artifact: dict[str, Any],
    *,
    loaded: bool,
    noload: bool,
    canonical_cache: dict[int, tuple[Any, str]] | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Evidence for the loaded and the zero-current no-load solve of one mesh.

    Zeroing currents leaves the mesh, region ids and rotor angle the same
    objects, so both lanes share their serialized text and the loaded
    geometry hash. The pipeline's main thread and its mesh worker processes
    both call this, so a mesh's evidence is the same wherever it is built.
    ``canonical_cache`` carries serialized text between calls for meshes that
    share arrays, such as a mesh and its rotations to congruent positions.
    """

    if canonical_cache is None:
        canonical_cache = {}
    loaded_evidence: dict[str, Any] | None = None
    if loaded:
        loaded_evidence = build_solve_mesh_evidence(
            solve_mesh_artifact,
            canonical_cache=canonical_cache,
        )
    noload_evidence: dict[str, Any] | None = None
    if noload:
        noload_evidence = build_solve_mesh_evidence(
            _zero_current_solve_mesh_artifact(solve_mesh_artifact),
            geometry_sha256=(
                loaded_evidence["geometry_sha256"] if loaded_evidence is not None else None
            ),
            canonical_cache=canonical_cache,
        )
    return loaded_evidence, noload_evidence


def _prepare_gmsh_mesh_group_in_subprocess(
    config_payload: dict[str, Any],
    rotor_angle_mech_deg: float,
    lanes: tuple[bool, bool],
    derived: list[tuple[float, bool, bool]],
    cached_artifact: dict[str, Any] | None = None,
    *,
    magnetomesh_threads: int = 0,
    canonical_cache: CanonicalTextCache | None = None,
) -> dict[str, Any]:
    """Build (or re-bake) one base mesh and its congruent meshes in a worker process.

    ``lanes`` and each ``derived`` entry say which of the loaded and no-load
    solves the mesh feeds; ``derived`` also gives each congruent mesh's rotor
    angle. The worker computes every mesh's solve evidence too, so the
    pipeline's main thread only hands ready meshes to the solve threads: on
    the 72-position outrunner example rotation and evidence held that thread
    for about half a second per position, while the solves waited. These are
    the same steps, in the same order and with the same functions, as the
    main-thread path, so the meshes and their evidence are the same.
    ``magnetomesh_threads`` is this worker's share of the machine for the
    MagnetoMesh mesher (0 lets it take every core); Gmsh ignores it.
    ``canonical_cache`` receives the texts written for the evidence.
    """

    check_mesh_worker_cancelled()
    worker_started = time.perf_counter()
    config = MotorConfig.model_validate(config_payload)
    started = time.perf_counter()
    if cached_artifact is None:
        with solve_profile.span("mesh worker: build base mesh"):
            artifact, generation_time_ms = _GmshMeshProducer.build(
                config, rotor_angle_mech_deg, magnetomesh_threads=magnetomesh_threads
            )
    else:
        with solve_profile.span("mesh worker: re-bake cached mesh"):
            artifact = _rebake_gmsh_artifact_for_config(cached_artifact, config)
        generation_time_ms = int((time.perf_counter() - started) * 1000.0)
    check_mesh_worker_cancelled()
    # One cache for the group: a rotated mesh shares most arrays with its base.
    if canonical_cache is None:
        canonical_cache = {}
    with solve_profile.span("mesh worker: evidence hashes"):
        evidence = _solve_mesh_evidence_pair(
            artifact, loaded=lanes[0], noload=lanes[1], canonical_cache=canonical_cache
        )
    derived_meshes: list[tuple[dict[str, Any], int, tuple[dict[str, Any] | None, dict[str, Any] | None]]] = []
    for target_rotor_angle_mech_deg, loaded, noload in derived:
        check_mesh_worker_cancelled()
        rotation_started = time.perf_counter()
        derived_artifact = _rotate_gmsh_artifact_for_config(
            artifact,
            config,
            float(target_rotor_angle_mech_deg),
        )
        rotation_ms = int((time.perf_counter() - rotation_started) * 1000.0)
        solve_profile.record("mesh worker: rotate to a matching position", rotation_ms / 1000.0)
        with solve_profile.span("mesh worker: evidence hashes"):
            derived_evidence = _solve_mesh_evidence_pair(
                derived_artifact, loaded=loaded, noload=noload, canonical_cache=canonical_cache
            )
        derived_meshes.append((derived_artifact, rotation_ms, derived_evidence))
    solve_profile.record(
        "mesh worker: one group, total", time.perf_counter() - worker_started, derived=len(derived_meshes)
    )
    return {
        "artifact": artifact,
        "generation_time_ms": generation_time_ms,
        "evidence": evidence,
        "derived": derived_meshes,
    }


def _prepare_packed_mesh_group_in_subprocess(
    config_payload: dict[str, Any],
    rotor_angle_mech_deg: float,
    lanes: tuple[bool, bool],
    derived: list[tuple[float, bool, bool]],
    cached_artifact: PackedSolveMesh | None = None,
    *,
    magnetomesh_threads: int = 0,
    reuse_solutions: bool = False,
) -> dict[str, Any]:
    """Build a mesh group as ``_prepare_gmsh_mesh_group_in_subprocess`` does, and return it packed.

    Each mesh comes back as the text its loaded solve reads, plus the text of
    its zero-current copy where a no-load solve will read one. The checks a
    solve makes on its mesh, and the comparison that decides whether a congruent
    position can reuse the base solve (``reuse_solutions``), are made here too.
    """

    canonical_cache: CanonicalTextCache = {}
    group = _prepare_gmsh_mesh_group_in_subprocess(
        config_payload,
        rotor_angle_mech_deg,
        lanes,
        derived,
        cached_artifact.unpack() if cached_artifact is not None else None,
        magnetomesh_threads=magnetomesh_threads,
        canonical_cache=canonical_cache,
    )
    config = MotorConfig.model_validate(config_payload)
    noload_config = _config_with_phase_current(config, 0.0)
    base = group["artifact"]

    def packed(
        artifact: dict[str, Any], *, loaded_solve: bool, noload_solve: bool
    ) -> tuple[PackedSolveMesh, PackedSolveMesh | None]:
        check_mesh_worker_cancelled()
        if loaded_solve:
            _validate_non_spm_imported_physics_artifact(config, artifact)
        zero_current = None
        if noload_solve:
            zeroed = _zero_current_solve_mesh_artifact(artifact)
            _validate_non_spm_imported_physics_artifact(noload_config, zeroed)
            zero_current = PackedSolveMesh.pack(zeroed, canonical_cache)
        return PackedSolveMesh.pack(artifact, canonical_cache), zero_current

    with solve_profile.span("mesh worker: write the solver's mesh text"):
        base_mesh, base_noload = packed(base, loaded_solve=lanes[0], noload_solve=lanes[1])
        packed_derived = []
        for (_angle, loaded, noload), (artifact, rotation_ms, evidence) in zip(derived, group["derived"], strict=True):
            currents_match = (
                reuse_solutions and lanes[0] and loaded and slot_current_pattern_matches(base, artifact)
            )
            mesh, noload_mesh = packed(
                artifact,
                loaded_solve=loaded and not currents_match,
                noload_solve=noload and not (reuse_solutions and lanes[1]),
            )
            packed_derived.append((mesh, rotation_ms, evidence, noload_mesh, currents_match))
    return {
        "artifact": base_mesh,
        "generation_time_ms": group["generation_time_ms"],
        "evidence": group["evidence"],
        "noload_artifact": base_noload,
        "derived": packed_derived,
    }


def _prepare_magnetomesh_group_in_thread(
    config: MotorConfig,
    rotor_angle_mech_deg: float,
    lanes: tuple[bool, bool],
    derived: list[tuple[float, bool, bool]],
    cached_artifact: dict[str, Any] | None = None,
    *,
    mesh_threads: int = 1,
    stopped: threading.Event | None = None,
) -> dict[str, Any]:
    """Build one magnetomesh group in a worker thread, where worker processes are off.

    MagnetoMesh uses a thread-local recorder and releases the Python GIL during
    the native Rust call, so the meshing itself runs in parallel. Rotating the
    congruent meshes and hashing every mesh's evidence is Python that holds the
    GIL, and it outweighs the meshing, so worker processes are used when allowed.
    ``stopped`` ends the group between two meshes once its solve is over.
    """

    def check_stopped() -> None:
        if stopped is not None and stopped.is_set():
            raise SolveCancelledError("Solve cancelled before this mesh group was finished.")

    check_stopped()
    worker_started = time.perf_counter()
    started = time.perf_counter()
    if cached_artifact is None:
        with solve_profile.span("mesh worker: build base mesh"):
            mesh_preview = run_gmsh_mesh_preview(
                config,
                rotor_angle_deg=rotor_angle_mech_deg,
                magnetomesh_threads=mesh_threads,
            )
            artifact = mesh_preview.get("solve_mesh_artifact")
            if not isinstance(artifact, dict):
                raise ValueError("MagnetoMesh preview did not include a solve mesh artifact")
            generation_time_ms = int(mesh_preview.get("generation_time_ms", 0) or 0)
    else:
        with solve_profile.span("mesh worker: re-bake cached mesh"):
            artifact = _rebake_gmsh_artifact_for_config(cached_artifact, config)
        generation_time_ms = int((time.perf_counter() - started) * 1000.0)
    canonical_cache: dict[int, tuple[Any, str]] = {}
    with solve_profile.span("mesh worker: evidence hashes"):
        evidence = _solve_mesh_evidence_pair(
            artifact, loaded=lanes[0], noload=lanes[1], canonical_cache=canonical_cache
        )
    derived_meshes: list[tuple[dict[str, Any], int, tuple[dict[str, Any] | None, dict[str, Any] | None]]] = []
    for target_rotor_angle_mech_deg, loaded, noload in derived:
        check_stopped()
        rotation_started = time.perf_counter()
        derived_artifact = _rotate_gmsh_artifact_for_config(
            artifact,
            config,
            float(target_rotor_angle_mech_deg),
        )
        rotation_ms = int((time.perf_counter() - rotation_started) * 1000.0)
        solve_profile.record("mesh worker: rotate to a matching position", rotation_ms / 1000.0)
        with solve_profile.span("mesh worker: evidence hashes"):
            derived_evidence = _solve_mesh_evidence_pair(
                derived_artifact, loaded=loaded, noload=noload, canonical_cache=canonical_cache
            )
        derived_meshes.append((derived_artifact, rotation_ms, derived_evidence))
    solve_profile.record(
        "mesh worker: one group, total", time.perf_counter() - worker_started, derived=len(derived_meshes)
    )
    return {
        "artifact": artifact,
        "generation_time_ms": generation_time_ms,
        "evidence": evidence,
        "derived": derived_meshes,
    }


def _peak_tooth_flux_density(results: dict[str, Any]) -> float | None:
    """The peak in the teeth, or None for a drawing without separate teeth.

    Magneto2D reports 0 for a region without elements. A stator that carries flux
    has some in its teeth, so 0 beside a yoke value means there are no tooth elements.
    """

    teeth = float(results["peak_b_tooth_t"])
    return None if teeth == 0.0 and float(results["peak_b_yoke_t"]) > 0.0 else teeth


def _config_with_magneto2d_workers(config: MotorConfig, workers: int) -> MotorConfig:
    cloned = config.model_copy(deep=True)
    if cloned.solve_params is not None:
        cloned.solve_params.magneto2d_workers = max(1, int(workers))
    return cloned


def _config_with_gmsh_remesh_per_step(config: MotorConfig) -> MotorConfig:
    solve_params = config.solve_params
    if solve_params is None:
        return config
    topology = str(getattr(config, "topology", "") or "").upper()
    mesh_source = getattr(solve_params, "mesh_source", "native")
    mesher = getattr(solve_params, "mesher", "magnetomesh")
    rotor_rotation_model = getattr(solve_params, "rotor_rotation_model", "fixed_mesh")
    if (
        topology == "SPM"
        or mesh_source != "native"
        or mesher not in {"gmsh", "triangle", "magnetomesh"}
        or rotor_rotation_model == "remesh_per_step"
    ):
        return config

    cloned = config.model_copy(deep=True)
    if cloned.solve_params is not None:
        cloned.solve_params.rotor_rotation_model = "remesh_per_step"
    return cloned


def _per_angle_parallel_workers(producer: _MeshProducer, total_jobs: int) -> int:
    requested = _env_positive_int("COILEM_MAGNETO2D_PER_ANGLE_WORKERS")
    if requested is None or requested <= 1 or total_jobs <= 1:
        return 1
    # Gmsh remesh artifacts are safe to solve in parallel once generated.
    # FEMM/pyFEMM automation is process-global and stays serial here.
    if producer.source != "gmsh":
        return 1
    return min(requested, total_jobs)


def _per_angle_subprocess_workers(parallel_workers: int) -> int:
    requested = _env_positive_int("COILEM_MAGNETO2D_PER_ANGLE_SOLVER_WORKERS")
    if requested is not None:
        return requested
    # The outer Python pool supplies angle-level parallelism. Keep each Rust
    # single-angle subprocess to one worker by default to avoid 8 x 8 thread
    # oversubscription on D8-class instances.
    return 1 if parallel_workers > 1 else (_env_positive_int("COILEM_MAGNETO2D_WORKERS") or 1)


def _imported_mesh_batch_enabled(producer: _MeshProducer, total_jobs: int) -> bool:
    if total_jobs <= 1 or producer.source != "gmsh":
        return False
    # Gmsh imported meshes are process-safe, so batch by default and keep the
    # env var as an escape hatch for single-angle debugging.
    explicit = _env_bool("COILEM_MAGNETO2D_BATCH_IMPORTED_MESH")
    if explicit is not None:
        return explicit
    return True


def _gmsh_imported_mesh_pipeline_enabled(producer: _MeshProducer, total_jobs: int) -> bool:
    if total_jobs <= 1 or producer.source != "gmsh":
        return False
    explicit = _env_bool("COILEM_MAGNETO2D_GMSH_PIPELINE")
    if explicit is not None:
        return explicit
    if _env_bool("COILEM_MAGNETO2D_BATCH_IMPORTED_MESH") is True:
        return False
    return True


def _wait_for_mesh_capacity(futures, workers, check_cancelled):
    """Bound the meshes that wait for a solve while completed reports await reduction."""
    pending = {future for future in futures if not future.done()}
    while len(pending) >= workers:
        if check_cancelled is not None:
            check_cancelled()
        _, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)


def _mesh_groups_as_solved(
    jobs: Iterable[dict[str, Any]],
    submit: Callable[[dict[str, Any]], Future[dict[str, Any]]],
    solve_futures: Iterable[Future[Any]],
    limit: int,
    check_cancelled: Callable[[], None] | None,
    undrawn: Callable[[], tuple[int, Iterable[Future[Any]]]] = lambda: (0, ()),
) -> Iterator[tuple[dict[str, Any], Future[dict[str, Any]]]]:
    """Yield ``(job, mesh future)`` as meshes finish, building new ones only while fewer than ``limit`` solves wait.

    Meshes can be built faster than they are solved, and on a very fine mesh those waiting would fill the memory. The
    same goes for solved positions that wait for their picture: ``undrawn`` gives their number and the running jobs.
    """
    waiting = deque(jobs)
    building: dict[Future[dict[str, Any]], dict[str, Any]] = {}
    while waiting or building:
        if check_cancelled is not None:
            check_cancelled()
        unsolved = [future for future in solve_futures if not future.done()]
        undrawn_count, drawing = undrawn()
        while waiting and len(building) < limit and len(unsolved) < limit and undrawn_count < limit:
            job = waiting.popleft()
            building[submit(job)] = job
        completed, _ = wait(building or unsolved or drawing, timeout=0.1, return_when=FIRST_COMPLETED)
        for future in completed:
            if future in building:
                yield building.pop(future), future


def _gmsh_pipeline_worker_count(
    env_name: str,
    total_jobs: int,
    *,
    default: int = 8,
    uses_process_pool: bool = False,
) -> int:
    if uses_process_pool and not _gmsh_mesh_process_pool_enabled():
        return 1
    requested = _env_positive_int(env_name)
    host_cpus = os.cpu_count() or default
    workers = requested if requested is not None else min(default, host_cpus)
    return max(1, min(int(workers), max(1, int(total_jobs))))


def _live_field_preview_frame_limit() -> int:
    return _env_positive_int("COILEM_MAGNETO2D_LIVE_FIELD_PREVIEW_FRAMES") or 6


def _should_stream_live_field_frame(index: int, total_positions: int) -> bool:
    limit = max(1, _live_field_preview_frame_limit())
    if total_positions <= limit:
        return True
    if index <= 0 or index >= total_positions - 1:
        return True
    denominator = max(1, limit - 1)
    stride = max(1, (max(1, total_positions - 1) + denominator - 1) // denominator)
    return index % stride == 0


def _live_field_frame_solver_detail(idx: int, positions: int, torque_nm: float | None) -> dict[str, Any]:
    """Which position a field picture belongs to, and its torque: a view shows the two together."""

    return {
        "stream_field_line_frame": True,
        "field_position": idx + 1,
        "field_positions": positions,
        **({} if torque_nm is None else {"field_torque_Nm": torque_nm}),
    }


def _stored_field_frame_reference(frame: dict[str, Any] | None) -> dict[str, Any] | None:
    """The name of a stored field picture, or None when it was not stored."""

    names = {key: frame[key] for key in ("field_frame_artifact", "full_field_frame_artifact") if frame and frame.get(key)}
    return {"angle_deg": frame.get("angle_deg"), **names} if frame and names else None


# While meshes are still being built, only so many field pictures are drawn at once. That is enough to follow the sweep,
# and the mesh workers and the picture workers together would need more memory.
FRAMES_WHILE_MESHING = 2

# Threads that sample the reports of a run without pictures. It is short work in this process, so more would only wait.
SAMPLING_THREADS = 2

# The longest that solves wait for the first field picture. It takes well under a second when a processor core is free.
FIRST_PICTURE_WAIT_S = 3.0


class _FirstPictureTurn:
    """Keeps the core of the first solved position free for its field picture.

    Every core is busy during a solve, and the picture that someone waits for would take several times as long. Solves
    that are running go on. One that would start now waits until the picture is drawn.
    """

    def __init__(self, wanted: bool) -> None:
        self._wanted, self._lock, self._over = wanted, threading.Lock(), threading.Event()
        self._over.set()

    def position_solved(self) -> None:
        with self._lock:
            if self._wanted:
                self._wanted = False
                self._over.clear()

    def wait(self) -> None:
        if not self._over.wait(FIRST_PICTURE_WAIT_S):
            self._over.set()

    def end(self, _picture: object = None) -> None:
        with self._lock:
            self._wanted = False
            self._over.set()


def _field_worker_ready() -> None:
    """The first job of a field worker: starting it takes longer than drawing a picture, so it starts with the sweep."""


def _field_preview_worker_count(total_frames: int, solve_workers: int) -> int:
    if not _field_frame_process_pool_enabled():
        return 1
    requested = _env_positive_int("COILEM_MAGNETO2D_FIELD_PREVIEW_WORKERS")
    default = max(1, int(solve_workers))
    workers = requested if requested is not None else default
    return max(1, min(int(workers), 8, os.cpu_count() or 1, max(1, int(total_frames))))


def _slim_result_field_frame(frame_payload: dict[str, Any]) -> dict[str, Any]:
    result_frame = _slim_captured_field_frame(frame_payload)
    noload_plot = frame_payload.get("noload_plot")
    if isinstance(noload_plot, dict):
        result_frame["noload_plot"] = _slim_captured_field_frame(noload_plot)
    return result_frame


def _validated_steel_flux_density_rms(value: Any) -> dict[str, float | None] | None:
    """Return a sweep report's precomputed steel RMS, or None to recompute it."""

    if not isinstance(value, dict):
        return None
    result: dict[str, float | None] = {}
    for bucket in ("teeth", "yoke"):
        item = value.get(bucket)
        if item is None:
            result[bucket] = None
        elif isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item) and item >= 0:
            result[bucket] = float(item)
        else:
            return None
    return result if result["teeth"] is not None or result["yoke"] is not None else None


def _iron_loss_record(
    config: MotorConfig,
    samples: list[StatorFieldSample | None],
    angles_elec_deg: list[float],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Iron loss for the sweep report, and its density on the first frame.

    It is an extra result, so it never fails a solve.
    """

    if config.solve_options is not None and not config.solve_options.losses_efficiency:
        return None, None
    try:
        record, density = estimate_iron_loss_and_density(config, samples, angles_elec_deg)
        return record.model_dump(mode="json"), density
    except Exception as exc:  # noqa: BLE001 - any failure becomes an "unavailable" status
        return {
            "status": "unavailable",
            "status_reason": f"Iron loss could not be computed: {type(exc).__name__}.",
            "steel": config.materials.stator_steel if config.materials else "",
            "validated_max_frequency_Hz": 1000.0,
            "validated_max_flux_density_T": 1.5,
        }, None


def _slot_field_record(
    config: MotorConfig,
    samples: list[StatorFieldSample | None],
    angles_elec_deg: list[float],
) -> dict[str, Any] | None:
    """The alternating field in the coil sides for the sweep report. Like iron loss, it never fails a solve."""

    if config.solve_options is not None and not config.solve_options.losses_efficiency:
        return None
    try:
        harmonics = slot_field_harmonics(samples, angles_elec_deg)
    except ValueError:
        return None
    return harmonics.model_dump(mode="json") if harmonics is not None else None


def _winding_ac_loss(config: MotorConfig, slot_field: Any, angles_elec_deg: list[float]) -> WindingAcLoss | None:
    """AC winding loss at the solved operating point, or None without a winding resistance."""

    try:
        winding = winding_resistance(config)
    except (ValueError, KeyError):
        return None
    try:
        harmonics = SlotFieldHarmonics.model_validate(slot_field) if slot_field is not None else None
    except ValueError:
        harmonics = None
    return winding_ac_loss_record(config, winding, harmonics, whole_cycle=covers_electrical_cycle(angles_elec_deg))


def _iron_loss_density(density: Any, field_line_plot: Any) -> IronLossDensity | None:
    """The iron-loss density spread over the result's field_line_plot mesh."""

    if field_line_plot is None:
        return None
    spread = iron_loss_density_on_plot(density, field_line_plot.triangles, field_line_plot.regions)
    if spread is None:
        return None
    values, maximum = spread
    parts = {
        key: iron_loss_density_on_plot(density, field_line_plot.triangles, field_line_plot.regions, key=key)
        for key in ("hysteresis_w_per_kg", "eddy_w_per_kg")
    }
    return IronLossDensity(
        element_w_per_kg=values,
        max_w_per_kg=maximum,
        element_hysteresis_w_per_kg=parts["hysteresis_w_per_kg"][0] if parts["hysteresis_w_per_kg"] else None,
        element_eddy_w_per_kg=parts["eddy_w_per_kg"][0] if parts["eddy_w_per_kg"] else None,
    )


def _frame_angle_deg(frame: Any) -> float:
    value = frame.get("angle_deg") if isinstance(frame, dict) else getattr(frame, "angle_deg", None)
    return float(value) if isinstance(value, (int, float)) else float("nan")


def _validated_iron_loss(value: Any) -> IronLoss | None:
    """Return a sweep report's iron-loss record, or None when absent or malformed."""

    if not isinstance(value, dict):
        return None
    try:
        return IronLoss.model_validate(value)
    except ValueError:
        return None


def _validated_magnet_reverse_field(value: Any) -> MagnetReverseFieldRecord | None:
    """The run's reverse-field record, or None for a run that has none, such as one solved before it existed."""

    try:
        return MagnetReverseFieldRecord.model_validate(value) if value is not None else None
    except ValueError:
        return None


@dataclass(frozen=True)
class _FieldFrameReportSource:
    """A completed native report, optionally transformed to a congruent angle."""

    path: str
    congruence: tuple[int, int, float, float] | None = None


def _read_field_frame_report(source: dict[str, Any] | _FieldFrameReportSource) -> dict[str, Any]:
    if isinstance(source, dict):
        return source
    check_process_worker_cancelled()
    report = fast_json.loads(Path(source.path).read_bytes())
    if not isinstance(report, dict):
        raise ValueError("Field-frame report must be a JSON object")
    if source.congruence is not None:
        slots, pitches, mechanical_delta, electrical_delta = source.congruence
        report = derive_congruent_solve_report(
            report,
            slot_count=slots,
            n_slot_pitches=pitches,
            rotation_delta_deg=mechanical_delta,
            elec_delta_deg=electrical_delta,
        )
    return report


def _build_field_line_frame_from_sources_in_subprocess(
    idx: int,
    loaded_source: dict[str, Any] | _FieldFrameReportSource,
    angle_elec_deg: float,
    noload_source: dict[str, Any] | _FieldFrameReportSource | None,
    solve_cache_dir_text: str | None,
    include_live_frame: bool,
    capture_stator_field: bool = False,
    capture_slot_field: bool = False,
    capture_magnet_field: bool = False,
):
    with solve_profile.span("frame worker: read solver reports"):
        loaded_report = _read_field_frame_report(loaded_source)
        noload_report = _read_field_frame_report(noload_source) if noload_source is not None else None
    return _build_field_line_frame_in_subprocess(
        idx,
        loaded_report,
        angle_elec_deg,
        noload_report,
        solve_cache_dir_text,
        include_live_frame,
        capture_stator_field,
        capture_slot_field,
        capture_magnet_field,
    )


def _sample_loss_fields(
    idx: int, report: dict[str, Any], capture_stator_field: bool, capture_slot_field: bool,
) -> tuple[int, None, None, None, StatorFieldSample | None, StatorFieldSample | None, None]:
    """What the losses need from one position, in the form of a drawn frame without its picture or its magnets."""

    with solve_profile.span("frame worker: flux statistics and iron-loss sample"):
        field = element_flux_density(report)
        stator_sample = stator_field_sample(field) if field is not None and capture_stator_field else None
        slot_sample = slot_field_sample(field) if field is not None and capture_slot_field else None
    return idx, None, None, None, stator_sample, slot_sample, None


def _draw_first_field_frame(
    loaded_source: dict[str, Any] | _FieldFrameReportSource, angle_elec_deg: float, solve_cache_dir_text: str,
) -> dict[str, Any] | None:
    """Draw the first solved position for a running solve, and only that: its loaded field, stored without compression."""

    check_process_worker_cancelled()
    with solve_profile.span("frame worker: first picture"):
        frame = _field_line_frame_from_report(_read_field_frame_report(loaded_source), angle_elec_deg, None)
        if frame is None:
            return None
        named = field_artifacts.write_first_field_frame(_field_line_frame_json(frame), Path(solve_cache_dir_text), angle_elec_deg)
    solve_profile.mark("first picture finished")
    return named


def _build_field_line_frame_from_report_files_in_subprocess(
    idx: int,
    loaded_report_path: str,
    angle_elec_deg: float,
    noload_report_path: str | None,
    solve_cache_dir_text: str | None,
    include_live_frame: bool,
    capture_stator_field: bool = False,
    capture_slot_field: bool = False,
    capture_magnet_field: bool = False,
):
    return _build_field_line_frame_from_sources_in_subprocess(
        idx,
        _FieldFrameReportSource(loaded_report_path),
        angle_elec_deg,
        _FieldFrameReportSource(noload_report_path) if noload_report_path is not None else None,
        solve_cache_dir_text,
        include_live_frame,
        capture_stator_field,
        capture_slot_field,
        capture_magnet_field,
    )


def _build_field_line_frame_in_subprocess(
    idx: int,
    loaded_report: dict[str, Any],
    angle_elec_deg: float,
    noload_report: dict[str, Any] | None,
    solve_cache_dir_text: str | None,
    include_live_frame: bool,
    capture_stator_field: bool = False,
    capture_slot_field: bool = False,
    capture_magnet_field: bool = False,
) -> tuple[
    int,
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
    StatorFieldSample | None,
    StatorFieldSample | None,
    demag_screening.MagnetFieldSample | None,
]:
    check_process_worker_cancelled()
    with solve_profile.span("frame worker: build frame from reports"):
        frame = _field_line_frame_from_report(loaded_report, angle_elec_deg, noload_report)
    if frame is None:
        return idx, None, None, None, None, None, None

    with solve_profile.span("frame worker: encode and write frame"):
        attached = _attach_field_frame_artifacts(
            [frame],
            solve_cache_dir_text,
            start_idx=idx,
        )
    if attached:
        frame_payload = attached[0].model_dump(mode="json")
    else:
        frame_payload = _field_line_frame_json(frame)
    live_frame = _slim_progress_field_frame(frame_payload) if include_live_frame else None
    # Accumulate steel |B| here, while the full frame is in memory. Computing
    # it afterwards re-read and re-parsed all ~11 MB frames serially (~6.7 s
    # for a 48-position IPM run).
    steel_accumulator = new_steel_flux_density_rms_accumulator()
    with solve_profile.span("frame worker: flux statistics and iron-loss sample"):
        sector_tiling = (frame.get("mesh_info") or {}).get("sector_tiling")
        update_steel_flux_density_rms_accumulator(
            steel_accumulator,
            frame_payload,
            # A sector solve's frame is its sector followed by identical copies.
            element_count=int(sector_tiling["triangles"]) if isinstance(sector_tiling, dict) else None,
        )
        # The stator part of the field is what iron loss needs from each position.
        stator_sample = stator_field_sample(frame_payload) if capture_stator_field else None
        slot_sample = slot_field_sample(frame_payload) if capture_slot_field else None
        magnet_sample = demag_screening.magnet_field_sample(frame) if capture_magnet_field else None
    solve_profile.mark("frame finished")
    check_process_worker_cancelled()
    return idx, _slim_result_field_frame(frame_payload), live_frame, steel_accumulator, stator_sample, slot_sample, magnet_sample


def _solve_with_per_angle_producer_meshes(
    config: MotorConfig,
    producer: _MeshProducer,
    *,
    solve_cache_dir: Path | None,
    on_progress=None,
    clockwise_positive: bool = False,
    check_cancelled: Callable[[], None] | None = None,
    compact_report: bool = False,
    loss_fields: bool = False,
    keep_meshes: bool = True,
    max_positions: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Shared per-angle remesh sweep for imported-mesh producers (FEMM/Gmsh).

    Preserves the report JSON shape, progress-callback positional args, cache
    file layout, and artifact-prefix patterns of the previous per-producer
    helpers — see the original implementations for the rationale behind each
    of those.
    """
    solve_params = config.solve_params
    if solve_params is None:
        raise ValueError("magneto2d solve requires solve_params")
    excitation_config = (
        _clockwise_excitation_config(config)
        if clockwise_positive
        else config
    )
    opts = config.solve_options or SolveOptionsConfig()
    if not opts.torque_sweep and not opts.losses_efficiency:
        excitation_config = _config_with_phase_current(excitation_config, 0.0)
    angles_elec_deg = estimate_magneto2d_sweep_angle_grid(config)
    pole_pairs = max(1, config.rotor.pole_count // 2)

    def solver_rotor_angle_mech_deg(ui_angle_elec_deg: float) -> float:
        """Map the public sweep convention onto Magneto2D's native frame.

        coilEM presents increasing electrical and mechanical angles as
        clockwise. Magneto2D and the geometry kernel remain conventional
        counterclockwise-positive, so launch-surface jobs cross the boundary
        with the opposite sign. The signed mechanical angle also flows into
        Gmsh's winding-current bake, which keeps the synchronous stator phase
        aligned with the rotor instead of visually counter-rotating the field.
        """

        direction = -1.0 if clockwise_positive else 1.0
        return direction * float(ui_angle_elec_deg) / pole_pairs

    no_load_angles_elec_deg = (
        _full_cycle_back_emf_angle_grid(config, angles_elec_deg)
        if opts.back_emf or opts.thd_analysis
        else []
    )
    # Cogging gets its own grid, one cogging period (#185): the Back-EMF grid
    # is too coarse for it. Positions both grids share are solved once.
    cogging_angles_elec_deg = _cogging_angle_grid(config) if opts.cogging_torque else []
    # The field solves are independent, but a shared material mesh cannot
    # measure independent endpoint remeshing noise.
    sliding = producer.source == "gmsh" and uses_sliding_airgap(config)
    cogging_endpoints_independent = not sliding
    run_no_load = bool(no_load_angles_elec_deg)
    no_load_stage = "noload_sweep" if run_no_load else "magneto2d_cogging"
    no_load_timing_label = "No-load field solve" if run_no_load else "Cogging field solve"
    no_load_solve_kind = "no_load" if run_no_load else "cogging"
    include_no_load_field_frames = bool(
        getattr(solve_params, "stream_noload_field_lines", False)
    )
    # Every no-load solve: the Back-EMF grid, plus loaded positions it misses
    # (Preview, #58), which are solved only for their PM-only playback frames.
    # Only the grid feeds the Back-EMF waveform, THD and mesh evidence.
    no_load_solve_angles = [
        *no_load_angles_elec_deg,
        *(
            no_load_field_frame_angles(angles_elec_deg, no_load_angles_elec_deg)
            if (opts.back_emf or opts.thd_analysis) and include_no_load_field_frames
            else []
        ),
    ]
    back_emf_solve_keys = {_per_angle_grid_key(angle) for angle in no_load_solve_angles}
    cogging_only_angles = [
        angle for angle in cogging_angles_elec_deg
        if _per_angle_grid_key(angle) not in back_emf_solve_keys
    ]
    no_load_solve_angles.extend(cogging_only_angles)
    draws_cogging_positions = bool(cogging_angles_elec_deg) and len(angles_elec_deg) < 2 and not (
        opts.torque_sweep or opts.back_emf or opts.thd_analysis or opts.losses_efficiency
    )
    run_no_load_solves = bool(no_load_solve_angles)
    no_load_angle_keys = {_per_angle_grid_key(angle) for angle in no_load_solve_angles}
    loaded_angle_keys = {_per_angle_grid_key(angle) for angle in angles_elec_deg}
    no_load_only_angles = [
        angle for angle in (*no_load_angles_elec_deg, *cogging_only_angles)
        if _per_angle_grid_key(angle) not in loaded_angle_keys
    ]
    loaded_mesh_evidence_by_key: dict[int, dict[str, Any]] = {}
    noload_mesh_evidence_by_key: dict[int, dict[str, Any]] = {}

    def record_solve_meshes(
        angle_elec_deg: float,
        solve_mesh_artifact: dict[str, Any],
        *,
        loaded: bool,
        noload: bool,
        evidence: tuple[dict[str, Any] | None, dict[str, Any] | None] | None = None,
    ) -> None:
        angle_key = _per_angle_grid_key(angle_elec_deg)
        # A mesh worker passes the evidence it built for these same lanes.
        loaded_evidence, noload_evidence = (
            evidence
            if evidence is not None
            else _solve_mesh_evidence_pair(solve_mesh_artifact, loaded=loaded, noload=noload)
        )
        if loaded:
            loaded_mesh_evidence_by_key[angle_key] = loaded_evidence
            # Always the first position's mesh, so that the result does not depend on which mesh is ready first.
            if reverse_field is not None and reverse_field.needs_mesh and angle_key == _per_angle_grid_key(angles_elec_deg[0]):
                reverse_field.use_mesh(unpacked(solve_mesh_artifact), solver_rotor_angle_mech_deg(angle_elec_deg))
        if noload:
            noload_mesh_evidence_by_key[angle_key] = noload_evidence

    def attach_solve_mesh_evidence(sweep_report: dict[str, Any]) -> None:
        sweep_report["comparison_mesh_evidence"] = {
            "schema_version": "openem.magneto2d_mesh_execution_evidence/v1",
            "loaded": [
                loaded_mesh_evidence_by_key[_per_angle_grid_key(angle)]
                for angle in angles_elec_deg
            ],
            "noload": [
                noload_mesh_evidence_by_key[_per_angle_grid_key(angle)]
                for angle in no_load_angles_elec_deg
            ],
        }

    def attach_magnet_reverse_field(sweep_report: dict[str, Any], undrawn: list[dict[str, Any]] | None = None) -> None:
        """Add how hard the run pushes its magnets. ``undrawn`` are the reports of a path that has not drawn its positions yet."""

        if reverse_field is None:
            return
        for angle_elec_deg, report in zip(angles_elec_deg, undrawn, strict=True) if undrawn else ():
            frame = _field_line_frame_from_report(report, float(angle_elec_deg), None)
            reverse_field.add(demag_screening.magnet_field_sample(frame or {}), solver_rotor_angle_mech_deg(float(angle_elec_deg)))
        sweep_report["magnet_reverse_field"] = reverse_field.record(
            whole_cycle=covers_electrical_cycle([float(angle) for angle in angles_elec_deg])).model_dump(mode="json")

    def attach_cogging_sweep(sweep_report: dict[str, Any]) -> None:
        # The aggregate's cogging series come from the Back-EMF grid; a
        # cogging run replaces them with its own period.
        if not cogging_angles_elec_deg:
            return
        sweep_report["sweep"].update(
            _cogging_sweep_series(
                [no_load_reports_by_key[_per_angle_grid_key(angle)] for angle in cogging_angles_elec_deg],
                cogging_angles_elec_deg,
                independent_endpoints=cogging_endpoints_independent,
            )
        )
        sweep_report["comparison_mesh_evidence"]["cogging"] = [
            noload_mesh_evidence_by_key[_per_angle_grid_key(angle)]
            for angle in cogging_angles_elec_deg
        ]
        # A cogging-only run has no loaded sweep and no Back-EMF grid, so its
        # one loaded position was the only field frame and the Field view had
        # nothing to play (#241). Its cogging solves are PM-only fields at
        # every position: store those as the run's frames.
        if not draws_cogging_positions:
            return
        cogging_reports = [no_load_reports_by_key[_per_angle_grid_key(angle)] for angle in cogging_angles_elec_deg]
        if compact_report:
            # Nothing plays this run. Its frames would only give the steel's RMS flux density, and on a very fine mesh
            # all of them together need 10 GB, so they are read one at a time.
            steel_accumulator = new_steel_flux_density_rms_accumulator()
            for report, angle in zip(cogging_reports, cogging_angles_elec_deg, strict=True):
                for frame in _field_line_frames_from_reports([report], [angle], include_noload_plot=False):
                    update_steel_flux_density_rms_accumulator(steel_accumulator, frame)
            sweep_report["steel_flux_density_rms"] = finalize_steel_flux_density_rms(steel_accumulator)
            return
        cogging_frames = _field_line_frames_from_reports(
            cogging_reports, cogging_angles_elec_deg, include_noload_plot=False
        )
        if len(cogging_frames) == len(cogging_angles_elec_deg):
            sweep_report["field_line_frames"] = cogging_frames

    def attach_losses(sweep_report: dict[str, Any], stator: list[StatorFieldSample | None], slots: list[StatorFieldSample | None]) -> None:
        angles = [float(angle) for angle in angles_elec_deg]
        iron_loss, density = _iron_loss_record(config, stator, angles)
        if iron_loss is not None:
            sweep_report["iron_loss"], sweep_report["iron_loss_density"] = iron_loss, density
        slot_field = _slot_field_record(config, slots, angles)
        if slot_field is not None:
            sweep_report["slot_field_harmonics"] = slot_field

    loaded_reports: list[dict[str, Any]] = []
    no_load_reports_by_key: dict[int, dict[str, Any]] = {}
    mesh_generation_time_ms = 0
    # Progress accounting counts EVERY field solve, not just no-load angles
    # outside the loaded grid. On a full-cycle sweep the no-load grid equals
    # the loaded grid, so the old accounting (len(no_load_only_angles) == 0)
    # froze the UI at N/N+1 for the entire back-EMF phase.
    progress_no_load_count = len(no_load_solve_angles) if run_no_load_solves else 0
    total_progress = len(angles_elec_deg) + progress_no_load_count + 1
    no_load_config = (
        _config_with_phase_current(excitation_config, 0.0)
        if run_no_load_solves
        else None
    )
    compact_qa_report = compact_report or solver_setting("COILEM_MAGNETO2D_COMPACT_QA_REPORT") == "1"
    # The magnets are read from the drawn positions, which a compact run does not have.
    reverse_field = (
        demag_screening.ReverseFieldHistory(config)
        if (opts.torque_sweep or opts.losses_efficiency) and not compact_qa_report
        else None
    )
    raw_artifact_dir = None if compact_qa_report else _magneto2d_raw_cache_dir(solve_cache_dir)
    capture_stator_field = opts.losses_efficiency and iron_loss_unavailable_reason(config, angles_elec_deg) is None
    capture_slot_field = opts.losses_efficiency and covers_electrical_cycle(angles_elec_deg)
    # A compact run draws no frames, which are what the losses are read from. This one samples the reports instead.
    samples_losses = loss_fields and compact_qa_report and opts.losses_efficiency
    summary_cache_dir = _magneto2d_summary_cache_dir(solve_cache_dir)
    completed_steps = 0
    mesh_progress_label = f"{producer.source}_mesh"
    # A running solve draws its curves on the angle axis that the finished ones have.
    torque_curve_grid = _live_curve_grid(angles_elec_deg)
    live_back_emf = _LiveBackEmf(
        no_load_angles_elec_deg, 2.0 * math.pi * float(solve_params.rated_speed_rpm) / 60.0 * pole_pairs
    )

    def emit_timing_delta(
        key: str,
        label: str,
        elapsed_ms: float,
        angle_elec_deg: float | None,
    ) -> None:
        _emit_solver_timing(
            on_progress,
            key,
            label,
            elapsed_ms,
            position=completed_steps,
            total=total_progress,
            angle_elec_deg=angle_elec_deg,
        )

    if _gmsh_imported_mesh_pipeline_enabled(
        producer,
        len(angles_elec_deg) + len(no_load_only_angles),
    ):
        mesh_jobs_by_key: dict[int, dict[str, Any]] = {}
        for idx, angle_elec_deg in enumerate(angles_elec_deg):
            angle_key = _per_angle_grid_key(angle_elec_deg)
            mesh_jobs_by_key[angle_key] = {
                "idx": idx,
                "angle_key": angle_key,
                "angle_elec_deg": float(angle_elec_deg),
                "rotor_angle_mech_deg": solver_rotor_angle_mech_deg(angle_elec_deg),
                "run_loaded": True,
                "run_no_load": False,
                "no_load_progress": False,
            }
        for angle_elec_deg in no_load_solve_angles:
            angle_key = _per_angle_grid_key(angle_elec_deg)
            job = mesh_jobs_by_key.setdefault(
                angle_key,
                {
                    "idx": None,
                    "angle_key": angle_key,
                    "angle_elec_deg": float(angle_elec_deg),
                    "rotor_angle_mech_deg": solver_rotor_angle_mech_deg(angle_elec_deg),
                    "run_loaded": False,
                    "run_no_load": False,
                    "no_load_progress": True,
                },
            )
            job["run_no_load"] = True
            # Every no-load solve emits a progress tick (see total_progress
            # accounting above) so the bar keeps moving through the
            # back-EMF phase instead of stalling on full-cycle grids.
            job["no_load_progress"] = True

        # Preview samples Back-EMF more coarsely than its loaded window (#58).
        # Slot-pitch reuse used to mesh each loaded position at a congruent
        # angle of the full cycle at the loaded step and rotate that mesh to
        # it. A mesh-only job at that angle keeps doing so where the coarser
        # grid no longer has it, so loaded results do not move by mesh noise.
        if (
            producer.source == "gmsh"
            and not config.geometry_reference
            and not sliding
            and gmsh_mesh_reuse_enabled()
            and (opts.back_emf or opts.thd_analysis)
            and len(angles_elec_deg) > 1
            and no_load_field_frame_angles(angles_elec_deg, no_load_angles_elec_deg)
        ):
            for base_angle in full_cycle_congruent_bases(
                angles_elec_deg,
                step_deg=float(angles_elec_deg[1]) - float(angles_elec_deg[0]),
                slot_count=config.stator.slot_count,
                pole_pairs=pole_pairs,
                rotor_angle_mech_deg=solver_rotor_angle_mech_deg,
            ):
                angle_key = _per_angle_grid_key(base_angle)
                mesh_jobs_by_key.setdefault(
                    angle_key,
                    {
                        "idx": None,
                        "angle_key": angle_key,
                        "angle_elec_deg": base_angle,
                        "rotor_angle_mech_deg": solver_rotor_angle_mech_deg(base_angle),
                        "run_loaded": False,
                        "run_no_load": False,
                        "no_load_progress": False,
                    },
                )

        mesh_jobs = [mesh_jobs_by_key[key] for key in sorted(mesh_jobs_by_key)]
        uses_magnetomesh = producer.source == "gmsh" and is_magnetomesh_enabled(config)
        # MagnetoMesh can also mesh in threads, so it stays parallel where
        # worker processes are off; Gmsh then meshes one position at a time.
        uses_magnetomesh_threads = uses_magnetomesh and not _gmsh_mesh_process_pool_enabled()
        producer_workers = _gmsh_pipeline_worker_count(
            "COILEM_MAGNETO2D_GMSH_PRODUCER_WORKERS",
            len(mesh_jobs),
            uses_process_pool=not uses_magnetomesh_threads,
        )
        solve_workers = _gmsh_pipeline_worker_count(
            "COILEM_MAGNETO2D_GMSH_SOLVE_WORKERS",
            len(angles_elec_deg) + len(no_load_solve_angles),
        )
        if max_positions is not None:
            producer_workers = min(producer_workers, max_positions)
            solve_workers = min(solve_workers, max_positions)
        # Triangle rotates one template. Multiple producers duplicate the same
        # template and keep the full mesh for every pose in completed futures.
        triangle_sliding = sliding and config.solve_params.mesher == "triangle"
        if triangle_sliding:
            producer_workers = 1
        # A limited run meshes one position at a time in a worker process too. Built in this process, a mesh and
        # its copies stay Python objects, which take many times the memory of the text a worker sends.
        uses_mesh_workers = producer_workers > 1 or (
            max_positions is not None
            and producer.source == "gmsh"
            and not triangle_sliding
            and len(mesh_jobs) > 1
            and _gmsh_mesh_process_pool_enabled()
        )
        subprocess_workers = _per_angle_subprocess_workers(solve_workers)
        loaded_solve_config = _config_with_magneto2d_workers(
            excitation_config,
            subprocess_workers,
        )
        noload_solve_config = (
            _config_with_magneto2d_workers(no_load_config, subprocess_workers)
            if no_load_config is not None
            else None
        )
        noload_reuse_signature = (
            _noload_reuse_signature(noload_solve_config) if noload_solve_config is not None else None
        )
        config_payload = excitation_config.model_dump(mode="json")
        if excitation_config.solve_params is not None:
            config_payload["solve_params"]["excitation_rotation_convention"] = (
                excitation_config.solve_params.excitation_rotation_convention
            )
        loaded_reports_ordered: list[dict[str, Any] | None] = [None] * len(angles_elec_deg)
        field_report_sources: dict[tuple[str, int], _FieldFrameReportSource] = {}
        solve_futures: dict[
            Future[tuple[str, dict[str, Any], dict[str, Any], float]],
            tuple[str, dict[str, Any]],
        ] = {}
        # The solves whose reports are not taken in yet.
        pending_solves: set[Future[tuple[str, dict[str, Any], dict[str, Any], float]]] = set()
        imported_mesh_checked = False
        pipeline_start = time.perf_counter()
        mesh_done_at = pipeline_start
        loaded_done_at = pipeline_start
        noload_done_at = pipeline_start

        def pipeline_artifact_prefix(lane: str, job: dict[str, Any]) -> str:
            idx = job.get("idx")
            return (
                f"sweep_pos{int(idx):03d}_{lane}"
                if idx is not None
                else f"noload_angle{int(job['angle_key'])}"
            )

        def native_field_report_source(lane: str, job: dict[str, Any]) -> _FieldFrameReportSource | None:
            if raw_artifact_dir is None:
                return None
            path = raw_artifact_dir / f"{pipeline_artifact_prefix(lane, job)}_report.json"
            # The adapter publishes this file before its solve future completes.
            # Unpersisted and injected reports keep the in-memory fallback.
            return _FieldFrameReportSource(str(path.resolve())) if path.is_file() else None

        def is_drawn(lane: Literal["loaded", "noload"], job: dict[str, Any]) -> bool:
            """Whether a compact run uses this solve's field picture.

            It draws its first loaded position, as the native batch does, which a rotation of this solve can give.
            A cogging-only run also reads the steel's flux density at every cogging position.
            """
            if lane == "noload":
                return draws_cogging_positions
            derived = derived_jobs_by_base_key.get(int(job["angle_key"]), [])
            return any(member["idx"] == 0 for member in (job, *(entry for entry, _ in derived)))

        def run_pipeline_solve(
            lane: Literal["loaded", "noload"],
            job: dict[str, Any],
            solve_mesh_artifact: dict[str, Any] | PackedSolveMesh,
        ) -> tuple[str, dict[str, Any], dict[str, Any], float]:
            solve_config = loaded_solve_config if lane == "loaded" else noload_solve_config
            if solve_config is None:
                raise ValueError("No-load solve job was queued without a no-load config")
            reuse_key = None
            # Only solves that keep no solve files reuse: a run that keeps its
            # files (the app's) needs every no-load report on disk for playback.
            if lane == "noload" and raw_artifact_dir is None and cache_scope is not None and noload_reuse_signature is not None:
                reuse_key = (cache_scope, int(job["angle_key"]), noload_reuse_signature)
                reused = _noload_report_cache_get(reuse_key)
                if reused is not None:
                    solve_profile.mark("no-load solve reused")
                    return lane, job, reused, 0.0
            first_picture_turn.wait()
            solve_started = time.perf_counter()
            solve_profile.mark("solve started")
            artifact_prefix = pipeline_artifact_prefix(lane, job)
            report = run_magneto2d_report(
                solve_config.model_copy(deep=True),
                sweep=False,
                rotor_angle_deg=float(job["rotor_angle_mech_deg"]),
                solve_mesh_artifact=solve_mesh_artifact,
                persist_artifacts_dir=raw_artifact_dir,
                artifact_prefix=artifact_prefix,
            )
            # Reports stay in memory until the sweep ends, and the field picture is nearly all of one:
            # 50 MB at Standard, 150 MB on a very fine mesh. The app's field frames are built from the
            # report files, so only the first position's picture, which the result shows, is read again.
            # A run that samples its losses drops it once the position is sampled.
            if not is_drawn(lane, job) and not (samples_losses and lane == "loaded") and (
                compact_qa_report or (overlap_frames and native_field_report_source(lane, job) is not None)
            ):
                report.pop("field_plot", None)
            solve_profile.record(f"solve ({lane}): one position, total", time.perf_counter() - solve_started)
            solve_profile.mark("solve finished")
            if lane == "loaded":
                first_picture_turn.position_solved()
            if reuse_key is not None:
                _noload_report_cache_store(reuse_key, report)
            return lane, job, report, (time.perf_counter() - solve_started) * 1000.0

        def solve_lanes(job: dict[str, Any]) -> tuple[bool, bool]:
            """Whether a mesh feeds a loaded solve and a no-load solve."""
            return (
                bool(job["run_loaded"]),
                bool(job["run_no_load"]) and noload_solve_config is not None,
            )

        def handle_mesh_ready(
            solve_pool: ThreadPoolExecutor,
            job: dict[str, Any],
            solve_mesh_artifact: dict[str, Any] | PackedSolveMesh,
            generation_time_ms: int,
            *,
            submit_loaded: bool = True,
            submit_no_load: bool = True,
            evidence: tuple[dict[str, Any] | None, dict[str, Any] | None] | None = None,
            noload_artifact: PackedSolveMesh | None = None,
        ) -> None:
            nonlocal mesh_generation_time_ms
            mesh_generation_time_ms += int(generation_time_ms)
            loaded_lane, noload_lane = solve_lanes(job)
            record_solve_meshes(
                float(job["angle_elec_deg"]),
                solve_mesh_artifact,
                loaded=loaded_lane,
                noload=noload_lane,
                evidence=evidence,
            )
            if submit_loaded and bool(job["run_loaded"]):
                loaded_solve_future = solve_pool.submit(
                    run_pipeline_solve,
                    "loaded",
                    job,
                    solve_mesh_artifact,
                )
                solve_futures[loaded_solve_future] = ("loaded", job)
                pending_solves.add(loaded_solve_future)
            if (
                submit_no_load
                and bool(job["run_no_load"])
                and noload_solve_config is not None
            ):
                noload_solve_future = solve_pool.submit(
                    run_pipeline_solve,
                    "noload",
                    job,
                    noload_artifact
                    if noload_artifact is not None
                    else _zero_current_solve_mesh_artifact(unpacked(solve_mesh_artifact)),
                )
                solve_futures[noload_solve_future] = ("noload", job)
                pending_solves.add(noload_solve_future)

        # ── Slot-pitch congruence reuse (Gmsh lane only) ─────────────────
        #
        # Rotor angles that differ by a whole stator slot pitch produce
        # congruent geometry, so one Gmsh mesh serves the whole group via
        # rigid rotation + winding/magnet metadata fixup. Group jobs and
        # only send group bases to the producer; derived members are
        # synthesized in handle_group_mesh_ready.
        derived_jobs_by_base_key: dict[int, list[tuple[dict[str, Any], int]]] = {}
        producer_jobs = mesh_jobs
        # Whole-mesh rotation would also rotate the stationary triangulation.
        if (producer.source == "gmsh" and not config.geometry_reference and not sliding
                and gmsh_mesh_reuse_enabled() and len(mesh_jobs) > 1):
            congruence_groups = slot_congruence_groups(
                mesh_jobs, config.stator.slot_count
            )
            if cogging_angles_elec_deg:
                endpoint_keys = {
                    _per_angle_grid_key(cogging_angles_elec_deg[0]),
                    _per_angle_grid_key(cogging_angles_elec_deg[-1]),
                }
                # A rigidly rotated mesh (and possibly its copied solution)
                # cannot provide an independent remesh-noise measurement.
                cogging_endpoints_independent = not any(
                    endpoint_keys <= {int(group["base"]["angle_key"]), *(int(job["angle_key"]) for job, _ in group["derived"])}
                    for group in congruence_groups
                )
            if any(group["derived"] for group in congruence_groups):
                producer_jobs = [group["base"] for group in congruence_groups]
                derived_jobs_by_base_key = {
                    int(group["base"]["angle_key"]): list(group["derived"])
                    for group in congruence_groups
                }
                print(
                    "magneto2d: slot-pitch mesh reuse — meshing "
                    f"{len(producer_jobs)} base angles, deriving "
                    f"{sum(len(group['derived']) for group in congruence_groups)} "
                    "congruent angles by rotation "
                    "(COILEM_MAGNETO2D_GMSH_MESH_REUSE=0 to disable)",
                    file=sys.stderr,
                    flush=True,
                )

        # ── Per-angle mesh cache lookup (all-or-nothing over the
        # producer jobs) ─────────────────────────────────────────────────
        #
        # The cache substitutes for the PRODUCER only: it is consulted after
        # slot-pitch congruence grouping so cached base artifacts still flow
        # through handle_group_mesh_ready — derived-angle rotation and
        # congruent SOLUTION reuse compose with cache hits instead of being
        # bypassed. Cached artifacts carry currents from the operating point
        # that built them; _rebake_gmsh_artifact_for_config rewrites them
        # for this config before use.
        cache_scope: str | None = None
        cached_base_artifacts: dict[int, dict[str, Any] | PackedSolveMesh] | None = None
        # The sliding template already caches the material mesh. A second
        # deep copy per angle can exhaust memory on distributed windings.
        if producer.source == "gmsh" and not triangle_sliding and _angle_mesh_cache_enabled():
            cache_scope = _angle_mesh_cache_scope_key(
                config,
                clockwise_positive=clockwise_positive,
            )
            cached_base_artifacts = _angle_mesh_cache_take_all(
                cache_scope,
                [int(job["angle_key"]) for job in producer_jobs],
            )
        store_meshes_in_cache = keep_meshes and cache_scope is not None and cached_base_artifacts is None

        # Mesh-completion progress: one tick per ready solve mesh (base Gmsh
        # build or derived rotation), with running counts in solver_detail so
        # the UI can render a live "Meshing N/M" stage. With the direct
        # linear solver, meshing is the longest visible wall-clock phase, so
        # without these ticks the progress UI sits frozen on "Prepare model"
        # for the whole producer stage.
        meshes_ready_count = 0
        total_mesh_artifacts = len(mesh_jobs)

        def emit_mesh_ready_tick(angle_elec_deg: float) -> None:
            nonlocal meshes_ready_count
            meshes_ready_count += 1
            if on_progress is None:
                return
            try:
                on_progress(
                    completed_steps,
                    total_progress,
                    None,
                    mesh_progress_label,
                    angle_elec_deg,
                    None,
                    None,
                    None,
                    None,
                    {
                        "mesh_completed": meshes_ready_count,
                        "mesh_total": total_mesh_artifacts,
                    },
                )
            except TypeError:
                # Minimal-arity fallback for progress callbacks that predate
                # the solver_detail parameter.
                on_progress(
                    completed_steps,
                    total_progress,
                    None,
                    mesh_progress_label,
                    angle_elec_deg,
                )

        # ── Slot-pitch congruence SOLUTION reuse ─────────────────────────
        #
        # A derived (rotated) artifact's solve IS the base solve rigidly
        # rotated whenever its per-element current densities match the base
        # artifact's — trivially true for the no-load lane, and true for the
        # loaded lane when one slot pitch maps the winding pattern onto
        # itself at the shifted electrical angle (e.g. 8p12s: one slot pitch
        # = 120° elec). For those lanes we skip the Rust solve and synthesize
        # the derived report from the base report when it lands.
        # Keyed by (lane, base angle_key); each entry carries the derived
        # artifact so a failed synthesis can fall back to a real solve.
        solve_reuse_active = (
            gmsh_solve_reuse_enabled()
            and bool(derived_jobs_by_base_key)
            and excitation_config.solve_params is not None
            and excitation_config.solve_params.excitation_mode != "ideal_six_step_120"
        )
        solution_reuse_by_base_key: dict[tuple[str, int], list[dict[str, Any]]] = {}

        def reused_report(base_report: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
            """The report of a turned copy, from the report of the position it copies."""
            return derive_congruent_solve_report(
                base_report,
                slot_count=config.stator.slot_count,
                n_slot_pitches=entry["n_slots"],
                rotation_delta_deg=entry["rotation_delta_deg"],
                elec_delta_deg=entry["rotation_delta_deg"] * pole_pairs,
            )

        def handle_group_mesh_ready(
            solve_pool: ThreadPoolExecutor,
            job: dict[str, Any],
            solve_mesh_artifact: dict[str, Any],
            generation_time_ms: int,
            prepared: dict[str, Any] | None = None,
        ) -> None:
            # ``prepared`` is a mesh worker's result for this group: its
            # congruent meshes and every mesh's evidence, built off this
            # thread with the same steps as below. A worker process sends
            # its meshes packed (``PackedSolveMesh``).
            # Populate the per-angle cache BEFORE the artifact is
            # handed to solve threads (store deep-copies internally).
            # Artifacts re-baked from a cache hit are already cached under
            # these angles (slot currents are re-baked on every use), so
            # storing them again only repeats a deep copy per position.
            if store_meshes_in_cache:
                _angle_mesh_cache_store(
                    cache_scope, int(job["angle_key"]), solve_mesh_artifact
                )
            handle_mesh_ready(
                solve_pool,
                job,
                solve_mesh_artifact,
                generation_time_ms,
                evidence=prepared["evidence"] if prepared is not None else None,
                noload_artifact=prepared.get("noload_artifact") if prepared is not None else None,
            )
            emit_mesh_ready_tick(float(job["angle_elec_deg"]))
            for derived_index, (derived_job, n_slots) in enumerate(
                derived_jobs_by_base_key.get(int(job["angle_key"]), [])
            ):
                derived_evidence = None
                derived_noload = None
                currents_match: bool | None = None
                if prepared is not None:
                    derived_artifact, rotation_ms, derived_evidence, *packed_extras = prepared["derived"][derived_index]
                    if packed_extras:
                        derived_noload, currents_match = packed_extras
                else:
                    rotation_started = time.perf_counter()
                    derived_artifact = _rotate_gmsh_artifact_for_config(
                        solve_mesh_artifact,
                        excitation_config,
                        float(derived_job["rotor_angle_mech_deg"]),
                    )
                    rotation_ms = int((time.perf_counter() - rotation_started) * 1000.0)
                if store_meshes_in_cache:
                    _angle_mesh_cache_store(
                        cache_scope, int(derived_job["angle_key"]), derived_artifact
                    )
                reuse_loaded = (
                    solve_reuse_active
                    and bool(job["run_loaded"])
                    and bool(derived_job["run_loaded"])
                    and (
                        currents_match
                        if currents_match is not None
                        else slot_current_pattern_matches(solve_mesh_artifact, derived_artifact)
                    )
                )
                reuse_no_load = (
                    solve_reuse_active
                    and bool(job["run_no_load"])
                    and bool(derived_job["run_no_load"])
                    and noload_solve_config is not None
                )
                rotation_delta_deg = float(
                    derived_job["rotor_angle_mech_deg"]
                ) - float(job["rotor_angle_mech_deg"])
                reuse_entry = {
                    "job": derived_job,
                    "artifact": derived_artifact,
                    "n_slots": int(n_slots),
                    "rotation_delta_deg": rotation_delta_deg,
                }
                if reuse_loaded:
                    solution_reuse_by_base_key.setdefault(
                        ("loaded", int(job["angle_key"])), []
                    ).append(dict(reuse_entry))
                if reuse_no_load:
                    solution_reuse_by_base_key.setdefault(
                        ("noload", int(job["angle_key"])), []
                    ).append(dict(reuse_entry))
                handle_mesh_ready(
                    solve_pool,
                    derived_job,
                    derived_artifact,
                    rotation_ms,
                    submit_loaded=not reuse_loaded,
                    submit_no_load=not reuse_no_load,
                    evidence=derived_evidence,
                    noload_artifact=derived_noload,
                )
                emit_mesh_ready_tick(float(derived_job["angle_elec_deg"]))

        mesh_threads_stopped = threading.Event()

        def prepare_mesh_group(
            mesh_pool: Any,
            job: dict[str, Any],
            cached_artifact: dict[str, Any] | PackedSolveMesh | None = None,
            *,
            mesh_threads: int = 1,
        ) -> Future[dict[str, Any]]:
            """Send one mesh group (base mesh plus congruent meshes) to a worker."""
            derived_specs = [
                (float(derived_job["rotor_angle_mech_deg"]), *solve_lanes(derived_job))
                for derived_job, _n_slots in derived_jobs_by_base_key.get(int(job["angle_key"]), [])
            ]
            if uses_magnetomesh_threads:
                return mesh_pool.submit(
                    _prepare_magnetomesh_group_in_thread,
                    excitation_config,
                    float(job["rotor_angle_mech_deg"]),
                    solve_lanes(job),
                    derived_specs,
                    unpacked(cached_artifact) if cached_artifact is not None else None,
                    mesh_threads=mesh_threads,
                    stopped=mesh_threads_stopped,
                )
            if isinstance(cached_artifact, dict):
                cached_artifact = PackedSolveMesh.pack(cached_artifact)
            return mesh_pool.submit(
                _prepare_packed_mesh_group_in_subprocess,
                config_payload,
                float(job["rotor_angle_mech_deg"]),
                solve_lanes(job),
                derived_specs,
                cached_artifact,
                magnetomesh_threads=mesh_threads if uses_magnetomesh else 0,
                reuse_solutions=solve_reuse_active,
            )

        def run_mesh_groups(
            solve_pool: ThreadPoolExecutor,
            cached: dict[int, dict[str, Any] | PackedSolveMesh] | None,
            between_meshes: Callable[[], None],
        ) -> None:
            """Prepare every mesh group in parallel workers; dispatch each as it lands."""
            host_cpus = os.cpu_count() or 1
            mesh_threads = max(1, host_cpus // max(1, min(producer_workers, len(producer_jobs))))
            pool_ctx: Any = (
                cancellable_thread_pool(producer_workers, mesh_threads_stopped)
                if uses_magnetomesh_threads
                else gmsh_mesh_process_pool(producer_workers)
            )
            with pool_ctx as mesh_pool:
                def submit_group(job: dict[str, Any]) -> Future[dict[str, Any]]:
                    if check_cancelled is not None:
                        check_cancelled()
                    return prepare_mesh_group(
                        mesh_pool,
                        job,
                        cached[int(job["angle_key"])] if cached is not None else None,
                        mesh_threads=mesh_threads,
                    )

                # Progress is emitted on mesh COMPLETION (see
                # emit_mesh_ready_tick); submission-time ticks all fire
                # in the same instant with identical counts and read as
                # a frozen bar in the UI.
                groups_submitted = time.perf_counter()
                ready_groups: Iterator[tuple[dict[str, Any], Future[dict[str, Any]]]]
                if max_positions is None:
                    mesh_futures = {submit_group(job): job for job in producer_jobs}
                    ready_groups = (
                        (mesh_futures[mesh_future], mesh_future)
                        for mesh_future in completed_mesh_futures(mesh_futures, between_meshes)
                    )
                else:
                    ready_groups = _mesh_groups_as_solved(
                        producer_jobs, submit_group, solve_futures, max_positions, between_meshes, undrawn_positions
                    )
                solve_profile.mark(f"mesh groups submitted ({len(producer_jobs)} groups, {producer_workers} workers)")
                for job, mesh_future in ready_groups:
                    with solve_profile.span("main: receive mesh group from worker"):
                        prepared = mesh_future.result()
                    # Submission to arrival: waiting for a free worker, the
                    # worker's start-up, its work and the transfer back.
                    solve_profile.record("mesh group: submitted to received", time.perf_counter() - groups_submitted)
                    solve_profile.mark("mesh group ready")
                    with solve_profile.span("main: hand mesh group to solves"):
                        handle_group_mesh_ready(
                            solve_pool,
                            job,
                            prepared["artifact"],
                            prepared["generation_time_ms"],
                            prepared=prepared,
                        )

        frame_workers = _field_preview_worker_count(len(angles_elec_deg), solve_workers)
        # A limited run draws its frames as the solves finish too, even with one worker. Drawn at the end, they would
        # need every position's field in memory until then.
        draws_while_solving = frame_workers > 1 or (max_positions is not None and _field_frame_process_pool_enabled())
        overlap_frames = samples_losses or (not compact_qa_report and draws_while_solving and len(angles_elec_deg) > 1)
        capture_magnet_field = reverse_field is not None
        field_line_frames_ordered: list[dict[str, Any] | None] = [None] * len(angles_elec_deg)
        steel_accumulators_ordered: list[dict[str, Any] | None] = [None] * len(angles_elec_deg)
        stator_samples_ordered: list[StatorFieldSample | None] = [None] * len(angles_elec_deg)
        slot_samples_ordered: list[StatorFieldSample | None] = [None] * len(angles_elec_deg)
        frame_futures: dict[Future[Any], int] = {}
        frame_pool = None
        queued_frame_indices: set[int] = set()
        waiting_frame_indices: deque[int] = deque()
        meshes_done = False
        # Someone watches this solve: its first solved position is drawn ahead of all others.
        first_picture_wanted = on_progress is not None and solve_cache_dir is not None and not compact_qa_report
        first_picture: tuple[Future[Any], int] | None = None
        first_picture_turn = _FirstPictureTurn(first_picture_wanted)
        announced_idx = -1
        shown_torque: dict[int, float | None] = {}
        no_load_frame_keys = {_per_angle_grid_key(angle) for angle in no_load_solve_angles}

        def frame_arguments(idx: int):
            angle = float(angles_elec_deg[idx])
            key = _per_angle_grid_key(angle)
            loaded = loaded_reports_ordered[idx]
            assert loaded is not None
            noload = no_load_reports_by_key.get(key) if include_no_load_field_frames else None
            return (
                idx,
                field_report_sources.get(("loaded", key), loaded) if overlap_frames else loaded,
                angle,
                field_report_sources.get(("noload", key), noload) if overlap_frames and noload is not None else noload,
                str(solve_cache_dir) if solve_cache_dir is not None else None,
                # A stored picture is announced by its name, which costs nothing. Only one that is not stored travels
                # with its lines, and few of those are sent.
                on_progress is not None and solve_cache_dir is None and _should_stream_live_field_frame(idx, len(angles_elec_deg)),
                capture_stator_field,
                capture_slot_field,
                capture_magnet_field,
            )

        def cancel_pending_native_solves() -> None:
            for future in solve_futures:
                future.cancel()

        def open_frame_pool() -> Any:
            nonlocal frame_pool
            if frame_pool is None:
                frame_pool = frame_stack.enter_context(
                    cancellable_thread_pool(SAMPLING_THREADS, threading.Event()) if samples_losses
                    else cancellable_process_pool(frame_workers, start_method="spawn")
                )
                # A failed frame must not leave queued native work running on
                # the thread pool while the field pool unwinds. Running native
                # processes remain owned and joined by the existing solver pool.
                frame_stack.callback(cancel_pending_native_solves)
            return frame_pool

        def draw_first_picture(idx: int) -> None:
            nonlocal first_picture_wanted, first_picture
            if not first_picture_wanted:
                return
            first_picture_wanted = False
            _, loaded, angle, *_ = frame_arguments(idx)
            assert solve_cache_dir is not None
            frame_stack.callback(field_artifacts.remove_first_field_frame, solve_cache_dir)
            if overlap_frames:
                first_picture = open_frame_pool().submit(_draw_first_field_frame, loaded, angle, str(solve_cache_dir)), idx
                first_picture[0].add_done_callback(first_picture_turn.end)
            else:
                try:
                    announce_frame(idx, _draw_first_field_frame(loaded, angle, str(solve_cache_dir)))
                finally:
                    first_picture_turn.end()

        def receive_first_picture() -> None:
            nonlocal first_picture
            assert first_picture is not None
            future, idx = first_picture
            first_picture = None
            announce_frame(idx, future.result())
            start_waiting_frames()

        def queue_frame_if_ready(idx: int) -> None:
            if not overlap_frames or idx in queued_frame_indices or loaded_reports_ordered[idx] is None:
                return
            key = _per_angle_grid_key(float(angles_elec_deg[idx]))
            if include_no_load_field_frames and key in no_load_frame_keys and key not in no_load_reports_by_key:
                return
            if check_cancelled is not None:
                check_cancelled()
            queued_frame_indices.add(idx)
            waiting_frame_indices.append(idx)
            start_waiting_frames()

        def start_waiting_frames() -> None:
            while waiting_frame_indices and first_picture is None and (meshes_done or len(frame_futures) < FRAMES_WHILE_MESHING):
                idx = waiting_frame_indices.popleft()
                if samples_losses:
                    report = loaded_reports_ordered[idx]
                    assert report is not None
                    future = open_frame_pool().submit(_sample_loss_fields, idx, report, capture_stator_field, capture_slot_field)
                else:
                    future = open_frame_pool().submit(_build_field_line_frame_from_sources_in_subprocess, *frame_arguments(idx))
                frame_futures[future] = idx

        def undrawn_positions() -> tuple[int, Iterable[Future[Any]]]:
            running = [*frame_futures, *([first_picture[0]] if first_picture is not None else [])]
            return len(waiting_frame_indices) + len(frame_futures), running

        def receive_frame(future: Future[Any]) -> None:
            expected_idx = frame_futures.pop(future)
            drawn = future.result()
            if drawn[0] != expected_idx:
                raise ValueError("Field worker returned a different rotor position")
            keep_frame(drawn)
            start_waiting_frames()

        def keep_frame(drawn: tuple[Any, ...]) -> None:
            """Store what was drawn for one position. Reductions below use the same indices, whatever order these come in."""
            idx, field_line_frame, live_field_frame, steel_accumulator, stator_sample, slot_sample, magnet_sample = drawn
            field_line_frames_ordered[idx] = field_line_frame
            steel_accumulators_ordered[idx] = steel_accumulator
            stator_samples_ordered[idx] = stator_sample
            slot_samples_ordered[idx] = slot_sample
            if reverse_field is not None:
                reverse_field.add(magnet_sample, solver_rotor_angle_mech_deg(float(angles_elec_deg[idx])))
            sampled_report = loaded_reports_ordered[idx]
            if samples_losses and idx > 0 and sampled_report is not None:
                sampled_report.pop("field_plot", None)
            announce_frame(idx, _stored_field_frame_reference(field_line_frame) or live_field_frame)

        def announce_frame(idx: int, frame: dict[str, Any] | None) -> None:
            """Name a drawn position in the progress, with its torque, so that a running solve can show both.

            Solves and pictures finish out of order. Only a position further on in the sweep than the last one named is
            named, so a view that follows them turns the rotor one way.
            """
            nonlocal announced_idx
            if on_progress is None or frame is None or idx <= announced_idx:
                return
            announced_idx = idx
            on_progress(
                completed_steps, total_progress, None, "magneto2d_sweep",
                float(angles_elec_deg[idx]), None, None, None,
                frame, _live_field_frame_solver_detail(idx, len(angles_elec_deg), shown_torque.get(idx)),
            )

        with ThreadPoolExecutor(max_workers=solve_workers) as solve_pool, ExitStack() as frame_stack:
            # Runs without a field pool (including compact benchmark reports)
            # must also cancel queued native work before the solve pool joins.
            frame_stack.callback(cancel_pending_native_solves)
            loaded_arrived = 0
            noload_arrived = 0

            def handle_loaded_report(
                job: dict[str, Any], report: dict[str, Any], source: _FieldFrameReportSource | None = None,
            ) -> None:
                nonlocal loaded_arrived, loaded_done_at, imported_mesh_checked, completed_steps
                angle_elec_deg = float(job["angle_elec_deg"])
                idx = int(job["idx"])
                loaded_reports_ordered[idx] = report
                source = source or native_field_report_source("loaded", job)
                if source is not None:
                    field_report_sources["loaded", int(job["angle_key"])] = source
                loaded_done_at = time.perf_counter()
                if idx == 0:
                    _assert_imported_mesh_consumed_by_rust(producer, report, idx=idx)
                    imported_mesh_checked = True
                loaded_arrived += 1
                if on_progress is not None:
                    torque = _position_torque_nm(report, config, clockwise_positive=clockwise_positive)
                    shown_torque[idx] = torque
                    completed_steps += 1
                    on_progress(
                        completed_steps,
                        total_progress,
                        torque,
                        "magneto2d_sweep",
                        angle_elec_deg,
                        None,
                        None,
                        None,
                        None,
                        {
                            "solve_kind": "loaded",
                            "completed_positions": loaded_arrived,
                            "total_positions": len(angles_elec_deg),
                            "torque_curve": {**torque_curve_grid, "index": idx},
                        },
                    )
                draw_first_picture(idx)
                queue_frame_if_ready(idx)

            def handle_noload_report(
                job: dict[str, Any], report: dict[str, Any], source: _FieldFrameReportSource | None = None,
            ) -> None:
                nonlocal noload_arrived, noload_done_at, completed_steps
                angle_elec_deg = float(job["angle_elec_deg"])
                noload_done_at = time.perf_counter()
                no_load_reports_by_key[int(job["angle_key"])] = report
                source = source or native_field_report_source("noload", job)
                if source is not None:
                    field_report_sources["noload", int(job["angle_key"])] = source
                loaded_job = mesh_jobs_by_key.get(int(job["angle_key"]))
                if loaded_job is not None and loaded_job.get("idx") is not None:
                    queue_frame_if_ready(int(loaded_job["idx"]))
                noload_arrived += 1
                back_emf = live_back_emf.progress_detail(angle_elec_deg, report)
                if on_progress is not None and bool(job["no_load_progress"]):
                    completed_steps += 1
                    on_progress(
                        completed_steps,
                        total_progress,
                        0.0,
                        no_load_stage,
                        angle_elec_deg,
                        None,
                        None,
                        None,
                        None,
                        {
                            "solve_kind": no_load_solve_kind,
                            "completed_positions": noload_arrived,
                            "total_positions": len(no_load_solve_angles),
                            **back_emf,
                        },
                    )

            def handle_reused_solutions(
                lane: Literal["loaded", "noload"],
                base_job: dict[str, Any],
                base_report: dict[str, Any],
            ) -> None:
                """Synthesize reports for derived angles congruent to a base solve.

                A synthesis failure queues a real solve of the retained derived
                artifact on the same native pool. Keep the coordinator free to
                receive other reports, field frames, errors and cancellation.
                """
                entries = solution_reuse_by_base_key.pop(
                    (lane, int(base_job["angle_key"])), []
                )
                for entry in entries:
                    if check_cancelled is not None:
                        check_cancelled()
                    derived_job = entry["job"]
                    derived_source = None
                    try:
                        derived_report = entry["report"] if "report" in entry else reused_report(base_report, entry)
                        base_source = field_report_sources.get((lane, int(base_job["angle_key"])))
                        if base_source is not None:
                            derived_source = _FieldFrameReportSource(
                                base_source.path,
                                (config.stator.slot_count, entry["n_slots"], entry["rotation_delta_deg"],
                                 entry["rotation_delta_deg"] * pole_pairs),
                            )
                    except (KeyError, TypeError, ValueError) as exc:
                        print(
                            "magneto2d: solution reuse synthesis failed at "
                            f"elec={float(derived_job['angle_elec_deg']):.3f}° "
                            f"({lane}): {exc}; falling back to a real solve",
                            file=sys.stderr,
                            flush=True,
                        )
                        # The worker did not check this mesh for a solve, so
                        # hand it over unpacked: the solve then checks it.
                        artifact = unpacked(entry["artifact"])
                        if lane != "loaded":
                            artifact = _zero_current_solve_mesh_artifact(artifact)
                        fallback_future = solve_pool.submit(
                            run_pipeline_solve, lane, derived_job, artifact,
                        )
                        solve_futures[fallback_future] = (lane, derived_job)
                        pending_solves.add(fallback_future)
                        continue
                    if lane == "loaded":
                        handle_loaded_report(derived_job, derived_report, derived_source)
                    else:
                        handle_noload_report(derived_job, derived_report, derived_source)

            def running_work() -> set[Future[Any]]:
                return {*pending_solves, *frame_futures, *([first_picture[0]] if first_picture is not None else [])}

            def take_in(finished: Iterable[Future[Any]]) -> None:
                """Take in finished solves and field pictures, and queue what they make possible."""
                for future in finished:
                    if first_picture is not None and future is first_picture[0]:
                        receive_first_picture()
                        continue
                    if future not in pending_solves:
                        receive_frame(future)
                        continue
                    pending_solves.remove(future)
                    lane, job, report, _elapsed_ms = future.result()
                    if lane == "loaded":
                        handle_loaded_report(job, report)
                        handle_reused_solutions("loaded", job, report)
                    else:
                        handle_noload_report(job, report)
                        handle_reused_solutions("noload", job, report)

            def between_meshes() -> None:
                """Take in what finished while the meshes are still being built.

                The first field picture would otherwise wait for the last mesh. Called where the mesh loops look for a
                cancelled solve, in the thread that hands out the meshes, so no report changes while a mesh is handed on.
                """
                if check_cancelled is not None:
                    check_cancelled()
                take_in([future for future in running_work() if future.done()])

            if overlap_frames and on_progress is not None and not samples_losses:
                open_frame_pool().submit(_field_worker_ready)

            if cached_base_artifacts is not None:
                print(
                    "magneto2d: per-angle Gmsh mesh cache — reusing "
                    f"{len(producer_jobs)} cached base mesh(es); slot currents "
                    "re-baked for this operating point "
                    "(COILEM_MAGNETO2D_ANGLE_MESH_CACHE=0 to disable)",
                    file=sys.stderr,
                    flush=True,
                )
                if uses_mesh_workers:
                    run_mesh_groups(solve_pool, cached_base_artifacts, between_meshes)
                else:
                    for job in producer_jobs:
                        between_meshes()
                        if max_positions is not None:
                            _wait_for_mesh_capacity(solve_futures, solve_workers, between_meshes)
                        rebake_started = time.perf_counter()
                        solve_mesh_artifact = _rebake_gmsh_artifact_for_config(
                            unpacked(cached_base_artifacts[int(job["angle_key"])]),
                            excitation_config,
                        )
                        handle_group_mesh_ready(
                            solve_pool,
                            job,
                            solve_mesh_artifact,
                            int((time.perf_counter() - rebake_started) * 1000.0),
                        )
            elif uses_mesh_workers:
                run_mesh_groups(solve_pool, None, between_meshes)
            else:
                for job in producer_jobs:
                    between_meshes()
                    if triangle_sliding or max_positions is not None:
                        _wait_for_mesh_capacity(solve_futures, solve_workers, between_meshes)
                    mesh_started = time.perf_counter()
                    solve_mesh_artifact, generation_time_ms = producer.build(
                        excitation_config,
                        float(job["rotor_angle_mech_deg"]),
                    )
                    if not generation_time_ms:
                        generation_time_ms = int((time.perf_counter() - mesh_started) * 1000.0)
                    handle_group_mesh_ready(
                        solve_pool,
                        job,
                        solve_mesh_artifact,
                        generation_time_ms,
                    )

            mesh_done_at = time.perf_counter()
            meshes_done = True
            start_waiting_frames()
            emit_timing_delta(
                f"{producer.source}_mesh",
                producer.display_name,
                (mesh_done_at - pipeline_start) * 1000.0,
                None,
            )

            if solution_reuse_by_base_key:
                reused_solve_count = sum(
                    len(entries) for entries in solution_reuse_by_base_key.values()
                )
                print(
                    "magneto2d: slot-pitch solution reuse — skipping "
                    f"{reused_solve_count} congruent FEM solve(s); derived "
                    "reports are synthesized from base solves by rotation "
                    "(COILEM_MAGNETO2D_GMSH_SOLVE_REUSE=0 to disable)",
                    file=sys.stderr,
                    flush=True,
                )

            while pending_solves or first_picture is not None:
                if check_cancelled is not None:
                    check_cancelled()
                finished, _ = wait(running_work(), timeout=0.1, return_when=FIRST_COMPLETED)
                take_in(finished)

            native_solves_done_at = time.perf_counter()
            # Submissions have stopped, so this iterator sees the complete
            # remaining set. Keep report files and cancellation tracking alive
            # until every field worker has returned and joined.
            for frame_future in completed_process_futures(frame_futures, check_cancelled):
                receive_frame(frame_future)

        loaded_reports = [report for report in loaded_reports_ordered if report is not None]
        if len(loaded_reports) != len(angles_elec_deg):
            raise ValueError("Parallel Gmsh Magneto2D pipeline did not return all loaded reports")
        if loaded_reports and not imported_mesh_checked:
            _assert_imported_mesh_consumed_by_rust(producer, loaded_reports[0], idx=0)

        solve_done_at = native_solves_done_at
        field_tail_ms = max(0.0, (solve_done_at - mesh_done_at) * 1000.0)
        noload_tail_ms = 0.0
        if run_no_load and noload_done_at > loaded_done_at:
            noload_tail_ms = max(0.0, (noload_done_at - max(loaded_done_at, mesh_done_at)) * 1000.0)
        loaded_tail_ms = max(0.0, field_tail_ms - noload_tail_ms)
        emit_timing_delta(
            "loaded_field_solve",
            "Loaded field solve",
            loaded_tail_ms,
            None,
        )
        if noload_tail_ms > 1.0:
            emit_timing_delta(
                "noload_field_solve",
                no_load_timing_label,
                noload_tail_ms,
                None,
            )

        no_load_reports = (
            [no_load_reports_by_key[_per_angle_grid_key(angle)] for angle in no_load_angles_elec_deg]
            if run_no_load
            else []
        )

        precomputed_field_line_frames: list[dict[str, Any]] | None = None
        precomputed_steel_flux_density_rms: dict[str, float | None] | None = None
        if not compact_qa_report:
            # Overlapped workers have already run while later native angles
            # solved. Keep this timing as the remaining post-solve field tail
            # (including iron loss), rather than counting the overlap twice.
            field_frame_start = native_solves_done_at if overlap_frames else time.perf_counter()
            if not overlap_frames:
                for idx in range(len(loaded_reports)):
                    if check_cancelled is not None:
                        check_cancelled()
                    keep_frame(_build_field_line_frame_in_subprocess(*frame_arguments(idx)))

            precomputed_field_line_frames = [
                frame for frame in field_line_frames_ordered if frame is not None
            ]
            steel_accumulator_total = new_steel_flux_density_rms_accumulator()
            for steel_accumulator in steel_accumulators_ordered:
                merge_steel_flux_density_rms_accumulator(steel_accumulator_total, steel_accumulator)
            precomputed_steel_flux_density_rms = finalize_steel_flux_density_rms(
                steel_accumulator_total,
            )
        loss_records: dict[str, Any] = {}
        if not compact_qa_report or samples_losses:
            if check_cancelled is not None:
                check_cancelled()
            iron_loss_start = time.perf_counter()
            attach_losses(loss_records, stator_samples_ordered, slot_samples_ordered)
            emit_timing_delta(
                "iron_loss",
                "Iron loss",
                (time.perf_counter() - iron_loss_start) * 1000.0,
                None,
            )
        if not compact_qa_report:
            emit_timing_delta(
                "field_frame_extract",
                "Remaining field preview extraction" if overlap_frames else "Field preview extraction",
                (time.perf_counter() - field_frame_start) * 1000.0,
                None,
            )

        aggregate_start = time.perf_counter()
        sweep_report = _aggregate_per_angle_mesh_sweep(
            config,
            loaded_reports,
            no_load_reports if run_no_load else None,
            angles_elec_deg,
            no_load_angles_elec_deg=no_load_angles_elec_deg if run_no_load else None,
            mesh_generation_time_ms=mesh_generation_time_ms,
            mesh_label=producer.source,
            include_visual_frames=not compact_qa_report, include_slot_excitation_frames=not compact_qa_report or compact_report,
            include_no_load_field_frames=include_no_load_field_frames,
            precomputed_field_line_frames=precomputed_field_line_frames,
            precomputed_steel_flux_density_rms=precomputed_steel_flux_density_rms,
        )
        sweep_report.update(loss_records)
        attach_magnet_reverse_field(sweep_report)
        emit_timing_delta(
            "sweep_aggregation",
            "Sweep aggregation",
            (time.perf_counter() - aggregate_start) * 1000.0,
            None,
        )
        attach_solve_mesh_evidence(sweep_report)
        attach_cogging_sweep(sweep_report)
        single_report = loaded_reports[0]

        if summary_cache_dir is not None:
            summary_cache_dir.mkdir(parents=True, exist_ok=True)
            (summary_cache_dir / "sweep_input.json").write_text(
                json.dumps(build_magneto2d_payload(config), indent=2),
                encoding="utf-8",
            )
            (summary_cache_dir / "sweep_report.json").write_text(
                json.dumps(sweep_report, indent=2),
                encoding="utf-8",
            )
            if not compact_qa_report:
                (summary_cache_dir / "single_report.json").write_text(
                    json.dumps(single_report, indent=2),
                    encoding="utf-8",
                )

        return sweep_report, single_report

    if _imported_mesh_batch_enabled(
        producer,
        len(angles_elec_deg) + len(no_load_only_angles),
    ):
        batch_loaded_jobs: list[dict[str, Any]] = []
        for idx, angle_elec_deg in enumerate(angles_elec_deg):
            rotor_angle_mech_deg = solver_rotor_angle_mech_deg(angle_elec_deg)
            if on_progress is not None:
                on_progress(
                    completed_steps,
                    total_progress,
                    None,
                    mesh_progress_label,
                    angle_elec_deg,
                )

            solve_mesh_artifact, gen_ms = producer.build(
                excitation_config,
                rotor_angle_mech_deg,
            )
            mesh_generation_time_ms += gen_ms
            emit_timing_delta(
                f"{producer.source}_mesh",
                producer.display_name,
                float(gen_ms),
                angle_elec_deg,
            )
            record_solve_meshes(
                angle_elec_deg,
                solve_mesh_artifact,
                loaded=True,
                noload=_per_angle_grid_key(angle_elec_deg) in no_load_angle_keys,
            )
            batch_loaded_jobs.append(
                {
                    "idx": idx,
                    "angle_elec_deg": angle_elec_deg,
                    "rotor_angle_deg": rotor_angle_mech_deg,
                    "solve_mesh_artifact": solve_mesh_artifact,
                }
            )

        def handle_loaded_batch_progress(
            position: int,
            total: int,
            torque: float | None,
            angle_elec_deg: float | None,
            psi_a: float | None,
            psi_b: float | None,
            psi_c: float | None,
            field_line_frame: dict[str, Any] | None = None,
            native_stage: str = "magneto2d_sweep",
            detail: dict[str, Any] | None = None,
        ) -> None:
            if on_progress is None:
                return
            if native_stage != "magneto2d_sweep":
                return
            on_progress(
                completed_steps + position,
                total_progress,
                torque,
                native_stage,
                angle_elec_deg,
                psi_a,
                psi_b,
                psi_c,
                field_line_frame,
                detail,
            )

        loaded_start = time.perf_counter()
        loaded_reports = run_magneto2d_batch_reports(
            excitation_config,
            batch_loaded_jobs,
            keep_first_field_plot=True,
            progress_callback=handle_loaded_batch_progress if on_progress is not None else None,
            persist_artifacts_dir=raw_artifact_dir,
            artifact_prefix="loaded_batch",
        )
        loaded_elapsed_ms = (time.perf_counter() - loaded_start) * 1000.0
        emit_timing_delta(
            "loaded_field_solve",
            "Loaded field solve",
            loaded_elapsed_ms,
            None,
        )
        completed_steps += len(batch_loaded_jobs)
        if loaded_reports:
            _assert_imported_mesh_consumed_by_rust(producer, loaded_reports[0], idx=0)

        batch_no_load_jobs: list[dict[str, Any]] = []
        if no_load_config is not None:
            for job in batch_loaded_jobs:
                angle_elec_deg = float(job["angle_elec_deg"])
                angle_key = _per_angle_grid_key(angle_elec_deg)
                if angle_key in no_load_angle_keys:
                    batch_no_load_jobs.append(
                        {
                            "angle_key": angle_key,
                            "angle_elec_deg": angle_elec_deg,
                            "rotor_angle_deg": float(job["rotor_angle_deg"]),
                            "solve_mesh_artifact": _zero_current_solve_mesh_artifact(job["solve_mesh_artifact"]),
                            # Ticks for every no-load solve — see
                            # total_progress accounting above.
                            "progress": True,
                        }
                    )

            for extra_idx, angle_elec_deg in enumerate(no_load_only_angles):
                rotor_angle_mech_deg = solver_rotor_angle_mech_deg(angle_elec_deg)
                if on_progress is not None:
                    on_progress(
                        completed_steps,
                        total_progress,
                        None,
                        mesh_progress_label,
                        angle_elec_deg,
                    )

                solve_mesh_artifact, gen_ms = producer.build(
                    excitation_config,
                    rotor_angle_mech_deg,
                )
                mesh_generation_time_ms += gen_ms
                emit_timing_delta(
                    f"{producer.source}_mesh",
                    producer.display_name,
                    float(gen_ms),
                    angle_elec_deg,
                )
                record_solve_meshes(
                    angle_elec_deg,
                    solve_mesh_artifact,
                    loaded=False,
                    noload=True,
                )
                batch_no_load_jobs.append(
                    {
                        "angle_key": _per_angle_grid_key(angle_elec_deg),
                        "angle_elec_deg": angle_elec_deg,
                        "rotor_angle_deg": rotor_angle_mech_deg,
                        "solve_mesh_artifact": _zero_current_solve_mesh_artifact(solve_mesh_artifact),
                        "progress": True,
                        "extra_idx": extra_idx,
                    }
                )

        if batch_no_load_jobs and no_load_config is not None:
            noload_start = time.perf_counter()
            noload_reports = run_magneto2d_batch_reports(
                no_load_config,
                batch_no_load_jobs,
                keep_first_field_plot=False,
                persist_artifacts_dir=raw_artifact_dir,
                artifact_prefix="noload_batch",
            )
            emit_timing_delta(
                "noload_field_solve",
                no_load_timing_label,
                (time.perf_counter() - noload_start) * 1000.0,
                None,
            )
            for job, batch_noload_report in zip(batch_no_load_jobs, noload_reports, strict=True):
                no_load_reports_by_key[int(job["angle_key"])] = batch_noload_report
                if on_progress is not None and bool(job["progress"]):
                    completed_steps += 1
                    on_progress(
                        completed_steps,
                        total_progress,
                        0.0,
                        no_load_stage,
                        float(job["angle_elec_deg"]),
                        None,
                        None,
                        None,
                        None,
                        live_back_emf.progress_detail(float(job["angle_elec_deg"]), batch_noload_report),
                    )

        no_load_reports = (
            [no_load_reports_by_key[_per_angle_grid_key(angle)] for angle in no_load_angles_elec_deg]
            if run_no_load
            else []
        )

        aggregate_start = time.perf_counter()
        sweep_report = _aggregate_per_angle_mesh_sweep(
            config,
            loaded_reports,
            no_load_reports if run_no_load else None,
            angles_elec_deg,
            no_load_angles_elec_deg=no_load_angles_elec_deg if run_no_load else None,
            mesh_generation_time_ms=mesh_generation_time_ms,
            mesh_label=producer.source,
            include_visual_frames=False,
            include_no_load_field_frames=include_no_load_field_frames,
        )
        emit_timing_delta(
            "sweep_aggregation",
            "Sweep aggregation",
            (time.perf_counter() - aggregate_start) * 1000.0,
            None,
        )
        attach_solve_mesh_evidence(sweep_report)
        attach_magnet_reverse_field(sweep_report, loaded_reports)
        attach_cogging_sweep(sweep_report)
        single_report = loaded_reports[0]

        if summary_cache_dir is not None:
            summary_cache_dir.mkdir(parents=True, exist_ok=True)
            (summary_cache_dir / "sweep_input.json").write_text(
                json.dumps(build_magneto2d_payload(config), indent=2),
                encoding="utf-8",
            )
            (summary_cache_dir / "sweep_report.json").write_text(
                json.dumps(sweep_report, indent=2),
                encoding="utf-8",
            )
            if not compact_qa_report:
                (summary_cache_dir / "single_report.json").write_text(
                    json.dumps(single_report, indent=2),
                    encoding="utf-8",
                )

        return sweep_report, single_report

    parallel_workers = _per_angle_parallel_workers(
        producer,
        len(angles_elec_deg) + len(no_load_only_angles),
    )
    if parallel_workers > 1:
        subprocess_workers = _per_angle_subprocess_workers(parallel_workers)
        loaded_solve_config = _config_with_magneto2d_workers(
            excitation_config,
            subprocess_workers,
        )
        noload_solve_config = (
            _config_with_magneto2d_workers(no_load_config, subprocess_workers)
            if no_load_config is not None
            else None
        )
        parallel_loaded_jobs: list[dict[str, Any]] = []

        for idx, angle_elec_deg in enumerate(angles_elec_deg):
            rotor_angle_mech_deg = solver_rotor_angle_mech_deg(angle_elec_deg)
            if on_progress is not None:
                on_progress(
                    completed_steps,
                    total_progress,
                    None,
                    mesh_progress_label,
                    angle_elec_deg,
                )

            solve_mesh_artifact, gen_ms = producer.build(
                excitation_config,
                rotor_angle_mech_deg,
            )
            mesh_generation_time_ms += gen_ms
            emit_timing_delta(
                f"{producer.source}_mesh",
                producer.display_name,
                float(gen_ms),
                angle_elec_deg,
            )
            record_solve_meshes(
                angle_elec_deg,
                solve_mesh_artifact,
                loaded=True,
                noload=_per_angle_grid_key(angle_elec_deg) in no_load_angle_keys,
            )
            parallel_loaded_jobs.append(
                {
                    "idx": idx,
                    "angle_elec_deg": angle_elec_deg,
                    "rotor_angle_mech_deg": rotor_angle_mech_deg,
                    "solve_mesh_artifact": solve_mesh_artifact,
                }
            )

        def run_loaded_job(job: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], float]:
            loaded_start = time.perf_counter()
            loaded_report = run_magneto2d_report(
                loaded_solve_config.model_copy(deep=True),
                sweep=False,
                rotor_angle_deg=float(job["rotor_angle_mech_deg"]),
                solve_mesh_artifact=job["solve_mesh_artifact"],
                persist_artifacts_dir=raw_artifact_dir,
                artifact_prefix=f"sweep_pos{int(job['idx']):03d}_loaded",
            )
            return job, loaded_report, (time.perf_counter() - loaded_start) * 1000.0

        parallel_loaded_reports_ordered: list[dict[str, Any] | None] = [None] * len(parallel_loaded_jobs)
        with ThreadPoolExecutor(max_workers=parallel_workers) as pool:
            loaded_futures: list[Future[tuple[dict[str, Any], dict[str, Any], float]]] = [
                pool.submit(run_loaded_job, job) for job in parallel_loaded_jobs
            ]
            for loaded_future in as_completed(loaded_futures):
                parallel_loaded_job, parallel_loaded_report, loaded_elapsed_ms = loaded_future.result()
                idx = int(parallel_loaded_job["idx"])
                angle_elec_deg = float(parallel_loaded_job["angle_elec_deg"])
                emit_timing_delta(
                    "loaded_field_solve",
                    "Loaded field solve",
                    loaded_elapsed_ms,
                    angle_elec_deg,
                )
                if idx == 0:
                    _assert_imported_mesh_consumed_by_rust(producer, parallel_loaded_report, idx=idx)
                parallel_loaded_reports_ordered[idx] = parallel_loaded_report

                if on_progress is not None:
                    torque = _position_torque_nm(parallel_loaded_report, config, clockwise_positive=clockwise_positive)
                    field_line_frame = None
                    if not compact_qa_report:
                        field_frame_start = time.perf_counter()
                        angle_key = _per_angle_grid_key(angle_elec_deg)
                        field_line_frame = _field_line_frame_from_report(
                            parallel_loaded_report,
                            angle_elec_deg,
                            (
                                no_load_reports_by_key.get(angle_key)
                                if include_no_load_field_frames
                                else None
                            ),
                        )
                        emit_timing_delta(
                            "field_frame_extract",
                            "Field preview extraction",
                            (time.perf_counter() - field_frame_start) * 1000.0,
                            angle_elec_deg,
                        )
                    completed_steps += 1
                    on_progress(
                        completed_steps,
                        total_progress,
                        torque,
                        "magneto2d_sweep",
                        angle_elec_deg,
                        None,
                        None,
                        None,
                        field_line_frame,
                        {"torque_curve": {**torque_curve_grid, "index": idx}},
                    )

        loaded_reports = [report for report in parallel_loaded_reports_ordered if report is not None]
        if len(loaded_reports) != len(parallel_loaded_jobs):
            raise ValueError("Parallel Magneto2D sweep did not return all loaded reports")

        parallel_no_load_jobs: list[dict[str, Any]] = []
        if noload_solve_config is not None:
            for job in parallel_loaded_jobs:
                angle_elec_deg = float(job["angle_elec_deg"])
                angle_key = _per_angle_grid_key(angle_elec_deg)
                if angle_key in no_load_angle_keys:
                    parallel_no_load_jobs.append(
                        {
                            "angle_key": angle_key,
                            "angle_elec_deg": angle_elec_deg,
                            "rotor_angle_mech_deg": float(job["rotor_angle_mech_deg"]),
                            "solve_mesh_artifact": _zero_current_solve_mesh_artifact(job["solve_mesh_artifact"]),
                            "artifact_prefix": f"sweep_pos{int(job['idx']):03d}_noload",
                            # Ticks for every no-load solve — see
                            # total_progress accounting above.
                            "progress": True,
                        }
                    )

            for extra_idx, angle_elec_deg in enumerate(no_load_only_angles):
                rotor_angle_mech_deg = solver_rotor_angle_mech_deg(angle_elec_deg)
                if on_progress is not None:
                    on_progress(
                        completed_steps,
                        total_progress,
                        None,
                        mesh_progress_label,
                        angle_elec_deg,
                    )

                solve_mesh_artifact, gen_ms = producer.build(
                    excitation_config,
                    rotor_angle_mech_deg,
                )
                mesh_generation_time_ms += gen_ms
                emit_timing_delta(
                    f"{producer.source}_mesh",
                    producer.display_name,
                    float(gen_ms),
                    angle_elec_deg,
                )
                record_solve_meshes(
                    angle_elec_deg,
                    solve_mesh_artifact,
                    loaded=False,
                    noload=True,
                )
                parallel_no_load_jobs.append(
                    {
                        "angle_key": _per_angle_grid_key(angle_elec_deg),
                        "angle_elec_deg": angle_elec_deg,
                        "rotor_angle_mech_deg": rotor_angle_mech_deg,
                        "solve_mesh_artifact": _zero_current_solve_mesh_artifact(solve_mesh_artifact),
                        "artifact_prefix": f"noload_pos{extra_idx:03d}",
                        "progress": True,
                    }
                )

        def run_noload_job(job: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], float]:
            if noload_solve_config is None:
                raise ValueError("No-load solve job was queued without a no-load config")
            noload_start = time.perf_counter()
            noload_report = run_magneto2d_report(
                noload_solve_config.model_copy(deep=True),
                sweep=False,
                rotor_angle_deg=float(job["rotor_angle_mech_deg"]),
                solve_mesh_artifact=job["solve_mesh_artifact"],
                persist_artifacts_dir=raw_artifact_dir,
                artifact_prefix=str(job["artifact_prefix"]),
            )
            return job, noload_report, (time.perf_counter() - noload_start) * 1000.0

        if parallel_no_load_jobs:
            with ThreadPoolExecutor(max_workers=min(parallel_workers, len(parallel_no_load_jobs))) as pool:
                noload_futures: list[Future[tuple[dict[str, Any], dict[str, Any], float]]] = [
                    pool.submit(run_noload_job, job) for job in parallel_no_load_jobs
                ]
                for noload_future in as_completed(noload_futures):
                    parallel_noload_job, parallel_noload_report, noload_elapsed_ms = (
                        noload_future.result()
                    )
                    angle_elec_deg = float(parallel_noload_job["angle_elec_deg"])
                    emit_timing_delta(
                        "noload_field_solve",
                        no_load_timing_label,
                        noload_elapsed_ms,
                        angle_elec_deg,
                    )
                    no_load_reports_by_key[int(parallel_noload_job["angle_key"])] = (
                        parallel_noload_report
                    )
                    if on_progress is not None and bool(parallel_noload_job["progress"]):
                        completed_steps += 1
                        on_progress(
                            completed_steps,
                            total_progress,
                            0.0,
                            no_load_stage,
                            angle_elec_deg,
                            None,
                            None,
                            None,
                            None,
                            live_back_emf.progress_detail(angle_elec_deg, parallel_noload_report),
                        )

        no_load_reports = (
            [no_load_reports_by_key[_per_angle_grid_key(angle)] for angle in no_load_angles_elec_deg]
            if run_no_load
            else []
        )

        aggregate_start = time.perf_counter()
        sweep_report = _aggregate_per_angle_mesh_sweep(
            config,
            loaded_reports,
            no_load_reports if run_no_load else None,
            angles_elec_deg,
            no_load_angles_elec_deg=no_load_angles_elec_deg if run_no_load else None,
            mesh_generation_time_ms=mesh_generation_time_ms,
            mesh_label=producer.source,
            include_visual_frames=not compact_qa_report, include_slot_excitation_frames=not compact_qa_report or compact_report,
            include_no_load_field_frames=include_no_load_field_frames,
        )
        emit_timing_delta(
            "sweep_aggregation",
            "Sweep aggregation",
            (time.perf_counter() - aggregate_start) * 1000.0,
            None,
        )
        attach_solve_mesh_evidence(sweep_report)
        attach_magnet_reverse_field(sweep_report, loaded_reports)
        attach_cogging_sweep(sweep_report)
        single_report = loaded_reports[0]

        if summary_cache_dir is not None:
            summary_cache_dir.mkdir(parents=True, exist_ok=True)
            (summary_cache_dir / "sweep_input.json").write_text(
                json.dumps(build_magneto2d_payload(config), indent=2),
                encoding="utf-8",
            )
            (summary_cache_dir / "sweep_report.json").write_text(
                json.dumps(sweep_report, indent=2),
                encoding="utf-8",
            )
            if not compact_qa_report:
                (summary_cache_dir / "single_report.json").write_text(
                    json.dumps(single_report, indent=2),
                    encoding="utf-8",
                )

        return sweep_report, single_report

    for idx, angle_elec_deg in enumerate(angles_elec_deg):
        rotor_angle_mech_deg = solver_rotor_angle_mech_deg(angle_elec_deg)
        if on_progress is not None:
            on_progress(
                completed_steps,
                total_progress,
                None,
                mesh_progress_label,
                angle_elec_deg,
            )

        solve_mesh_artifact, gen_ms = producer.build(
            excitation_config,
            rotor_angle_mech_deg,
        )
        mesh_generation_time_ms += gen_ms
        emit_timing_delta(
            f"{producer.source}_mesh",
            producer.display_name,
            float(gen_ms),
            angle_elec_deg,
        )
        record_solve_meshes(
            angle_elec_deg,
            solve_mesh_artifact,
            loaded=True,
            noload=_per_angle_grid_key(angle_elec_deg) in no_load_angle_keys,
        )

        loaded_start = time.perf_counter()
        serial_loaded_report = run_magneto2d_report(
            excitation_config,
            sweep=False,
            rotor_angle_deg=rotor_angle_mech_deg,
            solve_mesh_artifact=solve_mesh_artifact,
            persist_artifacts_dir=raw_artifact_dir,
            artifact_prefix=f"sweep_pos{idx:03d}_loaded",
        )
        emit_timing_delta(
            "loaded_field_solve",
            "Loaded field solve",
            (time.perf_counter() - loaded_start) * 1000.0,
            angle_elec_deg,
        )
        if idx == 0:
            _assert_imported_mesh_consumed_by_rust(producer, serial_loaded_report, idx=idx)
        loaded_reports.append(serial_loaded_report)

        serial_noload_report: dict[str, Any] | None = None
        angle_key = _per_angle_grid_key(angle_elec_deg)
        if no_load_config is not None and angle_key in no_load_angle_keys:
            noload_mesh_artifact = _zero_current_solve_mesh_artifact(solve_mesh_artifact)
            noload_start = time.perf_counter()
            serial_noload_report = run_magneto2d_report(
                no_load_config,
                sweep=False,
                rotor_angle_deg=rotor_angle_mech_deg,
                solve_mesh_artifact=noload_mesh_artifact,
                persist_artifacts_dir=raw_artifact_dir,
                artifact_prefix=f"sweep_pos{idx:03d}_noload",
            )
            emit_timing_delta(
                "noload_field_solve",
                no_load_timing_label,
                (time.perf_counter() - noload_start) * 1000.0,
                angle_elec_deg,
            )
            no_load_reports_by_key[angle_key] = serial_noload_report
            if on_progress is not None:
                # Tick the no-load solve separately so progress accounting
                # matches total_progress (which counts every field solve).
                completed_steps += 1
                on_progress(
                    completed_steps,
                    total_progress,
                    0.0,
                    no_load_stage,
                    angle_elec_deg,
                    None,
                    None,
                    None,
                    None,
                    live_back_emf.progress_detail(angle_elec_deg, serial_noload_report),
                )

        if on_progress is not None:
            torque = _position_torque_nm(serial_loaded_report, config, clockwise_positive=clockwise_positive)
            field_line_frame = None
            if not compact_qa_report:
                field_frame_start = time.perf_counter()
                field_line_frame = _field_line_frame_from_report(
                    serial_loaded_report,
                    angle_elec_deg,
                    serial_noload_report if include_no_load_field_frames else None,
                )
                emit_timing_delta(
                    "field_frame_extract",
                    "Field preview extraction",
                    (time.perf_counter() - field_frame_start) * 1000.0,
                    angle_elec_deg,
                )
            completed_steps += 1
            on_progress(
                completed_steps,
                total_progress,
                torque,
                "magneto2d_sweep",
                angle_elec_deg,
                None,
                None,
                None,
                field_line_frame,
                {"torque_curve": {**torque_curve_grid, "index": idx}},
            )

    for extra_idx, angle_elec_deg in enumerate(no_load_only_angles):
        rotor_angle_mech_deg = solver_rotor_angle_mech_deg(angle_elec_deg)
        if on_progress is not None:
            on_progress(
                completed_steps,
                total_progress,
                None,
                mesh_progress_label,
                angle_elec_deg,
            )

        solve_mesh_artifact, gen_ms = producer.build(
            excitation_config,
            rotor_angle_mech_deg,
        )
        mesh_generation_time_ms += gen_ms
        emit_timing_delta(
            f"{producer.source}_mesh",
            producer.display_name,
            float(gen_ms),
            angle_elec_deg,
        )
        record_solve_meshes(
            angle_elec_deg,
            solve_mesh_artifact,
            loaded=False,
            noload=True,
        )

        if no_load_config is not None:
            noload_mesh_artifact = _zero_current_solve_mesh_artifact(solve_mesh_artifact)
            noload_start = time.perf_counter()
            extra_noload_report = run_magneto2d_report(
                no_load_config,
                sweep=False,
                rotor_angle_deg=rotor_angle_mech_deg,
                solve_mesh_artifact=noload_mesh_artifact,
                persist_artifacts_dir=raw_artifact_dir,
                artifact_prefix=f"noload_pos{extra_idx:03d}",
            )
            emit_timing_delta(
                "noload_field_solve",
                no_load_timing_label,
                (time.perf_counter() - noload_start) * 1000.0,
                angle_elec_deg,
            )
            no_load_reports_by_key[_per_angle_grid_key(angle_elec_deg)] = extra_noload_report
            back_emf = live_back_emf.progress_detail(angle_elec_deg, extra_noload_report)
        else:
            back_emf = {}

        if on_progress is not None:
            completed_steps += 1
            on_progress(
                completed_steps,
                total_progress,
                0.0,
                no_load_stage,
                angle_elec_deg,
                None,
                None,
                None,
                None,
                back_emf,
            )

    no_load_reports = (
        [no_load_reports_by_key[_per_angle_grid_key(angle)] for angle in no_load_angles_elec_deg]
        if run_no_load
        else []
    )

    aggregate_start = time.perf_counter()
    sweep_report = _aggregate_per_angle_mesh_sweep(
        config,
        loaded_reports,
        no_load_reports if run_no_load else None,
        angles_elec_deg,
        no_load_angles_elec_deg=no_load_angles_elec_deg if run_no_load else None,
        mesh_generation_time_ms=mesh_generation_time_ms,
        mesh_label=producer.source,
        include_visual_frames=not compact_qa_report, include_slot_excitation_frames=not compact_qa_report or compact_report,
        include_no_load_field_frames=include_no_load_field_frames,
    )
    emit_timing_delta(
        "sweep_aggregation",
        "Sweep aggregation",
        (time.perf_counter() - aggregate_start) * 1000.0,
        None,
    )
    attach_solve_mesh_evidence(sweep_report)
    attach_magnet_reverse_field(sweep_report, loaded_reports)
    attach_cogging_sweep(sweep_report)
    single_report = loaded_reports[0]

    if summary_cache_dir is not None:
        summary_cache_dir.mkdir(parents=True, exist_ok=True)
        (summary_cache_dir / "sweep_input.json").write_text(
            json.dumps(build_magneto2d_payload(config), indent=2),
            encoding="utf-8",
        )
        (summary_cache_dir / "sweep_report.json").write_text(
            json.dumps(sweep_report, indent=2),
            encoding="utf-8",
        )
        if not compact_qa_report:
            (summary_cache_dir / "single_report.json").write_text(
                json.dumps(single_report, indent=2),
                encoding="utf-8",
            )

    return sweep_report, single_report


class Magneto2DSolver(Solver):
    """Motor orchestration around native Magneto2D reports."""

    def __init__(self, *, launch_surface: bool = False, visual_outputs: bool = True, keep_meshes: bool = True,
                 max_positions: int | None = None) -> None:
        """``visual_outputs=False`` leaves out what only the app's viewers use.

        The field-line frames and playback are not built and no solve files
        are kept on disk, which also lets later operating points of the same
        design reuse their no-load solves. Torque, back-EMF, flux linkage,
        inductances, cogging and THD are the same as with them; the iron loss
        and the RMS steel flux densities, which come from the field-frame
        pass, are left out. Scripted solves that read only those numbers use
        it to finish sooner. :meth:`numbers_only` gives the losses as well.

        ``keep_meshes=False`` keeps no mesh or no-load report in memory for a
        later solve of the same design. On a very fine mesh those are
        gigabytes. The solve still uses what an earlier one kept.

        ``max_positions`` limits how many rotor positions are meshed and
        solved at once, and lets no more meshes wait than are being solved.
        It changes the memory and time a solve takes, not its numbers. Without
        it the solver sets its own limit when the free memory does not hold
        the usual eight (:mod:`backend.solve_memory`).
        """
        self._launch_surface = bool(launch_surface)
        self._visual_outputs = bool(visual_outputs)
        self._loss_fields = False
        self._keep_meshes = bool(keep_meshes)
        self._max_positions = None if max_positions is None else max(1, int(max_positions))
        self._memory_note: str | None = None
        self._positions_at_once: int | None = None
        self._cancelled = threading.Event()

    def numbers_only(self) -> "Magneto2DSolver":
        """This solver without the viewers' outputs, for solves that nobody opens, such as the points of a map.

        No field pictures are drawn and no solve files are kept, so many such
        solves do not push out the stored fields of the runs a person made.
        Every loss is the same as with them. Only the RMS steel flux densities
        are left out. Cancelling either solver cancels both.
        """

        solver = Magneto2DSolver(launch_surface=self._launch_surface, visual_outputs=False, keep_meshes=self._keep_meshes,
                                 max_positions=self._max_positions)
        solver._loss_fields = True
        solver._cancelled = self._cancelled
        return solver

    def cancel_active_solve(self) -> None:
        self._cancelled.set()
        cancel_active_magneto2d_processes()

    def _raise_if_cancelled(self) -> None:
        if self._cancelled.is_set():
            # Also stop children that started while an earlier cancellation
            # raced mesh preparation. The public lane remains claimed until
            # this worker has actually returned.
            cancel_active_magneto2d_processes()
            raise SolveCancelledError("Solve cancelled by user.")

    @staticmethod
    def build_result_from_reports(
        config: MotorConfig,
        sweep_report: dict[str, Any],
        single_report: dict[str, Any],
        *,
        solve_cache_dir: Path | str | None = None,
        pipeline_stage: Literal["field_solve", "postprocess"] = "field_solve",
        postprocess_source_cache_dir: str | None = None,
        postprocess_time_s: float | None = None,
        solve_mesh_artifact: dict[str, Any] | None = None,
        solve_mesh_key: str | None = None,
        launch_surface: bool = False,
    ) -> SolveResult:
        """Map raw Magneto2D reports into the app-facing SolveResult shape.

        This is intentionally pure post-processing: callers may feed it reports
        from a fresh field solve or reports loaded back from a solve cache.
        """
        solve_params = config.solve_params
        if solve_params is None:
            raise ValueError("magneto2d postprocess requires solve_params")

        sweep = sweep_report["sweep"]
        result_solve_options = config.solve_options or SolveOptionsConfig()
        torque_requested = result_solve_options.torque_sweep
        losses_requested = result_solve_options.losses_efficiency
        loaded_sweep_needed = torque_requested or losses_requested
        torque_method = solve_params.torque_method
        torque_waveform_nm, avg_torque_nm, torque_metric = _select_magneto2d_torque_series(
            sweep,
            torque_method,
        )
        if _ui_torque_flips(torque_metric, clockwise_positive=launch_surface, outer_rotor=is_outer_rotor(config)):
            torque_waveform_nm = [
                -float(value)
                for value in torque_waveform_nm
            ]
            avg_torque_nm = -float(avg_torque_nm)
        rotor_positions_elec_deg = sweep["rotor_positions_elec_deg"]
        torque_q_axis_nm = _torque_at_q_axis_nm(rotor_positions_elec_deg, torque_waveform_nm)
        expected_torque_len = len(rotor_positions_elec_deg)
        phase_current_waveform = None
        if solve_params.excitation_mode == "ideal_six_step_120" and torque_requested:
            phase_current_a = _aligned_number_list(
                sweep.get("phase_current_a_A"), expected_torque_len
            )
            phase_current_b = _aligned_number_list(
                sweep.get("phase_current_b_A"), expected_torque_len
            )
            phase_current_c = _aligned_number_list(
                sweep.get("phase_current_c_A"), expected_torque_len
            )
            if not all(
                len(values) == expected_torque_len
                for values in (phase_current_a, phase_current_b, phase_current_c)
            ):
                raise ValueError(
                    "six-step solve did not return phase-current samples aligned to torque"
                )
            phase_current_waveform = PhaseCurrentWaveform(
                electrical_angle_deg=rotor_positions_elec_deg,
                phase_a_A=phase_current_a,
                phase_b_A=phase_current_b,
                phase_c_A=phase_current_c,
            )
        torque_energy_fd_nm = _aligned_number_list(
            sweep.get("torque_energy_fd_nm"),
            expected_torque_len,
        )
        torque_coenergy_fd_nm = _aligned_number_list(
            sweep.get("torque_coenergy_fd_nm"),
            expected_torque_len,
        )
        if launch_surface:
            torque_energy_fd_nm = [
                -float(value)
                for value in torque_energy_fd_nm
            ]
            torque_coenergy_fd_nm = [
                -float(value)
                for value in torque_coenergy_fd_nm
            ]
        cogging_torque_waveform_nm, cogging_torque_metric = _select_magneto2d_cogging_series(
            sweep,
            str(sweep.get("cogging_torque_method") or torque_method),
        )
        if _ui_torque_flips(cogging_torque_metric, clockwise_positive=launch_surface, outer_rotor=is_outer_rotor(config)):
            cogging_torque_waveform_nm = [
                -float(value)
                for value in cogging_torque_waveform_nm
            ]
        torque_ripple_pct = _torque_ripple_pct(
            torque_waveform_nm,
            avg_torque_nm,
            sweep.get("torque_ripple_pct"),
        )
        single_results = single_report["results"]
        mesh_info = sweep_report["mesh_info"]
        operating_point = sweep_report["operating_point"]
        back_emf_requested = bool(result_solve_options.back_emf or result_solve_options.thd_analysis)
        cogging_requested = bool(result_solve_options.cogging_torque)
        cogging_summary = (
            cogging_record(
                sweep.get("cogging_rotor_positions_elec_deg") or [],
                cogging_torque_waveform_nm,
                slot_count=config.stator.slot_count,
                pole_count=config.rotor.pole_count,
                # "selected" is the solver's own pick, which it names.
                method=str(
                    sweep.get("cogging_torque_method") or torque_method
                    if cogging_torque_metric == "selected"
                    else cogging_torque_metric
                ),
                loaded_mean_torque_Nm=avg_torque_nm if torque_requested else None,
                loaded_torque_requested=torque_requested,
                loaded_current_A=operating_point.get("resolved_phase_current_peak_a"),
                independent_endpoints=sweep.get("cogging_endpoints_independent") is True,
            )
            if cogging_requested and cogging_torque_waveform_nm
            else None
        )
        if back_emf_requested:
            no_load_waveform_a = sweep.get("no_load_back_emf_a_physical_v", sweep["back_emf_a_v"])
            no_load_waveform_b = sweep.get("no_load_back_emf_b_physical_v", sweep["back_emf_b_v"])
            no_load_waveform_c = sweep.get("no_load_back_emf_c_physical_v", sweep["back_emf_c_v"])
            back_emf_angles_elec_deg = (
                sweep.get("back_emf_rotor_positions_elec_deg")
                or sweep.get("no_load_rotor_positions_elec_deg")
                or rotor_positions_elec_deg
            )
            # Chained `or` (rather than dict.get with a default) is required
            # because the partial-sweep code path now writes
            # back_emf_fundamental_rms_v = None to signal "fundamental
            # unavailable". dict.get(k, default) returns None in that case
            # (key exists, value is None) and never falls back; `or` correctly
            # skips None and falls through to the peak-voltage fallback so
            # summary fields stay populated.
            emf_fundamental = (
                sweep.get("back_emf_fundamental_rms_v")
                or sweep.get("back_emf_fundamental_v")
                or sweep["back_emf_peak_v"]
            )
            back_emf_thd_pct = sweep.get("back_emf_thd_pct")
            back_emf_harmonic_analysis = sweep.get("back_emf_harmonic_analysis")
        else:
            back_emf_angles_elec_deg = []
            no_load_waveform_a = [0.0 for _ in back_emf_angles_elec_deg]
            no_load_waveform_b = [0.0 for _ in back_emf_angles_elec_deg]
            no_load_waveform_c = [0.0 for _ in back_emf_angles_elec_deg]
            emf_fundamental = None
            back_emf_thd_pct = None
            back_emf_harmonic_analysis = None

        total_time_s = (sweep["total_time_ms"] + single_report["solve_info"]["total_time_ms"]) / 1000.0
        field_line_plot = build_field_line_plot(single_report)
        field_line_frames = _validated_field_line_frames(sweep_report.get("field_line_frames"))
        if field_line_frames is None:
            field_line_frames = _validated_field_line_frames(
                _field_line_frames_from_cache(
                    solve_cache_dir,
                    rotor_positions_elec_deg,
                )
            )
        field_line_frames = _attach_field_frame_artifacts(
            field_line_frames,
            solve_cache_dir,
        )
        steel_b_rms = _validated_steel_flux_density_rms(
            sweep_report.get("steel_flux_density_rms"),
        ) or steel_flux_density_rms_from_frames(field_line_frames or [])
        iron_loss = _validated_iron_loss(sweep_report.get("iron_loss")) if losses_requested else None
        rotor_iron_loss = None
        if losses_requested and result_solve_options.rotor_iron_loss:
            from backend.rotor_loss_solver import unavailable, unavailable_reason

            try:
                rotor_iron_loss = RotorIronLoss.model_validate(sweep_report.get("rotor_iron_loss"))
            except ValueError:
                rotor_iron_loss = unavailable(config, "No complete rotor-material history in these reports; rerun with rotor iron loss selected.")
            if (rotor_iron_loss.status != "unavailable"
                    and (rotor_iron_loss.steel != config.materials.rotor_steel
                         or abs(rotor_iron_loss.speed_rpm-solve_params.rated_speed_rpm) > 1e-9)):
                rotor_iron_loss = unavailable(config, "Stored rotor loss uses different material or speed; rerun the rotor-loss analysis.")
            if unavailable_reason(config):
                rotor_iron_loss = unavailable(config, unavailable_reason(config))
        iron_loss_density_raw = sweep_report.get("iron_loss_density") if losses_requested else None
        if losses_requested and iron_loss is None and field_line_frames:
            # Sweeps without per-position stator samples (the batch path, or a
            # report cached before iron loss existed) read the frame artifacts,
            # but only when the sweep can have iron loss at all.
            frame_angles = [_frame_angle_deg(frame) for frame in field_line_frames]
            readable = iron_loss_unavailable_reason(config, frame_angles) is None
            fallback_record, iron_loss_density_raw = _iron_loss_record(
                config,
                [stator_field_sample(frame) if readable else None for frame in field_line_frames],
                frame_angles,
            )
            iron_loss = _validated_iron_loss(fallback_record)
        slot_excitation_frames = _validated_slot_excitation_frames(sweep_report.get("slot_excitation_frames") or sweep.get("slot_excitation_frames"))
        if slot_excitation_frames is None:
            slot_excitation_frames = _validated_slot_excitation_frames(
                _slot_excitation_frames_from_cache(
                    solve_cache_dir,
                    rotor_positions_elec_deg,
                )
            )
        # These diagnostics describe the excitation that was actually sent to
        # the native solver.  Keep the source angle, phase-current vector, and
        # per-slot contributions in that one native convention; negating only
        # the angle would make the record internally inconsistent.  Public CW
        # conversion is applied to presentation axes and torque separately.
        summary_slot_excitation = single_results.get("slot_excitation_contributions")
        if summary_slot_excitation is None and slot_excitation_frames:
            summary_slot_excitation = [contribution.model_dump(mode="json") for contribution in slot_excitation_frames[0].contributions]
        magnet_reverse_field = (
            _validated_magnet_reverse_field(sweep_report.get("magnet_reverse_field")) if loaded_sweep_needed else None)
        winding_ac = None
        if losses_requested:
            slot_field = sweep_report.get("slot_field_harmonics")
            slot_angles = [_frame_angle_deg(frame) for frame in field_line_frames or ()]
            if slot_field is None and covers_electrical_cycle(slot_angles):
                # The batch path, or a report cached before AC winding loss existed: read the frame artifacts.
                slot_field = _slot_field_record(config, [slot_field_sample(frame) for frame in field_line_frames], slot_angles)
            winding_ac = _winding_ac_loss(config, slot_field, slot_angles)
            winding_record, loss_breakdown = operating_point_losses(
                config, avg_torque_nm, iron_loss, rotor_iron_loss=rotor_iron_loss, winding_ac=winding_ac)
        else:
            # Resistance is a winding property, independent of the loss analysis.
            try:
                winding_record = winding_resistance(config)
            except (ValueError, KeyError):
                winding_record = None
            loss_breakdown = None
        try:
            dq_record = dq_flux_linkage_from_sweep(
                sweep,
                slot_excitation_frames,
                pole_count=config.rotor.pole_count,
                solved_torque_nm=avg_torque_nm,
                commanded_current_angle_deg=(
                    solve_params.current_angle_deg if solve_params.excitation_mode == "sinusoidal" else None
                ),
            )
        except Exception:  # a diagnostic; never fail the solve over it
            dq_record = None
        if not loaded_sweep_needed:
            dq_record = None
        iron_loss_density = _iron_loss_density(iron_loss_density_raw, field_line_plot)
        efficiency = None
        weight_inertia = None
        torque_speed_envelope = None
        thermal_estimate = None
        demag_check = None
        slot_fill_check = None

        core_loss_density = sweep.get("core_loss_density_w_per_m3")
        if isinstance(core_loss_density, list):
            core_loss_density = [float(v) for v in core_loss_density]
        else:
            core_loss_density = None

        thermal_loss_map = None

        kt_const, ke_const, lambda_pm_const = compute_machine_constants(
            avg_torque_Nm=avg_torque_nm if torque_requested else None,
            current_amplitude_A=operating_point["resolved_phase_current_peak_a"],
            back_emf_fundamental_V_rms_LN=emf_fundamental,
            rated_speed_rpm=sweep["rated_speed_rpm"],
            pole_count=config.rotor.pole_count,
        )
        if solve_params.excitation_mode == "ideal_six_step_120":
            # Kt_Nm_per_A is defined for peak sinusoidal phase current. Keep
            # it undefined until a separate BLDC plateau-current constant is
            # introduced and named explicitly.
            kt_const = None


        mesh_source_val = getattr(config.solve_params, "mesh_source", "native")
        mesh_source_detail = mesh_info.get("mesh_source_detail") if isinstance(mesh_info, dict) else None
        if getattr(solve_params, "mesher", None) == "triangle":
            # The native per-angle report omits Python-only mesh annotations.
            mesh_source_detail = "triangle_stator_gmsh_rotor"
        if mesh_source_detail is None and is_magnetomesh_enabled(config):
            mesh_source_detail = "geometry_ir_magnetomesh"
        geometry_ir_version = mesh_info.get("geometry_ir_version") if isinstance(mesh_info, dict) else None
        physics_contract_version = None
        region_source = "native_generated_mesh"
        current_source = "native_generated_mesh"
        magnetization_source = "native_generated_mesh"
        material_source = "native_generated_mesh"

        if solve_cache_dir:
            try:
                import json
                from pathlib import Path
                cache_path = Path(solve_cache_dir)
                if cache_path.exists():
                    # Prefer the tiny provenance sidecar; the full solve-mesh
                    # artifact carries node/triangle arrays and reaches tens
                    # of megabytes on fine meshes.
                    prov_payload = None
                    preferred_sidecars = [
                        cache_path / "single_provenance.json",
                        cache_path / "sweep_provenance.json",
                    ]
                    sidecar_files = preferred_sidecars + sorted(
                        cache_path.glob("*_provenance.json")
                    )
                    for p in sidecar_files:
                        if p.exists():
                            prov_payload = json.loads(p.read_text(encoding="utf-8"))
                            break
                    if prov_payload is None:
                        # Legacy cache dirs without a sidecar: fall back to
                        # parsing the full solve-mesh artifact.
                        mesh_files = list(cache_path.glob("*_mesh.json"))
                        preferred = [cache_path / "single_mesh.json", cache_path / "sweep_mesh.json"]
                        mesh_file = None
                        for p in preferred:
                            if p.exists():
                                mesh_file = p
                                break
                        if not mesh_file and mesh_files:
                            mesh_file = mesh_files[0]
                        if mesh_file and mesh_file.exists():
                            mesh_data = json.loads(mesh_file.read_text(encoding="utf-8"))
                            contract = mesh_data.get("physics_contract") or {}
                            prov = contract.get("provenance") or {}
                            prov_payload = {
                                "physics_contract_version": contract.get("version"),
                                "region_source": prov.get("region_source"),
                                "current_density_source": prov.get("current_density_source")
                                or prov.get("current_source"),
                                "magnetization_source": prov.get("magnetization_source"),
                                "material_assignment_source": prov.get("material_assignment_source"),
                            }
                    if prov_payload is not None:
                        physics_contract_version = prov_payload.get("physics_contract_version")
                        region_source = prov_payload.get("region_source") or region_source
                        current_source = prov_payload.get("current_density_source") or current_source
                        magnetization_source = prov_payload.get("magnetization_source") or magnetization_source
                        material_source = prov_payload.get("material_assignment_source") or material_source
            except Exception:
                pass

        from backend.geometry_shapes import experimental_warning, shape_metadata
        from backend.solver.convergence import convergence_fields

        convergence_result, convergence_metadata = convergence_fields(sweep)
        result = SolveResult(
            **convergence_result,
            warnings=experimental_warning(config),
            summary=SolveSummary(
                avg_torque_Nm=avg_torque_nm if torque_requested else None,
                avg_torque_energy_fd_Nm=_torque_in_ui_direction(
                    _finite_number(sweep.get("avg_torque_energy_fd_nm")),
                    clockwise_positive=launch_surface,
                    metric="energy_fd",
                ),
                avg_torque_coenergy_fd_Nm=_torque_in_ui_direction(
                    _finite_number(sweep.get("avg_torque_coenergy_fd_nm")),
                    clockwise_positive=launch_surface,
                    metric="coenergy_fd",
                ),
                avg_torque_field_fd_Nm=_torque_in_ui_direction(
                    _finite_number(sweep.get("avg_torque_field_fd_nm")),
                    clockwise_positive=launch_surface,
                    metric="field_fd",
                ),
                avg_torque_pm_source_work_fd_Nm=_torque_in_ui_direction(
                    _finite_number(sweep.get("avg_torque_pm_source_work_fd_nm")),
                    clockwise_positive=launch_surface,
                    metric="pm_source_work_fd",
                ),
                avg_torque_current_source_work_fd_Nm=_torque_in_ui_direction(
                    _finite_number(sweep.get("avg_torque_current_source_work_fd_nm")),
                    clockwise_positive=launch_surface,
                    metric="current_source_work_fd",
                ),
                torque_q_axis_Nm=torque_q_axis_nm if torque_requested else None,
                torque_ripple_pct=torque_ripple_pct if torque_requested else None,
                cogging_torque_Nm=cogging_summary.peak_to_peak_Nm if cogging_summary is not None else None,
                cogging=cogging_summary,
                back_emf_fundamental_V=emf_fundamental,
                back_emf_thd_pct=back_emf_thd_pct,
                back_emf_thd_h6_pct=sweep.get("back_emf_thd_h6_pct"),
                back_emf_thd_h12_pct=sweep.get("back_emf_thd_h12_pct"),
                back_emf_thd_h24_pct=sweep.get("back_emf_thd_h24_pct"),
                back_emf_line_thd_h12_pct=sweep.get("back_emf_line_thd_h12_pct"),
                back_emf_line_thd_h24_pct=sweep.get("back_emf_line_thd_h24_pct"),
                Kt_Nm_per_A=kt_const,
                Ke_Vs_per_rad_mech=ke_const,
                lambda_pm_Wb=lambda_pm_const,
                peak_flux_density_teeth_T=_peak_tooth_flux_density(single_results),
                peak_flux_density_yoke_T=single_results["peak_b_yoke_t"],
                rms_flux_density_teeth_T=steel_b_rms.get("teeth") if steel_b_rms else None,
                rms_flux_density_yoke_T=steel_b_rms.get("yoke") if steel_b_rms else None,
                iron_loss=iron_loss,
                rotor_iron_loss=rotor_iron_loss,
                winding_ac_loss=winding_ac,
                magnet_reverse_field=magnet_reverse_field,
                winding_resistance=winding_record,
                efficiency_pct=efficiency,
                loss_breakdown=loss_breakdown,
                dq_flux_linkage=dq_record,
                weight_inertia=weight_inertia,
                torque_speed_envelope=torque_speed_envelope,
                thermal_estimate=thermal_estimate,
                demag_check=demag_check,
                slot_fill_check=slot_fill_check,
                slot_excitation_contributions=summary_slot_excitation,
                solve_time_s=total_time_s,
            ),
            torque_waveform=TorqueWaveform(
                electrical_angle_deg=rotor_positions_elec_deg if torque_requested else [],
                torque_Nm=torque_waveform_nm if torque_requested else [],
                torque_energy_fd_Nm=(torque_energy_fd_nm or None) if torque_requested else None,
                torque_coenergy_fd_Nm=(torque_coenergy_fd_nm or None) if torque_requested else None,
            ),
            phase_current_waveform=phase_current_waveform,
            cogging_torque_waveform=(
                TorqueWaveform(
                    electrical_angle_deg=sweep["cogging_rotor_positions_elec_deg"],
                    torque_Nm=cogging_torque_waveform_nm,
                )
                if cogging_requested
                and sweep.get("cogging_rotor_positions_elec_deg")
                and cogging_torque_waveform_nm
                and len(sweep["cogging_rotor_positions_elec_deg"]) == len(cogging_torque_waveform_nm)
                and len(sweep["cogging_rotor_positions_elec_deg"]) >= 2
                else None
            ),
            back_emf_waveform=BackEMFWaveform(
                electrical_angle_deg=back_emf_angles_elec_deg,
                phase_a_V=no_load_waveform_a,
                phase_b_V=no_load_waveform_b,
                phase_c_V=no_load_waveform_c,
                **(
                    {
                        "line_ab_V": [a - b for a, b in zip(no_load_waveform_a, no_load_waveform_b)],
                        "line_bc_V": [b - c for b, c in zip(no_load_waveform_b, no_load_waveform_c)],
                        "line_ca_V": [c - a for c, a in zip(no_load_waveform_c, no_load_waveform_a)],
                    }
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else {}
                ),
            ),
            back_emf_harmonic_analysis=back_emf_harmonic_analysis,
            flux_density_map=None,
            field_line_plot=field_line_plot,
            field_line_frames=field_line_frames,
            slot_excitation_frames=slot_excitation_frames,
            iron_loss_density=iron_loss_density,
            solve_metadata=SolveMetadata(
                geometry_shapes=shape_metadata(config),
                solver_name="magneto2d-rust-0.8.0",
                reference_model=(
                    {"geometry_reference": config.geometry_reference, "case_id": config.reference_case,
                     "geometry_asset_sha256": build_topology_geometry_provenance(config)["geometry_asset_sha256"],
                     "magnet_temperature_C": solve_params.magnet_temperature_C,
                     "current_angle_convention": reference_model(config).current_angle_convention, "qualified": False}
                    if config.geometry_reference else None
                ),
                back_emf_computed=back_emf_requested,
                torque_sweep_computed=torque_requested,
                solver_environment=single_report.get("solver_environment"),
                mesh_element_count=mesh_info["num_triangles"],
                sector_repeats=(mesh_info.get("sector") or {}).get("repeats"),
                rotor_positions=len(sweep["rotor_positions_elec_deg"]),
                timestamp=datetime.now(timezone.utc),
                current_amplitude_A=operating_point["resolved_phase_current_peak_a"],
                excitation_mode=(
                    solve_params.excitation_mode
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else None
                ),
                current_amplitude_convention=(
                    solve_params.current_amplitude_convention
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else None
                ),
                commutation_advance_deg=(
                    solve_params.commutation_advance_deg
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else None
                ),
                # Six-step records its wye terminal convention; a sinusoidal run records
                # only a delta winding, so wye runs stay as they were.
                phase_connection=(
                    solve_params.phase_connection
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else "delta" if config.winding.connection == "delta" else None
                ),
                excitation_convention_version=(
                    "openem.bldc_six_step/v1"
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else None
                ),
                loaded_cycle_complete=(
                    is_uniform_full_cycle_grid(rotor_positions_elec_deg)
                    if solve_params.excitation_mode == "ideal_six_step_120"
                    else None
                ),
                rated_speed_rpm=sweep["rated_speed_rpm"],
                motor_input_dc_bus_V=getattr(config.solve_params, "motor_input_dc_bus_V", None),
                **(magnet_temperature_record(config) or {}),
                solve_cache_dir=str(solve_cache_dir) if solve_cache_dir is not None else None,
                pipeline_stage=pipeline_stage,
                postprocess_source_cache_dir=postprocess_source_cache_dir,
                postprocess_time_s=postprocess_time_s,
                solve_time_s=total_time_s,
                solver_cpu_time_s=total_time_s,
                mesher=(
                    "magnetomesh"
                    if is_magnetomesh_enabled(config)
                    else getattr(config.solve_params, "mesher", "gmsh")
                ),
                mesh_density=getattr(config.solve_params, "mesh_density", None),
                mesh_source=mesh_source_val,
                mesh_source_detail=mesh_source_detail,
                geometry_ir_version=geometry_ir_version,
                rotor_rotation_model=getattr(
                    config.solve_params,
                    "rotor_rotation_model",
                    None,
                ),
                # Record the extractor that actually supplied the public
                # waveform. Selection can fall back for older/incomplete
                # cached reports, so echoing only the request is not valid
                # execution provenance.
                torque_method=_solve_metadata_torque_method(torque_metric),
                solve_quality=config.solve_params.solve_quality,
                **convergence_metadata,
                topology=config.topology,
                physics_contract_version=physics_contract_version,
                region_source=region_source,
                current_source=current_source,
                magnetization_source=magnetization_source,
                material_source=material_source,
            ),
            thermal_loss_map=thermal_loss_map,
            core_loss_density_w_per_m3=core_loss_density,
        )
        if not torque_requested:
            # A static field, or the loaded fields required by losses, must
            # not masquerade as a requested torque analysis in saved results.
            for name in type(result.summary).model_fields:
                if name.startswith("avg_torque_"):
                    setattr(result.summary, name, None)
            result.summary.dq_flux_linkage = None
            result.summary.Kt_Nm_per_A = None
        return result

    @staticmethod
    def attach_cached_field_line_frames(result: SolveResult) -> SolveResult:
        """Backfill per-angle compare artifacts from a persisted solve cache."""
        angle_grid = result.torque_waveform.electrical_angle_deg
        if not result.field_line_frames:
            frames = _validated_field_line_frames(
                _field_line_frames_from_cache(
                    result.solve_metadata.solve_cache_dir,
                    angle_grid,
                )
            )
            if frames is not None:
                result.field_line_frames = _attach_field_frame_artifacts(
                    frames,
                    result.solve_metadata.solve_cache_dir,
                )
        if (
            result.field_line_frames
            and (
                result.summary.rms_flux_density_teeth_T is None
                or result.summary.rms_flux_density_yoke_T is None
            )
        ):
            steel_b_rms = steel_flux_density_rms_from_frames(result.field_line_frames)
            if steel_b_rms:
                result.summary.rms_flux_density_teeth_T = (
                    result.summary.rms_flux_density_teeth_T
                    if result.summary.rms_flux_density_teeth_T is not None
                    else steel_b_rms.get("teeth")
                )
                result.summary.rms_flux_density_yoke_T = (
                    result.summary.rms_flux_density_yoke_T
                    if result.summary.rms_flux_density_yoke_T is not None
                    else steel_b_rms.get("yoke")
                )
        if not result.slot_excitation_frames:
            slot_frames = _validated_slot_excitation_frames(
                _slot_excitation_frames_from_cache(
                    result.solve_metadata.solve_cache_dir,
                    angle_grid,
                )
            )
            if slot_frames is not None:
                result.slot_excitation_frames = slot_frames
        return result

    def postprocess_from_cache(
        self,
        config: MotorConfig,
        *,
        solve_cache_dir: str | Path,
    ) -> SolveResult:
        """Rebuild a SolveResult from persisted Magneto2D field reports."""
        if config.solve_params is None:
            raise ValueError("magneto2d postprocess requires solve_params")

        cache_dir = Path(solve_cache_dir).expanduser()
        if not cache_dir.is_dir():
            raise ValueError(f"solve cache directory does not exist: {cache_dir}")

        sweep_report_path = cache_dir / "sweep_report.json"
        single_report_path = cache_dir / "single_report.json"
        missing = [str(path.name) for path in (sweep_report_path, single_report_path) if not path.exists()]
        if missing:
            raise ValueError("solve cache is missing raw Magneto2D report(s): " + ", ".join(missing))

        start = time.time()
        try:
            sweep_report = json.loads(sweep_report_path.read_text(encoding="utf-8"))
            single_report = json.loads(single_report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"solve cache contains invalid JSON: {exc}") from exc

        _validate_magneto2d_postprocess_cache_matches_config(
            config,
            sweep_report,
            single_report,
        )
        sweep = sweep_report.get("sweep")
        if isinstance(sweep, dict):
            _require_cached_torque_method_available(
                sweep,
                str(config.solve_params.torque_method),
            )

        return self.build_result_from_reports(
            config,
            sweep_report,
            single_report,
            solve_cache_dir=cache_dir,
            pipeline_stage="postprocess",
            postprocess_source_cache_dir=str(cache_dir),
            postprocess_time_s=time.time() - start,
            launch_surface=self._launch_surface,
        )


    def _solve_with_per_angle_gmsh_meshes(
        self,
        config: MotorConfig,
        *,
        solve_cache_dir: Path | None,
        on_progress=None,
        clockwise_positive: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Solve each sweep angle on a fresh Gmsh mesh, then assemble a sweep report.

        A sweep that runs out of memory is solved once more, one position at a time and with nothing kept.
        """

        def sweep(plan: solve_memory.SolvePlan) -> tuple[dict[str, Any], dict[str, Any]]:
            return _solve_with_per_angle_producer_meshes(
                config,
                _GmshMeshProducer(),
                solve_cache_dir=solve_cache_dir,
                on_progress=on_progress,
                clockwise_positive=clockwise_positive,
                check_cancelled=self._raise_if_cancelled,
                compact_report=not self._keeps_fields(config),
                loss_fields=self._loss_fields,
                keep_meshes=plan.keep_meshes,
                max_positions=plan.at_once,
            )

        from backend.solve_estimate import planned_work

        smallest = solve_memory.SolvePlan(1, False)
        plan = self._memory_plan(config, clockwise_positive=clockwise_positive)
        if plan != smallest:
            try:
                return sweep(plan)
            except Exception as exc:  # noqa: BLE001 - only a failed allocation is answered here
                self._raise_if_cancelled()
                if not (solve_memory.ran_out_of_memory(exc) or solve_memory.lost_a_worker(exc)):
                    raise
            # Outside the except block, so the failed sweep's meshes and reports are gone before the next one starts.
            clear_per_angle_gmsh_mesh_cache()
            gc.collect()
            self._memory_note = solve_memory.REPEATED_NOTE
            self._positions_at_once = smallest.at_once
            print(f"magneto2d: {solve_memory.REPEATED_NOTE}", file=sys.stderr, flush=True)
        try:
            return sweep(smallest)
        except Exception as exc:
            self._raise_if_cancelled()
            # A lost worker says nothing about why. Without room for one position, it was the memory.
            if solve_memory.lost_a_worker(exc) and not solve_memory.one_position_fits(
                _planned_mesh_elements(config), solve_memory.free_memory_gb(), _meshes_with_each_position(config, planned_work(config))
            ):
                raise MemoryError("A solver worker process was lost, and one rotor position does not fit in the free memory.") from exc
            raise

    def _keeps_fields(self, config: MotorConfig) -> bool:
        """Whether this solve draws and stores its field pictures.

        Losses without them come from the per-position pipeline. Where another
        way of solving is set, they still need the pictures.
        """

        if self._visual_outputs or not self._loss_fields:
            return self._visual_outputs
        if config.solve_options is not None and not config.solve_options.losses_efficiency:
            return False
        solve_params = config.solve_params
        return (
            solve_params is None
            or solve_params.mesh_source != "native"
            or solve_params.rotor_rotation_model != "remesh_per_step"
            or not _gmsh_imported_mesh_pipeline_enabled(_GmshMeshProducer(), len(estimate_magneto2d_sweep_angle_grid(config)))
        )

    def _memory_plan(self, config: MotorConfig, *, clockwise_positive: bool) -> solve_memory.SolvePlan:
        """How many rotor positions this solve takes at once, from the memory that is free."""

        self._memory_note = None
        self._positions_at_once = self._max_positions
        given = solve_memory.SolvePlan(self._max_positions, self._keep_meshes)
        settings = ("COILEM_MAGNETO2D_GMSH_PRODUCER_WORKERS", "COILEM_MAGNETO2D_GMSH_SOLVE_WORKERS")
        if self._max_positions is not None or any(_env_positive_int(name) for name in settings):
            return given
        from backend.solve_estimate import planned_work

        work = planned_work(config)
        positions = work["mesh_jobs"]
        workers = _gmsh_pipeline_worker_count(settings[1], positions)

        def plan(free_gb: float | None) -> solve_memory.SolvePlan:
            return solve_memory.solve_plan(
                elements=_planned_mesh_elements(config),
                positions=positions,
                workers=workers,
                keep_meshes=self._keep_meshes,
                free_gb=free_gb,
                kept_limit_bytes=solve_memory.kept_meshes_limit_bytes(),
                meshes_each=_meshes_with_each_position(config, work),
            )

        free_gb = solve_memory.free_memory_gb()
        chosen = plan(free_gb)
        if chosen.at_once is None or free_gb is None:
            return chosen
        # Meshes kept for other designs make room first.
        clear_per_angle_gmsh_mesh_cache(except_scope=_angle_mesh_cache_scope_key(config, clockwise_positive=clockwise_positive))
        free_gb = solve_memory.free_memory_gb()
        chosen = plan(free_gb)
        if chosen.at_once is not None and chosen.at_once < workers and free_gb is not None:
            self._memory_note = solve_memory.limited_note(chosen.at_once, workers, free_gb)
            print(f"magneto2d: {self._memory_note}", file=sys.stderr, flush=True)
        self._positions_at_once = chosen.at_once
        return chosen

    def _rotor_loss_workers(self, config: MotorConfig) -> int:
        """Rotor positions the rotor loss turn solves at once.

        Its mesh is finer than the sweep's, so each takes about twice the memory: half as many in a limited solve.
        """

        workers = getattr(config.solve_params, "magneto2d_workers", None) or 4
        return workers if self._positions_at_once is None else min(workers, max(1, self._positions_at_once // 2))

    def solve(
        self,
        config: MotorConfig,
        on_progress=None,
        solve_mesh_key: str | None = None,
    ) -> SolveResult:
        # The solve records where its time goes (backend/solve_profile.py)
        # and stores the breakdown with its result.
        solve_profile.begin()
        result: SolveResult | None = None
        try:
            result = self._solve(config, on_progress, solve_mesh_key)
        finally:
            cache_dir = getattr(getattr(result, "solve_metadata", None), "solve_cache_dir", None)
            profile = solve_profile.finish(Path(cache_dir) if cache_dir else None)
        result.solve_metadata.time_breakdown = solve_profile.breakdown(profile)
        if self._memory_note is not None:
            result.warnings = [*result.warnings, self._memory_note]
        return result

    def _solve(
        self,
        config: MotorConfig,
        on_progress=None,
        solve_mesh_key: str | None = None,
    ) -> SolveResult:
        solve_started = time.perf_counter()
        self._raise_if_cancelled()
        original_progress = on_progress
        rotor_work = 0
        if config.solve_options is not None and config.solve_options.rotor_iron_loss:
            from backend.rotor_loss_solver import planned_positions

            if not config.solve_options.losses_efficiency:
                raise ValueError("rotor_iron_loss requires losses_efficiency")
            rotor_work = planned_positions(config)
        field_progress_total = 0
        rotor_finished = False

        def checked_progress(*args, **kwargs):
            nonlocal field_progress_total
            self._raise_if_cancelled()
            if rotor_work and not rotor_finished and len(args) >= 4 and args[3] == "magneto2d_complete":
                # The field stage is done, but the run goes on to the rotor turn. This event counts the
                # loaded sweep alone, which would move the bar back (434 -> 410 positions on the example):
                # report the whole field stage as done (#348).
                finished = field_progress_total or args[1]
                args = (finished, finished, args[2], "magneto2d_sweep", *args[4:])
            if (rotor_work and len(args) >= 2 and isinstance(args[1], (int, float)) and args[1] > 0
                    and (len(args) < 4 or args[3] != "rotor_iron_loss")):
                field_progress_total = max(field_progress_total, int(args[1]))
                args = (args[0], args[1]+rotor_work, *args[2:])
            if original_progress is not None:
                return original_progress(*args, **kwargs)

        on_progress = wraps(original_progress)(checked_progress) if original_progress is not None else checked_progress
        config = _config_with_gmsh_remesh_per_step(config)
        require_magneto2d_supported(config)

        solve_cache_dir = (
            self._prepare_solve_cache_dir() if self._keeps_fields(config) and _magneto2d_prepare_cache_dir() else None
        )

        def build_result_from_reports_with_timing(
            sweep_report: dict[str, Any],
            single_report: dict[str, Any],
            *,
            pipeline_stage: Literal["field_solve", "postprocess"] = "field_solve",
            solve_mesh_artifact: dict[str, Any] | None = None,
            solve_mesh_key: str | None = None,
        ) -> SolveResult:
            nonlocal rotor_finished
            self._raise_if_cancelled()
            if config.solve_options is not None and config.solve_options.rotor_iron_loss and pipeline_stage == "field_solve":
                from backend.rotor_loss_solver import compute_or_cached

                native_config = _clockwise_excitation_config(config) if self._launch_surface else config
                direction = -1 if self._launch_surface else 1

                def rotor_progress(position, total, angle):
                    on_progress(field_progress_total+position, field_progress_total+total, None, "rotor_iron_loss",
                                None if angle is None else (-1 if self._launch_surface else 1)*angle*config.rotor.pole_count/2)

                with solve_profile.span("rotor iron loss: full mechanical turn"):
                    rotor_record = compute_or_cached(native_config, direction=direction,
                        cache_dir=_magneto2d_summary_cache_dir(solve_cache_dir), on_progress=rotor_progress,
                        check_cancelled=self._raise_if_cancelled,
                        workers=self._rotor_loss_workers(native_config))
                self._raise_if_cancelled()
                rotor_finished = True
                sweep_report["rotor_iron_loss"] = rotor_record.model_dump(mode="json")
                summary_dir = _magneto2d_summary_cache_dir(solve_cache_dir)
                if summary_dir is not None:
                    summary_dir.mkdir(parents=True, exist_ok=True)
                    (summary_dir / "sweep_report.json").write_text(json.dumps(sweep_report), encoding="utf-8")
            result_start = time.perf_counter()
            with solve_profile.span("result: assemble from reports"):
                result = self.build_result_from_reports(
                    config,
                    sweep_report,
                    single_report,
                    solve_cache_dir=_magneto2d_summary_cache_dir(solve_cache_dir),
                    pipeline_stage=pipeline_stage,
                    solve_mesh_artifact=solve_mesh_artifact,
                    solve_mesh_key=solve_mesh_key,
                    launch_surface=self._launch_surface,
                )
            # The reports' times add up every position's solver process, which
            # run in parallel; a 4-minute run summed to over 20 minutes. Report
            # this call's wall-clock time and keep the sum as solver CPU time.
            wall_time_s = round(time.perf_counter() - solve_started, 3)
            result.summary.solve_time_s = wall_time_s
            result.solve_metadata.solve_time_s = wall_time_s
            _emit_solver_timing(
                on_progress,
                "result_packaging",
                "Result packaging",
                (time.perf_counter() - result_start) * 1000.0,
            )
            return result

        try:
            solve_params = config.solve_params
            if solve_params is None:
                raise ValueError("magneto2d solve requires solve_params")
            mesh_source = getattr(solve_params, "mesh_source", "native")
            mesher = getattr(solve_params, "mesher", "magnetomesh")
            uses_remesh_per_step = getattr(solve_params, "rotor_rotation_model", "fixed_mesh") == "remesh_per_step"
            per_angle_gmsh_mesh = mesh_source == "native" and mesher in {"gmsh", "triangle", "magnetomesh"} and uses_remesh_per_step
            solve_mesh_artifact = None if uses_remesh_per_step else get_cached_solve_mesh_artifact(solve_mesh_key, config)
            if per_angle_gmsh_mesh:
                sweep_report, single_report = self._solve_with_per_angle_gmsh_meshes(
                    config,
                    solve_cache_dir=solve_cache_dir,
                    on_progress=on_progress,
                    clockwise_positive=self._launch_surface,
                )
                _, progress_avg_torque, progress_torque_metric = _select_magneto2d_torque_series(
                    sweep_report["sweep"],
                    solve_params.torque_method,
                )
                progress_avg_torque = _torque_in_ui_direction(
                    progress_avg_torque,
                    clockwise_positive=self._launch_surface,
                    metric=progress_torque_metric,
                    outer_rotor=is_outer_rotor(config),
                )
                if on_progress is not None:
                    on_progress(
                        estimate_magneto2d_sweep_positions(config) + 1,
                        estimate_magneto2d_sweep_positions(config) + 1,
                        progress_avg_torque,
                        "magneto2d_complete",
                        None,
                    )
                return build_result_from_reports_with_timing(
                    sweep_report,
                    single_report,
                    pipeline_stage="field_solve",
                    solve_mesh_artifact=solve_mesh_artifact if isinstance(solve_mesh_artifact, dict) else None,
                    solve_mesh_key=solve_mesh_key,
                )
            if mesh_source == "native" and mesher in {"gmsh", "triangle", "magnetomesh"} and solve_mesh_artifact is None:
                gmsh_start = time.perf_counter()
                gmsh_mesh = run_gmsh_mesh_preview(config)
                _emit_solver_timing(
                    on_progress,
                    "gmsh_mesh",
                    "Mesh generation",
                    (time.perf_counter() - gmsh_start) * 1000.0,
                )
                solve_mesh_artifact = gmsh_mesh.get("solve_mesh_artifact")
                if not isinstance(solve_mesh_artifact, dict):
                    raise ValueError("The mesh preview did not include a solve mesh artifact")

            sweep_steps = estimate_magneto2d_sweep_positions(config)
            cogging_steps = estimate_magneto2d_cogging_positions(config)
            post_sweep_steps = sweep_steps + cogging_steps
            total_progress_steps = post_sweep_steps + 1
            pole_pairs = max(1, config.rotor.pole_count // 2)
            rated_speed_rpm = solve_params.rated_speed_rpm
            torque_method = solve_params.torque_method
            omega_elec_rad_s = 2.0 * math.pi * rated_speed_rpm / 60.0 * pole_pairs
            noload_flux_linkage_samples: dict[int, tuple[float, float, float, float]] = {}
            emit_live_back_emf = config.solve_options is None or config.solve_options.back_emf
            captured_field_line_frames: list[dict[str, Any]] = []

            def handle_native_progress(
                position: int,
                total: int,
                torque: float | None,
                elec_deg: float | None = None,
                psi_a_wb: float | None = None,
                psi_b_wb: float | None = None,
                psi_c_wb: float | None = None,
                field_line_frame: dict[str, object] | None = None,
                native_stage: str | None = None,
                solver_detail: dict[str, object] | None = None,
            ) -> None:
                if on_progress is None:
                    return

                stage = native_stage or "magneto2d_sweep"
                progress_position = position
                if stage == "magneto2d_cogging":
                    progress_position = sweep_steps + position
                elif stage == "magneto2d_iteration" and solver_detail is not None and solver_detail.get("parent_stage") == "magneto2d_cogging":
                    progress_position = sweep_steps + position

                phase_a_v = phase_b_v = phase_c_v = None
                if (
                    stage == "magneto2d_sweep"
                    and emit_live_back_emf
                    and elec_deg is not None
                    and psi_a_wb is not None
                    and psi_b_wb is not None
                    and psi_c_wb is not None
                ):
                    sample_key = int(round(elec_deg * 1000))
                    noload_flux_linkage_samples[sample_key] = (
                        elec_deg,
                        psi_a_wb,
                        psi_b_wb,
                        psi_c_wb,
                    )
                    live_back_emf = _estimate_live_back_emf_at_angle(
                        sample_key,
                        noload_flux_linkage_samples,
                        omega_elec_rad_s,
                    )
                    if live_back_emf is not None:
                        phase_a_v, phase_b_v, phase_c_v = live_back_emf

                progress_field_line_frame = field_line_frame
                if field_line_frame is not None:
                    frame_payload = dict(field_line_frame)
                    if not isinstance(frame_payload.get("field_frame_artifact"), dict):
                        try:
                            angle_candidate: Any = frame_payload.get(
                                "angle_deg",
                                elec_deg if elec_deg is not None else position,
                            )
                            frame_angle = float(angle_candidate)
                        except (TypeError, ValueError):
                            frame_angle = float(position)
                        artifact_ref = field_artifacts.write_field_line_frame_artifact(
                            frame_payload,
                            _magneto2d_raw_cache_dir(solve_cache_dir),
                            pos_idx=max(0, len(captured_field_line_frames)),
                            elec_angle_deg=frame_angle,
                        )
                        if artifact_ref is not None:
                            frame_payload["field_frame_artifact"] = artifact_ref
                            frame_payload.setdefault("full_field_frame_artifact", artifact_ref)
                    captured_field_line_frames.append(_slim_captured_field_frame(frame_payload))
                    progress_field_line_frame = _slim_progress_field_frame(frame_payload)

                progress_args = (
                    progress_position,
                    total_progress_steps,
                    torque,
                    stage,
                    elec_deg,
                    phase_a_v,
                    phase_b_v,
                    phase_c_v,
                )
                if solver_detail is not None:
                    on_progress(*progress_args, progress_field_line_frame, solver_detail)
                elif progress_field_line_frame is not None:
                    on_progress(*progress_args, progress_field_line_frame)
                else:
                    on_progress(*progress_args)

            if on_progress is not None:
                on_progress(0, total_progress_steps, 0.0, "magneto2d_sweep", None)
            sweep_start = time.perf_counter()
            sweep_report = run_magneto2d_report(
                config,
                sweep=True,
                solve_mesh_artifact=solve_mesh_artifact,
                progress_callback=handle_native_progress if on_progress is not None else None,
                persist_artifacts_dir=_magneto2d_raw_cache_dir(solve_cache_dir),
                artifact_prefix="sweep",
            )
            _emit_solver_timing(
                on_progress,
                "magneto2d_sweep_process",
                "Magneto2D sweep process",
                (time.perf_counter() - sweep_start) * 1000.0,
            )
            _, progress_avg_torque, _ = _select_magneto2d_torque_series(
                sweep_report["sweep"],
                torque_method,
            )
            if on_progress is not None:
                on_progress(post_sweep_steps, total_progress_steps, progress_avg_torque, "magneto2d_single", None)
            single_start = time.perf_counter()
            single_report = run_magneto2d_report(
                config,
                sweep=False,
                solve_mesh_artifact=solve_mesh_artifact,
                persist_artifacts_dir=_magneto2d_raw_cache_dir(solve_cache_dir),
                artifact_prefix="single",
            )
            _emit_solver_timing(
                on_progress,
                "single_field_solve",
                "Single field solve",
                (time.perf_counter() - single_start) * 1000.0,
            )
            if on_progress is not None:
                on_progress(total_progress_steps, total_progress_steps, progress_avg_torque, "magneto2d_complete", None)
        except Magneto2DUnsupportedError as exc:
            raise ValueError(str(exc)) from exc

        result = build_result_from_reports_with_timing(
            sweep_report,
            single_report,
            pipeline_stage="field_solve",
            solve_mesh_artifact=solve_mesh_artifact if isinstance(solve_mesh_artifact, dict) else None,
            solve_mesh_key=solve_mesh_key,
        )
        if captured_field_line_frames:
            result.field_line_frames = _validated_field_line_frames(captured_field_line_frames)
        return result

    @staticmethod
    def _prepare_solve_cache_dir() -> Path | None:
        # Artifact ids are encoded relative to solve_cache_root(), so a cache
        # anywhere else could not serve field frames; no fallback root.
        try:
            solve_cache_base = field_artifacts.solve_cache_root()
            if solve_cache_base.exists():
                _prune_solve_cache(solve_cache_base)
            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S-%fZ")
            candidate = solve_cache_base / f"{SOLVE_CACHE_DIR_PREFIX}{timestamp}"
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except Exception:
            return None
