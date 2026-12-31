"""Launch-safe local tutorial routes for the public lessons.

Every route here is a thin wrapper over :mod:`backend.tutorial_fields` (the
teaching fixtures the lessons solve) plus the Lesson 1 2p/6s SPM sweep, which
runs through the same launch-surface Magneto2D solver the rest of the public API
uses. The query parameters and response bodies match the private app's
``/tutorials/*`` routes so the shared lesson components need no fork.

The SSE plumbing and the single-solve claim deliberately reuse
:mod:`backend.public_routes.solve` instead of the private app's copies, so the
public error shape and ``/solve/cancel`` semantics stay uniform across the
public surface.
"""

from __future__ import annotations

import asyncio
import math
import time
import weakref
from functools import lru_cache
from types import SimpleNamespace
from typing import Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse

from backend.airgap_sampling import (
    airgap_band_radii_from_mesh_info,
    sample_airgap_midpoint_records_from_mesh,
)
from backend.drive_performance import efficiency_map, torque_speed_envelope
from backend.field_artifacts import (
    read_field_line_frame_artifact,
    resolve_solve_cache_artifact_id,
)
from backend.field_composition import solve_armature_field_sweep, solve_pm_field_sweep
from backend.flux_linkage_map import MapStore, map_scope_key, run_flux_linkage_map
from backend.gmsh_solver import GmshUnavailableError
from backend.learning_progress import read_completed_lessons, update_completed_lessons
from backend.loss_breakdown import operating_point_losses
from backend.magneto2d_adapter import (
    Magneto2DExecutionError,
    Magneto2DUnsupportedError,
    run_magneto2d_mesh_preview,
)
from backend.models import IronLoss, MotorConfig, SolveOptionsConfig
from backend.models.config import WireSpec
from backend.models.performance import DriveLimits
from backend.models.thermal import ThermalInputs, ThermalResult
from backend.preview import generate_preview
from backend.public_field_playback import (
    FLUX_SCALE_MAX_T,
    add_flux_line_layers,
    build_public_field_playback,
)
from backend.public_material_catalog import MAGNET_SOLVER_INPUTS
from backend.public_routes.solve import (
    _ACTIVE_SOLVE,
    _claim_solve,
    _public_field_frame_descriptors,
    _public_result_payload,
    _raise_if_server_stopping,
    _release_after_worker,
    _release_solve,
    _run_solver_thread,
    _SolveLaneStream,
    _sse_event,
    _stream_error_payload,
    _wait_for_worker,
)
from backend.solve_workspace import user_data_root
from backend.solver import Magneto2DSolver
from backend.solver_contract import SolveCancelledError
from backend.thermal_network import INSULATION_LIMIT_C, thermal_estimate
from backend.tutorial_coil_field import COIL_MAX_AMPERE_TURNS, run_coil_field_fixture
from backend.tutorial_fields import (
    encode_sweep_response,
    run_airgap_tax_fixture,
    run_current_field_fixture,
    run_field_force_fixture,
    run_field_force_motor_fixture,
    run_follow_flux_fixture,
    run_iron_saturation_fixture,
    run_iron_saturation_spm_tooth_fixture,
    run_iron_saturation_tooth_fixture,
    run_linear_motor_capstone_fixture,
    run_rotating_field_motor_fixture,
    run_rotating_field_motor_sweep,
    run_rotating_field_sweep,
    run_rotor_chase_fixture,
    run_three_phase_motor_fixture,
    run_three_phase_motor_sweep,
)
from backend.winding_resistance import winding_resistance

router = APIRouter()


@router.get("/tutorials/progress", tags=["tutorials"])
async def tutorial_progress() -> dict[str, list[str]]:
    """Return the lessons marked complete on this computer."""

    return {"completed": await asyncio.to_thread(read_completed_lessons)}


@router.post("/tutorials/progress", tags=["tutorials"])
async def save_tutorial_progress(
    add: list[str] = Body(default_factory=list, max_length=64),
    remove: list[str] = Body(default_factory=list, max_length=64),
) -> dict[str, list[str]]:
    """Mark lessons complete (``add``) or not complete (``remove``) on this computer."""

    try:
        return {"completed": await asyncio.to_thread(update_completed_lessons, add, remove)}
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Lesson progress could not be saved") from exc


def _encoded_sweep(run_sweep: Any, **kwargs: Any) -> Response:
    """Solve a lesson sweep and encode it in the worker thread.

    Returning the dict would send some 200 MB through FastAPI's encoder on the
    event loop; the compact bytes carry the shared mesh once.
    """

    return Response(content=encode_sweep_response(run_sweep(**kwargs)), media_type="application/json")


# A lesson that solves a motor claims the app's one solve lane and runs the
# solve on the solve routes' worker thread (``_run_solver_thread``). The lane is
# freed only when that worker has returned, also after a timeout or a cancel.
def _release_lesson_solve(solver: Magneto2DSolver, worker: asyncio.Future[Any] | None) -> None:
    """Stop a lesson's worker if it still runs, and free the solve lane once it has returned."""

    if worker is not None and not worker.done():
        solver.cancel_active_solve()
    _release_after_worker(solver, worker)


def _lesson_solve_cancelled(exc: SolveCancelledError) -> HTTPException:
    """A cancelled lesson solve is answered as cancelled, not as an unexpected error."""

    return HTTPException(status_code=409, detail=_stream_error_payload(exc))


LESSON_ONE_DEFAULT_AIRGAP_MM = 1.0
LESSON_ONE_DEFAULT_MAGNET_ARC_PCT = 74.0
LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM = 4.0
LESSON_ONE_TOOTH_SHOE_HEIGHT_MM = 2.5
LESSON_ONE_TOOTH_SHOE_OVERHANG_MM = 1.5
LESSON_ONE_SOLVE_POSITIONS = 96
LESSON_ONE_ROTOR_STEP_DEG = 360 / LESSON_ONE_SOLVE_POSITIONS


def _lesson_one_tutorial_config(*, tooth_shoe_enabled: bool = True) -> MotorConfig:
    """Return the balanced three-phase Lesson 8 2p/6s SPM configuration.

    Lesson 8 enables stator tooth shoes (2.5 mm tall, 1.5 mm overhang per side)
    so the 2D Magneto2D model matches its 3D machine 1:1. Downstream
    lessons that vary slot counts up to 24 slots pass ``tooth_shoe_enabled=False``.
    """

    # model_validate so the nested dicts type-check: mypy flags the kwargs
    # form as dict-vs-model mismatches even though pydantic coerces both.
    return MotorConfig.model_validate(dict(
        schema_version="1.0",
        topology="SPM",
        stator={
            "OD_mm": 120,
            "ID_mm": 74,
            "slot_count": 6,
            "stack_length_mm": 40,
            # Six equal slots support a balanced A/C/B, +/- phase-belt map.
            # The compact mouth and tooth widths keep each teaching slot
            # distinct at the 74 mm bore without crowding adjacent teeth, and
            # the bore shoe matches the 3D machine's semi-closed tooth tips.
            "slot_opening_mm": 12,
            "tooth_width_mm": 16,
            "yoke_thickness_mm": 12,
            "tooth_shoe_enabled": tooth_shoe_enabled,
            "tooth_shoe_height_mm": LESSON_ONE_TOOTH_SHOE_HEIGHT_MM,
            "tooth_shoe_overhang_mm": LESSON_ONE_TOOTH_SHOE_OVERHANG_MM,
        },
        rotor={
            "OD_mm": 64,
            "ID_mm": 18,
            "magnet_thickness_mm": 4,
            "magnet_width_mm": 79,
            "pole_count": 2,
            "magnet_embrace": 0.74,
            "bridge_thickness_mm": 1.5,
        },
        winding={
            "type": "concentrated",
            "turns_per_coil": 36,
            "layers": 1,
            "parallel_paths": 1,
        },
        materials={
            "stator_steel": "M350-50A",
            "rotor_steel": "M350-50A",
            "magnet_grade": "N42",
            "conductor": "copper",
        },
        solve_params={
            "solve_quality": "custom",
            "rotor_sweep_range_deg": 360,
            "rotor_step_deg": LESSON_ONE_ROTOR_STEP_DEG,
            "mesh_density": "coarse",
            "mesh_source": "native",
            "largest_element_mm": 2.0,
            "mesher": "magnetomesh",
            # Native SPM sweeps must regenerate and retag the mesh at
            # each rotor angle. Reusing the imported mesh would leave the
            # magnets at the as-meshed angle and is rejected by Magneto2D.
            "rotor_rotation_model": "remesh_per_step",
            "current_amplitude_A": 7,
            "current_amplitude_convention": "peak",
            "current_angle_deg": 0,
            "rated_speed_rpm": 1200,
        },
        solve_options={
            "torque_sweep": True,
            "back_emf": False,
            "flux_density": True,
            "cogging_torque": False,
            "thd_analysis": False,
        },
    ))


def _apply_lesson_one_geometry_settings(
    config: MotorConfig,
    airgap_mm: float,
    magnet_arc_pct: float,
    magnet_thickness_mm: float,
) -> None:
    stator_inner_radius_mm = config.stator.ID_mm / 2.0
    magnet_outer_radius_mm = stator_inner_radius_mm - airgap_mm
    magnet_inner_radius_mm = magnet_outer_radius_mm - magnet_thickness_mm
    if magnet_inner_radius_mm <= (config.rotor.ID_mm or 0.0) / 2.0:
        raise ValueError("Lesson geometry leaves no room for the rotor core.")

    pole_pitch_rad = (2.0 * math.pi) / max(1, config.rotor.pole_count)
    magnet_embrace = magnet_arc_pct / 100.0
    magnet_center_radius_mm = (magnet_inner_radius_mm + magnet_outer_radius_mm) / 2.0

    config.rotor.OD_mm = magnet_inner_radius_mm * 2.0
    config.rotor.magnet_thickness_mm = magnet_thickness_mm
    config.rotor.magnet_embrace = magnet_embrace
    config.rotor.magnet_width_mm = magnet_center_radius_mm * pole_pitch_rad * magnet_embrace


def _apply_lesson_one_solve_settings(
    config: MotorConfig,
    phase_current_a: float,
    current_angle_deg: float,
) -> None:
    if config.solve_params is None:
        return
    config.solve_params.current_amplitude_A = phase_current_a
    config.solve_params.current_angle_deg = current_angle_deg


def _lesson_one_field_composition_config(
    phase_current_a: float,
    current_angle_deg: float,
    airgap_mm: float,
    magnet_arc_pct: float,
    magnet_thickness_mm: float,
    mesh_density: Literal["coarse", "normal", "fine"],
) -> MotorConfig:
    """Build the same 2p/6s operating point for a source-separated sweep."""

    config = _lesson_one_tutorial_config()
    _apply_lesson_one_geometry_settings(config, airgap_mm, magnet_arc_pct, magnet_thickness_mm)
    _apply_lesson_one_solve_settings(config, phase_current_a, current_angle_deg)
    assert config.solve_params is not None
    config.solve_params.mesh_density = mesh_density
    config.solve_options = SolveOptionsConfig(
        torque_sweep=True,
        back_emf=False,
        flux_density=True,
        cogging_torque=False,
        thd_analysis=False,
    )
    return config


def _public_lesson_one_field_composition_payload(response: dict[str, Any]) -> dict[str, Any]:
    """Expose renderable artifact ids and numeric facts without local paths."""

    frames = _public_field_frame_descriptors(response.get("frames"))
    # A 36-bin profile repeated across 48 frames is unnecessary here: Lesson 9
    # preserves the user's selected angle when switching sources and can use
    # the retained max/mean summary for its initial best-frame fallback.
    for frame in frames:
        frame.pop("airgap_brbt", None)
    return {
        "schema_version": response.get("schema_version"),
        "cache_hit": bool(response.get("cache_hit")),
        "source": response.get("source"),
        "magnet_remanence_scale": response.get("magnet_remanence_scale"),
        "current_amplitude_A": response.get("current_amplitude_A"),
        "current_angle_deg": response.get("current_angle_deg"),
        "frame_count": len(frames),
        "elapsed_s": response.get("elapsed_s"),
        "frames": frames,
    }


def _lesson_one_solve_payload(result: Any) -> dict[str, Any]:
    """Scrub a Lesson 1 solve result and tag it with the sweep's teaching facts.

    The private app builds this from its own ``_solve_result_complete_payload``;
    the public app routes it through the shared public sanitizer instead so the
    lesson stream cannot ship a field the rest of the public surface withholds.
    """

    payload = _public_result_payload(result)
    torque_waveform = getattr(result, "torque_waveform", None)
    angles = getattr(torque_waveform, "electrical_angle_deg", None) if torque_waveform else None
    field_frames = getattr(result, "field_line_frames", None) or []
    payload["tutorial_solve"] = {
        "mode": "balanced",
        "sweep_range_deg": 360,
        "rotor_step_deg": LESSON_ONE_ROTOR_STEP_DEG,
        "positions": len(angles or []),
        "field_frame_count": len(field_frames),
    }
    return payload


@router.get("/tutorials/follow-the-flux/solve", tags=["tutorials"])
async def follow_flux_solve(
    steel_return: bool = Query(False),
    steel_shape: Literal["bar", "plate", "puck"] = Query("bar"),
    steel_center_x_mm: float = Query(28.0, ge=-44.0, le=44.0),
    steel_center_y_mm: float = Query(0.0, ge=-28.0, le=28.0),
    magnet_center_x_mm: float = Query(0.0, ge=-30.0, le=30.0),
    magnet_center_y_mm: float = Query(0.0, ge=-26.0, le=26.0),
    magnet_angle_deg: float = Query(0.0, ge=-180.0, le=180.0),
    magnet2_enabled: bool = Query(False),
    magnet2_center_x_mm: float = Query(44.0, ge=-44.0, le=44.0),
    magnet2_center_y_mm: float = Query(0.0, ge=-26.0, le=26.0),
    magnet2_angle_deg: float = Query(0.0, ge=-180.0, le=180.0),
    steel_angle_deg: float = Query(0.0, ge=-180.0, le=180.0),
    mesh_density: Literal["coarse", "normal", "fine"] = Query("normal"),
) -> dict[str, Any]:
    """Solve the Lesson 1 field fixture with or without its steel return path."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                run_follow_flux_fixture,
                steel_return=steel_return,
                steel_shape=steel_shape,
                steel_center_x_mm=steel_center_x_mm,
                steel_center_y_mm=steel_center_y_mm,
                magnet_center_x_mm=magnet_center_x_mm,
                magnet_center_y_mm=magnet_center_y_mm,
                magnet_angle_deg=magnet_angle_deg,
                magnet2_enabled=magnet2_enabled,
                magnet2_center_x_mm=magnet2_center_x_mm,
                magnet2_center_y_mm=magnet2_center_y_mm,
                magnet2_angle_deg=magnet2_angle_deg,
                steel_angle_deg=steel_angle_deg,
                mesh_density=mesh_density,
                solve=True,
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Follow-the-flux solve timed out after 120s")
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/airgap-tax/solve", tags=["tutorials"])
async def airgap_tax_solve(
    airgap_mm: float = Query(4.0, ge=0.5, le=8.0),
) -> dict[str, Any]:
    """Solve the Lesson 2 magnet and U-core fixture at the requested airgap."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                run_airgap_tax_fixture,
                airgap_mm=airgap_mm,
                mesh_density="normal",
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Airgap-tax solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@lru_cache(maxsize=64)
def _cached_current_field_solve(current_a: float) -> dict[str, Any]:
    return run_current_field_fixture(current_a=current_a, mesh_density="normal")


@lru_cache(maxsize=64)
def _cached_iron_saturation_solve(current_a: float) -> dict[str, Any]:
    return run_iron_saturation_fixture(current_a=current_a, mesh_density="normal")


@lru_cache(maxsize=64)
def _cached_iron_saturation_tooth_solve(current_a: float) -> dict[str, Any]:
    return run_iron_saturation_tooth_fixture(current_a=current_a, mesh_density="normal")


@lru_cache(maxsize=64)
def _cached_iron_saturation_spm_tooth_solve(current_a: float) -> dict[str, Any]:
    return run_iron_saturation_spm_tooth_fixture(current_a=current_a, mesh_density="normal")


@router.get("/tutorials/current-field/solve", tags=["tutorials"])
async def current_field_solve(
    current_a: float = Query(8.0, ge=-20.0, le=20.0),
) -> dict[str, Any]:
    """Solve the Lesson 3 straight-conductor fixture at the requested current."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_cached_current_field_solve, round(current_a, 3)),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Current-field solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/coil-field/solve", tags=["tutorials"])
async def coil_field_solve(
    ampere_turns: float = Query(40.0, gt=0.0, le=COIL_MAX_AMPERE_TURNS),
) -> dict[str, Any]:
    """Solve the units primer's straight coil in air at the requested ampere-turns."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(run_coil_field_fixture, ampere_turns=ampere_turns, mesh_density="normal"),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Coil-field solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/iron-saturation/solve", tags=["tutorials"])
