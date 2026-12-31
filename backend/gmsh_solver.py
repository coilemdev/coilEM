"""Gmsh-backed mesh preview and Magneto2D solve-mesh artifact generation."""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import re
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from backend import solve_profile
from backend.custom_materials import is_custom_steel_id
from backend.geometry_drawer import (
    MotorGeometry,
    compute_geometry,
)
from backend.geometry_ir import GeometryIRLoop
from backend.geometry_ir_motor import GeometryIR, GeometryIRRegion, build_geometry_ir
from backend.geometry_ir_physics import ExcitationState, MagnetizationModel
from backend.gmsh_mesh_rotation import meshed_region_areas_mm2
from backend.magnetomesh_native import build_mesh_artifact_native, generate_raw_mesh_native
from backend.magnetomesh_shim import active_magnetomesh_recorder, magnetomesh_recorder
from backend.magnetomesh_sizes import bulk_size_mm, gap_size_mm, size_fields
from backend.mesh_generator import is_magnetomesh_enabled
from backend.models import MotorConfig
from backend.reference_models import reference_model
from backend.resources import package_resource
from backend.rotor_layout import is_outer_rotor
from backend.rotor_motion_mesh import SlidingAirgapMesh
from backend.sector_geometry import (
    SECTOR_EDGE_TAG,
    SECTOR_SLOT_PITCH_TAG,
    SectorCurvePair,
    SectorIR,
    SectorUnsupportedError,
    build_sector_ir,
    detect_sector_symmetry,
    rotated_sector_ir,
)
from backend.solver_environment import ISOLATED_RUNTIME
from backend.topology_provenance import build_topology_provenance, uses_sliding_airgap

try:
    import gmsh  # type: ignore

    GMSH_AVAILABLE = True
    _GMSH_LOAD_ERROR: Exception | None = None
except Exception as exc:  # the package is missing, or on Linux a system library it loads
    gmsh = None  # type: ignore
    GMSH_AVAILABLE = False
    _GMSH_LOAD_ERROR = exc

# Every system library Gmsh loads beyond a minimal install (#77). The
# Debian/Ubuntu command is the README's; the bare-container acceptance job
# installs exactly it. The other lines name the packages for the same libraries.
LINUX_LIBRARIES_HELP = (
    "Install the libraries Gmsh needs, then start coilEM again:\n"
    "  Debian/Ubuntu: sudo apt-get install libglu1-mesa libgl1 libx11-6 libxcursor1 libxext6 libxfixes3 libxft2 "
    "libxinerama1 libxrender1 libfontconfig1 libgomp1\n"
    "  Fedora/RHEL:   sudo dnf install mesa-libGLU libglvnd-glx libX11 libXcursor libXext libXfixes libXft "
    "libXinerama libXrender fontconfig libgomp\n"
    "  Arch Linux:    sudo pacman -S glu libglvnd libx11 libxcursor libxext libxfixes libxft libxinerama libxrender "
    "fontconfig"
)


def gmsh_unavailable_message(error: Exception | None = None, *, platform: str = sys.platform) -> str:
    """Say that this run needs Gmsh, what is missing and how to install it. Names no local path."""

    error = error or _GMSH_LOAD_ERROR
    on_linux = platform.startswith("linux") and isinstance(error, OSError)
    library = re.search(r"\blib[\w.+-]*\.so[\w.]*(?=: cannot open)", str(error)) if on_linux else None
    if library:
        missing, help_text = f"could not load the system library {library[0]}", LINUX_LIBRARIES_HELP
    else:
        missing = "could not be loaded" + (f" ({type(error).__name__})" if error else "")
        help_text = "Reinstall coilEM, or run `python -m pip install gmsh` in its Python environment."
    return f"This run needs Gmsh, and Gmsh {missing}. Runs on MagnetoMesh, the usual mesher, do not need it.\n{help_text}"


class GmshUnavailableError(RuntimeError):
    """Raised when a run needs Gmsh and it cannot be loaded. Its text is ``gmsh_unavailable_message``."""


class GmshMeshQAError(ValueError):
    """Raised when a generated Gmsh solve mesh fails topology QA gates."""


class GmshMeshQualityError(GmshMeshQAError):
    """Raised when a triangle is too thin for the mesh to be used."""


#: The shortest arc a sector keeps between its cut and the next join of the shaft circle.
MIN_CUT_ARC_DEG = 1.0


_GMSH_API_LOCK = threading.Lock()

# At some rotor angles a magnet edge meets an air-gap corner, and the two computed
# points differ by under a billionth of a millimetre yet round to different keys.
# Gmsh merges such points itself; MagnetoMesh reads them as a gap in the outline,
# so its geometry always merges them while it is built.
_MAGNETOMESH_NEAR_POINT_MM = 1.0e-7


def _mesh_api() -> Any:
    """Return the active thread-local magnetomesh recorder, or the real gmsh API."""
    recorder = active_magnetomesh_recorder()
    return recorder if recorder is not None else gmsh


def initialize_gmsh() -> None:
    """Start the Gmsh API for one meshing session.

    Callers hold _GMSH_API_LOCK. Non-interruptible: Gmsh's default initializer
    installs a SIGINT handler, which Python allows only on the main thread, and
    meshing runs in FastAPI worker threads.
    """
    _ensure_gmsh_runtime_owner()
    _start_gmsh()


def _start_gmsh() -> None:
    """The one place Gmsh is started, so SIGPIPE is always put back afterwards."""
    gmsh.initialize(readConfigFiles=not ISOLATED_RUNTIME, interruptible=False)
    _ignore_sigpipe()


_GMSH_RUNTIME_OWNER_LOCK = threading.Lock()
_GMSH_RUNTIME_OWNER_STARTED = False


def _ensure_gmsh_runtime_owner() -> None:
    """Start Gmsh once on a thread that lives as long as the process.

    libgmsh's OpenMP runtime belongs to the first thread that starts Gmsh. If
    that thread exits, the next ``gmsh.initialize`` on any other thread
    segfaults inside the runtime. A solve that meshes on its own short-lived
    thread (the Halbach solve stream does) would otherwise take the whole
    server down on the following mesh. Callers hold _GMSH_API_LOCK, so nothing
    else is using Gmsh while the owner thread starts and stops it.
    """

    global _GMSH_RUNTIME_OWNER_STARTED
    with _GMSH_RUNTIME_OWNER_LOCK:
        if _GMSH_RUNTIME_OWNER_STARTED:
            return
        ready = threading.Event()
        failure: list[BaseException] = []

        def own_runtime() -> None:
            try:
                _start_gmsh()
                gmsh.finalize()
            except BaseException as exc:  # reported to the thread that asked
                failure.append(exc)
                return
            finally:
                ready.set()
            threading.Event().wait()  # park: this thread must outlive every mesh

        threading.Thread(target=own_runtime, name="gmsh-runtime-owner", daemon=True).start()
        ready.wait()
        if failure:
            # The owner thread has exited, so nothing holds the runtime. Leave
            # the latch clear: the next mesh tries again instead of running
            # without the guarantee.
            raise failure[0]
        _GMSH_RUNTIME_OWNER_STARTED = True


def _ignore_sigpipe() -> None:
    # libgmsh sets SIGPIPE back to the default action, which kills the process,
    # and gmsh.finalize() does not undo it. The launcher meshes in its own
    # process, so a solver pipe or client socket that closed during shutdown
    # would kill the server instead of raising BrokenPipeError. Restore what
    # CPython set at startup; signal.signal() is main-thread only, PyOS_setsig
    # is not.
    if not hasattr(signal, "SIGPIPE"):
        return
    setsig = ctypes.pythonapi.PyOS_setsig
    setsig.argtypes = [ctypes.c_int, ctypes.c_void_p]
    setsig.restype = ctypes.c_void_p
    setsig(signal.SIGPIPE, ctypes.c_void_p(1))  # SIG_IGN
_GMSH_MESH_PROFILE_CONFIG_PATH = package_resource("mesh_profiles", "gmsh_profiles.json")
_GMSH_MESH_PROFILE_CONFIG_REPO_PATH = "backend/mesh_profiles/gmsh_profiles.json"


_PREVIEW_TO_SOLVE_REGION = {
    "shaft": "RotorCore",
    "rotor_core": "RotorCore",
    "magnet": "Magnet",
    "inter_pole_gap": "Airgap",
    "airgap": "Airgap",
    "slot_winding": "SlotWinding",
    "stator_tooth": "StatorTooth",
    "stator_yoke": "StatorYoke",
    "flux_barrier": "FluxBarrier",
    "magnet_pocket_air": "MagnetPocketAir",
}

_IR_KIND_TO_PREVIEW_REGION = {
    "Shaft": "shaft",
    "RotorCore": "rotor_core",
    "Magnet": "magnet",
    "MagnetPocketAir": "magnet_pocket_air",
    "Airgap": "airgap",
    "FluxBarrier": "flux_barrier",
    "SlotWinding": "slot_winding",
    "StatorTooth": "stator_tooth",
    "StatorYoke": "stator_yoke",
}


def _preview_region_for_contract_entry(contract_entry: dict[str, Any]) -> str:
    """Map a physics-contract region to the browser mesh preview tag."""
    kind = str(contract_entry.get("kind") or "")
    base = _IR_KIND_TO_PREVIEW_REGION.get(kind, kind.lower() or "unknown")
    if kind != "Magnet":
        return base
    source = str(contract_entry.get("source_group") or "")
    parts = source.split(":")
    if len(parts) >= 2 and parts[0] == "pm":
        polarity = parts[1].strip().lower()
        if polarity in {"n", "s"}:
            return f"magnet_{polarity}"
    return base


