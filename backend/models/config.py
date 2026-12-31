"""Data contracts for motor configuration. """

import math
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_serializer, model_validator

from backend.custom_materials import CustomSteel, is_custom_steel_id
from backend.models.performance import DriveControl, DriveLimits

RotorLayout = Literal["inner", "outer"]
PhaseConnection = Literal["wye", "delta"]

MIN_IPM_MAGNET_WIDTH_MM = 0.1
MIN_SPM_MAGNET_WIDTH_MM = 5.0
# The thinnest web of rotor steel between two inset magnets, measured at the magnet seat.
MIN_INSET_WEB_MM = 0.5
# The pinned SlotW11 reference has a 1.93 mm mouth. Editable designs keep
# the existing 2 mm limit in MotorConfig below.
MIN_STATOR_SLOT_OPENING_MM = 1.93
MIN_STATOR_TOOTH_WIDTH_MM = 2.0

# Outer rotors cover RC and drone outrunners, so the schema floors on the
# stator and rotor fields are theirs. MotorConfig re-applies these original
# inner-rotor floors, which leaves every inrunner limit unchanged.
INNER_LAYOUT_FLOORS_MM = {
    "stator": {
        "OD_mm": 30.0,
        "ID_mm": 20.0,
        "stack_length_mm": 10.0,
        "slot_opening_mm": MIN_STATOR_SLOT_OPENING_MM,
        "tooth_width_mm": MIN_STATOR_TOOTH_WIDTH_MM,
        "yoke_thickness_mm": 2.0,
    },
    "rotor": {"OD_mm": 15.0, "magnet_thickness_mm": 2.0},
}
OUTER_SPM_MIN_MAGNET_WIDTH_MM = 1.0


def _check_inner_layout_floors(section: str, model: BaseModel) -> None:
    for field, floor in INNER_LAYOUT_FLOORS_MM[section].items():
        value = getattr(model, field)
        if value < floor:
            raise ValueError(
                f"{section}.{field} must be at least {floor:g} mm for an inner-rotor (inrunner) design"
            )


