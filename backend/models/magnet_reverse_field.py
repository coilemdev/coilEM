"""How hard a run pushes its magnets backwards: the record a solve result carries."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from backend.models.performance import OutputStatus

# v1 took each magnet element alone, so its shares grew with the positions solved. v2 also combines equal magnets.
MAGNET_REVERSE_FIELD_METHOD = "linear_magnet_reverse_field/v2"


class ReverseFieldShare(BaseModel):
    threshold_kA_per_m: float = Field(gt=0)
    share_pct: float = Field(ge=0, le=100, description="Magnet volume whose reverse field is above the threshold")


class MagnetReverseFieldRecord(BaseModel):
    """The magnets' reverse field, max(0, -H . m), each spot at its highest value over the solved positions.

    Where the motor's symmetry is proven, a spot also counts at its highest value over all equal magnets. The shares and
    the 99th percentile then no longer depend on how much of a cycle was solved, only on how close the positions are.

    It gives no safe or unsafe verdict. The intrinsic coercivity stands beside it as context, not as a limit.
    """

    status: OutputStatus
    status_reason: str = Field(min_length=1)
    method: Literal["linear_magnet_reverse_field/v1", "linear_magnet_reverse_field/v2"] = MAGNET_REVERSE_FIELD_METHOD
    positions: Optional[int] = Field(default=None, ge=1, description="Rotor positions with current that were read")
    equal_magnets_combined: Optional[bool] = Field(
        default=None, description="Whether each spot counts at its highest value over all equal magnets, not only its own")
    volume_share_above: list[ReverseFieldShare] = Field(default_factory=list)
    reverse_field_p99_kA_per_m: Optional[float] = Field(
        default=None, ge=0, description="99% of the magnet volume stays at or below this reverse field")
    reverse_field_max_kA_per_m: Optional[float] = Field(
        default=None, ge=0, description="Highest single element. It sits at sharp magnet corners and changes with the mesh")
    magnet_grade: Optional[str] = None
    magnet_temperature_C: Optional[float] = None
    remanence_T: Optional[float] = Field(default=None, gt=0, description="Br the solve used, at the magnet temperature")
    intrinsic_coercivity_kA_per_m: Optional[float] = Field(
        default=None, gt=0, description="The grade's minimum HcJ at the magnet temperature")
    intrinsic_coercivity_reason: Optional[str] = Field(default=None, description="Why there is no intrinsic coercivity")

    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def values_follow_status(self) -> "MagnetReverseFieldRecord":
        values = (self.positions, self.reverse_field_p99_kA_per_m, self.reverse_field_max_kA_per_m, self.remanence_T)
        if self.status == "unavailable":
            if self.volume_share_above or any(value is not None for value in values):
                raise ValueError("an unavailable reverse field must not carry values")
        elif not self.volume_share_above or any(value is None for value in values):
            raise ValueError("a reverse field needs its shares, 99th percentile, maximum, positions and Br")
        elif (self.intrinsic_coercivity_kA_per_m is None) == (self.intrinsic_coercivity_reason is None):
            raise ValueError("a reverse field needs either the intrinsic coercivity or the reason why there is none")
        return self