@dataclass
class _GmshGeometryBuilder:
    base_lc_mm: float
    center_tag: int = field(init=False)
    points: dict[tuple[int, int], int] = field(default_factory=dict)
    point_sizes: dict[int, float] = field(default_factory=dict)
    points_by_feature: dict[str, set[int]] = field(default_factory=dict)
    lines: dict[tuple[int, int], int] = field(default_factory=dict)
    arcs: dict[tuple[int, int, int], int] = field(default_factory=dict)
    curves_by_feature: dict[str, set[int]] = field(default_factory=dict)
    magnet_edge_mm: float | None = None
    surfaces_by_region: dict[str, list[int]] = field(default_factory=dict)
    # Curves an IR segment tags A=0. Only outer-rotor IR tags them; inner
    # rotors keep the stator-OD radius rule.
    dirichlet_curves: set[int] = field(default_factory=set)
    # A sector is meshed from rounded coordinates, and an arc's end recomputed from
    # its radius and angle can then sit a nanometre from the same corner on the other
    # side of a key boundary: points this close to an existing one are that point.
    # Zero (the full motor) keeps exact key matching.
    near_point_tolerance_mm: float = 0.0
    point_xy: dict[int, tuple[float, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.center_tag = _mesh_api().model.geo.addPoint(0.0, 0.0, 0.0, self.base_lc_mm)

    def point(
        self,
        radius_mm: float,
        theta_rad: float,
        lc_mm: float | None = None,
        feature: str | None = None,
    ) -> int:
        x_mm = radius_mm * math.cos(theta_rad)
        y_mm = radius_mm * math.sin(theta_rad)
        key = (round(x_mm * 1.0e6), round(y_mm * 1.0e6))
        requested_lc_mm = lc_mm or self.base_lc_mm
        existing = self._existing_point(key, x_mm, y_mm)
        if existing is not None:
            self._set_point_size(existing, requested_lc_mm)
            self._register_point_feature(existing, feature)
            return existing
        tag = _mesh_api().model.geo.addPoint(x_mm, y_mm, 0.0, requested_lc_mm)
        self.points[key] = tag
        self.point_xy[tag] = (x_mm, y_mm)
        self._set_point_size(tag, requested_lc_mm)
        self._register_point_feature(tag, feature)
        return tag

    def cartesian_point(
        self,
        x_mm: float,
        y_mm: float,
        lc_mm: float | None = None,
        feature: str | None = None,
    ) -> int:
        key = (round(x_mm * 1.0e6), round(y_mm * 1.0e6))
        requested_lc_mm = lc_mm or self.base_lc_mm
        existing = self._existing_point(key, x_mm, y_mm)
        if existing is not None:
            self._set_point_size(existing, requested_lc_mm)
            self._register_point_feature(existing, feature)
            return existing
        tag = _mesh_api().model.geo.addPoint(x_mm, y_mm, 0.0, requested_lc_mm)
        self.points[key] = tag
        self.point_xy[tag] = (x_mm, y_mm)
        self._set_point_size(tag, requested_lc_mm)
        self._register_point_feature(tag, feature)
        return tag

    def _existing_point(self, key: tuple[int, int], x_mm: float, y_mm: float) -> int | None:
        existing = self.points.get(key)
        if existing is not None or self.near_point_tolerance_mm <= 0.0:
            return existing
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                tag = self.points.get((key[0] + dx, key[1] + dy))
                if tag is not None:
                    px, py = self.point_xy[tag]
                    if math.hypot(px - x_mm, py - y_mm) <= self.near_point_tolerance_mm:
                        return tag
        return None

    def line(self, start: int, end: int, feature: str | None = None) -> int:
        existing = self.lines.get((start, end))
        if existing is not None:
            self._register_curve_feature(existing, feature)
            return existing
        reverse = self.lines.get((end, start))
        if reverse is not None:
            self._register_curve_feature(reverse, feature)
            return -reverse
        tag = _mesh_api().model.geo.addLine(start, end)
        self.lines[(start, end)] = tag
        self._register_curve_feature(tag, feature)
        return tag

    def arc(self, radius_mm: float, theta_start: float, theta_end: float, feature: str | None = None) -> int:
        start = self.point(radius_mm, theta_start)
        end = self.point(radius_mm, theta_end)
        return self.circle_arc(start, self.center_tag, end, feature)

    def circle_arc(
        self,
        start: int,
        center: int,
        end: int,
        feature: str | None = None,
    ) -> int:
        key = (start, center, end)
        existing = self.arcs.get(key)
        if existing is not None:
            self._register_curve_feature(existing, feature)
            return existing
        reverse = self.arcs.get((end, center, start))
        if reverse is not None:
            self._register_curve_feature(reverse, feature)
            return -reverse
        tag = _mesh_api().model.geo.addCircleArc(start, center, end)
        self.arcs[key] = tag
        self._register_curve_feature(tag, feature)
        return tag

    def disk_sector(self, radius_mm: float, theta_start: float, theta_end: float, region: str) -> None:
        for a0, a1 in _split_interval(theta_start, theta_end):
            p_start = self.point(radius_mm, a0)
            p_end = self.point(radius_mm, a1)
            curves = [
                self.arc(radius_mm, a0, a1),
                self.line(p_end, self.center_tag),
                self.line(self.center_tag, p_start),
            ]
            self._add_surface(curves, region)

    def annular_sector(
        self,
        inner_radius_mm: float,
        outer_radius_mm: float,
        theta_start: float,
        theta_end: float,
        region: str,
        *,
        point_feature: str | None = None,
        point_lc_mm: float | None = None,
        inner_curve_feature: str | None = None,
        outer_curve_feature: str | None = None,
        radial_curve_feature: str | None = None,
    ) -> None:
        for a0, a1 in _split_interval(theta_start, theta_end):
            inner_start = self.point(inner_radius_mm, a0, point_lc_mm, point_feature)
            inner_end = self.point(inner_radius_mm, a1, point_lc_mm, point_feature)
            outer_start = self.point(outer_radius_mm, a0, point_lc_mm, point_feature)
            outer_end = self.point(outer_radius_mm, a1, point_lc_mm, point_feature)
            curves = [
                self.arc(outer_radius_mm, a0, a1, outer_curve_feature),
                self.line(outer_end, inner_end, radial_curve_feature),
                -self.arc(inner_radius_mm, a0, a1, inner_curve_feature),
                self.line(inner_start, outer_start, radial_curve_feature),
            ]
            self._add_surface(curves, region)

    def tapered_sector(
        self,
        inner_radius_mm: float,
        outer_radius_mm: float,
        inner_start: float,
        inner_end: float,
        outer_start: float,
        outer_end: float,
        region: str,
        *,
        point_feature: str | None = None,
        point_lc_mm: float | None = None,
        inner_curve_feature: str | None = None,
        outer_curve_feature: str | None = None,
        side_curve_feature: str | None = None,
    ) -> None:
        inner_end = _advance_after(inner_start, inner_end)
        outer_end = _advance_after(outer_start, outer_end)
        inner_start_point = self.point(inner_radius_mm, inner_start, point_lc_mm, point_feature)
        inner_end_point = self.point(inner_radius_mm, inner_end, point_lc_mm, point_feature)
        outer_start_point = self.point(outer_radius_mm, outer_start, point_lc_mm, point_feature)
        outer_end_point = self.point(outer_radius_mm, outer_end, point_lc_mm, point_feature)
        curves = [
            self.arc(outer_radius_mm, outer_start, outer_end, outer_curve_feature),
            self.line(outer_end_point, inner_end_point, side_curve_feature),
            -self.arc(inner_radius_mm, inner_start, inner_end, inner_curve_feature),
            self.line(inner_start_point, outer_start_point, side_curve_feature),
        ]
        self._add_surface(curves, region)

    def _add_surface(self, curves: list[int], region: str) -> None:
        api = _mesh_api()
        loop = api.model.geo.addCurveLoop(curves)
        surface = api.model.geo.addPlaneSurface([loop])
        self.surfaces_by_region.setdefault(region, []).append(surface)

    def apply_point_sizes(self) -> None:
        api = _mesh_api()
        for tag, lc_mm in self.point_sizes.items():
            api.model.geo.mesh.setSize([(0, tag)], lc_mm)

    def _set_point_size(self, tag: int, lc_mm: float) -> None:
        current = self.point_sizes.get(tag)
        self.point_sizes[tag] = lc_mm if current is None else min(current, lc_mm)

    def _register_point_feature(self, tag: int, feature: str | None) -> None:
        if feature:
            self.points_by_feature.setdefault(feature, set()).add(tag)

    def _register_curve_feature(self, tag: int, feature: str | None) -> None:
        if feature:
            self.curves_by_feature.setdefault(feature, set()).add(abs(tag))


# Gmsh places 1D nodes by integrating the mesh-size field along each curve to
# this precision. "precise" is Gmsh's default, 1e-9, which the benchmark report
# measured; it evaluates the four Threshold/Distance fields so often that 1D
# meshing takes ~2.3 s of an IPM mesh's ~2.6 s. "fast" builds that mesh in
# ~0.6 s with element counts within 1% (solve_params.mesh_build).
GMSH_LC_INTEGRATION_PRECISION = {"precise": 1e-9, "fast": 1e-6}


def _gmsh_lc_integration_precision(config: MotorConfig) -> float:
    mesh_build = getattr(config.solve_params, "mesh_build", "precise")
    return GMSH_LC_INTEGRATION_PRECISION[mesh_build]


# The rotor iron loss turn meshes the air gap, slot mouths and magnet corners at half
# the usual smallest size. The slot openings set the ripple the rotor sees, and the
# usual mesh overstates it, most on a large motor with many slots, so the rotor iron
# loss reads high. Torque and stator loss do not need it.
ROTOR_LOSS_FEATURE_SIZE_SCALE = 0.5


# Share of the circular gap, measured from the stator, that keeps the mesher's own cells.
SLIDING_STATOR_AIR_FRACTION = 0.5

# One template per mesher process. Access is serialized by _GMSH_API_LOCK.
_sliding_template: tuple[tuple[str, bool], SlidingAirgapMesh] | None = None


def _sliding_preview(config, geom, density, angle, start):
    global _sliding_template
    # Validate the requested pose and experimental gates on cache hits too.
    ir = build_geometry_ir(config, geom=geom, rotor_angle_deg=angle)
    issues = ir.validation_report().issues
    if issues:
        raise GmshMeshQAError("Geometry IR failed before sliding: " + "; ".join(issues))
    key = (config.model_dump_json(), _geometry_on_grid())
    if _sliding_template is None or _sliding_template[0] != key:
        # Slide only the rotor-side part of the gap. The tooth-tip corners are
        # singular in the air, and the mesher's graded cells around them must
        # stay: uniform strips reaching the bore are far coarser there.
        stator_r, rotor_r = ir.airgap_spec.r_stator_mm, ir.airgap_spec.r_rotor_mm
        split = stator_r + SLIDING_STATOR_AIR_FRACTION * (rotor_r - stator_r) if SLIDING_STATOR_AIR_FRACTION else None
        if config.solve_params.mesher == "triangle":
            from backend.triangle_stator import split_radius

            split = split_radius(ir.airgap_spec)
        base = _run_gmsh_ir_mesh_preview(
            config, geom=compute_geometry(config), density=density, rotor_angle_deg=0.0, start_time=start,
            airgap_split_radius_mm=split,
        )
        _sliding_template = (key, SlidingAirgapMesh(
            base["solve_mesh_artifact"], slots=config.stator.slot_count, poles=config.rotor.pole_count,
            stator_air_radius_mm=split,
        ))
    with solve_profile.span("mesh: connect sliding air gap"):
        artifact = _sliding_template[1].at_angle(config, angle)
    with solve_profile.span("mesh: mesh checks"):
        qa = _validate_gmsh_ir_solve_mesh_artifact(artifact, ir)
    return _ir_mesh_preview(config, artifact, qa, start)


def run_gmsh_mesh_preview(
    config: MotorConfig,
    *,
    rotor_angle_deg: float | None = None,
    rotor_loss_mesh: bool = False,
    magnetomesh_threads: int = 0,
) -> dict[str, Any]:
    """Generate a Gmsh mesh preview and embedded Magneto2D solve-mesh artifact.

    ``rotor_loss_mesh`` builds the mesh of the rotor iron loss turn
    (``ROTOR_LOSS_FEATURE_SIZE_SCALE``); SPM and IPM only.
    """

    use_magnetomesh = is_magnetomesh_enabled(config)
    if not use_magnetomesh and not GMSH_AVAILABLE:
        raise GmshUnavailableError(gmsh_unavailable_message())
    if config.solve_params is None:
        raise ValueError("Gmsh mesh preview requires solve_params")

    start = time.monotonic()
    geom = compute_geometry(config)
    _rotate_magnets_in_place(geom, math.radians(rotor_angle_deg or 0.0))
    density = config.solve_params.mesh_density or "normal"

    if str(config.topology).upper() in {"SPM", "IPM"}:
        if use_magnetomesh:
            # MagnetoMesh is completely thread-safe (per-call recorder, native Rust
            # cdylib releasing the GIL) — no _GMSH_API_LOCK needed.
            return _run_magnetomesh_ir_mesh_preview(
                config,
                geom=geom,
                density=density,
                rotor_angle_deg=rotor_angle_deg or 0.0,
                start_time=start,
                feature_size_scale=ROTOR_LOSS_FEATURE_SIZE_SCALE if rotor_loss_mesh else 1.0,
                threads=magnetomesh_threads,
            )
        # The Gmsh Python API owns process-global state and is not safe to
        # enter concurrently from FastAPI worker threads.
        with _GMSH_API_LOCK:
            if not rotor_loss_mesh and uses_sliding_airgap(config):
                return _sliding_preview(config, geom, density, rotor_angle_deg or 0.0, start)
            return _run_gmsh_ir_mesh_preview(
                config,
                geom=geom,
                density=density,
                rotor_angle_deg=rotor_angle_deg or 0.0,
                start_time=start,
                feature_size_scale=ROTOR_LOSS_FEATURE_SIZE_SCALE if rotor_loss_mesh else 1.0,
            )
    if rotor_loss_mesh:
        raise ValueError("The rotor iron loss mesh is built for SPM and IPM motors only")

    if use_magnetomesh:
        with magnetomesh_recorder() as recorder:
            recorder.option.setNumber("General.Terminal", 0)
            recorder.option.setNumber("Mesh.Algorithm", 5)
            recorder.option.setNumber("Mesh.LcIntegrationPrecision", _gmsh_lc_integration_precision(config))
            recorder.model.add("openem_motor_mesh")
            builder = _GmshGeometryBuilder(
                base_lc_mm=_base_lc_mm(config, density), near_point_tolerance_mm=_MAGNETOMESH_NEAR_POINT_MM
            )
            _build_gmsh_surfaces(builder, geom)
            _mark_gmsh_physics_features(builder, geom)
            builder.apply_point_sizes()
            _apply_gmsh_physics_mesh_fields(builder, geom, config)
            raw_mesh = generate_raw_mesh_native(recorder.export_model(
                repeats=(config.rotor.pole_count, config.stator.slot_count), threads=magnetomesh_threads,
            ))
        nodes_mm = raw_mesh["nodes"]
        triangles = raw_mesh["triangles"]
    else:
        # Mesh preview runs in FastAPI's executor thread. The default Gmsh Python
        # initialization installs a signal handler, which is only legal on the main
        # Python thread.
        with _GMSH_API_LOCK:
            initialize_gmsh()
            try:
                gmsh.option.setNumber("General.Terminal", 0)
                gmsh.option.setNumber("Mesh.Algorithm", 5)
                gmsh.option.setNumber("Mesh.LcIntegrationPrecision", _gmsh_lc_integration_precision(config))
                gmsh.model.add("openem_motor_mesh")

                builder = _GmshGeometryBuilder(base_lc_mm=_base_lc_mm(config, density))
                _build_gmsh_surfaces(builder, geom)
                _mark_gmsh_physics_features(builder, geom)
                builder.apply_point_sizes()
                gmsh.model.geo.synchronize()
                _apply_gmsh_physics_mesh_fields(builder, geom, config)
                for region, surfaces in builder.surfaces_by_region.items():
                    if surfaces:
                        gmsh.model.addPhysicalGroup(2, surfaces, name=region)
                gmsh.model.mesh.generate(2)

                nodes_mm, triangles = _extract_gmsh_triangles()
            finally:
                gmsh.finalize()

    regions = _classify_triangles_by_centroid(nodes_mm, triangles, geom)
    solve_regions = [_PREVIEW_TO_SOLVE_REGION[region] for region in regions]
    magnet_outer_radius_mm = config.rotor.OD_mm / 2.0 + config.rotor.magnet_thickness_mm
    stator_inner_radius_mm = config.stator.ID_mm / 2.0
    refined_gmsh = _gmsh_corner_refinement_enabled(config)
    mesh_info = {
        "num_nodes": len(nodes_mm),
        "num_triangles": len(triangles),
        "pole_pitch_deg": 360.0 / max(1, config.rotor.pole_count),
        "n_pole_pitches": config.rotor.pole_count,
        "total_span_deg": 360.0,
        "angular_divisions": 0,
        "radial_rings": 0,
        "mesh_density": f"gmsh_{density}",
        **_gmsh_refinement_profile_metadata(config),
        **_gmsh_mesh_size_metadata(config, builder.base_lc_mm),
        "corner_refinement": refined_gmsh,
        "radial_layers": ["gmsh_import"],
        "physics_aware_refinement": True,
        "refinement_features": sorted(
            set(builder.points_by_feature.keys()) | set(builder.curves_by_feature.keys())
        ),
        "airgap_inner_radius_mm": magnet_outer_radius_mm,
        "airgap_outer_radius_mm": stator_inner_radius_mm,
        "mesh_source": "gmsh",
        "magnet_outer_radius_mm": magnet_outer_radius_mm,
        "magnet_embrace": config.rotor.magnet_embrace,
        "stator_inner_radius_mm": stator_inner_radius_mm,
        "stator_slot_outer_radius_mm": _slot_outer_radius_mm(geom),
        "stator_outer_radius_mm": config.stator.OD_mm / 2.0,
        "topology_provenance": build_topology_provenance(config),
    }
    solve_mesh_artifact = {
        "mesh": {
            "nodes": nodes_mm,
            "length_units": "mm",
            "triangles": triangles,
            "regions": solve_regions,
            "boundary_nodes": _outer_boundary_nodes(nodes_mm, config.stator.OD_mm / 2.0),
            "sector_edge_pairs": [],
            "info": mesh_info,
        },
        "element_region_ids": regions,
        "topology_provenance": build_topology_provenance(config),
    }
    generation_time_ms = int((time.monotonic() - start) * 1000)
    return {
        "config_summary": {
            "topology": config.topology,
            "slots": config.stator.slot_count,
            "poles": config.rotor.pole_count,
            "stator_od_mm": config.stator.OD_mm,
            "rotor_od_mm": config.rotor.OD_mm,
            "magnet_thickness_mm": config.rotor.magnet_thickness_mm,
            "stack_length_mm": config.stator.stack_length_mm,
        },
        "mesh_info": mesh_info,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "n_pole_pitches": config.rotor.pole_count,
        "total_span_deg": 360.0,
        "generation_time_ms": generation_time_ms,
        "solve_mesh_artifact": solve_mesh_artifact,
    }


def _magnet_fields_by_region(ir: Any) -> tuple[dict[str, float | None], dict[str, MagnetizationModel]]:
    """Return the one direction [deg] of each uniform magnet, and the field of each radial magnet."""
    angles: dict[str, float | None] = {}
    radial: dict[str, MagnetizationModel] = {}
    for region in ir.regions:
        magnet = region.resolved_magnet_spec
        if magnet is not None and magnet.kind == "radial":
            radial[region.region_id] = magnet
        elif magnet is not None and magnet.kind != "uniform":
            raise GmshMeshQAError("The production motor contract requires a uniform or radial magnet")
        angles[region.region_id] = magnet.angle_deg if magnet is not None and magnet.kind == "uniform" else None
    return angles, radial


def _magnet_contract(
    region_id: str, angles: dict[str, float | None], radial: dict[str, MagnetizationModel]
) -> dict[str, Any]:
    """Return the magnetization keys of a region's contract entry (none for a region that is no magnet)."""
    field = radial.get(region_id)
    if field is not None:
        # No single angle: the elements carry the directions (element_magnetization).
        return {"magnetization_kind": "radial", "magnetization_radial_sign": int(field.radial_sign or 1)}
    angle = angles.get(region_id)
    return {} if angle is None else {"magnetization_angle_deg": angle}


def build_magnetomesh_ir_request(
    config: MotorConfig,
    *,
    geom: MotorGeometry | None = None,
    density: str | None = None,
    rotor_angle_deg: float = 0.0,
    feature_size_scale: float = 1.0,
    threads: int = 0,
    min_quality: float = 0.01,
) -> dict[str, Any]:
    """Build a compact ``magneto2d_mesh_request/v2`` JSON payload for SPM/IPM.

    Records the exact geometry, periodic curve/surface ties, and physics size
    fields via a thread-local recorder (zero Gmsh calls, zero global locks).
    """

    if config.solve_params is None:
        raise ValueError("MagnetoMesh requires solve_params")
    if geom is None:
        geom = compute_geometry(config)
        _rotate_magnets_in_place(geom, math.radians(rotor_angle_deg))
    resolved_density = density or config.solve_params.mesh_density or "normal"

    with solve_profile.span("mesh: describe the geometry"):
        ir = build_geometry_ir(config, geom=geom, rotor_angle_deg=rotor_angle_deg)
        ir_report = ir.validation_report()
    if ir_report.issues:
        joined = "; ".join(ir_report.issues)
        raise GmshMeshQAError(f"Geometry IR failed before MagnetoMesh meshing: {joined}")

    for region in ir.regions:
        solve_kind = _ir_solve_region_kind(region)
        if not _material_key_compatible_with_solve_kind(solve_kind, region.material_key):
            raise GmshMeshQAError(
                f"Region '{region.region_id}' material key '{region.material_key}' "
                f"is not accepted by the solver for kind '{solve_kind}'"
            )

    # A drawn reference that names its own sizes keeps them.
    own_sizes = _reference_mesh_sizes(config, resolved_density) is None
    airgap_width_mm = _airgap_width_mm(
        geom,
        config,
        float(ir.metadata["airgap_rotor_side_radius_mm"]) - float(ir.metadata["airgap_stator_side_radius_mm"])
        if is_outer_rotor(config) else None,
    )
    if own_sizes:
        base_lc_mm = bulk_size_mm(config, resolved_density)
        airgap_lc_mm = gap_size_mm(config, resolved_density, airgap_width_mm)
    else:
        base_lc_mm, airgap_lc_mm = _base_lc_mm(config, resolved_density), None
    # A cut that just misses a join of the shaft circle leaves triangles too thin to use.
    sector, sector_fallback = _sector_ir_for_solve(config, ir, base_lc_mm, airgap_lc_mm, min_cut_arc_deg=MIN_CUT_ARC_DEG)
    mesh_sector, turn_back_rad = (None, 0.0) if sector is None else _sector_in_mesh_frame(sector)
    if sector is not None:
        ir = sector.ir

    geometry_started = time.perf_counter()
    with magnetomesh_recorder() as recorder:
        recorder.option.setNumber("General.Terminal", 0)
        recorder.option.setNumber("Mesh.Algorithm", 5)
        recorder.option.setNumber("Mesh.LcIntegrationPrecision", _gmsh_lc_integration_precision(config))
        recorder.model.add("openem_ir_motor_mesh")

        builder = _GmshGeometryBuilder(
            base_lc_mm=base_lc_mm,
            near_point_tolerance_mm=_MAGNETOMESH_NEAR_POINT_MM,
        )
        if mesh_sector is not None:
            region_by_surface = _build_sector_gmsh_surfaces(builder, mesh_sector)
        else:
            region_by_surface = _build_ir_gmsh_surfaces(builder, ir, mid_gap_circle=own_sizes)
        builder.apply_point_sizes()
        recorder.model.geo.synchronize()
        sector_curves = _tie_sector_curves(builder, mesh_sector) if mesh_sector is not None else []
        if mesh_sector is not None:
            _copy_stator_iron_pitches(builder, mesh_sector)
        if own_sizes:
            size_metadata = _apply_magnetomesh_size_fields(
                builder, geom, config, resolved_density, airgap_width_mm, feature_size_scale
            )
        else:
            _apply_gmsh_physics_mesh_fields(
                builder, geom, config, airgap_width_mm=airgap_width_mm, feature_size_scale=feature_size_scale
            )
            size_metadata = {
                **_gmsh_refinement_profile_metadata(config),
                **_gmsh_mesh_size_metadata(config, builder.base_lc_mm),
            }
        for region in ir.regions:
            surfaces = builder.surfaces_by_region.get(region.region_id, [])
            if surfaces:
                recorder.model.addPhysicalGroup(
                    2,
                    surfaces,
                    name=_gmsh_physical_name(region),
                )
        model_dict = recorder.export_model(
            repeats=(config.rotor.pole_count, config.stator.slot_count), threads=threads,
        )
    solve_profile.record("mesh: build geometry and size fields", time.perf_counter() - geometry_started)

    # The same ampere-turns and coil-side split the Gmsh artifact uses
    # (_current_density_by_ir_region); MagnetoMesh divides by its own meshed areas.
    phase_ampere_turns = ExcitationState.from_motor_config(config, float(rotor_angle_deg)).phase_ampere_turns_a or {}

    magnetization_by_region, radial_field_by_region = _magnet_fields_by_region(ir)

    stator_outer_radius_mm = config.stator.OD_mm / 2.0
    refined_gmsh = _gmsh_corner_refinement_enabled(config)
    if str(config.topology).upper() == "SPM" and geom.magnets:
        airgap_inner_radius_mm = max(magnet.outer_radius_mm for magnet in geom.magnets)
    else:
        airgap_inner_radius_mm = config.rotor.OD_mm / 2.0
    stator_inner_radius_mm = config.stator.ID_mm / 2.0
    airgap_outer_radius_mm = stator_inner_radius_mm
    magnet_outer_radius_mm = airgap_inner_radius_mm
    slot_outer_radius_mm = _slot_outer_radius_mm(geom)
    outer_rotor_info = None
    if is_outer_rotor(config):
        if not builder.dirichlet_curves:
            raise GmshMeshQAError("An outer-rotor geometry must tag its A=0 boundary curves")
        airgap_inner_radius_mm = float(ir.metadata["airgap_stator_side_radius_mm"])
        airgap_outer_radius_mm = float(ir.metadata["airgap_rotor_side_radius_mm"])
        magnet_outer_radius_mm = airgap_outer_radius_mm
        outer_rotor_info = {
            "tooth_sample_radius_mm": float(ir.metadata["tooth_sample_radius_mm"]),
            "yoke_sample_radius_mm": float(ir.metadata["yoke_sample_radius_mm"]),
        }

    region_contracts: list[dict[str, Any]] = []
    region_requests: list[dict[str, Any]] = []
    for region in ir.regions:
        entry: dict[str, Any] = {
            "id": region.region_id,
            "kind": _ir_solve_region_kind(region),
            "geometry_ir_kind": region.kind,
            "material": region.material_key,
            "motion_group": region.motion_group,
        }
        if region.source_group is not None:
            entry["source_group"] = region.source_group
        # MagnetoMesh reads each element's direction from this entry.
        entry.update(_magnet_contract(region.region_id, magnetization_by_region, radial_field_by_region))
        winding = _winding_contract_metadata(config, region, None, geom, None)
        if winding is not None:
            entry["winding"] = winding
        region_contracts.append(entry)

        reg_req: dict[str, Any] = {
            "id": region.region_id,
            "expected_area_mm2": float(region.area_mm2) if region.area_mm2 > 1.0e-9 else None,
        }
        if region.kind == "SlotWinding":
            side = region.resolved_winding_spec
            if side is None:
                raise GmshMeshQAError(f"Missing winding assignment for {region.region_id}")
            reg_req["ampere_turns_a"] = float(phase_ampere_turns.get(side.phase, 0.0))
            reg_req["direction"] = str(side.direction)
            reg_req["turn_fraction"] = float(side.turn_fraction)
        region_requests.append(reg_req)

    provenance_block = build_topology_provenance(config)
    mesh_info: dict[str, Any] = {
        "num_nodes": 0,
        "num_triangles": 0,
        "pole_pitch_deg": 360.0 / max(1, config.rotor.pole_count),
        "n_pole_pitches": sector.symmetry.n_pole_pitches if sector is not None else config.rotor.pole_count,
        "total_span_deg": sector.symmetry.span_deg if sector is not None else 360.0,
        "angular_divisions": 0,
        "radial_rings": 0,
        "mesh_density": f"gmsh_{resolved_density}",
        **size_metadata,
        "corner_refinement": refined_gmsh,
        "radial_layers": ["geometry_ir"],
        "physics_aware_refinement": True,
        "refinement_features": sorted(
            set(builder.points_by_feature.keys()) | set(builder.curves_by_feature.keys())
        ),
        "geometry_ir_version": ir.version,
        "airgap_inner_radius_mm": airgap_inner_radius_mm,
        "airgap_outer_radius_mm": airgap_outer_radius_mm,
        "mesh_source": "gmsh",
        "mesher": "magnetomesh",
        "mesh_source_detail": "geometry_ir_magnetomesh",
        "magnet_outer_radius_mm": magnet_outer_radius_mm,
        "magnet_embrace": config.rotor.magnet_embrace,
        "stator_inner_radius_mm": stator_inner_radius_mm,
        "stator_slot_outer_radius_mm": slot_outer_radius_mm,
        "stator_outer_radius_mm": stator_outer_radius_mm,
        "topology_provenance": provenance_block,
        "gmsh_physical_names": {
            region.region_id: _gmsh_physical_name(region) for region in ir.regions
        },
    }
    if outer_rotor_info is not None:
        mesh_info["rotor_layout"] = "outer"
        mesh_info["outer_rotor"] = outer_rotor_info
    if sector is not None:
        mesh_info["sector"] = {
            "repeats": sector.symmetry.repeats,
            "anti_periodic": sector.symmetry.anti_periodic,
            "slots": sector.symmetry.slots_per_sector,
            "stator_start_deg": math.degrees(sector.stator_start_rad),
            "rotor_start_deg": math.degrees(sector.rotor_start_rad),
            "mid_gap_radius_mm": sector.mid_gap_radius_mm,
        }
        if sector.first_tooth_rad is not None:
            mesh_info["sector"]["first_tooth_deg"] = math.degrees(sector.first_tooth_rad)
            mesh_info["sector"]["min_mid_gap_offset_mm"] = sector.min_mid_gap_offset_mm
            mesh_info["sector"]["snap_moves"] = sector.snap_moves
    elif sector_fallback is not None:
        mesh_info["sector_fallback_reason"] = sector_fallback

    artifact_template: dict[str, Any] = {
        "mesh": {
            "nodes": [],
            "length_units": "mm",
            "triangles": [],
            "regions": [],
            "boundary_nodes": [],
            "sector_edge_pairs": [],
            "info": mesh_info,
        },
        "element_region_ids": [],
        "element_magnetization": [],
        "element_current_density_a_per_m2": [],
        "topology_provenance": provenance_block,
        "rotor_angle_mech_deg": rotor_angle_deg,
        "physics_contract": {
            "version": "magneto2d_imported_physics/v0",
            "topology_hint": config.topology,
            "geometry_ir_version": ir.version,
            "units": {
                "length": "mm",
                "angle": "deg",
                "current_density": "A_per_m2",
                "magnetization_angle": "deg",
            },
            "motion": {
                "rotor_angle_mech_deg": rotor_angle_deg,
                "rotor_state": "baked_in_mesh",
            },
            "boundary_policy": {
                "outer_boundary": "dirichlet_az_zero",
                "sector_edges": (
                    "none" if sector is None
                    else "anti_periodic" if sector.symmetry.anti_periodic else "periodic"
                ),
            },
            "regions": region_contracts,
            "provenance": {
                "mesh_source": "gmsh",
                "mesh_generator": "magnetomesh",
                "geometry_source": ir.version,
                "topology_provenance": provenance_block,
                "region_source": "geometry_ir",
                "current_density_source": "geometry_ir_winding_table",
                "magnetization_source": "geometry_ir",
                "material_assignment_source": "geometry_ir",
                "element_region_sources": [],
                "element_current_density_sources": [],
                "element_magnetization_sources": [],
                "element_material_sources": [],
            },
        },
    }

    boundary_req: dict[str, Any] = (
        {"curves": sorted(int(c) for c in builder.dirichlet_curves)}
        if outer_rotor_info is not None
        else {"outer_radius_mm": float(stator_outer_radius_mm)}
    )
    sector_req: dict[str, Any] | None = None
    if sector is not None:
        span = sector.symmetry.span_rad
        cut_angles = sorted({
            round(value % (2.0 * math.pi), 15)
            for value in (
                sector.stator_start_rad,
                sector.stator_start_rad + span,
                sector.rotor_start_rad,
                sector.rotor_start_rad + span,
            )
        })
        sector_req = {
            "curve_pairs": [
                {
                    "master_curve": int(master),
                    "slave_curve": int(slave),
                    "rotation_rad": float(pair.rotation_rad),
                }
                for pair, master, slave in sector_curves
            ],
            "turn_back_rad": float(turn_back_rad),
            "cut_angles_rad": cut_angles,
        }

    return {
        "version": "magneto2d_mesh_request/v2",
        "model": model_dict,
        "surface_regions": [
            [int(surface), str(region_id)]
            for surface, region_id in sorted(region_by_surface.items())
        ],
        "regions": region_requests,
        "boundary": boundary_req,
        "sector": sector_req,
        "min_quality": float(min_quality),
        "artifact": artifact_template,
    }


def _run_magnetomesh_ir_mesh_preview(
    config: MotorConfig,
    *,
    geom: MotorGeometry,
    density: str,
    rotor_angle_deg: float,
    start_time: float,
    feature_size_scale: float = 1.0,
    threads: int = 0,
) -> dict[str, Any]:
    """Generate an IR-driven MagnetoMesh mesh in-process via native Rust."""

    request = build_magnetomesh_ir_request(
        config,
        geom=geom,
        density=density,
        rotor_angle_deg=rotor_angle_deg,
        feature_size_scale=feature_size_scale,
        threads=threads,
    )
    with solve_profile.span("mesh: MagnetoMesh generates mesh and QA"):
        try:
            response = build_mesh_artifact_native(request)
        except RuntimeError as exc:
            raise GmshMeshQAError(str(exc)) from exc

    solve_mesh_artifact = response["solve_mesh_artifact"]
    mesh_qa = response["mesh_qa"]
    # The mesher's JSON reader can change the last digit of a number. Put back the exact
    # record of the motor's dimensions: rotor loss turns a mesh only if they match exactly.
    provenance = request["artifact"]["topology_provenance"]
    solve_mesh_artifact["topology_provenance"] = provenance
    solve_mesh_artifact["mesh"]["info"]["topology_provenance"] = provenance
    solve_mesh_artifact["physics_contract"]["provenance"]["topology_provenance"] = provenance
    reference = reference_model(config)
    if reference is not None and reference.exact_currents is not None:
        reference.exact_currents(solve_mesh_artifact, config, rotor_angle_deg)

    mesh = solve_mesh_artifact["mesh"]
    nodes_mm = mesh["nodes"]
    triangles = mesh["triangles"]
    element_region_ids = solve_mesh_artifact["element_region_ids"]
    generation_time_ms = int((time.monotonic() - start_time) * 1000)

    contract_regions = solve_mesh_artifact["physics_contract"]["regions"]
    contract_region_by_id = {entry["id"]: entry for entry in contract_regions}
    preview_by_id = {
        region_id: _preview_region_for_contract_entry(entry)
        for region_id, entry in contract_region_by_id.items()
    }
    regions = [preview_by_id[region_id] for region_id in element_region_ids]

    return {
        "config_summary": {
            "topology": config.topology,
            "ipm_topology": getattr(config.rotor, "ipm_topology", None),
            "slots": config.stator.slot_count,
            "poles": config.rotor.pole_count,
            "stator_od_mm": config.stator.OD_mm,
            "rotor_od_mm": config.rotor.OD_mm,
            "magnet_thickness_mm": config.rotor.magnet_thickness_mm,
            "stack_length_mm": config.stator.stack_length_mm,
        },
        "mesh_info": mesh["info"],
        "mesh_qa": mesh_qa,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "element_region_ids": element_region_ids,
        "n_pole_pitches": mesh["info"]["n_pole_pitches"],
        "total_span_deg": mesh["info"]["total_span_deg"],
        "generation_time_ms": generation_time_ms,
        "mesh_core_ms": float(response.get("mesh_core_ms", 0.0)),
        "solve_mesh_artifact": solve_mesh_artifact,
    }


def _run_gmsh_ir_mesh_preview(
    config: MotorConfig,
    *,
    geom: MotorGeometry,
    density: str,
    rotor_angle_deg: float,
    start_time: float,
    feature_size_scale: float = 1.0,
    airgap_split_radius_mm: float | None = None,
    min_cut_arc_deg: float = 0.0,
) -> dict[str, Any]:
    """Generate an IR-driven Gmsh mesh for SPM/IPM topologies.

    ``min_cut_arc_deg`` is for a second try at a sector (see the mesh checks below).
    """

    with solve_profile.span("mesh: describe the geometry"):
        ir = build_geometry_ir(config, geom=geom, rotor_angle_deg=rotor_angle_deg)
        ir_report = ir.validation_report()
    if ir_report.issues:
        joined = "; ".join(ir_report.issues)
        raise GmshMeshQAError(f"Geometry IR failed before Gmsh meshing: {joined}")

    base_lc_mm = _base_lc_mm(config, density)
    drawing = _drawing_to_cut(config, ir, geom=geom, rotor_angle_deg=rotor_angle_deg)
    sector, sector_fallback = _sector_ir_for_solve(config, drawing, base_lc_mm, min_cut_arc_deg=min_cut_arc_deg)
    mesh_sector, turn_back_rad = (None, 0.0) if sector is None else _sector_in_mesh_frame(sector)
    if sector is not None:
        ir = sector.ir

    # No _GMSH_API_LOCK here: run_gmsh_mesh_preview already holds it across the call
    # into this function. threading.Lock is not reentrant, so taking it again would
    # deadlock the request thread outright.
    with solve_profile.span("mesh: start Gmsh"):
        initialize_gmsh()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("Mesh.Algorithm", 5)
        gmsh.option.setNumber("Mesh.LcIntegrationPrecision", _gmsh_lc_integration_precision(config))
        gmsh.model.add("openem_ir_motor_mesh")
        geometry_started = time.perf_counter()

        builder = _GmshGeometryBuilder(
            base_lc_mm=base_lc_mm,
            # On the coordinate grid a corner can sit a billionth of a millimetre from the
            # point an arc recomputes from its radius and angle; merge the two as sectors do.
            near_point_tolerance_mm=1.0e-7 if mesh_sector is not None or config.rotor.magnet_shape != "arc"
            or config.stator.slot_shape != "parallel_tooth" or config.solve_params.mesher == "triangle" or _geometry_on_grid() else 0.0,
        )
        bulk_size = None
        if config.solve_params.mesher == "triangle":
            from backend.triangle_stator import mesh_sizes_mm

            bulk_size, builder.magnet_edge_mm = mesh_sizes_mm(
                ir, density, refine=config.solve_params.corner_refinement, tooth_shoes=config.stator.tooth_shoe_enabled
            )
        if mesh_sector is not None:
            region_by_surface = _build_sector_gmsh_surfaces(builder, mesh_sector)
        else:
            region_by_surface = _build_ir_gmsh_surfaces(builder, ir, airgap_split_radius_mm)
        builder.apply_point_sizes()
        gmsh.model.geo.synchronize()
        sector_curves = _tie_sector_curves(builder, mesh_sector) if mesh_sector is not None else []
        if mesh_sector is not None:
            _copy_stator_iron_pitches(builder, mesh_sector)
        _apply_gmsh_physics_mesh_fields(
            builder,
            geom,
            config,
            airgap_width_mm=(
                float(ir.metadata["airgap_rotor_side_radius_mm"]) - float(ir.metadata["airgap_stator_side_radius_mm"])
                if is_outer_rotor(config) else None
            ),
            feature_size_scale=feature_size_scale,
        )
        if bulk_size is not None and not _gmsh_corner_refinement_enabled(config):
            # Let the explicit air-gap and magnet fields control the rotor.
            # The refined profile already disables boundary size propagation.
            gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
        for region in ir.regions:
            surfaces = builder.surfaces_by_region.get(region.region_id, [])
            if surfaces:
                gmsh.model.addPhysicalGroup(
                    2,
                    surfaces,
                    name=_gmsh_physical_name(region),
                )
        solve_profile.record("mesh: build geometry and size fields", time.perf_counter() - geometry_started)
        with solve_profile.span("mesh: Gmsh generates the mesh"):
            gmsh.model.mesh.generate(2)
        with solve_profile.span("mesh: copy triangles out of Gmsh"):
            nodes_mm, triangles, element_region_ids = _extract_gmsh_triangles_by_surface(
                region_by_surface
            )
        dirichlet_nodes = _tagged_dirichlet_nodes(builder, nodes_mm) if builder.dirichlet_curves else None
        sector_edge_pairs = (
            _sector_edge_node_pairs(mesh_sector, sector_curves, nodes_mm) if mesh_sector is not None else []
        )
    finally:
        gmsh.finalize()
    if sector is not None:
        nodes_mm = _sector_nodes_in_place(nodes_mm, sector, turn_back_rad)

    if config.solve_params.mesher == "triangle":
        if not uses_sliding_airgap(config):
            raise ValueError("Triangle requires a generated full-circle SPM design with remesh_per_step.")
        from backend.triangle_stator import replace_stator

        with solve_profile.span("mesh: Triangle stator"):
            try:
                nodes_mm, triangles, element_region_ids, dirichlet_nodes = replace_stator(
                    nodes_mm, triangles, element_region_ids, ir, density, config.solve_params.corner_refinement,
                    bulk_size=bulk_size,
                )
            except ValueError as exc:
                raise GmshMeshQAError(str(exc)) from exc

    artifact_started = time.perf_counter()
    solve_mesh_artifact = _build_ir_solve_mesh_artifact(
        config,
        ir,
        geom,
        nodes_mm,
        triangles,
        element_region_ids,
        density=density,
        rotor_angle_deg=rotor_angle_deg,
        builder=builder,
        dirichlet_nodes=dirichlet_nodes,
        sector=sector,
        sector_edge_pairs=sector_edge_pairs,
        sector_fallback=sector_fallback,
    )
    solve_profile.record(
        "mesh: build the solve mesh record", time.perf_counter() - artifact_started, triangles=len(triangles)
    )
    if config.solve_params.mesher == "triangle":
        # A rotor-loss turn also rebuilds the moving part of the gap.
        # Record where its air band meets the graded stationary cells.
        from backend.triangle_stator import split_radius

        solve_mesh_artifact["mesh"]["info"]["stator_air_radius_mm"] = split_radius(ir.airgap_spec)
    try:
        with solve_profile.span("mesh: mesh checks"):
            mesh_qa = _validate_gmsh_ir_solve_mesh_artifact(solve_mesh_artifact, ir)
    except GmshMeshQualityError:
        # A cut that just misses a join of the shaft circle leaves triangles too thin to
        # use; without that join the sector meshes. MagnetoMesh leaves it out from the
        # start. Here only a mesh that failed is made again, so no design that Gmsh could
        # mesh gets a different mesh.
        if sector is None or min_cut_arc_deg > 0.0:
            raise
        without_join, _ = _sector_ir_for_solve(config, drawing, base_lc_mm, min_cut_arc_deg=MIN_CUT_ARC_DEG)
        if without_join is None or without_join.ir == sector.ir:
            raise
        return _run_gmsh_ir_mesh_preview(
            config,
            geom=geom,
            density=density,
            rotor_angle_deg=rotor_angle_deg,
            start_time=start_time,
            feature_size_scale=feature_size_scale,
            airgap_split_radius_mm=airgap_split_radius_mm,
            min_cut_arc_deg=MIN_CUT_ARC_DEG,
        )
    return _ir_mesh_preview(config, solve_mesh_artifact, mesh_qa, start_time)


def _ir_mesh_preview(config, solve_mesh_artifact, mesh_qa, start_time):
    nodes_mm = solve_mesh_artifact["mesh"]["nodes"]
    triangles = solve_mesh_artifact["mesh"]["triangles"]
    element_region_ids = solve_mesh_artifact["element_region_ids"]
    generation_time_ms = int((time.monotonic() - start_time) * 1000)
    contract_regions = solve_mesh_artifact["physics_contract"]["regions"]
    contract_region_by_id = {entry["id"]: entry for entry in contract_regions}
    regions = [
        _preview_region_for_contract_entry(contract_region_by_id[region_id])
        for region_id in element_region_ids
    ]
    return {
        "config_summary": {
            "topology": config.topology,
            "ipm_topology": getattr(config.rotor, "ipm_topology", None),
            "slots": config.stator.slot_count,
            "poles": config.rotor.pole_count,
            "stator_od_mm": config.stator.OD_mm,
            "rotor_od_mm": config.rotor.OD_mm,
            "magnet_thickness_mm": config.rotor.magnet_thickness_mm,
            "stack_length_mm": config.stator.stack_length_mm,
        },
        "mesh_info": solve_mesh_artifact["mesh"]["info"],
        "mesh_qa": mesh_qa,
        "nodes_mm": nodes_mm,
        "triangles": triangles,
        "regions": regions,
        "element_region_ids": element_region_ids,
        "n_pole_pitches": solve_mesh_artifact["mesh"]["info"]["n_pole_pitches"],
        "total_span_deg": solve_mesh_artifact["mesh"]["info"]["total_span_deg"],
        "generation_time_ms": generation_time_ms,
        "solve_mesh_artifact": solve_mesh_artifact,
    }


def _drawing_to_cut(config: MotorConfig, ir: GeometryIR, *, geom: MotorGeometry, rotor_angle_deg: float) -> GeometryIR:
    """The drawing a sector is cut from: with the coordinate grid on, the drawing before the grid.

    The grid moves every corner of the full circle by up to half a billionth of a
    millimetre, each tooth by its own amount, so on the grid the teeth are no longer
    turned copies of one another. A sector is turned into its mesh frame and rounded
    there (``_sector_in_mesh_frame``). Cut from the gridded circle, its first slot
    pitch would have different last digits from one rotor position to the next, and
    Gmsh would mesh the stator iron differently each time. Cut before the grid, the
    first pitch has the same coordinates at every position, and the sector is on the
    grid of the frame it is meshed in.
    """

    if not _geometry_on_grid() or getattr(config.solve_params, "symmetry", "full") != "auto":
        return ir
    return build_geometry_ir(config, geom=geom, rotor_angle_deg=rotor_angle_deg, on_grid=False)


def _sector_ir_for_solve(
    config: MotorConfig,
    ir: GeometryIR,
    base_lc_mm: float,
    airgap_lc_mm: float | None = None,
    min_cut_arc_deg: float = 0.0,
) -> tuple[SectorIR | None, str | None]:
    """The sector to mesh, or None with the reason the full circle is meshed.

    ``solve_params.symmetry = "full"`` always meshes the full circle.
    """

    if getattr(config.solve_params, "symmetry", "full") != "auto":
        return None, None
    symmetry = detect_sector_symmetry(ir)
    if symmetry is None:
        return None, "the geometry and winding do not repeat around the circle"
    try:
        sector = build_sector_ir(
            ir,
            symmetry,
            min_mid_gap_offset_mm=0.5 * (_feature_lc_mm(base_lc_mm, "airgap") if airgap_lc_mm is None else airgap_lc_mm),
            min_cut_arc_deg=min_cut_arc_deg,
        )
    except SectorUnsupportedError as exc:
        return None, str(exc)
    return sector, None


def _sector_in_mesh_frame(sector: SectorIR) -> tuple[SectorIR, float]:
    """The sector as Gmsh meshes it, and the angle that turns its mesh back.

    A sector whose stator iron is cut in slot pitches is turned so that its stator
    cut lies on the first tooth: the first pitch, which the others copy, then has
    the same coordinates at every rotor position, so Gmsh meshes it the same way
    and every position's stator iron mesh is one mesh. (Gmsh meshes a turned copy
    of a shape differently, so meshing it where it lies would not do.)
    """

    turn = 0.0
    if sector.stator_iron_units and sector.first_tooth_rad is not None:
        turn = sector.stator_start_rad - sector.first_tooth_rad
    return rotated_sector_ir(sector, -turn), turn


def _sector_nodes_in_place(nodes_mm: list[list[float]], sector: SectorIR, turn_rad: float) -> list[list[float]]:
    """The mesh turned back from the mesh frame, with the cut edges' nodes exactly on the cuts.

    The mesh frame's coordinates are rounded and turned, so a node on a cut ends
    up a nanometre or so off it; the field reconstruction then misses a contour
    sample that lies on the cut. Nodes within a micrometre of a cut line are put
    back on it, at their radius, as the geometry places cut points.
    """

    xy = np.asarray(nodes_mm, dtype=float)
    if turn_rad:
        cos_t, sin_t = math.cos(turn_rad), math.sin(turn_rad)
        xy = np.column_stack((xy[:, 0] * cos_t - xy[:, 1] * sin_t, xy[:, 0] * sin_t + xy[:, 1] * cos_t))
    radius = np.hypot(xy[:, 0], xy[:, 1])
    span = sector.symmetry.span_rad
    for angle in {
        round(value % (2.0 * math.pi), 15)
        for value in (sector.stator_start_rad, sector.stator_start_rad + span, sector.rotor_start_rad, sector.rotor_start_rad + span)
    }:
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        across = np.abs(xy[:, 0] * sin_a - xy[:, 1] * cos_a)
        along = xy[:, 0] * cos_a + xy[:, 1] * sin_a
        on = (across < 1.0e-6) & (along > 0.0)
        xy[on, 0] = radius[on] * cos_a
        xy[on, 1] = radius[on] * sin_a
    return xy.tolist()


def _copy_stator_iron_pitches(builder: _GmshGeometryBuilder, sector: SectorIR) -> int:
    """Make each slot-pitch piece of the stator iron an exact turned copy of the one before.

    Chaining each pitch to the previous one gives every curve between two pitches one
    master. Returns the number of copied pieces.
    """

    if not sector.stator_iron_units or sector.slot_pitch_rad <= 0.0:
        return 0
    by_step: dict[int, list[tuple[int, tuple[float, float]]]] = {}
    for region_id, index, step in sector.stator_iron_units:
        surface = builder.surfaces_by_region[region_id][index]
        by_step.setdefault(step, []).append((surface, _sector_piece_centroid(sector.pieces_by_region[region_id][index])))
    pitch = sector.slot_pitch_rad
    cos_p, sin_p = math.cos(pitch), math.sin(pitch)
    transform = [cos_p, -sin_p, 0.0, 0.0, sin_p, cos_p, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    copied = 0
    for step in sorted(by_step):
        previous = by_step.get(step - 1)
        if not previous:
            continue
    # Pair every piece with the piece one pitch back before tying any: a stator whose
    # pitches differ (a notch in one place) keeps its own mesh, which is still valid.
    ties: list[tuple[int, int]] = []
    for step in sorted(by_step):
        previous = by_step.get(step - 1)
        if not previous:
            continue
        if len(previous) != len(by_step[step]):
            return 0
        for surface, (x, y) in by_step[step]:
            def distance(item: tuple[int, tuple[float, float]]) -> float:
                px, py = item[1]
                return math.hypot(px * cos_p - py * sin_p - x, px * sin_p + py * cos_p - y)
            master = min(previous, key=distance)
            if distance(master) > 1.0e-6 * max(1.0, math.hypot(x, y)):
                return 0
            ties.append((surface, master[0]))
    for surface, master_surface in ties:
        _mesh_api().model.mesh.setPeriodic(2, [surface], [master_surface], transform)
        copied += 1
    return copied


def _sector_piece_centroid(piece: Any) -> tuple[float, float]:
    """Area centroid of a piece's outline polygon (segment ends only: enough to tell pieces apart)."""

    points = [(segment.start.x_mm, segment.start.y_mm) for segment in piece.outer.segments]
    area = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area) < 1.0e-12:
        return (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))
    return (cx / (3.0 * area), cy / (3.0 * area))


def _build_sector_gmsh_surfaces(
    builder: _GmshGeometryBuilder,
    sector: SectorIR,
) -> dict[int, str]:
    """One plane surface per piece of each cut region."""

    region_by_surface: dict[int, str] = {}
    cut_points: set[tuple[int, int]] = set()
    for pieces in sector.pieces_by_region.values():
        for piece in pieces:
            for loop in (piece.outer, *piece.holes):
                for segment in loop.segments:
                    if segment.boundary_tag in (SECTOR_EDGE_TAG, SECTOR_SLOT_PITCH_TAG):
                        for point in (segment.start, segment.end):
                            cut_points.add((round(point.x_mm * 1.0e6), round(point.y_mm * 1.0e6)))
    regions = {region.region_id: region for region in sector.ir.regions}
    # The stator iron goes first, pitch by pitch and in angle order within a pitch, so
    # the first pitch (which the others copy) is built the same way, its curves made
    # in the same order and direction, whichever teeth it holds; the rest follow the IR.
    iron = {(region_id, index): step for region_id, index, step in sector.stator_iron_units}

    def iron_order(item: tuple[str, int]) -> tuple[int, float]:
        x, y = _sector_piece_centroid(sector.pieces_by_region[item[0]][item[1]])
        return (iron[item], (math.atan2(y, x) - sector.stator_start_rad) % (2.0 * math.pi))

    order = sorted(iron, key=iron_order) + [
        (region.region_id, index)
        for region in sector.ir.regions
        for index in range(len(sector.pieces_by_region.get(region.region_id, ())))
        if (region.region_id, index) not in iron
    ]
    surface_of: dict[tuple[str, int], int] = {}
    for region_id, index in order:
        region = regions[region_id]
        piece = sector.pieces_by_region[region_id][index]
        outer_loop = _curve_loop_from_ir_loop(builder, region, piece.outer, plain_points=cut_points)
        hole_loops = [
            _curve_loop_from_ir_loop(builder, region, hole, reverse=True, plain_points=cut_points)
            for hole in piece.holes
        ]
        surface = _mesh_api().model.geo.addPlaneSurface([outer_loop, *hole_loops])
        surface_of[(region_id, index)] = surface
        region_by_surface[surface] = region_id
    # Each region's surfaces in piece order, as the pitch copying looks them up.
    for region in sector.ir.regions:
        count = len(sector.pieces_by_region.get(region.region_id, ()))
        if count:
            builder.surfaces_by_region[region.region_id] = [surface_of[(region.region_id, index)] for index in range(count)]
    return region_by_surface


def _geometry_on_grid() -> bool:
    from backend.geometry_ir_from_config import geometry_grid_enabled

    return geometry_grid_enabled()


def _builder_point_tag(builder: _GmshGeometryBuilder, xy: tuple[float, float]) -> int:
    tag = builder._existing_point((round(xy[0] * 1.0e6), round(xy[1] * 1.0e6)), xy[0], xy[1])
    if tag is None:
        raise GmshMeshQAError("A sector edge point is missing from the Gmsh geometry")
    return tag


def _builder_curve_tag(
    builder: _GmshGeometryBuilder,
    kind: str,
    start_xy: tuple[float, float],
    end_xy: tuple[float, float],
) -> int:
    start = _builder_point_tag(builder, start_xy)
    end = _builder_point_tag(builder, end_xy)
    if kind == "line":
        tag = builder.lines.get((start, end)) or builder.lines.get((end, start))
    else:
        tag = builder.arcs.get((start, builder.center_tag, end)) or builder.arcs.get((end, builder.center_tag, start))
    if tag is None:
        raise GmshMeshQAError("A sector edge curve is missing from the Gmsh geometry")
    return abs(tag)


def _tie_sector_curves(
    builder: _GmshGeometryBuilder,
    sector: SectorIR,
) -> list[tuple[SectorCurvePair, int, int]]:
    """Make Gmsh copy each master edge curve's nodes onto its partner one sector away."""

    tied: list[tuple[SectorCurvePair, int, int]] = []
    for pair in sector.curve_pairs:
        master = _builder_curve_tag(builder, pair.kind, pair.master_start, pair.master_end)
        slave = _builder_curve_tag(builder, pair.kind, pair.slave_start, pair.slave_end)
        cos_a, sin_a = math.cos(pair.rotation_rad), math.sin(pair.rotation_rad)
        _mesh_api().model.mesh.setPeriodic(
            1,
            [slave],
            [master],
            [cos_a, -sin_a, 0.0, 0.0, sin_a, cos_a, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
        )
        tied.append((pair, master, slave))
    return tied


def _sector_edge_node_pairs(
    sector: SectorIR,
    tied_curves: list[tuple[SectorCurvePair, int, int]],
    nodes_mm: list[list[float]],
) -> list[list[int]]:
    """Node pairs (master, partner) across the sector edges, each node in one pair only.

    A node on the motor axis sits on both cut edges; it is returned paired with
    itself, and the solver holds it at zero for an anti-periodic sector.
    Partner nodes are moved onto the exact rotated position of their master.
    """

    index = {(round(x * 1.0e9), round(y * 1.0e9)): i for i, (x, y) in enumerate(nodes_mm)}

    def curve_nodes(tag: int) -> list[tuple[float, float, int]]:
        _, coords, _ = gmsh.model.mesh.getNodes(1, tag, includeBoundary=True)
        out: list[tuple[float, float, int]] = []
        for k in range(0, len(coords), 3):
            x, y = float(coords[k]), float(coords[k + 1])
            node = index.get((round(x * 1.0e9), round(y * 1.0e9)))
            if node is None:
                raise GmshMeshQAError("A sector edge node is missing from the meshed triangles")
            out.append((x, y, node))
        return out

    pairs: dict[int, int] = {}
    for pair, master_tag, slave_tag in tied_curves:
        master_nodes = curve_nodes(master_tag)
        slave_nodes = curve_nodes(slave_tag)
        if len(master_nodes) != len(slave_nodes):
            raise GmshMeshQAError("Sector edge curves carry different node counts")
        cos_a, sin_a = math.cos(pair.rotation_rad), math.sin(pair.rotation_rad)
        remaining = list(slave_nodes)
        for x, y, node in master_nodes:
            tx, ty = x * cos_a - y * sin_a, x * sin_a + y * cos_a
            best = min(range(len(remaining)), key=lambda k: (remaining[k][0] - tx) ** 2 + (remaining[k][1] - ty) ** 2)
            bx, by, partner = remaining.pop(best)
            if math.hypot(bx - tx, by - ty) > 1.0e-4:
                raise GmshMeshQAError("Sector edge nodes do not match one sector apart")
            if partner != node:
                # Gmsh places arc nodes through its own parametrisation, about
                # 1e-6 mm off; put the partner exactly one sector from its master.
                nodes_mm[partner] = [tx, ty]
            for one, other in ((node, partner), (partner, node)):
                known = pairs.get(one)
                if known is not None and known != other:
                    raise GmshMeshQAError("A sector edge node has two different partners")
                pairs[one] = other
    if not pairs:
        raise GmshMeshQAError("The sector edges carry no mesh nodes")
    return [[node, partner] for node, partner in sorted(pairs.items()) if node <= partner]


def _build_ir_gmsh_surfaces(
    builder: _GmshGeometryBuilder,
    ir: GeometryIR,
    airgap_split_radius_mm: float | None = None,
    *,
    mid_gap_circle: bool = False,
) -> dict[int, str]:
    """``airgap_split_radius_mm`` cuts a circular air gap into two surfaces at
    that radius, so a sliding strip can stop there and leave the mesher's
    graded air next to the stator in place. ``mid_gap_circle`` cuts every
    circular gap at its middle, not only one too thin for two elements: evenly
    spaced points there keep mesh noise out of the cogging torque.
    """
    region_by_surface: dict[int, str] = {}
    for region in ir.regions:
        if not region.loops:
            continue
        if region.kind == "Airgap" and len(region.loops) == 2:
            outer_radius = _central_circle_radius(region.loops[0])
            inner_radius = _central_circle_radius(region.loops[1])
            if airgap_split_radius_mm is not None and not (
                outer_radius is not None and inner_radius is not None
                and inner_radius < airgap_split_radius_mm < outer_radius
            ):
                raise GmshMeshQAError("The sliding air gap needs a circular gap around its split radius")
            if (
                outer_radius is not None
                and inner_radius is not None
                and outer_radius > inner_radius
                and (
                    airgap_split_radius_mm is not None
                    or mid_gap_circle
                    or outer_radius - inner_radius <= 2.0 * _feature_lc_mm(builder.base_lc_mm, "airgap")
                )
            ):
                outer_loop = _curve_loop_from_ir_loop(
                    builder,
                    region,
                    region.loops[0],
                )
                inner_loop = _curve_loop_from_ir_loop(
                    builder,
                    region,
                    region.loops[1],
                    reverse=True,
                )
                midpoint_radius = (
                    0.5 * (inner_radius + outer_radius) if airgap_split_radius_mm is None else airgap_split_radius_mm
                )
                midpoint_outer = _central_circle_curve_loop(
                    builder,
                    radius_mm=midpoint_radius,
                    reverse=False,
                )
                midpoint_inner = _central_circle_curve_loop(
                    builder,
                    radius_mm=midpoint_radius,
                    reverse=True,
                )
                surfaces = [
                    _mesh_api().model.geo.addPlaneSurface([midpoint_outer, inner_loop]),
                    _mesh_api().model.geo.addPlaneSurface([outer_loop, midpoint_inner]),
                ]
                builder.surfaces_by_region.setdefault(region.region_id, []).extend(
                    surfaces
                )
                region_by_surface.update(
                    {surface: region.region_id for surface in surfaces}
                )
                continue
        outer_loop = _curve_loop_from_ir_loop(builder, region, region.loops[0])
        hole_loops = [
            _curve_loop_from_ir_loop(builder, region, loop, reverse=True)
            for loop in region.loops[1:]
        ]
        surface = _mesh_api().model.geo.addPlaneSurface([outer_loop, *hole_loops])
        builder.surfaces_by_region.setdefault(region.region_id, []).append(surface)
        region_by_surface[surface] = region.region_id
    return region_by_surface


def _central_circle_radius(loop: GeometryIRLoop) -> float | None:
    radii: list[float] = []
    for segment in loop.segments:
        center = segment.center
        radius = segment.radius_mm
        if (
            segment.kind != "arc"
            or center is None
            or abs(center.x_mm) > 1.0e-9
            or abs(center.y_mm) > 1.0e-9
            or radius is None
            or radius <= 0.0
        ):
            return None
        radii.append(float(radius))
    if not radii or max(radii) - min(radii) > 1.0e-9:
        return None
    return radii[0]


def _central_circle_curve_loop(
    builder: _GmshGeometryBuilder,
    *,
    radius_mm: float,
    reverse: bool,
) -> int:
    point_lc = _feature_lc_mm(builder.base_lc_mm, "airgap")
    angles = [index * 0.5 * math.pi for index in range(5)]
    curves: list[int] = []
    for start_angle, end_angle in zip(angles, angles[1:]):
        builder.point(
            radius_mm,
            start_angle,
            point_lc,
            "airgap_interface",
        )
        builder.point(
            radius_mm,
            end_angle,
            point_lc,
            "airgap_interface",
        )
        curves.append(
            builder.arc(
                radius_mm,
                start_angle,
                end_angle,
                "airgap_band",
            )
        )
    if reverse:
        curves = [-curve for curve in reversed(curves)]
    return _mesh_api().model.geo.addCurveLoop(curves)


def _curve_loop_from_ir_loop(
    builder: _GmshGeometryBuilder,
    region: GeometryIRRegion,
    loop: GeometryIRLoop,
    *,
    reverse: bool = False,
    plain_points: set[tuple[int, int]] | None = None,
) -> int:
    """``plain_points`` are points a sector cut created: they are not geometric
    corners, so they get no feature refinement and the mesh near a cut stays
    like the same place in a full-circle mesh.
    """
    curves: list[int] = []
    point_feature = _ir_point_feature(region)
    point_lc = _feature_lc_mm(builder.base_lc_mm, point_feature) if point_feature else None
    curve_feature = _ir_curve_feature(region)
    if region.kind == "Magnet" and builder.magnet_edge_mm is not None:
        curve_feature = "magnet_boundary"

    def loop_point(point: Any) -> int:
        if plain_points and (round(point.x_mm * 1.0e6), round(point.y_mm * 1.0e6)) in plain_points:
            return builder.cartesian_point(point.x_mm, point.y_mm)
        return builder.cartesian_point(point.x_mm, point.y_mm, point_lc, point_feature)

    for segment in loop.segments:
        start = loop_point(segment.start)
        end = loop_point(segment.end)
        if segment.kind == "arc":
            radius = segment.radius_mm
            if radius is None or radius <= 0:
                raise GmshMeshQAError(f"IR loop {loop.loop_id} has arc without radius")
            center = segment.center
            if center is None:
                raise GmshMeshQAError(f"IR loop {loop.loop_id} has arc without center")
            if abs(center.x_mm) <= 1e-9 and abs(center.y_mm) <= 1e-9:
                start_angle = math.atan2(segment.start.y_mm, segment.start.x_mm)
                end_angle = math.atan2(segment.end.y_mm, segment.end.x_mm)
                if segment.sweep_deg is not None and segment.sweep_deg < 0:
                    curves.append(-builder.arc(radius, end_angle, start_angle, curve_feature))
                else:
                    curves.append(builder.arc(radius, start_angle, end_angle, curve_feature))
            else:
                center_tag = builder.cartesian_point(center.x_mm, center.y_mm)
                if segment.sweep_deg is not None and segment.sweep_deg < 0:
                    curves.append(-builder.circle_arc(end, center_tag, start, curve_feature))
                else:
                    curves.append(builder.circle_arc(start, center_tag, end, curve_feature))
        else:
            curves.append(builder.line(start, end, curve_feature))
        if segment.boundary_tag == "dirichlet_az_zero":
            builder.dirichlet_curves.add(abs(curves[-1]))

    if reverse:
        curves = [-curve for curve in reversed(curves)]
    return _mesh_api().model.geo.addCurveLoop(curves)


def _ir_point_feature(region: GeometryIRRegion) -> str | None:
    if region.kind in {"Magnet", "MagnetPocketAir"}:
        return "magnet_corner"
    if region.kind == "SlotWinding":
        return "slot_mouth"
    if region.kind == "StatorTooth":
        return "slot_tooth_corner"
    if region.kind == "Airgap":
        return "airgap_interface"
    return None


def _ir_curve_feature(region: GeometryIRRegion) -> str | None:
    if region.kind == "Airgap":
        return "airgap_band"
    if region.kind == "Shaft":
        return "shaft_bore"
    if region.kind == "SlotWinding":
        return "slot_mouth"
    return None


def _gmsh_physical_name(region: GeometryIRRegion) -> str:
    source = region.source_group or "none"
    return (
        f"{region.region_id}|kind={region.kind}|material={region.material_key}"
        f"|source={source}|motion={region.motion_group}"
    )


def _ir_solve_region_kind(region: GeometryIRRegion) -> str:
    if region.kind == "Shaft":
        if _material_key_compatible_with_solve_kind("RotorCore", region.material_key):
            return "RotorCore"
        return "MagnetPocketAir"
    return region.kind


# Mirrors the acceptance rules of `material_from_contract_key` in
# solvers/magneto2d/src/materials.rs so an incompatible (kind, material)
# pair fails at mesh QA instead of inside the Rust solver.
_QA_STEEL_GRADES = {"M350-50A", "M19", "M27", "M36", "NO20", "NO27", "1018_steel"}
_QA_MAGNET_GRADES = {
    "N35",
    "N38",
    "N38SH",
    "N42",
    "N45",
    "N48",
    "N48SH",
    "N52",
    "Ferrite",
    "Ferrite_Y30",
    "Prius_2004_NdFeB",
    "ORNL_Prius_2004_NdFeB",
    "LRK_NdFeB_40MGOe",
    "Prius_Gen4_N40",
}


def _material_key_compatible_with_solve_kind(solve_kind: str, material_key: str) -> bool:
    key = str(material_key).strip()
    if solve_kind in {"RotorCore", "StatorTooth", "StatorYoke"}:
        grade = key
        for prefix in ("steel:stator:", "steel:rotor:", "steel:"):
            if key.startswith(prefix):
                grade = key[len(prefix):]
                break
        return grade in _QA_STEEL_GRADES or is_custom_steel_id(grade)
    if solve_kind == "Magnet":
        grade = key[len("magnet:"):] if key.startswith("magnet:") else key
        return grade in _QA_MAGNET_GRADES
    if solve_kind in {"Airgap", "FluxBarrier", "MagnetPocketAir"}:
        return key == "air" or key.startswith("air:")
    if solve_kind == "SlotWinding":
        return key == "air" or key.startswith("conductor:")
    return False


def _extract_gmsh_triangles_by_surface(
    region_by_surface: dict[int, str],
) -> tuple[list[list[float]], list[list[int]], list[str]]:
    node_tags, node_coords, _ = gmsh.model.mesh.getNodes()
    nodes: list[list[float]] = []
    tag_to_index: dict[int, int] = {}
    for idx, tag in enumerate(node_tags):
        coord_idx = idx * 3
        tag_to_index[int(tag)] = idx
        nodes.append([float(node_coords[coord_idx]), float(node_coords[coord_idx + 1])])

    triangles: list[list[int]] = []
    element_region_ids: list[str] = []
    for surface, region_id in sorted(region_by_surface.items()):
        elem_types, _, elem_node_tags = gmsh.model.mesh.getElements(2, surface)
        for elem_type, connectivity in zip(elem_types, elem_node_tags):
            if int(elem_type) != 2:
                continue
            for idx in range(0, len(connectivity), 3):
                tri = [
                    tag_to_index[int(connectivity[idx])],
                    tag_to_index[int(connectivity[idx + 1])],
                    tag_to_index[int(connectivity[idx + 2])],
                ]
                if _signed_area(nodes, tri) < 0.0:
                    tri = [tri[0], tri[2], tri[1]]
                triangles.append(tri)
                element_region_ids.append(region_id)
    if not triangles:
        raise GmshMeshQAError("Gmsh generated no first-order triangle elements")
    compact_nodes, compact_triangles = _compact_mesh_nodes(nodes, triangles)
    return compact_nodes, compact_triangles, element_region_ids


def _tagged_dirichlet_nodes(builder: _GmshGeometryBuilder, nodes_mm: list[list[float]]) -> list[int]:
    """Indices, in the compacted mesh, of every node on an A=0 tagged curve.

    Matched by position: the triangle extraction compacts Gmsh's node list.
    """

    index = {(round(x * 1.0e9), round(y * 1.0e9)): i for i, (x, y) in enumerate(nodes_mm)}
    result: set[int] = set()
    for curve in builder.dirichlet_curves:
        _, coords, _ = gmsh.model.mesh.getNodes(1, curve, includeBoundary=True)
        for k in range(0, len(coords), 3):
            key = (round(float(coords[k]) * 1.0e9), round(float(coords[k + 1]) * 1.0e9))
            if key not in index:
                raise GmshMeshQAError("An A=0 boundary node is missing from the meshed triangles")
            result.add(index[key])
    if not result:
        raise GmshMeshQAError("The A=0 boundary curves carry no mesh nodes")
    return sorted(result)


def _compact_mesh_nodes(
    nodes: list[list[float]],
    triangles: list[list[int]],
) -> tuple[list[list[float]], list[list[int]]]:
    used = sorted({node_idx for tri in triangles for node_idx in tri})
    remap = {old_idx: new_idx for new_idx, old_idx in enumerate(used)}
    compact_nodes = [nodes[old_idx] for old_idx in used]
    compact_triangles = [[remap[idx] for idx in tri] for tri in triangles]
    return compact_nodes, compact_triangles


def _build_ir_solve_mesh_artifact(
    config: MotorConfig,
    ir: GeometryIR,
    geom: MotorGeometry,
    nodes_mm: list[list[float]],
    triangles: list[list[int]],
    element_region_ids: list[str],
    *,
    density: str,
    rotor_angle_deg: float,
    builder: _GmshGeometryBuilder,
    dirichlet_nodes: list[int] | None = None,
    sector: SectorIR | None = None,
    sector_edge_pairs: list[list[int]] | None = None,
    sector_fallback: str | None = None,
) -> dict[str, Any]:
    triangle_stator = config.solve_params.mesher == "triangle"
    region_by_id = {region.region_id: region for region in ir.regions}
    solve_regions = [
        _ir_solve_region_kind(region_by_id[region_id])
        for region_id in element_region_ids
    ]
    magnetization_by_region, radial_field_by_region = _magnet_fields_by_region(ir)
    coil_side_area_mm2 = meshed_region_areas_mm2(
        nodes_mm,
        triangles,
        element_region_ids,
        (region.region_id for region in ir.regions if region.kind == "SlotWinding"),
    )
    current_density_by_region = _current_density_by_ir_region(config, ir, rotor_angle_deg, coil_side_area_mm2)
    element_magnetization = [
        magnetization_by_region.get(region_id)
        if region_by_id[region_id].kind == "Magnet"
        else None
        for region_id in element_region_ids
    ]
    if radial_field_by_region:
        # The drawing already has the rotor at this position, so the field is read where the element is.
        for index, region_id in enumerate(element_region_ids):
            field = radial_field_by_region.get(region_id)
            if field is None:
                continue
            a, b, c = (nodes_mm[node] for node in triangles[index])
            mx, my = field.evaluate_M_xy((a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0)
            element_magnetization[index] = math.degrees(math.atan2(float(my), float(mx))) % 360.0
    element_current_density = [
        current_density_by_region.get(region_id)
        if region_by_id[region_id].kind == "SlotWinding"
        else None
        for region_id in element_region_ids
    ]
    stator_outer_radius_mm = config.stator.OD_mm / 2.0
    refined_gmsh = _gmsh_corner_refinement_enabled(config)
    if str(config.topology).upper() == "SPM" and geom.magnets:
        airgap_inner_radius_mm = max(magnet.outer_radius_mm for magnet in geom.magnets)
    else:
        airgap_inner_radius_mm = config.rotor.OD_mm / 2.0
    stator_inner_radius_mm = config.stator.ID_mm / 2.0
    airgap_outer_radius_mm = stator_inner_radius_mm
    magnet_outer_radius_mm = airgap_inner_radius_mm
    slot_outer_radius_mm = _slot_outer_radius_mm(geom)
    outer_rotor_info = None
    if is_outer_rotor(config):
        # The stator sits inside: the gap band and steel sampling radii come from
        # the IR, and A=0 holds exactly on its tagged rotor-OD and hub-bore curves.
        if dirichlet_nodes is None:
            raise GmshMeshQAError("An outer-rotor geometry must tag its A=0 boundary curves")
        airgap_inner_radius_mm = float(ir.metadata["airgap_stator_side_radius_mm"])
        airgap_outer_radius_mm = float(ir.metadata["airgap_rotor_side_radius_mm"])
        magnet_outer_radius_mm = airgap_outer_radius_mm
        outer_rotor_info = {
            "tooth_sample_radius_mm": float(ir.metadata["tooth_sample_radius_mm"]),
            "yoke_sample_radius_mm": float(ir.metadata["yoke_sample_radius_mm"]),
        }
    region_contracts = []
    for region in ir.regions:
        entry: dict[str, Any] = {
            "id": region.region_id,
            "kind": _ir_solve_region_kind(region),
            "geometry_ir_kind": region.kind,
            "material": region.material_key,
            "motion_group": region.motion_group,
        }
        if region.source_group is not None:
            entry["source_group"] = region.source_group
        entry.update(_magnet_contract(region.region_id, magnetization_by_region, radial_field_by_region))
        current_density = current_density_by_region.get(region.region_id)
        if current_density is not None:
            entry["current_density_a_per_m2"] = current_density
        winding = _winding_contract_metadata(
            config,
            region,
            current_density,
            geom,
            coil_side_area_mm2.get(region.region_id),
        )
        if winding is not None:
            entry["winding"] = winding
        region_contracts.append(entry)

    mesh_info = {
        "num_nodes": len(nodes_mm),
        "num_triangles": len(triangles),
        "pole_pitch_deg": 360.0 / max(1, config.rotor.pole_count),
        "n_pole_pitches": sector.symmetry.n_pole_pitches if sector is not None else config.rotor.pole_count,
        "total_span_deg": sector.symmetry.span_deg if sector is not None else 360.0,
        "angular_divisions": 0,
        "radial_rings": 0,
        "mesh_density": f"gmsh_{density}",
        **_gmsh_refinement_profile_metadata(config),
        **_gmsh_mesh_size_metadata(config, builder.base_lc_mm),
        "corner_refinement": refined_gmsh,
        "radial_layers": ["geometry_ir"],
        "physics_aware_refinement": True,
        "refinement_features": sorted(
            set(builder.points_by_feature.keys()) | set(builder.curves_by_feature.keys())
        ),
        "geometry_ir_version": ir.version,
        "airgap_inner_radius_mm": airgap_inner_radius_mm,
        "airgap_outer_radius_mm": airgap_outer_radius_mm,
        "mesh_source": "gmsh",
        "mesh_source_detail": "triangle_stator_gmsh_rotor" if triangle_stator else "geometry_ir",
        "magnet_outer_radius_mm": magnet_outer_radius_mm,
        "magnet_embrace": config.rotor.magnet_embrace,
        "stator_inner_radius_mm": stator_inner_radius_mm,
        "stator_slot_outer_radius_mm": slot_outer_radius_mm,
        "stator_outer_radius_mm": stator_outer_radius_mm,
        "topology_provenance": build_topology_provenance(config),
        "gmsh_physical_names": {
            region.region_id: _gmsh_physical_name(region) for region in ir.regions
        },
    }
    if outer_rotor_info is not None:
        mesh_info["rotor_layout"] = "outer"
        mesh_info["outer_rotor"] = outer_rotor_info
    if sector is not None:
        mesh_info["sector"] = {
            "repeats": sector.symmetry.repeats,
            "anti_periodic": sector.symmetry.anti_periodic,
            "slots": sector.symmetry.slots_per_sector,
            "stator_start_deg": math.degrees(sector.stator_start_rad),
            "rotor_start_deg": math.degrees(sector.rotor_start_rad),
            "mid_gap_radius_mm": sector.mid_gap_radius_mm,
        }
        if sector.first_tooth_rad is not None:
            mesh_info["sector"]["first_tooth_deg"] = math.degrees(sector.first_tooth_rad)
            mesh_info["sector"]["min_mid_gap_offset_mm"] = sector.min_mid_gap_offset_mm
            mesh_info["sector"]["snap_moves"] = sector.snap_moves
    elif sector_fallback is not None:
        mesh_info["sector_fallback_reason"] = sector_fallback
    artifact = {
        "mesh": {
            "nodes": nodes_mm,
            "length_units": "mm",
            "triangles": triangles,
            "regions": solve_regions,
            "boundary_nodes": (
                dirichlet_nodes if triangle_stator or outer_rotor_info is not None
                else _outer_boundary_nodes(nodes_mm, stator_outer_radius_mm)
            ),
            "sector_edge_pairs": sector_edge_pairs or [],
            "info": mesh_info,
        },
        "element_region_ids": element_region_ids,
        "element_magnetization": element_magnetization,
        "element_current_density_a_per_m2": element_current_density,
        "topology_provenance": build_topology_provenance(config),
        "rotor_angle_mech_deg": rotor_angle_deg,
        "physics_contract": {
            "version": "magneto2d_imported_physics/v0",
            "topology_hint": config.topology,
            "geometry_ir_version": ir.version,
            "units": {
                "length": "mm",
                "angle": "deg",
                "current_density": "A_per_m2",
                "magnetization_angle": "deg",
            },
            "motion": {
                "rotor_angle_mech_deg": rotor_angle_deg,
                "rotor_state": "baked_in_mesh",
                **({"slot_shape": config.stator.slot_shape} if config.stator.slot_shape != "parallel_tooth" else {}),
                **({"magnet_shape": config.rotor.magnet_shape} if config.rotor.magnet_shape != "arc" else {}),
            },
            "boundary_policy": {
                "outer_boundary": "dirichlet_az_zero",
                "sector_edges": (
                    "none" if sector is None
                    else "anti_periodic" if sector.symmetry.anti_periodic else "periodic"
                ),
            },
            "regions": region_contracts,
            "provenance": {
                "mesh_source": "gmsh",
                "geometry_source": ir.version,
                "topology_provenance": build_topology_provenance(config),
                "region_source": "geometry_ir",
                "current_density_source": "geometry_ir_winding_table",
                "magnetization_source": "geometry_ir",
                "material_assignment_source": "geometry_ir",
                "element_region_sources": [
                    "gmsh_physical_surface" if region_by_id[r].motion_group == "rotor" else "triangle_region"
                    for r in element_region_ids
                ] if triangle_stator else ["gmsh_physical_surface"] * len(triangles),
                "element_current_density_sources": [
                    "geometry_ir_winding_table"
                    if region_by_id[region_id].kind == "SlotWinding"
                    else "none"
                    for region_id in element_region_ids
                ],
                "element_magnetization_sources": [
                    "geometry_ir"
                    if region_by_id[region_id].kind == "Magnet"
                    else "none"
                    for region_id in element_region_ids
                ],
                "element_material_sources": ["geometry_ir"] * len(triangles),
            },
        },
    }
    reference = reference_model(config)
    if reference is not None and reference.exact_currents is not None:
        reference.exact_currents(artifact, config, rotor_angle_deg)
    return artifact


def _current_density_by_ir_region(
    config: MotorConfig,
    ir: GeometryIR,
    rotor_angle_mech_deg: float,
    coil_side_area_mm2: dict[str, float],
) -> dict[str, float]:
    """Each winding region's J: its turn share of the slot's ampere-turns over its meshed area."""
    excitation = ExcitationState.from_motor_config(config, rotor_angle_mech_deg)
    out: dict[str, float] = {}
    for region in ir.regions:
        if region.kind != "SlotWinding":
            continue
        side = region.resolved_winding_spec
        if side is None:
            raise GmshMeshQAError(f"Missing winding assignment for {region.region_id}")
        out[region.region_id] = excitation.current_density_for_winding(
            side, area_mm2=coil_side_area_mm2.get(region.region_id, 0.0)
        )
    return out


def _winding_contract_metadata(
    config: MotorConfig,
    region: GeometryIRRegion,
    current_density_a_per_m2: float | None,
    geom: MotorGeometry,
    area_mm2: float | None = None,
) -> dict[str, Any] | None:
    if region.kind != "SlotWinding":
        return None

    metadata: dict[str, Any] = {
        "winding_type": config.winding.type,
        "turns_per_coil": config.winding.turns_per_coil,
        "layers": config.winding.layers,
        "parallel_paths": config.winding.parallel_paths,
        "current_density_source": "geometry_ir_winding_table",
        "turn_fraction": 1.0,
    }
    if config.winding.coil_span is not None:
        metadata["coil_span"] = config.winding.coil_span
    if current_density_a_per_m2 is not None:
        metadata["current_density_a_per_m2"] = float(current_density_a_per_m2)
    if area_mm2 is not None:
        # The meshed area this coil side's ampere-turns are spread over;
        # cache rotation and re-bake reuse it.
        metadata["area_mm2"] = float(area_mm2)

    side = region.resolved_winding_spec
    if side is None:
        raise GmshMeshQAError(f"Missing winding assignment for {region.region_id}")
    metadata.update(phase=side.phase, direction=side.direction, slot_index=side.slot_index)
    if side.turn_fraction != 1.0 or ":layer" in (region.source_group or ""):
        metadata.update(layer=side.layer, turn_fraction=side.turn_fraction)
    else:
        slot = next((slot for slot in geom.slots if slot.slot_index == side.slot_index), None)
        if slot is not None:
            metadata["layer"] = int(getattr(slot, "layer", 1))

    return metadata


def _validate_gmsh_ir_solve_mesh_artifact(
    artifact: dict[str, Any],
    ir: GeometryIR,
    *,
    min_quality: float = 0.01,
) -> dict[str, Any]:
    mesh = artifact["mesh"]
    nodes = mesh["nodes"]
    triangles = mesh["triangles"]
    solve_regions = mesh["regions"]
    element_region_ids = artifact["element_region_ids"]
    if not triangles or len(solve_regions) != len(triangles):
        raise GmshMeshQAError("Gmsh mesh has missing or mismatched element regions")
    if len(element_region_ids) != len(triangles):
        raise GmshMeshQAError("Gmsh mesh has missing element_region_ids")
    region_by_id = {region.region_id: region for region in ir.regions}
    unknown = sorted(set(element_region_ids) - set(region_by_id))
    if unknown:
        raise GmshMeshQAError(f"Gmsh mesh has unknown region ids: {unknown}")

    component_sizes = _mesh_component_sizes(len(nodes), triangles)
    if len(component_sizes) != 1:
        raise GmshMeshQAError(
            f"Gmsh mesh is disconnected: components={component_sizes}"
        )

    qualities = [_triangle_quality(nodes, tri) for tri in triangles]
    min_observed = min(qualities)
    if min_observed < min_quality:
        raise GmshMeshQualityError(
            f"Gmsh mesh quality below threshold: min={min_observed:.5f}, "
            f"threshold={min_quality:.5f}"
        )

    element_magnetization = artifact.get("element_magnetization")
    if not isinstance(element_magnetization, list) or len(element_magnetization) != len(triangles):
        raise GmshMeshQAError("Gmsh mesh missing element_magnetization metadata")
    element_current_density = artifact.get("element_current_density_a_per_m2")
    if not isinstance(element_current_density, list) or len(element_current_density) != len(triangles):
        raise GmshMeshQAError("Gmsh mesh missing element_current_density metadata")

    region_counts: dict[str, int] = {}
    area_by_region_id = {region.region_id: 0.0 for region in ir.regions}
    for idx, region_id in enumerate(element_region_ids):
        region = region_by_id[region_id]
        region_counts[region.kind] = region_counts.get(region.kind, 0) + 1
        area_by_region_id[region_id] += abs(_signed_area(nodes, triangles[idx]))
        if region.kind == "Magnet" and element_magnetization[idx] is None:
            raise GmshMeshQAError(f"Magnet element {idx} lacks magnetization")
        if region.kind == "SlotWinding" and element_current_density[idx] is None:
            raise GmshMeshQAError(f"SlotWinding element {idx} lacks current density")
    required_kinds = {"RotorCore", "Magnet", "Airgap", "StatorYoke", "SlotWinding"}
    missing = sorted(kind for kind in required_kinds if region_counts.get(kind, 0) <= 0)
    if missing:
        raise GmshMeshQAError(f"Gmsh mesh missing required region kinds: {missing}")

    for region in ir.regions:
        solve_kind = _ir_solve_region_kind(region)
        if not _material_key_compatible_with_solve_kind(solve_kind, region.material_key):
            raise GmshMeshQAError(
                f"Region '{region.region_id}' material key '{region.material_key}' "
                f"is not accepted by the solver for kind '{solve_kind}'"
            )

    area_delta_pct: dict[str, float] = {}
    for region in ir.regions:
        if region.area_mm2 <= 1.0e-9:
            continue
        actual_area = area_by_region_id.get(region.region_id, 0.0)
        delta_pct = abs(actual_area - region.area_mm2) / region.area_mm2 * 100.0
        area_delta_pct[region.region_id] = delta_pct
        tolerance_pct = 5.0
        tolerance_mm2 = 0.5
        if delta_pct > tolerance_pct and abs(actual_area - region.area_mm2) > tolerance_mm2:
            raise GmshMeshQAError(
                f"Gmsh mesh region area mismatch for {region.region_id}: "
                f"expected={region.area_mm2:.6g}mm^2 actual={actual_area:.6g}mm^2 "
                f"delta={delta_pct:.3f}%"
            )

    return {
        "status": "pass",
        "min_triangle_quality": min_observed,
        "min_quality_threshold": min_quality,
        "connected_components": len(component_sizes),
        "component_sizes": component_sizes,
        "region_counts": region_counts,
        "max_region_area_delta_pct": max(area_delta_pct.values(), default=0.0),
        "region_area_delta_pct": area_delta_pct,
    }


def _mesh_component_sizes(node_count: int, triangles: list[list[int]]) -> list[int]:
    adjacency: list[set[int]] = [set() for _ in range(node_count)]
    referenced: set[int] = set()
    for i, j, k in triangles:
        referenced.update((i, j, k))
        adjacency[i].update((j, k))
        adjacency[j].update((i, k))
        adjacency[k].update((i, j))
    seen: set[int] = set()
    sizes: list[int] = []
    for start in sorted(referenced):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        size = 0
        while stack:
            node = stack.pop()
            size += 1
            for neighbor in adjacency[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        sizes.append(size)
    return sorted(sizes, reverse=True)


def _triangle_quality(nodes: list[list[float]], tri: list[int]) -> float:
    i, j, k = tri
    a = _distance(nodes[j], nodes[k])
    b = _distance(nodes[i], nodes[k])
    c = _distance(nodes[i], nodes[j])
    area = abs(_signed_area(nodes, tri))
    denom = a * a + b * b + c * c
    if denom <= 1.0e-18:
        return 0.0
    return 4.0 * math.sqrt(3.0) * area / denom


def _distance(p: list[float], q: list[float]) -> float:
    return math.hypot(p[0] - q[0], p[1] - q[1])


def _rotate_magnets_in_place(geom: MotorGeometry, rotor_angle_rad: float) -> None:
    if abs(rotor_angle_rad) <= 1.0e-12:
        return
    for magnet in geom.magnets:
        magnet.center_angle_rad += rotor_angle_rad
        magnet.magnetization_angle_deg = (magnet.magnetization_angle_deg + math.degrees(rotor_angle_rad)) % 360.0
        if magnet.corners_mm is not None:
            magnet.corners_mm = _rotate_points(magnet.corners_mm, rotor_angle_rad)
        if magnet.pocket_corners_mm is not None:
            magnet.pocket_corners_mm = _rotate_points(
                magnet.pocket_corners_mm,
                rotor_angle_rad,
            )
        if magnet.pocket_label_mm is not None:
            magnet.pocket_label_mm = _rotate_point(magnet.pocket_label_mm, rotor_angle_rad)
    for pocket in geom.rotor_air_pockets:
        pocket.corners_mm = _rotate_points(pocket.corners_mm, rotor_angle_rad)
        if pocket.label_mm is not None:
            pocket.label_mm = _rotate_point(pocket.label_mm, rotor_angle_rad)


def _rotate_points(
    points: tuple[tuple[float, float], ...],
    angle_rad: float,
) -> tuple[tuple[float, float], ...]:
    return tuple(_rotate_point(point, angle_rad) for point in points)


def _rotate_point(point: tuple[float, float], angle_rad: float) -> tuple[float, float]:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    x, y = point
    return (x * c - y * s, x * s + y * c)


def _build_gmsh_surfaces(builder: _GmshGeometryBuilder, geom: MotorGeometry) -> None:
    magnet_outer_radius = max((m.outer_radius_mm for m in geom.magnets), default=geom.rotor_OD_r)
    slot_outer_radius = _slot_outer_radius_mm(geom)
    base_breakpoints = _uniform_angles(max(geom.slot_count * 2, geom.pole_count * 4, 48))
    airgap_lc = _feature_lc_mm(builder.base_lc_mm, "airgap")

    for a0, a1 in _angle_pairs(base_breakpoints):
        builder.disk_sector(geom.rotor_OD_r, a0, a1, "rotor_core")

    magnet_edges: list[float] = []
    for magnet in geom.magnets:
        magnet_edges.extend(
            [
                magnet.center_angle_rad - magnet.half_width_rad,
                magnet.center_angle_rad + magnet.half_width_rad,
            ]
        )
    magnet_breakpoints = _merged_angles(base_breakpoints + magnet_edges)
    for a0, a1 in _angle_pairs(magnet_breakpoints):
        mid = 0.5 * (a0 + a1)
        region = "magnet" if _is_magnet_angle(mid, geom) else "inter_pole_gap"
        builder.annular_sector(geom.rotor_OD_r, magnet_outer_radius, a0, a1, region)

    slot_inner_edges: list[float] = []
    slot_outer_edges: list[float] = []
    for slot in geom.slots:
        slot_inner_edges.extend(slot.edge_angles_at_radius(slot.inner_radius_mm))
        slot_outer_edges.extend(slot.edge_angles_at_radius(slot.outer_radius_mm))
    airgap_breakpoints = _merged_angles(base_breakpoints + magnet_edges + slot_inner_edges)
    for a0, a1 in _angle_pairs(airgap_breakpoints):
        builder.annular_sector(
            magnet_outer_radius,
            geom.stator_ID_r,
            a0,
            a1,
            "airgap",
            point_feature="airgap_interface",
            point_lc_mm=airgap_lc,
            inner_curve_feature="airgap_band",
            outer_curve_feature="airgap_band",
            radial_curve_feature="airgap_radial_split",
        )

    if geom.slots:
        for slot in geom.slots:
            inner_left, inner_right = slot.edge_angles_at_radius(slot.inner_radius_mm)
            outer_left, outer_right = slot.edge_angles_at_radius(slot.outer_radius_mm)
            builder.tapered_sector(
                slot.inner_radius_mm,
                slot.outer_radius_mm,
                inner_left,
                inner_right,
                outer_left,
                outer_right,
                "slot_winding",
                inner_curve_feature="slot_mouth",
            )

        for idx, slot in enumerate(geom.slots):
            next_slot = geom.slots[(idx + 1) % len(geom.slots)]
            inner_start = slot.edge_angles_at_radius(slot.inner_radius_mm)[1]
            inner_end = next_slot.edge_angles_at_radius(next_slot.inner_radius_mm)[0]
            outer_start = slot.edge_angles_at_radius(slot.outer_radius_mm)[1]
            outer_end = next_slot.edge_angles_at_radius(next_slot.outer_radius_mm)[0]
            builder.tapered_sector(
                slot.inner_radius_mm,
                slot.outer_radius_mm,
                inner_start,
                inner_end,
                outer_start,
                outer_end,
                "stator_tooth",
                inner_curve_feature="tooth_tip",
            )
    elif slot_outer_radius > geom.stator_ID_r + 1.0e-9:
        for a0, a1 in _angle_pairs(base_breakpoints):
            builder.annular_sector(geom.stator_ID_r, slot_outer_radius, a0, a1, "stator_tooth")

    yoke_breakpoints = _merged_angles(base_breakpoints + slot_outer_edges)
    for a0, a1 in _angle_pairs(yoke_breakpoints):
        builder.annular_sector(slot_outer_radius, geom.stator_OD_r, a0, a1, "stator_yoke")


def _mark_gmsh_physics_features(builder: _GmshGeometryBuilder, geom: MotorGeometry) -> None:
    magnet_lc = _feature_lc_mm(builder.base_lc_mm, "magnet_corner")
    for magnet in geom.magnets:
        if magnet.corners_mm is not None:
            for x_mm, y_mm in magnet.corners_mm:
                builder.point(
                    math.hypot(x_mm, y_mm),
                    math.atan2(y_mm, x_mm),
                    magnet_lc,
                    "magnet_corner",
                )
            continue
        for radius in (magnet.inner_radius_mm, magnet.outer_radius_mm):
            for theta in (
                magnet.center_angle_rad - magnet.half_width_rad,
                magnet.center_angle_rad + magnet.half_width_rad,
            ):
                builder.point(radius, theta, magnet_lc, "magnet_corner")

    slot_lc = _feature_lc_mm(builder.base_lc_mm, "slot_mouth")
    tooth_corner_lc = _feature_lc_mm(builder.base_lc_mm, "slot_tooth_corner")
    for slot in geom.slots:
        for theta in slot.edge_angles_at_radius(slot.inner_radius_mm):
            builder.point(slot.inner_radius_mm, theta, slot_lc, "slot_mouth")
            builder.point(
                slot.inner_radius_mm,
                theta,
                tooth_corner_lc,
                "slot_tooth_corner",
            )
        for theta in slot.edge_angles_at_radius(slot.outer_radius_mm):
            builder.point(
                slot.outer_radius_mm,
                theta,
                tooth_corner_lc,
                "slot_tooth_corner",
            )

def _gmsh_corner_refinement_enabled(config: MotorConfig) -> bool:
    solve_params = getattr(config, "solve_params", None)
    if solve_params is None:
        return False
    return (
        str(getattr(solve_params, "mesher", "") or "").lower() in {"gmsh", "triangle", "magnetomesh"}
        and bool(getattr(solve_params, "corner_refinement", False))
    )


def _load_gmsh_mesh_profile_config() -> tuple[dict[str, Any], str]:
    raw = _GMSH_MESH_PROFILE_CONFIG_PATH.read_bytes()
    try:
        document = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Invalid Gmsh mesh profile JSON in {_GMSH_MESH_PROFILE_CONFIG_REPO_PATH}: {exc}"
        ) from exc
    if not isinstance(document, dict):
        raise RuntimeError(
            f"Gmsh mesh profile config {_GMSH_MESH_PROFILE_CONFIG_REPO_PATH} must be a JSON object"
        )
    return document, hashlib.sha256(raw).hexdigest()


def _gmsh_refined_profile_name() -> str:
    document, _ = _load_gmsh_mesh_profile_config()
    name = document.get("active_experimental_profile")
    if not isinstance(name, str) or not name:
        raise RuntimeError(
            "Gmsh mesh profile config must define non-empty active_experimental_profile"
        )
    return name


def _gmsh_refined_mesh_profile() -> dict[str, Any]:
    document, _ = _load_gmsh_mesh_profile_config()
    profiles = document.get("profiles")
    if not isinstance(profiles, dict):
        raise RuntimeError("Gmsh mesh profile config must define a profiles object")
    profile_name = _gmsh_refined_profile_name()
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        raise RuntimeError(f"Gmsh mesh profile {profile_name!r} is missing or invalid")
    return profile


def _gmsh_profile_section(profile: dict[str, Any], section: str) -> dict[str, Any]:
    value = profile.get(section)
    if not isinstance(value, dict):
        raise RuntimeError(f"Gmsh mesh profile section {section!r} is missing or invalid")
    return value


def _gmsh_profile_number(profile: dict[str, Any], section: str, key: str) -> float:
    value = _gmsh_profile_section(profile, section).get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuntimeError(
            f"Gmsh mesh profile value {section}.{key} must be numeric"
        )
    return float(value)


def _gmsh_profile_int(profile: dict[str, Any], section: str, key: str) -> int:
    value = _gmsh_profile_number(profile, section, key)
    rounded = int(value)
    if rounded != value:
        raise RuntimeError(
            f"Gmsh mesh profile value {section}.{key} must be an integer"
        )
    return rounded


def _gmsh_refinement_profile_metadata(config: MotorConfig) -> dict[str, Any]:
    if not _gmsh_corner_refinement_enabled(config):
        return {"gmsh_refinement_profile": "default"}
    document, digest = _load_gmsh_mesh_profile_config()
    profile = _gmsh_refined_mesh_profile()
    return {
        "gmsh_refinement_profile": _gmsh_refined_profile_name(),
        "gmsh_refinement_profile_version": str(profile.get("version") or "unversioned"),
        "gmsh_refinement_profile_schema_version": document.get("schema_version"),
        "gmsh_refinement_profile_config_path": _GMSH_MESH_PROFILE_CONFIG_REPO_PATH,
        "gmsh_refinement_profile_config_sha256": digest,
    }


def _is_v_shape_ipm(config: MotorConfig) -> bool:
    rotor = getattr(config, "rotor", None)
    return str(config.topology).upper() == "IPM" and getattr(rotor, "ipm_topology", None) == "v_shape"


def _v_shape_corner_patch() -> tuple[float, float, float, int]:
    """Size, radius, transition (mm) and sampling of the V-shape corner patch."""
    profile = _gmsh_refined_mesh_profile()
    return (
        _gmsh_profile_number(profile, "v_shape_magnet_corner", "size_mm"),
        _gmsh_profile_number(profile, "v_shape_magnet_corner", "core_radius_mm"),
        _gmsh_profile_number(profile, "v_shape_magnet_corner", "transition_mm"),
        _gmsh_profile_int(profile, "v_shape_magnet_corner", "sampling"),
    )


def _reference_mesh_sizes(config: MotorConfig, density: str | None = None):
    """The element sizes a drawn reference names for a mesh level; None for other designs."""
    reference = reference_model(config)
    if reference is None or reference.mesh_sizes is None:
        return None
    return reference.mesh_sizes(density or getattr(getattr(config, "solve_params", None), "mesh_density", None) or "normal")


def _magnet_corner_patch(config: MotorConfig) -> tuple[float, float, float, int] | None:
    """Size, radius, transition (mm) and sampling of the wide fine patch round magnet and pocket corners, if any."""
    sizes = _reference_mesh_sizes(config)
    if sizes is not None:
        # A drawing's outline points are not all corners, so it names its own patch.
        return None if sizes.corner_patch_mm is None else (*sizes.corner_patch_mm, _v_shape_corner_patch()[3])
    return _v_shape_corner_patch() if _is_v_shape_ipm(config) else None


def _gmsh_mesh_size_metadata(config: MotorConfig, base_lc_mm: float) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "gmsh_base_lc_mm": base_lc_mm,
        "gmsh_far_lc_mm": base_lc_mm,
    }
    if _gmsh_corner_refinement_enabled(config):
        profile = _gmsh_refined_mesh_profile()
        metadata["gmsh_far_lc_mm"] = _gmsh_refined_far_lc_mm(profile, base_lc_mm)
    patch = _magnet_corner_patch(config)
    if patch is not None:
        metadata["gmsh_v_shape_corner_patch_mm"] = {"size": patch[0], "radius": patch[1]}
    return metadata


def _gmsh_refined_far_lc_mm(profile: dict[str, Any], base_lc_mm: float) -> float:
    """Slightly coarser target away from airgap/corner physics hotspots."""

    return base_lc_mm * _gmsh_profile_number(profile, "far_field", "max_lc_base_scale")


def _gmsh_refined_corner_threshold(
    profile: dict[str, Any],
    *,
    base_lc_mm: float,
    airgap_width_mm: float,
) -> tuple[float, float, float, int]:
    corner_size = max(
        _gmsh_profile_number(profile, "corner", "size_floor_mm"),
        min(
            _gmsh_profile_number(profile, "corner", "size_cap_mm"),
            base_lc_mm * _gmsh_profile_number(profile, "corner", "size_base_scale"),
            airgap_width_mm
            * _gmsh_profile_number(profile, "corner", "size_airgap_width_scale"),
        ),
    )
    dist_min = max(
        _gmsh_profile_number(profile, "corner", "core_radius_mm"),
        corner_size * _gmsh_profile_number(profile, "corner", "core_size_multiplier"),
        base_lc_mm * _gmsh_profile_number(profile, "corner", "core_base_scale"),
    )
    dist_max = max(
        _gmsh_profile_number(profile, "corner", "influence_radius_mm"),
        dist_min + base_lc_mm * _gmsh_profile_number(profile, "corner", "transition_base_scale"),
    )
    return (
        corner_size,
        dist_min,
        dist_max,
        _gmsh_profile_int(profile, "corner", "sampling"),
    )


def _gmsh_refined_shaft_threshold(
    profile: dict[str, Any],
    *,
    base_lc_mm: float,
    shaft_radius_mm: float,
) -> tuple[float, float, float, int]:
    shaft_size = max(
        _gmsh_profile_number(profile, "shaft_bore", "size_floor_mm"),
        min(
            _gmsh_profile_number(profile, "shaft_bore", "size_cap_mm"),
            base_lc_mm
            * _gmsh_profile_number(profile, "shaft_bore", "size_base_scale"),
            shaft_radius_mm
            * _gmsh_profile_number(profile, "shaft_bore", "size_radius_scale"),
        ),
    )
    shaft_dist_min = max(
        shaft_size
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_min_size_multiplier",
        ),
        shaft_radius_mm
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_min_radius_scale",
        ),
    )
    shaft_dist_max = max(
        shaft_size
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_max_size_multiplier",
        ),
        base_lc_mm
        * _gmsh_profile_number(profile, "shaft_bore", "dist_max_base_scale"),
        shaft_radius_mm
        * _gmsh_profile_number(
            profile,
            "shaft_bore",
            "dist_max_radius_scale",
        ),
    )
    return (
        shaft_size,
        shaft_dist_min,
        shaft_dist_max,
        _gmsh_profile_int(profile, "shaft_bore", "sampling"),
    )


