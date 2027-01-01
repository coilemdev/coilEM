"""The mesher of every motor: the native Rust ``magnetomesh`` engine.

It runs in this process through ctypes or inside ``magneto2d``. A design can still
name Gmsh, which earlier versions used, or Triangle, which versions before 0.8.0 also
had. Both are meshed by MagnetoMesh. ``solve_params.mesher`` keeps the name the design
came with, so its requests and mesh signatures do not change.
"""

from __future__ import annotations

from typing import Literal

MESHER: Literal["magnetomesh"] = "magnetomesh"
