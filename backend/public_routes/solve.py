"""Launch-safe local Magneto2D and feature-gated Elmer solve routes."""

from __future__ import annotations

import asyncio
import contextvars
import errno
import json
import logging
import re
import threading
import time
from collections.abc import AsyncGenerator, Callable
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.types import Receive, Scope, Send

from backend import crash_report, field_frame_codec, run_field_playback, solve_memory
from backend.convergence_reporting import convergence_report
from backend.elmer.capabilities import ElmerCapabilities, discover_elmer
from backend.elmer.errors import (
    ElmerError,
    ElmerUnavailableError,
    ElmerUnsupportedError,
)
from backend.field_artifacts import (
    keep_raw_solver_outputs,
    prune_raw_solver_outputs,
    read_field_line_frame_artifact,
    resolve_solve_cache_artifact_id,
    solve_cache_folders,
)
from backend.field_composition import solve_armature_field_sweep
from backend.field_frame_drawing import MEDIA_TYPE as FIELD_DRAWING_MEDIA_TYPE
from backend.field_frame_drawing import encode_field_drawing
from backend.geometry import validate_geometry, winding_feasibility_warnings
from backend.gmsh_solver import GmshUnavailableError
from backend.input_advisories import geometry_input_advisories, geometry_mesh_advisories
from backend.magneto2d_adapter import (
    Magneto2DExecutionError,
    Magneto2DUnsupportedError,
    get_magneto2d_support_error,
)
from backend.public_field_playback import build_public_field_playback
from backend.public_policy import (
    PublicConfigError,
    PublicSolverId,
    meshed_by_magnetomesh,
    mesher_note,
    normalize_public_mesh_preview_config,
    parse_public_solve_request,
    public_config_support_error,
)
from backend.qualification import classify_qualification
from backend.rotor_loss_solver import planned_positions as rotor_loss_positions
from backend.selected_analyses import solve_selected_analyses
from backend.solve_estimate import estimate_map, estimate_solve, prepared_mesh_elements
from backend.solve_workspace import (
    RUN_ARTIFACT_PREFIX,
    SolveRunWriter,
    SolveWorkspace,
    SolveWorkspaceCapacityError,
    SolveWorkspaceError,
    resolve_run_artifact_id,
    run_artifact_location,
    user_data_root,
)
from backend.solver import Magneto2DSolver
from backend.solver_contract import SolveCancelledError, Solver
from backend.sweep_planning import cogging_angle_grid, cogging_positions_per_period, full_cycle_back_emf_angle_grid, loaded_sweep_plan

_LOGGER = logging.getLogger("coilem.solve")

router = APIRouter()

_EXCLUDED_SUMMARY_FIELDS = frozenset(
    {
        "efficiency_pct",
        "weight_inertia",
        "torque_speed_envelope",
        "thermal_estimate",
        "demag_check",
        "slot_fill_check",
    }
)

_EXCLUDED_RESULT_FIELDS = frozenset(
    {
        "femm_mesh",
        "slotless_noload_diagnostic",
        "loaded_field_diagnostic",
        "thermal_loss_map",
        "core_loss_density_w_per_m3",
    }
)

_ACTIVE_SOLVE: dict[str, Any] = {
    "running": False,
    "cancelled": False,
    "solver": None,
    "run_writer": None,
}

_PUBLIC_FIELD_PLOT_KEYS = frozenset(
    {
        "angle_deg",
        "config_summary",
        "mesh_info",
        "nodes_mm",
        "triangles",
        "regions",
        "element_b_mag_t",
        "element_bx_t",
        "element_by_t",
        "contour_levels",
        "az_nodal",
        "az_min",
        "az_max",
        "n_pole_pitches",
        "total_span_deg",
        # Binned airgap field profile and its summary stats. Both are pure numeric
        # aggregates — airgap_brbt is {span_deg, bin_count, sample_count, bins[]} of
        # angles and tesla values (backend/field_artifacts.py:162-168) and
        # airgap_b_stats is count/mean/p95/max (backend/models/field.py:106-112).
        # Neither carries a path, an artifact id, or any config echo.
        # Lesson 9 plots peak and mean airgap B against airgap length and reads both;
        # without them here the chart is silently empty rather than erroring.
        "airgap_brbt",
        "airgap_b_stats",
    }
)


def _public_artifact_ref(value: Any) -> dict[str, str] | None:
    payload = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    if not isinstance(payload, dict):
        return None
    artifact_id = payload.get("artifact_id")
    if not isinstance(artifact_id, str) or not artifact_id:
        return None
    return {"artifact_id": artifact_id}


def _public_field_plot_payload(value: Any) -> dict[str, Any] | None:
    payload = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    if not isinstance(payload, dict):
        return None
    sanitized = {
        key: payload[key]
        for key in _PUBLIC_FIELD_PLOT_KEYS
        if key in payload and payload[key] is not None
    }
    noload_plot = _public_field_plot_payload(payload.get("noload_plot"))
    if noload_plot is not None:
        sanitized["noload_plot"] = noload_plot
    return sanitized or None


def _public_field_frame_descriptor(value: Any) -> dict[str, Any] | None:
    payload = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    if not isinstance(payload, dict):
        return None
    artifact = _public_artifact_ref(
        payload.get("full_field_frame_artifact") or payload.get("field_frame_artifact")
    )
    if artifact is None:
        return None
    try:
        angle_deg = float(payload.get("angle_deg", 0.0))
    except (TypeError, ValueError):
        angle_deg = 0.0
    descriptor = {
        "angle_deg": angle_deg,
        "field_frame_artifact": artifact,
        "has_pm_only": isinstance(payload.get("noload_plot"), dict),
    }
    # Carry the airgap aggregates on the descriptor as well as the fetched frame.
    # Consumers choose WHICH frame to fetch by comparing peak airgap B across the
    # inline list — Lesson 9 does exactly that (LessonTwoMagneticCircuit.tsx:237).
    # Without these, every comparison resolves to -1, the reduce never swaps, and
    # the lesson silently shows sweep position 0 instead of the peak-flux frame
    # its own caption promises. Same numeric aggregates allowlisted in
    # _PUBLIC_FIELD_PLOT_KEYS above: angles, tesla values and counts, no path,
    # artifact id or config echo.
    for key in ("airgap_brbt", "airgap_b_stats"):
        if payload.get(key) is not None:
            descriptor[key] = payload[key]
    return descriptor


def _public_field_frame_descriptors(values: Any) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        return []
    return [
        descriptor
        for value in values
        if (descriptor := _public_field_frame_descriptor(value)) is not None
    ]


def _public_config_http_error(exc: PublicConfigError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "error_code": "UNSUPPORTED_LAUNCH_CONFIG",
            "message": str(exc),
            "field": exc.field,
        },
    )