def _apply_gmsh_refined_size_options(*, min_lc_mm: float, max_lc_mm: float) -> None:
    api = _mesh_api()
    api.option.setNumber("Mesh.MeshSizeMin", min_lc_mm)
    api.option.setNumber("Mesh.MeshSizeMax", max_lc_mm)
    api.option.setNumber("Mesh.MeshSizeFromPoints", 0)
    api.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
    api.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)


def _airgap_width_mm(geom: MotorGeometry, config: MotorConfig, outer_rotor_gap_mm: float | None) -> float:
    if outer_rotor_gap_mm is not None:
        return max(0.05, outer_rotor_gap_mm)
    magnet_outer_radius = max(
        (m.outer_radius_mm for m in geom.magnets),
        default=geom.rotor_OD_r,
    )
    # Only surface magnets extend the physical rotor/air-gap interface. IPM
    # magnets are embedded inside the rotor, so using their outermost corner
    # radius exaggerates the gap and can leave a one-element radial bridge in
    # narrow IPM air gaps.
    airgap_inner_radius = (
        magnet_outer_radius
        if str(config.topology).upper() == "SPM"
        else geom.rotor_OD_r
    )
    return max(0.05, geom.stator_ID_r - airgap_inner_radius)


def _apply_magnetomesh_size_fields(
    builder: _GmshGeometryBuilder,
    geom: MotorGeometry,
    config: MotorConfig,
    density: str,
    airgap_width_mm: float,
    feature_size_scale: float,
) -> dict[str, Any]:
    """MagnetoMesh's own sizes (backend/magnetomesh_sizes.py) as background fields.

    Returns the sizes for the mesh's record.
    """
    slot_points = _slot_corner_points(builder, config)
    where = {
        "gap": {"curves": sorted(builder.curves_by_feature.get("airgap_band", set()))},
        "magnet_corner": {"points": sorted(builder.points_by_feature.get("magnet_corner", set()))},
        "slot_corner": {"points": slot_points},
        "shaft": {"curves": sorted(builder.curves_by_feature.get("shaft_bore", set()))},
    }
    tip = None
    if _surface_block_mesh(config):
        tip = _surface_block_tip_mm(density, _base_lc_mm(config, density))
    sizes = [
        field
        for field in size_fields(
            config,
            density,
            gap_mm=airgap_width_mm,
            shaft_radius_mm=geom.shaft_r,
            slot_tip_mm=tip,
            scale=feature_size_scale,
        )
        if any(where[field.feature].values())
    ]
    fields = [
        _add_threshold_field(
            **where[field.feature],
            size_min_mm=field.size_mm,
            size_max_mm=builder.base_lc_mm,
            dist_min_mm=field.reach_mm,
            dist_max_mm=field.end_mm,
            sampling=80,
        )
        for field in sizes
    ]
    api = _mesh_api()
    api.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 0)
    min_field = api.model.mesh.field.add("Min")
    api.model.mesh.field.setNumbers(min_field, "FieldsList", fields)
    api.model.mesh.field.setAsBackgroundMesh(min_field)
    return {
        "magnetomesh_bulk_size_mm": builder.base_lc_mm,
        "magnetomesh_size_fields_mm": [
            {"feature": field.feature, "size": field.size_mm, "reach": field.reach_mm, "end": field.end_mm}
            for field in sizes
        ],
    }