async def iron_saturation_solve(
    current_a: float = Query(100.0, ge=0.0, le=1200.0),
) -> dict[str, Any]:
    """Solve the Lesson 4 nonlinear M350-50A ring at the requested current."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_cached_iron_saturation_solve, round(current_a, 3)),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Iron-saturation solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/iron-saturation/tooth/solve", tags=["tutorials"])
async def iron_saturation_tooth_solve(
    current_a: float = Query(8.0, ge=0.0, le=20.0),
) -> dict[str, Any]:
    """Solve the Lesson 4 concentrated winding and nonlinear motor tooth."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_cached_iron_saturation_tooth_solve, round(current_a, 3)),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Iron-tooth solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/iron-saturation/spm-tooth/solve", tags=["tutorials"])
async def iron_saturation_spm_tooth_solve(
    current_a: float = Query(0.0, ge=0.0, le=20.0),
) -> dict[str, Any]:
    """Solve the Lesson 4 wound tooth facing an N42 surface magnet."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_cached_iron_saturation_spm_tooth_solve, round(current_a, 3)),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="SPM-tooth solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@lru_cache(maxsize=96)
def _cached_field_force_solve(current_a: float, pole_gap_mm: float) -> dict[str, Any]:
    return run_field_force_fixture(
        current_a=current_a,
        pole_gap_mm=pole_gap_mm,
        mesh_density="normal",
    )


@lru_cache(maxsize=96)
def _cached_field_force_motor_solve(
    current_a: float,
    loop_angle_deg: float,
    pole_gap_mm: float,
) -> dict[str, Any]:
    return run_field_force_motor_fixture(
        current_a=current_a,
        loop_angle_deg=loop_angle_deg,
        pole_gap_mm=pole_gap_mm,
        mesh_density="normal",
    )


@lru_cache(maxsize=96)
def _cached_field_force_wire_only_solve(current_a: float, pole_gap_mm: float) -> dict[str, Any]:
    return run_field_force_fixture(
        current_a=current_a,
        pole_gap_mm=pole_gap_mm,
        wire_only=True,
        mesh_density="normal",
    )


@lru_cache(maxsize=64)
def _cached_field_force_magnet_only_solve(pole_gap_mm: float) -> dict[str, Any]:
    payload = run_field_force_fixture(
        current_a=0.0,
        pole_gap_mm=pole_gap_mm,
        mesh_density="normal",
    )
    payload["magnet_only"] = True
    return payload


@router.get("/tutorials/field-force/solve", tags=["tutorials"])
async def field_force_solve(
    current_a: float = Query(8.0, ge=-20.0, le=20.0),
    pole_gap_mm: float = Query(8.0, ge=0.5, le=16.0),
) -> dict[str, Any]:
    """Solve the Lesson 4 current-carrying conductor between magnet poles."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _cached_field_force_solve,
                round(current_a, 3),
                round(pole_gap_mm, 3),
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Field-force solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/field-force/motor/solve", tags=["tutorials"])
async def field_force_motor_solve(
    current_a: float = Query(8.0, ge=-20.0, le=20.0),
    loop_angle_deg: float = Query(90.0, ge=0.0, le=360.0),
    pole_gap_mm: float = Query(8.0, ge=0.5, le=16.0),
) -> dict[str, Any]:
    """Run a fresh Lesson 4 FEM side-force solve and return loop torque."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _cached_field_force_motor_solve,
                round(current_a, 3),
                round(loop_angle_deg, 2),
                round(pole_gap_mm, 3),
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Motor-effect solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/field-force/wire-only/solve", tags=["tutorials"])
async def field_force_wire_only_solve(
    current_a: float = Query(8.0, ge=-20.0, le=20.0),
    pole_gap_mm: float = Query(8.0, ge=0.5, le=16.0),
) -> dict[str, Any]:
    """Solve only the conductor-current contribution on the Lesson 4 mesh."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _cached_field_force_wire_only_solve,
                round(current_a, 3),
                round(pole_gap_mm, 3),
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Wire-only field solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/field-force/magnet-only/solve", tags=["tutorials"])
async def field_force_magnet_only_solve(
    pole_gap_mm: float = Query(8.0, ge=0.5, le=16.0),
) -> dict[str, Any]:
    """Solve only the permanent-magnet contribution on the Lesson 4 mesh."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _cached_field_force_magnet_only_solve,
                round(pole_gap_mm, 3),
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Magnet-only field solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/chapter-1-capstone/solve", tags=["tutorials"])
async def chapter_one_capstone_solve(
    current_a: float = Query(0.0, ge=-20.0, le=20.0),
    airgap_mm: float = Query(8.0, ge=2.0, le=10.0),
    winding_spacing_mm: float = Query(18.0, ge=12.0, le=22.0),
    magnet_1: int = Query(1, ge=-1, le=1),
    magnet_2: int = Query(1, ge=-1, le=1),
    magnet_3: int = Query(1, ge=-1, le=1),
    magnet_4: int = Query(1, ge=-1, le=1),
) -> dict[str, Any]:
    """Solve the Chapter 1 linear actuator's PM and moving-winding field."""

    orientations = (magnet_1, magnet_2, magnet_3, magnet_4)
    if any(orientation == 0 for orientation in orientations):
        raise HTTPException(status_code=422, detail="Each magnet orientation must be -1 or 1")
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                run_linear_motor_capstone_fixture,
                current_a=current_a,
                airgap_mm=airgap_mm,
                magnet_orientations=orientations,
                winding_spacing_mm=winding_spacing_mm,
                mesh_density="normal",
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Linear-capstone solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/rotating-field/sweep", tags=["tutorials"])
async def rotating_field_sweep(
    peak_current_a: float = Query(8.0, gt=0.0, le=20.0),
) -> Response:
    """Solve one electrical revolution of the Lesson 6 two-phase field."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _encoded_sweep,
                run_rotating_field_sweep,
                peak_current_a=peak_current_a,
                mesh_density="normal",
            ),
            timeout=180.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Rotating-field sweep timed out after 180s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/rotating-field/motor-sweep", tags=["tutorials"])
async def rotating_field_motor_sweep(
    peak_current_a: float = Query(8.0, gt=0.0, le=20.0),
    phase_a_peak_a: float | None = Query(None, ge=0.0, le=20.0),
    phase_b_peak_a: float | None = Query(None, ge=0.0, le=20.0),
    field_component: Literal["combined", "stator", "rotor", "phase_a", "phase_b"] = Query("combined"),
    phase_sequence: Literal["forward", "reverse"] = Query("forward"),
) -> Response:
    """Solve one Lesson 7 four-pole source view over an electrical cycle."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _encoded_sweep,
                run_rotating_field_motor_sweep,
                peak_current_a=peak_current_a,
                phase_a_peak_a=phase_a_peak_a,
                phase_b_peak_a=phase_b_peak_a,
                field_component=field_component,
                mesh_density="normal",
                phase_sequence=phase_sequence,
            ),
            timeout=180.0,
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Rotating-field motor sweep timed out after 180s",
        )
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/rotating-field/motor-geometry", tags=["tutorials"])
async def rotating_field_motor_geometry() -> dict[str, Any]:
    """Return the real Lesson 7 motor geometry without waiting for its field sweep."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                run_rotating_field_motor_fixture,
                electrical_angle_deg=0.0,
                rotor_angle_deg=-15.0,
                peak_current_a=8.0,
                mesh_density="normal",
                solve=False,
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Rotating-field motor geometry timed out after 120s",
        )
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/three-phase-motor/sweep", tags=["tutorials"])
async def three_phase_motor_sweep(
    peak_current_a: float = Query(8.0, gt=0.0, le=20.0),
    field_component: Literal[
        "combined",
        "stator",
        "rotor",
        "phase_a",
        "phase_b",
        "phase_c",
        "open_c",
    ] = Query("combined"),
    phase_sequence: Literal["forward", "reverse"] = Query("forward"),
) -> Response:
    """Solve one Lesson 8 three-phase source view over an electrical cycle."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                _encoded_sweep,
                run_three_phase_motor_sweep,
                peak_current_a=peak_current_a,
                field_component=field_component,
                mesh_density="normal",
                phase_sequence=phase_sequence,
            ),
            timeout=180.0,
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Three-phase motor sweep timed out after 180s",
        )
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/three-phase-motor/geometry", tags=["tutorials"])
async def three_phase_motor_geometry() -> dict[str, Any]:
    """Return the exact Lesson 8 geometry without waiting for field solves."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                run_three_phase_motor_fixture,
                electrical_angle_deg=0.0,
                rotor_angle_deg=-15.0,
                peak_current_a=8.0,
                mesh_density="normal",
                solve=False,
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Three-phase motor geometry timed out after 120s",
        )
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/tutorials/rotor-chase/solve", tags=["tutorials"])
async def rotor_chase_solve(
    field_source: Literal["stator", "rotor", "combined"] = Query("combined"),
    rotor_angle_deg: float = Query(90.0, ge=-180.0, le=360.0),
    pole_gap_mm: float = Query(8.0, ge=2.0, le=16.0),
    source_kind: Literal["pm", "electromagnet"] = Query("pm"),
    source_current_a: float = Query(0.0, ge=-20.0, le=20.0),
) -> dict[str, Any]:
    """Solve the Lesson 6 PM or wound-pole source with the PM rotor."""

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                run_rotor_chase_fixture,
                field_source=field_source,
                rotor_angle_deg=rotor_angle_deg,
                pole_gap_mm=pole_gap_mm,
                source_kind=source_kind,
                source_current_a=source_current_a,
                mesh_density="normal",
            ),
            timeout=120.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Rotor-chase solve timed out after 120s")
    except (Magneto2DExecutionError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# Lesson 11 measures the 2p/6s teaching motor's constants. Speeds are scaled in
# the browser from this one reference speed: back-EMF is flux linkage times
# speed, so a second solve at another speed would return the same shape.
MOTOR_CONSTANTS_REFERENCE_RPM = 1000
# Twice Lesson 9's grid, so the played field turns in 3.75 degree steps.
MOTOR_CONSTANTS_SOLVE_POSITIONS = 96
MOTOR_CONSTANTS_MAX_CURRENT_A_RMS = 14.0
MotorConstantsMotor = Literal["inrunner", "outrunner"]
# Lesson 12 rewinds the teaching motor: the same slot and copper fill, fewer or
# more turns. The solver sees only ampere-turns, so the current allowed scales
# inversely with the turns.
MOTOR_CONSTANTS_DEFAULT_TURNS = 36
MOTOR_CONSTANTS_TURNS = (9, 18, 36, 72)
# Lesson 13 changes how full the slot is wound; the standard winding is 45% copper.
MOTOR_CONSTANTS_COPPER_FILLS = (0.30, 0.45, 0.60)
MotorConstantsKey = tuple[str, int, float]
_MOTOR_CONSTANTS_CACHE: dict[MotorConstantsKey, dict[str, Any]] = {}
_MOTOR_CONSTANTS_CACHE_LIMIT = 16
# The solved field frames behind each cached answer, for the playback route.
_MOTOR_CONSTANTS_FRAMES: dict[MotorConstantsKey, list[Any]] = {}
_RAD_PER_S_PER_KRPM = 1000.0 * 2.0 * math.pi / 60.0


def _motor_constants_outrunner_config() -> MotorConfig:
    """A drone-class 12-slot/14-pole outrunner, the bundled SPM outrunner example.

    Lesson 11 repeats its measurements on it to show that the relation between
    Kv and Kt does not depend on the motor: seven pole pairs, the rotor outside
    the stator, and a Kv some twenty times the teaching motor's.
    """

    return MotorConfig.model_validate(dict(
        schema_version="1.0",
        topology="SPM",
        rotor_layout="outer",
        stator={
            "OD_mm": 28.0,
            "ID_mm": 10.0,
            "slot_count": 12,
            "stack_length_mm": 6.0,
            "slot_opening_mm": 4.0,
            "tooth_width_mm": 2.0,
            "yoke_thickness_mm": 2.0,
        },
        rotor={
            "OD_mm": 35.0,
            "ID_mm": 31.8,
            "magnet_thickness_mm": 1.5,
            "magnet_width_mm": 5.78,
            "pole_count": 14,
            "magnet_embrace": 0.85,
        },
        winding={
            "type": "concentrated",
            "turns_per_coil": 12,
            "layers": 2,
            "parallel_paths": 1,
        },
        materials={
            "stator_steel": "M350-50A",
            "rotor_steel": "M350-50A",
            "magnet_grade": "N42",
            "conductor": "copper",
        },
        solve_params={
            "solve_quality": "custom",
            # One electrical cycle.
            "rotor_sweep_range_deg": 360,
            "rotor_step_deg": 360 / MOTOR_CONSTANTS_SOLVE_POSITIONS,
            "mesh_density": "coarse",
            "mesh_source": "native",
            "largest_element_mm": 0.6,
            "mesher": "magnetomesh",
            "rotor_rotation_model": "remesh_per_step",
            "current_amplitude_A": 0,
            "current_amplitude_convention": "peak",
            "current_angle_deg": 0,
            "rated_speed_rpm": MOTOR_CONSTANTS_REFERENCE_RPM,
        },
    ))


def _motor_constants_config(
    phase_current_a_rms: float,
    motor: MotorConstantsMotor = "inrunner",
    turns_per_coil: int | None = None,
) -> MotorConfig:
    """The Lesson 9 motor or the outrunner, spun unloaded or driven on the q-axis.

    Zero current asks for the no-load back-EMF sweep only; any other current
    asks for the loaded torque sweep only, so each request runs one sweep.
    ``turns_per_coil`` rewinds the Lesson 9 motor; its wire is left to be
    derived, so the copper fill of the slot stays the same.
    """

    config = (
        _motor_constants_outrunner_config()
        if motor == "outrunner"
        else _lesson_one_tutorial_config(tooth_shoe_enabled=False)
    )
    if turns_per_coil is not None:
        config.winding.turns_per_coil = turns_per_coil
    loaded = phase_current_a_rms > 0.0
    assert config.solve_params is not None
    config.solve_params.current_amplitude_A = phase_current_a_rms * math.sqrt(2.0)
    config.solve_params.current_angle_deg = 0.0
    config.solve_params.rated_speed_rpm = MOTOR_CONSTANTS_REFERENCE_RPM
    config.solve_params.rotor_step_deg = 360 / MOTOR_CONSTANTS_SOLVE_POSITIONS
    config.solve_options = SolveOptionsConfig(
        torque_sweep=loaded,
        back_emf=not loaded,
        flux_density=False,
        cogging_torque=False,
        thd_analysis=False,
    )
    return config


def _finite_or_none(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _field_line_frames_json(result: Any) -> Any:
    frames = getattr(result, "field_line_frames", None)
    if not isinstance(frames, list):
        return None
    return [frame.model_dump(mode="json") if hasattr(frame, "model_dump") else frame for frame in frames]


def _motor_constants_payload(
    result: Any,
    phase_current_a_rms: float,
    config: MotorConfig | None = None,
) -> dict[str, Any]:
    """Reduce a solve to the numbers Lesson 11 reads, in datasheet units.

    Voltages are line-to-line rms and currents are rms, as on a datasheet and
    in the Results view: Ke in V/krpm, Kv in rpm per peak line-to-line volt,
    Kt in N·m per rms ampere.
    """

    summary = result.summary
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "motor": "outrunner" if config is not None and config.rotor_layout == "outer" else "inrunner",
        "turns_per_coil": config.winding.turns_per_coil if config is not None else None,
        "pole_count": config.rotor.pole_count if config is not None else None,
        "slot_count": config.stator.slot_count if config is not None else None,
        # One descriptor per rotor position; the browser fetches the field at
        # the position it shows from /solve/field-frame/{artifact_id}.
        "field_line_frames": _public_field_frame_descriptors(_field_line_frames_json(result)),
        "phase_current_rms_A": phase_current_a_rms,
        "reference_speed_rpm": MOTOR_CONSTANTS_REFERENCE_RPM,
        "back_emf": None,
        "back_emf_line_line_rms_V": None,
        "Ke_V_per_krpm": None,
        "Kv_rpm_per_V": None,
        "avg_torque_Nm": None,
        "Kt_Nm_per_A_rms": None,
        "torque_waveform": None,
    }
    if phase_current_a_rms > 0.0:
        torque = _finite_or_none(getattr(summary, "avg_torque_Nm", None))
        waveform = getattr(result, "torque_waveform", None)
        if torque is None or waveform is None:
            raise ValueError("The loaded solve returned no torque.")
        payload["avg_torque_Nm"] = torque
        payload["Kt_Nm_per_A_rms"] = torque / phase_current_a_rms
        payload["torque_waveform"] = {
            "electrical_angle_deg": list(waveform.electrical_angle_deg),
            "torque_Nm": list(waveform.torque_Nm),
        }
        return payload

    # Stored as peak line-to-neutral volts per mechanical rad/s.
    ke = _finite_or_none(getattr(summary, "Ke_Vs_per_rad_mech", None))
    waveform = getattr(result, "back_emf_waveform", None)
    if ke is None or ke <= 0.0 or waveform is None:
        raise ValueError("The no-load solve returned no back-EMF.")
    ke_line_rms_per_krpm = ke * _RAD_PER_S_PER_KRPM * math.sqrt(3.0) / math.sqrt(2.0)
    payload["Ke_V_per_krpm"] = ke_line_rms_per_krpm
    payload["back_emf_line_line_rms_V"] = (
        ke_line_rms_per_krpm * MOTOR_CONSTANTS_REFERENCE_RPM / 1000.0
    )
    payload["Kv_rpm_per_V"] = 1000.0 / (math.sqrt(2.0) * ke_line_rms_per_krpm)
    payload["back_emf"] = {
        "electrical_angle_deg": list(waveform.electrical_angle_deg),
        "phase_a_V": list(waveform.phase_a_V),
        "phase_b_V": list(waveform.phase_b_V),
        "phase_c_V": list(waveform.phase_c_V),
    }
    return payload


def _lesson_frames_lost(frames: list[Any] | None) -> bool:
    """Whether a remembered solve's field frames have left the disk.

    The solver keeps only its latest few runs. A lesson that makes more
    solves than that would otherwise answer from memory and then find nothing
    left to draw the field from.
    """

    described = _field_line_frames_json(SimpleNamespace(field_line_frames=frames or []))
    if not described or not isinstance(described[0], dict):
        return False
    artifact_id = (described[0].get("field_frame_artifact") or {}).get("artifact_id")
    if not isinstance(artifact_id, str):
        return False
    try:
        return not resolve_solve_cache_artifact_id(artifact_id).is_file()
    except ValueError:
        return True


def _motor_constants_key(
    motor: MotorConstantsMotor,
    turns_per_coil: int | None,
    phase_current_a_rms: float,
) -> MotorConstantsKey:
    """Check a request's winding and current, and name its cached answer."""

    if turns_per_coil is None:
        turns = 0
    elif motor != "inrunner":
        raise HTTPException(status_code=400, detail="Only the 2p/6s motor can be rewound.")
    elif turns_per_coil not in MOTOR_CONSTANTS_TURNS:
        raise HTTPException(
            status_code=400,
            detail=f"Choose {', '.join(str(n) for n in MOTOR_CONSTANTS_TURNS)} turns per coil.",
        )
    else:
        # The same ampere-turns as the full current in the standard winding.
        limit = MOTOR_CONSTANTS_MAX_CURRENT_A_RMS * MOTOR_CONSTANTS_DEFAULT_TURNS / turns_per_coil
        if phase_current_a_rms > limit + 1e-9:
            raise HTTPException(
                status_code=400,
                detail=f"At {turns_per_coil} turns the lesson drives at most {limit:g} A rms.",
            )
        # The standard winding shares its answers with Lesson 11.
        turns = 0 if turns_per_coil == MOTOR_CONSTANTS_DEFAULT_TURNS else turns_per_coil
    return (motor, turns, round(phase_current_a_rms, 3))


