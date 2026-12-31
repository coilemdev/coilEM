"""Runtime qualification against the frozen public A-F platform record.

Application scope, output gates and caveats travel with previews, solves and
saved runs. A changed or unverifiable physics source cannot inherit a
benchmark qualification from the measured candidate.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Literal, TypedDict

from backend.mesh_generator import effective_mesh_generator
from backend.models import MotorConfig
from backend.models.performance import (
    COGGING_TORQUE_QUALIFIED_REASON,
    COGGING_TORQUE_STATUS_REASON,
    DQ_FLUX_LINKAGE_QUALIFIED_REASON,
    DQ_FLUX_LINKAGE_STATUS_REASON,
    MAGNET_TEMPERATURE_QUALIFIED_REASON,
    MAGNET_TEMPERATURE_STATUS_REASON,
    OutputStatus,
)
from backend.public_policy import EXPERIMENTAL_IPM_TOPOLOGIES, experimental_rotors_enabled
from backend.reference_models import reference_model
from backend.rotor_layout import is_outer_rotor
from backend.winding_utils import concentrated_uses_tooth_coils

QualificationStatus = Literal["qualified", "experimental", "unsupported"]

# The basis, reasons and caveats travel in public preview, solve and saved-run
# payloads, which must not name the reference solver or thermal analysis
# (tools/smoke_public_runtime.py); docs/VALIDATION.md names the report in full.
def _registered_qualification():
    from backend.resources import BENCHMARK_RECORDS_DIR, read_data_json

    try:
        record = read_data_json(f"{BENCHMARK_RECORDS_DIR}/windows-x86_64.json")
        if (isinstance(record, dict) and record.get("schema") == "coilem.benchmark_record/v1"
                and record.get("measured_commit") == "5e6fab283d165dc9e2ccec7e1a477c7080a993c4"
                and isinstance(record.get("source"), str)):
            return record
        return {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


_QUALIFICATION_RECORD = _registered_qualification()
QUALIFICATION_BASIS = "coilEM benchmark report, measured at " + (_QUALIFICATION_RECORD["measured_commit"][:8]
                                                              if _QUALIFICATION_RECORD else "unavailable")
QUALIFICATION_REPORT = _QUALIFICATION_RECORD.get("source", "unavailable") + "/benchmark_summary.json"
# Original v0.5.0 records predate the per-record Prius report field. Keep their
# immutable report discoverable by the release gate without importing this module.
LEGACY_PRIUS_QUALIFICATION_REPORT = "benchmarks/candidate-qualification-20261103/prius/app-results.json"
PRIUS_QUALIFICATION_REPORT = _QUALIFICATION_RECORD.get(
    "prius_report", LEGACY_PRIUS_QUALIFICATION_REPORT)
QUALIFICATION_REFERENCE = "https://github.com/coilemdev/coilem/blob/main/docs/VALIDATION.md#qualification-status"
# A fact about the build, not the design: the app and the reports show no label for
# it and link to BENCHMARKS_URL instead. Keep the first sentence equal to BUILD_NOT_PUBLICLY_QUALIFIED_PREFIXES
# in frontend/src/public/CoilEmWorkspace.tsx, which also recognizes the 0.5.9
# pre-release wording stored in earlier runs.
BUILD_NOT_PUBLICLY_QUALIFIED_REASON = (
    "The public benchmark record does not cover this build's physics. "
    "Its qualification has not been published."
)
# How the reason above, and the wording 0.5.9 pre-release runs saved, begin.
_ABOUT_THE_BUILD_PREFIXES = (
    "The public benchmark record does not cover this build's physics.",
    "This build's physics do not match the measured benchmark basis.",
)
# What the app and the reports link to instead of a label when only the build differs.
BENCHMARKS_URL = "https://github.com/coilemdev/coilem/blob/main/docs/benchmarks/README.md"
_QUALIFIED_STEEL = "M350-50A"
_QUALIFIED_IPM = "flat_buried"
_EXPERIMENTAL_IPM = "v_shape"
# The six V-shape benchmark fixtures use V angles of 45, 60 and 75 degrees.
_MEASURED_V_ANGLE_RANGE_DEG = (45.0, 75.0)


def record_mesher() -> str:
    """The mesher that made the registered record's meshes. A record that names none is from before 0.7.1: Gmsh."""

    return str(_QUALIFICATION_RECORD.get("mesher", "gmsh"))


def evidence_matches_runtime() -> bool:
    """A historical label cannot qualify changed or unverifiable installed physics."""
    from backend.benchmark_suite.record import check_physics
    from backend.resources import BENCHMARK_RECORDS_DIR, read_data_json

    try:
        record = read_data_json(f"{BENCHMARK_RECORDS_DIR}/windows-x86_64.json")
        return (record["measured_commit"] == _QUALIFICATION_RECORD.get("measured_commit")
                and check_physics(record)["status"] == "MATCH")
    except (OSError, ValueError, KeyError, TypeError):
        return False