def _slot_corner_points(builder: _GmshGeometryBuilder, config: MotorConfig) -> list[int]:
    points = sorted(
        builder.points_by_feature.get("slot_mouth", set())
        | builder.points_by_feature.get("slot_tooth_corner", set())
    )
    if _surface_block_mesh(config) and is_outer_rotor(config):
        # Only the exposed shoe corners need this resolution. A
        # two-layer slot also has winding split points on the OD.
        radius = config.stator.OD_mm / 2
        points = [tag for tag in points if math.isclose(math.hypot(*builder.point_xy[tag]), radius, abs_tol=1e-6)]
    return points


def _surface_block_tip_mm(density: str | None, base_lc_mm: float) -> float:
    return min(0.01 if density in {"fine", "very_fine"} else 0.02, base_lc_mm / 30)


def _apply_gmsh_physics_mesh_fields(
    builder: _GmshGeometryBuilder,
    geom: MotorGeometry,
    config: MotorConfig,
    airgap_width_mm: float | None = None,
    feature_size_scale: float = 1.0,
) -> None:
    """Local size fields at the air gap and physics features.

    ``airgap_width_mm`` overrides the inner-rotor gap read from ``geom``; an
    outer rotor passes its gap from the geometry IR. ``feature_size_scale``
    scales the smallest size of every feature field (``ROTOR_LOSS_FEATURE_SIZE_SCALE``).
    """
    fields: list[int] = []
    base_lc = builder.base_lc_mm
    refined_corner_profile = _gmsh_corner_refinement_enabled(config)
    refined_profile = _gmsh_refined_mesh_profile() if refined_corner_profile else None
    far_lc = (
        _gmsh_refined_far_lc_mm(refined_profile, base_lc)
        if refined_profile is not None
        else base_lc
    )
    airgap_width = _airgap_width_mm(geom, config, airgap_width_mm)

    airgap_curves = sorted(builder.curves_by_feature.get("airgap_band", set()))
    if airgap_curves:
        if refined_profile is not None:
            # The experimental corner profile now shifts density budget from
            # the smooth airgap band into local PM/slot corner patches.
            airgap_base_size = base_lc * _gmsh_profile_number(
                refined_profile,
                "airgap",
                "size_base_scale",
            )
            airgap_width_size = airgap_width * _gmsh_profile_number(
                refined_profile,
                "airgap",
                "size_width_scale",
            )
            airgap_size = max(
                _gmsh_profile_number(refined_profile, "airgap", "size_floor_mm"),
                min(airgap_base_size, airgap_width_size),
            )
            airgap_dist_max = max(
                base_lc
                * _gmsh_profile_number(refined_profile, "airgap", "dist_max_base_scale"),
                airgap_width
                * _gmsh_profile_number(refined_profile, "airgap", "dist_max_width_scale"),
            )
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    curves=airgap_curves,
                    size_min_mm=airgap_size,
                    size_max_mm=far_lc,
                    dist_min_mm=airgap_width
                    * _gmsh_profile_number(refined_profile, "airgap", "dist_min_width_scale"),
                    dist_max_mm=airgap_dist_max,
                    sampling=_gmsh_profile_int(refined_profile, "airgap", "sampling"),
                )
            )
        else:
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    curves=airgap_curves,
                    size_min_mm=min(
                        _feature_lc_mm(base_lc, "airgap"),
                        airgap_width * 0.65,
                        base_lc * 0.19,
                    ),
                    size_max_mm=base_lc,
                    dist_min_mm=airgap_width * 0.60,
                    dist_max_mm=max(base_lc * 1.6, airgap_width * 2.2),
                    sampling=140,
                )
            )

    magnet_points = sorted(builder.points_by_feature.get("magnet_corner", set()))
    if magnet_points:
        if refined_profile is not None:
            corner_size, corner_dist_min, corner_dist_max, corner_sampling = (
                _gmsh_refined_corner_threshold(
                    refined_profile,
                    base_lc_mm=base_lc,
                    airgap_width_mm=airgap_width,
                )
            )
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=magnet_points,
                    size_min_mm=corner_size,
                    size_max_mm=far_lc,
                    dist_min_mm=corner_dist_min,
                    dist_max_mm=corner_dist_max,
                    sampling=corner_sampling,
                )
            )
        else:
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=magnet_points,
                    size_min_mm=_feature_lc_mm(base_lc, "magnet_corner"),
                    size_max_mm=base_lc,
                    dist_min_mm=max(airgap_width * 0.35, base_lc * 0.20),
                    dist_max_mm=max(base_lc * 1.15, airgap_width * 1.6),
                    sampling=80,
                )
            )

    corner_patch = _magnet_corner_patch(config) if magnet_points else None
    if corner_patch is not None:
        # V-shape rotors: leakage through the bridges depends on the field in
        # the steel around each pocket corner, not only at the corner itself.
        # Without a fine mesh over this wider patch, torque and back EMF read
        # several percent high (#285), so it applies with or without the
        # Corner refinement option.
        patch_size, patch_radius, patch_transition, patch_sampling = corner_patch
        fields.append(
            _add_threshold_field(
                size_min_scale=feature_size_scale,
                points=magnet_points,
                size_min_mm=patch_size,
                size_max_mm=far_lc,
                dist_min_mm=patch_radius,
                dist_max_mm=patch_radius + patch_transition,
                sampling=patch_sampling,
            )
        )

    slot_points = _slot_corner_points(builder, config)
    if slot_points:
        if refined_profile is not None:
            slot_size, corner_dist_min, corner_dist_max, corner_sampling = (
                _gmsh_refined_corner_threshold(
                    refined_profile,
                    base_lc_mm=base_lc,
                    airgap_width_mm=airgap_width,
                )
            )
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=slot_points,
                    size_min_mm=slot_size,
                    size_max_mm=far_lc,
                    dist_min_mm=corner_dist_min,
                    dist_max_mm=corner_dist_max,
                    sampling=corner_sampling,
                )
            )
        elif _surface_block_mesh(config):
            # The slot opening is a re-entrant corner in the air domain.
            # Refine locally and grade out to the background size. Global
            # refinement alone leaves the small cogging residual mesh-sensitive.
            tip = _surface_block_tip_mm(config.solve_params.mesh_density, base_lc)
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=slot_points,
                    size_min_mm=tip,
                    size_max_mm=base_lc,
                    dist_min_mm=tip * 1.5,
                    dist_max_mm=base_lc * 3.5,
                    sampling=80,
                )
            )
        else:
            fields.append(
                _add_threshold_field(
                    size_min_scale=feature_size_scale,
                    points=slot_points,
                    size_min_mm=_feature_lc_mm(base_lc, "slot_mouth"),
                    size_max_mm=base_lc,
                    dist_min_mm=base_lc * 0.25,
                    dist_max_mm=base_lc * 1.10,
                    sampling=80,
                )
            )

    shaft_curves = sorted(builder.curves_by_feature.get("shaft_bore", set()))
    shaft_points = sorted(builder.points_by_feature.get("shaft_bore", set()))
    if refined_profile is not None and (shaft_curves or shaft_points):
        shaft_size, shaft_dist_min, shaft_dist_max, shaft_sampling = (
            _gmsh_refined_shaft_threshold(
                refined_profile,
                base_lc_mm=base_lc,
                shaft_radius_mm=max(0.05, geom.shaft_r),
            )
        )
        fields.append(
            _add_threshold_field(
                size_min_scale=feature_size_scale,
                curves=shaft_curves or None,
                points=shaft_points or None,
                size_min_mm=shaft_size,
                size_max_mm=far_lc,
                dist_min_mm=shaft_dist_min,
                dist_max_mm=shaft_dist_max,
                sampling=shaft_sampling,
            )
        )

    # Cogging depends on the magnet sides and back-iron contact as well as
    # the pole face. Keep the finer corner and gap fields wherever they win.
    if builder.magnet_edge_mm is not None and builder.curves_by_feature.get("magnet_boundary"):
        width = min(airgap_width, config.rotor.magnet_thickness_mm / 4)
        fields.append(
            _add_threshold_field(
                curves=sorted(builder.curves_by_feature["magnet_boundary"]),
                size_min_mm=builder.magnet_edge_mm,
                size_max_mm=far_lc,
                dist_min_mm=width,
                dist_max_mm=4 * width,
                sampling=200,
            )
        )

    if not fields:
        return
    if refined_profile is not None:
        mesh_min_base = base_lc * _gmsh_profile_number(
            refined_profile,
            "mesh_size_options",
            "min_lc_base_scale",
        )
        mesh_min_airgap = airgap_width * _gmsh_profile_number(
            refined_profile,
            "mesh_size_options",
            "min_lc_airgap_width_scale",
        )
        _apply_gmsh_refined_size_options(
            min_lc_mm=max(
                _gmsh_profile_number(
                    refined_profile,
                    "mesh_size_options",
                    "min_lc_floor_mm",
                ),
                min(mesh_min_base, mesh_min_airgap),
            ),
            max_lc_mm=far_lc,
        )
    api = _mesh_api()
    min_field = api.model.mesh.field.add("Min")
    api.model.mesh.field.setNumbers(min_field, "FieldsList", fields)
    api.model.mesh.field.setAsBackgroundMesh(min_field)


