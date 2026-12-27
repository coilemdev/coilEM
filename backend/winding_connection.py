"""Wye or delta: what the motor's three leads show, from per-winding values.

coilEM enters, solves and stores currents, voltages and resistance per
winding (``summary.Kt_Nm_per_A``, ``summary.back_emf_fundamental_V``,
``winding_resistance.phase_resistance_ohm``). The connection only changes what
a drive or a meter sees at the leads, so every terminal value is a winding
value times one of the factors below.

The app's Results page does the same arithmetic in
frontend/src/public/windingConnection.ts and
frontend/src/public/machineConstants.ts. This is the backend's copy, for the
run report and for the command line and Python results, which have no page to
do it for them.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

_RAD_PER_S_PER_KRPM = 1000.0 * 2.0 * math.pi / 60.0

# The terminal values of a run, in order, each with the unit a report prints.
TERMINAL_VALUE_UNITS: dict[str, str] = {
    "connection": "",
    "line_current_peak_A": "A peak",
    "line_current_rms_A": "A rms",
    "back_emf_line_to_line_rms_V": "V rms line-to-line",
    "Kt_Nm_per_A_rms_line": "N m/A rms line",
    "Ke_V_per_krpm": "V/krpm line-to-line rms",
    "Kv_rpm_per_V": "rpm/V line-to-line peak",
    "Km_Nm_per_sqrt_W": "N m/sqrt(W)",
    "line_to_line_resistance_ohm": "ohm",
    "line_to_line_resistance_20C_ohm": "ohm",
}


def run_connection(result: Mapping[str, Any]) -> str:
    """A run's connection, as its solve metadata records it: only a delta is written down."""

    metadata = result.get("solve_metadata")
    return "delta" if isinstance(metadata, Mapping) and metadata.get("phase_connection") == "delta" else "wye"


def line_current_per_winding(connection: str) -> float:
    """Line (terminal) current per ampere of winding current."""

    return math.sqrt(3.0) if connection == "delta" else 1.0


def line_voltage_per_winding(connection: str) -> float:
    """Line-to-line voltage per volt of winding (phase) voltage, for balanced sinusoidal quantities."""

    return 1.0 if connection == "delta" else math.sqrt(3.0)


def terminal_resistance_ohm(winding_ohm: float, connection: str) -> float:
    """Resistance measured between two leads, from one winding's resistance."""

    # Wye: two windings in series. Delta: one winding in parallel with the other two in series.
    return (2.0 / 3.0) * winding_ohm if connection == "delta" else 2.0 * winding_ohm


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def terminal_values(result: Mapping[str, Any]) -> dict[str, Any]:
    """A run's values at the motor's leads (keys :data:`TERMINAL_VALUE_UNITS`), as a datasheet quotes them.

    ``Kt_Nm_per_A_rms_line`` is torque per rms line ampere and ``Ke_V_per_krpm``
    the line-to-line rms back-EMF per 1000 rpm; ``Kv_rpm_per_V`` is its inverse
    on the line-to-line peak, and ``Km_Nm_per_sqrt_W`` is torque per square root
    of three-phase copper loss at the run's winding temperature (unchanged by
    wye or delta connection). The line-to-line back-EMF is the fundamental's:
    √3 times the winding's for wye, the winding's own for delta. A value the
    run did not compute is None.
    """

    connection = run_connection(result)
    summary = result.get("summary")
    summary = summary if isinstance(summary, Mapping) else {}
    metadata = result.get("solve_metadata")
    metadata = metadata if isinstance(metadata, Mapping) else {}
    resistance = summary.get("winding_resistance")
    resistance = resistance if isinstance(resistance, Mapping) else {}
    current_factor = line_current_per_winding(connection)
    voltage_factor = line_voltage_per_winding(connection)

    def scaled(value: Any, factor: float) -> float | None:
        number = _finite(value)
        return None if number is None else number * factor

    # The metadata holds the winding current the field solve applied, in peak amperes:
    # a sine's peak, or the plateau of ideal six-step, which conducts for two thirds of the period.
    six_step = metadata.get("excitation_mode") == "ideal_six_step_120"
    rms_per_peak = math.sqrt(2.0 / 3.0) if six_step else 1.0 / math.sqrt(2.0)
    line_current_peak = scaled(metadata.get("current_amplitude_A"), current_factor)
    # A run that skipped the loaded or the no-load sweep has no constant from it, whatever the summary holds.
    loaded = metadata.get("torque_sweep_computed") is not False
    no_load = metadata.get("back_emf_computed") is not False
    # Stored per peak winding ampere, and as peak winding volts per mechanical rad/s.
    kt = scaled(summary.get("Kt_Nm_per_A"), math.sqrt(2.0) / current_factor) if loaded else None
    ke = scaled(summary.get("Ke_Vs_per_rad_mech"), _RAD_PER_S_PER_KRPM * voltage_factor / math.sqrt(2.0)) if no_load else None

    def lead_to_lead(key: str) -> float | None:
        winding_ohm = _finite(resistance.get(key))
        return None if winding_ohm is None else terminal_resistance_ohm(winding_ohm, connection)

    line_to_line_ohm = lead_to_lead("phase_resistance_ohm")
    km = (
        kt / math.sqrt(1.5 * line_to_line_ohm)
        if kt is not None and kt > 0 and line_to_line_ohm is not None and line_to_line_ohm > 0
        else None
    )

    values = {
        "connection": connection,
        "line_current_peak_A": line_current_peak,
        "line_current_rms_A": None if line_current_peak is None else line_current_peak * rms_per_peak,
        "back_emf_line_to_line_rms_V": scaled(summary.get("back_emf_fundamental_V"), voltage_factor) if no_load else None,
        "Kt_Nm_per_A_rms_line": kt,
        "Ke_V_per_krpm": ke,
        "Kv_rpm_per_V": (1000.0 / math.sqrt(2.0)) / ke if ke is not None and ke > 0 else None,
        "Km_Nm_per_sqrt_W": km,
        "line_to_line_resistance_ohm": line_to_line_ohm,
        "line_to_line_resistance_20C_ohm": lead_to_lead("phase_resistance_20C_ohm"),
    }
    return {name: values[name] for name in TERMINAL_VALUE_UNITS}