def is_about_the_build(reason: object) -> bool:
    """True when a reason describes the build's benchmark record, not the design. No label is shown for it."""

    return isinstance(reason, str) and reason.startswith(_ABOUT_THE_BUILD_PREFIXES)


class Qualification(TypedDict):
    status: QualificationStatus
    reason: str
    caveats: list[str]
    basis: str
    reference: str


def _result(status: QualificationStatus, reason: str, caveats: list[str]) -> Qualification:
    return {
        "status": status,
        "reason": reason,
        "caveats": caveats,
        "basis": QUALIFICATION_BASIS,
        "reference": QUALIFICATION_REFERENCE,
    }


def _distributed_pitch(config: MotorConfig) -> str | None:
    """"full", "5/6" or None for any other coil span, in units of 3q slots."""

    span = config.winding.coil_span
    if span is None:
        return "full"
    full = Fraction(config.stator.slot_count, config.rotor.pole_count)
    ratio = Fraction(span) / full
    if ratio == 1:
        return "full"
    if ratio == Fraction(5, 6):
        return "5/6"
    return None


def _combination(config: MotorConfig) -> tuple[QualificationStatus, str]:
    reference = reference_model(config)
    if reference is not None:
        return ("experimental", reference.qualification_reason)
    winding = config.winding
    rotor = config.rotor
    six_step = config.solve_params is not None and config.solve_params.excitation_mode == "ideal_six_step_120"
    if is_outer_rotor(config):
        # Phase F of protocol 1.10.0: concentrated windings with one or two
        # layers under sinusoidal current. Nothing else was measured.
        if winding.type != "concentrated":
            return "experimental", "Outer-rotor SPM with distributed windings was not measured by the benchmark."
        if six_step:
            return "experimental", "Outer-rotor SPM under ideal six-step excitation was not measured by the benchmark."
        return "qualified", "Outer-rotor SPM, concentrated winding, sinusoidal current: all 10 benchmark cases pass."
    if rotor.flux_barrier_count or rotor.barrier_widths_mm:
        return "unsupported", "Multi-layer IPM rotors are not supported in this preview."
    if winding.type == "concentrated" and winding.layers != 1:
        if not concentrated_uses_tooth_coils(config.stator.slot_count, rotor.pole_count):
            return "unsupported", "Two layers apply only to fractional-slot concentrated windings (tooth coils)."

    if config.topology == "IPM":
        if six_step:
            return "unsupported", "Ideal six-step excitation is available for SPM only."
        if rotor.ipm_topology in EXPERIMENTAL_IPM_TOPOLOGIES and experimental_rotors_enabled():
            return (
                "experimental",
                "HoleM50 rotor (ORNL 2004 Prius): an experimental rotor path with no benchmark qualification; its reference comparison is pending.",
            )
        if rotor.ipm_topology not in (_QUALIFIED_IPM, _EXPERIMENTAL_IPM):
            return "unsupported", "Only flat-buried and V-shape IPM rotors are supported in this preview."
        if winding.type == "distributed":
            return "experimental", "IPM with distributed windings was not measured by the benchmark."
        if rotor.ipm_topology == _EXPERIMENTAL_IPM:
            return (
                "experimental",
                "V-shape IPM: all 6 benchmark fixtures pass, but the version comparison shows increased "
                "fundamental Back-EMF error; accuracy remains experimental.",
            )
        return "qualified", "Flat-buried IPM, single-layer concentrated winding, sinusoidal current: all 14 benchmark fixtures pass."

    if winding.type == "concentrated":
        if six_step:
            return "qualified", "SPM, single-layer concentrated winding, ideal six-step: all 3 benchmark fixtures pass (42 of 42 gates)."
        return "qualified", "SPM, single-layer concentrated winding, sinusoidal current: all 19 benchmark operating points pass."
    if six_step:
        return "experimental", "SPM with distributed windings under ideal six-step excitation was not measured by the benchmark."
    if winding.layers == 1:
        return "experimental", "Single-layer distributed windings were not measured by the benchmark."
    pitch = _distributed_pitch(config)
    if pitch is None:
        return "experimental", "Only full-pitch and 5/6 short-pitch distributed windings were measured by the benchmark."
    return "qualified", f"SPM, two-layer distributed winding ({pitch} pitch), sinusoidal current: all 4 benchmark fixtures pass."


def _caveats(config: MotorConfig) -> list[str]:
    caveats = []
    solve_params = config.solve_params
    if solve_params is not None and (
        solve_params.solve_quality == "quick" or solve_params.mesh_density == "coarse"
    ):
        caveats.append("The coarse Preview mesh was not qualified; the benchmark used the Standard plan's normal mesh.")
    rotor = config.rotor
    low, high = _MEASURED_V_ANGLE_RANGE_DEG
    if config.topology == "IPM" and rotor.ipm_topology == _EXPERIMENTAL_IPM and not low <= rotor.v_angle_deg <= high:
        caveats.append(
            f"The benchmark's V-shape fixtures use V angles of {low:g}° to {high:g}°; "
            f"a V angle of {rotor.v_angle_deg:g}° was not measured."
        )
    return caveats