def _add_threshold_field(
    *,
    points: list[int] | None = None,
    curves: list[int] | None = None,
    size_min_mm: float,
    size_max_mm: float,
    dist_min_mm: float,
    dist_max_mm: float,
    sampling: int,
    size_min_scale: float = 1.0,
) -> int:
    size_min_mm *= size_min_scale
    api = _mesh_api()
    distance_field = api.model.mesh.field.add("Distance")
    if points:
        api.model.mesh.field.setNumbers(distance_field, "PointsList", points)
    if curves:
        api.model.mesh.field.setNumbers(distance_field, "CurvesList", curves)
    api.model.mesh.field.setNumber(distance_field, "Sampling", sampling)

    threshold_field = api.model.mesh.field.add("Threshold")
    api.model.mesh.field.setNumber(threshold_field, "InField", distance_field)
    api.model.mesh.field.setNumber(threshold_field, "SizeMin", size_min_mm)
    api.model.mesh.field.setNumber(threshold_field, "SizeMax", size_max_mm)
    api.model.mesh.field.setNumber(threshold_field, "DistMin", dist_min_mm)
    api.model.mesh.field.setNumber(threshold_field, "DistMax", dist_max_mm)
    return threshold_field


def _extract_gmsh_triangles() -> tuple[list[list[float]], list[list[int]]]:
    node_tags, node_coords, _ = gmsh.model.mesh.getNodes()
    nodes: list[list[float]] = []
    tag_to_index: dict[int, int] = {}
    for idx, tag in enumerate(node_tags):
        coord_idx = idx * 3
        tag_to_index[int(tag)] = idx
        nodes.append([float(node_coords[coord_idx]), float(node_coords[coord_idx + 1])])

    triangles: list[list[int]] = []
    elem_types, _, elem_node_tags = gmsh.model.mesh.getElements(2)
    for elem_type, connectivity in zip(elem_types, elem_node_tags):
        if int(elem_type) != 2:
            continue
        for idx in range(0, len(connectivity), 3):
            tri = [
                tag_to_index[int(connectivity[idx])],
                tag_to_index[int(connectivity[idx + 1])],
                tag_to_index[int(connectivity[idx + 2])],
            ]
            if _signed_area(nodes, tri) < 0.0:
                tri = [tri[0], tri[2], tri[1]]
            triangles.append(tri)
    return nodes, triangles


