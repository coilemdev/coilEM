"""Allowlisted local API entry point for the public coilEM distribution."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend import __version__, crash_report, self_upgrade, update_check
from backend.custom_materials import SteelImportRequest, import_steel
from backend.elmer.capabilities import discover_elmer
from backend.mesh_generator import mesher_from_environment
from backend.platform_info import get_platform_info
from backend.public_material_catalog import (
    PublicMaterialCatalogResponse,
    build_public_material_catalog,
)
from backend.public_policy import EXPERIMENTAL_IPM_TOPOLOGIES, experimental_rotors_enabled, public_elmer_enabled
from backend.public_routes.halbach import (
    halbach_capability_payload,
)
from backend.public_routes.halbach import (
    router as halbach_router,
)
from backend.public_routes.performance import router as performance_router
from backend.public_routes.preview import router as preview_router
from backend.public_routes.runs import router as runs_router
from backend.public_routes.solve import router as solve_router
from backend.public_routes.thermal import router as thermal_router
from backend.public_routes.tutorials import router as tutorials_router
from backend.public_security import (
    bound_ui_origin,
    launcher_ui_origins,
    public_request_rejection,
    public_ui_origins,
)
from backend.public_ui import install_ui_routes, ui_reload_token
from backend.resources import build_identity
from backend.solve_workspace import user_data_root_id

# Route templates, not request URLs: the allowlist test compares this set against
# every ``route.path`` the app serves, so entries carry path parameters
# (``{artifact_id}``) but never a query string. Query parameters are validated by
# the route signatures instead, and the SSE routes are ordinary GET/POST paths
# here — the streaming response does not change the served path.
PUBLIC_API_PATHS = frozenset(
    {
        "/health",
        "/halbach/export/{export_kind}",
        "/halbach/linear/mesh-preview",
        "/halbach/linear/preview",
        "/halbach/linear/solve",
        "/halbach/linear/solve/stream",
        "/halbach/linear/solve/validate",
        "/halbach/mesh-preview",
        "/halbach/preview",
        "/halbach/solve",
        "/halbach/solve/stream",
        "/halbach/solve/validate",
        "/materials",
        "/materials/import",
        "/openapi.json",
        "/performance/thermal/point",
        "/performance/thermal/running/stream",
        "/performance/thermal/stream",
        "/performance/thermal/latest/{project_slug}/{run_id}/{kind}",
        "/performance/thermal/record/{identity}",
        "/performance/thermal/report/{identity}/{kind}",
        "/performance/drive",
        "/performance/map/status",
        "/performance/map/stream",
        "/performance/report/{kind}",
        "/preview",
        "/runs",
        "/runs/{project_slug}/{run_id}",
        "/runs/{project_slug}/{run_id}/comparison",
        "/runs/{project_slug}/{run_id}/comparison/field",
        "/runs/{project_slug}/{run_id}/open-folder",
        "/runs/{project_slug}/{run_id}/package.zip",
        "/runs/{project_slug}/{run_id}/report.csv",
        "/runs/{project_slug}/{run_id}/report.pdf",
        "/solve",
        "/solve/cancel",
        "/solve/field-composition/armature",
        "/solve/field-composition/armature/stream",
        "/solve/field-frame/{artifact_id}",
        "/solve/field-frame/{artifact_id}/drawing",
        "/solve/field-frame/{artifact_id}/loaded",
        "/solve/playback-frame/{artifact_id}",
        "/solve/playback-status/{artifact_id}",
        "/solve/stream",
        "/solve/validate",
        "/solver/mesh-preview",
        "/tutorials/airgap-tax/solve",
        "/tutorials/cogging/geometry",
        "/tutorials/cogging/solve",
        "/tutorials/cogging/skew-load",
        "/tutorials/coil-field/solve",
        "/tutorials/speed-gear/geometry",
        "/tutorials/speed-gear/solve",
        "/tutorials/losses/solve",
        "/tutorials/arm-joint/motors",
        "/tutorials/arm-joint/solve",
        "/tutorials/current-field/solve",
        "/tutorials/chapter-1-capstone/solve",
        "/tutorials/field-force/magnet-only/solve",
        "/tutorials/field-force/motor/solve",
        "/tutorials/field-force/solve",
        "/tutorials/field-force/wire-only/solve",
        "/tutorials/follow-the-flux/solve",
        "/tutorials/heat-path/solve",
        "/tutorials/iron-saturation/solve",
        "/tutorials/iron-saturation/spm-tooth/solve",
        "/tutorials/iron-saturation/tooth/solve",
        "/tutorials/layouts/geometry",
        "/tutorials/layouts/playback",
        "/tutorials/layouts/solve",
        "/tutorials/lesson-1/field-composition/armature",
        "/tutorials/lesson-1/field-composition/pm",
        "/tutorials/lesson-1/mesh-preview",
        "/tutorials/lesson-1/solve/stream",
        "/tutorials/magnet-circuit/geometry",
        "/tutorials/magnet-circuit/playback",
        "/tutorials/magnet-circuit/solve",
        "/tutorials/motor-constants/geometry",
        "/tutorials/motor-constants/playback",
        "/tutorials/motor-constants/solve",
        "/tutorials/progress",
        "/tutorials/rotating-field/motor-geometry",
        "/tutorials/rotating-field/motor-sweep",
        "/tutorials/rotating-field/sweep",
        "/tutorials/rotor-chase/solve",
        "/tutorials/slots-poles/geometry",
        "/tutorials/slots-poles/playback",
        "/tutorials/slots-poles/solve",
        "/tutorials/three-phase-motor/geometry",
        "/tutorials/three-phase-motor/sweep",
        "/crash-reports",
        "/crash-reports/{report_id}",
        "/crash-reports/{report_id}/send",
        "/updates",
        "/updates/upgrade",
    }
)

PUBLIC_UI_ORIGINS = public_ui_origins()
system_router = APIRouter()


async def guard_public_requests(request: Request, call_next):
    """Reject untrusted browser actions and preserve CORS cache separation.

    Playback WebPs are intentionally browser-cacheable. A response to a worker
    or other request without an Origin header otherwise lacks ``Vary: Origin``;
    Chromium can then reuse that headerless response for a later cross-origin
    fetch and reject it even though the origin is allowlisted.
    """

    rejection = public_request_rejection(
        request,
        request.app.state.public_ui_origins,
        host_port=request.app.state.public_host_port,
    )
    if rejection is not None:
        code, error = rejection
        return JSONResponse(
            {"detail": {"error_code": error, "message": "This API accepts trusted local requests only."}},
            status_code=code,
            headers={"Vary": "Origin", "Cache-Control": "no-store"},
        )
    response = await call_next(request)
    vary_values = {
        value.strip().lower()
        for value in response.headers.get("Vary", "").split(",")
        if value.strip()
    }
    if "origin" not in vary_values:
        response.headers.append("Vary", "Origin")
    return response


@system_router.get("/health", tags=["system"])
async def health_check() -> dict[str, Any]:
    """Return local runtime facts and safe optional-solver availability."""

    platform_info = get_platform_info()
    elmer_enabled = public_elmer_enabled()
    elmer = (
        {
            "feature_enabled": True,
            **(await asyncio.to_thread(discover_elmer)).safe_health_payload(),
        }
        if elmer_enabled
        else {
            "feature_enabled": False,
            "available": False,
            "qualified": False,
            "adapter_ready": False,
            "reason": "Elmer is disabled for this launch.",
        }
    )
    reload_token = ui_reload_token()
    return {
        **({"ui_reload_token": reload_token} if reload_token is not None else {}),
        "status": "ok",
        "mode": "local",
        "solver": "magneto2d",
        "network_required": False,
        "platform": {
            "system": platform_info["system"],
            "machine": platform_info["machine"],
        },
        "version": __version__,
        "user_data_root_id": user_data_root_id(),
        "build": build_identity(),
        "capabilities": {
            "elmer": elmer,
            "halbach_array_2d": halbach_capability_payload(),
            "experimental_slot_shapes": os.getenv("COILEM_EXPERIMENTAL_SHAPES") == "1",
            "experimental_surface_magnets": os.getenv("COILEM_EXPERIMENTAL_SHAPES") == "1",
            # The optional Triangle package (pip install -e ".[triangle]"). The app offers
            # the Triangle stator mesher only where a solve could use it.
            "triangle_mesher": importlib.util.find_spec("triangle") is not None,
            "experimental_rotors": {
                "enabled": experimental_rotors_enabled(),
                "families": sorted(EXPERIMENTAL_IPM_TOPOLOGIES) if experimental_rotors_enabled() else [],
                "switch": "COILEM_EXPERIMENTAL_ROTORS",
            },
        },
    }


@system_router.get("/updates", tags=["system"])
async def update_status(request: Request) -> dict[str, Any]:
    """Say whether a newer coilEM is released, from the last daily check.

    Reading this never waits on the network. Under the launcher it starts the
    background check once the day has changed, so an app left open still hears
    of a release; the answer shows on the next read.
    """

    return await asyncio.to_thread(_update_status, request.app)


def _update_status(application: FastAPI) -> dict[str, Any]:
    update_check.check_if_due()
    status = update_check.status()
    can_restart = getattr(application.state, "request_upgrade", None) is not None
    return {
        **status,
        # Whether "Upgrade and restart" can do the upgrade itself (backend/self_upgrade.py).
        "self_upgrade": bool(status["latest"]) and can_restart and self_upgrade.plan() is not None,
        "last_upgrade": self_upgrade.last_outcome(),
    }


@system_router.post("/updates/upgrade", tags=["system"], status_code=202)
async def upgrade_and_restart(request: Request) -> dict[str, Any]:
    """Stop serving, upgrade coilEM and start it again on the same port.

    The launcher does the work after this answers; see backend/self_upgrade.py.
    Refused while a solve is running, because stopping would discard it.
    """

    status = await asyncio.to_thread(_update_status, request.app)
    steps = self_upgrade.plan() if status["self_upgrade"] else None
    if steps is None:
        raise HTTPException(
            status_code=409,
            detail={"error_code": "UPGRADE_UNAVAILABLE", "message": "This copy of coilEM cannot upgrade itself. Upgrade it from a terminal."},
        )
    from backend.public_routes.solve import _ACTIVE_SOLVE

    if _ACTIVE_SOLVE["running"]:
        raise HTTPException(
            status_code=409,
            detail={"error_code": "SOLVE_RUNNING", "message": "A solve is running. Wait for it to finish, or cancel it, then upgrade."},
        )
    request.app.state.request_upgrade(steps)
    return {"restarting": True, "from": status["current"], "to": status["latest"]}


@system_router.get("/materials", tags=["system"])
async def list_materials() -> PublicMaterialCatalogResponse:
    """List public materials and the immutable models visualized by the UI."""

    return build_public_material_catalog()


@system_router.post("/materials/import", tags=["materials"])
async def import_material(body: dict[str, Any]) -> dict[str, Any]:
    """Validate a project-local steel without installing or replacing catalog data."""
    try:
        material = import_steel(SteelImportRequest.model_validate(body))
    except (ValueError, ValidationError) as exc:
        message = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        raise HTTPException(status_code=400, detail={"error_code": "INVALID_MATERIAL_CURVE", "message": message}) from exc
    return {"material": material.model_dump(), "warnings": [
        f"Data ends at {material.bh_curve[-1][0]:g} T; higher fields use linear extrapolation of the final segment.",
        "User-supplied magnetization curve. Core-loss and temperature data are not included.",
    ]}


_LOGGER = logging.getLogger("coilem.api")


@system_router.post("/crash-reports", tags=["system"])
async def record_page_error(name: str = Body(max_length=80), stack: str = Body(max_length=crash_report.MAX_PAGE_STACK_CHARS)) -> dict[str, Any]:
    """Keep a report of an error the page caught, for the user to send or not."""

    return {"report_id": crash_report.record_page(name, stack)}


def _report_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail={"error_code": "REPORT_NOT_FOUND", "message": "That report is no longer waiting."})


@system_router.get("/crash-reports/{report_id}", tags=["system"])
async def read_crash_report(report_id: str) -> dict[str, Any]:
    """Show a waiting report exactly as it would be sent."""

    report = crash_report.waiting(report_id)
    if report is None:
        raise _report_not_found()
    return {"report": report, "destination": crash_report.REPORT_URL}


@system_router.post("/crash-reports/{report_id}/send", tags=["system"])
async def send_crash_report(report_id: str) -> dict[str, Any]:
    """Send one waiting report to coilem.com. Only the user's click calls this."""

    sent = await asyncio.to_thread(crash_report.send, report_id)
    if sent is None:
        raise _report_not_found()
    if not sent:
        message = "The report could not be sent. Check the internet connection and try again."
        raise HTTPException(status_code=502, detail={"error_code": "REPORT_NOT_SENT", "message": message})
    return {"sent": True}