def classify_qualification(config: MotorConfig) -> Qualification:
    """Return the status, a one-sentence reason and any caveats for ``config``."""

    from backend.geometry_shapes import experimental_warning

    status, reason = _combination(config)
    warnings = experimental_warning(config)
    if config.solve_params and config.solve_params.mesher == "triangle" and status != "unsupported":
        status, reason = "experimental", "The Triangle stator with a Gmsh rotor is experimental."
    if warnings and status != "unsupported":
        status, reason = "experimental", warnings[0] + "."
    # Two-layer tooth coils were measured on outer rotors (Phase F) only.
    if status == "qualified" and config.winding.type == "concentrated" and config.winding.layers != 1 and not is_outer_rotor(config):
        status, reason = "experimental", "Two-layer concentrated windings (a coil on every tooth) were not measured by the benchmark."
    steels = {config.materials.stator_steel, config.materials.rotor_steel}
    if status == "qualified" and steels != {_QUALIFIED_STEEL}:
        status, reason = "experimental", f"Custom steel: the benchmark qualified only the bundled {_QUALIFIED_STEEL} curve."
    mesher = effective_mesh_generator(config)
    # The mesh build is a Gmsh setting, which MagnetoMesh does not use.
    if (status == "qualified" and mesher == "gmsh"
            and config.solve_params is not None and config.solve_params.mesh_build == "fast"):
        status, reason = "experimental", "Fast mesh build: the benchmark measured meshes built with Precise node placement."
    if status == "qualified" and config.solve_params is not None and config.solve_params.symmetry != "full":
        status, reason = "experimental", "Sector solve: the benchmark measured full-circle solves."
    # A record covers the mesher it measured. With the other one the design is not experimental: it has no label.
    if status == "qualified" and (mesher != record_mesher() or not evidence_matches_runtime()):
        status, reason = "experimental", BUILD_NOT_PUBLICLY_QUALIFIED_REASON
    return _result(status, reason, _caveats(config) if status != "unsupported" else [])


# Protocol 1.6.0 adds reference gates for two outputs of a qualified design
# (docs/VALIDATION.md#050-performance-outputs). Each is qualified only inside
# what those gates measured; Ld and Lq stay experimental everywhere.
_DQ_CURRENT_ANGLE_RANGE_DEG = (0.0, 60.0)
_MAGNET_TEMPERATURE_RANGE_C = (20.0, 100.0)


def dq_flux_linkage_status(config: MotorConfig) -> tuple[OutputStatus, str]:
    """Loaded λd and λq: qualified for a qualified inner-rotor single-layer concentrated design at sinusoidal γ 0–60°."""

    solve_params = config.solve_params
    low, high = _DQ_CURRENT_ANGLE_RANGE_DEG
    if (
        classify_qualification(config)["status"] == "qualified"
        and not is_outer_rotor(config)
        and config.winding.type == "concentrated"
        and config.winding.layers == 1
        and (solve_params is None or solve_params.excitation_mode == "sinusoidal")
        and low <= (solve_params.current_angle_deg if solve_params is not None else 0.0) <= high
    ):
        return "qualified", DQ_FLUX_LINKAGE_QUALIFIED_REASON
    return "experimental", DQ_FLUX_LINKAGE_STATUS_REASON


def cogging_torque_status(config: MotorConfig) -> tuple[OutputStatus, str]:
    """Phase E's qualified inner-rotor scope requires very-fine mesh for distributed windings."""

    if (
        classify_qualification(config)["status"] == "qualified"
        and not is_outer_rotor(config)
        and (
            config.winding.type != "distributed"
            or (config.solve_params is not None and config.solve_params.mesh_density == "very_fine")
        )
    ):
        return "qualified", COGGING_TORQUE_QUALIFIED_REASON
    return "experimental", COGGING_TORQUE_STATUS_REASON


def magnet_temperature_status(config: MotorConfig) -> tuple[OutputStatus, str]:
    """Magnet derating: qualified for a qualified inner-rotor design from the catalogue's 20 °C to 100 °C."""

    temperature = config.solve_params.magnet_temperature_C if config.solve_params is not None else None
    low, high = _MAGNET_TEMPERATURE_RANGE_C
    if (
        classify_qualification(config)["status"] == "qualified"
        and not is_outer_rotor(config)
        and temperature is not None and low <= temperature <= high
    ):
        return "qualified", MAGNET_TEMPERATURE_QUALIFIED_REASON
    return "experimental", MAGNET_TEMPERATURE_STATUS_REASON