def _classify_triangles_by_centroid(
    nodes_mm: list[list[float]],
    triangles: list[list[int]],
    geom: MotorGeometry,
) -> list[str]:
    rotor_outer_with_magnets = max((m.outer_radius_mm for m in geom.magnets), default=geom.rotor_OD_r)
    slot_outer_r = _slot_outer_radius_mm(geom)
    out: list[str] = []
    for i, j, k in triangles:
        cx = (nodes_mm[i][0] + nodes_mm[j][0] + nodes_mm[k][0]) / 3.0
        cy = (nodes_mm[i][1] + nodes_mm[j][1] + nodes_mm[k][1]) / 3.0
        radius = math.hypot(cx, cy)
        theta = math.atan2(cy, cx)
        if radius < geom.shaft_r:
            out.append("shaft")
        elif radius < geom.rotor_OD_r:
            out.append("rotor_core")
        elif radius <= rotor_outer_with_magnets:
            magnet_region = _magnet_preview_region(theta, radius, geom)
            out.append(magnet_region if magnet_region is not None else "inter_pole_gap")
        elif radius <= geom.stator_ID_r:
            out.append("airgap")
        elif radius <= slot_outer_r:
            out.append("slot_winding" if _is_inside_slot(theta, radius, geom) else "stator_tooth")
        else:
            out.append("stator_yoke")
    return out


