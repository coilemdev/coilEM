"""Stator iron loss from per-position field frames, with cited grade coefficients.

Model (per kilogram, peak flux density B_h of each electrical harmonic h):

  p = sum_h ( kh · f_h · B_h^alpha  +  kc · f_h^2 · B_h^2 )

The coefficients come from public facts only, no fitted loss table:
  * kc is the classical eddy-current term of a lamination,
    pi^2 · d^2 / (6 · rho_el · rho_m).
  * kh and alpha follow from the two EN 10106 maxima at 50 Hz (P1.0 and P1.5),
    once the eddy term is subtracted. The model therefore reproduces the
    grade's guaranteed loss limits exactly at 50 Hz and reads high against
    typical sheet.

Two steels have coefficients: coilEM's bundled M350-50A, and M400-50A for the
pinned Pyleecan Prius, whose imported B-H curve is that grade. Excess loss is
not modelled separately. Against the M400-50A loss table in Pyleecan's material
library, the M400-50A model is within a mean of ±8 % from 50 Hz to 1 kHz
(worst point about 22 %), and about +24 % at 2.5 kHz. Results report the share
of loss that comes from harmonics above 1 kHz or flux densities above 1.5 T,
the range the two grade limits do not cover.

Field frames are per-angle meshes. Where two positions share a stator triangle,
its field maps element by element. Positions derived by slot-pitch congruence are
rotated copies whose stator mesh may not coincide, and a coarse mesh of one sector
can change its stator triangles from one position to the next. The reference
element centroids are then located in each distinct mesh once.

An element is constant over its triangle, so reading it through differing triangles
adds jumps that the eddy term, with its squared frequency, turns into false loss.
It can be large on a high-pole motor. ``_without_mesh_jumps`` takes them out.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, replace
from typing import Any, Sequence, Union

import numpy as np

from backend.models import IronLoss, MotorConfig
from backend.steel_flux_metrics import _field_frame_from_artifact_ref, _steel_region_bucket

IRON_LOSS_STEEL = "M350-50A"
# The pinned Pyleecan Prius imports Pyleecan's M400-50A B-H curve as this
# custom steel (backend/reference_models/pyleecan_prius_2004_config.json).
PRIUS_PYLEECAN_STEEL = "custom:1b06dcfa45eec99d88856ad3b26df6a890cea2b5c4e247abfd55367660db42ec"


def iron_loss_status_reason(grade: str) -> str:
    return (
        f"Estimated from the {grade} grade limits and the lamination eddy-current term; "
        "not checked against a measured motor."
    )


IRON_LOSS_STATUS_REASON = iron_loss_status_reason(IRON_LOSS_STEEL)
_MIN_CYCLE_POSITIONS = 8
_ANGLE_TOLERANCE_DEG = 1e-6
# The grade limits fix the model at 50 Hz between 1.0 T and 1.5 T; the
# frequency range is where the method was checked against measured sheet.
VALIDATED_MAX_FREQUENCY_HZ = 1000.0
VALIDATED_MAX_FLUX_DENSITY_T = 1.5
_LOCATE_TOLERANCE = 1e-9


@dataclass(frozen=True)
class SteinmetzCoefficients:
    """Specific-loss coefficients in W/kg for f in Hz and peak B in tesla."""

    kh: float
    alpha: float
    kc: float
    density_kg_m3: float

    def specific_loss_w_per_kg(self, frequency_hz: float, flux_density_t: float) -> float:
        return (
            self.kh * frequency_hz * flux_density_t**self.alpha
            + self.kc * frequency_hz**2 * flux_density_t**2
        )


def grade_limit_coefficients(
    *,
    p10_w_per_kg: float,
    p15_w_per_kg: float,
    thickness_m: float,
    resistivity_ohm_m: float,
    density_kg_m3: float,
) -> SteinmetzCoefficients:
    """Coefficients that meet a grade's 50 Hz loss limits at 1.0 T and 1.5 T."""

    kc = math.pi**2 * thickness_m**2 / (6.0 * resistivity_ohm_m * density_kg_m3)
    hysteresis_10 = p10_w_per_kg - kc * 50.0**2
    hysteresis_15 = p15_w_per_kg - kc * 50.0**2 * 1.5**2
    if hysteresis_10 <= 0 or hysteresis_15 <= hysteresis_10:
        raise ValueError("grade limits leave no positive, increasing hysteresis loss")
    kh = hysteresis_10 / 50.0
    alpha = math.log(hysteresis_15 / hysteresis_10) / math.log(1.5)
    return SteinmetzCoefficients(kh=kh, alpha=alpha, kc=kc, density_kg_m3=density_kg_m3)


