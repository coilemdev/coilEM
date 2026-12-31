"""Solves the landing page's linear Halbach array and writes what the page draws.

    python tools/build_halbach_fixture.py

The array is three periods of 10 mm N42 blocks with 0.8 mm between them, the same
design as in LandingHalbachPreview.tsx. It is meshed with four elements across a
magnet instead of the usual six: the page draws the mesh over the field, and a
finer one hides the field.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # this checkout, not a coilEM installed beside it

from backend.halbach.linear_models import LinearHalbachArrayConfig  # noqa: E402
from backend.halbach.linear_solver import solve_linear_halbach  # noqa: E402

OUT = ROOT / 'frontend/src/components/landing-3d'
EXAMPLE = ROOT / 'schemas/v1/examples/linear_halbach_array_4_period.json'
USE = 'checked-in landing-page preview; no runtime meshing'


def rounded(value, digits):
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, dict):
        return {key: rounded(item, digits) for key, item in value.items()}
    return [rounded(item, digits) for item in value] if isinstance(value, (list, tuple)) else value


def main():
    design = json.loads(EXAMPLE.read_text())
    design['geometry'].update(out_of_plane_depth=12, period_count=3, block_gap=0.8)
    design['solve']['quality'] = 'custom'
    design['solve']['mesh']['minimum_elements_across_magnet'] = 4
    solved = solve_linear_halbach(LinearHalbachArrayConfig.model_validate(design))
    preview, report = solved.mesh.preview_payload(), solved.linear_halbach_report
    if preview['mesh_info']['mesh_source'] != 'magnetomesh':
        raise SystemExit('this coilEM does not mesh Halbach arrays with MagnetoMesh')
    made_by = {'generator': 'tools/build_halbach_fixture.py', 'mesh_engine': 'MagnetoMesh', 'runtime_use': USE}
    hashes = {'geometry_hash': solved.geometry.geometry_hash, 'mesh_hash': solved.mesh.mesh_hash}
    problem = solved.magnetostatic_problem_sha256

    preview.pop('timings_ms')
    mesh = {**preview, **hashes, 'magnetostatic_problem_sha256': problem, 'provenance': made_by,
            'nodes_mm': rounded(preview['nodes_mm'], 4)}
    field = report['field_data']
    fields = {
        'kind': 'linear_halbach_landing_field_fixture',
        'version': '1.0',
        'provenance': {**made_by, **hashes, 'solver': 'Magneto2D', 'problem_sha256': problem},
        **{key: rounded(report[key], 6) for key in ('model', 'working_field', 'leakage_field', 'one_sidedness', 'magnet', 'samples', 'warnings')},
        'field_data': {
            'element_fields_t': [[round(e[key], 4) for key in ('bx', 'by', 'b_mag')] for e in field['element_fields_t']],
            'az_nodal_t_m': rounded(field['az_nodal_t_m'], 9),
            'contours': [{key: rounded(value, 9 if key == 'az_level_t_m' else 4) for key, value in level.items()} for level in field['contours']],
            'available_views': field['available_views'],
        },
    }
    for name, content in (('mesh.magnetomesh', mesh), ('field.magneto2d', fields)):
        path = OUT / f'hero_linear_halbach_{name}.json'
        path.write_text(json.dumps(content, separators=(',', ':'), sort_keys=True) + '\n')
        print(f'{path.name}: {path.stat().st_size / 1e6:.2f} MB')


if __name__ == '__main__':
    main()