def _magnet_preview_region(
    theta: float,
    radius: float,
    geom: MotorGeometry,
) -> str | None:
    for magnet in geom.magnets:
        if magnet.inner_radius_mm <= radius <= magnet.outer_radius_mm:
            if abs(_normalize_signed_angle(theta - magnet.center_angle_rad)) <= magnet.half_width_rad:
                return f"magnet_{magnet.polarity.lower()}"
    return None


def _is_inside_magnet(theta: float, radius: float, geom: MotorGeometry) -> bool:
    return _magnet_preview_region(theta, radius, geom) is not None


def _is_magnet_angle(theta: float, geom: MotorGeometry) -> bool:
    return any(
        abs(_normalize_signed_angle(theta - magnet.center_angle_rad)) <= magnet.half_width_rad
        for magnet in geom.magnets
    )


def _is_inside_slot(theta: float, radius: float, geom: MotorGeometry) -> bool:
    for slot in geom.slots:
        if slot.inner_radius_mm <= radius <= slot.outer_radius_mm:
            if abs(_normalize_signed_angle(theta - slot.center_angle_rad)) <= slot.half_width_at_radius(radius):
                return True
    return False


def _surface_block_mesh(config: MotorConfig) -> bool:
    return (
        config.topology == "SPM"
        and getattr(config.rotor, "magnet_shape", "arc") in {"bread_loaf", "rectangular"}
        and (not is_outer_rotor(config) or config.rotor.magnet_shape == "bread_loaf")
        and not _gmsh_corner_refinement_enabled(config)
    )