class StatorConfig(BaseModel):
    """Stator geometry and properties."""

    OD_mm: float = Field(
        ..., ge=10, le=500,
        description="Outer diameter in mm; the air-gap face (tooth tips) of an outer-rotor stator",
    )
    ID_mm: float = Field(
        ..., ge=2, le=450,
        description="Inner diameter in mm: the bore of an inner-rotor stator, or the hub bore of an outer-rotor stator",
    )
    slot_shape: Literal["parallel_tooth", "constant_width_tooth", "parallel_slot", "round_bottom"] = "parallel_tooth"
    slot_width_mm: float | None = Field(None, gt=0)
    slot_bottom_radius_mm: float | None = Field(None, gt=0)

    @model_validator(mode="after")
    def check_slot_shape(self):
        from backend.geometry_shapes import require_enabled

        require_enabled(self.slot_shape)
        if self.slot_shape not in ("parallel_slot", "round_bottom") and self.slot_width_mm is not None:
            raise ValueError("Only parallel_slot and round_bottom use slot_width_mm.")
        if self.slot_shape != "round_bottom" and self.slot_bottom_radius_mm is not None:
            raise ValueError("Only round_bottom uses slot_bottom_radius_mm.")
        if self.slot_shape == "parallel_slot" and self.slot_width_mm is None:
            raise ValueError("Parallel slots require slot_width_mm.")
        return self

    @model_serializer(mode="wrap")
    def omit_default_shape(self, handler):
        data = handler(self)
        if self.slot_shape == "parallel_tooth":
            data.pop("slot_shape", None)
        for key in ("slot_width_mm", "slot_bottom_radius_mm"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    slot_count: int = Field(..., ge=6, le=96, description="Number of slots")
    stack_length_mm: float = Field(..., ge=2, le=300, description="Stack length in mm")
    slot_opening_mm: float = Field(
        ...,
        ge=0.5,
        le=50,
        description="Slot opening width at the air-gap face in mm",
    )
    # Schema v3 made this the physical tooth width at the yoke-side slot body
    # instead of a bore-pitch offset, so the same motor now stores a larger number
    # and the old le=50 became too tight: a 6-slot 50kW design migrates from 30mm
    # to 63.5mm. The widest tooth the other bounds can produce is the slot-body
    # pitch at OD 500 / ID 20 / 6 slots, about 260mm. Overlap is enforced properly
    # by validate_geometry's tooth-vs-slot-body-pitch check; this is only a sanity
    # range.
    tooth_width_mm: float = Field(
        ...,
        ge=0.5,
        le=260,
        description="Tooth width at the slot body beside the yoke, in mm",
    )
    yoke_thickness_mm: float = Field(..., ge=0.5, le=100, description="Yoke thickness in mm")
    tooth_shoe_enabled: bool = Field(
        default=False, description="Add a widened shoe (tooth tip) at the stator bore."
    )
    tooth_shoe_height_mm: float = Field(
        default=1.5,
        ge=0.5,
        le=10.0,
        description="Radial thickness of the stator tooth shoe at the bore (mm).",
    )
    tooth_shoe_overhang_mm: float = Field(
        default=1.5,
        ge=0.0,
        le=15.0,
        description="Extra arc width per side of the shoe tip beyond the tooth body (mm).",
    )
    @field_validator("ID_mm")
    @classmethod
    def id_must_be_less_than_od(cls, v, info):
        """ID must be less than OD."""
        if info.data and "OD_mm" in info.data and v >= info.data["OD_mm"]:
            raise ValueError("ID_mm must be less than OD_mm")
        return v

    @model_validator(mode="after")
    def tooth_shoe_must_fit_slot_pitch(self):
        """When the shoe is enabled, the flare must fit the slot mouth.

        The bore-side tooth body already spans ``slot_pitch - slot_opening``
        at the bore (the slot opening is the remaining gap between adjacent
        teeth). The shoe adds ``tooth_shoe_overhang_mm`` per side, so the
        post-shoe mouth becomes ``slot_opening_mm - 2*overhang_mm``.
        Requiring this to stay positive keeps adjacent shoe tips from
        colliding and mirrors the hard geometry limit in
        ``_tooth_shoe_half_angles``.
        """
        if not self.tooth_shoe_enabled:
            return self
        if 2.0 * self.tooth_shoe_overhang_mm >= self.slot_opening_mm:
            raise ValueError(
                "tooth shoe overhang is too large for the slot opening: "
                f"2*overhang ({2.0 * self.tooth_shoe_overhang_mm:g} mm) must be "
                f"less than slot_opening_mm ({self.slot_opening_mm:g} mm) so the "
                "post-shoe slot mouth stays positive"
            )
        return self


class RotorConfig(BaseModel):
    """Rotor geometry and magnet properties."""

    OD_mm: float = Field(..., ge=10, le=450, description="Outer diameter in mm")
    ID_mm: Optional[float] = Field(
        default=None,
        ge=0,
        le=440,
        description=(
            "Inner diameter in mm: the optional shaft bore of an inner rotor, "
            "or the magnet seat (back-iron inner face) of an outer rotor"
        ),
    )
    magnet_shape: Literal["arc", "bread_loaf", "rectangular"] = "arc"
    magnet_edge_thickness_mm: float | None = Field(None, gt=0)
    magnet_seat: Literal["flat", "round"] | None = None
    magnet_mounting: Literal["surface", "inset"] = Field(
        default="surface",
        description=(
            "How surface magnets sit on the rotor. surface: air between neighbouring magnets. "
            "inset: rotor steel fills the space between them, out to the magnets' outer radius"
        ),
    )
    magnetization: Literal["parallel", "radial"] = Field(
        default="parallel",
        description=(
            "Direction of magnetization inside each surface magnet. parallel: one direction, along the "
            "magnet's own axis. radial: along the rotor radius at every point of the magnet"
        ),
    )

    @model_validator(mode="after")
    def check_magnet_shape(self):
        from backend.geometry_shapes import magnet_shape_id, require_enabled, require_experimental

        require_enabled(self.magnet_shape)
        if self.magnetization == "radial":
            if self.magnet_shape != "arc":
                raise ValueError("Radial magnetization is for arc magnets. Use magnet_shape arc with magnetization radial.")
            require_experimental("Radial magnetization")
        if self.magnet_mounting == "inset":
            if self.magnet_shape != "arc":
                raise ValueError("Inset magnets are arc magnets. Use magnet_shape arc with magnet_mounting inset.")
            require_enabled(magnet_shape_id(self))
        if self.magnet_shape == "arc" and self.magnet_seat is not None:
            raise ValueError("Arc magnets do not use magnet_seat.")
        if self.magnet_shape != "bread_loaf" and self.magnet_edge_thickness_mm is not None:
            raise ValueError("Only bread_loaf uses magnet_edge_thickness_mm.")
        return self

    @model_serializer(mode="wrap")
    def omit_default_shape(self, handler):
        data = handler(self)
        if self.magnet_shape == "arc":
            data.pop("magnet_shape", None)
        if self.magnet_mounting == "surface":
            data.pop("magnet_mounting", None)
        if self.magnetization == "parallel":
            data.pop("magnetization", None)
        for key in ("magnet_edge_thickness_mm", "magnet_seat", "magnet_segments_across_width", "magnet_segments_along_stack"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    magnet_segments_across_width: int | None = Field(
        default=None, ge=1, le=100,
        description="Insulated pieces each magnet is cut into across its width, for its eddy-current loss. Omit for one piece",
    )
    magnet_segments_along_stack: int | None = Field(
        default=None, ge=1, le=500,
        description="Insulated pieces each magnet is cut into along the stack, for its eddy-current loss. Omit for one piece",
    )
    magnet_thickness_mm: float = Field(..., ge=0.5, le=50, description="Magnet thickness in mm")
    magnet_width_mm: float = Field(
        ...,
        ge=MIN_IPM_MAGNET_WIDTH_MM,
        le=200,
        description=(
            "Magnet width in mm: straight tangential bar length for flat-buried IPM, "
            "arc length for arc SPM or block width for flat-backed SPM, or slab length for V-shape IPM"
        ),
    )
    pole_count: int = Field(..., ge=2, le=64, description="Number of poles")
    magnet_embrace: float = Field(
        default=0.8, ge=0, le=1, description="Magnet coverage fraction (0-1)"
    )
    bridge_thickness_mm: float = Field(
        default=1.5,
        ge=0,
        le=20,
        description=(
            "Minimum radial steel bridge from a straight flat-buried IPM pocket "
            "corner to the rotor outer surface in mm"
        ),
    )
    ipm_topology: Literal["flat_buried", "v_shape", "pyleecan_holem50", "spoke", "barrier"] = Field(
        default="flat_buried",
        description="IPM rotor pocket family. Pyleecan HoleM50 is available for the Prius benchmark fixture.",
    )
    flat_buried_magnet_shape: Literal["straight", "legacy_arc"] = Field(
        default="straight",
        description=(
            "Flat-buried magnet construction. New designs use straight rectangular bars; "
            "legacy_arc is retained only for migrated pre-v4 project compatibility."
        ),
    )
    side_bridge_thickness_mm: float = Field(
        default=1.2,
        ge=0,
        le=20,
        description=(
            "Minimum steel web between the magnet pockets of adjacent poles, "
            "for flat buried and V-shape IPM rotors"
        ),
    )
    pocket_clearance_mm: float = Field(
        default=0.25,
        ge=0,
        le=5,
        description="Nominal air/mechanical clearance around buried IPM magnets",
    )
    magnet_angle_deg: float = Field(
        default=0.0,
        ge=-60,
        le=60,
        description="Flat-pole pocket angular offset in degrees",
    )
    v_angle_deg: float = Field(
        default=60.0,
        ge=0,
        le=175,
        description="V-shape IPM included magnet angle in degrees",
    )
    v_depth_mm: float = Field(
        default=22.0,
        ge=0,
        le=200,
        description="Radial depth of the V-shape IPM apex from the rotor outer surface",
    )
    inner_web_thickness_mm: float = Field(
        default=8.0,
        ge=0,
        le=20,
        description="Steel web thickness between paired V-shape IPM magnets",
    )
    outer_bridge_thickness_mm: float = Field(
        default=1.5,
        ge=0,
        le=20,
        description="Steel bridge thickness from V-shape IPM magnet tips to the rotor surface",
    )
    holem50_w0_mm: float = Field(
        default=42.0,
        ge=0.0,
        le=200.0,
        description="Pyleecan HoleM50 W0 pocket width in mm",
    )
    holem50_w1_mm: float = Field(
        default=0.0,
        ge=0.0,
        le=200.0,
        description="Pyleecan HoleM50 W1 central opening width in mm",
    )
    holem50_w2_mm: float = Field(
        default=0.0,
        ge=0.0,
        le=200.0,
        description="Pyleecan HoleM50 W2 magnet offset width in mm",
    )
    holem50_w3_mm: float = Field(
        default=14.0,
        ge=0.0,
        le=200.0,
        description="Pyleecan HoleM50 W3 tangential bridge width in mm",
    )
    holem50_w4_mm: float = Field(
        default=18.9,
        ge=0.1,
        le=200.0,
        description="Pyleecan HoleM50 W4 magnet width in mm",
    )
    holem50_h0_mm: float = Field(
        default=10.96,
        ge=0.0,
        le=200.0,
        description="Pyleecan HoleM50 H0 pocket radial depth in mm",
    )
    holem50_h1_mm: float = Field(
        default=1.5,
        ge=0.0,
        le=20.0,
        description="Pyleecan HoleM50 H1 tangential bridge thickness in mm",
    )
    holem50_h2_mm: float = Field(
        default=1.0,
        ge=0.0,
        le=20.0,
        description="Pyleecan HoleM50 H2 magnet shoulder height in mm",
    )
    holem50_h3_mm: float = Field(
        default=6.5,
        ge=0.1,
        le=50.0,
        description="Pyleecan HoleM50 H3 magnet height in mm",
    )
    holem50_h4_mm: float = Field(
        default=0.0,
        ge=0.0,
        le=20.0,
        description="Pyleecan HoleM50 H4 radial bridge offset in mm",
    )
    flux_barrier_count: Optional[int] = Field(default=None, ge=0, le=8, description="[FUTURE]")
    barrier_widths_mm: Optional[list[float]] = Field(default=None, description="[FUTURE]")

    @field_validator("ID_mm")
    @classmethod
    def id_must_be_less_than_od(cls, v, info):
        """Rotor ID must be less than OD when provided."""
        if v is None:
            return v
        if info.data and "OD_mm" in info.data and v >= info.data["OD_mm"]:
            raise ValueError("ID_mm must be less than OD_mm")
        return v


class WireSpec(BaseModel):
    """Conductor of each turn, used for slot fill and phase resistance."""

    wire_bare_diameter_mm: float = Field(..., gt=0.05, le=10.0, description="Bare copper or aluminium diameter of one strand")
    strands_in_hand: int = Field(default=1, ge=1, le=200, description="Parallel strands wound together as one turn")
    insulation_build_mm: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Diametral increase from the enamel; omit to use the default for the wire size",
    )
    end_turn_extension_mm: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=200.0,
        description="Axial overhang of each end turn beyond the stack; omit to derive it from the coil span",
    )
    slot_fill_limit: Optional[float] = Field(
        default=None,
        gt=0.0,
        lt=1.0,
        description="Largest copper fill of the slot area that is accepted; omit for the default",
    )


