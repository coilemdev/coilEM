"""Shared contracts for the performance outputs: d/q flux linkage, losses,
the flux-linkage map, the torque-speed envelope and the efficiency map.

These models fix field names, units and conventions before the features that
fill them are built, so each can be developed and reviewed on its own.

Conventions:
  * Currents are peak phase amplitudes in amperes (not RMS).
  * The d/q transform is amplitude-invariant (Park), the same convention as
    `backend.machine_constants`: T = 1.5 · P · (λd · iq − λq · id), where P is
    the pole-pair count.
  * The current angle γ follows `SolveParams.current_angle_deg`: electrical
    degrees from the q-axis, positive advancing toward flux weakening, so
    id = −I · sin γ and iq = I · cos γ.
  * Flux linkages are per-phase peak amplitudes in webers.
  * Speeds are mechanical shaft speeds in rpm; powers are in watts.
  * A peak phase-voltage limit is `modulation_index_max · dc_bus_V / 2`;
    2/√3 is the linear limit of space-vector modulation.
"""

from __future__ import annotations

import math
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_serializer, model_validator

from .magnet_eddy import MagnetEddyLoss
from .slot_field import SlotFieldHarmonics, WindingStrands

CURRENT_ANGLE_CONVENTION = "q_axis_gamma_flux_weakening_positive"
DQ_TRANSFORM = "amplitude_invariant_park"
SVPWM_LINEAR_MODULATION_LIMIT = 2.0 / math.sqrt(3.0)

# Absolute slack for checks that compare rounded or solver-reported values.
_SUM_TOLERANCE_W = 0.05
_DQ_CURRENT_TOLERANCE_A = 1e-6

CurrentAngleConvention = Literal["q_axis_gamma_flux_weakening_positive"]
DqTransform = Literal["amplitude_invariant_park"]
# Every performance output is either checked against a reference or says it is not.
OutputStatus = Literal["qualified", "experimental", "unavailable"]
# Why each output without a run-dependent status is qualified or experimental:
# the scope covered by its 0.5.0 reference checks (public issue 143) and the
# limitations that keep a general output experimental. Reports use ASCII.
DQ_FLUX_LINKAGE_STATUS_REASON = (
    "Outside the loaded d/q gates of benchmark protocol 1.6.0, which cover qualified inner-rotor SPM and flat-buried IPM designs "
    "with a single-layer concentrated winding under sinusoidal current, at current angles from 0 to 60 degrees."
)
DQ_FLUX_LINKAGE_QUALIFIED_REASON = (
    "Passes the loaded d/q gates of benchmark protocol 1.6.0: the d- and q-axis flux linkage within 3% of the reference "
    "at 12 operating points on two such designs, current angles 0 to 60 degrees, up to twice the benchmark's current."
)
DQ_INDUCTANCE_STATUS_REASON = (
    "The d/q gates bound each flux linkage within 3% of its magnitude, which can leave the apparent Ld and Lq, "
    "and the saliency and characteristic current from them, tens of percent uncertain."
)
FLUX_LINKAGE_MAP_STATUS_REASON = (
    "The d/q gates cover 12 operating points, not a map's full range of currents and angles, "
    "and do not bound the inductances."
)
PHASE_RESISTANCE_STATUS_REASON = (
    "Passes the phase-resistance gate of benchmark protocol 1.6.0: within 1% of independent hand calculations "
    "(half-circle end turns, IEC conductor data) for a concentrated and a distributed winding. "
    "Not compared with a measured winding."
)
PHASE_RESISTANCE_DERIVED_WIRE_STATUS_REASON = (
    "No wire is set, so the wire is sized to fill the slot to its limit: an estimate, not the resistance of a real winding. "
    "Set the wire for a resistance the phase-resistance gate covers."
)
# Winding records stored before they carried a status predate the gate.
PHASE_RESISTANCE_UNRECORDED_STATUS_REASON = (
    "Recorded without a status, before the phase-resistance gate; solve the design again to see whether the gate covers it."
)
MAGNET_TEMPERATURE_STATUS_REASON = (
    "Br and HcJ derated linearly with the grade's cited reversible coefficients; the temperature gates of "
    "benchmark protocol 1.6.0 cover qualified inner-rotor SPM and flat-buried IPM designs from 20 to 100 deg C only."
)
MAGNET_TEMPERATURE_QUALIFIED_REASON = (
    "Br and HcJ derated linearly with the grade's cited reversible coefficients; passes the temperature gates of "
    "benchmark protocol 1.6.0 (back EMF and torque at the derated Br, N42 at 60 and 100 deg C on two qualified designs). "
    "The coefficients are catalogue values, and irreversible demagnetisation is not modelled."
)
COGGING_TORQUE_STATUS_REASON = (
    "The cogging gates of benchmark protocol 1.10.0 (Phase E) cover qualified inner-rotor SPM and flat-buried IPM designs only, with very-fine mesh "
    "required for distributed windings. The sweep uses "
    "per-position meshes with slot-pitch reuse, without a sliding band, so mesh noise sets a floor under small cogging values."
)
COGGING_TORQUE_QUALIFIED_REASON = (
    "Passes the cogging gates of benchmark protocol 1.10.0 (Phase E: 12 cogging cases on SPM and flat-buried IPM rotors). "
    "The sweep uses per-position meshes with slot-pitch reuse, without a sliding band, so mesh noise sets a floor under "
    "small cogging values."
)
# How a drive picks the current for a torque below the limits: the smallest
# current (MTPA, then field weakening and MTPV) or the least total loss.
DriveControl = Literal["mtpa", "least_loss"]