@router.get("/tutorials/motor-constants/geometry", tags=["tutorials"])
async def motor_constants_geometry(
    motor: MotorConstantsMotor = Query("inrunner"),
    turns_per_coil: int | None = Query(None),
    copper_fill: float | None = Query(None),
) -> dict[str, Any]:
    """Lessons 11-13: a motor's design and its preview, as the Design view draws it.

    The preview's ``winding_resistance`` record gives the wire, the copper fill
    and the phase resistance of the winding asked for. ``copper_fill`` winds
    the 2p/6s motor's slot fuller or emptier with the same turns; the field
    solve does not depend on it, only the resistance does.
    """

    _motor_constants_key(motor, turns_per_coil, 0.0)
    config = _motor_constants_config(0.0, motor, turns_per_coil)
    if copper_fill is not None:
        if motor != "inrunner" or not any(
            math.isclose(copper_fill, choice) for choice in MOTOR_CONSTANTS_COPPER_FILLS
        ):
            raise HTTPException(
                status_code=400,
                detail="Choose a copper fill of 0.30, 0.45 or 0.60 for the 2p/6s motor.",
            )
        derived = await asyncio.to_thread(generate_preview, config)
        slot_area_mm2 = float(derived.metadata["winding_resistance"]["slot_area_mm2"])
        turn_area_mm2 = copper_fill * slot_area_mm2 / config.winding.turns_per_coil
        config.winding.wire = WireSpec(
            wire_bare_diameter_mm=math.sqrt(4.0 * turn_area_mm2 / math.pi),
            # A hair above the fill asked for, so rounding cannot fail the fit.
            slot_fill_limit=copper_fill + 0.01,
        )
    preview = await asyncio.to_thread(generate_preview, config)
    return {
        "schema_version": "1.0",
        "motor": motor,
        "config": config.model_dump(mode="json"),
        "geometry": preview.model_dump(mode="json"),
    }


@router.get("/tutorials/motor-constants/solve", tags=["tutorials"])
async def motor_constants_solve(
    phase_current_a_rms: float = Query(0.0, ge=0.0, le=MOTOR_CONSTANTS_MAX_CURRENT_A_RMS * 4),
    motor: MotorConstantsMotor = Query("inrunner"),
    turns_per_coil: int | None = Query(None),
) -> dict[str, Any]:
    """Lessons 11-12: no-load back-EMF at zero current, average torque otherwise."""

    if turns_per_coil is None and phase_current_a_rms > MOTOR_CONSTANTS_MAX_CURRENT_A_RMS:
        raise HTTPException(
            status_code=400,
            detail=f"The lesson drives at most {MOTOR_CONSTANTS_MAX_CURRENT_A_RMS:g} A rms.",
        )
    key = _motor_constants_key(motor, turns_per_coil, phase_current_a_rms)
    current = key[2]
    cached = _MOTOR_CONSTANTS_CACHE.get(key)
    if cached is not None and not _lesson_frames_lost(_MOTOR_CONSTANTS_FRAMES.get(key)):
        return cached
    config = _motor_constants_config(current, motor, turns_per_coil)
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        worker = _run_solver_thread(solver.solve, config)
        result = await _wait_for_worker(worker, timeout=300.0)
        payload = _motor_constants_payload(result, current, config)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Lesson 11 motor-constants solve timed out after 300s",
        ) from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    if len(_MOTOR_CONSTANTS_CACHE) >= _MOTOR_CONSTANTS_CACHE_LIMIT:
        oldest = next(iter(_MOTOR_CONSTANTS_CACHE))
        _MOTOR_CONSTANTS_CACHE.pop(oldest)
        _MOTOR_CONSTANTS_FRAMES.pop(oldest, None)
    _MOTOR_CONSTANTS_CACHE[key] = payload
    _MOTOR_CONSTANTS_FRAMES[key] = list(getattr(result, "field_line_frames", None) or [])
    return payload


def _motor_constants_playback_payload(manifest: dict[str, Any]) -> dict[str, Any]:
    """The playback manifest reduced to what the lesson draws: image ids per layer."""

    frames = []
    for frame in manifest["frames"]:
        layers = frame["compositions"]["resultant"]["layers"]
        frames.append({
            "angle_deg": frame["coordinate"],
            "layers": {name: layer["artifact_id"] for name, layer in layers.items()},
        })
    return {
        "schema_version": "1.0",
        "width_px": manifest["width_px"],
        "flux_scale_max_T": FLUX_SCALE_MAX_T,
        "frames": frames,
    }


_MOTOR_CONSTANTS_PLAYBACK_LOCK: asyncio.Lock | None = None


def _motor_constants_playback_lock() -> asyncio.Lock:
    """The lock that queues playback drawings, made on first use inside the running loop."""

    global _MOTOR_CONSTANTS_PLAYBACK_LOCK
    if _MOTOR_CONSTANTS_PLAYBACK_LOCK is None:
        _MOTOR_CONSTANTS_PLAYBACK_LOCK = asyncio.Lock()
    return _MOTOR_CONSTANTS_PLAYBACK_LOCK


@router.get("/tutorials/motor-constants/playback", tags=["tutorials"])
async def motor_constants_playback(
    phase_current_a_rms: float = Query(0.0, ge=0.0, le=MOTOR_CONSTANTS_MAX_CURRENT_A_RMS * 4),
    motor: MotorConstantsMotor = Query("inrunner"),
    turns_per_coil: int | None = Query(None),
) -> dict[str, Any]:
    """Lessons 11-12: the drawn field of a solve already made, one image set per rotor position.

    The images are the ones the Solve view plays, served by
    ``/solve/playback-frame/{artifact_id}``. Drawing them takes a few seconds,
    so the solve route answers first and the lesson asks for these afterwards.
    Each position also carries a ``flux_lines`` layer: the field as connected lines.
    """

    key = _motor_constants_key(motor, turns_per_coil, phase_current_a_rms)
    frames = _MOTOR_CONSTANTS_FRAMES.get(key)
    if not frames:
        raise HTTPException(status_code=404, detail="Solve this operating point first.")
    if _lesson_frames_lost(frames):
        # The solver has dropped this run's field: solve it again, then draw.
        await motor_constants_solve(phase_current_a_rms, motor, turns_per_coil)
        frames = _MOTOR_CONSTANTS_FRAMES.get(key) or []
    # One drawing at a time: two at once share the drawing workers, and the
    # one that loses comes back empty.
    async with _motor_constants_playback_lock():
        manifest, _retained = await asyncio.to_thread(
            build_public_field_playback, frames, mode="resultant_pm", draw_images=True
        )
        if manifest is not None:
            # The lessons can also show the field as connected lines.
            await asyncio.to_thread(add_flux_line_layers, frames, manifest)
    if manifest is None:
        raise HTTPException(status_code=500, detail="The field playback could not be drawn.")
    return _motor_constants_playback_payload(manifest)


# Lesson 14 changes what makes the field in the 2p/6s motor: the air gap, the
# magnet's thickness and grade, and the stator's back iron. Every variant is
# driven at the same 5 A rms, so the torques compare amp for amp.
# Lesson 15 drives the same variants far harder, to find where torque stops
# following current.
MAGNET_CIRCUIT_CURRENT_A_RMS = 5.0
MAGNET_CIRCUIT_CURRENTS_A_RMS = (5.0, 20.0, 40.0, 60.0, 80.0)
COPPER_DENSITY_KG_PER_MM3 = 8.96e-6
MAGNET_CIRCUIT_AIRGAPS_MM = (0.5, 1.0, 2.0)
MAGNET_CIRCUIT_MAGNET_THICKNESSES_MM = (2.0, 4.0, 8.0)
MAGNET_CIRCUIT_GRADES = ("N42", "N52")
MAGNET_CIRCUIT_BACK_IRONS_MM = (9.0, 12.0, 15.0, 18.0)
MAGNET_CIRCUIT_DEFAULT_GRADE = "N42"
MAGNET_CIRCUIT_DEFAULT_BACK_IRON_MM = 12.0
MagnetCircuitKey = tuple[float, float, str, float, float]
_MAGNET_CIRCUIT_CACHE: dict[MagnetCircuitKey, dict[str, Any]] = {}
_MAGNET_CIRCUIT_CACHE_LIMIT = 16
_MAGNET_CIRCUIT_FRAMES: dict[MagnetCircuitKey, list[Any]] = {}


def _magnet_circuit_choice(value: float, choices: tuple[float, ...], name: str, unit: str) -> float:
    for choice in choices:
        if math.isclose(value, choice, abs_tol=1e-6):
            return choice
    listed = ", ".join(f"{choice:g}" for choice in choices)
    raise HTTPException(status_code=400, detail=f"Choose {name} of {listed} {unit}.")


def _magnet_circuit_key(
    airgap_mm: float,
    magnet_thickness_mm: float,
    magnet_grade: str,
    back_iron_mm: float,
    phase_current_a_rms: float = MAGNET_CIRCUIT_CURRENT_A_RMS,
) -> MagnetCircuitKey:
    """Check a Lesson 14 or 15 request against the variants the lessons offer."""

    if magnet_grade not in MAGNET_CIRCUIT_GRADES:
        raise HTTPException(
            status_code=400,
            detail=f"Choose a magnet grade of {', '.join(MAGNET_CIRCUIT_GRADES)}.",
        )
    return (
        _magnet_circuit_choice(airgap_mm, MAGNET_CIRCUIT_AIRGAPS_MM, "an air gap", "mm"),
        _magnet_circuit_choice(
            magnet_thickness_mm, MAGNET_CIRCUIT_MAGNET_THICKNESSES_MM, "a magnet thickness", "mm"
        ),
        magnet_grade,
        _magnet_circuit_choice(back_iron_mm, MAGNET_CIRCUIT_BACK_IRONS_MM, "a back iron", "mm"),
        _magnet_circuit_choice(
            phase_current_a_rms, MAGNET_CIRCUIT_CURRENTS_A_RMS, "a phase current", "A rms"
        ),
    )


def _magnet_circuit_config(key: MagnetCircuitKey) -> MotorConfig:
    """The Lesson 9 motor with one variant's gap, magnet and back iron, driven on the q-axis.

    The stator's outer diameter is fixed, so a thicker back iron makes the
    slots shallower. The winding keeps its turns and its copper fill, so its
    wire gets thinner and its resistance rises.
    """

    airgap_mm, magnet_thickness_mm, magnet_grade, back_iron_mm, phase_current_a_rms = key
    config = _motor_constants_config(phase_current_a_rms)
    if (
        airgap_mm != LESSON_ONE_DEFAULT_AIRGAP_MM
        or magnet_thickness_mm != LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM
    ):
        _apply_lesson_one_geometry_settings(
            config, airgap_mm, LESSON_ONE_DEFAULT_MAGNET_ARC_PCT, magnet_thickness_mm
        )
    config.materials.magnet_grade = magnet_grade
    config.stator.yoke_thickness_mm = back_iron_mm
    return config


def _triangle_area_mm2(nodes: list[Any], triangle: list[int]) -> float:
    (ax, ay), (bx, by), (cx, cy) = (nodes[index][:2] for index in triangle[:3])
    return abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2.0


def _magnet_circuit_field_readings(frame: dict[str, Any]) -> dict[str, float | None]:
    """Readings from one solved field: the gap under a magnet, the back iron and the teeth.

    The gap reading is the mean radial flux density at mid-gap over the part
    of the circle that faces a magnet (above half the peak). The back-iron
    and tooth readings are the flux density that the busiest tenth of each exceeds,
    by area: a mesh has far more elements at the tooth tips than in the tooth.
    """

    readings: dict[str, float | None] = {
        "gap_field_T": None, "back_iron_field_T": None, "tooth_field_T": None,
    }
    regions = [str(region).lower() for region in frame.get("regions") or []]
    band = airgap_band_radii_from_mesh_info(frame.get("mesh_info"))
    if band is not None:
        records = sample_airgap_midpoint_records_from_mesh(
            nodes_mm=frame.get("nodes_mm") or [],
            triangles=frame.get("triangles") or [],
            regions=regions,
            element_bx_t=frame.get("element_bx_t") or [],
            element_by_t=frame.get("element_by_t") or [],
            airgap_inner_radius_mm=band[0],
            airgap_outer_radius_mm=band[1],
            sample_count=360,
        )
        radial = [abs(float(value)) for value in (records or {}).get("b_radial_t") or []]
        if radial:
            under_magnet = [value for value in radial if value > 0.5 * max(radial)]
            readings["gap_field_T"] = sum(under_magnet) / len(under_magnet)
    nodes = frame.get("nodes_mm") or []
    magnitudes = frame.get("element_b_mag_t") or []
    for name, tag in (("back_iron_field_T", "stator_yoke"), ("tooth_field_T", "stator_tooth")):
        steel = sorted(
            (float(value), _triangle_area_mm2(nodes, triangle))
            for region, value, triangle in zip(regions, magnitudes, frame.get("triangles") or [])
            if region == tag and isinstance(value, (int, float)) and math.isfinite(value)
        )
        total_mm2 = sum(area for _, area in steel)
        counted_mm2 = 0.0
        for value, area in reversed(steel):
            readings[name] = value
            counted_mm2 += area
            if counted_mm2 >= (0.1 - 1.0e-9) * total_mm2:
                break
    return readings


