"""One loss table by part, the same for an operating point and for a point of the efficiency map.

Every loss coilEM reports is a part of this table. A part whose loss is not
known has no number and says why; it is never a zero, and the total is the sum
of the parts that have one. New loss models fill the parts that are already
named here (magnets, AC winding loss) instead of adding fields elsewhere.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal, Optional, get_args

from pydantic import BaseModel, Field, ValidationError, model_validator

from backend.mechanical_loss import mechanical_loss_note

from .magnet_eddy import MAGNET_EDDY_METHOD
from .performance import (
    _SUM_TOLERANCE_W,
    PHASE_RESISTANCE_UNRECORDED_STATUS_REASON,
    EfficiencyMap,
    IronLoss,
    LossBreakdown,
    OutputStatus,
    RotorIronLoss,
    WindingResistance,
)
from .winding_ac import WINDING_AC_METHOD

LOSS_TABLE_VERSION = 1

# In the order they are listed and added up.
LossPartKey = Literal[
    "copper_stack", "copper_end_turns", "winding_ac", "stator_iron", "rotor_iron", "magnets", "mechanical",
]
LOSS_PART_KEYS: tuple[str, ...] = get_args(LossPartKey)

LossPartStatus = Literal["qualified", "experimental", "unavailable", "not_calculated", "entered", "not_entered"]
# unavailable: asked for, and it could not be calculated. not_calculated: this run or this
# version did not calculate it. entered: the user's own number. not_entered: the user gave none.
LOSS_STATUSES_WITH_VALUE = frozenset({"qualified", "experimental", "entered"})

COPPER_METHOD = "3 I_rms^2 R at the winding temperature"
STATOR_IRON_METHOD = "grade_limit_harmonic_steinmetz"
WINDING_AC_REASON = "Skin and proximity loss in the winding were not calculated for this run."
MAGNETS_REASON = "Eddy-current loss in the magnets was not calculated. It comes with rotor iron loss."
ROTOR_NOT_REQUESTED_REASON = "Rotor iron loss was not requested for this run."
MECHANICAL_NOT_ENTERED_REASON = "No mechanical loss is included: it was left blank or entered as 0."


class LossPart(BaseModel):
    """The loss of one part of the motor, or why there is no number for it."""

    key: LossPartKey
    loss_W: Optional[float] = Field(default=None, ge=0, description="Null when the loss is not known; never a stand-in zero")
    components_W: dict[str, float] = Field(
        default_factory=dict, description="The same loss by cause: dc, skin, proximity, hysteresis, lamination_eddy or eddy")
    locations_W: dict[str, float] = Field(
        default_factory=dict, description="The same loss by place, where that is calculated: teeth and yoke")
    status: LossPartStatus
    status_reason: Optional[str] = None
    method: Optional[str] = Field(default=None, description="The calculation behind the number, with its version where it has one")

    @model_validator(mode="after")
    def value_follows_status(self) -> "LossPart":
        if (self.loss_W is not None) != (self.status in LOSS_STATUSES_WITH_VALUE):
            raise ValueError(f"{self.key}: a loss that is {self.status} "
                             + ("needs its value" if self.loss_W is None else "must not carry a value"))
        if self.loss_W is None:
            if self.components_W or self.locations_W:
                raise ValueError(f"{self.key}: a loss without a value cannot be split")
            if not self.status_reason:
                raise ValueError(f"{self.key}: a loss without a value needs a status_reason")
            return self
        for split in (self.components_W, self.locations_W):
            if any(not math.isfinite(value) or value < 0 for value in split.values()):
                raise ValueError(f"{self.key}: split values must be finite and not negative")
            if split and abs(sum(split.values()) - self.loss_W) > _SUM_TOLERANCE_W:
                raise ValueError(f"{self.key}: its split must add up to loss_W")
        return self


class LossTable(BaseModel):
    """Every loss of one operating point, by part."""

    kind: Literal["loss_table"] = "loss_table"
    schema_version: Literal[1] = LOSS_TABLE_VERSION
    speed_rpm: float = Field(ge=0)
    winding_temperature_C: float = Field(ge=-50.0, le=250.0)
    parts: list[LossPart]
    total_loss_W: float = Field(ge=0, description="Sum of the parts that have a value")
    efficiency_pct: Optional[float] = Field(default=None, ge=0, le=100, description="With the parts that have a value")
    efficiency_status: OutputStatus = "unavailable"
    efficiency_status_reason: Optional[str] = None

    @model_validator(mode="after")
    def parts_must_be_complete_and_add_up(self) -> "LossTable":
        if [part.key for part in self.parts] != list(LOSS_PART_KEYS):
            raise ValueError("a loss table lists every part once, in order")
        known = sum(part.loss_W for part in self.parts if part.loss_W is not None)
        # The recorded copper split and the recorded total can each be off by one tolerance.
        if abs(known - self.total_loss_W) > 2 * _SUM_TOLERANCE_W:
            raise ValueError("total_loss_W must equal the sum of the parts that have a value")
        if self.efficiency_pct is None and self.efficiency_status != "unavailable":
            raise ValueError("efficiency_status must be 'unavailable' when efficiency_pct is missing")
        return self

    def part(self, key: str) -> LossPart:
        """The part with this key. Every table has all of LOSS_PART_KEYS."""

        return next(part for part in self.parts if part.key == key)

    @property
    def included(self) -> tuple[str, ...]:
        """The parts the total and the efficiency count."""

        return tuple(part.key for part in self.parts if part.loss_W is not None)

    @property
    def left_out(self) -> tuple[str, ...]:
        """The parts without a value, which the total and the efficiency leave out."""

        return tuple(part.key for part in self.parts if part.loss_W is None)

    @classmethod
    def from_breakdown(
        cls, losses: LossBreakdown, iron: IronLoss | None = None, rotor: RotorIronLoss | None = None,
        winding: WindingResistance | Mapping[str, Any] | None = None,
    ) -> "LossTable":
        """The table of one solved operating point. No value is recalculated: each is the recorded one.

        The copper loss is as good as the phase resistance it comes from, so it
        takes the status of the winding record.
        """

        teeth, yoke = (iron.iron_teeth_loss_W, iron.iron_yoke_loss_W) if iron is not None else (None, None)
        return cls(
            speed_rpm=losses.speed_rpm,
            winding_temperature_C=losses.winding_temperature_C,
            parts=[
                _copper("copper_stack", losses.copper_active_loss_W, winding),
                _copper("copper_end_turns", losses.copper_end_winding_loss_W, winding),
                _not_calculated("winding_ac", WINDING_AC_REASON) if losses.winding_ac_loss_status is None else
                _part("winding_ac", losses.winding_ac_loss_W, losses.winding_ac_loss_status,
                      losses.winding_ac_loss_status_reason, missing="AC winding loss is unavailable for this run.", method=WINDING_AC_METHOD,
                      components=dict(skin=losses.winding_skin_loss_W, proximity=losses.winding_proximity_loss_W)),
                _part("stator_iron", losses.iron_loss_W, losses.iron_loss_status,
                      losses.iron_loss_status_reason, missing="Stator iron loss is unavailable for this run.",
                      method=iron.model if iron is not None else STATOR_IRON_METHOD,
                      components=dict(hysteresis=losses.iron_hysteresis_loss_W, lamination_eddy=losses.iron_eddy_loss_W),
                      locations=dict(teeth=teeth, yoke=yoke)),
                _not_calculated("rotor_iron", ROTOR_NOT_REQUESTED_REASON) if losses.rotor_iron_loss_status is None else
                _part("rotor_iron", losses.rotor_iron_loss_W, losses.rotor_iron_loss_status,
                      losses.rotor_iron_loss_status_reason, missing="Rotor iron loss is unavailable for this run.",
                      method=rotor.method if rotor is not None else None,
                      components=dict(hysteresis=losses.rotor_hysteresis_loss_W, lamination_eddy=losses.rotor_lamination_eddy_loss_W)),
                _not_calculated("magnets", MAGNETS_REASON) if losses.magnet_loss_status is None else
                _part("magnets", losses.magnet_loss_W, losses.magnet_loss_status,
                      losses.magnet_loss_status_reason, missing="Magnet loss is unavailable for this run.", method=MAGNET_EDDY_METHOD),
                _mechanical(losses.mechanical_loss_W, losses.mechanical_loss_status_reason),
            ],
            total_loss_W=losses.total_loss_W,
            efficiency_pct=losses.efficiency_pct,
            efficiency_status=losses.efficiency_status,
            efficiency_status_reason=losses.efficiency_status_reason,
        )

    @classmethod
    def from_summary(cls, summary: Mapping[str, Any]) -> "LossTable | None":
        """The table of a saved result's summary, made from its older records when it has none of its own.

        None when those records are incomplete: such a run still opens and still gets its report.
        """

        if summary.get("loss_table"):
            return cls.model_validate(summary["loss_table"])
        if not summary.get("loss_breakdown"):
            return None
        iron, rotor = summary.get("iron_loss"), summary.get("rotor_iron_loss")
        try:
            return cls.from_breakdown(
                LossBreakdown.model_validate(summary["loss_breakdown"]),
                IronLoss.model_validate(iron) if iron else None,
                RotorIronLoss.model_validate(rotor) if rotor else None,
                summary.get("winding_resistance"),
            )
        except ValidationError:
            return None

    @classmethod
    def from_map(
        cls, efficiency: EfficiencyMap, row: int, column: int, winding: WindingResistance | Mapping[str, Any] | None = None,
    ) -> "LossTable | None":
        """The table at one torque row and speed column of an efficiency map, with the winding record its resistance is from.

        None outside the map's envelope, and for a map saved without the split
        of its copper loss between the stack and the end turns.
        """

        copper = efficiency.copper_loss_W[row][column]
        fraction = efficiency.copper_active_fraction
        if copper is None or fraction is None:
            return None
        rotor_status = efficiency.rotor_iron_loss_status
        rotor = efficiency.rotor_iron_loss_W[row][column] if efficiency.rotor_iron_loss_W is not None else None
        if rotor_status == "unavailable":
            rotor = None
        magnet_status = efficiency.magnet_loss_status
        magnet = efficiency.magnet_loss_W[row][column] if efficiency.magnet_loss_W is not None else None
        winding_ac = efficiency.winding_ac_loss_W[row][column] if efficiency.winding_ac_loss_W is not None else None
        stator = efficiency.stator_iron_loss_W[row][column] if efficiency.stator_iron_loss_W is not None else None
        mechanical = efficiency.mechanical_loss_at(column)
        reason = efficiency.status_reason
        value = efficiency.efficiency_pct[row][column]
        return cls(
            speed_rpm=efficiency.speed_rpm[column],
            winding_temperature_C=efficiency.winding_temperature_C,
            parts=[
                _copper("copper_stack", copper * fraction, winding),
                _copper("copper_end_turns", copper - copper * fraction, winding),
                _not_calculated("winding_ac", WINDING_AC_REASON) if efficiency.winding_ac_loss_status is None else
                _part("winding_ac", winding_ac, efficiency.winding_ac_loss_status, efficiency.winding_ac_loss_status_reason,
                      missing="The map has no AC winding loss.", method=WINDING_AC_METHOD),
                _part("stator_iron", stator, "experimental" if stator is not None else "unavailable",
                      reason, missing="The map has no stator iron loss.", method=STATOR_IRON_METHOD),
                _not_calculated("rotor_iron", ROTOR_NOT_REQUESTED_REASON) if rotor_status is None else
                _part("rotor_iron", rotor, "experimental" if rotor is not None else "unavailable",
                      reason, missing="The map has no rotor iron loss."),
                _not_calculated("magnets", MAGNETS_REASON) if magnet_status is None else
                _part("magnets", magnet, magnet_status, reason, missing="The map has no magnet loss.", method=MAGNET_EDDY_METHOD),
                _mechanical(mechanical, mechanical_loss_note(
                    efficiency.mechanical_reference_speed_rpm, efficiency.mechanical_air_drag_share,
                ) if efficiency.mechanical_loss_W else None),
            ],
            total_loss_W=copper + (winding_ac or 0.0) + (stator or 0.0) + (rotor or 0.0) + (magnet or 0.0) + mechanical,
            efficiency_pct=value,
            efficiency_status=efficiency.status if value is not None else "unavailable",
            efficiency_status_reason=reason,
        )


def _split(loss: float, values: dict[str, float | None] | None) -> dict[str, float]:
    """A split is given whole or not at all: one that is incomplete or does not add up is left out."""

    known = {name: value for name, value in (values or {}).items() if value is not None}
    return known if len(known) == len(values or {}) and abs(sum(known.values()) - loss) <= _SUM_TOLERANCE_W else {}


def _part(key: str, loss: float | None, status: str, reason: str | None, *, missing: str, method: str | None = None,
          components: dict[str, float | None] | None = None, locations: dict[str, float | None] | None = None) -> LossPart:
    """One recorded loss with its recorded reason. ``missing`` says why there is no number, and only when there is none."""

    if loss is None:
        return LossPart(key=key, status="unavailable", status_reason=reason or missing)
    # A recorded number is in the recorded total, so it is never listed as missing.
    return LossPart(key=key, loss_W=loss, status=status if status in LOSS_STATUSES_WITH_VALUE else "experimental",
                    status_reason=reason or None, method=method,
                    components_W=_split(loss, components), locations_W=_split(loss, locations))


def _copper(key: str, loss: float, winding: WindingResistance | Mapping[str, Any] | None) -> LossPart:
    # A record saved before windings had a status, and no record at all, are not qualified.
    record = winding.model_dump(include={"status", "status_reason"}, exclude_unset=True) if isinstance(winding, WindingResistance) else winding or {}
    known = record.get("status") in ("qualified", "experimental")
    return LossPart(key=key, loss_W=loss, components_W={"dc": loss}, method=COPPER_METHOD,
                    status=record["status"] if known else "experimental",
                    status_reason=record.get("status_reason") or (None if known else PHASE_RESISTANCE_UNRECORDED_STATUS_REASON))


def _not_calculated(key: str, reason: str) -> LossPart:
    return LossPart(key=key, status="not_calculated", status_reason=reason)


def _mechanical(loss: float, note: str | None) -> LossPart:
    # A saved run records 0 W both for "none entered" and for an entered zero, and neither adds a loss.
    if loss <= 0 and not note:
        return LossPart(key="mechanical", status="not_entered", status_reason=MECHANICAL_NOT_ENTERED_REASON)
    return LossPart(key="mechanical", loss_W=loss, status="entered", status_reason=note or mechanical_loss_note(None, None))