def _public_result_payload(
    result: Any,
    *,
    field_playback: dict[str, Any] | None = None,
    retained_field_frame_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Remove post-launch/private result fields from the public payload."""

    payload = result.model_dump(mode="json")
    summary = payload.get("summary")
    if isinstance(summary, dict):
        for field in _EXCLUDED_SUMMARY_FIELDS:
            summary.pop(field, None)
    for field in _EXCLUDED_RESULT_FIELDS:
        payload.pop(field, None)
    solve_metadata = payload.get("solve_metadata")
    if isinstance(solve_metadata, dict):
        solve_metadata.pop("solve_cache_dir", None)
        solve_metadata.pop("postprocess_source_cache_dir", None)
    field_frame_descriptors = _public_field_frame_descriptors(
        payload.get("field_line_frames")
    )
    if field_playback is not None and retained_field_frame_ids is not None:
        field_frame_descriptors = [
            descriptor
            for descriptor in field_frame_descriptors
            if descriptor["field_frame_artifact"]["artifact_id"]
            in retained_field_frame_ids
        ]
        payload["field_playback"] = field_playback
    payload["field_line_frames"] = field_frame_descriptors
    payload["solver_convergence"] = convergence_report(payload)
    return payload


def _package_public_result(result: Any) -> dict[str, Any]:
    # The playback manifest is complete, but its images are drawn after the
    # run is saved (_store_public_result), so results show without waiting
    # for them; the viewer uses the numerical frames until they are ready.
    field_playback, retained_ids = build_public_field_playback(
        getattr(result, "field_line_frames", None),
        mode="resultant_pm",
        draw_images=False,
    )
    return _public_result_payload(
        result,
        field_playback=field_playback,
        retained_field_frame_ids=retained_ids if field_playback is not None else None,
    )


def _project_name(body: dict[str, Any], config: Any) -> str:
    raw_name = body.get("project_name") if "config" in body else None
    if isinstance(raw_name, str) and raw_name.strip():
        return raw_name.strip()[:200]
    return (
        f"coilEM-{str(config.topology).lower()}-"
        f"{config.rotor.pole_count}p{config.stator.slot_count}s"
    )


def _stored_request(body: dict[str, Any]) -> dict[str, Any]:
    """Retain request facts without binding a durable run to a cache key."""

    import hashlib

    payload = dict(body)
    mesh_key = payload.pop("solve_mesh_key", None)
    if mesh_key is not None:
        payload["solve_mesh_key_sha256"] = hashlib.sha256(
            str(mesh_key).encode("utf-8")
        ).hexdigest()
    return payload


def _begin_run(
    body: dict[str, Any],
    config: Any,
) -> tuple[SolveWorkspace, SolveRunWriter]:
    workspace = SolveWorkspace()
    writer = workspace.begin_run(
        project_name=_project_name(body, config),
        config=config.model_dump(mode="json"),
        submitted_request=_stored_request(body),
    )
    return workspace, writer


def _store_public_result(
    workspace: SolveWorkspace,
    writer: SolveRunWriter,
    public_result: dict[str, Any],
) -> dict[str, Any]:
    location = writer.complete(public_result)
    # The saved run holds what this result needs; the raw per-position solver
    # output left in its cache folder is not read again.
    if not keep_raw_solver_outputs():
        prune_raw_solver_outputs(solve_cache_folders(public_result))
    if isinstance(public_result.get("field_playback"), dict):
        # Draw the playback images in the background, frame 0 first; a viewer
        # request for a frame not drawn yet waits for that frame only.
        run_field_playback.start_drawing(workspace, location.project_slug, location.run_id)
    stored = workspace.load_run(location.project_slug, location.run_id)
    result = stored["result"]
    result["saved_run"] = stored["saved_run"]
    result["qualification"] = stored["manifest"].get("provenance", {}).get("qualification")
    return result


def _claim_solve(
    solver: Solver,
    run_writer: SolveRunWriter | None = None,
) -> None:
    if _ACTIVE_SOLVE["running"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "SOLVE_ALREADY_RUNNING",
                "message": "A local electromagnetic solve is already running.",
            },
        )
    _ACTIVE_SOLVE.update(
        {
            "running": True,
            "cancelled": False,
            "solver": solver,
            "run_writer": run_writer,
        }
    )


def _claim_durable_solve(
    solver: Solver,
    body: dict[str, Any],
    config: Any,
) -> tuple[SolveWorkspace, SolveRunWriter]:
    """Claim the single-solve lane before allocating a durable partial run."""

    _claim_solve(solver)
    try:
        workspace, writer = _begin_run(body, config)
    except Exception:
        _release_solve(solver)
        raise
    _ACTIVE_SOLVE["run_writer"] = writer
    return workspace, writer


def _release_solve(solver: Solver) -> None:
    if _ACTIVE_SOLVE.get("solver") is solver:
        _ACTIVE_SOLVE.update(
            {
                "running": False,
                "cancelled": False,
                "solver": None,
                "run_writer": None,
            }
        )


# Set when the launcher starts shutting down. Open solve streams then stop
# waiting for their worker and end, so the server's graceful shutdown is not
# held open by a solver that is still unwinding its process pools (#55).
_SERVER_STOPPING = threading.Event()


def begin_server_shutdown() -> None:
    """Cancel the active solve and end open solve streams, for application exit."""

    try:
        request_active_solve_cancellation()
    finally:
        # Only now, so a stream ending on shutdown finds the cancellation
        # recorded instead of racing its manifest write.
        _SERVER_STOPPING.set()


def _raise_if_server_stopping() -> None:
    if _SERVER_STOPPING.is_set():
        raise SolveCancelledError("coilEM is stopping; the solve was cancelled.")


def _run_solver_thread(function: Any, /, *args: Any, **kwargs: Any) -> asyncio.Future[Any]:
    """Run a solver call on its own thread and return a future for its result.

    ``asyncio.to_thread`` uses the event loop's default executor, which
    ``asyncio.run`` waits for inside the server's shutdown. Here the server
    stops first, and the interpreter waits for this thread at exit. Exit also
    joins the solver's own thread and process pools whatever thread started
    them, so the application's shutdown stops their process workers to keep
    that unwinding short (#55). The solve lane is released only when the
    worker returns.
    """

    loop = asyncio.get_running_loop()
    future: asyncio.Future[Any] = loop.create_future()
    context = contextvars.copy_context()

    def settle(outcome: Any, failed: bool) -> None:
        if future.done():
            return
        if failed:
            future.set_exception(outcome)
        else:
            future.set_result(outcome)

    def run() -> None:
        try:
            outcome, failed = context.run(function, *args, **kwargs), False
        except BaseException as exc:  # noqa: BLE001 - handed to the awaiting coroutine
            outcome, failed = exc, True
        try:
            loop.call_soon_threadsafe(settle, outcome, failed)
        except RuntimeError:  # The event loop closed first, at application exit.
            pass

    threading.Thread(target=run, name="coilem-solver").start()
    return future


async def _wait_for_worker(future: asyncio.Future[Any], *, timeout: float | None) -> Any:
    """Await a solver thread, but stop waiting once the server starts shutting down.

    Neither the timeout nor shutdown cancels the worker: ``asyncio.wait`` leaves
    the future running, and the lane is released when it returns.
    """

    async def worker_or_shutdown() -> Any:
        while not future.done():
            _raise_if_server_stopping()
            await asyncio.wait({future}, timeout=0.25)
        return future.result()

    return await asyncio.wait_for(worker_or_shutdown(), timeout=timeout)


async def _finish_off_loop(function: Any, /, *args: Any, **kwargs: Any) -> Any:
    """Package or save a result like a solve: off the default executor, shutdown-aware.

    On shutdown the route stops waiting. Packaging then fails once its playback
    workers are stopped; a save already underway completes or is recorded as
    cancelled, never both, because the run writer serializes the two.
    """

    return await _wait_for_worker(_run_solver_thread(function, *args, **kwargs), timeout=None)


def _release_after_worker(solver: Solver, future: asyncio.Future[Any] | None) -> None:
    """A disconnected stream must not free the lane while its thread runs."""
    if future is None or future.done():
        _release_solve(solver)
        return

    def finished(task: asyncio.Future[Any]) -> None:
        if not task.cancelled():
            task.exception()  # Retrieve a detached worker's cancellation/error.
        _release_solve(solver)

    future.add_done_callback(finished)


def _stop_solve_worker(solver: Solver) -> None:
    """Stop a worker whose stream ended early: its stop predicate, then its native solve.

    A batch worker checks ``_ACTIVE_SOLVE["cancelled"]`` between native
    solves, where cancelling the solver alone does not reach it. The lane
    stays claimed: pair this with ``_release_after_worker``.
    """
    if _ACTIVE_SOLVE.get("solver") is solver:
        _ACTIVE_SOLVE["cancelled"] = True
    solver.cancel_active_solve()


class _StreamBody:
    """A stream's event generator, noting whether its code ever began to run."""

    def __init__(self, events: AsyncGenerator[str, None]) -> None:
        self._events = events
        self.started = False

    def __aiter__(self) -> _StreamBody:
        return self

    async def __anext__(self) -> str:
        # Set in the same step that enters the generator, so a task cancelled
        # before its first step leaves both untouched.
        self.started = True
        return await self._events.__anext__()

    async def aclose(self) -> None:
        await self._events.aclose()


class _SolveLaneStream(StreamingResponse):
    """The SSE response of a route that claimed the solve lane before returning it.

    Claiming first keeps a second solve's refusal an HTTP 409 before any
    event. Once the body runs it owns the lane: its ``finally`` stops its
    worker and frees the lane when that worker returns. A body that never
    runs (the client left before or while the response headers were sent)
    never reaches that ``finally``, so this response calls ``abandon`` to
    free the lane instead. No worker can be holding it then: only the body
    starts one.
    """

    def __init__(
        self,
        events: AsyncGenerator[str, None],
        *,
        abandon: Callable[[], None],
        headers: dict[str, str] | None = None,
    ) -> None:
        self._body = _StreamBody(events)
        self._abandon = abandon
        super().__init__(self._body, media_type="text/event-stream", headers=headers)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                # Close the body now rather than whenever it is collected: one
                # left at a yield by a failed send runs its cleanup, and one
                # that never ran can no longer start a worker.
                await self._body.aclose()
            finally:
                if not self._body.started:
                    self._abandon()


def _sse_event(event: str, payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    return f"event: {event}\ndata: {encoded}\n\n"


_INSUFFICIENT_DISK_SPACE_CODE = "INSUFFICIENT_DISK_SPACE"
_INSUFFICIENT_DISK_SPACE_MESSAGE = (
    "This computer does not have enough free disk space to complete the solve."
)
_INSUFFICIENT_DISK_SPACE_SUGGESTION = (
    "Free at least 10 GB by deleting old runs from Previous runs or removing "
    "other files, then try again."
)


def _is_insufficient_disk_space(exc: BaseException) -> bool:
    """Recognize native and solver-wrapped disk-full failures."""

    pending: list[BaseException] = [exc]
    seen: set[int] = set()
    disk_full_errnos = {errno.ENOSPC}
    if hasattr(errno, "EDQUOT"):
        disk_full_errnos.add(errno.EDQUOT)
    messages = (
        "no space left on device",
        "not enough space on the disk",
        "disk full",
        "disk quota exceeded",
    )

    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, OSError) and (
            current.errno in disk_full_errnos
            or getattr(current, "winerror", None) == 112
        ):
            return True
        if any(message in str(current).casefold() for message in messages):
            return True
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        if current.__context__ is not None:
            pending.append(current.__context__)
    return False


def _insufficient_disk_space_payload() -> dict[str, Any]:
    return {
        "error_code": _INSUFFICIENT_DISK_SPACE_CODE,
        "message": _INSUFFICIENT_DISK_SPACE_MESSAGE,
        "suggestion": _INSUFFICIENT_DISK_SPACE_SUGGESTION,
    }


def _fail_run_safely(
    run_writer: SolveRunWriter,
    payload: dict[str, Any],
    *,
    cancelled: bool = False,
) -> None:
    """Record a failure without hiding a disk-full response if the write also fails."""

    try:
        run_writer.fail(
            error_code=payload["error_code"],
            message=payload["message"],
            cancelled=cancelled,
        )
    except OSError:
        if payload["error_code"] != _INSUFFICIENT_DISK_SPACE_CODE:
            raise


def _stream_error_payload(exc: Exception) -> dict[str, Any]:
    if _is_insufficient_disk_space(exc):
        return _insufficient_disk_space_payload()
    if isinstance(exc, SolveCancelledError) or _ACTIVE_SOLVE["cancelled"]:
        return {
            "error_code": "SOLVER_CANCELLED",
            "message": "Solve cancelled by user.",
        }
    if solve_memory.ran_out_of_memory(exc):
        return {
            "error_code": solve_memory.OUT_OF_MEMORY_CODE,
            "message": solve_memory.OUT_OF_MEMORY_MESSAGE,
            "suggestion": solve_memory.OUT_OF_MEMORY_SUGGESTION,
        }
    if isinstance(exc, Magneto2DExecutionError) and "nonlinear solve failed to converge" in str(exc).lower():
        # Extract only bounded numerical context; raw CLI errors may contain
        # local paths, full residual histories, or unrelated process output.
        context = re.search(
            r"failed to converge after (\d{1,5}) iterations at rotor_angle_deg=(-?\d{1,6}(?:\.\d{1,6})?)\b",
            str(exc),
            re.IGNORECASE,
        )
        message = "Magneto2D could not find a stable magnetic-field solution within the iteration limit."
        if context:
            iterations, angle = context.groups()
            message = (
                f"Magneto2D could not find a stable magnetic-field solution within {int(iterations)} nonlinear iterations "
                f"(rotor angle {float(angle):g}° mechanical)."
            )
        return {
            "error_code": "NONLINEAR_CONVERGENCE_FAILED",
            "message": message,
            "suggestion": "If using Picard, try Newton (experimental) under Advanced options → Nonlinear solver, then rerun.",
        }
    if isinstance(exc, Magneto2DUnsupportedError):
        return {
            "error_code": "UNSUPPORTED_LAUNCH_CONFIG",
            "message": "Configuration is outside the launch-supported Magneto2D solve boundary.",
        }
    if isinstance(exc, ElmerUnavailableError):
        return {
            "error_code": "ELMER_UNAVAILABLE",
            "message": str(exc) or "A qualified Elmer runtime is unavailable.",
        }
    if isinstance(exc, ElmerUnsupportedError):
        return {
            "error_code": "UNSUPPORTED_LAUNCH_CONFIG",
            "message": str(exc) or "Configuration is outside the qualified Elmer solve boundary.",
        }
    if isinstance(exc, GmshUnavailableError):
        return {
            "error_code": "GMSH_UNAVAILABLE",
            "message": "Gmsh is required for public electromagnetic solves.",
        }
    if isinstance(exc, SolveWorkspaceCapacityError):
        return {
            "error_code": "RUN_STORAGE_LIMIT",
            "message": "The saved-run workspace is full.",
            "suggestion": "Open Previous runs and delete an older saved or incomplete run, then try again.",
        }
    if isinstance(exc, SolveWorkspaceError):
        return {
            "error_code": "RUN_STORAGE_FAILED",
            "message": str(exc),
        }
    if isinstance(exc, ValueError):
        return {
            "error_code": "INVALID_GEOMETRY",
            "message": str(exc),
        }
    if isinstance(exc, ElmerError):
        return {
            "error_code": "SOLVE_FAILED",
            "message": "Elmer solve failed. Review the retained local solver logs for details.",
        }
    payload = {
        "error_code": "SOLVE_FAILED",
        "message": "The electromagnetic solve failed.",
    }
    # A failure with no known cause is what a report is for; the user decides whether to send it.
    # The full error goes to the local log only.
    _LOGGER.error("A solve failed for a reason coilEM does not recognise", exc_info=exc)
    report_id = crash_report.record(exc, "solve")
    if report_id is not None:
        payload["report_id"] = report_id
    return payload


def _mesher_notes(body: dict[str, Any], solver_id: PublicSolverId) -> list[str]:
    """The run's note when its design was made for another mesher. Elmer still meshes with Gmsh."""

    note = mesher_note(body) if solver_id == "magneto2d" else None
    return [note] if note else []


def _validated_solve_request(
    body: dict[str, Any],
    *,
    allow_elmer: bool = True,
) -> tuple[Any, str | None, PublicSolverId, ElmerCapabilities | None]:
    config, solve_mesh_key, solver_id = parse_public_solve_request(body)
    if solver_id == "elmer" and not allow_elmer:
        raise PublicConfigError(
            "This field-composition route is available only for Magneto2D results.",
            field="solver",
        )
    if (
        solver_id == "elmer"
        and config.solve_params is not None
        and config.solve_params.excitation_mode == "ideal_six_step_120"
    ):
        raise PublicConfigError(
            "Ideal six-step excitation uses the built-in Magneto2D solver in the MVP.",
            field="solver",
        )
    support_error = public_config_support_error(
        config,
        require_solve_params=True,
        solver_id=solver_id,
    )
    if support_error is not None:
        raise support_error
    config = meshed_by_magnetomesh(normalize_public_mesh_preview_config(config))
    solve_params = config.solve_params
    assert solve_params is not None
    elmer_capabilities: ElmerCapabilities | None = None
    if solver_id == "elmer":
        if solve_params.mesher == "triangle":
            raise PublicConfigError("Triangle requires Magneto2D.", field="solve_params.mesher")
        elmer_capabilities = discover_elmer()
        if (
            not elmer_capabilities.available
            or not elmer_capabilities.qualified
            or not elmer_capabilities.adapter_ready
        ):
            raise PublicConfigError(
                elmer_capabilities.dependency_reason
                or elmer_capabilities.reason
                or "Install the qualified Elmer 26.2 runtime to enable this solver.",
                field="solver",
            )
        solve_mesh_key = None
        solve_params = solve_params.model_copy(
            update={
                "torque_method": "arkkio",
                "mesh_source": "native",
                "mesher": "gmsh",
                "rotor_rotation_model": "remesh_per_step",
                "stream_noload_field_lines": False,
                # Elmer always runs its frozen Picard profile; Newton is a Magneto2D option.
                "nonlinear_solver": "picard",
                # The Elmer route writes and reads back a full-circle mesh.
                "symmetry": "full",
            }
        )
    else:
        magneto2d_error = get_magneto2d_support_error(config)
        if magneto2d_error is not None:
            raise PublicConfigError(
                "Configuration is outside the launch-supported Magneto2D solve boundary.",
            )
    config = config.model_copy(
        update={
            "solve_params": solve_params.model_copy(
                update={
                    "stream_noload_field_lines": solver_id == "magneto2d",
                    "field_composition_source": "resultant",
                }
            )
        }
    )
    return config, solve_mesh_key, solver_id, elmer_capabilities


def _create_public_solver(
    solver_id: PublicSolverId,
    elmer_capabilities: ElmerCapabilities | None = None,
) -> Solver:
    if solver_id == "elmer":
        # Keep the optional solver implementation out of the default-off launch
        # import graph. The public policy rejects this branch unless the feature
        # was explicitly enabled before the API started.
        from backend.elmer.adapter import ElmerSolver

        return ElmerSolver(
            capabilities=elmer_capabilities or discover_elmer(),
            launch_surface=True,
        )
    return Magneto2DSolver(launch_surface=True)


def _saved_run_playback_location(artifact_id: str) -> tuple[str, str, str] | None:
    """(project, run, path) when ``artifact_id`` names a saved run's playback image."""

    if not artifact_id.startswith(RUN_ARTIFACT_PREFIX):
        return None
    try:
        location = run_artifact_location(artifact_id)
    except SolveWorkspaceError:
        return None
    return location if run_field_playback.is_run_playback_path(location[2]) else None


def _resolve_public_artifact_id(artifact_id: str):
    if artifact_id.startswith(RUN_ARTIFACT_PREFIX):
        try:
            return resolve_run_artifact_id(artifact_id)
        except (FileNotFoundError, SolveWorkspaceError) as exc:
            raise ValueError(str(exc)) from exc
    return resolve_solve_cache_artifact_id(artifact_id)


def _read_public_field_frame(artifact_id: str, *, arrays: bool = False) -> dict[str, Any]:
    """One local field frame's public parts by opaque id, or the HTTP error that says why not."""

    try:
        path = _resolve_public_artifact_id(artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if (
        not path.exists()
        or not path.is_file()
        or (
            not artifact_id.startswith(RUN_ARTIFACT_PREFIX)
            and path.parent.name != "field_line_frames"
        )
        or not path.name.endswith((".json.gz", field_frame_codec.SUFFIX))
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="field frame not found")
    try:
        artifact_payload = read_field_line_frame_artifact(path, arrays=arrays)
    except (OSError, ValueError) as exc:  # a JSON or compact frame that does not parse
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="field frame could not be read",
        ) from exc
    field_frame = _public_field_plot_payload(artifact_payload.get("field_line_frame"))
    if field_frame is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="field frame not found")
    return field_frame


@router.get("/solve/field-frame/{artifact_id}", tags=["solve"])
def get_public_field_frame(artifact_id: str) -> dict[str, Any]:
    """Return one sanitized, local Magneto2D field frame by opaque id.

    Deliberately sync: reading and parsing a ~11 MB frame takes ~0.1 s, so
    FastAPI runs it in its threadpool instead of blocking the event loop that
    serves the lightweight playback rasters while the viewer scrubs.
    """

    return {
        "schema_version": "coilem.public_field_frame.v1",
        "field_line_frame": _read_public_field_frame(artifact_id),
    }


@router.get("/solve/field-frame/{artifact_id}/loaded", tags=["solve"])
def get_public_loaded_field(artifact_id: str) -> Response:
    """Return one field frame without its PM-only field, in the uncompressed compact form.

    What a running solve shows. As JSON it would be four times as large, and writing it would hold up the solve.
    Sync for the same reason as the frame itself.
    """

    loaded = {
        key: value for key, value in _read_public_field_frame(artifact_id, arrays=True).items() if key not in ("noload_plot", "az_nodal")
    }
    return Response(
        field_frame_codec.encode_compact_field_frame(loaded, compressed=False),
        media_type=field_frame_codec.PLAIN_MEDIA_TYPE,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/solve/field-frame/{artifact_id}/drawing", tags=["solve"])
def get_public_field_drawing(artifact_id: str, composition: Literal["frame", "pm"] = "frame") -> Response:
    """Return one field frame, or its PM-only field, as the arrays a zoomed view and the magnifier play.

    Sync for the same reason as the frame itself.
    """

    field_frame = _read_public_field_frame(artifact_id, arrays=True)
    plot = field_frame.get("noload_plot") if composition == "pm" else field_frame
    if not isinstance(plot, dict):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="field composition not found")
    try:
        content = encode_field_drawing(plot)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="field frame has nothing to draw") from exc
    return Response(
        content,
        media_type=FIELD_DRAWING_MEDIA_TYPE,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/solve/playback-status/{artifact_id}", tags=["solve"])
def get_public_playback_status(artifact_id: str, composition: str = "resultant") -> dict[str, Any]:
    """How far a saved run's playback images are drawn, so the viewer can hold Play until they are.

    ``artifact_id`` is any of the run's playback images for the mode being
    viewed. Images that are not a saved run's were drawn with their result,
    so they are always ready. Sync, so FastAPI runs it in its threadpool.
    """

    playback = _saved_run_playback_location(artifact_id)
    if playback is None:
        return {"frames_total": None, "frames_drawn": None, "drawing": False, "ready": True}
    project_slug, run_id, relative = playback
    mode = run_field_playback.playback_mode(relative)
    try:
        progress = run_field_playback.drawing_progress(SolveWorkspace(), project_slug, run_id, mode or "", composition)
    except (FileNotFoundError, SolveWorkspaceError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="playback not found") from exc
    return dict(progress)


@router.get("/solve/playback-frame/{artifact_id}", tags=["solve"])
async def get_public_playback_frame(artifact_id: str) -> FileResponse:
    """Return one pre-rasterized PNG or WebP layer by opaque local-cache id."""

    playback = _saved_run_playback_location(artifact_id)
    if playback is not None:
        # A saved run's image comes from its playback cache folder, drawn again
        # from the run's field frames when the cache has dropped it.
        try:
            path = await asyncio.to_thread(run_field_playback.playback_image, SolveWorkspace(), *playback)
        except (FileNotFoundError, SolveWorkspaceError, TimeoutError) as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="playback frame not found") from exc
        except Exception as exc:  # noqa: BLE001 - a failed redraw, reported without its internals
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="playback frame could not be drawn",
            ) from exc
        return FileResponse(
            path,
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=3600, immutable", "X-Content-Type-Options": "nosniff"},
        )
    try:
        path = _resolve_public_artifact_id(artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if (
        not path.exists()
        or not path.is_file()
        or path.suffix.lower() not in {".png", ".webp"}
        or (
            not artifact_id.startswith(RUN_ARTIFACT_PREFIX)
            and path.parent.parent.name != "field_playback"
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="playback frame not found",
        )
    return FileResponse(
        path,
        media_type="image/png" if path.suffix.lower() == ".png" else "image/webp",
        headers={
            "Cache-Control": "private, max-age=3600, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/solve/field-composition/armature", tags=["solve"])
async def solve_public_armature_field(body: dict[str, Any]) -> dict[str, Any]:
    """Compute an exact Br=0 stator-current field sweep on demand."""

    try:
        config, solve_mesh_key, _, _ = _validated_solve_request(
            body,
            allow_elmer=False,
        )
    except PublicConfigError as exc:
        raise _public_config_http_error(exc) from exc

    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)
    future = _run_solver_thread(
        solve_armature_field_sweep,
        config,
        solve_mesh_key=solve_mesh_key,
        solver_factory=lambda: solver,
        clockwise_positive=True,
    )
    try:
        response = await _wait_for_worker(future, timeout=1200.0)
    except SolveCancelledError as exc:
        raise HTTPException(status_code=409, detail=_stream_error_payload(exc)) from exc
    except (asyncio.TimeoutError, TimeoutError) as exc:
        solver.cancel_active_solve()
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={
                "error_code": "FIELD_COMPOSITION_TIMEOUT",
                "message": "The stator-current field solve timed out after 1200 seconds.",
            },
        ) from exc
    except (Magneto2DUnsupportedError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_stream_error_payload(exc),
        ) from exc
    except GmshUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_stream_error_payload(exc),
        ) from exc
    except Magneto2DExecutionError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_stream_error_payload(exc),
        ) from exc
    finally:
        if not future.done():
            solver.cancel_active_solve()
        _release_after_worker(solver, future)

    return await _package_public_armature_response(response)


