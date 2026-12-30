"""Lesson 14: the magnet-circuit routes' variants, readings and payload."""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.public_main import create_app
from backend.public_routes import tutorials

BASE_KEY = (1.0, 4.0, "N42", 12.0, 5.0)


def _client() -> TestClient:
    return TestClient(create_app(bound_port=2645), base_url="http://127.0.0.1:2645")


def test_key_accepts_only_the_variants_the_lesson_offers() -> None:
    assert tutorials._magnet_circuit_key(1.0, 4.0, "N42", 12.0) == BASE_KEY
    assert tutorials._magnet_circuit_key(2.0, 8.0, "N52", 18.0) == (2.0, 8.0, "N52", 18.0, 5.0)
    assert tutorials._magnet_circuit_key(1.0, 4.0, "N42", 12.0, 80.0)[4] == 80.0
    for bad in ((1.5, 4.0, "N42", 12.0), (1.0, 5.0, "N42", 12.0),
                (1.0, 4.0, "N35", 12.0), (1.0, 4.0, "N42", 20.0),
                (1.0, 4.0, "N42", 12.0, 7.0)):
        with pytest.raises(HTTPException) as raised:
            tutorials._magnet_circuit_key(*bad)
        assert raised.value.status_code == 400


def test_base_variant_is_the_lesson_eleven_motor_at_five_amps() -> None:
    config = tutorials._magnet_circuit_config(BASE_KEY)
    reference = tutorials._motor_constants_config(tutorials.MAGNET_CIRCUIT_CURRENT_A_RMS)
    assert config.model_dump() == reference.model_dump()
    assert config.solve_options.torque_sweep is True
    assert config.solve_params.current_amplitude_A == pytest.approx(5.0 * math.sqrt(2.0))


def test_variants_change_the_gap_the_magnet_and_the_back_iron() -> None:
    config = tutorials._magnet_circuit_config((2.0, 8.0, "N52", 18.0, 5.0))
    bore_radius_mm = config.stator.ID_mm / 2.0
    # The magnet's outer face sits one air gap inside the bore.
    assert config.rotor.OD_mm / 2.0 + config.rotor.magnet_thickness_mm == pytest.approx(bore_radius_mm - 2.0)
    assert config.rotor.magnet_thickness_mm == 8.0
    assert config.materials.magnet_grade == "N52"
    assert config.stator.yoke_thickness_mm == 18.0
    # The outer diameter is fixed: back iron takes its room from the slots.
    assert config.stator.OD_mm == tutorials._motor_constants_config(5.0).stator.OD_mm


def test_field_readings_average_the_gap_under_the_magnet_and_rank_the_back_iron() -> None:
    # One square of air gap between r = 9 and r = 11 is not needed: the back
    # iron reading uses only the tagged elements and their magnitudes.
    frame = {
        "regions": ["stator_yoke"] * 10 + ["stator_tooth"],
        "element_b_mag_t": [0.1 * n for n in range(1, 11)] + [1.5],
        "nodes_mm": [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]],
        "triangles": [[0, 1, 2]] * 11,
        "mesh_info": None,
    }
    readings = tutorials._magnet_circuit_field_readings(frame)
    assert readings["gap_field_T"] is None
    # The busiest tenth of ten elements starts at the last one; teeth are read apart.
    assert readings["back_iron_field_T"] == pytest.approx(1.0)
    assert readings["tooth_field_T"] == pytest.approx(1.5)


def test_steel_readings_do_not_depend_on_how_finely_the_steel_is_meshed() -> None:
    # Ten strips of a tooth, 1 mm² each, and a small corner at its tip where the field crowds.
    def frame(corner_pieces: int) -> dict:
        nodes, triangles, field = [], [], []
        for area, value in [(1.0, 0.1 * n) for n in range(1, 11)] + [(0.2 / corner_pieces, 1.9)] * corner_pieces:
            first = len(nodes)
            nodes += [[0.0, 0.0], [2.0 * area, 0.0], [0.0, 1.0]]
            triangles.append([first, first + 1, first + 2])
            field.append(value)
        return {"regions": ["stator_tooth"] * len(field), "element_b_mag_t": field,
                "nodes_mm": nodes, "triangles": triangles, "mesh_info": None}

    coarse, fine = (tutorials._magnet_circuit_field_readings(frame(pieces))["tooth_field_T"] for pieces in (1, 40))
    assert coarse == fine == pytest.approx(1.0)


