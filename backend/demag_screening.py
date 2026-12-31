"""How hard a solved field pushes the magnets backwards (demagnetization screening).

For each magnet element, H = (B - Br) / (mu0 mu_r) is the field inside the
linear magnet the solver uses, and the reverse field is max(0, -H . m), with m
the magnet's direction. The results are the share of magnet volume above stated
thresholds, a volume-weighted 99th percentile, and the maximum.

What this does not say:

- It gives no safe or unsafe verdict. Irreversible loss starts at the knee of
  the demagnetization curve, and coilEM has no cited knee data. HcJ is context.
- The magnets stay linear in the solve, so the torque lost after damage is not
  modelled.
- The maximum sits at sharp magnet corners and keeps changing with the mesh.
  It is a detail; the volume shares are the headline.

Br has to be the one the solve used, derated for magnet temperature
(``backend.magnet_temperature.solve_magnet_remanence_t``). Volume shares are
area shares: every magnet of the 2D model has the same axial length.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from backend.iron_loss import _locate
from backend.magnet_temperature import (
    GRADE_TEMPERATURE,
    REFERENCE_TEMP_C,
    grade_temperature_range_C,
    solve_magnet_remanence_t,
)
from backend.models.config import MotorConfig
from backend.models.magnet_reverse_field import MagnetReverseFieldRecord, ReverseFieldShare
from backend.rotor_iron_loss import _to_rotor
from backend.rotor_symmetry import equal_magnet_span_deg

MU_0 = 4.0e-7 * math.pi
MAGNET_REGION = "Magnet"
# The same levels for every motor and grade, so that two runs can be compared.
THRESHOLDS_KA_PER_M = (400.0, 600.0, 800.0, 1000.0, 1200.0)
STATUS_REASON = (
    "The reverse field in the magnets, from the solved positions of this run. It shows how hard the magnets are pushed "
    "and gives no safe or unsafe verdict: loss starts at the knee of the demagnetization curve, for which coilEM has no data."
)


@dataclass(frozen=True)
class MagnetReverseField:
    """Reverse field of every magnet element, in the order the mesh lists them."""

    reverse_a_per_m: np.ndarray
    area_mm2: np.ndarray
    region_ids: tuple[str, ...]


def reverse_field_a_per_m(bx_t: Any, by_t: Any, direction_deg: Any, *, br_t: float, mu_r: float) -> np.ndarray:
    """max(0, -H . m) for magnets of remanence ``br_t`` pointing along ``direction_deg``."""

    if not (math.isfinite(br_t) and br_t > 0 and math.isfinite(mu_r) and mu_r > 0):
        raise ValueError("Magnet Br and recoil permeability must be positive")
    angle = np.radians(np.asarray(direction_deg, dtype=np.float64))
    along = np.asarray(bx_t, dtype=np.float64) * np.cos(angle) + np.asarray(by_t, dtype=np.float64) * np.sin(angle)
    return np.maximum(0.0, (br_t - along) / (MU_0 * mu_r))


def _areas_mm2(corners: np.ndarray) -> np.ndarray:
    first, second = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    return 0.5 * np.abs(first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0])


def magnet_reverse_field(
    *,
    nodes_mm: Any,
    triangles: Any,
    regions: Sequence[str],
    region_ids: Sequence[str],
    element_bx_t: Any,
    element_by_t: Any,
    element_magnetization_deg: Sequence[float | None],
    br_t: float,
    mu_r: float,
) -> MagnetReverseField:
    """Reverse field of the magnet elements of one solved mesh.

    ``element_magnetization_deg`` is the direction at this rotor position, as the
    solve's mesh lists it. A magnet element without a usable direction, field or
    area is an error: leaving it out would understate the result.
    """

    count = len(triangles)
    for name, values in (
        ("regions", regions),
        ("region_ids", region_ids),
        ("element_bx_t", element_bx_t),
        ("element_by_t", element_by_t),
        ("element_magnetization_deg", element_magnetization_deg),
    ):
        if len(values) != count:
            raise ValueError(f"{name} has {len(values)} values for {count} elements")
    magnets = [index for index, region in enumerate(regions) if region == MAGNET_REGION]
    if not magnets:
        raise ValueError("The mesh has no magnet elements")

    corners = np.asarray(nodes_mm, dtype=np.float64)[np.asarray([triangles[i] for i in magnets], dtype=np.int64)]
    area = _areas_mm2(corners)
    # A missing direction (None) becomes NaN here and is refused below.
    direction = np.asarray([element_magnetization_deg[i] for i in magnets], dtype=np.float64)
    reverse = reverse_field_a_per_m(
        [element_bx_t[i] for i in magnets], [element_by_t[i] for i in magnets], direction, br_t=br_t, mu_r=mu_r
    )
    bad = ~np.isfinite(reverse) | ~np.isfinite(area) | (area <= 0)
    if bad.any():
        raise ValueError(f"Magnet element {magnets[int(np.argmax(bad))]} has no usable direction, field or area")
    return MagnetReverseField(reverse, area, tuple(str(region_ids[i]) for i in magnets))


def volume_percentile(values: Any, weights: Any, fraction: float) -> float:
    """The smallest value that at least ``fraction`` of the volume does not exceed.

    Splitting an element into equal-valued pieces changes nothing, unlike a
    percentile that counts elements.
    """

    if not 0.0 < fraction <= 1.0:
        raise ValueError("The percentile fraction must lie above 0 and at most 1")
    values, weights = np.asarray(values, dtype=np.float64), np.asarray(weights, dtype=np.float64)
    order = np.argsort(values, kind="stable")
    filled = np.cumsum(weights[order])
    # The tolerance keeps rounding in the running sum from skipping to the next value.
    index = int(np.searchsorted(filled, fraction * filled[-1] * (1.0 - 1.0e-12)))
    return float(values[order][min(index, len(order) - 1)])


def screening_metrics(field: MagnetReverseField, thresholds_a_per_m: Sequence[float]) -> dict[str, Any]:
    """Volume share above each threshold, volume-weighted p99, and the maximum."""

    if any(not math.isfinite(level) or level < 0 for level in thresholds_a_per_m):
        raise ValueError("Reverse-field thresholds must be finite and not negative")
    total = float(field.area_mm2.sum())
    return {
        "volume_share_above": [
            {"threshold_a_per_m": float(level),
             "share": float(field.area_mm2[field.reverse_a_per_m > level].sum()) / total}
            for level in thresholds_a_per_m
        ],
        "reverse_field_p99_a_per_m": volume_percentile(field.reverse_a_per_m, field.area_mm2, 0.99),
        "reverse_field_max_a_per_m": float(field.reverse_a_per_m.max()),
        "magnet_area_mm2": total,
        "element_count": len(field.region_ids),
    }


def worst_over_positions(fields: Sequence[MagnetReverseField]) -> MagnetReverseField:
    """Each magnet element's highest reverse field over the solved positions.

    Different positions push different parts of a magnet, so the volume ever
    pushed past a threshold is larger than at any single position. This needs
    the same magnet elements in the same order at every position, turned with
    the rotor; a mesh that differs is refused.
    """

    if not fields:
        raise ValueError("At least one solved position is needed")
    first = fields[0]
    for field in fields[1:]:
        if field.region_ids != first.region_ids or not np.allclose(field.area_mm2, first.area_mm2, rtol=1.0e-6, atol=0.0):
            raise ValueError("The magnet mesh differs between positions, so elements cannot be compared")
    return MagnetReverseField(
        np.max([field.reverse_a_per_m for field in fields], axis=0), first.area_mm2, first.region_ids
    )


def coercivity_context(grade: str, temperature_C: float | None) -> Mapping[str, Any]:
    """The grade's minimum HcJ at the magnet temperature, or why there is none.

    Context beside the reverse field, never a limit: loss starts at the knee,
    before HcJ. No temperature means the catalogue's 20 C.
    """

    temperature = REFERENCE_TEMP_C if temperature_C is None else float(temperature_C)
    context = {"grade": grade, "temperature_C": temperature, "intrinsic_coercivity_a_per_m": None, "reason": None}
    window = grade_temperature_range_C(grade)
    if window is None:
        return {**context, "reason": f"No cited coercivity data for {grade}"}
    if not window[0] <= temperature <= window[1]:
        return {**context, "reason": f"{grade} coercivity data cover {window[0]:g} to {window[1]:.0f} C only"}
    data = GRADE_TEMPERATURE[grade]
    scale = 1.0 + data.alpha_hcj_pct_per_K / 100.0 * (temperature - REFERENCE_TEMP_C)
    return {**context, "intrinsic_coercivity_a_per_m": 1000.0 * data.hcj_20C_kA_m * scale}


@dataclass(frozen=True)
class MagnetFieldSample:
    """The magnets' part of one solved position, as drawn: turned with the rotor."""

    corners_mm: np.ndarray  # (magnet elements, 3, 2)
    bx_t: np.ndarray
    by_t: np.ndarray
    repeats: int = 1  # how often the solved sector fits into the motor