# M350-50A: EN 10106 maxima P1.0 = 1.50 W/kg and P1.5 = 3.50 W/kg at 50 Hz, 0.50 mm
# nominal thickness and the 7650 kg/m3 conventional density coilEM already uses for
# this grade. Resistivity 42.2e-8 Ohm m is the typical value in SIJ Acroni's
# SIWATT M350-50A technical data sheet (SIWATT M350-50A-1/1-2023-EN).
M350_50A_LOSS = grade_limit_coefficients(
    p10_w_per_kg=1.50,
    p15_w_per_kg=3.50,
    thickness_m=0.50e-3,
    resistivity_ohm_m=42.2e-8,
    density_kg_m3=7650.0,
)


# M400-50A: DIN EN 10106 values P1.0 = 1.70 W/kg and P1.5 = 4.00 W/kg at 50 Hz and
# the 7.70 kg/dm3 density for this grade (Waelzholz's DIN EN 10106 grade table;
# the 1.0 T value is not obligatory under the standard), 0.50 mm nominal
# thickness. Resistivity 33.4e-8 Ohm m is the typical value in SIJ Acroni's
# SIWATT M400-50A HP technical data sheet (SIWATT M400-50A HP-1/7-2024-EN).
M400_50A_LOSS = grade_limit_coefficients(
    p10_w_per_kg=1.70,
    p15_w_per_kg=4.00,
    thickness_m=0.50e-3,
    resistivity_ohm_m=33.4e-8,
    density_kg_m3=7700.0,
)


@dataclass(frozen=True)
class LossGrade:
    """The grade whose cited coefficients a configured steel uses."""

    grade: str
    coefficients: SteinmetzCoefficients


LOSS_GRADES = {
    IRON_LOSS_STEEL: LossGrade(IRON_LOSS_STEEL, M350_50A_LOSS),
    PRIUS_PYLEECAN_STEEL: LossGrade("M400-50A", M400_50A_LOSS),
}


@dataclass(frozen=True)
class TableLossGrade(LossGrade):
    """A custom steel's coefficients, fitted to its own loss table (public issue 309)."""

    validated_max_frequency_hz: float = VALIDATED_MAX_FREQUENCY_HZ
    validated_max_flux_density_t: float = VALIDATED_MAX_FLUX_DENSITY_T
    fit_mean_error: float = 0.0
    fit_max_error: float = 0.0
    fit_warning: str | None = None


def loss_grade(config: MotorConfig) -> LossGrade | None:
    """The loss coefficients for the configured stator steel, or None when it has none."""

    steel = _stator_steel(config)
    if steel in LOSS_GRADES:
        return LOSS_GRADES[steel]
    custom = config.materials.custom_steels.get(steel) if config.materials else None
    table = custom.core_loss if custom is not None else None
    if table is None:
        return None
    return TableLossGrade(
        grade=custom.name,
        coefficients=SteinmetzCoefficients(kh=table.kh, alpha=table.alpha, kc=table.kc, density_kg_m3=table.density_kg_m3),
        validated_max_frequency_hz=table.max_frequency_hz,
        validated_max_flux_density_t=table.max_flux_density_t,
        fit_mean_error=table.fit_mean_error,
        fit_max_error=table.fit_max_error,
        fit_warning=table.fit_warning,
    )


def _status_reason(grade: LossGrade) -> str:
    if not isinstance(grade, TableLossGrade):
        return iron_loss_status_reason(grade.grade)
    reason = (
        f"Fitted to the loss table imported with {grade.grade} (mean error {grade.fit_mean_error:.1%}, "
        f"largest {grade.fit_max_error:.1%}); not checked against a measured motor."
    )
    return f"{reason} {grade.fit_warning}" if grade.fit_warning else reason


