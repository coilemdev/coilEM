"""Turns two `coilem solve --fields` results into the hero motor's fixtures.

The hero is coilEM's robot-joint outrunner example (40 poles, 36 slots). Its
Mesh and Field views show a real solve of that design:

    D=frontend/src/public/examples/joint_outrunner_36s40p.coilem
    S="--quality custom --analyses torque,flux_density --fields --compact"
    coilem solve $D $S --mesh fine --set rotor_sweep_range_deg=360 --set rotor_step_deg=15 --out sweep.json
    coilem solve $D $S --mesh coarse --set rotor_sweep_range_deg=15 --set rotor_step_deg=15 --out mesh.json
    python tools/build_hero_fixtures.py sweep.json mesh.json

The sweep is one electrical cycle: the rotor moves two pole pitches (18 degrees)
and the field repeats exactly. The motor also repeats every 90 degrees, so the
field files hold one quarter, which the page draws four times.
"""
import base64
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from backend.field_frame_codec import decode_compact_field_frame

OUT = Path(__file__).resolve().parent.parent / 'frontend/src/components/landing-3d'
SOURCE = 'joint_outrunner_36s40p.coilem'
SECTORS = 4
SECTOR = 2 * math.pi / SECTORS
WIDTH, HEIGHT = 512, 128  # around the quarter, then from the bore to the rotor's outside
DISPLAY_MAX_T = 1.9
LINE_SCALE = 0.01  # mm per unit
LINE_TOLERANCE = 0.02  # mm


def frame_paths(result):
    root = Path(result['solve_metadata']['solve_cache_dir'])
    for frame in result['field_line_frames']:
        relative = Path(frame['full_field_frame_artifact']['relative_path'])
        yield root.parent / relative


def read_frame(path):
    frame = decode_compact_field_frame(path.read_bytes())['field_line_frame']
    nodes = np.array(frame['nodes_mm'], dtype=float)
    return frame, nodes, np.array(frame['triangles'], dtype=int)


def raster(frame, nodes, triangles, r_in, r_out, start):
    """|B| over one quarter, smoothed within each part but not across parts."""
    regions, region_index = np.unique(np.array(frame['regions']), return_inverse=True)
    b = np.array(frame['element_b_mag_t'], dtype=float)
    p = nodes[triangles]
    area = np.abs(np.cross(np.c_[p[:, 1] - p[:, 0], np.zeros(len(p))], np.c_[p[:, 2] - p[:, 0], np.zeros(len(p))])[:, 2])
    keys = triangles + region_index[:, None] * len(nodes)
    total = np.bincount(keys.ravel(), np.repeat(b * area, 3), len(nodes) * len(regions))
    weight = np.bincount(keys.ravel(), np.repeat(area, 3), len(nodes) * len(regions))
    corner_b = (total / np.maximum(weight, 1e-30))[keys]

    theta = np.arctan2(p[..., 1], p[..., 0]) - start
    theta -= 2 * math.pi * np.floor((theta[:, :1] + math.pi) / (2 * math.pi))  # first corner in [-pi, pi)
    theta = theta[:, :1] + (theta - theta[:, :1] + math.pi) % (2 * math.pi) - math.pi
    radius = np.hypot(p[..., 0], p[..., 1])
    columns = theta / SECTOR * WIDTH - 0.5
    rows = (radius - r_in) / (r_out - r_in) * HEIGHT - 0.5
    image = np.full((HEIGHT, WIDTH), np.nan)
    keep = (columns.max(1) >= 0) & (columns.min(1) <= WIDTH - 1)
    for index in np.nonzero(keep)[0]:
        # Chords sag inside their arc, so look one row further out.
        c0, c1 = max(0, math.ceil(columns[index].min())), min(WIDTH - 1, math.floor(columns[index].max()))
        r0, r1 = max(0, math.ceil(rows[index].min()) - 1), min(HEIGHT - 1, math.floor(rows[index].max()) + 1)
        if c1 < c0 or r1 < r0:
            continue
        angle = start + (np.arange(c0, c1 + 1) + 0.5) / WIDTH * SECTOR
        distance = r_in + (np.arange(r0, r1 + 1) + 0.5) / HEIGHT * (r_out - r_in)
        x, y = distance[:, None] * np.cos(angle), distance[:, None] * np.sin(angle)
        (ax, ay), (bx, by), (cx, cy) = p[index]
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / det
        v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / det
        inside = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        value = u * corner_b[index, 0] + v * corner_b[index, 1] + (1 - u - v) * corner_b[index, 2]
        image[r0:r1 + 1, c0:c1 + 1][inside] = value[inside]
    # The curved rims are cut by straight element edges: copy the nearest solved row.
    for column in range(WIDTH):
        solved = np.nonzero(~np.isnan(image[:, column]))[0]
        image[:solved[0], column] = image[solved[0], column]
        image[solved[-1] + 1:, column] = image[solved[-1], column]
    if np.isnan(image).any():
        raise ValueError('the field raster has holes')
    return image


