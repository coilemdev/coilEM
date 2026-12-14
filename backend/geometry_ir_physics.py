"""Typed material, excitation and air-gap metadata for radial motor geometry."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from backend.models.config import RotorLayout

PhysicalMedium = Literal["steel", "magnet", "winding", "air"]


class GeometryIRPhysicsError(ValueError):
    """A region material, winding or excitation could not be resolved."""


AirRole = Literal[
    "airgap",
    "flux_barrier",
    "pocket_air",
    "interpole_air",
    "shaft",
    "slot_opening",
    "exterior",
]
MagnetizationKind = Literal["uniform", "radial"]
SteelRole = Literal["stator", "rotor", "shaft", "generic"]

PHYSICAL_MEDIA: tuple[PhysicalMedium, ...] = ("steel", "magnet", "winding", "air")
MEDIUM_TO_INDEX: dict[PhysicalMedium, int] = {
    "steel": 0,
    "magnet": 1,
    "winding": 2,
    "air": 3,
}

_WINDING_SOURCE_RE = re.compile(
    r"^winding:(?P<phase>[ABC]):(?P<direction>in|out):slot(?P<slot>\d+)(?::layer(?P<layer>\d+))?$"
)
_PM_SOURCE_RE = re.compile(r"^pm:(?P<polarity>[NS]):magnet(?P<index>\d+)$")


@dataclass(frozen=True)
class MagnetizationModel:
    """Exact magnetization vector field M(x, y) [Tesla] for a magnet region.

    All angles and coordinates are defined in the pose-0 rotor frame. Evaluating
    at ``rotor_angle_rad`` rigidly rotates both the magnet geometry and its
    magnetization vector field.
    """

    kind: MagnetizationKind
    br_t: float
    mu_r: float = 1.05
    angle_deg: float | None = None
    radial_sign: Literal[1, -1] | None = None
    origin_mm: tuple[float, float] = (0.0, 0.0)
    grade: str | None = None
    polarity: Literal["N", "S"] | None = None
    pole_index: int | None = None

    def __post_init__(self) -> None:
        if self.kind == "uniform":
            if self.angle_deg is None or not math.isfinite(self.angle_deg):
                raise GeometryIRPhysicsError("Uniform magnet needs a finite direction")
        elif self.kind != "radial" or self.radial_sign not in (-1, 1):
            raise GeometryIRPhysicsError("Expected a uniform or signed radial magnet")
        if not all(math.isfinite(v) and v > 0 for v in (self.br_t, self.mu_r)):
            raise GeometryIRPhysicsError("Magnet Br and recoil permeability must be positive")

    @classmethod
    def uniform(
        cls,
        *,
        angle_deg: float,
        br_t: float,
        mu_r: float = 1.05,
        grade: str | None = None,
        polarity: Literal["N", "S"] | None = None,
        pole_index: int | None = None,
    ) -> MagnetizationModel:
        return cls(
            kind="uniform",
            br_t=float(br_t),
            mu_r=float(mu_r),
            angle_deg=float(angle_deg),
            grade=grade,
            polarity=polarity,
            pole_index=pole_index,
        )

    @classmethod
    def radial(
        cls,
        *,
        sign: Literal[1, -1],
        br_t: float,
        mu_r: float = 1.05,
        origin_mm: tuple[float, float] = (0.0, 0.0),
        grade: str | None = None,
        polarity: Literal["N", "S"] | None = None,
        pole_index: int | None = None,
    ) -> MagnetizationModel:
        if sign not in (1, -1):
            raise ValueError(f"radial sign must be +1 or -1, got {sign}")
        return cls(
            kind="radial",
            br_t=float(br_t),
            mu_r=float(mu_r),
            radial_sign=sign,
            origin_mm=(float(origin_mm[0]), float(origin_mm[1])),
            grade=grade,
            polarity=polarity,
            pole_index=pole_index,
        )

    def evaluate_M_xy(
        self,
        x_mm: np.ndarray | float,
        y_mm: np.ndarray | float,
        *,
        rotor_angle_rad: float = 0.0,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return Cartesian magnetization ``(M_x, M_y)`` in Tesla at stator-frame points."""
        x = np.asarray(x_mm, dtype=np.float64)
        y = np.asarray(y_mm, dtype=np.float64)
        x, y = np.broadcast_arrays(x, y)

        if self.kind == "uniform":
            if self.angle_deg is None:
                raise ValueError("Uniform MagnetizationModel requires angle_deg")
            ang = math.radians(self.angle_deg) + rotor_angle_rad
            mx = np.full(x.shape, self.br_t * math.cos(ang), dtype=np.float64)
            my = np.full(y.shape, self.br_t * math.sin(ang), dtype=np.float64)
            return mx, my

        cos_r = math.cos(rotor_angle_rad)
        sin_r = math.sin(rotor_angle_rad)
        # Map stator-frame query point into pose-0 rotor frame
        xr = x * cos_r + y * sin_r
        yr = -x * sin_r + y * cos_r

        if self.kind == "radial":
            sign = float(self.radial_sign if self.radial_sign is not None else 1)
            dx = xr - self.origin_mm[0]
            dy = yr - self.origin_mm[1]
            norm = np.hypot(dx, dy)
            safe = np.where(norm > 1.0e-12, norm, 1.0)
            mx0 = np.where(norm > 1.0e-12, sign * self.br_t * dx / safe, 0.0)
            my0 = np.where(norm > 1.0e-12, sign * self.br_t * dy / safe, 0.0)
        else:
            raise ValueError(f"Unsupported MagnetizationModel kind: {self.kind!r}")

        # Rotate vector from pose-0 rotor frame back to stator frame
        mx = mx0 * cos_r - my0 * sin_r
        my = mx0 * sin_r + my0 * cos_r
        return mx, my

    def evaluate_M_polar(
        self,
        r_mm: np.ndarray | float,
        theta_rad: np.ndarray | float,
        *,
        rotor_angle_rad: float = 0.0,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return polar magnetization ``(M_r, M_theta)`` in Tesla at stator-frame ``(r, theta)``."""
        r = np.asarray(r_mm, dtype=np.float64)
        th = np.asarray(theta_rad, dtype=np.float64)
        r, th = np.broadcast_arrays(r, th)

        if self.kind == "uniform":
            if self.angle_deg is None:
                raise ValueError("Uniform MagnetizationModel requires angle_deg")
            ang = math.radians(self.angle_deg) + rotor_angle_rad
            diff = th - ang
            mr = self.br_t * np.cos(diff)
            mth = -self.br_t * np.sin(diff)
            return mr, mth

        if self.kind == "radial" and self.origin_mm == (0.0, 0.0):
            sign = float(self.radial_sign if self.radial_sign is not None else 1)
            mr = np.full(r.shape, sign * self.br_t, dtype=np.float64)
            mth = np.zeros(r.shape, dtype=np.float64)
            return mr, mth

        ct = np.cos(th)
        st = np.sin(th)
        mx, my = self.evaluate_M_xy(r * ct, r * st, rotor_angle_rad=rotor_angle_rad)
        mr = mx * ct + my * st
        mth = -mx * st + my * ct
        return mr, mth

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "kind": self.kind,
            "br_t": float(self.br_t),
            "mu_r": float(self.mu_r),
        }
        if self.angle_deg is not None:
            payload["angle_deg"] = float(self.angle_deg)
        if self.radial_sign is not None:
            payload["radial_sign"] = int(self.radial_sign)
        if self.origin_mm != (0.0, 0.0):
            payload["origin_mm"] = [float(self.origin_mm[0]), float(self.origin_mm[1])]
        if self.grade is not None:
            payload["grade"] = self.grade
        if self.polarity is not None:
            payload["polarity"] = self.polarity
        if self.pole_index is not None:
            payload["pole_index"] = int(self.pole_index)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MagnetizationModel:
        origin = data.get("origin_mm", (0.0, 0.0))
        return cls(
            kind=data["kind"],
            br_t=float(data["br_t"]),
            mu_r=float(data.get("mu_r", 1.05)),
            angle_deg=float(data["angle_deg"]) if data.get("angle_deg") is not None else None,
            radial_sign=int(data["radial_sign"]) if data.get("radial_sign") is not None else None,  # type: ignore[arg-type]
            origin_mm=(float(origin[0]), float(origin[1])),
            grade=data.get("grade"),
            polarity=data.get("polarity"),
            pole_index=int(data["pole_index"]) if data.get("pole_index") is not None else None,
        )


@dataclass(frozen=True)
class SteelMaterialSpec:
    """Nonlinear electrical steel identity for a steel region."""

    material_id: str
    role: SteelRole = "generic"
    bh_curve_sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "material_id": self.material_id,
            "role": self.role,
        }
        if self.bh_curve_sha256 is not None:
            payload["bh_curve_sha256"] = self.bh_curve_sha256
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SteelMaterialSpec:
        return cls(
            material_id=str(data["material_id"]),
            role=data.get("role", "generic"),
            bh_curve_sha256=data.get("bh_curve_sha256"),
        )


@dataclass(frozen=True)
class WindingRegionSpec:
    """Exact coil-side winding metadata for a SlotWinding region."""

    slot_index: int
    layer: int
    phase: Literal["A", "B", "C"]
    direction: Literal["in", "out"]
    turn_fraction: float = 1.0
    turns_per_coil: int | None = None
    parallel_paths: int = 1
    area_mm2: float = 0.0

    def current_density_a_per_m2(
        self,
        *,
        phase_current_a: float | None = None,
        slot_ampere_turns_a: float | None = None,
        turns_per_coil: int | None = None,
        parallel_paths: int | None = None,
        area_mm2: float | None = None,
    ) -> float:
        """Compute exact J_z [A/m^2] matching Gmsh/Magneto2D coil-side convention."""
        eff_area = self.area_mm2 if area_mm2 is None else float(area_mm2)
        if not math.isfinite(eff_area) or eff_area <= 0.0:
            raise GeometryIRPhysicsError("Winding needs a finite positive area")
        if slot_ampere_turns_a is not None:
            amp_turns = float(slot_ampere_turns_a)
        else:
            if phase_current_a is None:
                raise GeometryIRPhysicsError("No phase current or ampere-turns provided")
            turns = self.turns_per_coil if turns_per_coil is None else turns_per_coil
            if turns is None:
                raise ValueError(
                    "WindingRegionSpec.current_density_a_per_m2 requires turns_per_coil "
                    "on either WindingRegionSpec or ExcitationState"
                )
            paths = max(1, int(self.parallel_paths if parallel_paths is None else parallel_paths))
            amp_turns = float(turns) * float(phase_current_a) / paths
        from backend.gmsh_mesh_rotation import coil_side_current_density_a_per_m2

        return coil_side_current_density_a_per_m2(amp_turns, self.direction, self.turn_fraction, eff_area)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "slot_index": int(self.slot_index),
            "layer": int(self.layer),
            "phase": self.phase,
            "direction": self.direction,
            "turn_fraction": float(self.turn_fraction),
            "parallel_paths": int(self.parallel_paths),
            "area_mm2": float(self.area_mm2),
        }
        if self.turns_per_coil is not None:
            payload["turns_per_coil"] = int(self.turns_per_coil)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WindingRegionSpec:
        return cls(
            slot_index=int(data["slot_index"]),
            layer=int(data["layer"]),
            phase=data["phase"],
            direction=data["direction"],
            turn_fraction=float(data.get("turn_fraction", 1.0)),
            turns_per_coil=(
                int(data["turns_per_coil"]) if data.get("turns_per_coil") is not None else None
            ),
            parallel_paths=int(data.get("parallel_paths", 1)),
            area_mm2=float(data.get("area_mm2", 0.0)),
        )


@dataclass(frozen=True)
class AirgapSpec:
    """Explicit sliding airgap annulus bounds for both inner- and outer-rotor machines."""

    rotor_layout: RotorLayout
    r_inner_mm: float
    r_outer_mm: float
    r_rotor_mm: float
    r_stator_mm: float
    r_mid_mm: float

    @property
    def radial_thickness_mm(self) -> float:
        return self.r_outer_mm - self.r_inner_mm

    def to_dict(self) -> dict[str, Any]:
        return {
            "rotor_layout": self.rotor_layout,
            "r_inner_mm": float(self.r_inner_mm),
            "r_outer_mm": float(self.r_outer_mm),
            "r_rotor_mm": float(self.r_rotor_mm),
            "r_stator_mm": float(self.r_stator_mm),
            "r_mid_mm": float(self.r_mid_mm),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AirgapSpec:
        return cls(
            rotor_layout=data["rotor_layout"],
            r_inner_mm=float(data["r_inner_mm"]),
            r_outer_mm=float(data["r_outer_mm"]),
            r_rotor_mm=float(data["r_rotor_mm"]),
            r_stator_mm=float(data["r_stator_mm"]),
            r_mid_mm=float(data["r_mid_mm"]),
        )


@dataclass(frozen=True)
class ExcitationState:
    """Explicit phase currents, slot ampere-turns or signed coil-side sources."""

    phase_currents_a: tuple[float, float, float] | None = None
    phase_ampere_turns_a: dict[str, float] | None = None
    coil_side_ampere_turns_a: dict[tuple[int, int], float] | None = None
    turns_per_coil: int | None = None
    parallel_paths: int | None = None
    mode_label: str = "explicit"

    @classmethod
    def zero(cls) -> ExcitationState:
        return cls(phase_currents_a=(0.0, 0.0, 0.0), mode_label="no_load")

    @classmethod
    def from_phase_currents(
        cls,
        i_a: float,
        i_b: float,
        i_c: float,
        *,
        turns_per_coil: int | None = None,
        parallel_paths: int | None = None,
        mode_label: str = "phase_currents",
    ) -> ExcitationState:
        return cls(
            phase_currents_a=(float(i_a), float(i_b), float(i_c)),
            turns_per_coil=turns_per_coil,
            parallel_paths=parallel_paths,
            mode_label=mode_label,
        )

    @classmethod
    def from_motor_config(
        cls,
        config: Any,
        rotor_angle_mech_deg: float,
    ) -> ExcitationState:
        """Build an ExcitationState matching CoilEM's exact Gmsh/Magneto2D convention."""
        from backend.geometry_drawer import compute_3phase_slot_ampere_turns_for_rotor_elec

        pole_pairs = max(1, int(config.rotor.pole_count) // 2)
        rot_elec_deg = float(rotor_angle_mech_deg) * pole_pairs
        amp_turns = compute_3phase_slot_ampere_turns_for_rotor_elec(config, rot_elec_deg)
        mode = getattr(getattr(config, "solve_params", None), "excitation_mode", "sinusoidal")
        return cls(
            phase_ampere_turns_a={k: float(v) for k, v in amp_turns.items()},
            turns_per_coil=int(config.winding.turns_per_coil),
            parallel_paths=max(1, int(config.winding.parallel_paths)),
            mode_label=str(mode),
        )

    def current_density_for_winding(
        self,
        spec: WindingRegionSpec,
        *,
        area_mm2: float | None = None,
    ) -> float:
        """Return exact J_z [A/m^2] for a single SlotWinding region."""
        eff_area = spec.area_mm2 if area_mm2 is None else float(area_mm2)
        coil_side = f"slot {spec.slot_index} layer {spec.layer} (phase {spec.phase})"
        if not math.isfinite(eff_area) or eff_area <= 0.0:
            raise GeometryIRPhysicsError(
                f"Winding coil side {coil_side} has no positive area ({eff_area!r} mm^2)"
            )
        if self.coil_side_ampere_turns_a is not None:
            key = (spec.slot_index, spec.layer)
            if key in self.coil_side_ampere_turns_a:
                return float(self.coil_side_ampere_turns_a[key]) / eff_area * 1.0e6
        if self.phase_ampere_turns_a is not None:
            if spec.phase not in self.phase_ampere_turns_a:
                raise GeometryIRPhysicsError(
                    f"Excitation has no ampere-turns for phase {spec.phase!r} needed by coil side {coil_side}"
                )
            amp_turns = float(self.phase_ampere_turns_a[spec.phase])
            return spec.current_density_a_per_m2(
                slot_ampere_turns_a=amp_turns,
                area_mm2=eff_area,
            )
        if self.phase_currents_a is not None:
            idx = "ABC".index(spec.phase)
            return spec.current_density_a_per_m2(
                phase_current_a=self.phase_currents_a[idx],
                turns_per_coil=self.turns_per_coil,
                parallel_paths=self.parallel_paths,
                area_mm2=eff_area,
            )
        raise GeometryIRPhysicsError(
            f"Excitation carries no current for coil side {coil_side}; "
            "use ExcitationState.zero() for an explicit no-load state"
        )


def infer_physical_medium(kind: str, material_key: str) -> PhysicalMedium:
    """Resolve the canonical 4-class Maxwell physical medium from legacy region fields."""
    key_low = str(material_key or "").strip().lower()
    if kind == "Magnet" or key_low.startswith("magnet:"):
        return "magnet"
    if kind == "SlotWinding" or key_low.startswith("conductor:"):
        return "winding"
    if kind in {"StatorYoke", "StatorTooth", "RotorCore"}:
        return "steel"
    if kind == "Shaft":
        if key_low.startswith("steel:") or key_low.startswith("custom:"):
            return "steel"
        return "air"
    if kind in {"Airgap", "FluxBarrier", "MagnetPocketAir", "ExteriorAir"}:
        return "air"
    if key_low.startswith("steel:") or key_low.startswith("custom:"):
        return "steel"
    return "air"


def infer_air_role(region_id: str, kind: str, medium: PhysicalMedium) -> AirRole | None:
    """Resolve explicit air subtype tag so airgap is always distinct from flux barriers/pockets."""
    if medium != "air":
        return None
    if kind == "Airgap":
        return "airgap"
    if kind == "FluxBarrier":
        return "flux_barrier"
    if kind == "Shaft":
        return "shaft"
    if kind == "ExteriorAir":
        return "exterior"
    rid = region_id.lower()
    if "inter_pole" in rid or "interpole" in rid:
        return "interpole_air"
    if "slot_open" in rid or "slot_mouth" in rid:
        return "slot_opening"
    if "barrier" in rid:
        return "flux_barrier"
    if kind == "MagnetPocketAir" or "pocket" in rid:
        return "pocket_air"
    return "pocket_air"


def infer_steel_spec(
    kind: str,
    material_key: str,
    *,
    bh_curve_sha256: str | None = None,
) -> SteelMaterialSpec | None:
    """Parse a SteelMaterialSpec from a region's material_key when it is steel."""
    if infer_physical_medium(kind, material_key) != "steel":
        return None
    raw = str(material_key or "").strip()
    role: SteelRole = "generic"
    mat_id = raw
    if raw.startswith("steel:"):
        parts = raw.split(":", 2)
        if len(parts) == 3:
            if parts[1] in ("stator", "rotor", "shaft"):
                role = parts[1]  # type: ignore[assignment]
            mat_id = parts[2]
        elif len(parts) == 2:
            mat_id = parts[1]
    elif kind in {"StatorYoke", "StatorTooth"}:
        role = "stator"
    elif kind == "RotorCore":
        role = "rotor"
    elif kind == "Shaft":
        role = "shaft"
    return SteelMaterialSpec(
        material_id=mat_id,
        role=role,
        bh_curve_sha256=bh_curve_sha256,
    )


def infer_winding_spec(
    *,
    region_id: str,
    kind: str,
    source_group: str | None,
    area_mm2: float,
    winding_layers: int | None = None,
    turns_per_coil: int | None = None,
    parallel_paths: int = 1,
) -> WindingRegionSpec | None:
    """Resolve structured WindingRegionSpec from a legacy SlotWinding region."""
    if kind != "SlotWinding":
        return None
    match = _WINDING_SOURCE_RE.match(source_group or "")
    if not match:
        return None
    slot_idx = int(match.group("slot"))
    layer_str = match.group("layer")
    if layer_str is not None:
        layer = int(layer_str)
        layers_eff = max(layer, int(winding_layers or 2))
        turn_fraction = 1.0 / layers_eff
    else:
        layer = 1
        turn_fraction = 1.0
    return WindingRegionSpec(
        slot_index=slot_idx,
        layer=layer,
        phase=match.group("phase"),  # type: ignore[arg-type]
        direction=match.group("direction"),  # type: ignore[arg-type]
        turn_fraction=turn_fraction,
        turns_per_coil=turns_per_coil,
        parallel_paths=max(1, int(parallel_paths)),
        area_mm2=float(area_mm2),
    )


def magnet_grade_from_key(material_key: str) -> str | None:
    """The grade name in a ``magnet:<grade>`` material key, or None when empty."""
    raw = str(material_key or "").strip()
    grade = raw.split(":", 1)[1] if raw.startswith("magnet:") else raw
    return grade or None


def default_magnet_br_and_mur(material_key: str) -> tuple[str, float, float]:
    """Lookup nominal ``(grade, br_t, mu_r)`` for a catalogued magnet material key.

    An unknown grade is an error. A magnet that is not in the catalog must
    carry its own remanence and recoil permeability (``MagnetizationModel`` or
    the builders' ``br_t`` / ``mu_r``).
    """
    from backend.public_material_catalog import MAGNET_SOLVER_INPUTS

    grade = magnet_grade_from_key(material_key)
    entry = MAGNET_SOLVER_INPUTS.get(grade) if grade is not None else None
    if entry is None:
        raise GeometryIRPhysicsError(
            f"Unknown magnet grade {grade!r} (material key {material_key!r}); "
            f"known grades: {', '.join(sorted(MAGNET_SOLVER_INPUTS))}. "
            "Give br_t and mu_r explicitly for a magnet outside the catalog."
        )
    return grade, float(entry[1]), float(entry[2])


def infer_magnet_spec(
    *,
    kind: str,
    material_key: str,
    source_group: str | None,
    magnetization_xy: tuple[float, float] | None,
    br_t_override: float | None = None,
    mu_r_override: float | None = None,
) -> MagnetizationModel | None:
    """Resolve a MagnetizationModel from legacy GeometryIRRegion magnet fields."""
    if kind != "Magnet" or magnetization_xy is None:
        return None
    if br_t_override is not None and mu_r_override is not None:
        grade = magnet_grade_from_key(material_key)
        br_t, mu_r = float(br_t_override), float(mu_r_override)
    else:
        grade, br_default, mu_r_default = default_magnet_br_and_mur(material_key)
        br_t = float(br_default if br_t_override is None else br_t_override)
        mu_r = float(mu_r_default if mu_r_override is None else mu_r_override)
    polarity: Literal["N", "S"] | None = None
    pole_index: int | None = None
    pm_match = _PM_SOURCE_RE.match(source_group or "")
    if pm_match:
        polarity = pm_match.group("polarity")  # type: ignore[arg-type]
        pole_index = int(pm_match.group("index"))
    angle_deg = 0.0
    if magnetization_xy is not None:
        angle_deg = math.degrees(math.atan2(magnetization_xy[1], magnetization_xy[0])) % 360.0
    return MagnetizationModel.uniform(
        angle_deg=angle_deg,
        br_t=br_t,
        mu_r=mu_r,
        grade=grade,
        polarity=polarity,
        pole_index=pole_index,
    )