def _base_lc_mm(config: MotorConfig, density: str) -> float:
    density_scale = {
        "coarse": 1.8,
        # Calibrated with physics-aware local fields to track FEMM's Auto mesh
        # scale on Phase A SPM fixtures (~45-50k triangles / ~24-26k nodes).
        # Small 4p/12s motors otherwise over-refine because the airgap
        # threshold field scales from base_lc; keep normal/fine above a floor
        # so Gmsh benchmark meshes stay comparable to FEMM instead of 5x dense.
        "normal": 0.78,
        "fine": 0.75,
        "very_fine": 0.3,
    }.get(density, 1.0)
    floor_mm = 0.9 if density in {"normal", "fine"} else 0.15
    if density == "fine" and _surface_block_mesh(config):
        # Keep fine distinct from normal on small flat-backed inrunners.
        floor_mm = 0.6
    if is_outer_rotor(config) and density in {"normal", "fine"}:
        # Outrunners are mostly small: the absolute floor, calibrated on inner
        # rotors of 30 mm and up, would leave a tooth tip one element thick.
        floor_mm = config.stator.OD_mm * 0.015 * (1.0 if density == "normal" else 0.75)
    base_lc_mm = max(floor_mm, config.stator.OD_mm * 0.015 * density_scale)
    sizes = _reference_mesh_sizes(config, density)
    return base_lc_mm if sizes is None else base_lc_mm * sizes.base_size_scale


def _feature_lc_mm(base_lc_mm: float, feature: str) -> float:
    scale = {
        "airgap": 0.42,
        "magnet_corner": 0.34,
        "slot_mouth": 0.46,
        "slot_tooth_corner": 1.0,
        "shaft_bore": 0.42,
    }.get(feature, 1.0)
    return max(0.08, base_lc_mm * scale)


def _slot_outer_radius_mm(geom: MotorGeometry) -> float:
    if geom.slots:
        return max(slot.outer_radius_mm for slot in geom.slots)
    return geom.stator_ID_r


def _outer_boundary_nodes(nodes: list[list[float]], radius_mm: float) -> list[int]:
    tol = max(1.0e-3, radius_mm * 1.0e-6)
    return [idx for idx, (x, y) in enumerate(nodes) if math.hypot(x, y) >= radius_mm - tol]


def _signed_area(nodes: list[list[float]], tri: list[int]) -> float:
    i, j, k = tri
    x1, y1 = nodes[i]
    x2, y2 = nodes[j]
    x3, y3 = nodes[k]
    return 0.5 * ((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))


def _uniform_angles(count: int) -> list[float]:
    return [2.0 * math.pi * idx / count for idx in range(count)]


def _merged_angles(angles: list[float]) -> list[float]:
    normalized = sorted({round(angle % (2.0 * math.pi), 12) for angle in angles})
    return [float(angle) for angle in normalized]


def _angle_pairs(angles: list[float]) -> list[tuple[float, float]]:
    merged = _merged_angles(angles)
    if not merged:
        merged = [0.0]
    out: list[tuple[float, float]] = []
    for idx, start in enumerate(merged):
        end = merged[(idx + 1) % len(merged)]
        if idx + 1 == len(merged):
            end += 2.0 * math.pi
        if end - start > 1.0e-9:
            out.append((start, end))
    return out


def _split_interval(theta_start: float, theta_end: float, max_span: float = math.pi / 2.5) -> list[tuple[float, float]]:
    theta_end = _advance_after(theta_start, theta_end)
    span = theta_end - theta_start
    steps = max(1, int(math.ceil(span / max_span)))
    step = span / steps
    return [(theta_start + idx * step, theta_start + (idx + 1) * step) for idx in range(steps)]


def _advance_after(theta_start: float, theta_end: float) -> float:
    while theta_end <= theta_start + 1.0e-12:
        theta_end += 2.0 * math.pi
    return theta_end


def _normalize_signed_angle(theta: float) -> float:
    while theta > math.pi:
        theta -= 2.0 * math.pi
    while theta <= -math.pi:
        theta += 2.0 * math.pi
    return theta
