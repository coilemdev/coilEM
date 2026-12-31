"""Local thermal estimates, cancellable bracket/rating jobs and frozen supplements."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import math
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import Field

from backend.benchmark_suite.temperature_metrics import InterpolationAcceptance, thermal_processing_identity
from backend.flux_linkage_map import map_computation_identity
from backend.models import DriveLimits, IronLoss
from backend.models.thermal import ThermalInputs, ThermalModel
from backend.public_policy import PublicConfigError
from backend.public_routes import solve as solve_routes
from backend.public_routes.performance import _map_store
from backend.resources import data_file
from backend.running_point import mesher_note, run_losses, settle_running_point
from backend.solve_workspace import SolveWorkspace, SolveWorkspaceError, _atomic_write_json, user_data_root
from backend.solver_contract import SolveCancelledError
from backend.temperature_maps import solve_temperature_bracket
from backend.thermal_guidance import explain_unavailable
from backend.thermal_network import thermal_estimate
from backend.thermal_rating import CouplingSettings, hot_map_default_C, thermal_rating
from backend.thermal_reporting import rotor_loss_scope_note, thermal_run_losses

router = APIRouter(tags=["thermal"])


class ThermalRunRef(ThermalModel):
    project_slug: str
    run_id: str


class ThermalPointRequest(ThermalModel):
    saved_run: ThermalRunRef | None = None
    request: dict[str, Any]
    source: dict[str, Any]
    inputs: ThermalInputs
    design_name: str = Field(default="Motor", max_length=200)


class ThermalRatingRequest(ThermalModel):
    saved_run: ThermalRunRef | None = None
    request: dict[str, Any]
    inputs: ThermalInputs
    limits: DriveLimits
    low_C: float = 20
    # None: the magnet grade's highest operating temperature (hot_map_default_C).
    high_C: float | None = None
    preset: Literal["preview", "standard"] = "preview"
    coupling: CouplingSettings = Field(default_factory=CouplingSettings)
    control: Literal["mtpa", "least_loss"] = "mtpa"
    user_magnet_C: float | None = None
    speed_samples: int = Field(default=13, ge=2, le=61)
    running_torque_points: Literal[0, 13] = 0
    design_name: str = Field(default="Motor", max_length=200)


def _config(request):
    try:
        config, _, solver_id, _ = solve_routes._validated_solve_request(request, allow_elmer=False)
    except PublicConfigError as exc:
        raise solve_routes._public_config_http_error(exc) from exc
    if solver_id != "magneto2d":
        raise ValueError("Thermal estimates use the Magneto2D motor model")
    return config


def _latest_path(ref, kind):
    digest = hashlib.sha256(json.dumps([ref.project_slug, ref.run_id, kind]).encode()).hexdigest()
    return user_data_root() / "thermal_analyses" / "by_run" / (digest + ".json")


def _saved_report(ref):
    workspace = SolveWorkspace()
    try:
        saved = workspace.load_run(ref.project_slug, ref.run_id, include_material=True)
    except (FileNotFoundError, SolveWorkspaceError, ValueError) as exc:
        raise HTTPException(404, "The originating saved run could not be opened.") from exc
    if not saved["integrity"]["valid"]:
        raise HTTPException(409, "The originating saved run failed its integrity checks.")
    return {field: saved[field] for field in ("project", "request", "result", "material", "manifest")}


def _freeze(kind, config, inputs, result, *, saved_run=None, **extra):
    identity = uuid.uuid4().hex
    record = dict(id=identity, kind=kind, config=config.model_dump(mode="json"), inputs=inputs.model_dump(mode="json"),
                  result=result.model_dump(mode="json"), computation_identity=map_computation_identity(config), **extra)
    # Both point and rating temperatures depend on the thermal reduction. Keep
    # that provenance separate so correcting it neither invalidates EM maps nor
    # repins EM guards. Older frozen records retain their original identities.
    backend_root = Path(__file__).resolve().parents[1]
    sources = ("thermal_network.py", "thermal_guidance.py", "models/thermal.py", "winding_resistance.py", "loss_breakdown.py",
               "mechanical_loss.py", "thermal_reporting.py", "public_routes/thermal.py")
    if kind in ("rating", "running"):
        sources += ("thermal_rating.py", "thermal_curve_losses.py", "temperature_maps.py", "drive_performance.py",
                    "winding_ac_loss.py", "models/losses.py")
    if kind == "rating":
        sources += ("thermal_targets.py",)
    if kind == "running":
        sources += ("running_point.py",)
    record["computation_identity"][f"thermal_{kind}_processing"] = {
        name: hashlib.sha256((backend_root / name).read_bytes()).hexdigest() for name in sources
    }
    root = user_data_root() / "thermal_analyses"
    root.mkdir(parents=True, exist_ok=True)
    path = root / (identity + ".json")
    temporary = path.with_suffix(".tmp")
    if saved_run is not None:
        record["saved_run"] = saved_run.model_dump()
    temporary.write_text(json.dumps(record, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
    if saved_run is not None:
        pointer = _latest_path(saved_run, kind)
        _atomic_write_json(pointer, identity)
    return record


def _record(identity):
    if not re.fullmatch(r"[0-9a-f]{32}", identity):
        raise HTTPException(404, "Thermal analysis not found")
    try:
        return json.loads((user_data_root() / "thermal_analyses" / (identity + ".json")).read_text())
    except (OSError, ValueError) as exc:
        raise HTTPException(404, "Thermal analysis not found") from exc


def _acceptance(bracket):
    try:
        rechecked = json.loads(data_file("benchmarks/thermal-v0.6/rotor-heat-recomputed.json").read_text())
        if rechecked["thermal_processing_sha256"] != thermal_processing_identity():
            return None  # Historical temperature comparisons cannot attest new paths.
    except (OSError, ValueError, KeyError):
        return None
    for name in ("spm_8p12s_concentrated", "ipm_flat_8p12s_fsae"):
        try:
            raw = data_file(f"benchmarks/thermal-v0.6/{name}-native.json").read_bytes()
            record = json.loads(raw)
        except (OSError, ValueError):
            continue
        if (record["bracket"]["low"]["scope_key"] == bracket.low.scope_key
                and record["bracket"]["high"]["scope_key"] == bracket.high.scope_key
                and record["bracket"]["low"]["current_peak_A"] == bracket.low.current_peak_A
                and record["bracket"]["low"]["gamma_deg"] == bracket.low.gamma_deg):
            for fresh in rechecked["native"]:
                if (fresh["case_id"] == name and fresh["source_bundle_sha256"] == hashlib.sha256(raw).hexdigest()
                        and fresh["source_scope_keys"] == [bracket.low.scope_key, bracket.high.scope_key]):
                    return InterpolationAcceptance.model_validate(fresh["acceptance"])
    return None


async def _solved_point(body: ThermalPointRequest) -> tuple[dict[str, Any] | None, Any, dict[str, Any]]:
    """The saved run if there is one, the design it was solved with, and its summary with torque and iron loss."""

    saved = await asyncio.to_thread(_saved_report, body.saved_run) if body.saved_run else None
    config = _config({"config": saved["request"]["resolved_config"]} if saved else body.request)
    # Preflight computation identity also gives a clear error before saving.
    _map_store(config, "preview")
    # Same local supplied-result trust boundary as run-report export. The
    # frozen config/summary is reproducible, not server-attested solve evidence.
    summary = (saved["result"] if saved else body.source).get("summary")
    if not isinstance(summary, dict) or not summary.get("iron_loss"):
        raise ValueError("Thermal estimates use this run's losses. Turn on Losses & efficiency under "
                         "Solve > Analysis, then solve again.")
    torque = summary.get("avg_torque_Nm")
    if isinstance(torque, bool) or not isinstance(torque, (int, float)) or not math.isfinite(torque):
        raise ValueError("Thermal estimates use this run's torque, and this run has none. Solve the operating "
                         "point with torque and losses, then try again.")
    return saved, config, summary


def _run_origin_note(saved) -> str:
    return ("Uses the original saved electromagnetic run." if saved else
            "Uses the supplied run summary; its match to this design has not been independently verified.")


@router.post("/performance/thermal/point")
async def thermal_point(body: ThermalPointRequest):
    try:
        saved, config, summary = await _solved_point(body)
        iron = IronLoss.model_validate(summary["iron_loss"])
        winding, losses = thermal_run_losses(config, summary, iron)
        if winding is None or losses is None:
            raise ValueError("Solve this operating point with winding and iron-loss outputs first")
        result = await asyncio.to_thread(thermal_estimate, config, body.inputs, winding, losses, iron, with_copper_feedback=True)
        result = await asyncio.to_thread(explain_unavailable, result, config, body.inputs, winding, losses, iron)
        result.notes.append(_run_origin_note(saved))
        if note := rotor_loss_scope_note(summary):
            result.notes.append(note)
        # Store only the numerical source and provenance, never large field media.
        source = saved["result"] if saved else body.source
        source = {key: source[key] for key in ("summary", "solve_metadata") if key in source}
        return _freeze("point", config, body.inputs, result, source=source, design_name=body.design_name, saved_run=body.saved_run)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc


def _job_stream(solver, work):
    """Run ``work(progress, should_stop, closed)`` in the solve lane this request holds, and stream what it reports.

    ``closed()``: the client has gone, so nobody receives a result.
    """

    async def events():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        future = None
        # Set when the stream ends; a worker still running then has no listener.
        stream_closed = threading.Event()

        def progress(stage, done=0, total=0):
            if not stream_closed.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, dict(stage=stage, done=done, total=total))

        def should_stop():
            # The work runs partly between native solves, where cancelling the
            # solver alone does not reach it.
            return stream_closed.is_set() or bool(solve_routes._ACTIVE_SOLVE["cancelled"])

        try:
            yield solve_routes._sse_event("progress", dict(stage="Starting", done=0, total=0))
            future = solve_routes._run_solver_thread(lambda: work(progress, should_stop, stream_closed.is_set))
            while not future.done():
                try:
                    yield solve_routes._sse_event("progress", await asyncio.wait_for(queue.get(), timeout=0.5))
                except asyncio.TimeoutError:
                    solve_routes._raise_if_server_stopping()
            yield solve_routes._sse_event("complete", await future)
        except Exception as exc:
            yield solve_routes._sse_event("error", dict(error_code="THERMAL_JOB_FAILED", message=str(exc)))
        finally:
            # Client disconnect, task cancellation (CancelledError) and closing
            # the iterator (GeneratorExit at a yield) all end here. A worker
            # still running is told to stop, both the work between native
            # solves and the native solve itself, and the lane is freed only
            # once that worker has returned.
            stream_closed.set()
            try:
                if future is not None and not future.done():
                    solve_routes._stop_solve_worker(solver)
            finally:
                solve_routes._release_after_worker(solver, future)
    return solve_routes._SolveLaneStream(events(), abandon=lambda: solve_routes._release_solve(solver))


@router.post("/performance/thermal/running/stream")
async def running_point_stream(body: ThermalPointRequest):
    """The solved operating point at the temperatures its own losses give, from one to a few more field solves."""

    try:
        saved, config, summary = await _solved_point(body)
        run_losses(config, summary)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    solver = solve_routes._create_public_solver("magneto2d")
    solve_routes._claim_solve(solver)

    def work(progress, should_stop, closed):
        result = settle_running_point(config, summary, body.inputs, solve=solver.numbers_only().solve, should_stop=should_stop,
                                      progress=progress)
        if closed():
            raise SolveCancelledError("The stream closed before the calculation finished.")
        result.mesher_note = mesher_note(result, saved["result"] if saved else body.source)
        result.notes.append(_run_origin_note(saved))
        return _freeze("running", config, body.inputs, result, design_name=body.design_name, saved_run=body.saved_run)

    return _job_stream(solver, work)


@router.post("/performance/thermal/stream")
async def thermal_stream(body: ThermalRatingRequest):
    from backend.magnet_temperature import magnet_temperature_unavailable_reason

    try:
        saved = await asyncio.to_thread(_saved_report, body.saved_run) if body.saved_run else None
        config = _config({"config": saved["request"]["resolved_config"]} if saved else body.request)
        if body.high_C is None:
            body = body.model_copy(update={"high_C": hot_map_default_C(config.materials.magnet_grade)})
        if body.low_C >= body.high_C:
            raise ValueError("Temperature brackets must be strictly increasing")
        for temperature in (body.low_C, body.high_C):
            reason = magnet_temperature_unavailable_reason(config.materials.magnet_grade, temperature)
            if reason:
                raise ValueError(reason)
        _map_store(config, body.preset)
        # The drive limits its line current and voltage; the design's connection says what each winding sees.
        limits = body.limits.for_connection(config.winding.connection)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    solver = solve_routes._create_public_solver("magneto2d")
    solve_routes._claim_solve(solver)

    def work(progress, should_stop, closed):
        progress("Solving the cold and hot torque-speed maps")
        # Both maps have the same grid, so the two counts run on as one.
        bracket = solve_temperature_bracket(config, body.low_C, body.high_C, peak_current_A=limits.peak_winding_current_A,
            solve=solver.numbers_only().solve, store_root=user_data_root() / "performance_maps", preset=body.preset,
            should_stop=should_stop,
            progress=lambda index, done, total: progress(f"Solving the {'hot' if index else 'cold'} map", done + index * total, 2 * total))
        progress("Finding the torque each speed can hold")
        rating = thermal_rating(bracket, body.inputs, limits, coupling=body.coupling, control=body.control,
            speed_samples=body.speed_samples, running_torque_points=body.running_torque_points,
            user_magnet_C=body.user_magnet_C, acceptance=_acceptance(bracket),
            direct_solve=solver.numbers_only().solve, should_stop=should_stop,
            progress=lambda done, total: progress("Checking each speed's limiting point with a direct solve", done, total))
        if closed():
            # Nobody receives a record for a job the client walked away from.
            raise SolveCancelledError("The thermal stream closed before the rating finished.")
        return _freeze("rating", config, body.inputs, rating, bracket=bracket.model_dump(mode="json"), design_name=body.design_name,
                       saved_run=body.saved_run, curve_options=dict(lowC=body.low_C, highC=body.high_C, userMagnetC=body.user_magnet_C))

    return _job_stream(solver, work)


@router.get("/performance/thermal/latest/{project_slug}/{run_id}/{kind}")
def latest_thermal(project_slug: str, run_id: str, kind: Literal["point", "rating", "running"]):
    ref = ThermalRunRef(project_slug=project_slug, run_id=run_id)
    try:
        identity = json.loads(_latest_path(ref, kind).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return _record(identity)


@router.get("/performance/thermal/record/{identity}")
async def thermal_record(identity: str):
    return _record(identity)


@router.get("/performance/thermal/report/{identity}/{kind}")
async def thermal_report(identity: str, kind: Literal["pdf", "csv"], project_slug: str | None = None, run_id: str | None = None):
    from backend.thermal_reporting import running_point_csv_rows, running_point_story, thermal_csv_rows, thermal_story

    record = _record(identity)
    result = record["result"]
    if record["kind"] == "point":
        from backend.public_report import build_public_run_csv, build_public_run_pdf
        source = record.get("source") or {}
        ref = record.get("saved_run")
        if ref or (project_slug and run_id):
            origin = ThermalRunRef.model_validate(ref) if ref else ThermalRunRef(project_slug=project_slug, run_id=run_id)
            arguments = await asyncio.to_thread(_saved_report, origin)
            original = arguments["result"]
            if not ref:
                # Before saved-run references, a point kept its exact source summary and solve timestamp.
                timestamp = (source.get("solve_metadata") or {}).get("timestamp")
                if (not timestamp or timestamp != original.get("solve_metadata", {}).get("timestamp")
                        or source.get("summary") != original.get("summary")):
                    raise HTTPException(409, "This thermal estimate could not be matched to the selected saved run.")
            source = original
        else:
            arguments = dict(project=record["config"], request={"resolved_config": record["config"]}, material={},
                             manifest={"project_name": record.get("design_name", "Motor")})
        arguments["result"] = {**source, "summary": {**source.get("summary", {}), "thermal": result}}
        content = build_public_run_csv(**arguments) if kind == "csv" else build_public_run_pdf(**arguments)
        media = "text/csv" if kind == "csv" else "application/pdf"
    elif kind == "csv":
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["section", "field", "unit", "value", "sample_index"])
        writer.writerows(running_point_csv_rows(result) if record["kind"] == "running" else thermal_csv_rows(record))
        content, media = output.getvalue().encode(), "text/csv"
    else:
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate
        output = io.BytesIO()
        doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=42.52, rightMargin=42.52,
                                title="coilEM thermal analysis", author="coilEM")
        doc.build(running_point_story(result) if record["kind"] == "running" else thermal_story(result, rating=record["kind"] == "rating"))
        content, media = output.getvalue(), "application/pdf"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="thermal-{identity}.{kind}"'})