def _winding_copper_mass_kg(winding: dict[str, Any]) -> float | None:
    """The mass of copper in all three windings, end turns included."""

    values = [
        _finite_or_none(winding.get(name))
        for name in ("series_turns_per_phase", "mean_turn_length_mm", "turn_copper_area_mm2")
    ]
    if any(value is None for value in values):
        return None
    turns, turn_length_mm, turn_area_mm2 = values
    paths = _finite_or_none(winding.get("parallel_paths")) or 1.0
    return 3.0 * turns * paths * turn_length_mm * turn_area_mm2 * COPPER_DENSITY_KG_PER_MM3  # type: ignore[operator]


def _magnet_circuit_first_frame(result: Any) -> dict[str, Any] | None:
    """The first solved rotor position, read back from the solve cache."""

    frames = _field_line_frames_json(result)
    if not frames or not isinstance(frames[0], dict):
        return None
    artifact_id = (frames[0].get("field_frame_artifact") or {}).get("artifact_id")
    if not isinstance(artifact_id, str):
        return frames[0] if frames[0].get("nodes_mm") else None
    try:
        payload = read_field_line_frame_artifact(resolve_solve_cache_artifact_id(artifact_id))
    except (OSError, ValueError):
        return None
    frame = payload.get("field_line_frame", payload)
    return frame if isinstance(frame, dict) else None


def _magnet_circuit_payload(
    result: Any,
    key: MagnetCircuitKey,
    config: MotorConfig,
    winding: dict[str, Any],
    readings: dict[str, float | None],
) -> dict[str, Any]:
    """Reduce a Lesson 14 or 15 solve to what the lessons read."""

    airgap_mm, magnet_thickness_mm, magnet_grade, back_iron_mm, phase_current_a_rms = key
    torque = _finite_or_none(getattr(result.summary, "avg_torque_Nm", None))
    if torque is None:
        raise ValueError("The solve returned no torque.")
    magnet_outer_radius_mm = config.stator.ID_mm / 2.0 - airgap_mm
    magnet_inner_radius_mm = magnet_outer_radius_mm - magnet_thickness_mm
    return {
        "schema_version": "1.0",
        "airgap_mm": airgap_mm,
        "magnet_thickness_mm": magnet_thickness_mm,
        "magnet_grade": magnet_grade,
        "back_iron_mm": back_iron_mm,
        "magnet_remanence_T": MAGNET_SOLVER_INPUTS[magnet_grade][1],
        # Cross-section of all the magnets: what the magnet material is bought by.
        "magnet_area_mm2": math.pi
        * (magnet_outer_radius_mm**2 - magnet_inner_radius_mm**2)
        * config.rotor.magnet_embrace,
        "pole_count": config.rotor.pole_count,
        "phase_current_rms_A": phase_current_a_rms,
        "avg_torque_Nm": torque,
        "Kt_Nm_per_A_rms": torque / phase_current_a_rms,
        "gap_field_T": readings.get("gap_field_T"),
        "back_iron_field_T": readings.get("back_iron_field_T"),
        "tooth_field_T": readings.get("tooth_field_T"),
        "phase_resistance_ohm": _finite_or_none(winding.get("phase_resistance_ohm")),
        "copper_mass_kg": _winding_copper_mass_kg(winding),
        "slot_area_mm2": _finite_or_none(winding.get("slot_area_mm2")),
        "field_line_frames": _public_field_frame_descriptors(_field_line_frames_json(result)),
    }


_MAGNET_CIRCUIT_QUERY = dict(
    airgap_mm=Query(LESSON_ONE_DEFAULT_AIRGAP_MM),
    magnet_thickness_mm=Query(LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM),
    magnet_grade=Query(MAGNET_CIRCUIT_DEFAULT_GRADE),
    back_iron_mm=Query(MAGNET_CIRCUIT_DEFAULT_BACK_IRON_MM),
    phase_current_a_rms=Query(MAGNET_CIRCUIT_CURRENT_A_RMS),
)


@router.get("/tutorials/magnet-circuit/geometry", tags=["tutorials"])
async def magnet_circuit_geometry(
    airgap_mm: float = _MAGNET_CIRCUIT_QUERY["airgap_mm"],
    magnet_thickness_mm: float = _MAGNET_CIRCUIT_QUERY["magnet_thickness_mm"],
    magnet_grade: str = _MAGNET_CIRCUIT_QUERY["magnet_grade"],
    back_iron_mm: float = _MAGNET_CIRCUIT_QUERY["back_iron_mm"],
    phase_current_a_rms: float = _MAGNET_CIRCUIT_QUERY["phase_current_a_rms"],
) -> dict[str, Any]:
    """Lesson 14: one variant's design and its preview, as the Design view draws it."""

    key = _magnet_circuit_key(
        airgap_mm, magnet_thickness_mm, magnet_grade, back_iron_mm, phase_current_a_rms
    )
    try:
        config = _magnet_circuit_config(key)
        preview = await asyncio.to_thread(generate_preview, config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "schema_version": "1.0",
        "motor": "inrunner",
        "config": config.model_dump(mode="json"),
        "geometry": preview.model_dump(mode="json"),
    }


@router.get("/tutorials/magnet-circuit/solve", tags=["tutorials"])
async def magnet_circuit_solve(
    airgap_mm: float = _MAGNET_CIRCUIT_QUERY["airgap_mm"],
    magnet_thickness_mm: float = _MAGNET_CIRCUIT_QUERY["magnet_thickness_mm"],
    magnet_grade: str = _MAGNET_CIRCUIT_QUERY["magnet_grade"],
    back_iron_mm: float = _MAGNET_CIRCUIT_QUERY["back_iron_mm"],
    phase_current_a_rms: float = _MAGNET_CIRCUIT_QUERY["phase_current_a_rms"],
) -> dict[str, Any]:
    """Lessons 14-15: torque at the asked current, the gap and steel fields, and the winding."""

    key = _magnet_circuit_key(
        airgap_mm, magnet_thickness_mm, magnet_grade, back_iron_mm, phase_current_a_rms
    )
    cached = _MAGNET_CIRCUIT_CACHE.get(key)
    if cached is not None and not _lesson_frames_lost(_MAGNET_CIRCUIT_FRAMES.get(key)):
        return cached
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        config = _magnet_circuit_config(key)
        preview = await asyncio.to_thread(generate_preview, config)
        winding = preview.metadata.get("winding_resistance") or {}
        worker = _run_solver_thread(solver.solve, config)
        result = await _wait_for_worker(worker, timeout=300.0)
        frame = await asyncio.to_thread(_magnet_circuit_first_frame, result)
        readings = _magnet_circuit_field_readings(frame) if frame is not None else {}
        payload = _magnet_circuit_payload(result, key, config, winding, readings)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Lesson 14 magnet-circuit solve timed out after 300s",
        ) from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    if len(_MAGNET_CIRCUIT_CACHE) >= _MAGNET_CIRCUIT_CACHE_LIMIT:
        oldest = next(iter(_MAGNET_CIRCUIT_CACHE))
        _MAGNET_CIRCUIT_CACHE.pop(oldest)
        _MAGNET_CIRCUIT_FRAMES.pop(oldest, None)
    _MAGNET_CIRCUIT_CACHE[key] = payload
    _MAGNET_CIRCUIT_FRAMES[key] = list(getattr(result, "field_line_frames", None) or [])
    return payload


@router.get("/tutorials/magnet-circuit/playback", tags=["tutorials"])
async def magnet_circuit_playback(
    airgap_mm: float = _MAGNET_CIRCUIT_QUERY["airgap_mm"],
    magnet_thickness_mm: float = _MAGNET_CIRCUIT_QUERY["magnet_thickness_mm"],
    magnet_grade: str = _MAGNET_CIRCUIT_QUERY["magnet_grade"],
    back_iron_mm: float = _MAGNET_CIRCUIT_QUERY["back_iron_mm"],
    phase_current_a_rms: float = _MAGNET_CIRCUIT_QUERY["phase_current_a_rms"],
) -> dict[str, Any]:
    """Lesson 14: the drawn field of a variant already solved, as the Lesson 11 playback route.

    Each position also carries a ``flux_lines`` layer: the field as connected lines.
    """

    key = _magnet_circuit_key(
        airgap_mm, magnet_thickness_mm, magnet_grade, back_iron_mm, phase_current_a_rms
    )
    frames = _MAGNET_CIRCUIT_FRAMES.get(key)
    if not frames:
        raise HTTPException(status_code=404, detail="Solve this variant first.")
    if _lesson_frames_lost(frames):
        # The solver has dropped this run's field: solve it again, then draw.
        await magnet_circuit_solve(
            airgap_mm, magnet_thickness_mm, magnet_grade, back_iron_mm, phase_current_a_rms
        )
        frames = _MAGNET_CIRCUIT_FRAMES.get(key) or []
    async with _motor_constants_playback_lock():
        manifest, _retained = await asyncio.to_thread(
            build_public_field_playback, frames, mode="resultant_pm", draw_images=True
        )
        if manifest is not None:
            # The lesson can also show the field as connected lines.
            await asyncio.to_thread(add_flux_line_layers, frames, manifest)
    if manifest is None:
        raise HTTPException(status_code=500, detail="The field playback could not be drawn.")
    return _motor_constants_playback_payload(manifest)


# Lesson 17 cuts the same stator, magnet material and copper fill into
# different numbers of slots and poles. Every build is driven to the same
# copper heat, so its torque reads straight across as torque for the heat.
SLOTS_POLES_HEAT_W = 10.0
# Slots, poles and back iron in mm: the builds the lesson offers.
SLOTS_POLES_BUILDS: tuple[tuple[int, int, float], ...] = (
    (6, 2, 12.0),
    (6, 2, 4.0),
    (12, 14, 12.0),
    (12, 14, 4.0),
    (12, 8, 4.0),
    (12, 10, 4.0),
    (24, 28, 3.0),
)
# The teeth together keep the width the six teeth of the 2p/6s motor have,
# and each slot mouth keeps its share of the slot pitch.
SLOTS_POLES_TOOTH_TOTAL_MM = 96.0
SLOTS_POLES_OPENING_SHARE = 0.30
SlotsPolesKey = tuple[int, int, float]
_SLOTS_POLES_CACHE: dict[SlotsPolesKey, dict[str, Any]] = {}
_SLOTS_POLES_FRAMES: dict[SlotsPolesKey, list[Any]] = {}


def _slots_poles_key(slots: int, poles: int, back_iron_mm: float) -> SlotsPolesKey:
    for build in SLOTS_POLES_BUILDS:
        if build[0] == slots and build[1] == poles and math.isclose(build[2], back_iron_mm, abs_tol=1e-6):
            return build
    listed = "; ".join(f"{s} slots, {p} poles, {iron:g} mm" for s, p, iron in SLOTS_POLES_BUILDS)
    raise HTTPException(status_code=400, detail=f"Choose one of the lesson's builds: {listed}.")


def _slots_poles_config(key: SlotsPolesKey, phase_current_a_rms: float) -> MotorConfig:
    """The Lesson 9 stator and rotor sizes with another slot count, pole count and back iron.

    The bore, outer diameter, stack, air gap, magnet thickness, the share of
    the rotor's circle the magnets cover, the turns per coil and the copper
    fill are all kept.
    """

    slots, poles, back_iron_mm = key
    config = _motor_constants_config(phase_current_a_rms)
    if key == (6, 2, MAGNET_CIRCUIT_DEFAULT_BACK_IRON_MM):
        return config
    config.stator.slot_count = slots
    config.rotor.pole_count = poles
    config.stator.tooth_width_mm = SLOTS_POLES_TOOTH_TOTAL_MM / slots
    config.stator.yoke_thickness_mm = back_iron_mm
    slot_pitch_mm = math.pi * config.stator.ID_mm / slots
    config.stator.slot_opening_mm = round(slot_pitch_mm * SLOTS_POLES_OPENING_SHARE, 2)
    _apply_lesson_one_geometry_settings(
        config,
        LESSON_ONE_DEFAULT_AIRGAP_MM,
        LESSON_ONE_DEFAULT_MAGNET_ARC_PCT,
        LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM,
    )
    return config


def _slots_poles_current_a_rms(winding: dict[str, Any]) -> float:
    """The rms phase current that makes the lesson's copper heat in this winding."""

    resistance = _finite_or_none(winding.get("phase_resistance_ohm"))
    if resistance is None or resistance <= 0.0:
        raise ValueError("The winding's resistance could not be formed.")
    return math.sqrt(SLOTS_POLES_HEAT_W / (3.0 * resistance))


def _slots_poles_payload(
    result: Any,
    key: SlotsPolesKey,
    phase_current_a_rms: float,
    winding: dict[str, Any],
    readings: dict[str, float | None],
) -> dict[str, Any]:
    """Reduce a Lesson 17 solve to what the lesson reads."""

    slots, poles, back_iron_mm = key
    torque = _finite_or_none(getattr(result.summary, "avg_torque_Nm", None))
    if torque is None:
        raise ValueError("The solve returned no torque.")
    waveform = getattr(result, "torque_waveform", None)
    samples = [float(value) for value in getattr(waveform, "torque_Nm", None) or []]
    slot_area = _finite_or_none(winding.get("slot_area_mm2"))
    return {
        "schema_version": "1.0",
        "slot_count": slots,
        "pole_count": poles,
        "back_iron_mm": back_iron_mm,
        "copper_heat_W": SLOTS_POLES_HEAT_W,
        "phase_current_rms_A": phase_current_a_rms,
        "avg_torque_Nm": torque,
        # Torque for the heat: every build makes the same copper heat.
        "Km_Nm_per_sqrt_W": torque / math.sqrt(SLOTS_POLES_HEAT_W),
        # Peak-to-peak swing of the torque over a cycle, as a share of its average.
        "torque_ripple_ratio": (max(samples) - min(samples)) / torque if samples and torque > 0.0 else None,
        "gap_field_T": readings.get("gap_field_T"),
        "back_iron_field_T": readings.get("back_iron_field_T"),
        "tooth_field_T": readings.get("tooth_field_T"),
        "phase_resistance_ohm": _finite_or_none(winding.get("phase_resistance_ohm")),
        "total_slot_area_mm2": None if slot_area is None else slot_area * slots,
        "mean_turn_length_mm": _finite_or_none(winding.get("mean_turn_length_mm")),
        # The share of each turn that lies in the stack, where it makes torque.
        "active_fraction": _finite_or_none(winding.get("active_fraction")),
        # Electrical cycles each second for each 1,000 rpm of the shaft.
        "electrical_Hz_per_krpm": poles / 2.0 * 1000.0 / 60.0,
        "field_line_frames": _public_field_frame_descriptors(_field_line_frames_json(result)),
    }


@router.get("/tutorials/slots-poles/geometry", tags=["tutorials"])
async def slots_poles_geometry(
    slots: int = Query(6), poles: int = Query(2), back_iron_mm: float = Query(12.0),
) -> dict[str, Any]:
    """Lesson 17: one build's design and its preview, as the Design view draws it."""

    key = _slots_poles_key(slots, poles, back_iron_mm)
    try:
        config = _slots_poles_config(key, 0.0)
        preview = await asyncio.to_thread(generate_preview, config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "schema_version": "1.0",
        "motor": "inrunner",
        "config": config.model_dump(mode="json"),
        "geometry": preview.model_dump(mode="json"),
    }


@router.get("/tutorials/slots-poles/solve", tags=["tutorials"])
async def slots_poles_solve(
    slots: int = Query(6), poles: int = Query(2), back_iron_mm: float = Query(12.0),
) -> dict[str, Any]:
    """Lesson 17: a build's torque at 10 W of copper heat, with its fields and its winding."""

    key = _slots_poles_key(slots, poles, back_iron_mm)
    cached = _SLOTS_POLES_CACHE.get(key)
    if cached is not None and not _lesson_frames_lost(_SLOTS_POLES_FRAMES.get(key)):
        return cached
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        preview = await asyncio.to_thread(generate_preview, _slots_poles_config(key, 0.0))
        winding = preview.metadata.get("winding_resistance") or {}
        current = _slots_poles_current_a_rms(winding)
        config = _slots_poles_config(key, current)
        worker = _run_solver_thread(solver.solve, config)
        result = await _wait_for_worker(worker, timeout=300.0)
        frame = await asyncio.to_thread(_magnet_circuit_first_frame, result)
        readings = _magnet_circuit_field_readings(frame) if frame is not None else {}
        payload = _slots_poles_payload(result, key, current, winding, readings)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504, detail="Lesson 17 slots-and-poles solve timed out after 300s"
        ) from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _SLOTS_POLES_CACHE[key] = payload
    _SLOTS_POLES_FRAMES[key] = list(getattr(result, "field_line_frames", None) or [])
    return payload


