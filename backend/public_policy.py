"""Fail-closed configuration policy for the public coilEM runtime."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Any, Literal, cast

from pydantic import ValidationError

from backend.magneto2d_adapter import get_magneto2d_winding_support_error
from backend.models import MotorConfig
from backend.rotor_layout import is_outer_rotor

SUPPORTED_PUBLIC_IPM_TOPOLOGIES = frozenset({"flat_buried", "v_shape"})
# Experimental rotor families: not public support and no qualification claim.
# Accepted only when a caller passes allow_experimental_rotors=True (the research
# tool, and the benchmark harness for registered experimental cases) or when the
# local app was started with COILEM_EXPERIMENTAL_ROTORS=1.
EXPERIMENTAL_IPM_TOPOLOGIES = frozenset({"pyleecan_holem50"})
EXPERIMENTAL_ROTORS_FEATURE_ENV = "COILEM_EXPERIMENTAL_ROTORS"
SUPPORTED_PUBLIC_STEELS = frozenset({"M350-50A"})
PUBLIC_SOLVER_IDS = frozenset({"magneto2d", "elmer"})
PublicSolverId = Literal["magneto2d", "elmer"]
PUBLIC_ELMER_FEATURE_ENV = "COILEM_ENABLE_ELMER"
_TRUE_ENV_VALUES = frozenset({"1", "true", "yes", "on"})
_MAX_VALIDATION_MESSAGE_CHARS = 300


class PublicConfigError(ValueError):
    """Raised when a request is outside the public launch boundary."""

    def __init__(self, message: str, *, field: str | None = None):
        super().__init__(message)
        self.field = field


def public_elmer_enabled() -> bool:
    """Return whether the optional Elmer surface was explicitly enabled."""

    return os.environ.get(PUBLIC_ELMER_FEATURE_ENV, "").strip().lower() in _TRUE_ENV_VALUES


def experimental_rotors_enabled() -> bool:
    """Return whether this launch opted in to experimental rotor families."""

    return os.environ.get(EXPERIMENTAL_ROTORS_FEATURE_ENV, "").strip().lower() in _TRUE_ENV_VALUES


def _reject_disabled_elmer(requested_solver: str) -> None:
    if requested_solver == "elmer" and not public_elmer_enabled():
        raise PublicConfigError(
            "Elmer is disabled for this build. Set COILEM_ENABLE_ELMER=1 before starting the local API to enable it.",
            field="solver",
        )


def _validation_error(exc: ValidationError) -> PublicConfigError:
    """Report the first problem pydantic found and where it is.

    Validator messages give the reason, such as a tooth shoe that closes
    the slot mouth; pydantic's own messages state the violated limit, so the
    location leads the message. Neither repeats the submitted value, and the
    message is bounded. Material errors are reported first.
    """

    errors = exc.errors(include_url=False, include_input=False, include_context=False)
    material_errors = [error for error in errors if error["loc"] and error["loc"][0] == "materials"]
    error = (material_errors or errors)[0]
    field = ".".join(map(str, error["loc"])) or None
    message = error["msg"].removeprefix("Value error, ").removeprefix("Assertion failed, ")
    if field:
        message = f"{field}: {message}"
    if len(message) > _MAX_VALIDATION_MESSAGE_CHARS:
        message = message[: _MAX_VALIDATION_MESSAGE_CHARS - 1].rstrip() + "\u2026"
    return PublicConfigError(message, field=field)


def parse_public_motor_config(
    body: dict[str, Any], *, allow_experimental_rotors: bool = False, allow_unfinished_winding: bool = False,
) -> MotorConfig:
    """Validate a public request without entering excluded feature modules.

    ``allow_experimental_rotors`` also accepts EXPERIMENTAL_IPM_TOPOLOGIES. HTTP
    routes never pass it; every other check still applies.
    ``allow_unfinished_winding`` is for a geometry-only construction preview.
    Mesh, solve and ordinary preview requests always validate the winding.
    """

    if not isinstance(body, dict):
        raise PublicConfigError("Motor configuration must be a JSON object.")

    requested_solver = str(body.get("solver") or "").strip().lower()
    _reject_disabled_elmer(requested_solver)
    if requested_solver and requested_solver not in {"auto", *PUBLIC_SOLVER_IDS}:
        raise PublicConfigError(
            "The public launch supports Magneto2D and a separately installed qualified Elmer runtime.",
            field="solver",
        )

    solve_params = body.get("solve_params")
    if isinstance(solve_params, dict):
        magnet_temperature = solve_params.get("magnet_temperature_C")
        if magnet_temperature is not None and not body.get("geometry_reference"):
            from backend.magnet_temperature import magnet_temperature_unavailable_reason

            materials = body.get("materials") if isinstance(body.get("materials"), dict) else {}
            try:
                reason = magnet_temperature_unavailable_reason(str(materials.get("magnet_grade") or "N42"), float(magnet_temperature))
            except (TypeError, ValueError):
                reason = "Magnet temperature must be a number in °C."
            if reason is not None:
                raise PublicConfigError(reason, field="solve_params.magnet_temperature_C")
        mesh_source = str(solve_params.get("mesh_source") or "native").strip().lower()
        if mesh_source != "native":
            raise PublicConfigError(
                "The public launch meshes each design itself and accepts no imported mesh.",
                field="solve_params.mesh_source",
            )
        mesher = str(solve_params.get("mesher") or "magnetomesh").strip().lower()
        if mesher not in {"gmsh", "triangle", "magnetomesh"} or (mesher == "triangle" and requested_solver == "elmer"):
            raise PublicConfigError(
                "Choose MagnetoMesh, or use experimental Triangle with Magneto2D.",
                field="solve_params.mesher",
            )
        field_composition_source = str(
            solve_params.get("field_composition_source") or "resultant"
        ).strip().lower()
        if field_composition_source != "resultant":
            raise PublicConfigError(
                "Source-separated fields are requested through the dedicated local composition route.",
                field="solve_params.field_composition_source",
            )

    debug = body.get("debug")
    if isinstance(debug, dict) and any(bool(value) for value in debug.values()):
        raise PublicConfigError(
            "Internal solver diagnostics are unavailable in the public launch.",
            field="debug",
        )

    if body.get("thermal") is not None or body.get("thermal_config") is not None:
        raise PublicConfigError(
            "Thermal analysis is unavailable in this preview.",
            field="thermal",
        )

    try:
        config = MotorConfig.model_validate(body)
    except ValidationError as exc:
        raise _validation_error(exc) from exc

    support_error = public_config_support_error(
        config,
        solver_id="elmer" if requested_solver == "elmer" else "magneto2d",
        allow_experimental_rotors=allow_experimental_rotors,
        allow_unfinished_winding=allow_unfinished_winding,
    )
    if support_error is not None:
        raise support_error
    return config


def _check_run_setup_metadata(body: dict[str, Any]) -> None:
    """Saved-setup labels are display metadata: plain, finite and bounded JSON objects."""

    from backend.solve_workspace import RUN_SETUPS_MAX_BYTES

    for name, limit in (("run_setup", 4 * 1024), ("run_setups", RUN_SETUPS_MAX_BYTES)):
        value = body.get(name)
        if value is None:
            continue
        if not isinstance(value, dict):
            raise PublicConfigError("Run-setup metadata must be an object.", field=name)
        try:
            # Encoding is checked too: a lone surrogate is valid JSON but not UTF-8 text.
            size = len(json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        except (TypeError, ValueError):
            raise PublicConfigError("Run-setup metadata must contain only finite JSON values and valid text.", field=name) from None
        if size > limit:
            raise PublicConfigError("Run-setup metadata is too large.", field=name)


def parse_public_solve_request(
    body: dict[str, Any],
    *,
    allow_experimental_rotors: bool = False,
) -> tuple[MotorConfig, str | None, PublicSolverId]:
    """Parse the direct or frontend-wrapped local solve request shape.

    ``allow_experimental_rotors`` is passed only by the benchmark harness, for
    suite cases registered as experimental rotors; HTTP routes never pass it.
    """

    if not isinstance(body, dict):
        raise PublicConfigError("Solve request must be a JSON object.")

    config_body = body
    solve_mesh_key = None
    requested_solver = str(body.get("solver") or "magneto2d").strip().lower()
    if "config" in body:
        unexpected = set(body) - {
            "config",
            "project_name",
            "run_setup",
            "run_setups",
            "solve_mesh_key",
            "solver",
        }
        if unexpected:
            raise PublicConfigError(
                "Solve request contains unsupported wrapper fields.",
            )
        _check_run_setup_metadata(body)
        raw_config = body.get("config")
        if not isinstance(raw_config, dict):
            raise PublicConfigError(
                "Wrapped solve request must contain a motor configuration.",
                field="config",
            )
        config_body = dict(raw_config)
        if body.get("solver") is not None:
            config_body["solver"] = body["solver"]
            requested_solver = str(body["solver"]).strip().lower()

        raw_mesh_key = body.get("solve_mesh_key")
        if raw_mesh_key is not None:
            if not isinstance(raw_mesh_key, str) or not raw_mesh_key.strip():
                raise PublicConfigError(
                    "solve_mesh_key must be a non-empty local cache key.",
                    field="solve_mesh_key",
                )
            solve_mesh_key = raw_mesh_key.strip()

    if requested_solver in {"", "auto"}:
        requested_solver = "magneto2d"
    _reject_disabled_elmer(requested_solver)
    if requested_solver not in PUBLIC_SOLVER_IDS:
        raise PublicConfigError(
            "The requested electromagnetic solver is unavailable in the public application.",
            field="solver",
        )
    config = parse_public_motor_config(config_body, allow_experimental_rotors=allow_experimental_rotors)
    options = config.solve_options
    if options is not None and not any((
        options.torque_sweep, options.back_emf, options.thd_analysis, options.cogging_torque, options.losses_efficiency,
        options.torque_speed_envelope,
    )):
        raise PublicConfigError("Select at least one analysis.", field="solve_options")
    return (
        config,
        solve_mesh_key,
        cast(PublicSolverId, requested_solver),
    )


def public_config_support_error(
    config: MotorConfig,
    *,
    require_solve_params: bool = False,
    solver_id: PublicSolverId = "magneto2d",
    allow_experimental_rotors: bool = False,
    allow_unfinished_winding: bool = False,
) -> PublicConfigError | None:
    """Return an actionable public-boundary error, or ``None``."""

    if int(config.rotor.pole_count) % 2:
        return PublicConfigError(
            "The public launch requires an even rotor pole count.",
            field="rotor.pole_count",
        )

    if config.rotor.flux_barrier_count or config.rotor.barrier_widths_mm:
        return PublicConfigError(
            "Explicit flux-barrier fields are not supported by the public launch.",
            field="rotor.flux_barrier_count",
        )

    for component, grade in (
        ("stator", config.materials.stator_steel),
        ("rotor", config.materials.rotor_steel),
    ):
        if grade in config.materials.custom_steels:
            if solver_id != "magneto2d":
                return PublicConfigError("Custom steel currently requires Magneto2D.", field=f"materials.{component}_steel")
        elif grade not in SUPPORTED_PUBLIC_STEELS:
            return PublicConfigError(
                "Choose the bundled M350-50A model or import a custom B-H curve for this steel.",
                field=f"materials.{component}_steel",
            )

    if config.topology == "IPM":
        ipm_topology = str(config.rotor.ipm_topology or "flat_buried")
        experimental = allow_experimental_rotors or experimental_rotors_enabled() or config.geometry_reference is not None
        accepted = SUPPORTED_PUBLIC_IPM_TOPOLOGIES | (EXPERIMENTAL_IPM_TOPOLOGIES if experimental else frozenset())
        if ipm_topology not in accepted:
            return PublicConfigError(
                "The public launch supports flat-buried and V-shape IPM only.",
                field="rotor.ipm_topology",
            )

    if require_solve_params and config.solve_params is None:
        return PublicConfigError(
            "solve_params is required for native mesh and solve requests.",
            field="solve_params",
        )

    if require_solve_params and config.solve_params and config.solve_params.mesher == "triangle":
        from backend.triangle_stator import require_triangle

        try:
            require_triangle()
        except ValueError as exc:
            return PublicConfigError(str(exc), field="solve_params.mesher")

    if is_outer_rotor(config) and solver_id == "elmer":
        # Elmer builds its own air-gap layering around an inner rotor.
        return PublicConfigError("Outer-rotor designs use the built-in Magneto2D solver.", field="solver")

    if solver_id == "elmer" and config.solve_options is not None and config.solve_options.cogging_torque:
        return PublicConfigError(
            "Cogging torque is solved by Magneto2D only.",
            field="solve_options.cogging_torque",
        )

    if config.solve_options is not None and config.solve_options.torque_speed_envelope:
        if solver_id == "elmer":
            return PublicConfigError("Torque–speed maps use Magneto2D.", field="solve_options.torque_speed_envelope")
        if config.torque_speed_analysis is None:
            return PublicConfigError("Set the torque–speed map limits and grid.", field="torque_speed_analysis")
        if config.solve_params is not None and config.solve_params.rated_speed_rpm <= 0:
            return PublicConfigError("Torque–speed maps need a reference speed above 0 rpm.", field="solve_params.rated_speed_rpm")

    winding_error = None if allow_unfinished_winding else get_magneto2d_winding_support_error(config)
    if winding_error is not None:
        solver_label = "Elmer" if solver_id == "elmer" else "Magneto2D"
        if "FEMM" in winding_error:
            winding_error = (
                f"This winding is outside the launch-supported {solver_label} winding boundary. "
                "Use a supported single-layer concentrated or balanced distributed winding."
            )
        elif solver_id == "elmer":
            winding_error = winding_error.replace("Magneto2D", "Elmer")
        return PublicConfigError(winding_error, field="winding")

    return None


GMSH_DESIGN_NOTE = (
    "This design was made for the Gmsh mesher. coilEM meshes it with MagnetoMesh instead, "
    "so its values can differ slightly from an earlier Gmsh run."
)
NO_MESHER_NOTE = (
    "This request names no mesher. coilEM meshes it with MagnetoMesh. Before version 0.8.0 it used Gmsh, "
    "so its values can differ slightly from an earlier run."
)


def meshed_by_magnetomesh(config: MotorConfig) -> MotorConfig:
    """The design as the app and the Python client solve it: one that names Gmsh is meshed by MagnetoMesh.

    Every place that takes a user's design calls this. Benchmark runs do not:
    a registered request is solved with the mesher it names.
    """

    solve_params = config.solve_params
    if solve_params is None or solve_params.mesher != "gmsh":
        return config
    return config.model_copy(update={"solve_params": solve_params.model_copy(update={"mesher": "magnetomesh"})})


def mesher_note(body: Mapping[str, Any]) -> str | None:
    """What a run says about its mesher when its request named Gmsh, or none; ``None`` otherwise."""

    wrapped = body.get("config")
    config = wrapped if isinstance(wrapped, Mapping) else body
    solve_params = config.get("solve_params")
    if not isinstance(solve_params, Mapping):
        return None
    mesher = str(solve_params.get("mesher") or "").strip().lower()
    return {"": NO_MESHER_NOTE, "gmsh": GMSH_DESIGN_NOTE}.get(mesher)


def normalize_public_mesh_preview_config(config: MotorConfig) -> MotorConfig:
    """Apply the native IPM remesh policy used by geometry-only previews."""

    solve_params = config.solve_params
    if config.topology != "IPM" or solve_params is None:
        return config
    if solve_params.rotor_rotation_model == "remesh_per_step":
        return config
    return config.model_copy(
        update={
            "solve_params": solve_params.model_copy(
                update={"rotor_rotation_model": "remesh_per_step"},
            )
        }
    )
