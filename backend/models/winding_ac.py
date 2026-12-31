"""AC loss of the winding inside the stack, and the slot field it is worked out from."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from .performance import _SUM_TOLERANCE_W, OutputStatus
from .slot_field import SlotFieldHarmonics

WINDING_AC_METHOD = "round_wire_uniform_field/v1"


class WindingAcLoss(BaseModel):
    """Skin and proximity loss of a round-wire winding inside the stack, on top of the DC copper loss."""

    status: OutputStatus
    status_reason: str = Field(min_length=1)
    method: Literal["round_wire_uniform_field/v1"] = WINDING_AC_METHOD
    winding_ac_loss_W: Optional[float] = Field(default=None, ge=0)
    winding_skin_loss_W: Optional[float] = Field(default=None, ge=0)
    winding_proximity_loss_W: Optional[float] = Field(default=None, ge=0)
    electrical_frequency_Hz: Optional[float] = Field(default=None, ge=0)
    winding_temperature_C: Optional[float] = None
    strand_diameter_mm: Optional[float] = Field(default=None, gt=0)
    strands_in_hand: Optional[int] = Field(default=None, ge=1)
    highest_order: Optional[int] = Field(
        default=None, ge=1, description="Highest electrical order used. Those above hold at most 1% of the proximity loss together and are left out")
    strand_skin_depths: Optional[float] = Field(default=None, ge=0, description="Strand diameter over the skin depth at highest_order")
    notes: list[str] = Field(default_factory=list)
    slot_field: Optional[SlotFieldHarmonics] = None

    @model_validator(mode="after")
    def values_follow_status(self) -> "WindingAcLoss":
        values = (self.winding_ac_loss_W, self.winding_skin_loss_W, self.winding_proximity_loss_W)
        if self.status == "unavailable":
            if any(value is not None for value in values):
                raise ValueError("unavailable AC winding loss must not carry values")
        elif any(value is None for value in values):
            raise ValueError("AC winding loss needs its total, skin and proximity loss")
        elif abs(self.winding_skin_loss_W + self.winding_proximity_loss_W - self.winding_ac_loss_W) > _SUM_TOLERANCE_W:
            raise ValueError("winding_skin_loss_W + winding_proximity_loss_W must equal winding_ac_loss_W")
        return self
