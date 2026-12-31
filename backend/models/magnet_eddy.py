"""Eddy-current loss of the magnets over one mechanical turn."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

MAGNET_EDDY_METHOD = "magnet_vector_potential_harmonic/v1"


class MagnetEddyLoss(BaseModel):
    """Loss of the currents induced in the magnets; a missing value never means zero."""

    status: Literal["qualified", "experimental", "unavailable"]
    status_reason: str = Field(min_length=1)
    method: Literal["magnet_vector_potential_harmonic/v1"] = MAGNET_EDDY_METHOD
    magnet_loss_W: Optional[float] = Field(default=None, ge=0, description="All magnets, corrected for the length of a piece")
    magnet_loss_2d_W: Optional[float] = Field(default=None, ge=0, description="The same without the length correction, as a 2D reference gives it")
    length_factor: Optional[float] = Field(default=None, gt=0, le=1)
    loss_by_magnet_W: list[float] = Field(default_factory=list, description="Corrected loss of each magnet, in the order of the poles")
    resistivity_uohm_m: Optional[float] = Field(default=None, gt=0)
    resistivity_source: Optional[str] = None
    segments_across_width: Optional[int] = Field(default=None, ge=1)
    segments_along_stack: Optional[int] = Field(default=None, ge=1)
    piece_width_mm: Optional[float] = Field(default=None, gt=0)
    piece_length_mm: Optional[float] = Field(default=None, gt=0)
    speed_rpm: Optional[float] = Field(default=None, gt=0)
    samples_per_mechanical_turn: Optional[int] = Field(default=None, ge=8)
    main_order: Optional[int] = Field(default=None, ge=1, description="Mechanical order that carries the most loss")
    main_frequency_Hz: Optional[float] = Field(default=None, gt=0)
    piece_skin_depths: Optional[float] = Field(default=None, ge=0, description="Piece width over the skin depth at main_order")
    ignored_field_error_pct: Optional[float] = Field(
        default=None, ge=0,
        description="Estimate of up to how much too high the loss reads without the eddy currents' own field. "
                    "An air gap in the way of their flux makes it less.")
    last_harmonics_share: Optional[float] = Field(
        default=None, ge=0, le=1, description="Share of the loss in the highest quarter of the harmonics; a large one means too few rotor positions")
    net_current_share: Optional[float] = Field(default=None, ge=0, description="Largest net current of a piece over the current in it; zero is exact")

    @model_validator(mode="after")
    def values_follow_status(self) -> "MagnetEddyLoss":
        values = (self.magnet_loss_W, self.magnet_loss_2d_W, self.length_factor)
        if self.status == "unavailable":
            if any(value is not None for value in values) or self.loss_by_magnet_W:
                raise ValueError("unavailable magnet loss must not carry values")
            return self
        if any(value is None for value in values):
            raise ValueError("magnet loss needs its value with and without the length correction")
        tolerance = 1e-9 * max(1.0, self.magnet_loss_W)
        if abs(self.magnet_loss_2d_W * self.length_factor - self.magnet_loss_W) > tolerance:
            raise ValueError("magnet_loss_W must equal magnet_loss_2d_W times length_factor")
        if self.loss_by_magnet_W and abs(sum(self.loss_by_magnet_W) - self.magnet_loss_W) > tolerance:
            raise ValueError("loss_by_magnet_W must add up to magnet_loss_W")
        return self