@system_router.delete("/crash-reports/{report_id}", tags=["system"])
async def discard_crash_report(report_id: str) -> dict[str, Any]:
    """Forget a report the user chose not to send."""

    crash_report.discard(report_id)
    return {"discarded": True}


async def report_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Answer an error no route handled, and keep a report the user may send.

    The server still logs the error in full. The answer says only that
    something unexpected happened: the error text can quote design values.
    """

    detail: dict[str, Any] = {"error_code": "UNEXPECTED_ERROR", "message": "coilEM hit a problem it did not expect."}
    report_id = crash_report.record(exc, "request")
    if report_id is not None:
        detail["report_id"] = report_id
    return JSONResponse({"detail": detail}, status_code=500, headers={"Cache-Control": "no-store"})


async def log_rejected_request(request: Request, exc: RequestValidationError):
    """Name the fields of a request the API refused, then answer as usual.

    The response already lists them, but a browser shows it to one person.
    The server log lets whoever is helping see which field was refused. Only
    field paths and messages are logged, never values: a request can carry a
    whole design.
    """

    errors = exc.errors()
    fields = "; ".join(f"{'.'.join(str(part) for part in error.get('loc', ()))}: {error.get('msg', '')}" for error in errors[:8])
    more = f"; and {len(errors) - 8} more" if len(errors) > 8 else ""
    _LOGGER.warning("Rejected %s %s: %s%s", request.method, request.url.path, fields, more)
    return await request_validation_exception_handler(request, exc)


def create_app(*, bound_port: int | None = None, ui_bundle: Path | None = None) -> FastAPI:
    """Build the local API.

    The defaults give the API-only development service. The ``coilem``
    launcher passes its bound port, which becomes the only trusted origin and
    ``Host`` port, and the built UI bundle.
    """

    # A misspelt COILEM_MESHER stops the start with its reason; every solve would fail on it later.
    mesher_from_environment()
    application = FastAPI(
        title="coilEM Local API",
        description="Local Magneto2D API with feature-gated Elmer testing support.",
        version=__version__,
        docs_url=None,
        redoc_url=None,
    )
    if bound_port is None:
        origins, canonical_origin = PUBLIC_UI_ORIGINS, None
    else:
        origins, canonical_origin = launcher_ui_origins(bound_port), bound_ui_origin(bound_port)
    application.state.public_ui_origins = origins
    application.state.public_host_port = bound_port
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_credentials=False,
        allow_methods=["DELETE", "GET", "POST"],
        allow_headers=["Content-Type"],
    )
    application.middleware("http")(guard_public_requests)
    application.add_exception_handler(RequestValidationError, log_rejected_request)
    application.add_exception_handler(Exception, report_unexpected_error)
    for router in (preview_router, halbach_router, runs_router, solve_router, performance_router, thermal_router, tutorials_router, system_router):
        application.include_router(router)
    if ui_bundle is not None:
        install_ui_routes(application, ui_bundle, canonical_origin=canonical_origin)
    return application


app = create_app()


def start() -> None:
    """Start the public API on a loopback interface only."""

    import uvicorn

    raw_port = os.environ.get("COILEM_LOCAL_API_PORT", "8000")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError("COILEM_LOCAL_API_PORT must be an integer.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("COILEM_LOCAL_API_PORT must be between 1 and 65535.")
    uvicorn.run(app, host="127.0.0.1", port=port)