def dq_currents(current_peak_A: float, gamma_deg: float) -> tuple[float, float]:
    """Return (id, iq) in peak amperes for a current magnitude and angle γ."""
    gamma = math.radians(gamma_deg)
    return -current_peak_A * math.sin(gamma), current_peak_A * math.cos(gamma)


def dq_torque_Nm(
    pole_pairs: int,
    lambda_d_Wb: float,
    lambda_q_Wb: float,
    i_d_A: float,
    i_q_A: float,
) -> float:
    """Electromagnetic torque from d/q flux linkages and currents."""
    return 1.5 * pole_pairs * (lambda_d_Wb * i_q_A - lambda_q_Wb * i_d_A)


def _check_dq_currents(current_peak_A: float, gamma_deg: float, i_d_A: float, i_q_A: float) -> None:
    expected_d, expected_q = dq_currents(current_peak_A, gamma_deg)
    tolerance = _DQ_CURRENT_TOLERANCE_A * max(1.0, current_peak_A)
    if abs(i_d_A - expected_d) > tolerance or abs(i_q_A - expected_q) > tolerance:
        raise ValueError(
            "i_d_A and i_q_A must follow id = -I·sin(γ), iq = I·cos(γ) for the stated current and angle"
        )


class DqFluxLinkage(BaseModel):
    """Loaded d/q flux linkage at one operating point, with the torque it implies."""

    current_angle_convention: CurrentAngleConvention = CURRENT_ANGLE_CONVENTION
    transform: DqTransform = DQ_TRANSFORM
    i_d_A: float
    i_q_A: float
    lambda_d_Wb: float
    lambda_q_Wb: float
    torque_dq_Nm: float = Field(description="1.5 · P · (λd · iq − λq · id) from the loaded flux linkages")
    torque_agreement_pct: Optional[float] = Field(
        default=None,
        description="Solver average torque as a percentage of torque_dq_Nm; about 100 for any machine",
    )
    current_angle_deg: Optional[float] = Field(
        default=None, description="Measured γ = atan2(−id, iq), from the currents the solve applied"
    )
    lambda_pm_Wb: Optional[float] = Field(default=None, ge=0, description="No-load (magnet) flux linkage amplitude")
    apparent_L_d_H: Optional[float] = Field(default=None, description="(λd − λpm) / id at this point; None when id ≈ 0")
    apparent_L_q_H: Optional[float] = Field(default=None, description="λq / iq at this point; None when iq ≈ 0")
    positions: int = Field(default=0, ge=0, description="Loaded rotor positions averaged")
    d_axis_source: Literal["no_load_flux_linkage", "applied_current_angle"] = Field(
        default="no_load_flux_linkage",
        description=(
            "How the d-axis was placed: from the no-load flux linkage (an independent check of the current angle), "
            "or from the applied currents and the commanded current angle when the run had no no-load sweep"
        ),
    )
    status: OutputStatus = Field(default="experimental", description="Status of the d- and q-axis flux linkage")
    status_reason: Optional[str] = DQ_FLUX_LINKAGE_STATUS_REASON
    inductance_status: OutputStatus = Field(
        default="experimental", description="Status of the apparent Ld and Lq and the quantities from them"
    )
    inductance_status_reason: Optional[str] = DQ_INDUCTANCE_STATUS_REASON


class CoggingHarmonic(BaseModel):
    """One harmonic of the cogging waveform, in cycles per mechanical revolution."""

    order: int = Field(ge=1, description="Cycles per mechanical revolution: a multiple of LCM(slots, poles)")
    multiple: int = Field(ge=1, description="order / fundamental_order")
    amplitude_Nm: float = Field(ge=0, description="Peak amplitude of this harmonic")


class CoggingTorque(BaseModel):
    """The zero-current cogging sweep over one cogging period (#185).

    The waveform itself is ``SolveResult.cogging_torque_waveform``; this record
    holds what Results, the PDF and the CSV show from it, so all three read the
    same numbers.
    """

    method: str = Field(description="Torque extraction method of the cogging waveform")
    positions_per_period: int = Field(ge=2, description="Solved positions per cogging period, not counting the repeated endpoint")
    period_elec_deg: float = Field(gt=0, description="One cogging period: 180·gcd(S, P)/S electrical degrees")
    period_mech_deg: float = Field(gt=0, description="One cogging period: 360/LCM(S, P) mechanical degrees")
    fundamental_order: int = Field(ge=1, description="Cogging cycles per mechanical revolution, LCM(S, P)")
    peak_to_peak_Nm: float = Field(ge=0)
    peak_Nm: float = Field(ge=0, description="Largest |cogging torque| over the period")
    first_harmonic_Nm: float = Field(ge=0, description="Peak amplitude at the fundamental cogging order")
    mean_Nm: float = Field(description="Mean over one period; zero for an exact solve, so its size is a noise measure")
    endpoint_mismatch_Nm: Optional[float] = Field(
        default=None, ge=0,
        description="|T(period) − T(0)| for independently meshed endpoints; unavailable when missing or sharing a mesh/solution",
    )
    harmonics: list[CoggingHarmonic] = Field(default_factory=list, description="Up to the sampling limit, fundamental first")
    loaded_mean_torque_Nm: Optional[float] = Field(default=None, description="Mean loaded torque of the same run, when it had current")
    loaded_comparison_reason: Optional[str] = None
    peak_to_peak_of_loaded_pct: Optional[float] = Field(
        default=None, ge=0, description="peak_to_peak_Nm as a percentage of |loaded_mean_torque_Nm|"
    )
    status: OutputStatus = "experimental"
    status_reason: Optional[str] = COGGING_TORQUE_STATUS_REASON


