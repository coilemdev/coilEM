"""A run's values at the motor's leads, for a wye and a delta winding (backend/winding_connection.py)."""

from __future__ import annotations

import math

import pytest

from backend import client as coilem
from backend.winding_connection import (
    TERMINAL_VALUE_UNITS,
    line_current_per_winding,
    line_voltage_per_winding,
    run_connection,
    terminal_resistance_ohm,
    terminal_values,
)

WINDING_CURRENT_PEAK_A = 20.0
WINDING_OHM = 0.03
SPEED_RPM = 3000.0
KE = 0.072635  # peak winding volts per mechanical rad/s
KT = 0.110101  # N·m per peak winding ampere


def _result(connection: str, **metadata) -> dict:
    """One field solve: its per-winding numbers are the same whichever way the windings are connected."""

    emf_rms = KE * (SPEED_RPM * 2 * math.pi / 60) / math.sqrt(2)
    return {
        "summary": {
            "avg_torque_Nm": KT * WINDING_CURRENT_PEAK_A, "Kt_Nm_per_A": KT, "Ke_Vs_per_rad_mech": KE,
            "back_emf_fundamental_V": emf_rms,
            "winding_resistance": {"phase_resistance_ohm": WINDING_OHM, "phase_resistance_20C_ohm": 0.8 * WINDING_OHM},
        },
        "solve_metadata": {
            "current_amplitude_A": WINDING_CURRENT_PEAK_A, "phase_connection": "delta" if connection == "delta" else None, **metadata,
        },
    }


def test_only_a_delta_is_written_down() -> None:
    assert run_connection(_result("delta")) == "delta"
    assert run_connection(_result("wye")) == "wye"
    assert run_connection({"solve_metadata": {"phase_connection": "wye"}}) == "wye"  # a six-step run
    assert run_connection({}) == "wye" and run_connection({"solve_metadata": None}) == "wye"  # a run from before 0.5.11


def test_the_factors_are_those_of_a_balanced_three_phase_circuit() -> None:
    assert (line_current_per_winding("wye"), line_voltage_per_winding("wye")) == (1.0, pytest.approx(math.sqrt(3)))
    assert (line_current_per_winding("delta"), line_voltage_per_winding("delta")) == (pytest.approx(math.sqrt(3)), 1.0)
    assert terminal_resistance_ohm(3.0, "wye") == pytest.approx(6.0)  # two windings in series
    assert terminal_resistance_ohm(3.0, "delta") == pytest.approx(1 / (1 / 3.0 + 1 / 6.0))  # one beside the other two


@pytest.mark.parametrize("connection", ["wye", "delta"])
def test_the_values_at_the_leads_carry_the_same_torque_power_and_heat(connection: str) -> None:
    """What the leads show must describe the same motor as the windings do."""

    result = _result(connection)
    leads = terminal_values(result)
    assert tuple(leads) == tuple(TERMINAL_VALUE_UNITS) and leads["connection"] == connection
    winding_rms_a = WINDING_CURRENT_PEAK_A / math.sqrt(2)
    winding_rms_v = result["summary"]["back_emf_fundamental_V"]

    # Torque: the datasheet constant times the rms line current.
    assert leads["Kt_Nm_per_A_rms_line"] * leads["line_current_rms_A"] == pytest.approx(result["summary"]["avg_torque_Nm"])
    assert leads["line_current_peak_A"] == pytest.approx(leads["line_current_rms_A"] * math.sqrt(2))
    # Power: √3 · V line-to-line · I line is three windings' V · I.
    assert math.sqrt(3) * leads["back_emf_line_to_line_rms_V"] * leads["line_current_rms_A"] == pytest.approx(3 * winding_rms_v * winding_rms_a)
    # Heat: the lead-to-lead resistance gives 1.5 · I line² · R for either connection.
    assert 1.5 * leads["line_current_rms_A"] ** 2 * leads["line_to_line_resistance_ohm"] == pytest.approx(3 * winding_rms_a**2 * WINDING_OHM)
    assert leads["line_to_line_resistance_20C_ohm"] == pytest.approx(0.8 * leads["line_to_line_resistance_ohm"])
    # Ke is the line-to-line rms back-EMF per 1000 rpm, and Kv its inverse on the line-to-line peak.
    assert leads["Ke_V_per_krpm"] * SPEED_RPM / 1000 == pytest.approx(leads["back_emf_line_to_line_rms_V"])
    assert leads["Kv_rpm_per_V"] * leads["Ke_V_per_krpm"] * math.sqrt(2) == pytest.approx(1000.0)
    # Motor constant Km: torque / sqrt(copper heat), identical from winding or terminal values.
    copper_heat_w = 3 * winding_rms_a**2 * WINDING_OHM
    assert leads["Km_Nm_per_sqrt_W"] == pytest.approx(result["summary"]["avg_torque_Nm"] / math.sqrt(copper_heat_w))
    assert leads["Km_Nm_per_sqrt_W"] == pytest.approx(
        leads["Kt_Nm_per_A_rms_line"] / math.sqrt(1.5 * leads["line_to_line_resistance_ohm"])
    )