async def _package_public_armature_response(
    response: dict[str, Any],
) -> dict[str, Any]:
    """Build the bounded public response shared by one-shot and SSE callers."""

    field_playback, retained_ids = await _finish_off_loop(
        build_public_field_playback,
        response.get("frames"),
        mode="armature",
    )
    frame_descriptors = _public_field_frame_descriptors(response.get("frames"))
    airgap_profiles = [
        {
            "angle_deg": descriptor["angle_deg"],
            "airgap_brbt": descriptor["airgap_brbt"],
        }
        for descriptor in frame_descriptors
        if descriptor.get("airgap_brbt") is not None
    ]
    if field_playback is not None:
        frame_descriptors = [
            descriptor
            for descriptor in frame_descriptors
            if descriptor["field_frame_artifact"]["artifact_id"] in retained_ids
        ]
    public_response = {
        "schema_version": "coilem.public_field_composition.armature.v1",
        "source": response.get("source"),
        "cache_hit": bool(response.get("cache_hit")),
        "elapsed_s": response.get("elapsed_s"),
        "frame_count": response.get("frame_count"),
        "frames": frame_descriptors,
        "airgap_profiles": airgap_profiles,
    }
    if field_playback is not None:
        public_response["field_playback"] = field_playback
    return public_response


@router.post("/solve/field-composition/armature/stream", tags=["solve"])
async def stream_public_armature_field(body: dict[str, Any]) -> StreamingResponse:
    """Stream exact Br=0 stator-current field frames as Magneto2D solves them."""

    try:
        config, solve_mesh_key, _, _ = _validated_solve_request(
            body,
            allow_elmer=False,
        )
    except PublicConfigError as exc:
        config_error = {
            "error_code": "UNSUPPORTED_LAUNCH_CONFIG",
            "message": str(exc),
            "field": exc.field,
        }

        async def config_error_stream():
            yield _sse_event("error", config_error)

        return StreamingResponse(
            config_error_stream(),
            media_type="text/event-stream",
        )

    solver = Magneto2DSolver(launch_surface=True)
    _claim_solve(solver)

    async def event_generator():
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        started = time.perf_counter()
        future: asyncio.Future[Any] | None = None
        stream_closed = threading.Event()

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
            if stream_closed.is_set():
                return
            payload: dict[str, Any] = {
                "position": position,
                "total": total,
                "elapsed_s": round(time.perf_counter() - started, 1),
                "stage": stage,
            }
            optional_values = {
                "angle_deg": elec_deg,
                "solver_detail": solver_detail,
            }
            payload.update(
                {
                    key: value
                    for key, value in optional_values.items()
                    if value is not None
                }
            )
            if field_line_frame is not None:
                descriptor = _public_field_frame_descriptor(field_line_frame)
                if descriptor is not None:
                    payload["field_frame"] = descriptor
                else:
                    inline_plot = _public_field_plot_payload(field_line_frame)
                    if inline_plot is not None:
                        payload["field_line_frame"] = inline_plot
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
            future = _run_solver_thread(
                solve_armature_field_sweep,
                config,
                solve_mesh_key=solve_mesh_key,
                solver_factory=lambda: solver,
                clockwise_positive=True,
                on_progress=on_progress,
            )
            while not future.done():
                _raise_if_server_stopping()
                try:
                    progress = await asyncio.wait_for(queue.get(), timeout=0.5)
                    yield _sse_event("progress", progress)
                except asyncio.TimeoutError:
                    continue

            while not queue.empty():
                yield _sse_event("progress", queue.get_nowait())

            response = await future
            if _ACTIVE_SOLVE["cancelled"]:
                raise SolveCancelledError("Solve cancelled by user.")
            public_response = await _package_public_armature_response(response)
            yield _sse_event("complete", public_response)
        except asyncio.CancelledError:
            solver.cancel_active_solve()
            raise
        except Exception as exc:
            yield _sse_event("error", _stream_error_payload(exc))
        finally:
            stream_closed.set()
            if future is not None and not future.done():
                solver.cancel_active_solve()
            _release_after_worker(solver, future)

    return _SolveLaneStream(
        event_generator(),
        abandon=lambda: _release_solve(solver),
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/solve", tags=["solve"])
async def solve(body: dict[str, Any]) -> dict[str, Any]:
    """Run a launch-supported local electromagnetic solve pipeline."""

    try:
        config, solve_mesh_key, solver_id, elmer_capabilities = _validated_solve_request(body)
    except PublicConfigError as exc:
        raise _public_config_http_error(exc) from exc

    solver = _create_public_solver(solver_id, elmer_capabilities)
    solver_label = "Elmer" if solver_id == "elmer" else "Magneto2D"
    # A map is a resumable batch, not a single operating-point solve. Match
    # the stream route's unbounded batch deadline; /solve/cancel and shutdown
    # still stop the worker and retain its completed points.
    map_requested = solver_id == "magneto2d" and config.solve_options and config.solve_options.torque_speed_envelope
    timeout_seconds = None if map_requested else (1800.0 if solver_id == "elmer" else 1200.0)
    try:
        workspace, run_writer = _claim_durable_solve(solver, body, config)
    except Exception as exc:
        if _is_insufficient_disk_space(exc):
            raise HTTPException(
                status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                detail=_insufficient_disk_space_payload(),
            ) from exc
        if isinstance(exc, SolveWorkspaceError):
            raise HTTPException(
                status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                detail=_stream_error_payload(exc),
            ) from exc
        raise
    future = _run_solver_thread(
        solve_selected_analyses, solver, config, solve_mesh_key=solve_mesh_key,
        should_stop=lambda: bool(_ACTIVE_SOLVE["cancelled"]),
        map_supported=solver_id == "magneto2d",
        input_notes=_mesher_notes(body, solver_id),
    )
    try:
        result = await _wait_for_worker(future, timeout=timeout_seconds)
        public_result = await _finish_off_loop(_package_public_result, result)
        return await _finish_off_loop(
            _store_public_result,
            workspace,
            run_writer,
            public_result,
        )
    except (asyncio.CancelledError, SolveCancelledError) as exc:
        solver.cancel_active_solve()
        run_writer.fail(
            error_code="SOLVER_CANCELLED",
            message="Solve cancelled by user.",
            cancelled=True,
        )
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise HTTPException(status_code=409, detail=_stream_error_payload(exc)) from exc
    except (asyncio.TimeoutError, TimeoutError) as exc:
        solver.cancel_active_solve()
        message = (
            f"{solver_label} solve timed out after {timeout_seconds:.0f} seconds."
            if timeout_seconds is not None else "Map worker reported a timeout. Completed map points are retained for retry."
        )
        run_writer.fail(
            error_code="SOLVE_TIMEOUT",
            message=message,
        )
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={
                "error_code": "SOLVE_TIMEOUT",
                "message": message,
            },
        ) from exc
    except (Magneto2DUnsupportedError, ElmerUnsupportedError) as exc:
        unsupported_message = (
            "Configuration is outside the qualified Elmer solve boundary."
            if solver_id == "elmer"
            else "Configuration is outside the launch-supported Magneto2D solve boundary."
        )
        run_writer.fail(
            error_code="UNSUPPORTED_LAUNCH_CONFIG",
            message=unsupported_message,
        )
        raise _public_config_http_error(
            PublicConfigError(unsupported_message)
        ) from exc
    except GmshUnavailableError as exc:
        run_writer.fail(
            error_code="GMSH_UNAVAILABLE",
            message=f"Gmsh is required for public {solver_label} solves.",
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "GMSH_UNAVAILABLE",
                "message": f"Gmsh is required for public {solver_label} solves.",
            },
        ) from exc
    except Magneto2DExecutionError as exc:
        error_payload = _stream_error_payload(exc)
        _fail_run_safely(run_writer, error_payload)
        raise HTTPException(
            status_code=(
                status.HTTP_507_INSUFFICIENT_STORAGE
                if error_payload["error_code"] == _INSUFFICIENT_DISK_SPACE_CODE
                else status.HTTP_500_INTERNAL_SERVER_ERROR
            ),
            detail=error_payload,
        ) from exc
    except ElmerError as exc:
        error_payload = _stream_error_payload(exc)
        _fail_run_safely(run_writer, error_payload)
        response_status = (
            status.HTTP_507_INSUFFICIENT_STORAGE
            if error_payload["error_code"] == _INSUFFICIENT_DISK_SPACE_CODE
            else status.HTTP_503_SERVICE_UNAVAILABLE
            if isinstance(exc, ElmerUnavailableError)
            else status.HTTP_500_INTERNAL_SERVER_ERROR
        )
        raise HTTPException(
            status_code=response_status,
            detail=error_payload,
        ) from exc
    except ValueError as exc:
        run_writer.fail(
            error_code="INVALID_GEOMETRY",
            message=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "INVALID_GEOMETRY",
                "message": str(exc),
                "field": None,
            },
        ) from exc
    except SolveWorkspaceError as exc:
        error_payload = _stream_error_payload(exc)
        _fail_run_safely(run_writer, error_payload)
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail=error_payload,
        ) from exc
    except Exception as exc:
        error_payload = _stream_error_payload(exc)
        if error_payload["error_code"] == _INSUFFICIENT_DISK_SPACE_CODE:
            _fail_run_safely(run_writer, error_payload)
            raise HTTPException(
                status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                detail=error_payload,
            ) from exc
        if error_payload["error_code"] == solve_memory.OUT_OF_MEMORY_CODE:
            _fail_run_safely(run_writer, error_payload)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=error_payload) from exc
        run_writer.fail(
            error_code="SOLVE_FAILED",
            message=f"{solver_label} solve failed unexpectedly.",
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error_code": "SOLVE_FAILED",
                "message": f"{solver_label} solve failed unexpectedly.",
            },
        ) from exc
    finally:
        if not future.done():
            solver.cancel_active_solve()
        _release_after_worker(solver, future)