def test_payload_reports_torque_per_amp_and_the_circuit() -> None:
    config = tutorials._magnet_circuit_config(BASE_KEY)
    result = SimpleNamespace(summary=SimpleNamespace(avg_torque_Nm=0.75), field_line_frames=None)
    payload = tutorials._magnet_circuit_payload(
        result, BASE_KEY, config,
        {"phase_resistance_ohm": 0.0427, "slot_area_mm2": 256.6},
        {"gap_field_T": 0.7, "back_iron_field_T": 1.84},
    )
    assert payload["avg_torque_Nm"] == 0.75
    assert payload["Kt_Nm_per_A_rms"] == pytest.approx(0.15)
    assert payload["magnet_remanence_T"] == pytest.approx(1.315)
    assert payload["gap_field_T"] == 0.7 and payload["back_iron_field_T"] == 1.84
    assert payload["phase_resistance_ohm"] == 0.0427
    # Two magnets, each 74% of a half ring between r = 32 and r = 36 mm.
    assert payload["magnet_area_mm2"] == pytest.approx(math.pi * (36**2 - 32**2) * 0.74)
    with pytest.raises(ValueError):
        empty = SimpleNamespace(summary=SimpleNamespace(avg_torque_Nm=None), field_line_frames=None)
        tutorials._magnet_circuit_payload(empty, BASE_KEY, config, {}, {})


def test_routes_refuse_a_variant_off_the_list() -> None:
    client = _client()
    assert client.get("/tutorials/magnet-circuit/solve?airgap_mm=3").status_code == 400
    assert client.get("/tutorials/magnet-circuit/geometry?magnet_grade=N35").status_code == 400
    assert client.get("/tutorials/magnet-circuit/playback?back_iron_mm=30").status_code == 400


def test_playback_route_needs_the_solve_first() -> None:
    tutorials._MAGNET_CIRCUIT_FRAMES.pop((0.5, 2.0, "N52", 9.0, 5.0), None)
    response = _client().get(
        "/tutorials/magnet-circuit/playback"
        "?airgap_mm=0.5&magnet_thickness_mm=2&magnet_grade=N52&back_iron_mm=9"
    )
    assert response.status_code == 404


def test_geometry_route_shows_back_iron_taking_room_from_the_copper() -> None:
    client = _client()
    records = {}
    for back_iron in (12, 18):
        response = client.get(f"/tutorials/magnet-circuit/geometry?back_iron_mm={back_iron}")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["config"]["stator"]["yoke_thickness_mm"] == back_iron
        records[back_iron] = body["geometry"]["metadata"]["winding_resistance"]
    assert records[18]["slot_area_mm2"] < 0.5 * records[12]["slot_area_mm2"]
    assert records[18]["phase_resistance_ohm"] > 2 * records[12]["phase_resistance_ohm"]
    # The winding keeps its turns and its copper fill.
    assert records[18]["copper_fill"] == pytest.approx(records[12]["copper_fill"], rel=0.02)


def test_flux_line_layer_draws_the_stored_contours_as_connected_lines() -> None:
    from PIL import Image, ImageDraw

    from backend import public_field_playback

    plot = {"contour_levels": [{
        "level": 0.01,
        "segments_mm": [[-10.0, 0.0, 0.0, 0.0], [0.0, 0.0, 10.0, 0.0], ["bad"]],
        "segment_bx_t": [1.0, 1.0],
        "segment_by_t": [0.0, 0.0],
    }, {
        # Next to zero potential: left out.
        "level": 0.0001,
        "segments_mm": [[-10.0, 12.0, 10.0, 12.0]],
    }]}
    point = public_field_playback._pixel_mapper((-20.0, -20.0, 40.0, 40.0), size_px=200)
    image = public_field_playback._render_flux_lines(Image, ImageDraw, plot, point, size_px=200)
    assert image.size == (200, 200)
    # White along the line, transparent away from it.
    assert image.getpixel((100, 100)) == (255, 255, 255, 255)
    assert image.getpixel((70, 100))[3] == 255
    assert image.getpixel((100, 30))[3] == 0
    assert image.getpixel((100, 40))[3] == 0


def test_peak_current_variant_drives_harder_and_reports_the_copper() -> None:
    key = tutorials._magnet_circuit_key(1.0, 4.0, "N42", 12.0, 80.0)
    config = tutorials._magnet_circuit_config(key)
    assert config.solve_params.current_amplitude_A == pytest.approx(80.0 * math.sqrt(2.0))
    result = SimpleNamespace(summary=SimpleNamespace(avg_torque_Nm=9.0), field_line_frames=None)
    winding = {
        "phase_resistance_ohm": 0.0427, "slot_area_mm2": 256.6, "series_turns_per_phase": 36.0,
        "parallel_paths": 1, "mean_turn_length_mm": 220.64, "turn_copper_area_mm2": 3.2077,
    }
    payload = tutorials._magnet_circuit_payload(result, key, config, winding, {"tooth_field_T": 1.57})
    assert payload["phase_current_rms_A"] == 80.0
    assert payload["Kt_Nm_per_A_rms"] == pytest.approx(9.0 / 80.0)
    assert payload["tooth_field_T"] == 1.57
    # Three windings of 36 turns, 220.64 mm a turn, 3.2077 mm2 of copper.
    assert payload["copper_mass_kg"] == pytest.approx(0.685, abs=0.002)
    assert tutorials._winding_copper_mass_kg({}) is None
    client = _client()
    assert client.get("/tutorials/magnet-circuit/solve?phase_current_a_rms=7").status_code == 400