class WindingResistance(BaseModel):
    """Phase resistance, mean turn length and slot fill of the stator winding.

    Turns follow coilEM's convention: ``turns_per_coil`` is the conductor count
    of one slot, so a phase has slot_count · turns_per_coil / 6 series turns,
    divided among its parallel paths.
    """

    wire_source: Literal["specified", "derived"]
    conductor: Literal["copper", "aluminum"]
    strand_diameter_mm: float = Field(gt=0)
    strands_in_hand: int = Field(ge=1)
    turn_copper_area_mm2: float = Field(gt=0)
    conductors_per_slot: int = Field(ge=1)
    series_turns_per_phase: float = Field(gt=0, description="All turns of one phase, before division into paths")
    parallel_paths: int = Field(ge=1)
    slot_area_mm2: float = Field(gt=0, description="Gross slot polygon area of one slot")
    copper_fill: float = Field(ge=0, description="Bare copper area over the gross slot area")
    copper_fill_limit: float = Field(gt=0, lt=1)
    wire_fill: Optional[float] = Field(default=None, ge=0, description="Insulated wire area over the slot area, when the build is known")
    fits: bool
    stack_length_mm: float = Field(gt=0)
    end_turn_length_mm: float = Field(gt=0, description="Conductor length of one end turn, at one end of the stack")
    mean_turn_length_mm: float = Field(gt=0)
    active_fraction: float = Field(gt=0, le=1, description="Share of each turn inside the stack")
    phase_resistance_20C_ohm: float = Field(gt=0)
    temperature_coefficient_per_K: float = Field(gt=0, description="R(T) = R20 · (1 + coefficient · (T - 20))")
    winding_temperature_C: float = Field(ge=-50.0, le=250.0)
    phase_resistance_ohm: float = Field(gt=0, description="At winding_temperature_C")
    notes: list[str] = Field(default_factory=list)
    status: OutputStatus = "qualified"
    status_reason: Optional[str] = PHASE_RESISTANCE_STATUS_REASON


ROTOR_PART_CLOSURE_MAX_T = 2e-3
ROTOR_PART_CLOSURE_RMS_T = 1e-4


class RotorIronLoss(BaseModel):
    """Full-mechanical-turn rotor steel loss; missing values never mean zero."""

    status: OutputStatus
    status_reason: Optional[str] = None
    method: Literal["rotor_material_harmonic/v1"] = "rotor_material_harmonic/v1"
    reference_frame: Literal["rotor_material"] = "rotor_material"
    solved_region: Literal["full_motor", "sector"] = "full_motor"
    steel: str
    coefficient_source: Optional[str] = None
    coefficients: Optional[dict[str, float]] = None
    stacking_factor: Optional[float] = Field(default=None, gt=0, le=1)
    speed_rpm: Optional[float] = Field(default=None, gt=0)
    mechanical_frequency_Hz: Optional[float] = Field(default=None, gt=0)
    samples_per_mechanical_turn: Optional[int] = Field(default=None, ge=8)
    repeats_per_turn: int = Field(
        default=1, ge=1, description="Equal parts of the turn that look alike from the rotor; only one of them is solved")
    mechanical_span_deg: Literal[360] = 360
    rotor_iron_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_hysteresis_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_lamination_eddy_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_iron_mass_kg: Optional[float] = Field(default=None, gt=0)
    share_above_validated_frequency: Optional[float] = Field(default=None, ge=0, le=1)
    share_above_validated_flux_density: Optional[float] = Field(default=None, ge=0, le=1)
    validated_max_frequency_Hz: float = Field(default=1000, gt=0)
    validated_max_flux_density_T: float = Field(default=1.5, gt=0)
    endpoint_max_component_difference_T: Optional[float] = Field(default=None, ge=0)
    endpoint_rms_component_difference_T: Optional[float] = Field(default=None, ge=0)
    history_sha256: Optional[str] = None
    magnets: Optional[MagnetEddyLoss] = Field(default=None, description="Eddy-current loss of the magnets, from the same turn")

    @property
    def history_positions_including_closure(self) -> int | None:
        """Only a completed rotor_material_harmonic/v1 record proves the independent endpoint."""
        if self.status == "unavailable" or self.samples_per_mechanical_turn is None:
            return None
        return self.samples_per_mechanical_turn // self.repeats_per_turn + 1

    @model_validator(mode="after")
    def values_follow_status(self):
        metadata = (self.speed_rpm, self.mechanical_frequency_Hz, self.endpoint_max_component_difference_T,
                    self.endpoint_rms_component_difference_T, self.validated_max_frequency_Hz, self.validated_max_flux_density_T)
        if any(v is not None and not math.isfinite(v) for v in metadata):
            raise ValueError("rotor loss metadata must be finite")
        values = (self.rotor_iron_loss_W, self.rotor_hysteresis_loss_W,
                  self.rotor_lamination_eddy_loss_W, self.rotor_iron_mass_kg)
        if self.status == "unavailable":
            if not self.status_reason or any(v is not None for v in values):
                raise ValueError("unavailable rotor loss needs a reason and no loss/mass values")
            return self
        if self.solved_region != "full_motor":
            raise ValueError("rotor iron loss on sector solves is not supported")
        if any(v is None or not math.isfinite(v) for v in values):
            raise ValueError("available rotor loss needs finite components and mass")
        if abs(self.rotor_hysteresis_loss_W + self.rotor_lamination_eddy_loss_W - self.rotor_iron_loss_W) > _SUM_TOLERANCE_W:
            raise ValueError("rotor hysteresis + lamination eddy must equal rotor iron loss")
        if (not self.coefficient_source or not self.coefficients or self.stacking_factor is None
                or self.samples_per_mechanical_turn is None or self.speed_rpm is None or self.mechanical_frequency_Hz is None):
            raise ValueError("available rotor loss needs material provenance and a complete sampling plan")
        if self.samples_per_mechanical_turn % self.repeats_per_turn:
            raise ValueError("every part of the turn needs the same number of positions")
        # A full turn ends on the very mesh it started on. A part ends on other teeth, whose mesh differs a little.
        largest, rms = (1e-6, 1e-7) if self.repeats_per_turn == 1 else (ROTOR_PART_CLOSURE_MAX_T, ROTOR_PART_CLOSURE_RMS_T)
        if (self.endpoint_max_component_difference_T is None or self.endpoint_rms_component_difference_T is None
                or self.endpoint_max_component_difference_T > largest or self.endpoint_rms_component_difference_T > rms
                or self.history_sha256 is None or len(self.history_sha256) != 64
                or any(c not in "0123456789abcdef" for c in self.history_sha256)):
            raise ValueError("available rotor loss needs a converged independent endpoint and history identity")
        if abs(self.mechanical_frequency_Hz - self.speed_rpm/60) > 1e-9:
            raise ValueError("rotor history frequency must use mechanical speed")
        required = {"kh", "kc", "alpha", "density_kg_m3"}
        if (set(self.coefficients) != required or not all(math.isfinite(v) for v in self.coefficients.values())
                or self.coefficients["kh"] < 0 or self.coefficients["kc"] < 0
                or self.coefficients["alpha"] <= 0 or self.coefficients["density_kg_m3"] <= 0):
            raise ValueError("rotor loss coefficients need finite physical values and density")
        return self


