"""One set of part temperatures for a run: winding, magnets, stator and rotor.

Everything that depends on temperature takes it from this set: the winding
resistance and copper loss, and the magnets' remanence. The set either holds
what the user entered or what the thermal estimate settled at, and says which.

The solve reads temperatures from the design's solve settings, so a set is
used by writing it into a copy of the design (``apply_to``). A part nobody set
stays unset there: 20 °C values are used, and the design, its cache keys and
its results stay byte-identical.

The electrical-steel losses do not depend on temperature in coilEM: their
coefficients are fitted at room temperature. The stator and rotor temperatures
are carried for the record and change no result.

No range is checked here. The design's settings check what a user enters, and
the thermal estimate says when a temperature is beyond what it supports.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from backend.models import MotorConfig

UNSET_TEMPERATURE_C = 20.0


class PartTemperatures(BaseModel):
    """Temperature of each part in °C. None means it was not set, and 20 °C values are used."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    winding_C: Optional[float] = None
    magnets_C: Optional[float] = None
    stator_C: Optional[float] = Field(default=None, description="Hotter of teeth and yoke; for the record only")
    rotor_C: Optional[float] = Field(default=None, description="Rotor steel; for the record only")
    basis: Literal["entered", "running"] = Field(
        default="entered", description="entered: the user's values. running: where the thermal estimate settled")

    def used_C(self, part: Literal["winding", "magnets", "stator", "rotor"]) -> float:
        """The temperature the calculation uses for a part, with 20 °C for one that is not set."""

        value = getattr(self, f"{part}_C")
        return UNSET_TEMPERATURE_C if value is None else value

    @classmethod
    def from_config(cls, config: MotorConfig) -> PartTemperatures:
        """What the user entered under Operating point."""

        settings = config.solve_params
        if settings is None:
            return cls()
        return cls(winding_C=settings.winding_temperature_C, magnets_C=settings.magnet_temperature_C)

    @classmethod
    def from_thermal(cls, nodes: Mapping[str, Any]) -> PartTemperatures:
        """Where a thermal estimate settled, from its result nodes."""

        def at(name: str) -> float | None:
            node = nodes.get(name)
            return node.temperature_C if node is not None else None

        stator = [value for value in (at("teeth"), at("yoke")) if value is not None]
        return cls(winding_C=at("winding"), magnets_C=at("magnets"), stator_C=max(stator, default=None),
                   rotor_C=at("rotor"), basis="running")

    def apply_to(self, config: MotorConfig) -> MotorConfig:
        """The design with these winding and magnet temperatures. A part that is not set keeps the design's own value."""

        if config.solve_params is None:
            raise ValueError("Part temperatures need solve settings")
        update = {name: value for name, value in (("winding_temperature_C", self.winding_C),
                                                  ("magnet_temperature_C", self.magnets_C)) if value is not None}
        if not update:
            return config
        return config.model_copy(update={"solve_params": config.solve_params.model_copy(update=update)})