def test_a_delta_differs_from_a_wye_only_at_the_leads() -> None:
    wye, delta = terminal_values(_result("wye")), terminal_values(_result("delta"))
    assert delta["line_current_rms_A"] == pytest.approx(math.sqrt(3) * wye["line_current_rms_A"])
    assert delta["Kt_Nm_per_A_rms_line"] == pytest.approx(wye["Kt_Nm_per_A_rms_line"] / math.sqrt(3))
    assert delta["back_emf_line_to_line_rms_V"] == pytest.approx(wye["back_emf_line_to_line_rms_V"] / math.sqrt(3))
    assert delta["Kv_rpm_per_V"] == pytest.approx(math.sqrt(3) * wye["Kv_rpm_per_V"])
    assert delta["Km_Nm_per_sqrt_W"] == pytest.approx(wye["Km_Nm_per_sqrt_W"])
    assert delta["line_to_line_resistance_ohm"] == pytest.approx(wye["line_to_line_resistance_ohm"] / 3)


def test_what_a_run_did_not_compute_is_missing_never_zero() -> None:
    empty = terminal_values({"summary": {}, "solve_metadata": {}})
    assert empty == {name: "wye" if name == "connection" else None for name in TERMINAL_VALUE_UNITS}
    no_load_only = terminal_values(_result("delta", torque_sweep_computed=False))
    assert no_load_only["Kt_Nm_per_A_rms_line"] is None and no_load_only["Km_Nm_per_sqrt_W"] is None and no_load_only["Ke_V_per_krpm"] is not None
    loaded_only = terminal_values(_result("delta", back_emf_computed=False))
    assert loaded_only["Kt_Nm_per_A_rms_line"] is not None and loaded_only["Km_Nm_per_sqrt_W"] is not None
    assert (loaded_only["Ke_V_per_krpm"], loaded_only["Kv_rpm_per_V"], loaded_only["back_emf_line_to_line_rms_V"]) == (None, None, None)
    not_numbers = _result("wye")
    not_numbers["summary"] |= {"Kt_Nm_per_A": float("nan"), "Ke_Vs_per_rad_mech": True, "winding_resistance": None}
    values = terminal_values(not_numbers)
    assert (
        values["Kt_Nm_per_A_rms_line"],
        values["Ke_V_per_krpm"],
        values["Km_Nm_per_sqrt_W"],
        values["line_to_line_resistance_ohm"],
    ) == (None, None, None, None)
    zero_resistance = _result("wye")
    zero_resistance["summary"]["winding_resistance"]["phase_resistance_ohm"] = 0.0
    assert terminal_values(zero_resistance)["Km_Nm_per_sqrt_W"] is None
    negative_kt = _result("wye")
    negative_kt["summary"]["Kt_Nm_per_A"] = -KT
    assert terminal_values(negative_kt)["Km_Nm_per_sqrt_W"] is None


def test_six_step_current_is_a_plateau_for_two_thirds_of_the_period() -> None:
    leads = terminal_values(_result("wye", excitation_mode="ideal_six_step_120", phase_connection="wye"))
    assert leads["connection"] == "wye" and leads["line_current_peak_A"] == WINDING_CURRENT_PEAK_A
    assert leads["line_current_rms_A"] == pytest.approx(WINDING_CURRENT_PEAK_A * math.sqrt(2 / 3))


def test_the_python_result_gives_the_same_values() -> None:
    result = coilem.Result(_result("delta"))
    assert result.connection == "delta" and isinstance(result.terminals, coilem.Terminals)
    assert result.terminals.to_dict() == terminal_values(result.data)
    assert result.terminals.Kt_Nm_per_A_rms_line == pytest.approx(result.Kt_Nm_per_A * math.sqrt(2) / math.sqrt(3))
    assert coilem.Result(_result("wye")).connection == "wye"
    assert result.without_fields().terminals == result.terminals