class LossBreakdown(BaseModel):
    """Losses and efficiency at the solved operating point.

    The solved torque is the electromagnetic torque. Iron and mechanical loss
    act as a drag on the rotor, so the shaft delivers
    P_shaft = T_em · ω − P_iron − P_mech, and the electrical input is
    P_in = P_shaft + total loss = T_em · ω + P_copper + P_winding,AC.
    """

    speed_rpm: float = Field(ge=0)
    phase_current_rms_A: float = Field(ge=0)
    electromagnetic_torque_Nm: float
    shaft_torque_Nm: float
    electromagnetic_power_W: float
    phase_resistance_ohm: float = Field(ge=0)
    winding_temperature_C: float = Field(ge=-50.0, le=250.0)
    copper_loss_W: float = Field(ge=0)
    copper_active_loss_W: float = Field(ge=0, description="I²R in the stack length")
    copper_end_winding_loss_W: float = Field(ge=0, description="I²R in the end turns")
    winding_ac_loss_W: Optional[float] = Field(default=None, ge=0, description="Skin and proximity loss in the stack, on top of copper_loss_W")
    winding_skin_loss_W: Optional[float] = Field(default=None, ge=0)
    winding_proximity_loss_W: Optional[float] = Field(default=None, ge=0)
    winding_ac_loss_status: Optional[OutputStatus] = None
    winding_ac_loss_status_reason: Optional[str] = None
    iron_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_hysteresis_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_eddy_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_loss_status: OutputStatus
    iron_loss_status_reason: Optional[str] = None
    rotor_iron_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_hysteresis_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_lamination_eddy_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_iron_loss_status: Optional[OutputStatus] = None
    rotor_iron_loss_status_reason: Optional[str] = None
    magnet_loss_W: Optional[float] = Field(default=None, ge=0, description="Eddy-current loss in the magnets")
    magnet_loss_status: Optional[OutputStatus] = None
    magnet_loss_status_reason: Optional[str] = None
    loss_scope: Literal["stator_only", "rotor_only", "stator_and_rotor"] = "stator_only"
    mechanical_loss_W: float = Field(default=0.0, ge=0, description="Mechanical loss at this speed")
    mechanical_loss_status_reason: Optional[str] = None
    total_loss_W: float = Field(ge=0)
    shaft_power_W: float
    input_power_W: float
    efficiency_pct: Optional[float] = Field(default=None, ge=0, le=100)
    efficiency_status: OutputStatus = "unavailable"
    efficiency_status_reason: Optional[str] = None

    @model_validator(mode="after")
    def parts_must_add_up(self):
        if abs(self.copper_active_loss_W + self.copper_end_winding_loss_W - self.copper_loss_W) > _SUM_TOLERANCE_W:
            raise ValueError("copper_active_loss_W + copper_end_winding_loss_W must equal copper_loss_W")
        if self.winding_ac_loss_W is None:
            if self.winding_ac_loss_status not in (None, "unavailable"):
                raise ValueError("missing AC winding loss cannot be available")
        elif self.winding_ac_loss_status not in ("experimental", "qualified"):
            raise ValueError("included AC winding loss needs an available status")
        elif self.winding_skin_loss_W is None or self.winding_proximity_loss_W is None or abs(
                self.winding_skin_loss_W + self.winding_proximity_loss_W - self.winding_ac_loss_W) > _SUM_TOLERANCE_W:
            raise ValueError("winding_skin_loss_W + winding_proximity_loss_W must equal winding_ac_loss_W")
        if self.iron_loss_W is None:
            if self.iron_loss_status != "unavailable":
                raise ValueError("iron_loss_status must be 'unavailable' when iron_loss_W is missing")
        elif self.iron_hysteresis_loss_W is not None and self.iron_eddy_loss_W is not None:
            if abs(self.iron_hysteresis_loss_W + self.iron_eddy_loss_W - self.iron_loss_W) > _SUM_TOLERANCE_W:
                raise ValueError("iron_hysteresis_loss_W + iron_eddy_loss_W must equal iron_loss_W")
        if self.rotor_iron_loss_W is None:
            if self.rotor_iron_loss_status not in (None, "unavailable") or self.loss_scope != "stator_only":
                raise ValueError("missing rotor loss cannot be included or available")
        else:
            expected_scope = "stator_and_rotor" if self.iron_loss_W is not None else "rotor_only"
            if self.rotor_iron_loss_status not in ("experimental", "qualified") or self.loss_scope != expected_scope:
                raise ValueError("included rotor loss needs an available status and matching loss scope")
            if self.rotor_hysteresis_loss_W is None or self.rotor_lamination_eddy_loss_W is None:
                raise ValueError("rotor loss components must be reported separately")
            if abs(self.rotor_hysteresis_loss_W + self.rotor_lamination_eddy_loss_W - self.rotor_iron_loss_W) > _SUM_TOLERANCE_W:
                raise ValueError("rotor loss components must sum to rotor iron loss")
        if (self.magnet_loss_W is None) != (self.magnet_loss_status in (None, "unavailable")):
            raise ValueError("magnet loss needs an available status, and an available status needs the loss")
        expected_total = (self.copper_loss_W + (self.iron_loss_W or 0.0) + (self.rotor_iron_loss_W or 0.0) + self.mechanical_loss_W
                          + (self.winding_ac_loss_W or 0.0) + (self.magnet_loss_W or 0.0))
        if abs(self.total_loss_W - expected_total) > _SUM_TOLERANCE_W:
            raise ValueError("total_loss_W must equal copper + AC winding + stator iron + rotor iron + magnet + mechanical loss")
        if abs(self.input_power_W - self.shaft_power_W - self.total_loss_W) > _SUM_TOLERANCE_W:
            raise ValueError("input_power_W must equal shaft_power_W + total_loss_W")
        if self.efficiency_pct is None and self.efficiency_status != "unavailable":
            raise ValueError("efficiency_status must be 'unavailable' when efficiency_pct is missing")
        return self


