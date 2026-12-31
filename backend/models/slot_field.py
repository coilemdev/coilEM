"""What the AC loss of a winding is worked out from: the field in the coil sides and the strands that lie in it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class SlotFieldHarmonics(BaseModel):
    """How strongly the field in the coil sides alternates, per electrical order.

    It does not depend on the wire, the speed or the winding temperature, so one
    solve gives the AC loss for any of them.
    """

    orders: list[int] = Field(min_length=1)
    mean_squared_peak_T2: list[float] = Field(description="Mean over the coil sides of the squared peak flux density at each order")
    positions: int = Field(ge=2, description="Rotor positions per electrical cycle, counting a mirrored half")

    @model_validator(mode="after")
    def one_value_per_order(self) -> "SlotFieldHarmonics":
        if len(self.orders) != len(self.mean_squared_peak_T2):
            raise ValueError("mean_squared_peak_T2 needs one value per order")
        if any(order < 1 for order in self.orders) or any(value < 0 for value in self.mean_squared_peak_T2):
            raise ValueError("orders start at 1 and squared fields are not negative")
        return self


class WindingStrands(BaseModel):
    """The strands of the whole winding inside the stack, at any temperature and current."""

    wire_source: Literal["specified", "derived"] = Field(description="derived: no wire was set, so the strand diameter is not known")
    strand_diameter_mm: float = Field(gt=0)
    count: int = Field(ge=1, description="Strands over all slots")
    length_mm: float = Field(gt=0, description="Of one strand inside the stack")
    sharing_current: int = Field(ge=1, description="Strands that share the phase current: parallel paths times strands in hand")
    resistivity_20C_ohm_m: float = Field(gt=0)
    temperature_coefficient_per_K: float = Field(gt=0)