def magnet_field_sample(frame: Mapping[str, Any]) -> MagnetFieldSample | None:
    """The magnets of one position's field, or None where the frame has none that can be read.

    A solve of one sector is drawn as that sector followed by copies of it, which together are the whole motor. All of
    it is read: each position cuts its sector where a tooth and a pole gap meet, so the next one may hold other magnets.
    """

    try:
        tiling = (frame.get("mesh_info") or {}).get("sector_tiling")
        index = np.flatnonzero(np.asarray(frame["regions"]) == "magnet")
        return MagnetFieldSample(
            np.asarray(frame["nodes_mm"], dtype=np.float64)[np.asarray(frame["triangles"], dtype=np.int64)[index]],
            np.asarray(frame["element_bx_t"], dtype=np.float64)[index],
            np.asarray(frame["element_by_t"], dtype=np.float64)[index],
            int(tiling.get("repeats", 1)) if isinstance(tiling, Mapping) else 1,
        )
    except (KeyError, TypeError, ValueError, IndexError):
        return None


class ReverseFieldHistory:
    """Every magnet element's highest reverse field, kept while a run's positions come in, in any order.

    One mesh gives the magnets' elements and directions. The magnets do not change within the rotor, so the field of
    every position is looked up at those elements' centres. Only the highest values stay in memory. A problem here makes
    the result unavailable and never fails the run. The highest single value is the exception: it is taken over every
    magnet element of every position, because a small stressed one can lie between those centres.

    Equal magnets meet the same fields at different times. Where the symmetry is proven and the run is long enough for
    it, the shares take each spot at its highest value over all of them, so a short run gives those of a long one.
    """

    def __init__(self, config: MotorConfig) -> None:
        from backend.public_material_catalog import MAGNET_SOLVER_INPUTS

        self.config = config
        self.br_t = self.mu_r = 0.0
        self.positions = 0
        self.problem: str | None = None
        self._angles_deg: list[float] = []  # mechanical, of the positions read
        self._repeats = 1
        self._corners: np.ndarray | None = None  # in the rotor's own axes
        self._area_mm2: np.ndarray | None = None
        self._direction_deg: np.ndarray | None = None
        self._region_ids: tuple[str, ...] = ()
        self._highest: np.ndarray | None = None
        self._peak = 0.0
        self._waiting: list[tuple[MagnetFieldSample, float]] = []
        try:
            self.br_t = solve_magnet_remanence_t(config)
            self.mu_r = float(MAGNET_SOLVER_INPUTS[config.materials.magnet_grade][2])
        except (KeyError, TypeError, ValueError) as exc:
            self._fail(exc)
        if config.solve_params.field_composition_source == "armature":
            self.problem = "The magnets are switched off in a run that solves the armature field alone."

    @property
    def needs_mesh(self) -> bool:
        return self._corners is None and self.problem is None

    def use_mesh(self, artifact: Mapping[str, Any], mechanical_angle_deg: float) -> None:
        """Take the magnets' elements and directions from a solve mesh whose rotor stands at this angle."""

        try:
            kinds = {region["id"]: region["kind"] for region in artifact["physics_contract"]["regions"]}
            ids = artifact["element_region_ids"]
            index = [i for i, name in enumerate(ids) if kinds[name] == MAGNET_REGION]
            if not index:
                raise ValueError("the mesh has no magnets")
            nodes = np.asarray(artifact["mesh"]["nodes"], dtype=np.float64)
            corners = nodes[np.asarray([artifact["mesh"]["triangles"][i] for i in index], dtype=np.int64)]
            direction = np.asarray([artifact["element_magnetization"][i] for i in index], dtype=np.float64)
            if not np.isfinite(direction).all():
                raise ValueError("a magnet has no direction")
            area = _areas_mm2(corners)
            if not (np.isfinite(area).all() and (area > 0).all()):
                raise ValueError("a magnet element has no usable area")
            self._area_mm2 = area
            self._corners = _to_rotor(corners, mechanical_angle_deg)
            self._direction_deg = direction - mechanical_angle_deg
            self._region_ids = tuple(ids[i] for i in index)
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            self._fail(exc)
            return
        waiting, self._waiting = self._waiting, []
        for sample, angle in waiting:
            self.add(sample, angle)

    def add(self, sample: MagnetFieldSample | None, mechanical_angle_deg: float) -> None:
        if self.problem is not None:
            return
        if sample is None:
            self.problem = "a position has no readable field in the magnets"
            return
        if self._corners is None:
            self._waiting.append((sample, mechanical_angle_deg))
            return
        try:
            corners = _to_rotor(sample.corners_mm, mechanical_angle_deg)
            if corners.shape == self._corners.shape and np.allclose(corners, self._corners, rtol=0.0, atol=1.0e-6):
                at = slice(None)
            else:
                at = _locate(self._corners.mean(axis=1), corners)
                if np.any(at < 0):
                    raise ValueError("the magnets moved within the rotor between two positions")
            reverse = every = reverse_field_a_per_m(
                sample.bx_t[at], sample.by_t[at], self._direction_deg + mechanical_angle_deg, br_t=self.br_t, mu_r=self.mu_r)
            if not isinstance(at, slice):
                # This position's own elements. A copy of the sector outside the first mesh repeats one that is inside.
                place = _locate(corners.mean(axis=1), self._corners)
                own = place >= 0
                every = reverse_field_a_per_m(
                    sample.bx_t[own], sample.by_t[own], self._direction_deg[place[own]] + mechanical_angle_deg,
                    br_t=self.br_t, mu_r=self.mu_r)
            if not (np.isfinite(reverse).all() and np.isfinite(every).all()):
                raise ValueError("a magnet element has no finite field")
        except (ValueError, IndexError) as exc:
            self._fail(exc)
            return
        self._highest = reverse if self._highest is None else np.maximum(self._highest, reverse)
        self._peak = max(self._peak, float(reverse.max()), float(every.max(initial=0.0)))
        self._repeats = sample.repeats
        self._angles_deg.append(float(mechanical_angle_deg))
        self.positions += 1

    def _fail(self, exc: Exception) -> None:
        self.problem = self.problem or f"{type(exc).__name__}: {exc}"[:300]
        self._waiting = []

    def record(self, *, whole_cycle: bool = True) -> MagnetReverseFieldRecord:
        """The run's result. ``whole_cycle`` says whether its positions cover an electrical cycle."""

        if self.problem is not None or self._highest is None or self._corners is None:
            return unavailable(f"The field in the magnets could not be read. {self.problem or 'No position was solved.'}")
        each_alone = MagnetReverseField(self._highest, self._area_mm2, self._region_ids)
        try:
            combined = self._over_equal_magnets(each_alone)
        except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
            combined = None  # the shares of each magnet alone are still right, and the note says what they are
        metrics = screening_metrics(combined or each_alone, [1000.0 * level for level in THRESHOLDS_KA_PER_M])
        context = coercivity_context(self.config.materials.magnet_grade, self.config.solve_params.magnet_temperature_C)
        coercivity = context["intrinsic_coercivity_a_per_m"]
        return MagnetReverseFieldRecord(
            status="experimental",
            status_reason=STATUS_REASON,
            positions=self.positions,
            equal_magnets_combined=combined is not None,
            volume_share_above=[
                ReverseFieldShare(threshold_kA_per_m=level, share_pct=min(100.0, 100.0 * row["share"]))
                for level, row in zip(THRESHOLDS_KA_PER_M, metrics["volume_share_above"], strict=True)
            ],
            reverse_field_p99_kA_per_m=metrics["reverse_field_p99_a_per_m"] / 1000.0,
            reverse_field_max_kA_per_m=self._peak / 1000.0,
            magnet_grade=context["grade"],
            magnet_temperature_C=context["temperature_C"],
            remanence_T=self.br_t,
            intrinsic_coercivity_kA_per_m=coercivity / 1000.0 if coercivity is not None else None,
            intrinsic_coercivity_reason=context["reason"],
            notes=self._notes(whole_cycle, combined is not None),
        )

    def _over_equal_magnets(self, field: MagnetReverseField) -> MagnetReverseField | None:
        """Every spot of the magnets at its highest value over all poles, or None where that is not proven."""

        span = equal_magnet_span_deg(self.config)
        if span is None or self._corners is None or self._direction_deg is None:
            return None
        poles = self.config.rotor.pole_count
        solved = np.unique(np.round(np.asarray(self._angles_deg) * poles / 2.0, 6))
        # All states lie on a circle of one span. No gap on it may be wider than the run's own step, or than half of it.
        around = np.unique(solved % span)
        gap = float(np.diff(np.append(around, around[0] + span)).max())
        if gap > min(float(np.diff(solved).max(initial=0.0)), 0.5 * span) + 1.0e-4:
            return None
        # A solved sector stands for the whole motor: put its copies in their places.
        copies = np.arange(self._repeats) * (poles // self._repeats)
        corners = np.concatenate([_to_rotor(self._corners, -360.0 * pole / poles) for pole in copies])
        direction = np.concatenate([self._direction_deg + pole * (360.0 / poles + 180.0) for pole in copies])
        # Every element is kept, and pole 0 is the element itself, so a small stressed one on a single pole counts.
        centres = self._corners.mean(axis=1)
        at = _locate(np.concatenate([_to_rotor(centres, -360.0 * pole / poles) for pole in range(poles)]), corners)
        if np.any(at < 0):
            return None
        # The next pole points the other way. Radial magnets turn a little within one element, so this is not exact.
        turned = np.arange(poles)[:, None] * (360.0 / poles + 180.0) + self._direction_deg
        if np.any(np.abs((direction[at].reshape(poles, -1) - turned + 180.0) % 360.0 - 180.0) > 10.0):
            return None
        over_poles = field.reverse_a_per_m[at % len(field.area_mm2)].reshape(poles, -1)
        return MagnetReverseField(over_poles.max(axis=0), field.area_mm2, field.region_ids)

    def _notes(self, whole_cycle: bool, combined: bool) -> list[str]:
        notes = []
        if not whole_cycle and not combined:
            notes.append("The run covers part of an electrical cycle. Another rotor position may push the magnets harder.")
        if not combined:
            notes.append("The volume shares grow with the rotor positions solved, so compare only runs with the same positions.")
        turn = float(getattr(getattr(self.config, "rotor", None), "magnet_angle_deg", 0.0) or 0.0)
        if turn:
            notes.append(
                f"This design turns its magnets by {turn:g} degrees, and the current angle does not count that turn. "
                "The current is not at the set angle to the magnets.")
        return notes


def unavailable(reason: str) -> MagnetReverseFieldRecord:
    return MagnetReverseFieldRecord(status="unavailable", status_reason=reason)