class IronLoss(BaseModel):
    """Stator iron loss over one electrical period at the solved operating point."""

    status: OutputStatus
    status_reason: Optional[str] = None
    model: Literal["grade_limit_harmonic_steinmetz"] = "grade_limit_harmonic_steinmetz"
    steel: str
    electrical_frequency_Hz: Optional[float] = Field(default=None, gt=0)
    iron_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_hysteresis_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_eddy_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_teeth_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_yoke_loss_W: Optional[float] = Field(default=None, ge=0)
    stator_iron_mass_kg: Optional[float] = Field(default=None, ge=0)
    share_above_validated_frequency: Optional[float] = Field(default=None, ge=0, le=1)
    share_above_validated_flux_density: Optional[float] = Field(default=None, ge=0, le=1)
    validated_max_frequency_Hz: float = Field(gt=0)
    validated_max_flux_density_T: float = Field(gt=0)

    @model_validator(mode="after")
    def values_follow_status(self):
        values = (self.iron_loss_W, self.iron_hysteresis_loss_W, self.iron_eddy_loss_W, self.stator_iron_mass_kg)
        if self.status == "unavailable":
            if not self.status_reason:
                raise ValueError("unavailable iron loss needs a status_reason")
            if any(value is not None for value in values):
                raise ValueError("unavailable iron loss must not carry values")
            return self
        if any(value is None for value in values) or self.electrical_frequency_Hz is None:
            raise ValueError("an iron-loss estimate needs its loss, mass and frequency values")
        if abs(self.iron_hysteresis_loss_W + self.iron_eddy_loss_W - self.iron_loss_W) > _SUM_TOLERANCE_W:
            raise ValueError("iron_hysteresis_loss_W + iron_eddy_loss_W must equal iron_loss_W")
        return self


class IronLossDensity(BaseModel):
    """Iron loss per kilogram of each element of the result's field_line_plot mesh."""

    mesh: Literal["field_line_plot"] = "field_line_plot"
    element_w_per_kg: list[Optional[float]] = Field(description="None outside the stator iron")
    max_w_per_kg: float = Field(ge=0)
    element_hysteresis_w_per_kg: Optional[list[Optional[float]]] = Field(default=None, description="Hysteresis part of element_w_per_kg")
    element_eddy_w_per_kg: Optional[list[Optional[float]]] = Field(default=None, description="Eddy-current part of element_w_per_kg")

    @model_validator(mode="after")
    def values_must_be_non_negative(self):
        for name in ("element_w_per_kg", "element_hysteresis_w_per_kg", "element_eddy_w_per_kg"):
            values = getattr(self, name)
            if values is None:
                continue
            if any(value is not None and value < 0 for value in values):
                raise ValueError(f"{name} values must be non-negative")
            if len(values) != len(self.element_w_per_kg):
                raise ValueError(f"{name} must have one value per element")
        return self