def _validated_range(grade: LossGrade | None) -> tuple[float, float]:
    if isinstance(grade, TableLossGrade):
        return grade.validated_max_frequency_hz, grade.validated_max_flux_density_t
    return VALIDATED_MAX_FREQUENCY_HZ, VALIDATED_MAX_FLUX_DENSITY_T


@dataclass(frozen=True)
class FieldFrame:
    """One rotor position's mesh and element flux density."""

    nodes_mm: np.ndarray  # (nodes, 2)
    triangles: np.ndarray  # (elements, 3)
    regions: Sequence[str]
    bx_t: np.ndarray  # (elements,)
    by_t: np.ndarray  # (elements,)

    @classmethod
    def from_payload(cls, payload: dict) -> FieldFrame:
        return cls(
            nodes_mm=np.asarray(payload["nodes_mm"], dtype=float),
            triangles=np.asarray(payload["triangles"], dtype=int),
            regions=list(payload["regions"]),
            bx_t=np.asarray(payload["element_bx_t"], dtype=float),
            by_t=np.asarray(payload["element_by_t"], dtype=float),
        )

    def stator_sample(self, pole_pitches: int | None = None) -> StatorFieldSample:
        index = _stator_elements(self.regions)
        corners = self.nodes_mm[self.triangles[index]]
        return StatorFieldSample(
            corners_mm=corners,
            bx_t=self.bx_t[index],
            by_t=self.by_t[index],
            # + 0.0 turns -0.0 into 0.0: a node on an axis must not make two equal meshes look different.
            signature=hashlib.sha1((np.round(corners, 3) + 0.0).tobytes()).hexdigest(),
            pole_pitches=pole_pitches,
            element_index=index,
            in_teeth=np.asarray([_steel_region_bucket(self.regions[i]) == "teeth" for i in index], dtype=bool),
        )


@dataclass(frozen=True)
class StatorFieldSample:
    """The stator iron part of one position's frame: what iron loss needs, and no more."""

    corners_mm: np.ndarray  # (stator elements, 3, 2)
    bx_t: np.ndarray
    by_t: np.ndarray
    signature: str  # equal for positions that share a stator triangulation
    pole_pitches: int | None = None
    element_index: np.ndarray | None = None  # positions of these elements in the frame's triangle list
    in_teeth: np.ndarray | None = None  # True for tooth elements, False for yoke


def stator_field_sample(payload: Any) -> StatorFieldSample | None:
    """Stator sample from a field-frame payload, loading its artifact when needed."""

    frame = payload if isinstance(payload, dict) else None
    if frame is None or not isinstance(frame.get("triangles"), list):
        frame = _field_frame_from_artifact_ref(payload)
    if frame is None:
        return None
    try:
        field_frame = FieldFrame.from_payload(frame)
    except (KeyError, TypeError, ValueError):
        return None
    count = len(field_frame.triangles)
    if count == 0 or len(field_frame.regions) != count or len(field_frame.bx_t) != count or len(field_frame.by_t) != count:
        return None
    pole_pitches = frame.get("n_pole_pitches")
    return field_frame.stator_sample(pole_pitches if isinstance(pole_pitches, int) and pole_pitches > 0 else None)


FrameLike = Union[FieldFrame, StatorFieldSample]


@dataclass(frozen=True)
class StatorFluxHistory:
    """Flux density of each reference stator element at each rotor position."""

    bx_t: np.ndarray  # (positions, elements)
    by_t: np.ndarray  # (positions, elements)
    area_m2: np.ndarray  # (elements,)
    distinct_meshes: int
    in_teeth: np.ndarray | None = None  # (elements,)


@dataclass(frozen=True)
class IronLossEstimate:
    hysteresis_w: float
    eddy_w: float
    stator_iron_mass_kg: float
    share_above_validated_frequency: float
    share_above_validated_flux_density: float
    element_w_per_kg: np.ndarray | None = None  # (elements,) of the reference frame
    element_hysteresis_w_per_kg: np.ndarray | None = None
    element_eddy_w_per_kg: np.ndarray | None = None
    teeth_w: float | None = None
    yoke_w: float | None = None

    @property
    def total_w(self) -> float:
        return self.hysteresis_w + self.eddy_w