@router.post("/solve/validate", tags=["solve"])
async def validate_solve(body: dict[str, Any]) -> dict[str, Any]:
    """Validate the launch-supported solve and return local estimates."""

    try:
        config, solve_mesh_key, solver_id, _ = _validated_solve_request(body)
    except PublicConfigError as exc:
        raise _public_config_http_error(exc) from exc

    errors = validate_geometry(config)
    error_list = [
        {
            "code": error.error_code,
            "message": error.message,
            "suggestion": error.suggestion,
        }
        for error in errors
    ]
    solve_params = config.solve_params
    assert solve_params is not None
    sweep_positions, _ = loaded_sweep_plan(config)
    estimate = estimate_solve(
        config,
        mesh_elements=prepared_mesh_elements(solve_mesh_key, config),
        solver_id=solver_id,
    )
    map_work = None
    map_seconds = map_low = map_high = 0.0
    if config.solve_options and config.solve_options.torque_speed_envelope and config.torque_speed_analysis:
        from backend.flux_linkage_map import MapStore, map_scope_key, point_config

        settings = config.torque_speed_analysis
        # The solve reuses a stored map, or the points a cancelled map finished (selected_analyses).
        try:
            store = MapStore(user_data_root() / "performance_maps", map_scope_key(config, settings.preset))
        except (ValueError, OSError):
            store = None
        map_estimate = estimate_map(settings, mesh_elements=estimate.mesh_elements, store=store,
                                    rotor_positions=rotor_loss_positions(point_config(config, 0, 0, settings.preset)),
                                    rotor_workers=solve_params.magneto2d_workers or 4)
        map_seconds, map_low, map_high = map_estimate.seconds, map_estimate.low_s, map_estimate.high_s
        map_work = {
            "solves": map_estimate.solves,
            "solves_remaining": map_estimate.solves_remaining,
            "positions_per_point": map_estimate.positions_per_point,
            **({
                "rotor_loss_points": map_estimate.rotor_loss_points,
                "rotor_loss_points_remaining": map_estimate.rotor_loss_points_remaining,
                "rotor_loss_positions_per_point": map_estimate.rotor_loss_positions_per_point,
            } if map_estimate.rotor_loss_points else {}),
        }
    warnings = winding_feasibility_warnings(config) + geometry_mesh_advisories(config)
    if estimate.seconds > 120 and solve_params.solve_quality != "quick":
        warnings.append(
            "Estimated solve time exceeds two minutes; use the Preview plan for iteration.",
        )
    if estimate.mesh_elements > 100000:
        warnings.append("Estimated mesh exceeds 100,000 elements and may be slow.")

    return {
        "valid": not error_list,
        "errors": error_list,
        "warnings": warnings,
        "input_notes": [*_mesher_notes(body, solver_id), *geometry_input_advisories(config)],
        "estimated_solve_time_s": round(estimate.seconds + map_seconds, 1),
        "estimated_solve_time_range_s": [round(estimate.low_s + map_low), round(estimate.high_s + map_high)],
        "estimated_mesh_elements": estimate.mesh_elements,
        "estimated_mesh_elements_source": estimate.mesh_elements_source,
        "solve_quality": solve_params.solve_quality,
        "step_deg": solve_params.effective_step_deg(),
        "sweep_positions": sweep_positions,
        "cogging_positions_per_period": cogging_positions_per_period(config),
        "analysis_positions": {
            "torque_sweep": sweep_positions if config.solve_options and config.solve_options.torque_sweep else 0,
            "back_emf": len(full_cycle_back_emf_angle_grid(config, []))
            if config.solve_options and (config.solve_options.back_emf or config.solve_options.thd_analysis) else 0,
            "cogging_torque": len(cogging_angle_grid(config)),
            "losses_efficiency": sweep_positions if config.solve_options and config.solve_options.losses_efficiency else 0,
            **({"rotor_iron_loss": rotor_loss_positions(config)} if config.solve_options and config.solve_options.rotor_iron_loss else {}),
        },
        "torque_speed_map": map_work,
        "qualification": classify_qualification(config),
        "solver_lane": {
            "native_supported": True,
            "reason": None,
            "lane": solver_id,
            "lane_unavailable_reason": None,
        },
    }