class WindingConfig(BaseModel):
    """Winding configuration."""

    type: Literal["distributed", "concentrated"] = Field(
        default="distributed", description="Winding type"
    )
    turns_per_coil: int = Field(..., ge=1, le=500, description="Turns per coil")
    layers: int = Field(default=2, ge=1, le=2, description="Number of layers (1 or 2)")
    # The physical limit is that paths divide each phase's coils evenly, which
    # validate_geometry checks; this bound only caps the field (32 = the most coils
    # a phase can have at the 96-slot maximum). It used to be 6, which ruled out
    # real machines such as the 2005 Honda Accord's 8 parallel coils (#91).
    parallel_paths: int = Field(
        default=1, ge=1, le=32, description="Number of parallel paths"
    )
    coil_span: Optional[int] = Field(
        default=None,
        ge=1,
        le=96,
        description=(
            "Distributed-winding coil span in slots. Omit for full pitch (3q); "
            "short-pitch values are validated against the slot/pole combination."
        ),
    )
    wire: Optional[WireSpec] = Field(
        default=None,
        description="Conductor of each turn. Omit to keep the derived wire size of older designs.",
    )
    connection: PhaseConnection = Field(
        default="wye",
        description=(
            "How the three phase windings connect to the drive. Currents and voltages "
            "entered and solved are per winding; a delta's line current is √3 times its "
            "winding current and its line voltage equals the winding voltage."
        ),
    )

    @model_serializer(mode="wrap")
    def omit_wye_connection(self, handler):
        # Wye is the historical connection. Leaving it out keeps every existing
        # config dump, cache key and run record byte-identical.
        data = handler(self)
        if data.get("connection") == "wye":
            del data["connection"]
        return data


