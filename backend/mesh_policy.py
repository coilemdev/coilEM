"""Versions of the mesh sizing rules, recorded with every solve result.

A design solved twice under the same version gets the same mesh. Bump the
version whenever a change to the sizing rules gives an existing design a
different mesh: gmsh_solver.py, rotor_motion_mesh.py or triangle_stator.py.
tests/test_geometry_reference.py fails until the bump and its refreshed
reference agree, so results made under different rules never share a version.
"""

from __future__ import annotations

GMSH_MESH_POLICY_VERSION = "gmsh-sizing/1"


def triangle_mesh_method(density: str | None) -> str:
    """Triangle stator with a Gmsh rotor; Fine and Very Fine have their own sizing (v5)."""
    return f"triangle_stator_gmsh_rotor_v{5 if density in ('fine', 'very_fine') else 4}"


def mesh_policy_version(mesher: str | None, density: str | None) -> str:
    if mesher == "triangle":
        return triangle_mesh_method(density)
    return GMSH_MESH_POLICY_VERSION