class InterpolatedRotorLoss(BaseModel):
    """Rotor iron and magnet loss estimated between solved points: at another current, or at another magnet temperature.

    A RotorIronLoss belongs to one solved field history. This is an estimate from several of them, so it is kept apart.
    """

    method: Literal["between_currents/v1", "between_magnet_temperatures/v1"]
    status: Literal["experimental"] = "experimental"
    low_C: Optional[float] = Field(default=None, description="Magnet temperatures of the two maps, when it is between them")
    high_C: Optional[float] = None
    br_weight: Optional[float] = Field(default=None, ge=0, le=1, description="0 at the cold map, 1 at the hot one")
    speed_rpm: float = Field(gt=0)
    rotor_hysteresis_loss_W: float = Field(ge=0)
    rotor_lamination_eddy_loss_W: float = Field(ge=0)
    magnet_loss_status: Optional[OutputStatus] = Field(default=None, description="None when the solved maps have no magnet loss record")
    magnet_loss_W: Optional[float] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def magnet_loss_follows_its_status(self):
        if (self.magnet_loss_W is None) != (self.magnet_loss_status in (None, "unavailable")):
            raise ValueError("a magnet loss needs a status, and an unavailable one has no value")
        return self

    @model_validator(mode="after")
    def temperatures_belong_to_the_temperature_method(self):
        given = [value is not None for value in (self.low_C, self.high_C, self.br_weight)]
        if not (all(given) if self.method == "between_magnet_temperatures/v1" else not any(given)):
            raise ValueError("a loss between magnet temperatures needs both of them and its weight, and no other has them")
        return self


class RotorLossSampling(BaseModel):
    """Where a map solved rotor iron and magnet loss, and how well the estimate between those points did.

    The estimate is made without the check points and compared with them. When it misses one by more than the
    limit, ``accepted`` is false and the map solved both losses at every point.
    """

    method: Literal["between_currents/v1"] = "between_currents/v1"
    solved_points: list[tuple[float, float]] = Field(min_length=1, description="Peak current in A and current angle in degrees")
    check_points: list[tuple[float, float]] = Field(description="Those of solved_points that only checked the estimate")
    check_limit_pct: float = Field(gt=0)
    rotor_iron_difference_pct: Optional[float] = Field(default=None, ge=0, description="Largest at a check point")
    magnet_difference_pct: Optional[float] = Field(default=None, ge=0)
    accepted: bool
    estimated_points: int = Field(ge=0, description="Grid points whose losses are estimates")


class FluxLinkageMapPoint(BaseModel):
    """One solved (|I|, γ) point of a flux-linkage map."""

    current_peak_A: float = Field(ge=0)
    gamma_deg: float = Field(ge=-180.0, le=180.0)
    i_d_A: float
    i_q_A: float
    status: Literal["ok", "failed", "pending"]
    avg_torque_Nm: Optional[float] = None
    torque_ripple_pct: Optional[float] = Field(default=None, ge=0)
    lambda_d_Wb: Optional[float] = None
    lambda_q_Wb: Optional[float] = None
    iron_loss_W: Optional[float] = Field(default=None, ge=0, description="At the map's reference speed")
    iron_hysteresis_loss_W: Optional[float] = Field(default=None, ge=0)
    iron_eddy_loss_W: Optional[float] = Field(default=None, ge=0)
    rotor_iron_loss: Optional[RotorIronLoss] = None
    rotor_loss_interpolated: Optional[InterpolatedRotorLoss] = Field(
        default=None, description="In place of rotor_iron_loss at a current or a magnet temperature whose rotor was not solved")
    slot_field: Optional[SlotFieldHarmonics] = Field(
        default=None, description="For the AC winding loss at any speed and winding temperature; null on maps saved before 0.8.0")
    nonlinear_iterations_max: Optional[int] = Field(default=None, ge=0)
    nonlinear_residual_max: Optional[float] = Field(default=None, ge=0)
    error: Optional[str] = None

    @model_validator(mode="after")
    def currents_and_results_must_be_consistent(self):
        _check_dq_currents(self.current_peak_A, self.gamma_deg, self.i_d_A, self.i_q_A)
        if self.status == "ok" and (self.avg_torque_Nm is None or self.lambda_d_Wb is None or self.lambda_q_Wb is None):
            raise ValueError("an 'ok' map point needs avg_torque_Nm, lambda_d_Wb and lambda_q_Wb")
        if self.status == "failed" and not self.error:
            raise ValueError("a 'failed' map point needs an error message")
        return self

    @property
    def rotor_loss_known(self) -> bool:
        """Whether the rotor iron loss was solved at this point or estimated from others."""

        return self.rotor_loss_interpolated is not None or (
            self.rotor_iron_loss is not None and self.rotor_iron_loss.status != "unavailable")