class MaterialsConfig(BaseModel):
    """Material selections."""

    stator_steel: str = Field(
        default="M350-50A", description="Bundled nonlinear electrical-steel model"
    )
    rotor_steel: str = Field(
        default="M350-50A", description="Bundled nonlinear electrical-steel model"
    )
    # Keep in sync with backend.material_catalog.MAGNET_PROPERTIES keys. Unknown
    # grades must 422 at config parse time — never crash post-solve demag.
    magnet_grade: Literal[
        "N35", "N42", "N48", "N52", "N38SH", "N48SH", "Ferrite_Y30", "Prius_2004_NdFeB", "ORNL_Prius_2004_NdFeB", "LRK_NdFeB_40MGOe",
        "Prius_Gen4_N40"
    ] = Field(default="N42", description="Magnet grade")
    conductor: Literal["copper", "aluminum"] = Field(
        default="copper", description="Conductor material"
    )
    custom_steels: dict[str, CustomSteel] = Field(default_factory=dict, max_length=16)
    magnet_resistivity_uohm_m: Optional[float] = Field(
        default=None, gt=0, le=1.0e12,
        description="Electrical resistivity of the magnets [µΩ·m], for their eddy-current loss. Omit for the grade's own value",
    )

    @model_serializer(mode="wrap")
    def omit_unset_resistivity(self, handler):
        # Designs without it keep their dump, cache keys and run records byte-identical.
        data = handler(self)
        if data.get("magnet_resistivity_uohm_m") is None:
            data.pop("magnet_resistivity_uohm_m", None)
        return data

    @model_validator(mode="after")
    def validate_steel_selections(self):
        for key, material in self.custom_steels.items():
            if key != material.id:
                raise ValueError("Custom steel key must match its content identity.")
        supported = {"M350-50A"}
        for grade in (self.stator_steel, self.rotor_steel):
            if grade not in supported and not (is_custom_steel_id(grade) and grade in self.custom_steels):
                raise ValueError("Steel selection requires a bundled grade or its embedded custom material definition.")
        return self