@router.get("/tutorials/slots-poles/playback", tags=["tutorials"])
async def slots_poles_playback(
    slots: int = Query(6), poles: int = Query(2), back_iron_mm: float = Query(12.0),
) -> dict[str, Any]:
    """Lesson 17: the drawn field of a build already solved, with its flux-line layer."""

    key = _slots_poles_key(slots, poles, back_iron_mm)
    frames = _SLOTS_POLES_FRAMES.get(key)
    if not frames:
        raise HTTPException(status_code=404, detail="Solve this build first.")
    if _lesson_frames_lost(frames):
        # The solver has dropped this run's field: solve it again, then draw.
        await slots_poles_solve(slots, poles, back_iron_mm)
        frames = _SLOTS_POLES_FRAMES.get(key) or []
    async with _motor_constants_playback_lock():
        manifest, _retained = await asyncio.to_thread(
            build_public_field_playback, frames, mode="resultant_pm", draw_images=True
        )
        if manifest is not None:
            await asyncio.to_thread(add_flux_line_layers, frames, manifest)
    if manifest is None:
        raise HTTPException(status_code=500, detail="The field playback could not be drawn.")
    return _motor_constants_playback_payload(manifest)


# Lesson 16 follows the copper heat of a held load out of the 2p/6s motor:
# winding, slot insulation, steel, housing, air. The cooling values are the
# app's illustrative still-air starter; the lesson changes how fast the housing
# sheds heat and how well the slot conducts it.
HEAT_PATH_AMBIENT_C = 25.0
HEAT_PATH_INSULATION_CLASS = "F"
HEAT_PATH_HOTSPOT_ALLOWANCE_K = 15.0
HeatPathCooling = Literal["still_air", "forced_air", "liquid_jacket"]
# Heat-transfer coefficient of the housing's outer surface, W/(m2 K).
HEAT_PATH_HOUSING_H_W_M2K: dict[str, float] = {
    "still_air": 10.0, "forced_air": 50.0, "liquid_jacket": 500.0,
}
# Conductivity of what fills the slot between the wires, W/(m K): varnish
# with air pockets, or a thermally conductive potting resin.
HEAT_PATH_SLOT_FILL_K_W_MK = {False: 0.2, True: 1.0}
HEAT_PATH_REFERENCE_CURRENT_A_RMS = 10.0
HEAT_PATH_MAX_CURRENT_A_RMS = 40.0
# The solved torque curve the lesson reads torque from, at these currents.
HEAT_PATH_TORQUE_CURRENTS_A_RMS = (5.0, 20.0, 40.0)
# The heat's way out, hottest first.
HEAT_PATH_NODES = ("winding", "teeth", "yoke", "housing", "ambient")


def _heat_path_inputs(cooling: HeatPathCooling, potted: bool) -> ThermalInputs:
    return ThermalInputs(
        cooling=cooling,
        ambient_C=HEAT_PATH_AMBIENT_C,
        housing_h_W_m2K=HEAT_PATH_HOUSING_H_W_M2K[cooling],
        end_space_h_W_m2K=10.0,
        airgap_h_W_m2K=20.0,
        coefficient_source=(
            "coilEM lesson values: illustrative cooling and construction assumptions; "
            "uncalibrated, not measured."
        ),
        housing_thickness_mm=3.0,
        slot_liner_mm=0.1,
        contact_m2K_W=0.001,
        bearing_to_housing_K_W=2.0,
        rotor_to_bearing_K_W=3.0,
        impregnation_k_W_mK=HEAT_PATH_SLOT_FILL_K_W_MK[potted],
        insulation_class=HEAT_PATH_INSULATION_CLASS,
        hotspot_allowance_K=HEAT_PATH_HOTSPOT_ALLOWANCE_K,
    )


def _heat_path_estimate(
    phase_current_a_rms: float, inputs: ThermalInputs
) -> ThermalResult:
    """The steady temperatures of the 2p/6s motor holding a load at zero speed."""

    return _held_load_thermal_estimate(_motor_constants_config(phase_current_a_rms), inputs)


def _held_load_thermal_estimate(config: MotorConfig, inputs: ThermalInputs) -> ThermalResult:
    """The steady temperatures of a motor holding a load at zero speed, at its config's current.

    At standstill there is no iron loss and no friction: the only heat is the
    copper's, taken at the temperature the winding settles at.
    """

    assert config.solve_params is not None
    config.solve_params.rated_speed_rpm = 1
    iron = IronLoss(
        status="experimental",
        status_reason="A held load turns at zero speed, so the steel makes no heat.",
        steel=config.materials.stator_steel,
        electrical_frequency_Hz=1.0 / 60.0,
        iron_loss_W=0.0,
        iron_hysteresis_loss_W=0.0,
        iron_eddy_loss_W=0.0,
        iron_teeth_loss_W=0.0,
        iron_yoke_loss_W=0.0,
        stator_iron_mass_kg=1.0,
        validated_max_frequency_Hz=400.0,
        validated_max_flux_density_T=1.8,
    )
    winding, losses = operating_point_losses(config, 0.0, iron)
    if winding is None or losses is None:
        raise ValueError("The winding's resistance could not be formed.")
    return thermal_estimate(config, inputs, winding, losses, iron, with_copper_feedback=True)


def _heat_path_hottest_C(result: ThermalResult) -> float:
    if result.status == "unavailable":
        return math.inf
    return max(
        float(result.nodes[name].temperature_C or math.inf) for name in ("winding", "end_winding")
    )


def _heat_path_continuous_current(inputs: ThermalInputs, limit_C: float) -> float:
    """The largest current whose winding settles at or below its limit, by bisection."""

    low, high = 0.5, HEAT_PATH_MAX_CURRENT_A_RMS
    if _heat_path_hottest_C(_heat_path_estimate(high, inputs)) <= limit_C:
        return high
    for _ in range(32):
        middle = (low + high) / 2.0
        if _heat_path_hottest_C(_heat_path_estimate(middle, inputs)) > limit_C:
            high = middle
        else:
            low = middle
    return low


def _heat_path_torque_Nm(phase_current_a_rms: float, curve: list[tuple[float, float]]) -> float:
    """Torque at a current, read off the solved torque curve by straight lines from zero."""

    points = [(0.0, 0.0), *sorted(curve)]
    for (low_a, low_t), (high_a, high_t) in zip(points, points[1:]):
        if phase_current_a_rms <= high_a:
            return low_t + (high_t - low_t) * (phase_current_a_rms - low_a) / (high_a - low_a)
    return points[-1][1]


def _heat_path_point(
    result: ThermalResult, phase_current_a_rms: float, curve: list[tuple[float, float]]
) -> dict[str, Any]:
    feedback = result.copper_feedback
    return {
        "phase_current_rms_A": phase_current_a_rms,
        "torque_Nm": _heat_path_torque_Nm(phase_current_a_rms, curve),
        "copper_heat_W": feedback.copper_loss_W if feedback is not None else result.total_heat_W,
        "phase_resistance_ohm": feedback.phase_resistance_ohm if feedback is not None else None,
        "phase_resistance_20C_ohm": feedback.phase_resistance_20C_ohm if feedback is not None else None,
        "temperatures_C": {
            name: result.nodes[name].temperature_C for name in HEAT_PATH_NODES if name in result.nodes
        },
    }