class FluxLinkageMap(BaseModel):
    """Loaded flux linkage, torque and iron loss over a grid of current magnitudes and angles."""

    kind: Literal["flux_linkage_map"] = "flux_linkage_map"
    schema_version: Literal[1] = 1
    current_angle_convention: CurrentAngleConvention = CURRENT_ANGLE_CONVENTION
    transform: DqTransform = DQ_TRANSFORM
    scope_key: str = Field(
        min_length=16,
        description="Hash of everything that would invalidate the points: geometry, materials, mesh and solve settings",
    )
    pole_pairs: int = Field(ge=1)
    current_peak_A: list[float] = Field(min_length=1)
    gamma_deg: list[float] = Field(min_length=1)
    reference_speed_rpm: float = Field(gt=0, description="Speed at which the points' iron loss was computed")
    magnet_temperature_C: Optional[float] = Field(default=None, ge=-50.0, le=300.0)
    rotor_positions: int = Field(ge=2)
    mesh_density: str
    torque_method: Optional[str] = None
    rotor_iron_loss_requested: bool = False
    rotor_loss_sampling: Optional[RotorLossSampling] = Field(
        default=None, description="None when neither loss was requested, or a point that the estimate needs has none")
    winding_strands: Optional[WindingStrands] = Field(default=None, description="null on maps saved before 0.8.0, and without a winding resistance")
    points: list[FluxLinkageMapPoint]

    @model_validator(mode="after")
    def points_must_lie_on_the_grid(self):
        for name, axis in (("current_peak_A", self.current_peak_A), ("gamma_deg", self.gamma_deg)):
            if any(later <= earlier for earlier, later in zip(axis, axis[1:])):
                raise ValueError(f"{name} must be strictly increasing")
        currents, gammas = set(self.current_peak_A), set(self.gamma_deg)
        seen: set[tuple[float, float]] = set()
        for point in self.points:
            key = (point.current_peak_A, point.gamma_deg)
            if point.current_peak_A not in currents or point.gamma_deg not in gammas:
                raise ValueError(f"map point {key} is not on the grid")
            if key in seen:
                raise ValueError(f"map point {key} appears more than once")
            seen.add(key)
        return self


class DriveLimits(BaseModel):
    """Inverter and current limits that bound the torque-speed envelope."""

    dc_bus_V: float = Field(ge=1.0, le=2000.0)
    modulation_index_max: float = Field(
        default=SVPWM_LINEAR_MODULATION_LIMIT,
        gt=0,
        le=SVPWM_LINEAR_MODULATION_LIMIT,
        description="Peak phase-voltage limit = modulation_index_max · dc_bus_V / 2",
    )
    peak_current_A: float = Field(
        gt=0, le=5000.0, description="Peak drive (line) current for the peak curve; for wye also the phase current"
    )
    continuous_current_A: Optional[float] = Field(
        default=None, gt=0, le=5000.0,
        description="Peak drive (line) current for the continuous curve; for wye also the phase current",
    )
    max_speed_rpm: float = Field(gt=0, le=100000.0)
    phase_connection: Literal["wye", "delta"] = Field(
        default="wye",
        description=(
            "The design's winding connection, set from the design (never a separate input). "
            "The drive limits its line currents and line-to-line voltage; for a delta winding "
            "each winding carries 1/√3 of the line current and sees the full line-to-line voltage."
        ),
    )

    @model_validator(mode="after")
    def continuous_must_not_exceed_peak(self):
        if self.continuous_current_A is not None and self.continuous_current_A > self.peak_current_A:
            raise ValueError("continuous_current_A must not exceed peak_current_A")
        return self

    @model_serializer(mode="wrap")
    def omit_wye_connection(self, handler):
        # Wye is the historical connection: existing limits, records and cache keys stay byte-identical.
        data = handler(self)
        if data.get("phase_connection") == "wye":
            del data["phase_connection"]
        return data

    @property
    def _line_per_winding_current(self) -> float:
        return math.sqrt(3.0) if self.phase_connection == "delta" else 1.0

    @property
    def peak_winding_current_A(self) -> float:
        """Peak current in each winding at the drive's peak line current."""
        return self.peak_current_A / self._line_per_winding_current

    @property
    def continuous_winding_current_A(self) -> float | None:
        """Peak current in each winding at the drive's continuous line current, when set."""
        if self.continuous_current_A is None:
            return None
        return self.continuous_current_A / self._line_per_winding_current

    @property
    def winding_voltage_limit_peak_V(self) -> float:
        """Peak voltage each winding may reach: the phase voltage for wye, line-to-line for delta."""
        line_to_neutral = self.modulation_index_max * self.dc_bus_V / 2
        return line_to_neutral * (math.sqrt(3.0) if self.phase_connection == "delta" else 1.0)

    def for_connection(self, connection: str) -> "DriveLimits":
        """These limits applied to a design wound with ``connection``."""
        return self if connection == self.phase_connection else self.model_copy(update={"phase_connection": connection})


class TorqueSpeedCurve(BaseModel):
    """One limit curve of the envelope, sampled at increasing speed."""

    limit: Literal["peak", "continuous"]
    speed_rpm: list[float] = Field(min_length=2)
    torque_Nm: list[float]
    power_W: list[float]
    i_d_A: list[float]
    i_q_A: list[float]
    phase_voltage_peak_V: list[float]
    region: list[Literal["mtpa", "field_weakening", "mtpv"]]
    base_speed_rpm: float = Field(ge=0)
    max_speed_rpm: float = Field(ge=0)
    peak_power_W: float = Field(ge=0)

    @model_validator(mode="after")
    def samples_must_align(self):
        length = len(self.speed_rpm)
        for name in ("torque_Nm", "power_W", "i_d_A", "i_q_A", "phase_voltage_peak_V", "region"):
            if len(getattr(self, name)) != length:
                raise ValueError(f"{name} must have one value per speed_rpm sample")
        if any(later <= earlier for earlier, later in zip(self.speed_rpm, self.speed_rpm[1:])):
            raise ValueError("speed_rpm must be strictly increasing")
        return self