def simplify(points):
    keep = np.zeros(len(points), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        d = points[b] - points[a]
        length = math.hypot(*d)
        offset = points[a + 1:b] - points[a]
        distance = np.abs(d[0] * offset[:, 1] - d[1] * offset[:, 0]) / length if length > 1e-9 else np.hypot(*offset.T)
        far = int(distance.argmax())
        if distance[far] > LINE_TOLERANCE:
            keep[a + 1 + far] = True
            stack += [(a, a + 1 + far), (a + 1 + far, b)]
    return points[keep]


def field_lines(segments):
    """Joins one level's segments within the first quarter into polylines."""
    segments = np.array(segments, dtype=float).reshape(-1, 2, 2)
    middle = segments.mean(1)
    angle = np.arctan2(middle[:, 1], middle[:, 0])
    segments = segments[(angle >= 0) & (angle < SECTOR)]
    ends = {}
    for index, segment in enumerate(segments):
        for side in (0, 1):
            ends.setdefault(tuple(np.round(segment[side], 3)), []).append((index, side))
    used = np.zeros(len(segments), dtype=bool)

    def walk(point):
        path = []
        while True:
            step = next(((i, s) for i, s in ends.get(tuple(np.round(point, 3)), []) if not used[i]), None)
            if step is None:
                return path
            used[step[0]] = True
            point = segments[step[0]][1 - step[1]]
            path.append(point)

    lines = []
    for index in range(len(segments)):
        if used[index]:
            continue
        used[index] = True
        line = walk(segments[index][0])[::-1] + [segments[index][0], segments[index][1]] + walk(segments[index][1])
        line = np.round(simplify(np.array(line)) / LINE_SCALE).astype(int)
        line = line[np.r_[True, (np.diff(line, axis=0) != 0).any(1)]]
        if len(line) > 1:
            lines.append(line.tolist())
    return lines


def convert(job):
    path, r_in, r_out = job
    frame, nodes, triangles = read_frame(path)
    image = raster(frame, nodes, triangles, r_in, r_out, 0)
    neighbour = raster(frame, nodes, triangles, r_in, r_out, SECTOR)
    levels = frame['contour_levels'][::2]
    return {
        'image': image,
        'mismatch': float(np.abs(image - neighbour).mean()),
        'levels': [field_lines(level['segments_mm']) for level in levels],
        'values': [level['level'] for level in levels],
    }


def write(name, payload):
    path = OUT / name
    path.write_text(json.dumps(payload, separators=(',', ':')) + '\n')
    print(f'[landing] {name} {path.stat().st_size / 1024:.0f} KB')


def main():
    sweep, mesh = (json.loads(Path(arg).read_text())['result'] for arg in sys.argv[1:3])
    request = json.loads(Path(sys.argv[1]).read_text())['request']
    stator, rotor = request['stator'], request['rotor']
    r_in, r_out = stator['ID_mm'] / 2, rotor['OD_mm'] / 2
    poles, slots = rotor['pole_count'], stator['slot_count']
    count = len(sweep['field_line_frames'])
    period = 720 / poles
    config = {
        'rotor_layout': request['rotor_layout'], 'poles': poles, 'slots': slots,
        'rotor_od_mm': rotor['OD_mm'], 'rotor_id_mm': rotor['ID_mm'], 'magnet_thickness_mm': rotor['magnet_thickness_mm'],
        'magnet_embrace': rotor['magnet_embrace'], 'stator_od_mm': stator['OD_mm'], 'stator_id_mm': stator['ID_mm'],
        'tooth_width_mm': stator['tooth_width_mm'], 'yoke_thickness_mm': stator['yoke_thickness_mm'],
        'tooth_shoe_height_mm': stator['tooth_shoe_height_mm'], 'tooth_shoe_overhang_mm': stator['tooth_shoe_overhang_mm'],
        'stack_length_mm': stator['stack_length_mm'], 'turns_per_coil': request['winding']['turns_per_coil'],
        'current_rms_a': request['solve_params']['current_amplitude_A'],
    }
    solver = f"coilEM {json.loads(Path(sys.argv[1]).read_text())['coilem_version']}, Magneto2D on MagnetoMesh meshes"
    if slots % SECTORS or (poles // 2) % SECTORS:
        raise ValueError('this motor does not repeat every 90 degrees')

    _, nodes, triangles = read_frame(next(frame_paths(mesh)))
    edges = np.unique(np.sort(np.r_[triangles[:, :2], triangles[:, 1:], triangles[:, ::2]], axis=1), axis=0)
    if len(nodes) > 65535:
        raise ValueError('too many mesh nodes for 16-bit indices')
    write('hero_mesh_36s40p.compact.json', {
        'source': SOURCE, 'solver': solver, 'config': config, 'nodes': len(nodes), 'triangles': len(triangles),
        'edges': len(edges), 'coordinateScale': 0.002, 'outerRadius': r_out,
        'coordinates': base64.b64encode(np.round(nodes / 0.002).astype('<i2').tobytes()).decode(),
        'edgeIndices': base64.b64encode(edges.astype('<u2').tobytes()).decode(),
    })

    with ProcessPoolExecutor(max_workers=6) as pool:
        frames = list(pool.map(convert, [(path, r_in, r_out) for path in frame_paths(sweep)]))
    mismatch = max(frame['mismatch'] for frame in frames)
    print(f'[landing] neighbouring quarters differ by {mismatch:.4f} T on average')
    if mismatch > 0.03:
        raise ValueError('the solved field does not repeat every 90 degrees')
    shared = {
        'source': SOURCE, 'solver': solver, 'config': config, 'periodMechanicalDeg': period,
        'frameStepMechanicalDeg': period / count, 'sectors': SECTORS,
    }
    write('hero_field_36s40p.compact.json', {
        **shared, 'coordinateScale': LINE_SCALE, 'outerRadius': r_out,
        'frames': [{'angleMechanicalDeg': index * period / count, 'levels': frame['levels']} for index, frame in enumerate(frames)],
    })
    write('hero_b_heatmap_36s40p.compact.json', {
        'schemaVersion': 'coilem.landing_b_heatmap.v3', **shared, 'width': WIDTH, 'height': HEIGHT,
        'innerRadius': r_in, 'outerRadius': r_out, 'displayMaxTesla': DISPLAY_MAX_T,
        'maximumTesla': round(max(float(frame['image'].max()) for frame in frames), 3),
        'frames': [{
            'angleMechanicalDeg': index * period / count,
            'values': base64.b64encode(np.round(np.clip(frame['image'] / DISPLAY_MAX_T, 0, 1) * 255).astype('u1').tobytes()).decode(),
        } for index, frame in enumerate(frames)],
    })
    print('[landing] percentiles of |B| (T):', np.round(np.percentile(frames[0]['image'], [50, 90, 98, 100]), 2),
          '| line points per frame:', sum(len(line) for level in frames[0]['levels'] for line in level))


if __name__ == '__main__':
    main()