@router.get("/tutorials/heat-path/solve", tags=["tutorials"])
async def heat_path_solve(
    cooling: HeatPathCooling = Query("still_air"),
    potted: bool = Query(False),
    phase_current_a_rms: float = Query(
        HEAT_PATH_REFERENCE_CURRENT_A_RMS, gt=0.0, le=HEAT_PATH_MAX_CURRENT_A_RMS
    ),
) -> dict[str, Any]:
    """Lesson 16: where a held load's heat goes, and the current the motor can hold all day.

    Returns the steady temperatures along the heat's way out at the asked
    current, and at the continuous current: the one that brings the winding to
    its insulation limit. Torques are read off the solved torque curve.
    """

    curve: list[tuple[float, float]] = []
    for amps in HEAT_PATH_TORQUE_CURRENTS_A_RMS:
        solved = await magnet_circuit_solve(
            LESSON_ONE_DEFAULT_AIRGAP_MM,
            LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM,
            MAGNET_CIRCUIT_DEFAULT_GRADE,
            MAGNET_CIRCUIT_DEFAULT_BACK_IRON_MM,
            amps,
        )
        curve.append((amps, float(solved["avg_torque_Nm"])))
    inputs = _heat_path_inputs(cooling, potted)
    limit_C = INSULATION_LIMIT_C[HEAT_PATH_INSULATION_CLASS] - HEAT_PATH_HOTSPOT_ALLOWANCE_K

    def estimate() -> tuple[ThermalResult, float, ThermalResult]:
        at_current = _heat_path_estimate(phase_current_a_rms, inputs)
        continuous_a = _heat_path_continuous_current(inputs, limit_C)
        return at_current, continuous_a, _heat_path_estimate(continuous_a, inputs)

    try:
        at_current, continuous_a, at_limit = await asyncio.to_thread(estimate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if at_limit.status == "unavailable":
        raise HTTPException(status_code=500, detail=at_limit.status_reason)
    return {
        "schema_version": "1.0",
        "cooling": cooling,
        "potted": potted,
        "ambient_C": HEAT_PATH_AMBIENT_C,
        "winding_limit_C": limit_C,
        "housing_h_W_m2K": HEAT_PATH_HOUSING_H_W_M2K[cooling],
        "slot_fill_k_W_mK": HEAT_PATH_SLOT_FILL_K_W_MK[potted],
        "path": list(HEAT_PATH_NODES),
        # Too hot to settle inside what the estimate supports: no temperatures to show.
        "point": None if at_current.status == "unavailable"
        else _heat_path_point(at_current, phase_current_a_rms, curve),
        "continuous": _heat_path_point(at_limit, continuous_a, curve),
    }


# Lesson 19 turns Lesson 17's 12-slot stator by hand, with no current, and
# reads the torque the magnets and teeth make on their own: cogging. It swaps
# the rotor's pole count, and on the 8-pole rotor the width of each magnet.
COGGING_SLOTS = 12
COGGING_BACK_IRON_MM = 4.0
# Pole count and the share of its pole pitch each magnet covers, in percent.
COGGING_BUILDS: tuple[tuple[int, float], ...] = (
    (8, 74.0),
    (10, 74.0),
    (14, 74.0),
    (8, 85.0),
    (8, 70.0),
)
CoggingKey = tuple[int, float]
_COGGING_CACHE: dict[CoggingKey, dict[str, Any]] = {}


def _cogging_key(poles: int, magnet_arc_pct: float) -> CoggingKey:
    for build in COGGING_BUILDS:
        if build[0] == poles and math.isclose(build[1], magnet_arc_pct, abs_tol=1e-6):
            return build
    listed = "; ".join(f"{p} poles at {arc:g}%" for p, arc in COGGING_BUILDS)
    raise HTTPException(status_code=400, detail=f"Choose one of the lesson's rotors: {listed}.")


def _cogging_config(key: CoggingKey) -> MotorConfig:
    """Lesson 17's 12-slot motor with one of Lesson 19's rotors, set up for a zero-current sweep."""

    poles, magnet_arc_pct = key
    config = _slots_poles_config((COGGING_SLOTS, poles, COGGING_BACK_IRON_MM), 0.0)
    if magnet_arc_pct != LESSON_ONE_DEFAULT_MAGNET_ARC_PCT:
        _apply_lesson_one_geometry_settings(
            config,
            LESSON_ONE_DEFAULT_AIRGAP_MM,
            magnet_arc_pct,
            LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM,
        )
    config.solve_options = SolveOptionsConfig(
        torque_sweep=False,
        back_emf=False,
        flux_density=False,
        cogging_torque=True,
        thd_analysis=False,
    )
    return MotorConfig.model_validate(config.model_dump())


def _cogging_payload(result: Any, key: CoggingKey) -> dict[str, Any]:
    """Reduce a zero-current sweep to the cogging curve over one notch, in shaft degrees."""

    poles, magnet_arc_pct = key
    cogging = getattr(result.summary, "cogging", None)
    waveform = getattr(result, "cogging_torque_waveform", None)
    if cogging is None or waveform is None:
        raise ValueError("The solve returned no cogging torque.")
    pole_pairs = poles / 2.0
    torques = [float(value) for value in waveform.torque_Nm]
    return {
        "schema_version": "1.0",
        "slot_count": COGGING_SLOTS,
        "pole_count": poles,
        "magnet_arc_pct": magnet_arc_pct,
        # One notch: the rotor angle after which the curve repeats.
        "notch_mech_deg": float(cogging.period_mech_deg),
        "notch_elec_deg": float(cogging.period_elec_deg),
        # Notches in one turn: the smallest number both the slot and pole counts divide.
        "notches_per_turn": int(cogging.fundamental_order),
        # Magnets that reach a slot at the same moment.
        "magnets_in_step": math.gcd(COGGING_SLOTS, poles),
        "peak_to_peak_Nm": float(cogging.peak_to_peak_Nm),
        "max_Nm": max(torques),
        "min_Nm": min(torques),
        # The curve over one notch; the last point repeats the first.
        "mech_angle_deg": [float(angle) / pole_pairs for angle in waveform.electrical_angle_deg],
        "torque_Nm": torques,
    }


@router.get("/tutorials/cogging/geometry", tags=["tutorials"])
async def cogging_geometry(
    poles: int = Query(8), magnet_arc_pct: float = Query(LESSON_ONE_DEFAULT_MAGNET_ARC_PCT),
) -> dict[str, Any]:
    """Lesson 19: one rotor's design and its preview, as the Design view draws it."""

    key = _cogging_key(poles, magnet_arc_pct)
    try:
        config = _cogging_config(key)
        preview = await asyncio.to_thread(generate_preview, config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "schema_version": "1.0",
        "motor": "inrunner",
        "config": config.model_dump(mode="json"),
        "geometry": preview.model_dump(mode="json"),
    }


@router.get("/tutorials/cogging/solve", tags=["tutorials"])
async def cogging_solve(
    poles: int = Query(8), magnet_arc_pct: float = Query(LESSON_ONE_DEFAULT_MAGNET_ARC_PCT),
) -> dict[str, Any]:
    """Lesson 19: the cogging torque of one rotor, turned through one notch with no current."""

    key = _cogging_key(poles, magnet_arc_pct)
    cached = _COGGING_CACHE.get(key)
    if cached is not None:
        return cached
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        config = _cogging_config(key)
        worker = _run_solver_thread(solver.solve, config)
        result = await _wait_for_worker(worker, timeout=300.0)
        payload = _cogging_payload(result, key)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 19 cogging solve timed out after 300s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _COGGING_CACHE[key] = payload
    return payload



# Lesson 19 also drives the 8-pole motor with its magnets skewed. A skewed
# rotor is a stack of straight slices, each with its magnets a little further
# round. Every slice meets the same stator current, so a slice whose magnets
# sit ahead by some electrical angle sees that current behind by the same
# angle. Each slice is one loaded solve at its own current angle; the rotor's
# torque is the average of the slices' curves, each shifted to its own place.
SkewLoadName = Literal["none", "half", "full", "stepped"]
SKEW_LOAD_POLES = 8
SKEW_LOAD_NOTCH_ELEC_DEG = 60.0
# Where each slice's magnets sit, as shares of one notch either side of the
# middle. A smooth slant is stood in for by five slices at their mid-points.
SKEW_LOAD_SLICES: dict[str, tuple[float, ...]] = {
    "none": (0.0,),
    "half": (-0.2, -0.1, 0.0, 0.1, 0.2),
    "full": (-0.4, -0.2, 0.0, 0.2, 0.4),
    "stepped": (-1.0 / 3.0, 0.0, 1.0 / 3.0),
}
# One slice's torque over an electrical cycle, by its magnets' offset in electrical degrees.
_SKEW_LOAD_SLICE_CACHE: dict[float, list[float]] = {}
_SKEW_LOAD_CACHE: dict[str, dict[str, Any]] = {}


def _skew_load_offsets_elec_deg(skew: str) -> list[float]:
    if skew not in SKEW_LOAD_SLICES:
        raise HTTPException(status_code=400, detail="Choose a skew of none, half, full or stepped.")
    return [round(share * SKEW_LOAD_NOTCH_ELEC_DEG, 6) for share in SKEW_LOAD_SLICES[skew]]


def _skew_load_config(offset_elec_deg: float, phase_current_a_rms: float) -> MotorConfig:
    """The 8-pole motor at Lesson 17's current, as one slice of a skewed rotor meets it."""

    config = _slots_poles_config((COGGING_SLOTS, SKEW_LOAD_POLES, COGGING_BACK_IRON_MM), phase_current_a_rms)
    # Magnets ahead by an angle see the stator's current behind by that angle.
    config.solve_params.current_angle_deg = -offset_elec_deg
    config.solve_options = SolveOptionsConfig(
        torque_sweep=True,
        back_emf=False,
        flux_density=False,
        cogging_torque=False,
        losses_efficiency=False,
        thd_analysis=False,
    )
    return MotorConfig.model_validate(config.model_dump())


def _periodic_sample(values: list[float], position: float) -> float:
    """A value of a curve that repeats after `len(values)` equal steps, between its points."""

    count = len(values)
    wrapped = position % count
    low = int(math.floor(wrapped)) % count
    share = wrapped - math.floor(wrapped)
    return values[low] * (1.0 - share) + values[(low + 1) % count] * share


def _skew_load_payload(skew: str, slices: dict[float, list[float]]) -> dict[str, Any]:
    """Average the slices' torque curves, each shifted to where its magnets sit."""

    offsets = _skew_load_offsets_elec_deg(skew)
    count = len(slices[offsets[0]])
    step_elec_deg = 360.0 / count
    cycle = [
        sum(_periodic_sample(slices[offset], index + offset / step_elec_deg) for offset in offsets) / len(offsets)
        for index in range(count)
    ]
    per_notch = round(SKEW_LOAD_NOTCH_ELEC_DEG / step_elec_deg)
    pole_pairs = SKEW_LOAD_POLES / 2.0
    notch = [*cycle[:per_notch], cycle[per_notch % count]]
    return {
        "schema_version": "1.0",
        "skew": skew,
        "pole_count": SKEW_LOAD_POLES,
        "copper_heat_W": SLOTS_POLES_HEAT_W,
        "slice_count": len(offsets),
        # How far round each slice's magnets sit from the middle one, in shaft degrees.
        "slice_offsets_mech_deg": [offset / pole_pairs for offset in offsets],
        "avg_torque_Nm": sum(cycle) / count,
        "peak_to_peak_Nm": max(cycle) - min(cycle),
        # The torque over one notch; the last point repeats the first of the next notch.
        "mech_angle_deg": [index * step_elec_deg / pole_pairs for index in range(per_notch + 1)],
        "torque_Nm": notch,
    }


@router.get("/tutorials/cogging/skew-load", tags=["tutorials"])
async def cogging_skew_load(skew: SkewLoadName = Query("none")) -> dict[str, Any]:
    """Lesson 19: the 8-pole motor's torque at 10 W of copper heat, with its magnets skewed."""

    cached = _SKEW_LOAD_CACHE.get(skew)
    if cached is not None:
        return cached
    offsets = _skew_load_offsets_elec_deg(skew)
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        if any(offset not in _SKEW_LOAD_SLICE_CACHE for offset in offsets):
            key = (COGGING_SLOTS, SKEW_LOAD_POLES, COGGING_BACK_IRON_MM)
            preview = await asyncio.to_thread(generate_preview, _slots_poles_config(key, 0.0))
            current = _slots_poles_current_a_rms(preview.metadata.get("winding_resistance") or {})
            for offset in offsets:
                if offset in _SKEW_LOAD_SLICE_CACHE:
                    continue
                worker = _run_solver_thread(solver.solve, _skew_load_config(offset, current))
                result = await _wait_for_worker(worker, timeout=300.0)
                waveform = getattr(result, "torque_waveform", None)
                samples = [float(value) for value in getattr(waveform, "torque_Nm", None) or []]
                if len(samples) < 12:
                    raise ValueError("The solve returned no torque curve.")
                _SKEW_LOAD_SLICE_CACHE[offset] = samples
        payload = _skew_load_payload(skew, _SKEW_LOAD_SLICE_CACHE)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 19 skew solve timed out after 300s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _SKEW_LOAD_CACHE[skew] = payload
    return payload


# Lesson 18 builds the 14-pole, 12-slot motor two ways inside the same 120 mm
# by 40 mm envelope: rotor inside the stator, and rotor outside it. Each is
# also built as a thin ring round an 80 mm hole, as a hollow joint needs.
LayoutName = Literal["inrunner", "outrunner", "ring_inrunner", "ring_outrunner"]
# What sets the current: a fixed 5 A, the copper heat of Lesson 17, or the
# current the winding can take all day with a fan.
LayoutDrive = Literal["amps", "heat", "continuous"]
LAYOUT_CURRENT_A_RMS = 5.0
LAYOUT_OUTER_DIAMETER_MM = 120.0
LAYOUT_RING_HOLE_MM = 80.0
LAYOUT_SLOTS, LAYOUT_POLES = 12, 14
LAYOUT_BACK_IRON_MM = 4.0
# The share of the gap's circle that is tooth, as in the 2p/6s motor.
LAYOUT_TOOTH_SHARE = SLOTS_POLES_TOOTH_TOTAL_MM / (math.pi * 74.0)
# An outrunner's stator sheds heat through its hub and mount: an illustrative value.
LAYOUT_MOUNT_TO_AMBIENT_K_W = 3.0
STEEL_DENSITY_KG_PER_M3 = 7650.0
MAGNET_DENSITY_KG_PER_M3 = 7500.0
LayoutKey = tuple[str, str]
_LAYOUT_CACHE: dict[LayoutKey, dict[str, Any]] = {}
_LAYOUT_FRAMES: dict[LayoutKey, list[Any]] = {}


def _layout_is_outer(layout: LayoutName) -> bool:
    return layout in ("outrunner", "ring_outrunner")


def _layout_config(layout: LayoutName, phase_current_a_rms: float) -> MotorConfig:
    """One of Lesson 18's four motors, driven on the q-axis.

    All four keep the 120 mm outer diameter, 40 mm stack, 1 mm gap, 4 mm
    magnets covering 74% of their circle, 4 mm of back iron on each side of
    the gap, 36 turns a coil and 45% copper fill.
    """

    gap_mm = LESSON_ONE_DEFAULT_AIRGAP_MM
    magnet_mm = LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM
    embrace = LESSON_ONE_DEFAULT_MAGNET_ARC_PCT / 100.0
    if not _layout_is_outer(layout):
        config = _slots_poles_config((LAYOUT_SLOTS, LAYOUT_POLES, LAYOUT_BACK_IRON_MM), phase_current_a_rms)
        if layout == "ring_inrunner":
            # The rotor is a ring round the hole; the bore moves out to meet it.
            bore_mm = LAYOUT_RING_HOLE_MM + 2.0 * (LAYOUT_BACK_IRON_MM + magnet_mm + gap_mm)
            config.stator.ID_mm = bore_mm
            config.stator.tooth_width_mm = round(math.pi * bore_mm * LAYOUT_TOOTH_SHARE / LAYOUT_SLOTS, 2)
            config.stator.slot_opening_mm = round(
                math.pi * bore_mm / LAYOUT_SLOTS * SLOTS_POLES_OPENING_SHARE, 2
            )
            _apply_lesson_one_geometry_settings(
                config, gap_mm, LESSON_ONE_DEFAULT_MAGNET_ARC_PCT, magnet_mm
            )
            config.rotor.ID_mm = LAYOUT_RING_HOLE_MM
        return MotorConfig.model_validate(config.model_dump())

    config = _motor_constants_config(phase_current_a_rms, "outrunner")
    rotor_inner_mm = LAYOUT_OUTER_DIAMETER_MM - 2.0 * LAYOUT_BACK_IRON_MM
    stator_outer_mm = rotor_inner_mm - 2.0 * (magnet_mm + gap_mm)
    config.stator.OD_mm = stator_outer_mm
    config.stator.ID_mm = LAYOUT_RING_HOLE_MM if layout == "ring_outrunner" else 60.0
    config.stator.slot_count = LAYOUT_SLOTS
    config.stator.stack_length_mm = 40.0
    config.stator.tooth_width_mm = round(math.pi * stator_outer_mm * LAYOUT_TOOTH_SHARE / LAYOUT_SLOTS, 2)
    config.stator.slot_opening_mm = round(
        math.pi * stator_outer_mm / LAYOUT_SLOTS * SLOTS_POLES_OPENING_SHARE, 2
    )
    config.stator.yoke_thickness_mm = LAYOUT_BACK_IRON_MM
    config.rotor.OD_mm = LAYOUT_OUTER_DIAMETER_MM
    config.rotor.ID_mm = rotor_inner_mm
    config.rotor.magnet_thickness_mm = magnet_mm
    config.rotor.pole_count = LAYOUT_POLES
    config.rotor.magnet_embrace = embrace
    config.rotor.magnet_width_mm = round(math.pi * (rotor_inner_mm - magnet_mm) / LAYOUT_POLES * embrace, 2)
    config.winding.turns_per_coil = MOTOR_CONSTANTS_DEFAULT_TURNS
    config.winding.layers = 1
    return MotorConfig.model_validate(config.model_dump())


def _ring_inertia_kg_m2(
    outer_mm: float, inner_mm: float, length_mm: float, density_kg_m3: float, share: float = 1.0
) -> float:
    """Moment of inertia of a ring about its axis: half its mass times (ro² + ri²)."""

    outer_m, inner_m = outer_mm / 1000.0, inner_mm / 1000.0
    return share * 0.5 * math.pi * density_kg_m3 * (length_mm / 1000.0) * (outer_m**4 - inner_m**4)


def _layout_rotor_inertia_kg_m2(config: MotorConfig) -> float:
    """The inertia of the rotor's steel ring and its magnets, as the motor is drawn."""

    length_mm = config.stator.stack_length_mm
    magnet_mm = config.rotor.magnet_thickness_mm
    steel_outer, steel_inner = config.rotor.OD_mm / 2.0, (config.rotor.ID_mm or 0.0) / 2.0
    if config.rotor_layout == "outer":
        magnet_outer, magnet_inner = steel_inner, steel_inner - magnet_mm
    else:
        magnet_outer, magnet_inner = steel_outer + magnet_mm, steel_outer
    return _ring_inertia_kg_m2(steel_outer, steel_inner, length_mm, STEEL_DENSITY_KG_PER_M3) + _ring_inertia_kg_m2(
        magnet_outer, magnet_inner, length_mm, MAGNET_DENSITY_KG_PER_M3, config.rotor.magnet_embrace
    )


def _layout_gap_radius_mm(config: MotorConfig) -> float:
    """The radius of the middle of the air gap: the lever the force acts on."""

    magnet_mm = config.rotor.magnet_thickness_mm
    if config.rotor_layout == "outer":
        return ((config.rotor.ID_mm or 0.0) / 2.0 - magnet_mm + config.stator.OD_mm / 2.0) / 2.0
    return (config.stator.ID_mm / 2.0 + config.rotor.OD_mm / 2.0 + magnet_mm) / 2.0


def _layout_thermal_inputs(layout: LayoutName) -> ThermalInputs:
    """A fan on the outside of each motor; the outrunner's stator also drains through its mount."""

    inputs = _heat_path_inputs("forced_air", False)
    if not _layout_is_outer(layout):
        return inputs
    return ThermalInputs.model_validate(
        {**inputs.model_dump(), "mount_to_ambient_K_W": LAYOUT_MOUNT_TO_AMBIENT_K_W}
    )


def _layout_continuous(layout: LayoutName) -> tuple[float, ThermalResult]:
    """The current that brings the winding to its limit with a fan, and the temperatures there."""

    inputs = _layout_thermal_inputs(layout)
    limit_C = INSULATION_LIMIT_C[HEAT_PATH_INSULATION_CLASS] - HEAT_PATH_HOTSPOT_ALLOWANCE_K

    def estimate(amps: float) -> ThermalResult:
        return _held_load_thermal_estimate(_layout_config(layout, amps), inputs)

    low, high = 0.5, HEAT_PATH_MAX_CURRENT_A_RMS
    for _ in range(32):
        middle = (low + high) / 2.0
        if _heat_path_hottest_C(estimate(middle)) > limit_C:
            high = middle
        else:
            low = middle
    result = estimate(low)
    if result.status == "unavailable":
        raise ValueError(result.status_reason)
    return low, result


def _layout_payload(
    result: Any,
    layout: LayoutName,
    drive: LayoutDrive,
    config: MotorConfig,
    phase_current_a_rms: float,
    winding: dict[str, Any],
    readings: dict[str, float | None],
    thermal: ThermalResult | None,
) -> dict[str, Any]:
    """Reduce a Lesson 18 solve to what the lesson reads."""

    torque = _finite_or_none(getattr(result.summary, "avg_torque_Nm", None))
    if torque is None:
        raise ValueError("The solve returned no torque.")
    # An outrunner's torque comes back with the other sign; the lesson compares sizes.
    torque = abs(torque)
    resistance = _finite_or_none(winding.get("phase_resistance_ohm"))
    slot_area = _finite_or_none(winding.get("slot_area_mm2"))
    cold_heat = None if resistance is None else 3.0 * phase_current_a_rms**2 * resistance
    feedback = thermal.copper_feedback if thermal is not None else None
    return {
        "schema_version": "1.0",
        "layout": layout,
        "drive": drive,
        "outer_rotor": _layout_is_outer(layout),
        "slot_count": config.stator.slot_count,
        "pole_count": config.rotor.pole_count,
        "gap_radius_mm": _layout_gap_radius_mm(config),
        "rotor_inertia_kg_m2": _layout_rotor_inertia_kg_m2(config),
        "phase_current_rms_A": phase_current_a_rms,
        "avg_torque_Nm": torque,
        "Kt_Nm_per_A_rms": torque / phase_current_a_rms,
        # Copper heat with the winding at 20 C, and torque for that heat.
        "copper_heat_W": cold_heat,
        "Km_Nm_per_sqrt_W": None if not cold_heat else torque / math.sqrt(cold_heat),
        "phase_resistance_ohm": resistance,
        "total_slot_area_mm2": None if slot_area is None else slot_area * config.stator.slot_count,
        "copper_mass_kg": _winding_copper_mass_kg(winding),
        "gap_field_T": readings.get("gap_field_T"),
        "back_iron_field_T": readings.get("back_iron_field_T"),
        # With a fan, at the winding's limit: the heat shed and where the stator's heat leaves.
        "heat_shed_W": feedback.copper_loss_W if feedback is not None else None,
        "stator_sink_C": None if thermal is None else next(
            (thermal.nodes[name].temperature_C for name in ("housing", "mount") if name in thermal.nodes),
            None,
        ),
        "field_line_frames": _public_field_frame_descriptors(_field_line_frames_json(result)),
    }


@router.get("/tutorials/layouts/geometry", tags=["tutorials"])
async def layouts_geometry(layout: LayoutName = Query("inrunner")) -> dict[str, Any]:
    """Lesson 18: one layout's design and its preview, as the Design view draws it."""

    try:
        config = _layout_config(layout, 0.0)
        preview = await asyncio.to_thread(generate_preview, config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "schema_version": "1.0",
        "motor": "outrunner" if _layout_is_outer(layout) else "inrunner",
        "config": config.model_dump(mode="json"),
        "geometry": preview.model_dump(mode="json"),
    }


@router.get("/tutorials/layouts/solve", tags=["tutorials"])
async def layouts_solve(
    layout: LayoutName = Query("inrunner"), drive: LayoutDrive = Query("heat"),
) -> dict[str, Any]:
    """Lesson 18: a layout's torque at 5 A, at 10 W of copper heat, or at its all-day current."""

    key = (layout, drive)
    cached = _LAYOUT_CACHE.get(key)
    if cached is not None and not _lesson_frames_lost(_LAYOUT_FRAMES.get(key)):
        return cached
    if drive == "continuous" and layout.startswith("ring"):
        raise HTTPException(status_code=400, detail="The all-day current is worked out for the two full motors.")
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        preview = await asyncio.to_thread(generate_preview, _layout_config(layout, 0.0))
        winding = preview.metadata.get("winding_resistance") or {}
        thermal: ThermalResult | None = None
        if drive == "amps":
            current = LAYOUT_CURRENT_A_RMS
        elif drive == "heat":
            current = _slots_poles_current_a_rms(winding)
        else:
            current, thermal = await asyncio.to_thread(_layout_continuous, layout)
        config = _layout_config(layout, current)
        worker = _run_solver_thread(solver.solve, config)
        result = await _wait_for_worker(worker, timeout=300.0)
        frame = await asyncio.to_thread(_magnet_circuit_first_frame, result)
        readings = _magnet_circuit_field_readings(frame) if frame is not None else {}
        payload = _layout_payload(result, layout, drive, config, current, winding, readings, thermal)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 18 layout solve timed out after 300s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _LAYOUT_CACHE[key] = payload
    _LAYOUT_FRAMES[key] = list(getattr(result, "field_line_frames", None) or [])
    return payload


@router.get("/tutorials/layouts/playback", tags=["tutorials"])
async def layouts_playback(
    layout: LayoutName = Query("inrunner"), drive: LayoutDrive = Query("heat"),
) -> dict[str, Any]:
    """Lesson 18: the drawn field of a layout already solved, with its flux-line layer."""

    key = (layout, drive)
    frames = _LAYOUT_FRAMES.get(key)
    if not frames:
        raise HTTPException(status_code=404, detail="Solve this layout first.")
    if _lesson_frames_lost(frames):
        # The solver has dropped this run's field: solve it again, then draw.
        await layouts_solve(layout, drive)
        frames = _LAYOUT_FRAMES.get(key) or []
    async with _motor_constants_playback_lock():
        manifest, _retained = await asyncio.to_thread(
            build_public_field_playback, frames, mode="resultant_pm", draw_images=True
        )
        if manifest is not None:
            await asyncio.to_thread(add_flux_line_layers, frames, manifest)
    if manifest is None:
        raise HTTPException(status_code=500, detail="The field playback could not be drawn.")
    return _motor_constants_playback_payload(manifest)



# Lesson 20 takes Lesson 18's inrunner onto a battery and into a joint. It
# reads the motor's torque at every speed, on 48 V and on 24 V, at the current
# the winding can take all day with a fan and at three times that current.
# One map of solves serves both voltages.
SPEED_GEAR_BUS_VOLTS: tuple[float, ...] = (48.0, 24.0)
SPEED_GEAR_PEAK_MULTIPLE = 3.0
SPEED_GEAR_MAX_RPM = 6000.0
_SPEED_GEAR_CACHE: dict[float, dict[str, Any]] = {}
_SPEED_GEAR_MAP: dict[str, Any] = {}


def _speed_gear_bus(bus_v: float) -> float:
    for choice in SPEED_GEAR_BUS_VOLTS:
        if math.isclose(choice, bus_v, abs_tol=1e-6):
            return choice
    listed = " or ".join(f"{choice:g} V" for choice in SPEED_GEAR_BUS_VOLTS)
    raise HTTPException(status_code=400, detail=f"Choose a battery of {listed}.")


def _speed_gear_limits(bus_v: float, continuous_a_rms: float) -> DriveLimits:
    """The battery and the two currents: all day, and a burst of three times that."""

    continuous_peak_a = continuous_a_rms * math.sqrt(2.0)
    return DriveLimits(
        dc_bus_V=bus_v,
        peak_current_A=SPEED_GEAR_PEAK_MULTIPLE * continuous_peak_a,
        continuous_current_A=continuous_peak_a,
        max_speed_rpm=SPEED_GEAR_MAX_RPM,
    )


def _speed_gear_curve(curve: Any, current_a_rms: float) -> dict[str, Any]:
    return {
        "phase_current_rms_A": current_a_rms,
        "speed_rpm": [float(value) for value in curve.speed_rpm],
        "torque_Nm": [float(value) for value in curve.torque_Nm],
        "power_W": [float(value) for value in curve.power_W],
        # The speed up to which the full torque is held: the corner.
        "base_speed_rpm": float(curve.base_speed_rpm),
        # The speed at which the torque is gone, or the end of the sweep.
        "max_speed_rpm": float(curve.max_speed_rpm),
        "peak_power_W": float(curve.peak_power_W),
        "stall_torque_Nm": float(curve.torque_Nm[0]),
    }


def _speed_gear_payload(
    envelope: Any, bus_v: float, continuous_a_rms: float, config: MotorConfig,
) -> dict[str, Any]:
    """Reduce the torque-speed envelope to the two curves the lesson draws."""

    curves = {curve.limit: curve for curve in envelope.curves}
    if "continuous" not in curves or "peak" not in curves:
        raise ValueError("The solve returned no torque-speed curves.")
    return {
        "schema_version": "1.0",
        "bus_V": bus_v,
        "slot_count": config.stator.slot_count,
        "pole_count": config.rotor.pole_count,
        "continuous": _speed_gear_curve(curves["continuous"], continuous_a_rms),
        "peak": _speed_gear_curve(curves["peak"], SPEED_GEAR_PEAK_MULTIPLE * continuous_a_rms),
        "phase_resistance_ohm": float(envelope.phase_resistance_ohm),
        # The rotor's steel ring and magnets, as the motor is drawn.
        "rotor_inertia_kg_m2": _layout_rotor_inertia_kg_m2(config),
    }


# Lessons 20 to 22 solve for minutes, on the app's one solve lane. How often
# their routes check the time limit and whether coilEM is stopping.
_LESSON_WAIT_POLL_S = 0.25
# Solvers that claimed the lane for one of these lessons (weak: each goes with
# its request), and how long the next such solve waits for one to let go.
_LESSON_SOLVERS: weakref.WeakSet[Magneto2DSolver] = weakref.WeakSet()
_LESSON_HANDOVER_S = 3.0


async def _claim_lesson_solve(solver: Magneto2DSolver) -> None:
    """Claim the solve lane; when another of these lessons holds it, give that solve a moment to stop.

    Going from one lesson to the next stops the first lesson's solve, which
    takes about half a second to return and free the lane. The next lesson's
    request arrives sooner, and would otherwise be refused. A solve of the
    learner's own design is not waited for: the lesson is refused at once.
    """

    deadline = time.monotonic() + _LESSON_HANDOVER_S
    while _ACTIVE_SOLVE["running"] and _ACTIVE_SOLVE.get("solver") in _LESSON_SOLVERS and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    _claim_solve(solver)
    _LESSON_SOLVERS.add(solver)


async def _lesson_left(request: Request) -> None:
    """Return once the request's connection has closed.

    ``Request.is_disconnected`` is no use here: behind the request guard (a
    ``BaseHTTPMiddleware``) it always answers False. This reads the
    connection's messages instead, as Starlette's streaming responses do.
    """

    while (await request.receive())["type"] != "http.disconnect":
        pass


async def _wait_for_lesson_worker(request: Request, worker: asyncio.Future[Any], *, timeout: float) -> Any:
    """Await a lesson's solver thread until it returns, its time is up, or the lesson has gone.

    A lesson aborts its request when the learner leaves it, which closes the
    connection. Waiting then ends with ``SolveCancelledError`` and the route
    stops the worker (``_release_lesson_solve``), so the solve does not go on
    holding the solve lane from the learner's own design. A map keeps its
    finished points on disk and picks them up on the next visit.
    """

    left: asyncio.Future[None] | None = asyncio.ensure_future(_lesson_left(request))
    deadline = time.monotonic() + timeout
    try:
        while not worker.done():
            _raise_if_server_stopping()
            if time.monotonic() >= deadline:
                raise TimeoutError
            if left is not None and left.done():
                if left.cancelled() or left.exception() is not None:
                    left = None  # The connection cannot be watched: keep solving, as before.
                    continue
                raise SolveCancelledError("The lesson was closed before its solve finished.")
            await asyncio.wait({worker} if left is None else {worker, left}, timeout=_LESSON_WAIT_POLL_S)
        return worker.result()
    finally:
        if left is not None:
            left.cancel()


def _speed_gear_flux_map(solver: Magneto2DSolver, config: MotorConfig, peak_current_a: float) -> Any:
    """The motor's flux at a grid of currents and current angles: solved once, then kept."""

    store = MapStore(user_data_root() / "performance_maps", map_scope_key(config, "preview"))
    flux_map = store.covering_map(peak_current_a)
    if flux_map is None:
        flux_map = run_flux_linkage_map(
            config, solve=solver.numbers_only().solve, peak_current_A=peak_current_a, preset="preview", store=store,
        )
    if any(point.status != "ok" for point in flux_map.points):
        raise ValueError("Some of the map's solves did not finish. Try the solve again.")
    return flux_map


@router.get("/tutorials/speed-gear/geometry", tags=["tutorials"])
async def speed_gear_geometry() -> dict[str, Any]:
    """Lesson 20: the motor's design and its preview, as the Design view draws it."""

    return await layouts_geometry("inrunner")


@router.get("/tutorials/speed-gear/solve", tags=["tutorials"])
async def speed_gear_solve(request: Request, bus_v: float = Query(48.0)) -> dict[str, Any]:
    """Lesson 20: the motor's all-day and burst torque at every speed, on one battery."""

    bus = _speed_gear_bus(bus_v)
    cached = _SPEED_GEAR_CACHE.get(bus)
    if cached is not None:
        return cached
    solver = Magneto2DSolver(launch_surface=True)
    await _claim_lesson_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        continuous_a_rms, _ = await asyncio.to_thread(_layout_continuous, "inrunner")
        config = _layout_config("inrunner", continuous_a_rms)
        limits = _speed_gear_limits(bus, continuous_a_rms)
        if "map" not in _SPEED_GEAR_MAP:
            worker = _run_solver_thread(_speed_gear_flux_map, solver, config, limits.peak_winding_current_A)
            _SPEED_GEAR_MAP["map"] = await _wait_for_lesson_worker(request, worker, timeout=900.0)
        winding = await asyncio.to_thread(winding_resistance, config)
        envelope = torque_speed_envelope(
            _SPEED_GEAR_MAP["map"],
            limits,
            phase_resistance_ohm=winding.phase_resistance_ohm,
            winding_temperature_C=winding.winding_temperature_C,
        )
        payload = _speed_gear_payload(envelope, bus, continuous_a_rms, config)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 20 torque-speed solve timed out after 900s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _SPEED_GEAR_CACHE[bus] = payload
    return payload



# Lesson 21 asks where the battery's power goes. It reads the copper heat, the
# iron heat and the efficiency of Lesson 20's motor at every torque and speed
# it can hold all day on 48 V, from the same map of solves.
LOSSES_BUS_V = 48.0
LOSSES_MAX_RPM = 3200.0
LOSSES_SPEED_POINTS = 64
LOSSES_TORQUE_POINTS = 82
# The map is kept up to a little past the all-day torque; the burst region is left out.
LOSSES_TORQUE_MARGIN = 1.35
_LOSSES_CACHE: dict[str, dict[str, Any]] = {}


def _losses_payload(efficiency: Any, envelope: Any, continuous_a_rms: float, config: MotorConfig) -> dict[str, Any]:
    """Reduce the efficiency map to the all-day region the lesson draws."""

    curves = {curve.limit: curve for curve in envelope.curves}
    if "continuous" not in curves:
        raise ValueError("The solve returned no all-day torque-speed curve.")
    continuous = curves["continuous"]
    stall_torque = float(continuous.torque_Nm[0])
    rows = [index for index, torque in enumerate(efficiency.torque_Nm) if torque <= stall_torque * LOSSES_TORQUE_MARGIN]
    if len(rows) < 2:
        raise ValueError("The solve returned no losses in the all-day region.")

    def kept(matrix: list[list[float | None]]) -> list[list[float | None]]:
        return [[None if value is None else float(value) for value in matrix[index]] for index in rows]

    resistance = float(envelope.phase_resistance_ohm)
    stall_copper_w = 3.0 * continuous_a_rms**2 * resistance
    return {
        "schema_version": "1.0",
        "bus_V": LOSSES_BUS_V,
        "slot_count": config.stator.slot_count,
        "pole_count": config.rotor.pole_count,
        # The grid: one row of each matrix for each torque, one column for each speed.
        "speed_rpm": [float(value) for value in efficiency.speed_rpm],
        "torque_Nm": [float(efficiency.torque_Nm[index]) for index in rows],
        # None marks a point the motor cannot reach on this battery.
        "efficiency_pct": kept(efficiency.efficiency_pct),
        "copper_loss_W": kept(efficiency.copper_loss_W),
        "iron_loss_W": kept(efficiency.iron_loss_W),
        "continuous": _speed_gear_curve(continuous, continuous_a_rms),
        "phase_resistance_ohm": resistance,
        # Torque for the heat at standstill, with the winding at 20 C.
        "Km_Nm_per_sqrt_W": stall_torque / math.sqrt(stall_copper_w) if stall_copper_w > 0.0 else None,
    }


@router.get("/tutorials/losses/solve", tags=["tutorials"])
async def losses_solve(request: Request) -> dict[str, Any]:
    """Lesson 21: the motor's copper heat, iron heat and efficiency at every torque and speed, on 48 V."""

    cached = _LOSSES_CACHE.get("map")
    if cached is not None:
        return cached
    solver = Magneto2DSolver(launch_surface=True)
    await _claim_lesson_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        continuous_a_rms, _ = await asyncio.to_thread(_layout_continuous, "inrunner")
        config = _layout_config("inrunner", continuous_a_rms)
        # The same currents as Lesson 20, so its map of solves is reused.
        map_limits = _speed_gear_limits(LOSSES_BUS_V, continuous_a_rms)
        if "map" not in _SPEED_GEAR_MAP:
            worker = _run_solver_thread(_speed_gear_flux_map, solver, config, map_limits.peak_winding_current_A)
            _SPEED_GEAR_MAP["map"] = await _wait_for_lesson_worker(request, worker, timeout=900.0)
        winding = await asyncio.to_thread(winding_resistance, config)
        limits = map_limits.model_copy(update={"max_speed_rpm": LOSSES_MAX_RPM})
        envelope = torque_speed_envelope(
            _SPEED_GEAR_MAP["map"],
            limits,
            phase_resistance_ohm=winding.phase_resistance_ohm,
            winding_temperature_C=winding.winding_temperature_C,
        )
        efficiency = await asyncio.to_thread(
            efficiency_map,
            _SPEED_GEAR_MAP["map"],
            limits,
            phase_resistance_ohm=winding.phase_resistance_ohm,
            winding_temperature_C=winding.winding_temperature_C,
            speed_points=LOSSES_SPEED_POINTS,
            torque_points=LOSSES_TORQUE_POINTS,
            envelope=envelope,
        )
        payload = _losses_payload(efficiency, envelope, continuous_a_rms, config)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 21 losses solve timed out after 900s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _LOSSES_CACHE["map"] = payload
    return payload



# Lesson 22 designs the motor for the shoulder of a bench-top robot arm. The
# learner picks how long Lesson 20's motor is and how many turns each coil
# has; the gear ratio is applied on the page. The arm sits on a bench with no
# fan, on a 24 V supply, behind a controller with a current limit.
ARM_JOINT_STACKS_MM: tuple[float, ...] = (10.0, 20.0, 40.0)
ARM_JOINT_TURNS: tuple[int, ...] = (18, 36, 72)
ARM_JOINT_BUS_V = 24.0
ARM_JOINT_CONTROLLER_A_RMS = 15.0
ARM_JOINT_MAX_RPM = 3000.0
ARM_JOINT_SPEED_POINTS = 48
ARM_JOINT_TORQUE_POINTS = 48
ArmJointKey = tuple[float, int]
_ARM_JOINT_MOTORS: dict[str, dict[str, Any]] = {}
_ARM_JOINT_CACHE: dict[ArmJointKey, dict[str, Any]] = {}


def _arm_joint_key(stack_mm: float, turns: int) -> ArmJointKey:
    stack = next((choice for choice in ARM_JOINT_STACKS_MM if math.isclose(choice, stack_mm, abs_tol=1e-6)), None)
    if stack is None:
        listed = ", ".join(f"{choice:g}" for choice in ARM_JOINT_STACKS_MM)
        raise HTTPException(status_code=400, detail=f"Choose a motor length of {listed} mm.")
    if turns not in ARM_JOINT_TURNS:
        listed = ", ".join(str(choice) for choice in ARM_JOINT_TURNS)
        raise HTTPException(status_code=400, detail=f"Choose {listed} turns a coil.")
    return stack, turns


def _arm_joint_config(stack_mm: float, turns: int, phase_current_a_rms: float) -> MotorConfig:
    """Lesson 20's motor at another length and with another number of turns a coil.

    The wire is left to be derived, so the copper fill of the slot stays the same.
    """

    config = _layout_config("inrunner", phase_current_a_rms)
    config.stator.stack_length_mm = stack_mm
    config.winding.turns_per_coil = turns
    return MotorConfig.model_validate(config.model_dump())


def _arm_joint_continuous(stack_mm: float, turns: int) -> tuple[float, ThermalResult]:
    """The current that brings the winding to its limit in still air, and the temperatures there."""

    inputs = _heat_path_inputs("still_air", False)
    limit_C = INSULATION_LIMIT_C[HEAT_PATH_INSULATION_CLASS] - HEAT_PATH_HOTSPOT_ALLOWANCE_K

    def estimate(amps: float) -> ThermalResult:
        return _held_load_thermal_estimate(_arm_joint_config(stack_mm, turns, amps), inputs)

    low, high = 0.2, HEAT_PATH_MAX_CURRENT_A_RMS
    for _ in range(32):
        middle = (low + high) / 2.0
        if _heat_path_hottest_C(estimate(middle)) > limit_C:
            high = middle
        else:
            low = middle
    result = estimate(low)
    if result.status == "unavailable":
        raise ValueError(result.status_reason)
    return low, result


def _arm_joint_motor_payload(
    stack_mm: float, turns: int, current_a_rms: float, torque_nm: float, resistance_ohm: float,
    thermal: ThermalResult, config: MotorConfig,
) -> dict[str, Any]:
    """One candidate motor, as the lesson's Size step reads it."""

    cold_heat_w = 3.0 * current_a_rms**2 * resistance_ohm
    feedback = thermal.copper_feedback
    housing = thermal.nodes.get("housing")
    return {
        "stack_mm": stack_mm,
        "turns": turns,
        # The current the winding can take all day in still air, and the torque it makes.
        "all_day_current_rms_A": current_a_rms,
        "all_day_torque_Nm": torque_nm,
        "Kt_Nm_per_A_rms": torque_nm / current_a_rms,
        "phase_resistance_ohm": resistance_ohm,
        # Torque for the heat, with the winding at 20 C.
        "Km_Nm_per_sqrt_W": torque_nm / math.sqrt(cold_heat_w) if cold_heat_w > 0.0 else None,
        # The heat the motor sheds at its limit, with the winding hot.
        "all_day_heat_W": feedback.copper_loss_W if feedback is not None else None,
        "housing_C": None if housing is None else _finite_or_none(housing.temperature_C),
        "rotor_inertia_kg_m2": _layout_rotor_inertia_kg_m2(config),
    }


@router.get("/tutorials/arm-joint/motors", tags=["tutorials"])
async def arm_joint_motors(request: Request) -> dict[str, Any]:
    """Lesson 22: the three candidate motors, each solved at the current it can take all day in still air."""

    cached = _ARM_JOINT_MOTORS.get("motors")
    if cached is not None:
        return cached
    turns = MOTOR_CONSTANTS_DEFAULT_TURNS
    solver = Magneto2DSolver(launch_surface=True)
    await _claim_lesson_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        motors: list[dict[str, Any]] = []
        for stack_mm in ARM_JOINT_STACKS_MM:
            current, thermal = await asyncio.to_thread(_arm_joint_continuous, stack_mm, turns)
            config = _arm_joint_config(stack_mm, turns, current)
            winding = await asyncio.to_thread(winding_resistance, config)
            worker = _run_solver_thread(solver.solve, config)
            result = await _wait_for_lesson_worker(request, worker, timeout=300.0)
            torque = _finite_or_none(getattr(result.summary, "avg_torque_Nm", None))
            if torque is None:
                raise ValueError("The solve returned no torque.")
            motors.append(_arm_joint_motor_payload(
                stack_mm, turns, current, abs(torque), float(winding.phase_resistance_ohm), thermal, config,
            ))
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 22 motor solve timed out after 300s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    payload = {
        "schema_version": "1.0",
        "slot_count": LAYOUT_SLOTS,
        "pole_count": LAYOUT_POLES,
        "outer_diameter_mm": LAYOUT_OUTER_DIAMETER_MM,
        "motors": motors,
    }
    _ARM_JOINT_MOTORS["motors"] = payload
    return payload


def _arm_joint_payload(
    efficiency: Any, envelope: Any, key: ArmJointKey, thermal_a_rms: float, continuous_a_rms: float,
    config: MotorConfig,
) -> dict[str, Any]:
    """Reduce one design's torque-speed envelope and efficiency map to what the lesson reads."""

    curves = {curve.limit: curve for curve in envelope.curves}
    if "continuous" not in curves or "peak" not in curves:
        raise ValueError("The solve returned no torque-speed curves.")
    stack_mm, turns = key
    resistance = float(envelope.phase_resistance_ohm)
    stall_torque = float(curves["continuous"].torque_Nm[0])
    stall_copper_w = 3.0 * continuous_a_rms**2 * resistance

    def matrix(values: list[list[float | None]]) -> list[list[float | None]]:
        return [[None if value is None else float(value) for value in row] for row in values]

    return {
        "schema_version": "1.0",
        "stack_mm": stack_mm,
        "turns": turns,
        "bus_V": ARM_JOINT_BUS_V,
        "controller_current_rms_A": ARM_JOINT_CONTROLLER_A_RMS,
        # What the winding can take all day in still air; the controller may allow less.
        "thermal_current_rms_A": thermal_a_rms,
        "continuous": _speed_gear_curve(curves["continuous"], continuous_a_rms),
        "peak": _speed_gear_curve(curves["peak"], ARM_JOINT_CONTROLLER_A_RMS),
        # The grid: one row of each matrix for each torque, one column for each speed.
        "speed_rpm": [float(value) for value in efficiency.speed_rpm],
        "torque_Nm": [float(value) for value in efficiency.torque_Nm],
        # None marks a point the motor cannot reach on this supply and controller.
        "efficiency_pct": matrix(efficiency.efficiency_pct),
        "copper_loss_W": matrix(efficiency.copper_loss_W),
        "iron_loss_W": matrix(efficiency.iron_loss_W),
        "phase_resistance_ohm": resistance,
        "Kt_Nm_per_A_rms": stall_torque / continuous_a_rms,
        # Torque for the heat at standstill, with the winding at 20 C.
        "Km_Nm_per_sqrt_W": stall_torque / math.sqrt(stall_copper_w) if stall_copper_w > 0.0 else None,
        "rotor_inertia_kg_m2": _layout_rotor_inertia_kg_m2(config),
    }


@router.get("/tutorials/arm-joint/solve", tags=["tutorials"])
async def arm_joint_solve(request: Request, stack_mm: float = Query(40.0), turns: int = Query(36)) -> dict[str, Any]:
    """Lesson 22: one design's all-day and burst torque at every speed, and its losses, on 24 V."""

    key = _arm_joint_key(stack_mm, turns)
    cached = _ARM_JOINT_CACHE.get(key)
    if cached is not None:
        return cached
    solver = Magneto2DSolver(launch_surface=True)
    await _claim_lesson_solve(solver)
    worker: asyncio.Future[Any] | None = None
    try:
        thermal_a_rms, _ = await asyncio.to_thread(_arm_joint_continuous, *key)
        # The winding's limit, or the controller's if that is lower.
        continuous_a_rms = min(thermal_a_rms, ARM_JOINT_CONTROLLER_A_RMS)
        config = _arm_joint_config(*key, continuous_a_rms)
        limits = DriveLimits(
            dc_bus_V=ARM_JOINT_BUS_V,
            peak_current_A=ARM_JOINT_CONTROLLER_A_RMS * math.sqrt(2.0),
            continuous_current_A=continuous_a_rms * math.sqrt(2.0),
            max_speed_rpm=ARM_JOINT_MAX_RPM,
        )
        worker = _run_solver_thread(_speed_gear_flux_map, solver, config, limits.peak_winding_current_A)
        flux_map = await _wait_for_lesson_worker(request, worker, timeout=900.0)
        winding = await asyncio.to_thread(winding_resistance, config)
        envelope = torque_speed_envelope(
            flux_map,
            limits,
            phase_resistance_ohm=winding.phase_resistance_ohm,
            winding_temperature_C=winding.winding_temperature_C,
        )
        efficiency = await asyncio.to_thread(
            efficiency_map,
            flux_map,
            limits,
            phase_resistance_ohm=winding.phase_resistance_ohm,
            winding_temperature_C=winding.winding_temperature_C,
            speed_points=ARM_JOINT_SPEED_POINTS,
            torque_points=ARM_JOINT_TORQUE_POINTS,
            envelope=envelope,
        )
        payload = _arm_joint_payload(efficiency, envelope, key, thermal_a_rms, continuous_a_rms, config)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Lesson 22 design solve timed out after 900s") from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)
    _ARM_JOINT_CACHE[key] = payload
    return payload


@router.get("/tutorials/lesson-1/mesh-preview", tags=["tutorials"])
async def lesson_one_mesh_preview(
    airgap_mm: float = Query(LESSON_ONE_DEFAULT_AIRGAP_MM, ge=0.5, le=2.5),
    magnet_arc_pct: float = Query(LESSON_ONE_DEFAULT_MAGNET_ARC_PCT, ge=55.0, le=90.0),
    magnet_thickness_mm: float = Query(LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM, ge=2.5, le=6.0),
    mesh_density: Literal["coarse", "normal", "fine"] = Query("coarse"),
) -> dict[str, Any]:
    """Generate the Lesson 1 2p/6s SPM mesh preview."""

    config = _lesson_one_tutorial_config()
    _apply_lesson_one_geometry_settings(config, airgap_mm, magnet_arc_pct, magnet_thickness_mm)
    if config.solve_params is not None:
        config.solve_params.mesh_density = mesh_density
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(run_magneto2d_mesh_preview, config),
            timeout=300.0,
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Lesson 1 mesh preview timed out after 300s")
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _run_lesson_one_field_composition(
    *,
    source: Literal["pm", "armature"],
    phase_current_a: float,
    current_angle_deg: float,
    airgap_mm: float,
    magnet_arc_pct: float,
    magnet_thickness_mm: float,
    mesh_density: Literal["coarse", "normal", "fine"],
) -> dict[str, Any]:
    config = _lesson_one_field_composition_config(
        phase_current_a,
        current_angle_deg,
        airgap_mm,
        magnet_arc_pct,
        magnet_thickness_mm,
        mesh_density,
    )
    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    solve_function = solve_pm_field_sweep if source == "pm" else solve_armature_field_sweep
    worker: asyncio.Future[Any] | None = None
    try:
        worker = _run_solver_thread(solve_function, config, solver_factory=lambda: solver)
        response = await _wait_for_worker(worker, timeout=300.0)
        return _public_lesson_one_field_composition_payload(response)
    except TimeoutError as exc:
        label = "rotor-only" if source == "pm" else "stator-only"
        raise HTTPException(
            status_code=504,
            detail=f"Lesson 9 {label} field solve timed out after 300s",
        ) from exc
    except SolveCancelledError as exc:
        raise _lesson_solve_cancelled(exc) from exc
    except Magneto2DUnsupportedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        _release_lesson_solve(solver, worker)


@router.get("/tutorials/lesson-1/field-composition/pm", tags=["tutorials"])
async def lesson_one_field_composition_pm(
    phase_current_a: float = Query(7.0, ge=0.0, le=20.0),
    current_angle_deg: float = Query(0.0, ge=0.0, le=360.0),
    airgap_mm: float = Query(LESSON_ONE_DEFAULT_AIRGAP_MM, ge=0.5, le=2.5),
    magnet_arc_pct: float = Query(LESSON_ONE_DEFAULT_MAGNET_ARC_PCT, ge=55.0, le=90.0),
    magnet_thickness_mm: float = Query(LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM, ge=2.5, le=6.0),
    mesh_density: Literal["coarse", "normal", "fine"] = Query("coarse"),
) -> dict[str, Any]:
    """Run the exact zero-current, permanent-magnet-only Lesson 9 sweep."""

    return await _run_lesson_one_field_composition(
        source="pm",
        phase_current_a=phase_current_a,
        current_angle_deg=current_angle_deg,
        airgap_mm=airgap_mm,
        magnet_arc_pct=magnet_arc_pct,
        magnet_thickness_mm=magnet_thickness_mm,
        mesh_density=mesh_density,
    )


@router.get("/tutorials/lesson-1/field-composition/armature", tags=["tutorials"])
async def lesson_one_field_composition_armature(
    phase_current_a: float = Query(7.0, gt=0.0, le=20.0),
    current_angle_deg: float = Query(0.0, ge=0.0, le=360.0),
    airgap_mm: float = Query(LESSON_ONE_DEFAULT_AIRGAP_MM, ge=0.5, le=2.5),
    magnet_arc_pct: float = Query(LESSON_ONE_DEFAULT_MAGNET_ARC_PCT, ge=55.0, le=90.0),
    magnet_thickness_mm: float = Query(LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM, ge=2.5, le=6.0),
    mesh_density: Literal["coarse", "normal", "fine"] = Query("coarse"),
) -> dict[str, Any]:
    """Run the exact Br=0, stator-current-only Lesson 9 sweep."""

    return await _run_lesson_one_field_composition(
        source="armature",
        phase_current_a=phase_current_a,
        current_angle_deg=current_angle_deg,
        airgap_mm=airgap_mm,
        magnet_arc_pct=magnet_arc_pct,
        magnet_thickness_mm=magnet_thickness_mm,
        mesh_density=mesh_density,
    )


@router.get("/tutorials/lesson-1/solve/stream", tags=["tutorials"])
async def lesson_one_solve_stream(
    phase_current_a: float = Query(7.0, ge=0.0, le=20.0),
    current_angle_deg: float = Query(0.0, ge=0.0, le=360.0),
    airgap_mm: float = Query(LESSON_ONE_DEFAULT_AIRGAP_MM, ge=0.5, le=2.5),
    magnet_arc_pct: float = Query(LESSON_ONE_DEFAULT_MAGNET_ARC_PCT, ge=55.0, le=90.0),
    magnet_thickness_mm: float = Query(LESSON_ONE_DEFAULT_MAGNET_THICKNESS_MM, ge=2.5, le=6.0),
    mesh_density: Literal["coarse", "normal", "fine"] = Query("coarse"),
) -> StreamingResponse:
    """Stream Lesson 1's balanced 0-360 loaded torque sweep."""

    config = _lesson_one_tutorial_config()
    _apply_lesson_one_geometry_settings(config, airgap_mm, magnet_arc_pct, magnet_thickness_mm)
    _apply_lesson_one_solve_settings(config, phase_current_a, current_angle_deg)
    if config.solve_params is not None:
        config.solve_params.mesh_density = mesh_density
    config.solve_options = SolveOptionsConfig(
        torque_sweep=True,
        back_emf=False,
        flux_density=True,
        cogging_torque=False,
        thd_analysis=False,
    )

    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)

    async def event_generator():
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        started = time.perf_counter()
        future: asyncio.Task[Any] | None = None

        def on_progress(
            position: int,
            total: int,
            torque_Nm: float | None,
            stage: str = "torque_sweep",
            elec_deg: float | None = None,
            phase_a_V: float | None = None,
            phase_b_V: float | None = None,
            phase_c_V: float | None = None,
            field_line_frame: dict[str, Any] | None = None,
            solver_detail: dict[str, Any] | None = None,
        ) -> None:
            payload: dict[str, Any] = {
                "position": position,
                "total": total,
                "elapsed_s": round(time.perf_counter() - started, 1),
                "stage": stage,
            }
            # The lesson chart reads torque and angle only; the live field
            # frames stay off the wire and are fetched per position from
            # /solve/field-frame/{artifact_id} after the complete event.
            optional_values = {
                "torque_Nm": torque_Nm,
                "angle_deg": elec_deg,
                "phase_a_V": phase_a_V,
                "phase_b_V": phase_b_V,
                "phase_c_V": phase_c_V,
                "solver_detail": solver_detail,
            }
            payload.update(
                {
                    key: value
                    for key, value in optional_values.items()
                    if value is not None
                }
            )
            loop.call_soon_threadsafe(queue.put_nowait, payload)

        try:
            yield _sse_event(
                "progress",
                {
                    "position": 0,
                    "total": 0,
                    "stage": "starting",
                    "elapsed_s": 0,
                },
            )
            future = asyncio.create_task(
                asyncio.to_thread(solver.solve, config, on_progress=on_progress)
            )
            while not future.done():
                try:
                    progress = await asyncio.wait_for(queue.get(), timeout=0.5)
                    yield _sse_event("progress", progress)
                except asyncio.TimeoutError:
                    continue

            while not queue.empty():
                yield _sse_event("progress", queue.get_nowait())

            result = await future
            if _ACTIVE_SOLVE["cancelled"]:
                raise SolveCancelledError("Solve cancelled by user.")
            public_result = await asyncio.to_thread(_lesson_one_solve_payload, result)
            # The solve and response packaging are both complete. Release the
            # single-solver lane before the browser receives the terminal
            # event so an immediate Stator-only / Rotor-only selection cannot
            # race the generator's final cleanup and receive a false 409.
            _release_solve(solver)
            yield _sse_event("complete", public_result)
        except asyncio.CancelledError:
            solver.cancel_active_solve()
            raise
        except Exception as exc:
            yield _sse_event("error", _stream_error_payload(exc))
        finally:
            if future is not None and not future.done():
                solver.cancel_active_solve()
            _release_solve(solver)

    return _SolveLaneStream(
        event_generator(),
        abandon=lambda: _release_solve(solver),
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