def stator_flux_history(frames: Sequence[FrameLike]) -> StatorFluxHistory:
    """Collect stator element fields over positions on the first frame's elements."""

    samples = [frame.stator_sample() if isinstance(frame, FieldFrame) else frame for frame in frames]
    if len(samples) < 2:
        raise ValueError("iron loss needs at least two rotor positions")
    ref_corners = samples[0].corners_mm
    if len(ref_corners) == 0:
        raise ValueError("the reference frame has no stator iron elements")
    ref_keys = _triangle_keys(ref_corners)
    centroids = ref_corners.mean(axis=1)

    bx = np.empty((len(samples), len(ref_corners)))
    by = np.empty((len(samples), len(ref_corners)))
    mappings: dict[str, np.ndarray] = {}
    in_every_mesh = np.ones(len(ref_corners), dtype=bool)
    for position, sample in enumerate(samples):
        mapping = mappings.get(sample.signature)
        if mapping is None:
            mapping, shared = _map_reference_elements(ref_keys, centroids, sample.corners_mm)
            mappings[sample.signature] = mapping
            in_every_mesh &= shared
        bx[position] = sample.bx_t[mapping]
        by[position] = sample.by_t[mapping]
    if not in_every_mesh.all():
        bx, by = _without_mesh_jumps(samples, mappings, centroids, bx, by, np.nonzero(~in_every_mesh)[0])

    area_m2 = 0.5 * np.abs(
        (ref_corners[:, 1, 0] - ref_corners[:, 0, 0]) * (ref_corners[:, 2, 1] - ref_corners[:, 0, 1])
        - (ref_corners[:, 2, 0] - ref_corners[:, 0, 0]) * (ref_corners[:, 1, 1] - ref_corners[:, 0, 1])
    ) * 1e-6
    return StatorFluxHistory(
        bx_t=bx, by_t=by, area_m2=area_m2, distinct_meshes=len(mappings), in_teeth=samples[0].in_teeth
    )


def harmonic_iron_loss(
    history: StatorFluxHistory,
    *,
    electrical_frequency_hz: float,
    stack_length_m: float,
    machine_scale: float,
    coefficients: SteinmetzCoefficients = M350_50A_LOSS,
    half_wave: bool = False,
    validated_max_frequency_hz: float = VALIDATED_MAX_FREQUENCY_HZ,
    validated_max_flux_density_t: float = VALIDATED_MAX_FLUX_DENSITY_T,
) -> IronLossEstimate:
    """Harmonic Steinmetz loss over one electrical period sampled uniformly.

    ``machine_scale`` converts the meshed sector to the whole machine
    (pole count / meshed pole pitches). The Nyquist bin is left out: a
    uniformly sampled waveform cannot resolve its amplitude. With
    ``half_wave`` the history covers half a period and the second half is
    its negative (see ``_is_uniform_half_cycle``).
    """

    if half_wave:
        history = replace(
            history, bx_t=np.concatenate([history.bx_t, -history.bx_t]), by_t=np.concatenate([history.by_t, -history.by_t])
        )
    positions = history.bx_t.shape[0]
    if positions < 2:
        raise ValueError("iron loss needs at least two rotor positions")
    if electrical_frequency_hz <= 0 or stack_length_m <= 0 or machine_scale <= 0:
        raise ValueError("frequency, stack length and machine scale must be positive")
    spectrum_x = np.fft.rfft(history.bx_t, axis=0)
    spectrum_y = np.fft.rfft(history.by_t, axis=0)
    orders = np.arange(spectrum_x.shape[0])
    resolved = (orders >= 1) & (2 * orders < positions)
    amplitude = (2.0 / positions) * np.sqrt(np.abs(spectrum_x[resolved]) ** 2 + np.abs(spectrum_y[resolved]) ** 2)
    frequency = electrical_frequency_hz * orders[resolved][:, None]

    mass_kg = history.area_m2 * stack_length_m * coefficients.density_kg_m3 * machine_scale
    hysteresis = coefficients.kh * frequency * amplitude**coefficients.alpha * mass_kg
    eddy = coefficients.kc * frequency**2 * amplitude**2 * mass_kg
    loss = hysteresis + eddy
    total = float(loss.sum())
    above_frequency = float(loss[frequency[:, 0] > validated_max_frequency_hz].sum())
    above_flux_density = float(loss[amplitude > validated_max_flux_density_t].sum())
    element_w = loss.sum(axis=0)

    def per_kg(watts: np.ndarray) -> np.ndarray:
        return np.divide(watts, mass_kg, out=np.zeros_like(watts), where=mass_kg > 0)

    element_w_per_kg = per_kg(element_w)
    teeth_w = yoke_w = None
    # A split needs tooth and yoke regions; a reference stator drawn as one region has no split.
    if history.in_teeth is not None and len(history.in_teeth) == len(element_w) and 0 < history.in_teeth.sum() < len(element_w):
        teeth_w = float(element_w[history.in_teeth].sum())
        yoke_w = float(element_w[~history.in_teeth].sum())
    return IronLossEstimate(
        hysteresis_w=float(hysteresis.sum()),
        eddy_w=float(eddy.sum()),
        stator_iron_mass_kg=float(mass_kg.sum()),
        share_above_validated_frequency=above_frequency / total if total > 0 else 0.0,
        share_above_validated_flux_density=above_flux_density / total if total > 0 else 0.0,
        element_w_per_kg=element_w_per_kg,
        element_hysteresis_w_per_kg=per_kg(hysteresis.sum(axis=0)),
        element_eddy_w_per_kg=per_kg(eddy.sum(axis=0)),
        teeth_w=teeth_w,
        yoke_w=yoke_w,
    )