@router.post("/solve/stream", tags=["solve"])
async def solve_stream(body: dict[str, Any]) -> StreamingResponse:
    """Stream launch-safe local solver progress and a scrubbed result over SSE."""

    try:
        config, solve_mesh_key, solver_id, elmer_capabilities = _validated_solve_request(body)
    except PublicConfigError as exc:
        config_error = {
            "error_code": "UNSUPPORTED_LAUNCH_CONFIG",
            "message": str(exc),
            "field": exc.field,
        }

        async def config_error_stream():
            yield _sse_event("error", config_error)

        return StreamingResponse(
            config_error_stream(),
            media_type="text/event-stream",
        )

    solver = _create_public_solver(solver_id, elmer_capabilities)
    try:
        workspace, run_writer = _claim_durable_solve(solver, body, config)
    except Exception as exc:
        storage_error = _stream_error_payload(exc)
        if (
            not isinstance(exc, SolveWorkspaceError)
            and storage_error["error_code"] != _INSUFFICIENT_DISK_SPACE_CODE
        ):
            raise

        async def storage_error_stream():
            yield _sse_event("error", storage_error)

        return StreamingResponse(
            storage_error_stream(),
            media_type="text/event-stream",
        )

    async def event_generator():
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        started = time.perf_counter()
        future: asyncio.Future[Any] | None = None
        stream_closed = threading.Event()
        latest_position = 0
        latest_total = 0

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
            nonlocal latest_position, latest_total
            if stream_closed.is_set():
                return
            if total > 0:
                latest_position = position
                latest_total = total
            payload: dict[str, Any] = {
                "position": position,
                "total": total,
                "elapsed_s": round(time.perf_counter() - started, 1),
                "stage": stage,
            }
            optional_values = {
                "torque_Nm": torque_Nm,
                "angle_deg": elec_deg,
                "phase_a_V": phase_a_V,
                "phase_b_V": phase_b_V,
                "phase_c_V": phase_c_V,
                "field_line_frame": field_line_frame,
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
            geometry_errors = validate_geometry(config)
            if geometry_errors:
                run_writer.fail(
                    error_code="INVALID_GEOMETRY",
                    message="; ".join(error.message for error in geometry_errors),
                )
                yield _sse_event(
                    "error",
                    {
                        "error_code": "INVALID_GEOMETRY",
                        "message": "; ".join(error.message for error in geometry_errors),
                    },
                )
                return

            yield _sse_event(
                "progress",
                {
                    "position": 0,
                    "total": 0,
                    "stage": "starting",
                    "elapsed_s": 0,
                },
            )
            future = _run_solver_thread(
                solve_selected_analyses,
                solver,
                config,
                on_progress=on_progress,
                solve_mesh_key=solve_mesh_key,
                should_stop=lambda: bool(_ACTIVE_SOLVE["cancelled"]),
                map_supported=solver_id == "magneto2d",
                input_notes=_mesher_notes(body, solver_id),
            )
            while not future.done():
                _raise_if_server_stopping()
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
            finalization_position = latest_total or latest_position
            yield _sse_event(
                "progress",
                {
                    "position": finalization_position,
                    "total": latest_total,
                    "elapsed_s": round(time.perf_counter() - started, 1),
                    "stage": "packaging_results",
                },
            )
            public_result = await _finish_off_loop(_package_public_result, result)
            yield _sse_event(
                "progress",
                {
                    "position": finalization_position,
                    "total": latest_total,
                    "elapsed_s": round(time.perf_counter() - started, 1),
                    "stage": "saving_run",
                },
            )
            stored_result = await _finish_off_loop(
                _store_public_result,
                workspace,
                run_writer,
                public_result,
            )
            yield _sse_event("complete", stored_result)
        except asyncio.CancelledError:
            solver.cancel_active_solve()
            run_writer.fail(
                error_code="SOLVER_CANCELLED",
                message="Solve cancelled by user.",
                cancelled=True,
            )
            raise
        except GeneratorExit:
            # Closed at an event, as when sending it failed: the client left.
            # A finished run is already closed, so this records only an
            # unfinished one; the finally stops a worker still running.
            run_writer.fail(
                error_code="SOLVER_CANCELLED",
                message="Solve cancelled by user.",
                cancelled=True,
            )
            raise
        except Exception as exc:
            error_payload = _stream_error_payload(exc)
            _fail_run_safely(
                run_writer,
                error_payload,
                cancelled=error_payload["error_code"] == "SOLVER_CANCELLED",
            )
            yield _sse_event("error", error_payload)
        finally:
            stream_closed.set()
            if future is not None and not future.done():
                solver.cancel_active_solve()
            _release_after_worker(solver, future)

    def abandon() -> None:
        # The stream never began: record its run as cancelled, as a
        # disconnect would, and free the lane no worker ever took.
        try:
            run_writer.fail(
                error_code="SOLVER_CANCELLED",
                message="Solve cancelled by user.",
                cancelled=True,
            )
        finally:
            _release_solve(solver)

    return _SolveLaneStream(
        event_generator(),
        abandon=abandon,
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def request_active_solve_cancellation() -> bool:
    """Cancel the active solve and record its run as cancelled; ``False`` when idle.

    Used by ``/solve/cancel`` and by the launcher when it shuts down.
    """

    solver = _ACTIVE_SOLVE.get("solver")
    if not _ACTIVE_SOLVE["running"] or solver is None:
        return False

    _ACTIVE_SOLVE["cancelled"] = True
    try:
        # Stop the solver first: a failed manifest write must not leave it running.
        solver.cancel_active_solve()
    finally:
        run_writer = _ACTIVE_SOLVE.get("run_writer")
        if isinstance(run_writer, SolveRunWriter):
            run_writer.fail(
                error_code="SOLVER_CANCELLED",
                message="Solve cancelled by user.",
                cancelled=True,
            )
    return True


@router.post("/solve/cancel", tags=["solve"])
async def cancel_solve() -> dict[str, str]:
    """Cancel the active public electromagnetic solve, if one exists."""

    solver = _ACTIVE_SOLVE.get("solver")
    try:
        if not request_active_solve_cancellation():
            return {"status": "no_active_solve"}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error_code": "CANCEL_FAILED",
                "message": "Failed to stop the active electromagnetic solve.",
            },
        ) from exc
    if await _wait_for_solve_release(solver, timeout=_CANCEL_RELEASE_WAIT_S):
        return {"status": "cancelled"}
    return {"status": "cancelling"}


# A cancel that lands while Gmsh is meshing cannot interrupt it: the worker
# notices only when the mesh returns, and the solve lane stays claimed until
# then. Answering the cancel request before that let the next "Run analysis"
# be refused with SOLVE_ALREADY_RUNNING (#266).
_CANCEL_RELEASE_WAIT_S = 60.0


async def _wait_for_solve_release(solver: Solver | None, *, timeout: float) -> bool:
    """Wait until the cancelled solve has given the lane back; ``False`` on timeout."""

    deadline = time.monotonic() + timeout
    while _ACTIVE_SOLVE["running"] and _ACTIVE_SOLVE.get("solver") is solver:
        if _SERVER_STOPPING.is_set() or time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.05)
    return True
