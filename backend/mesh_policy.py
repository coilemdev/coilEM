"""Versions of the mesh sizing rules, recorded with every solve result.

A design solved twice under the same version gets the same mesh. Bump the
version whenever a change to the sizing rules gives an existing design a
different mesh: gmsh_solver.py, rotor_motion_mesh.py or triangle_stator.py.
tests/test_geometry_reference.py fails until the bump and its refreshed
reference agree, so results made under different rules never share a version.

The Gmsh version also says whether the outline was on the coordinate grid. The
sizing rules of gmsh-sizing/2 are those of gmsh-sizing/1, but the grid moves a
corner by up to half a billionth of a millimetre and the mesher then merges
points closer than 1e-7 mm. Boundary nodes stay where they were; Gmsh places
interior nodes differently, and element counts change by up to about 0.6 %.

A sector is the exception: it is cut from the drawing before the grid and
rounded to the same billionth of a millimetre in the frame it is meshed in,
as under gmsh-sizing/1, so its mesh is the one gmsh-sizing/1 gave (to 1e-12 mm
with the shared builders). Rounding the full circle first would move each tooth
by its own amount, and the stator iron of a sector would then mesh differently
from one rotor position to the next.
"""

from __future__ import annotations

#: Outlines on the coordinate grid: the default from 0.6.1, with the shared builders on.
GMSH_MESH_POLICY_VERSION = "gmsh-sizing/2"
#: The product's own drawing off the grid, as 0.6.0 and earlier meshed it. COILEM_SHARED_GEOMETRY=0 still gives it.
GMSH_OFF_GRID_MESH_POLICY_VERSION = "gmsh-sizing/1"

#: MagnetoMesh, by its own version (solvers/magnetomesh/Cargo.toml): its meshes change with its code.
MAGNETOMESH_MESH_POLICY_VERSION = "magnetomesh/0.2.0"


def gmsh_mesh_policy_version() -> str:
    """The Gmsh version for the drawing this process uses (see ``geometry_grid_enabled``)."""
    from backend.geometry_ir_from_config import geometry_grid_enabled  # noqa: PLC0415 - avoids an import cycle

    return GMSH_MESH_POLICY_VERSION if geometry_grid_enabled() else GMSH_OFF_GRID_MESH_POLICY_VERSION


def triangle_mesh_method(density: str | None) -> str:
    """Triangle stator with a Gmsh rotor; Fine and Very Fine have their own sizing (v5)."""
    return f"triangle_stator_gmsh_rotor_v{5 if density in ('fine', 'very_fine') else 4}"


def mesh_policy_version(mesher: str | None, density: str | None) -> str:
    if mesher == "triangle":
        return triangle_mesh_method(density)
    if mesher == "magnetomesh":
        return MAGNETOMESH_MESH_POLICY_VERSION
    return gmsh_mesh_policy_version()