def estimate_iron_loss(
    config: MotorConfig,
    samples: Sequence[StatorFieldSample | None],
    angles_elec_deg: Sequence[float],
    *,
    coefficients: SteinmetzCoefficients | None = None,
) -> IronLoss:
    """Iron loss for a loaded sweep, or the reason it is unavailable. Never raises."""

    return estimate_iron_loss_and_density(config, samples, angles_elec_deg, coefficients=coefficients)[0]


def estimate_iron_loss_and_density(
    config: MotorConfig,
    samples: Sequence[StatorFieldSample | None],
    angles_elec_deg: Sequence[float],
    *,
    coefficients: SteinmetzCoefficients | None = None,
) -> tuple[IronLoss, dict[str, list] | None]:
    """The iron-loss record, and W/kg per stator element of the first position's frame.

    The density is {"element_index": [...], "w_per_kg": [...]}, indices into
    that frame's triangle list, or None when the loss is unavailable. The
    coefficients default to those of the configured stator steel's grade.
    """

    steel = _stator_steel(config)
    speed_rpm = float(config.solve_params.rated_speed_rpm) if config.solve_params else 0.0
    grade = loss_grade(config)
    max_frequency_hz, max_flux_density_t = _validated_range(grade)

    def unavailable(reason: str) -> IronLoss:
        return IronLoss(
            status="unavailable",
            status_reason=reason,
            steel=steel,
            validated_max_frequency_Hz=max_frequency_hz,
            validated_max_flux_density_T=max_flux_density_t,
        )

    reason = iron_loss_unavailable_reason(config, angles_elec_deg)
    if reason is not None:
        return unavailable(reason), None
    assert grade is not None  # iron_loss_unavailable_reason refuses a steel without loss data
    if coefficients is None:
        coefficients = grade.coefficients
    if len(samples) != len(angles_elec_deg) or any(sample is None for sample in samples):
        return unavailable("A rotor position's stator field was not available."), None
    try:
        history = stator_flux_history(samples)
        pole_count = config.rotor.pole_count
        pole_pitches = samples[0].pole_pitches or pole_count
        frequency = speed_rpm * (pole_count // 2) / 60.0
        estimate = harmonic_iron_loss(
            history,
            electrical_frequency_hz=frequency,
            stack_length_m=config.stator.stack_length_mm * 1e-3,
            machine_scale=pole_count / pole_pitches,
            coefficients=coefficients,
            half_wave=not _is_full_uniform_cycle(angles_elec_deg),
            validated_max_frequency_hz=max_frequency_hz,
            validated_max_flux_density_t=max_flux_density_t,
        )
    except ValueError as exc:
        return unavailable(f"Iron loss could not be computed: {exc}."), None
    density = None
    reference = samples[0]
    if reference.element_index is not None and estimate.element_w_per_kg is not None:
        density = {
            "element_index": [int(index) for index in reference.element_index],
            "w_per_kg": [float(value) for value in estimate.element_w_per_kg],
        }
        for key, values in (
            ("hysteresis_w_per_kg", estimate.element_hysteresis_w_per_kg),
            ("eddy_w_per_kg", estimate.element_eddy_w_per_kg),
        ):
            if values is not None:
                density[key] = [float(value) for value in values]
    record = IronLoss(
        status="experimental",
        status_reason=_status_reason(grade),
        steel=steel,
        electrical_frequency_Hz=frequency,
        iron_loss_W=estimate.total_w,
        iron_hysteresis_loss_W=estimate.hysteresis_w,
        iron_eddy_loss_W=estimate.eddy_w,
        iron_teeth_loss_W=estimate.teeth_w,
        iron_yoke_loss_W=estimate.yoke_w,
        stator_iron_mass_kg=estimate.stator_iron_mass_kg,
        share_above_validated_frequency=min(1.0, estimate.share_above_validated_frequency),
        share_above_validated_flux_density=min(1.0, estimate.share_above_validated_flux_density),
        validated_max_frequency_Hz=max_frequency_hz,
        validated_max_flux_density_T=max_flux_density_t,
    )
    return record, density


def iron_loss_unavailable_reason(config: MotorConfig, angles_elec_deg: Sequence[float]) -> str | None:
    """Why a sweep cannot have iron loss, checked before any field is collected."""

    if loss_grade(config) is None:
        return (
            f"No loss data for {_stator_steel_name(config)}; iron loss is available for {IRON_LOSS_STEEL}, for M400-50A in the "
            "pinned Pyleecan Prius, and for a custom steel imported with a loss table."
        )
    if config.solve_params is None or config.solve_params.rated_speed_rpm <= 0:
        return "Iron loss needs a nonzero speed."
    if not _is_full_uniform_cycle(angles_elec_deg) and not _is_uniform_half_cycle(angles_elec_deg):
        return "Iron loss needs the loaded sweep to cover one full electrical cycle, or half of one, in equal steps."
    return None


def _stator_steel(config: MotorConfig) -> str:
    return config.materials.stator_steel if config.materials else IRON_LOSS_STEEL


def _stator_steel_name(config: MotorConfig) -> str:
    """The stator steel as a message names it: a custom steel by its name, since its id is a hash of its curve."""

    steel = _stator_steel(config)
    custom = config.materials.custom_steels.get(steel) if config.materials else None
    return custom.name if custom is not None else steel


def _is_uniform_span(angles_elec_deg: Sequence[float], span_deg: float, minimum: int) -> bool:
    count = len(angles_elec_deg)
    if count < minimum:
        return False
    step = span_deg / count
    return all(abs(float(angle) - float(angles_elec_deg[0]) - index * step) <= _ANGLE_TOLERANCE_DEG for index, angle in enumerate(angles_elec_deg))


def _is_full_uniform_cycle(angles_elec_deg: Sequence[float]) -> bool:
    return _is_uniform_span(angles_elec_deg, 360.0, _MIN_CYCLE_POSITIONS)


def _is_uniform_half_cycle(angles_elec_deg: Sequence[float]) -> bool:
    """Half an electrical cycle in equal steps: completed by half-wave symmetry, B(θ + 180°) = −B(θ).

    That holds for coilEM's rotors, whose poles are identical and alternate in
    polarity, under phase currents that change sign every half cycle (sinusoidal
    and ideal six-step both do): moving the rotor one pole pitch and negating
    every current negates every source, and the steel's B-H curve is odd, so the
    whole field changes sign. It holds for any slot and pole combination.
    """

    return _is_uniform_span(angles_elec_deg, 180.0, _MIN_CYCLE_POSITIONS // 2)


def _stator_elements(regions: Sequence[str]) -> np.ndarray:
    return np.asarray([index for index, region in enumerate(regions) if _steel_region_bucket(region) is not None], dtype=int)


def _triangle_keys(corners: np.ndarray) -> list[bytes]:
    rounded = np.round(corners, 4) + 0.0  # -0.0 and 0.0 are the same coordinate
    order = np.lexsort((rounded[:, :, 1], rounded[:, :, 0]), axis=1)
    rounded = np.take_along_axis(rounded, order[:, :, None], axis=1)
    return [triangle.tobytes() for triangle in rounded]


def _map_reference_elements(
    ref_keys: list[bytes], centroids: np.ndarray, corners: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Index into ``corners`` (one position's stator elements) for each reference element.

    The second array is True for the reference elements whose own triangle is in ``corners``.
    """

    by_key = {key: position for position, key in enumerate(_triangle_keys(corners))}
    direct = np.asarray([by_key.get(key, -1) for key in ref_keys], dtype=int)
    shared = direct >= 0
    if shared.all():
        return direct, shared
    local = _locate(centroids, corners)
    if np.any(local < 0):
        missing = int(np.sum(local < 0))
        raise ValueError(f"{missing} stator elements fall outside a rotated position's stator mesh")
    return local, shared


# An element takes the smoothed history once its own is this much rougher. Meshes that
# differ in a few places stay below it, so results at Normal barely move.
_JUMP_LIMIT = 1.25


def _without_mesh_jumps(
    samples: Sequence[StatorFieldSample],
    mappings: dict[str, np.ndarray],
    centroids: np.ndarray,
    bx: np.ndarray,
    by: np.ndarray,
    moved: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """The histories with the jumps between differing meshes taken out of the ``moved`` elements.

    Each position's field is averaged onto its nodes and read at the reference centroids,
    which hardly depends on the triangles. That also flattens the peaks beside slot
    corners, so one factor per element, fitted over all positions, restores the level of
    its own history; the jumps average out of the fit. Only elements whose own history is
    clearly rougher than the result take it.
    """

    points = centroids[moved]
    readers: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    smooth = np.empty((2, len(samples), len(moved)))
    for position, sample in enumerate(samples):
        reader = readers.get(sample.signature)
        if reader is None:
            triangles, areas = _triangle_nodes(sample.corners_mm)
            element = mappings[sample.signature][moved]
            reader = (triangles, areas, triangles[element], _barycentric(points, sample.corners_mm[element]))
            readers[sample.signature] = reader
        triangles, areas, corner_nodes, weights = reader
        node_area = np.bincount(triangles.ravel(), np.repeat(areas, 3))
        for axis, values in enumerate((sample.bx_t, sample.by_t)):
            at_nodes = np.bincount(triangles.ravel(), np.repeat(areas * values, 3)) / node_area
            smooth[axis, position] = (at_nodes[corner_nodes] * weights).sum(axis=1)

    own = np.stack([bx[:, moved], by[:, moved]])
    energy = (smooth**2).sum(axis=(0, 1))
    level = np.divide((own * smooth).sum(axis=(0, 1)), energy, out=np.ones_like(energy), where=energy > 0)
    smooth *= np.clip(level, 0.5, 2.0)

    def roughness(history: np.ndarray) -> np.ndarray:
        return (np.diff(history, axis=1) ** 2).sum(axis=(0, 1))

    jumps = roughness(own) > _JUMP_LIMIT * roughness(smooth)
    bx, by = bx.copy(), by.copy()
    bx[:, moved[jumps]], by[:, moved[jumps]] = smooth[0][:, jumps], smooth[1][:, jumps]
    return bx, by


def _triangle_nodes(corners: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Node numbers of each triangle, equal where corners coincide, and the triangle areas."""

    keys = np.round(corners.reshape(-1, 2) * 1e4).astype(np.int64)
    numbers = np.unique(keys, axis=0, return_inverse=True)[1]
    edge_1, edge_2 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    return numbers.reshape(-1, 3), 0.5 * np.abs(edge_1[:, 0] * edge_2[:, 1] - edge_1[:, 1] * edge_2[:, 0])


def _barycentric(points: np.ndarray, corners: np.ndarray) -> np.ndarray:
    edge_1, edge_2, offset = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0], points - corners[:, 0]
    det = edge_1[:, 0] * edge_2[:, 1] - edge_1[:, 1] * edge_2[:, 0]
    second = (offset[:, 0] * edge_2[:, 1] - offset[:, 1] * edge_2[:, 0]) / det
    third = (edge_1[:, 0] * offset[:, 1] - edge_1[:, 1] * offset[:, 0]) / det
    return np.stack([1.0 - second - third, second, third], axis=1)


_LOCATE_CHUNK_POINTS = 20_000


def _locate(points: np.ndarray, corners: np.ndarray) -> np.ndarray:
    """Index of the triangle containing each point, using a uniform bucket grid.

    Each point is tested against the triangles that overlap its grid cell, in
    ascending triangle order, and takes the first that contains it. The tests
    run for many points at once with the same arithmetic per (point, triangle)
    pair as testing one point at a time, so the answer is the same; the
    one-point-at-a-time loop spent ~20 s per outrunner solve in numpy calls.
    """

    found = np.full(len(points), -1, dtype=int)
    if len(points) == 0 or len(corners) == 0:
        return found
    low, high = corners.min(axis=1), corners.max(axis=1)
    origin = low.min(axis=0)
    cell = max(float(np.median(high - low)) * 2.0, 1e-6)
    first = np.floor((low - origin) / cell).astype(int)
    last = np.floor((high - origin) / cell).astype(int)

    # One (cell, triangle) pair for every cell a triangle's box overlaps,
    # grouped by cell with triangles in ascending order inside each cell.
    span = last - first + 1
    pair_counts = span[:, 0] * span[:, 1]
    pair_triangle = np.repeat(np.arange(len(corners)), pair_counts)
    pair_offset = np.arange(int(pair_counts.sum())) - np.repeat(np.cumsum(pair_counts) - pair_counts, pair_counts)
    pair_span_y = np.repeat(span[:, 1], pair_counts)
    pair_gx = np.repeat(first[:, 0], pair_counts) + pair_offset // pair_span_y
    pair_gy = np.repeat(first[:, 1], pair_counts) + pair_offset % pair_span_y
    gx_min, gx_max = int(pair_gx.min()), int(pair_gx.max())
    gy_min, gy_max = int(pair_gy.min()), int(pair_gy.max())
    width = gy_max - gy_min + 1
    pair_key = (pair_gx - gx_min) * width + (pair_gy - gy_min)
    order = np.argsort(pair_key, kind="stable")
    cell_keys = pair_key[order]
    cell_triangles = pair_triangle[order]

    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    cells = np.floor((points - origin) / cell).astype(int)
    in_grid = (cells[:, 0] >= gx_min) & (cells[:, 0] <= gx_max) & (cells[:, 1] >= gy_min) & (cells[:, 1] <= gy_max)
    point_keys = (cells[:, 0] - gx_min) * width + (cells[:, 1] - gy_min)
    start = np.searchsorted(cell_keys, point_keys, side="left")
    stop = np.where(in_grid, np.searchsorted(cell_keys, point_keys, side="right"), start)

    for begin in range(0, len(points), _LOCATE_CHUNK_POINTS):
        chunk = np.arange(begin, min(begin + _LOCATE_CHUNK_POINTS, len(points)))
        counts = stop[chunk] - start[chunk]
        if not counts.any():
            continue
        # (point, candidate) pairs: each point's candidates in its cell's order.
        point_of = np.repeat(chunk, counts)
        offset = np.arange(int(counts.sum())) - np.repeat(np.cumsum(counts) - counts, counts)
        cand = cell_triangles[np.repeat(start[chunk], counts) + offset]
        dx, dy = points[point_of, 0] - a[cand, 0], points[point_of, 1] - a[cand, 1]
        u = ((c[cand, 1] - a[cand, 1]) * dx - (c[cand, 0] - a[cand, 0]) * dy) / det[cand]
        v = ((b[cand, 0] - a[cand, 0]) * dy - (b[cand, 1] - a[cand, 1]) * dx) / det[cand]
        hits = np.nonzero((u >= -_LOCATE_TOLERANCE) & (v >= -_LOCATE_TOLERANCE) & (u + v <= 1 + _LOCATE_TOLERANCE))[0]
        if hits.size:
            # The first hit per point is its first containing candidate.
            hit_points, first_hit = np.unique(point_of[hits], return_index=True)
            found[hit_points] = cand[hits[first_hit]]
    return found
