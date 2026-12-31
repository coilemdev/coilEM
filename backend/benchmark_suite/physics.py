"""The sources that decide what a benchmark measured.

Winding layout, current angle and axis, slot and layer geometry, meshes and
angle grids, materials, field extraction and the native solver. A benchmark
record stays valid for any build whose physics sources hash the same, so a
0.4.0 install can be matched against a record measured at an earlier commit
(#71). Changing any of them needs a new record, and a new qualification
report (tests/test_qualification.py).

This module uses only the standard library: ``setup.py`` loads it by path to
stamp the solver's source hashes into an installed package's build identity,
since a wheel carries the Magneto2D executable but not its Rust sources.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

PHYSICS_PYTHON_SOURCES = (
    "backend/airgap_sampling.py",
    "backend/back_emf_harmonics.py",
    "backend/cogging.py",
    "backend/dq_flux_linkage.py",
    "backend/excitation.py",
    "backend/geometry.py",
    "backend/geometry_drawer.py",
    "backend/geometry_ir.py",
    "backend/geometry_ir_builders.py",
    "backend/geometry_ir_from_config.py",
    "backend/geometry_shapes.py",
    "backend/geometry_ir_motor.py",
    "backend/geometry_ir_physics.py",
    "backend/geometry_ir_tessellation.py",
    "backend/gmsh_mesh_rotation.py",
    "backend/gmsh_solver.py",
    "backend/magnetomesh_native.py",
    "backend/magnetomesh_shim.py",
    "backend/magnetomesh_sizes.py",
    "backend/mesh_generator.py",
    "backend/mesh_policy.py",
    "backend/magneto2d_adapter/__init__.py",
    "backend/magneto2d_adapter/_state.py",
    "backend/material_catalog.py",
    "backend/material_contract.py",
    "backend/magnet_loss.py",
    "backend/magnet_temperature.py",
    "backend/models/config.py",
    "backend/public_material_catalog.py",
    # backend/public_policy.py is not listed: it accepts or rejects a request and
    # never changes the config that is solved. tests/test_policy_is_not_physics.py
    # holds it to that for every registered case (#194).
    # The registry picks a reference implementation, and the layout helper sets
    # excitation, mesh boundaries and the torque sign for outer rotors.
    "backend/reference_models/__init__.py",
    "backend/reference_models/prius.py",
    "backend/reference_models/lrk.py",
    "backend/reference_models/prius_gen4.py",
    "backend/iron_loss.py",
    "backend/rotor_iron_loss.py",
    "backend/rotor_layout.py",
    "backend/rotor_loss_solver.py",
    "backend/rotor_motion_mesh.py",
    "backend/sector_geometry.py",
    "backend/sector_tiling.py",
    "backend/solver/__init__.py",
    "backend/solver/_helpers.py",
    "backend/solver_contract.py",
    "backend/solver_environment.py",
    "backend/steel_flux_metrics.py",
    "backend/sweep_planning.py",
    "backend/torque_metrics.py",
    "backend/topology_provenance.py",
    "backend/winding_resistance.py",
    "backend/loss_breakdown.py",
    "backend/winding_ac_loss.py",
    "backend/winding_utils.py",
)
PHYSICS_DATA_SOURCES = (
    "materials/electrical-steel/M350-50A.csv",
    "backend/reference_models/pyleecan_prius_2004.json",
    "backend/reference_models/pyleecan_prius_2004_config.json",
    "backend/reference_models/lrk_12s14p_source.json",
    "backend/reference_models/lrk_12s14p_config.json",
    "backend/reference_models/prius_gen4_energies_2024.json",
    "backend/reference_models/prius_gen4_energies_2024_config.json",
)
# MagnetoMesh is built from the sources below. Only historical Gmsh records
# need the versions of external meshing packages. Keep their checks intact.
PHYSICS_DEPENDENCIES: tuple[str, ...] = ()
# The measured releases used these versions even if the current installer omits them.
LEGACY_MESH_PINS = {"gmsh": ("4.15.2",), "meshio": ("5.3.5",)}
LEGACY_MESH_DEPENDENCIES = tuple(LEGACY_MESH_PINS)
DEPENDENCY_LOCK_FILE = "requirements.lock"
SOLVER_LOCK_FILE = "solvers/magneto2d/Cargo.lock"
SOLVER_SOURCE_DIR = "solvers/magneto2d/src"
# Build-identity key holding the solver sources an installed binary was built from.
BUILD_INFO_KEY = "magneto2d_physics_sources"


def pinned_dependencies(lock_text: str, names=PHYSICS_DEPENDENCIES) -> dict[str, tuple[str, ...]]:
    """The versions a requirements lock pins for each physics dependency."""

    pins: dict[str, list[str]] = {name: [] for name in names}
    for line in lock_text.splitlines():
        requirement = line.split("#", 1)[0].split(";", 1)[0]
        name, pinned, version = requirement.partition("==")
        if pinned and name.strip().lower() in pins:
            pins[name.strip().lower()].append(version.strip())
    return {name: tuple(sorted(versions)) for name, versions in pins.items()}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mesh_sources(root: Path) -> tuple[str, ...]:
    """Sources of the native mesher that turns a request into solver input."""
    crate = root / "solvers/magnetomesh"
    paths = [crate / "Cargo.lock", crate / "Cargo.toml", *(crate / "src").rglob("*.rs")]
    return tuple(sorted(path.relative_to(root).as_posix() for path in paths if path.name != "tests.rs"))


def solver_physics_sources(root: Path) -> tuple[str, ...]:
    """The Rust sources and lock file the solver's numbers depend on (not tests, teaching or thermal)."""

    sources = (
        path.relative_to(root).as_posix()
        for path in (root / SOLVER_SOURCE_DIR).rglob("*.rs")
        if path.name not in ("tests.rs", "teaching.rs") and "thermal" not in path.relative_to(root).parts
    )
    return (SOLVER_LOCK_FILE, *sorted(sources), *mesh_sources(root))


def physics_sources(root: Path) -> tuple[str, ...]:
    """Every physics source of a source checkout, as repository paths."""

    return (*PHYSICS_PYTHON_SOURCES, *PHYSICS_DATA_SOURCES, *solver_physics_sources(root))


def solver_source_hashes(root: Path) -> dict[str, str]:
    """``{path: sha256}`` for the solver sources, as a build stamps them."""

    return {relative: _sha256(root / relative) for relative in solver_physics_sources(root)}