class SolveParams(BaseModel):
    """Electromagnetic simulation parameters."""

    solve_quality: Literal["quick", "standard", "fine", "custom"] = Field(
        default="standard",
        description=(
            "Solve quality preset controlling position count vs. speed tradeoff. "
            "'quick' (60° sweep, fastest), 'standard' (180° sweep, balanced), "
            "'fine' (360° sweep, publication quality), 'custom' (use rotor_step_deg directly)."
        ),
    )
    rotor_sweep_range_deg: float = Field(
        default=60, ge=1, le=360, description="Rotor sweep range in electrical degrees"
    )
    rotor_step_deg: float = Field(
        default=2.5, ge=0.5, le=30, description="Rotor step size in electrical degrees (used when solve_quality='custom')"
    )
    mesh_density: Literal["coarse", "normal", "fine", "very_fine"] = Field(
        default="normal",
        description=(
            "Mesh refinement level. 'very_fine' is intended for h-convergence "
            "studies with cogging spectral convergence and is significantly "
            "slower than 'fine'."
        ),
    )
    mesh_source: Literal["native"] = Field(
        default="native",
        description="Mesh the design itself. Imported meshes are not accepted.",
    )
    mesher: Literal["gmsh", "triangle", "magnetomesh"] = Field(
        default="magnetomesh",
        description=(
            "2D mesh generator. 'magnetomesh', the native Rust mesher, is used when none is named. "
            "The app and the Python client also use it for a design that names 'gmsh', and note that on the run; "
            "'triangle' is an experimental Triangle stator with a Gmsh rotor."
        ),
    )
    largest_element_mm: Optional[float] = Field(
        default=None,
        gt=0,
        description=(
            "Largest element MagnetoMesh may use, in millimetres. None keeps the "
            "mesh level's own size. The lessons set it, so that a field drawn on a "
            "coarse mesh stays smooth in the steel. It must be at least 1/400 of the "
            "motor's outside diameter, because a smaller one makes a mesh too large to solve."
        ),
    )
    corner_refinement: bool = Field(
        default=False,
        description=(
            "Enable adaptive Gmsh refinement near magnet corners and slot openings."
        ),
    )
    mesh_build: Literal["precise", "fast"] = Field(
        default="precise",
        description=(
            "How exactly Gmsh places nodes along curves. 'precise' integrates "
            "the mesh-size field to 1e-9, as the benchmark report measured; "
            "'fast' integrates it to 1e-6, about 4x faster per mesh with "
            "element counts within 1%, moving results at mesh-noise level."
        ),
    )
    symmetry: Literal["auto", "full"] = Field(
        default="full",
        description=(
            "How much of the motor is meshed and solved. 'auto' solves one "
            "repeating sector when the geometry and winding repeat around the "
            "circle, and the full circle otherwise; 'full' always solves the "
            "full circle."
        ),
    )
    slot_sidewall_refinement: bool = Field(
        default=False,
        description=(
            "Deprecated legacy Spade-only slot-mouth/slot-sidewall refinement "
            "toggle. Retained as a no-op so older saved projects can be read, "
            "but new native solves use Gmsh."
        ),
    )
    current_amplitude_A: float = Field(
        ..., ge=0.0, le=1000, description="Phase current magnitude in Amperes (0 allowed for no-load or cogging studies)"
    )
    current_amplitude_convention: Literal["peak", "rms", "plateau"] = Field(
        default="peak",
        description=(
            "Interpret current_amplitude_A as sine peak, sine RMS, or the "
            "conducting-phase plateau used by ideal six-step excitation"
        ),
    )
    current_angle_deg: float = Field(
        default=0,
        ge=-180,
        le=180,
        description=(
            "Current angle gamma in electrical degrees from the q-axis; "
            "positive advances toward flux weakening"
        ),
    )
    excitation_mode: Literal["sinusoidal", "ideal_six_step_120"] = Field(
        default="sinusoidal",
        description=(
            "Stator excitation profile. The absent/default value preserves "
            "the historical sinusoidal current synthesis."
        ),
    )
    commutation_advance_deg: float = Field(
        default=0.0,
        ge=-180.0,
        le=180.0,
        description=(
            "Ideal six-step commutation advance in public electrical degrees; "
            "positive advance moves transitions to smaller public rotor angles"
        ),
    )
    phase_connection: Literal["wye"] = Field(
        default="wye",
        description=(
            "Six-step terminal convention, wye only. The winding's own connection is "
            "winding.connection; six-step drive accepts wye windings only."
        ),
    )
    excitation_rotation_convention: Literal[
        "counterclockwise_positive_solver",
        "clockwise_positive_ui",
    ] = Field(
        default="counterclockwise_positive_solver",
        exclude=True,
        description=(
            "Internal adapter provenance for excitation angle mapping. Public "
            "projects use the default and the launch adapter sets the UI frame "
            "only on its solve copy."
        ),
    )
    rated_speed_rpm: int = Field(
        default=3000,
        ge=0,
        le=30000,
        description=(
            "Rated operating speed in RPM for back-EMF voltage scaling; "
            "0 selects a static locked-rotor torque solve"
        ),
    )
    magnet_temperature_C: Optional[float] = Field(
        default=None,
        ge=-50.0,
        le=300.0,
        description=(
            "Manual magnet temperature [C] for demagnetization Br(T)/Hc(T) "
            "derating. Omit to use the room-temperature catalog properties. "
            "This field is a manual input, not a solved thermal state."
        ),
    )
    winding_temperature_C: Optional[float] = Field(
        default=None,
        ge=-50.0,
        le=250.0,
        description=(
            "Manual winding temperature [C] for phase resistance and copper loss. "
            "Omit for 20 C. This field is a manual input, not a solved thermal state."
        ),
    )
    mechanical_loss_W: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0e6,
        description="Friction and windage loss [W] included in efficiency. Omit for 0.",
    )
    mechanical_reference_speed_rpm: Optional[float] = Field(
        default=None, gt=0.0, le=1.0e5,
        description=(
            "Speed [rpm] at which mechanical_loss_W was entered, so the loss can follow speed. "
            "Set together with mechanical_air_drag_share. Omit both for the same loss at every speed."
        ),
    )
    mechanical_air_drag_share: Optional[float] = Field(
        default=None, ge=0.0, le=1.0,
        description=(
            "Share of mechanical_loss_W that is air drag at the reference speed, from 0 to 1. Air drag grows with "
            "speed cubed, and the rest, the bearings, with speed."
        ),
    )
    motor_input_dc_bus_V: Optional[float] = Field(
        default=None,
        ge=1.0,
        le=2000.0,
        description=(
            "Optional motor inverter DC-link voltage used for voltage-headroom "
            "reporting. This is the DC bus feeding the inverter, not phase RMS."
        ),
    )
    max_nonlinear_iterations: Optional[int] = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional native FEM nonlinear iteration cap override",
    )
    nonlinear_solver: Literal["picard", "newton"] = Field(
        default="newton",
        description=(
            "Native FEM nonlinear solve method. 'newton' (default) is the "
            "damped Newton method: it converges in far fewer iterations and "
            "falls back to Picard at any rotor position where it fails. "
            "'picard' is the fixed-point method, kept for comparison and "
            "for designs saved with it."
        ),
    )
    linear_solver_preconditioner: Literal["direct", "ic0", "jacobi"] = Field(
        default="direct",
        description=(
            "Native FEM linear solver. 'direct' (default) uses the faer "
            "sparse direct Cholesky with per-mesh cached symbolic "
            "factorization — benchmarked 8.3x over 'jacobi' and 5x over "
            "'ic0' on the 8p12s fine Gmsh sweep at exact-solver parity, "
            "with IC(0) PCG as transparent fallback. 'ic0' and 'jacobi' "
            "select the iterative PCG path with the respective "
            "preconditioner, kept for parity comparisons."
        ),
    )
    linear_steel_mu_rel: Optional[float] = Field(
        default=None,
        ge=1.0,
        le=10000.0,
        description=(
            "Diagnostic override: use fixed relative permeability for stator "
            "and rotor steel instead of nonlinear B-H iteration."
        ),
    )
    magneto2d_workers: Optional[int] = Field(
        default=None,
        ge=1,
        le=64,
        description=(
            "Native FEM rayon worker thread count for the rotor sweep. None "
            "(default) lets rayon pick the host's logical core count. Setting "
            "to 1 forces serial execution (matches the legacy --serial CLI "
            "flag) for A/B benchmarking. Setting to N pins the per-position "
            "parallel iterator to exactly N threads — useful when sharing the "
            "machine with FEMM workers or when isolating native-vs-FEMM wall-"
            "clock contributions in parity runs. Plumbed to the magneto2d "
            "subprocess via the COILEM_MAGNETO2D_WORKERS env var; per-position "
            "numerical output is invariant across pool sizes."
        ),
    )
    stream_noload_field_lines: Optional[bool] = Field(
        default=None,
        description=(
            "Optional live-preview/debug flag. When true, Native FEM includes "
            "no-load field-line frames in the solve stream for Back-EMF runs. "
            "Default/false keeps the SSE payload compact."
        ),
    )
    field_composition_source: Literal["resultant", "armature"] = Field(
        default="resultant",
        description=(
            "Source selection for an explicit field-composition solve. "
            "'resultant' uses permanent magnets and stator current; "
            "'armature' keeps magnet permeability and geometry but sets "
            "permanent-magnet remanence to zero."
        ),
    )
    rotor_rotation_model: Literal["fixed_mesh", "remesh_per_step"] = Field(
        default="fixed_mesh",
        description=(
            "How the magneto2d rotor rotates between sweep positions. "
            "'fixed_mesh' (default, back-compat) keeps a single mesh and "
            "re-tags magnet regions per step — fast but quantizes the "
            "rotor angle to element boundaries, producing staircase "
            "artifacts on 8p+ topologies. 'remesh_per_step' regenerates "
            "the mesh with the rotor baked at each angle — slower but "
            "continuous in θ; needed for accurate high-pole-count parity."
        ),
    )
    torque_method: Literal[
        "arkkio",
        "contour",
        "mst",
        "energy_fd",
        "coenergy_fd",
        "weighted_stress",
        "weighted_stress_centered",
    ] = Field(
        default="weighted_stress",
        description=(
            "Native FEM torque extractor for app-facing torque waveforms. "
            "The default weighted_stress method matches the frontend default and is "
            "mesh-density stable where contour under-reads on coarse meshes. "
            "QA no-load full-period sweeps use weighted_stress_centered; "
            "'weighted_stress_centered' otherwise falls back to Arkkio."
        ),
    )

    @model_serializer(mode="wrap")
    def omit_full_circle_symmetry(self, handler):
        # The full circle is what every earlier request solved. Leaving it out
        # keeps every existing config dump, cache key, request hash and run
        # record byte-identical.
        data = handler(self)
        if data.get("symmetry") == "full":
            del data["symmetry"]
        for key in ("mechanical_reference_speed_rpm", "mechanical_air_drag_share", "largest_element_mm"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    @model_validator(mode="after")
    def mechanical_speed_law_is_complete(self):
        if (self.mechanical_reference_speed_rpm is None) != (self.mechanical_air_drag_share is None):
            raise ValueError("Set mechanical_reference_speed_rpm and mechanical_air_drag_share together, or leave both out.")
        return self

    def effective_step_deg(self) -> float:
        """Return the rotor step in electrical degrees based on solve_quality preset.

        Native (magneto2d) step presets. These pair with
        :meth:`effective_native_loaded_sweep_range_deg`: quick and fine keep
        the 2× nested relationship with FEMM, while standard uses a shorter
        180° span to keep live solves interactive.

        Position counts per tier (range / step):
        - quick:    60° /  3.75° → 17 positions  (≈2× FEMM quick @ 9)
        - standard: 180° / 7.5°  → 25 positions  (interactive balanced tier)
        - fine:     360° / 3.75° → 96 positions  (full-cycle signoff tier)
        - custom:   honor rotor_step_deg directly
        """
        preset_steps = {
            "quick": 3.75,
            "standard": 7.5,
            "fine": 3.75,
        }
        return preset_steps.get(self.solve_quality, self.rotor_step_deg)

    def effective_native_loaded_sweep_range_deg(self) -> float:
        """Return the native-FEM sweep range in electrical degrees.

        Uses app-facing tiers for interactive Native FEM work before
        analysis-specific promotion. Native keeps the 2× dense step at each
        tier, but the balanced ``standard`` tier starts at 180° so torque-only
        live solves stay usable. The Magneto2D adapter promotes standard
        Back-EMF and THD runs to 360° when a full waveform is required.

        Policy:
        - quick: 60° partial sweep (fast UX iteration; matches FEMM quick)
        - standard: 180° half-cycle sweep (balanced UX iteration)
        - fine: full 360° cycle (trustworthy FFT bins / signoff)
        - custom: honor the explicit configured range
        """
        if self.solve_quality == "quick":
            return min(self.rotor_sweep_range_deg, 60.0)
        if self.solve_quality == "standard":
            return 360.0 if self.excitation_mode == "ideal_six_step_120" else 180.0
        if self.solve_quality == "fine":
            return 360.0
        return self.rotor_sweep_range_deg


class SolveOptionsConfig(BaseModel):
    """Selective solve phase flags — controls which analyses to run."""

    torque_sweep: bool = Field(default=True, description="Run loaded torque sweep")
    back_emf: bool = Field(default=True, description="Run no-load back-EMF sweep")
    flux_density: bool = Field(default=True, description="Extract flux density map")
    cogging_torque: bool = Field(default=False, description="Run zero-current cogging torque sweep")
    losses_efficiency: bool = Field(default=True, description="Compute operating-point losses and efficiency; requires a loaded field sweep")
    rotor_iron_loss: bool = Field(default=False, description="Opt in to full-motor rotor iron loss using 384 mechanical-turn poses plus closure")
    torque_speed_envelope: bool = Field(default=False, description="Run solver-derived torque-speed sweep")
    thd_analysis: bool = Field(
        default=False,
        description=(
            "Compute versioned Back-EMF harmonics from a periodic no-load "
            "flux-linkage DFT (requires at least 48 positions)"
        ),
    )

    @model_validator(mode="after")
    def rotor_loss_requires_loss_analysis(self):
        if self.rotor_iron_loss and not self.losses_efficiency:
            raise ValueError("rotor_iron_loss requires losses_efficiency")
        return self

    @model_serializer(mode="wrap")
    def omit_disabled_rotor_loss(self, handler):
        result = handler(self)
        if not self.rotor_iron_loss:
            result.pop("rotor_iron_loss", None)
        return result




class TorqueSpeedAnalysisConfig(BaseModel):
    preset: Literal["preview", "standard"] = "preview"
    limits: DriveLimits
    control: DriveControl = "mtpa"


class MotorConfig(BaseModel):
    """Complete motor configuration."""

    schema_version: str = Field(default="1.0", description="Schema version")
    geometry_reference: Optional[Literal["pyleecan_prius_2004", "lrk_12s14p", "prius_gen4_energies_2024"]] = Field(
        default=None, description="Pinned published geometry; its geometry, winding and materials are fixed"
    )
    reference_case: Optional[Literal["prius-2004-tutorial-bemf-v1", "prius-2004-loaded-torque-v1", "lrk-12s14p-fixed-current-v1"]] = None
    topology: Literal["IPM", "SPM"] = Field(default="IPM", description="Motor topology")
    # Declared before stator and rotor so their validators can read it.
    rotor_layout: RotorLayout = Field(
        default="inner",
        description="'inner': rotor inside the stator (inrunner); 'outer': rotor outside the stator (outrunner)",
    )
    stator: StatorConfig = Field(..., description="Stator configuration")
    rotor: RotorConfig = Field(..., description="Rotor configuration")
    winding: WindingConfig = Field(..., description="Winding configuration")
    materials: MaterialsConfig = Field(..., description="Materials selection")
    solve_params: Optional[SolveParams] = Field(
        default=None, description="Solve parameters (required for /solve, optional for /preview)"
    )
    solve_options: Optional[SolveOptionsConfig] = Field(
        default=None, description="Selective solve phase flags (default: all enabled except cogging)"
    )
    torque_speed_analysis: TorqueSpeedAnalysisConfig | None = None

    @model_validator(mode="after")
    def check_triangle_support(self):
        params = self.solve_params
        if params and params.mesher == "triangle" and (
            self.topology != "SPM" or self.geometry_reference or params.symmetry != "full"
            or params.rotor_rotation_model != "remesh_per_step"
        ):
            raise ValueError("Triangle requires a generated full-circle SPM design with remesh_per_step.")
        return self

    @model_validator(mode="after")
    def largest_element_must_be_solvable(self):
        """1/400 of the diameter gives about 300,000 triangles. Halving the size makes four times as many."""
        size = self.solve_params.largest_element_mm if self.solve_params else None
        smallest = max(self.stator.OD_mm, self.rotor.OD_mm) / 400
        if size is not None and size < smallest:
            raise ValueError(
                f"solve_params.largest_element_mm must be at least {smallest:.3g} mm for this motor, "
                "1/400 of its outside diameter"
            )
        return self

    @field_validator("schema_version")
    @classmethod
    def schema_version_must_be_1_0(cls, v):
        """Schema version must be 1.0."""
        if v != "1.0":
            raise ValueError("schema_version must be '1.0'")
        return v

    @field_validator("stator")
    @classmethod
    def inner_stator_keeps_its_floors(cls, v, info):
        if info.data and info.data.get("rotor_layout", "inner") == "inner":
            _check_inner_layout_floors("stator", v)
        return v

    @field_validator("rotor")
    @classmethod
    def rotor_must_fit_in_stator(cls, v, info):
        """An inner rotor fits the stator bore; an outer rotor's magnets clear the stator OD."""
        if not info.data:
            return v
        if info.data.get("rotor_layout", "inner") == "outer":
            if v.ID_mm is None:
                raise ValueError("An outer rotor requires rotor.ID_mm, the magnet seat diameter")
            magnet_face_mm = v.ID_mm - 2.0 * v.magnet_thickness_mm
            if "stator" in info.data and magnet_face_mm <= info.data["stator"].OD_mm:
                raise ValueError(
                    f"Outer-rotor magnet face ({magnet_face_mm:g}mm, rotor ID minus two magnet "
                    f"thicknesses) must be larger than stator OD ({info.data['stator'].OD_mm}mm)"
                )
            return v
        _check_inner_layout_floors("rotor", v)
        if "stator" in info.data and v.OD_mm >= info.data["stator"].ID_mm:
            raise ValueError(
                f"Rotor OD ({v.OD_mm}mm) must be less than stator ID "
                f"({info.data['stator'].ID_mm}mm)"
            )
        return v

    @model_validator(mode="after")
    def magnet_width_must_match_topology(self):
        """Keep SPM surface magnets at the legacy floor while allowing narrow IPM slabs."""
        floor = OUTER_SPM_MIN_MAGNET_WIDTH_MM if self.rotor_layout == "outer" else MIN_SPM_MAGNET_WIDTH_MM
        if self.topology == "SPM" and self.rotor.magnet_width_mm < floor:
            raise ValueError(
                "rotor.magnet_width_mm must be at least "
                f"{floor:g} mm for SPM surface magnets"
            )
        return self

    @field_validator("stator", mode="before")
    @classmethod
    def derive_parallel_dimensions(cls, value, info):
        """Project a constant chord into the arc widths used by legacy consumers."""
        parallel = ("parallel_slot", "constant_width_tooth", "round_bottom")
        if isinstance(value, StatorConfig) and value.slot_shape in parallel:
            value = value.model_dump()
        if not isinstance(value, dict) or value.get("slot_shape") not in parallel:
            return value
        from backend.geometry_shapes import require_enabled

        require_enabled(value["slot_shape"])
        if value["slot_shape"] == "round_bottom" and value.get("slot_width_mm") is None:
            # Tapered round bottoms store two independent dimensions instead.
            return value
        tooth = value["slot_shape"] == "constant_width_tooth"
        outer = info.data.get("rotor_layout") == "outer"
        try:
            width = float(value["tooth_width_mm" if tooth else "slot_width_mm"])
            pitch = math.tau / float(value["slot_count"])
            bore = float(value["OD_mm" if outer else "ID_mm"]) / 2
            back = float(value["ID_mm" if outer else "OD_mm"]) / 2
            back += (1 if outer else -1) * float(value["yoke_thickness_mm"])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            if tooth:
                raise ValueError("Parallel teeth require tooth_width_mm and valid stator dimensions.") from None
            raise ValueError("Parallel slots require slot_width_mm and valid stator dimensions.") from None
        minimum = 0.5 if outer else 2.0
        r = min(bore, back)
        if r <= 0 or pitch * r < minimum:
            raise ValueError("Increase the stator diameter or reduce slot count to leave room for teeth.")
        limit = 2 * r * math.sin((pitch - minimum / r) / 2)
        if tooth:
            if not minimum <= width <= limit:
                raise ValueError(f"Tooth width must be between {minimum:g} and {limit:.6g} mm "
                                 f"to leave at least {minimum:g} mm of slot.")
            opening = bore * (pitch - 2 * math.asin(width / (2 * bore)))
            return {**value, "slot_opening_mm": max(minimum, opening)}
        if not minimum <= width <= limit:
            raise ValueError(f"Slot width must be between {minimum:g} and {limit:.6g} mm "
                             f"to leave at least {minimum:g} mm of tooth.")
        return {**value, "slot_opening_mm": 2 * bore * math.asin(width / (2 * bore)),
                "tooth_width_mm": max(minimum, back * (pitch - 2 * math.asin(width / (2 * back))))}

    @model_validator(mode="after")
    def slot_shape_must_fit(self):
        if self.stator.slot_shape == "parallel_tooth":
            return self
        if self.geometry_reference or self.rotor.ipm_topology == "pyleecan_holem50":
            raise ValueError("Experimental slots require a parametric stator, excluding imported geometry and HoleM50.")
        st = self.stator
        depth = (st.OD_mm - st.ID_mm) / 2 - st.yoke_thickness_mm
        if depth <= 1 or (st.tooth_shoe_enabled and st.tooth_shoe_height_mm >= depth):
            raise ValueError(f"Slot depth must exceed 1 mm and shoe height must be below {depth:g} mm.")
        if st.slot_shape == "constant_width_tooth" and st.tooth_shoe_enabled:
            bore = (st.OD_mm if self.rotor_layout == "outer" else st.ID_mm) / 2
            shoulder = bore + (-1 if self.rotor_layout == "outer" else 1) * st.tooth_shoe_height_mm
            limit = shoulder * (math.pi / st.slot_count - math.asin(st.tooth_width_mm / (2 * shoulder)))
            if st.tooth_shoe_overhang_mm >= limit:
                raise ValueError(f"Reduce shoe overhang below {limit:.6g} mm to keep the slot open.")
        if st.slot_shape == "round_bottom":
            from backend.geometry_ir_builders import rounded_slot_wall
            from backend.geometry_ir_from_config import slot_spec_from_config

            rounded_slot_wall(slot_spec_from_config(self), math.tau / st.slot_count)
        return self

    @model_validator(mode="after")
    def surface_shape_must_fit(self):
        if self.rotor.magnet_shape == "arc":
            return self
        from backend.geometry_shapes import profile_for

        if self.geometry_reference or self.topology != "SPM" or self.rotor.ipm_topology == "pyleecan_holem50":
            raise ValueError("Flat-backed magnets require a parametric SPM design, excluding imported geometry and HoleM50.")
        profile = profile_for(self)
        if self.rotor_layout == "outer":
            gap = profile.envelope - self.stator.OD_mm / 2
            # 0.05 mm of it moves with the rotor (surface_profile), and the rest has to hold the air-gap mesh.
            limit = 0.15
        else:
            shaft = self.rotor.ID_mm / 2 if self.rotor.ID_mm is not None else self.rotor.OD_mm * 0.1
            if profile.back <= shaft + 1:
                raise ValueError(f"Magnet seat cuts through rotor iron or shaft. Seat radius must exceed {shaft + 1:g} mm.")
            gap = self.stator.ID_mm / 2 - profile.envelope
            limit = 0.3
        if gap < limit - 1e-9:
            raise ValueError(f"Magnet face or corners enter the air gap. Leave at least {limit:g} mm, got {gap:g} mm.")
        return self

    @model_validator(mode="after")
    def inset_magnets_must_fit(self):
        if self.rotor.magnet_mounting != "inset":
            return self
        if self.geometry_reference or self.topology != "SPM" or self.rotor_layout == "outer":
            raise ValueError("Inset magnets require a parametric inner-rotor SPM design.")
        # The web of steel between two magnets, at the seat where it is narrowest.
        seat = self.rotor.OD_mm / 2
        centre = seat + self.rotor.magnet_thickness_mm / 2
        web = seat * (math.tau / self.rotor.pole_count - self.rotor.magnet_width_mm / centre)
        if web < MIN_INSET_WEB_MM - 1e-9:
            raise ValueError(
                f"Inset magnets need at least {MIN_INSET_WEB_MM:g} mm of rotor steel between them, "
                f"got {max(web, 0.0):.3g} mm. Reduce magnet width."
            )
        return self

    @model_validator(mode="after")
    def radial_magnets_are_surface_magnets(self):
        if self.rotor.magnetization == "radial" and (self.geometry_reference or self.topology != "SPM"):
            raise ValueError("Radial magnetization requires a parametric SPM design with arc magnets.")
        return self

    @model_validator(mode="after")
    def outer_rotor_is_spm(self):
        if self.rotor_layout == "outer" and self.topology != "SPM":
            raise ValueError("Outer-rotor (outrunner) designs support SPM surface magnets only")
        return self

    @model_validator(mode="after")
    def drive_limits_follow_the_winding(self):
        # The design's winding decides what each winding sees of the drive's line limits.
        analysis = self.torque_speed_analysis
        if analysis is not None:
            analysis.limits = analysis.limits.for_connection(self.winding.connection)
        return self

    @model_serializer(mode="wrap")
    def omit_inner_rotor_layout(self, handler):
        # Inner is the historical layout. Leaving it out keeps every existing
        # config dump, cache key and run record byte-identical.
        data = handler(self)
        if data.get("rotor_layout") == "inner":
            del data["rotor_layout"]
        return data

    @model_validator(mode="after")
    def excitation_contract_must_be_supported(self):
        """Reject ambiguous current meanings and unsupported six-step lanes."""
        sp = self.solve_params
        if sp is None:
            return self
        if sp.excitation_mode == "ideal_six_step_120":
            if self.topology != "SPM":
                raise ValueError(
                    "ideal_six_step_120 excitation is supported only for SPM in the MVP"
                )
            if sp.current_amplitude_convention != "plateau":
                raise ValueError(
                    "ideal_six_step_120 requires current_amplitude_convention='plateau'; "
                    "RMS and sine-peak inputs are not accepted"
                )
            if self.winding.connection == "delta":
                # A delta's windings carry stepped (1/3, 2/3) currents under six-step
                # commutation, which the six-step sources do not synthesize yet.
                raise ValueError(
                    "Six-step drive supports wye windings only. Choose Sinusoidal drive, "
                    "or set Winding → Connection to Wye."
                )
        elif sp.current_amplitude_convention == "plateau":
            raise ValueError(
                "current_amplitude_convention='plateau' requires "
                "excitation_mode='ideal_six_step_120'"
            )
        return self

    @model_validator(mode="after")
    def magnet_temperature_requires_coefficients(self):
        if not self.geometry_reference and self.rotor_layout == "inner" and self.stator.slot_opening_mm < 2.0:
            raise ValueError("Editable designs require slot_opening_mm >= 2 mm")
        if self.solve_params is not None and self.solve_params.magnet_temperature_C is not None:
            if self.geometry_reference:
                from backend.reference_models import reference_model

                # The pinned reference keeps its published cases.
                reference = reference_model(self)
                if self.solve_params.magnet_temperature_C not in reference.magnet_temperatures_C:
                    temperatures = " or ".join(f"{value:g}" for value in reference.magnet_temperatures_C)
                    raise ValueError(f"The {reference.label} reference runs its magnets at {temperatures} °C only.")
            else:
                from backend.magnet_temperature import magnet_temperature_unavailable_reason

                reason = magnet_temperature_unavailable_reason(self.materials.magnet_grade, self.solve_params.magnet_temperature_C)
                if reason is not None:
                    raise ValueError(reason)
        if self.reference_case and not self.geometry_reference:
            raise ValueError("A reference case requires its pinned geometry reference")
        if self.geometry_reference:
            from backend.reference_models import reference_model

            reference_model(self).check_config(self)
        return self

