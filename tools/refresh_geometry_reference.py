"""Pin the outlines and mesh sizes that the shape and mesh-policy versions stand for.

    python tools/refresh_geometry_reference.py          # rewrite the reference
    python tools/refresh_geometry_reference.py --check  # compare only

Run it after bumping a version in backend/geometry_shapes.py (SHAPES),
backend/geometry_ir_builders.py (DRAWING_VERSIONS) or backend/mesh_policy.py.
tests/test_geometry_reference.py fails when an outline or mesh changes without
its version, or a version changes without this refresh.

The reference is taken with the default drawing: the shared builders on the
coordinate grid. ``mesh`` holds MagnetoMesh's mesh sizes and ``gmsh_mesh`` those
of the Gmsh mesher, which the ``fallback`` block uses too: it pins the default
designs once more with COILEM_SHARED_GEOMETRY=0, the product's own drawing off
the grid, so the fallback keeps drawing and meshing what 0.6.0 did. Only the
Gmsh parts need Gmsh installed.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import os
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
REFERENCE = ROOT / "tests/fixtures/geometry_reference.json"
EXAMPLES = ROOT / "frontend/src/public/examples"
SCHEMA = "coilem.geometry_reference/v3"
# The default designs (arc magnets, tapered teeth): the ones the product's own drawing can also draw.
MESH_CASES = ("inner_spm_arc", "outer_spm_arc", "flat_ipm", "v_ipm")
MESH_DENSITIES = ("coarse", "normal")


def _rounded(value):
    if isinstance(value, float):
        value = round(value, 6)
        return 0.0 if value == 0 else value
    if isinstance(value, dict):
        return {str(k): _rounded(v) for k, v in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_rounded(v) for v in value]
    return value


def outline_sha256(regions) -> str:
    """Regions with their loops, segments and areas, to a micrometre-thousandth."""
    data = [_rounded(dataclasses.asdict(region)) for region in regions]
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def outline_measure(regions) -> list[float]:
    """Region and point counts and coordinate sums of an outline.

    The hash above is exact, so one coordinate that another math library rounds
    the other way at the sixth decimal changes it. These sums move by float noise
    only, and by far more when a drawing changes, so they are what other
    platforms compare.
    """
    segments = [seg for region in regions for loop in region.loops for seg in loop.segments]
    return [
        float(len(regions)),
        float(len(segments)),
        sum(math.hypot(seg.start.x_mm, seg.start.y_mm) for seg in segments),
        sum(abs(seg.start.x_mm) for seg in segments),
        sum(abs(seg.start.y_mm) for seg in segments),
        sum(abs(seg.sweep_deg or 0.0) for seg in segments),
    ]


def _example(name: str) -> dict:
    data = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
    data = data.get("config", data)
    return {k: v for k, v in data.items() if k not in {"openem_schema_version", "openem_version", "name", "description"}}


def product_configs() -> dict:
    """Default designs (arc magnets, tapered teeth) and each experimental shape."""
    from backend.models import MotorConfig
    from tools.shape_benchmark import config_for

    configs = {
        "inner_spm_arc": MotorConfig.model_validate(_example("validation_spm_24p_small.openem")),
        "outer_spm_arc": MotorConfig.model_validate(_example("joint_outrunner_36s40p.coilem")),
        "flat_ipm": MotorConfig.model_validate(_example("validation_ipm_14p_flat_buried_large.openem")),
        "v_ipm": MotorConfig.model_validate(_example("validation_ipm_10p_v_shape_medium.openem")),
    }
    for layout in ("inner", "outer"):
        for magnet in ("bread_loaf", "rectangular"):
            configs[f"{layout}_spm_{magnet}"] = config_for(layout, magnet, 10)
    # The outline hash also covers each magnet's grade and Br. Keep the N35 this design was pinned with,
    # so a change of the example's magnet does not read as a change of its outline.
    configs["outer_spm_arc"].materials.magnet_grade = "N35"
    base = config_for("inner", "bread_loaf", 10).model_dump(mode="json")
    slots = {
        "constant_width_tooth": {"slot_opening_mm": None, "tooth_width_mm": 4.5},
        "parallel_slot": {"slot_opening_mm": None, "tooth_width_mm": None, "slot_width_mm": 3},
        "round_bottom": {},
        "round_bottom_u": {"slot_opening_mm": None, "tooth_width_mm": None, "slot_width_mm": 3},
    }
    for name, changes in slots.items():
        data = json.loads(json.dumps(base))
        for key, value in changes.items():
            if value is None:
                data["stator"].pop(key, None)
            else:
                data["stator"][key] = value
        data["stator"]["slot_shape"] = "round_bottom" if name == "round_bottom_u" else name
        configs[f"inner_spm_bread_loaf_{name}"] = MotorConfig.model_validate(data)
    return configs


def builder_specs() -> dict:
    """Fixed stator specs for every builder slot name, plus stored dataset samples."""
    from backend.geometry_ir_builders import DRAWING_VERSIONS, GenericStatorSpec

    specs: dict[str, list] = {}
    for key in DRAWING_VERSIONS:
        name = key.split(":", 1)[1]
        rows = []
        for layout, inner, outer, yoke in (("inner", 30.0, 60.0, 8.0), ("outer", 12.0, 30.0, 5.0)):
            for shoe in (0.0, 1.0):
                for layers in (1, 2):
                    extra = {}
                    if name in ("parallel_slot", "rounded_slot"):
                        extra["slot_width_mm"] = 4.0 if layout == "inner" else 2.0
                    if name in ("tapered", "constant_width_tooth", "parallel_slot", "rounded_slot") and shoe:
                        extra["tooth_shoe_overhang_mm"] = 0.4
                    rows.append(GenericStatorSpec(
                        rotor_layout=layout, slot_count=12, inner_radius_mm=inner, outer_radius_mm=outer,
                        yoke_thickness_mm=yoke, tooth_width_mm=4.0 if layout == "inner" else 2.0,
                        slot_shape=name, slot_opening_mm=2.0 if layout == "inner" else 1.0,
                        tooth_shoe_height_mm=shoe, layers=layers, **extra))
        specs[key] = rows
    dataset = json.loads((ROOT / "tests/fixtures/dataset_stator_specs.json").read_text(encoding="utf-8"))
    for row in dataset:
        specs[f"slot:{row['slot_shape']}"].append(GenericStatorSpec(**row))
    return specs


def product_reference(names=None) -> dict:
    """Shape versions, drawing and outline of each product design, as this process draws it."""
    from backend.geometry_ir_motor import build_geometry_ir
    from backend.geometry_shapes import shape_metadata

    product = {}
    for name, config in product_configs().items():
        if names is not None and name not in names:
            continue
        found = shape_metadata(config)
        product[name] = {
            "shapes": {part: f"{found[part]['id']}@{found[part]['version']}" for part in ("slot", "magnet") if part in found},
            "drawing": found["slot"]["drawing"],
            **_outline(build_geometry_ir(config).regions),
        }
    return product


def geometry_reference() -> dict:
    from backend.geometry_ir import GEOMETRY_IR_VERSION
    from backend.geometry_ir_builders import DRAWING_VERSIONS, build_generic_stator_regions

    product = product_reference()
    builders = {}
    for key, specs in builder_specs().items():
        digest = hashlib.sha256()
        drawn = 0
        measure = [0.0] * 7
        for spec in specs:
            try:
                regions, angles = build_generic_stator_regions(spec, pole_count=4)
            except ValueError as exc:
                # A refusal is part of the drawing: a spec that starts or stops drawing changes the hash.
                digest.update(f"refused:{exc}".encode())
                continue
            drawn += 1
            digest.update(outline_sha256(regions).encode())
            digest.update(json.dumps(_rounded(list(angles))).encode())
            measure = [a + b for a, b in zip(measure, [*outline_measure(regions), sum(angles)])]
        builders[key] = {"version": DRAWING_VERSIONS[key], "specs": len(specs), "drawn": drawn,
                         "sha256": digest.hexdigest(), "measure": measure}
    return {"geometry_ir_version": GEOMETRY_IR_VERSION, "platform": platform_key(), "product": product, "builders": builders}


def _outline(regions) -> dict:
    return {"sha256": outline_sha256(regions), "measure": outline_measure(regions)}


def platform_key() -> str:
    """System, machine and OS major release: exact comparisons hold only where all three match."""
    return f"{sys.platform}-{platform.machine().lower()}-{platform.release().split('.')[0]}"


def mesh_reference(mesher: str = "magnetomesh") -> dict:
    """Node and triangle counts of the default designs, meshed by ``mesher``."""
    from backend import gmsh_solver
    from backend.mesh_policy import mesh_policy_version

    configs = product_configs()
    counts = {}
    for name in MESH_CASES:
        for density in MESH_DENSITIES:
            config = configs[name].model_copy(deep=True)
            config.solve_params.mesh_density = density
            config.solve_params.mesher = mesher
            mesh = gmsh_solver.run_gmsh_mesh_preview(config, rotor_angle_deg=0.0)["solve_mesh_artifact"]["mesh"]
            counts[f"{name}@{density}"] = [len(mesh["nodes"]), len(mesh["triangles"])]
    found = {"policy": mesh_policy_version(mesher, None), "platform": platform_key(), "counts": counts}
    if mesher == "gmsh":
        import gmsh

        found["gmsh"] = str(getattr(gmsh, "__version__", None) or gmsh.GMSH_API_VERSION)
    return found


def fallback_reference(*, mesh: bool = True) -> dict:
    """The default designs' outlines and mesh sizes with COILEM_SHARED_GEOMETRY=0."""
    before = {name: os.environ.get(name) for name in ("COILEM_SHARED_GEOMETRY", "COILEM_GEOMETRY_GRID")}
    os.environ["COILEM_SHARED_GEOMETRY"] = "0"
    os.environ.pop("COILEM_GEOMETRY_GRID", None)
    try:
        found = {"product": product_reference(MESH_CASES)}
        if mesh:
            found["mesh"] = mesh_reference("gmsh")
        return found
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def build_reference() -> dict:
    os.environ["COILEM_EXPERIMENTAL_SHAPES"] = "1"
    for name in ("COILEM_SHARED_GEOMETRY", "COILEM_GEOMETRY_GRID"):
        os.environ.pop(name, None)
    return {"schema": SCHEMA, **geometry_reference(), "mesh": mesh_reference(),
            "gmsh_mesh": mesh_reference("gmsh"), "fallback": fallback_reference()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with the stored reference and write nothing")
    args = parser.parse_args(argv)
    found = build_reference()
    if args.check:
        stored = json.loads(REFERENCE.read_text(encoding="utf-8"))
        if stored != found:
            print("geometry reference differs; run without --check to rewrite it")
            return 1
        print("geometry reference matches")
        return 0
    REFERENCE.write_text(json.dumps(found, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {REFERENCE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
