"""A lesson sweep sends the mesh its frames share once and its fields at display precision."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pytest

from backend import fast_json, tutorial_fields
from backend.tutorial_fields import encode_sweep_response

# Chrome and Edge cannot hold a string longer than this, and a lesson reads its
# sweep as one string: a longer answer fails with "Unexpected end of JSON input".
BROWSER_STRING_LIMIT = 536_870_888


def _frame(angle: float, regions: list[str]) -> dict:
    return {
        "nodes_mm": [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]],
        "triangles": [[0, 1, 2]],
        "regions": regions,
        "electrical_angle_deg": angle,
        "az_nodal": [0.0, angle, 0.0],
    }


def test_shared_mesh_is_sent_once_and_frames_keep_their_own_data() -> None:
    sweep = {
        "fixture": "three_phase_motor",
        "frames": [_frame(0.0, ["air"]), _frame(11.25, ["air"])],
    }

    encoded = json.loads(encode_sweep_response(sweep))

    assert encoded["shared_frame_data"] == {
        "nodes_mm": [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]],
        "triangles": [[0, 1, 2]],
        "regions": ["air"],
    }
    assert [sorted(frame) for frame in encoded["frames"]] == [["az_nodal", "electrical_angle_deg"]] * 2
    assert encoded["frames"][1]["az_nodal"] == [0.0, 11.25, 0.0]
    # The caller's sweep is left as it was.
    assert "nodes_mm" in sweep["frames"][0]


def test_a_key_that_differs_between_frames_stays_on_each_frame() -> None:
    sweep = {
        "frames": [_frame(0.0, ["air"])],
        "phase_a_frames": [_frame(0.0, ["magnet"])],
    }

    encoded = json.loads(encode_sweep_response(sweep))

    assert "regions" not in encoded["shared_frame_data"]
    assert encoded["frames"][0]["regions"] == ["air"]
    assert encoded["phase_a_frames"][0]["regions"] == ["magnet"]
    assert "nodes_mm" not in encoded["phase_a_frames"][0]


def test_field_arrays_are_written_at_display_precision() -> None:
    frame = {
        **_frame(0.0, ["air"]),
        "az_nodal": [0.0, -0.012131963949826054, 0.015600133733174672],
        "az_min": -0.012131963949826054,
        "element_b_mag_t": [1.1664167153939258],
        "element_bx_t": [1.1529522295853383],
        "element_by_t": [-0.17671760026820102],
        "contour_levels": [
            {
                "level": -0.012131963949826054,
                "segments_mm": [[2.342486344182653, -10.317248407562136, 2.0808904437373497, -10.283198190437824]],
                "segment_b_mag_t": [1.294943841564292],
                "segment_bx_t": [1.292634663099227],
                "segment_by_t": [-0.07729929210305869],
            }
        ],
    }
    sweep = {"frames": [frame, {**frame, "electrical_angle_deg": 2.5}]}

    sent = json.loads(encode_sweep_response(sweep))["frames"][0]

    # Flux density to 0.1 mT, flux-line coordinates to a micrometre, the
    # potential to six digits of its largest value.
    assert sent["element_b_mag_t"] == [1.1664]
    assert sent["element_bx_t"] == [1.153]
    assert sent["element_by_t"] == [-0.1767]
    assert sent["az_nodal"] == [0.0, -0.012132, 0.0156001]
    level = sent["contour_levels"][0]
    assert level["segments_mm"] == [[2.342, -10.317, 2.081, -10.283]]
    assert level["segment_b_mag_t"] == [1.2949]
    assert level["segment_bx_t"] == [1.2926]
    assert level["segment_by_t"] == [-0.0773]
    # Single numbers and the flux-line level keep every digit.
    assert level["level"] == -0.012131963949826054
    assert sent["az_min"] == -0.012131963949826054
    # The solved sweep, which the server may reuse, is left as it was.
    assert frame["element_bx_t"] == [1.1529522295853383]
    assert frame["contour_levels"][0]["segments_mm"][0][0] == 2.342486344182653


def test_arrays_that_cannot_be_rounded_are_sent_as_they_are() -> None:
    frame = {
        **_frame(0.0, ["air"]),
        "az_nodal": [0.0, 0.0, 0.0],
        "element_b_mag_t": [],
        "element_bx_t": ["not solved"],
        "element_by_t": [0.123456789, None],
        "contour_levels": [{"level": 0.0, "segments_mm": [[0.0, 1.0], [2.0]]}, "no line"],
    }

    sent = json.loads(encode_sweep_response({"frames": [frame]}))["frames"][0]

    assert sent["az_nodal"] == [0.0, 0.0, 0.0]
    assert sent["element_b_mag_t"] == []
    assert sent["element_bx_t"] == ["not solved"]
    assert sent["element_by_t"] == [0.123456789, None]
    assert sent["contour_levels"] == [{"level": 0.0, "segments_mm": [[0.0, 1.0], [2.0]]}, "no line"]


def _solved_frame_like(mesh: dict[str, Any], seed: int) -> dict[str, Any]:
    """A frame with the arrays a solved lesson frame carries, at full precision, on ``mesh``."""

    random = np.random.default_rng(seed)
    elements = len(mesh["triangles"])
    bx, by = random.uniform(-2.0, 2.0, elements), random.uniform(-2.0, 2.0, elements)
    # A solved Lesson 7 frame draws 16 flux lines with one segment per five triangles in all.
    levels, segments = 16, elements // 4 // 16
    return {
        "nodes_mm": mesh["nodes_mm"],
        "triangles": mesh["triangles"],
        "regions": ["air"] * elements,
        "electrical_angle_deg": float(seed),
        "az_nodal": random.uniform(-0.02, 0.02, len(mesh["nodes_mm"])).tolist(),
        "element_bx_t": bx.tolist(),
        "element_by_t": by.tolist(),
        "element_b_mag_t": np.hypot(bx, by).tolist(),
        "contour_levels": [
            {
                "level": float(random.uniform(-0.02, 0.02)),
                "segments_mm": random.uniform(-50.0, 50.0, (segments, 4)).tolist(),
                "segment_b_mag_t": random.uniform(0.0, 2.0, segments).tolist(),
                "segment_bx_t": random.uniform(-2.0, 2.0, segments).tolist(),
                "segment_by_t": random.uniform(-2.0, 2.0, segments).tolist(),
            }
            for _ in range(levels)
        ],
    }


@pytest.mark.parametrize(
    ("build_mesh", "frame_count"),
    [
        # Lesson 6, the two-phase field: the combined view and each phase.
        ("_build_rotating_field_mesh", 3 * len(tutorial_fields._ROTATING_FIELD_ANGLES_DEG)),
        # Lesson 6, the four-pole motor.
        ("_build_rotating_field_motor_mesh", len(tutorial_fields._ROTATING_FIELD_MOTOR_ANGLES_DEG)),
        # Lesson 7, the three-phase motor.
        ("_build_three_phase_motor_mesh", len(tutorial_fields._THREE_PHASE_MOTOR_ANGLES_DEG)),
    ],
)
def test_a_lesson_sweep_stays_under_half_the_browser_string_limit(
    monkeypatch: pytest.MonkeyPatch, build_mesh: str, frame_count: int
) -> None:
    """More frames or a finer lesson mesh must not bring a sweep near what a browser can read.

    Lesson 7 went from 32 to 144 frames and its answer from 140 MB to 538 MB,
    which Chrome and Edge could not read. This sizes each sweep from the mesh
    the lesson really builds and the number of frames it really sends, written
    without orjson, as in an installed coilEM.
    """

    monkeypatch.setattr(fast_json, "orjson", None)
    mesh = getattr(tutorial_fields, build_mesh)(mesh_density="normal")
    two_frames = encode_sweep_response({"frames": [_solved_frame_like(mesh, 1), _solved_frame_like(mesh, 2)]})
    shared = json.loads(two_frames)["shared_frame_data"]
    assert sorted(shared) == ["nodes_mm", "regions", "triangles"]
    shared_bytes = len(json.dumps(shared, separators=(",", ":")))
    frame_bytes = (len(two_frames) - shared_bytes) / 2

    assert shared_bytes + frame_bytes * frame_count < BROWSER_STRING_LIMIT / 2