class TorqueSpeedEnvelope(BaseModel):
    """Peak and continuous torque-speed curves derived from a flux-linkage map."""

    kind: Literal["torque_speed_envelope"] = "torque_speed_envelope"
    schema_version: Literal[1] = 1
    map_scope_key: str = Field(min_length=16, description="scope_key of the flux-linkage map it was derived from")
    limits: DriveLimits
    phase_resistance_ohm: float = Field(ge=0)
    winding_temperature_C: float = Field(ge=-50.0, le=250.0)
    curves: list[TorqueSpeedCurve] = Field(min_length=1)
    status: OutputStatus
    status_reason: Optional[str] = None


class EfficiencyMap(BaseModel):
    """Efficiency and losses over the torque-speed plane.

    Each matrix has one row per torque_Nm value and one column per speed_rpm
    value; None marks points outside the envelope.
    """

    kind: Literal["efficiency_map"] = "efficiency_map"
    schema_version: Literal[1] = 1
    map_scope_key: str = Field(min_length=16)
    speed_rpm: list[float] = Field(min_length=2)
    torque_Nm: list[float] = Field(min_length=2)
    efficiency_pct: list[list[Optional[float]]]
    copper_loss_W: list[list[Optional[float]]]
    iron_loss_W: list[list[Optional[float]]] = Field(description="Stator iron, plus rotor iron when loss_scope says so")
    stator_iron_loss_W: Optional[list[list[Optional[float]]]] = Field(
        default=None, description="Stator iron on its own; null on maps saved before 0.8.0 and when the map has no iron loss"
    )
    copper_active_fraction: Optional[float] = Field(
        default=None, ge=0, le=1, description="Share of copper_loss_W inside the stack length; the rest is in the end turns"
    )
    loss_scope: Literal["stator_only", "stator_and_rotor"] = "stator_only"
    rotor_iron_loss_W: Optional[list[list[Optional[float]]]] = None
    rotor_iron_loss_status: Optional[OutputStatus] = None
    magnet_loss_W: Optional[list[list[Optional[float]]]] = Field(
        default=None, description="Eddy-current loss of the magnets, not part of iron_loss_W; null when the map has no record of it")
    magnet_loss_status: Optional[OutputStatus] = None
    winding_ac_loss_W: Optional[list[list[Optional[float]]]] = Field(
        default=None, description="AC loss of the winding inside the stack, not part of copper_loss_W; null where the method does not hold")
    winding_ac_loss_status: Optional[OutputStatus] = Field(default=None, description="null when the map has no record of the slot field")
    winding_ac_loss_status_reason: Optional[str] = None
    phase_current_rms_A: Optional[list[list[Optional[float]]]] = Field(
        default=None, description="The least-loss phase current at each point, rms"
    )
    current_angle_deg: Optional[list[list[Optional[float]]]] = Field(
        default=None, description="Its current angle γ: 0° all q-axis, positive toward field weakening"
    )
    mechanical_loss_W: float = Field(default=0.0, ge=0, description="As entered; mechanical_loss_by_speed_W has the one used")
    mechanical_reference_speed_rpm: Optional[float] = Field(default=None, gt=0, le=1e5)
    mechanical_air_drag_share: Optional[float] = Field(default=None, ge=0, le=1)
    mechanical_loss_by_speed_W: Optional[list[float]] = Field(
        default=None, description="One value per speed_rpm; null on maps saved before 0.8.0, which used mechanical_loss_W at every speed"
    )
    winding_temperature_C: float = Field(ge=-50.0, le=250.0)
    control: DriveControl = "mtpa"
    status: OutputStatus = "experimental"
    status_reason: Optional[str] = None

    @model_validator(mode="after")
    def matrices_must_match_axes(self):
        for name, axis in (("speed_rpm", self.speed_rpm), ("torque_Nm", self.torque_Nm)):
            if any(later <= earlier for earlier, later in zip(axis, axis[1:])):
                raise ValueError(f"{name} must be strictly increasing")
        rows, columns = len(self.torque_Nm), len(self.speed_rpm)
        for name in (
            "efficiency_pct", "copper_loss_W", "iron_loss_W", "stator_iron_loss_W", "rotor_iron_loss_W",
            "magnet_loss_W", "winding_ac_loss_W", "phase_current_rms_A", "current_angle_deg",
        ):
            matrix = getattr(self, name)
            if matrix is None:
                continue
            if len(matrix) != rows or any(len(row) != columns for row in matrix):
                raise ValueError(f"{name} must have {rows} rows of {columns} values")
        mechanical = self.mechanical_loss_by_speed_W
        if mechanical is not None and (len(mechanical) != columns or any(not math.isfinite(v) or v < 0 for v in mechanical)):
            raise ValueError(f"mechanical_loss_by_speed_W must have {columns} finite values that are not negative")
        for row in self.efficiency_pct:
            for value in row:
                if value is not None and not 0.0 <= value <= 100.0:
                    raise ValueError("efficiency_pct values must lie between 0 and 100")
        return self

    def mechanical_loss_at(self, column: int) -> float:
        """The mechanical loss used at one speed_rpm column."""

        return self.mechanical_loss_W if self.mechanical_loss_by_speed_W is None else self.mechanical_loss_by_speed_W[column]
