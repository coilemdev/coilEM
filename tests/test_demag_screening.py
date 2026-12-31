"""Demagnetization screening: hand-worked fields, volume weighting and refusals. No solves."""

import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend.demag_screening import (
    MU_0,
    THRESHOLDS_KA_PER_M,
    MagnetFieldSample,
    MagnetReverseField,
    ReverseFieldHistory,
    coercivity_context,
    magnet_field_sample,
    magnet_reverse_field,
    reverse_field_a_per_m,
    screening_metrics,
    volume_percentile,
    worst_over_positions,
)
from backend.models import MotorConfig
from backend.models.magnet_reverse_field import MagnetReverseFieldRecord
from backend.rotor_symmetry import _winding_parts

BR, MU_R = 1.26, 1.05
# A 2 x 1 mm rectangle: magnet triangles of 1 and 0.5 mm2, and 0.5 mm2 of air.
NODES = [[0.0, 0.0], [2.0, 0.0], [2.0, 1.0], [0.0, 1.0], [1.0, 1.0]]
TRIANGLES = [[0, 1, 2], [0, 4, 3], [0, 2, 4]]


def mesh(**changes):
    values = dict(
        nodes_mm=NODES, triangles=TRIANGLES, regions=["Magnet", "Magnet", "Air"], region_ids=["m1", "m2", "air"],
        element_bx_t=[BR, 0.0, 0.0], element_by_t=[0.0, 0.0, 0.0], element_magnetization_deg=[0.0, 0.0, None],
        br_t=BR, mu_r=MU_R,
    )
    return magnet_reverse_field(**{**values, **changes})


def field(values, areas, ids=None):
    return MagnetReverseField(np.array(values, float), np.array(areas, float), tuple(ids or ["m"] * len(values)))


def test_a_magnet_at_its_own_remanence_sees_no_field_and_an_open_one_sees_its_full_coercive_field():
    short, open_circuit = reverse_field_a_per_m([BR, 0.0], [0.0, 0.0], 0.0, br_t=BR, mu_r=MU_R)
    assert short == 0.0
    assert open_circuit == pytest.approx(BR / (MU_0 * MU_R))
    assert open_circuit == pytest.approx(954_930, rel=1e-5)


def test_the_load_line_of_a_magnet_in_an_ideal_circuit():
    # Magnet of thickness lm feeding a gap g through ideal steel: H lm + B g / mu0 = 0.
    lm, gap = 1.8, 0.5
    b = BR / (1.0 + MU_R * gap / lm)
    assert reverse_field_a_per_m(b, 0.0, 0.0, br_t=BR, mu_r=MU_R) == pytest.approx(b * gap / (MU_0 * lm))


def test_opposing_flux_adds_to_the_reverse_field_and_forward_flux_never_goes_negative():
    opposed, forward = reverse_field_a_per_m([-0.3, 1.6], [0.0, 0.0], 0.0, br_t=BR, mu_r=MU_R)
    assert opposed == pytest.approx((BR + 0.3) / (MU_0 * MU_R))
    assert forward == 0.0


def test_only_the_field_along_the_magnet_counts():
    along, across = reverse_field_a_per_m([0.5, 0.5], [0.0, 0.9], 0.0, br_t=BR, mu_r=MU_R)
    assert across == pytest.approx(along)


@pytest.mark.parametrize("turn_deg", [30.0, 137.0, 180.0, 291.5])
def test_turning_the_rotor_with_its_field_changes_nothing(turn_deg):
    turn = math.radians(turn_deg)
    bx, by, direction = 0.4, -0.2, 65.0
    turned = reverse_field_a_per_m(
        bx * math.cos(turn) - by * math.sin(turn), bx * math.sin(turn) + by * math.cos(turn), direction + turn_deg,
        br_t=BR, mu_r=MU_R)
    assert turned == pytest.approx(reverse_field_a_per_m(bx, by, direction, br_t=BR, mu_r=MU_R))


def test_a_mesh_gives_its_magnet_elements_only():
    found = mesh()
    assert found.region_ids == ("m1", "m2")
    assert found.area_mm2 == pytest.approx([1.0, 0.5])
    assert found.reverse_a_per_m == pytest.approx([0.0, BR / (MU_0 * MU_R)])


def test_the_reverse_field_is_the_one_halbach_arrays_report():
    from backend.halbach.postprocess import _reverse_field_metrics

    angle = math.radians(40.0)
    bx, by = [0.3, -0.2, 0.0], [0.5, 0.1, 0.0]
    region = SimpleNamespace(id="m", kind="permanent_magnet", magnetization_angle_deg=40.0,
                             magnetization_xy=(BR * math.cos(angle), BR * math.sin(angle)))
    halbach = _reverse_field_metrics(
        SimpleNamespace(regions=[region, SimpleNamespace(id="air", kind="air", magnetization_xy=None)]),
        SimpleNamespace(nodes_mm=NODES, triangles=TRIANGLES, element_region_ids=["m", "m", "air"]),
        [{"bx": x, "by": y} for x, y in zip(bx, by)],
        SimpleNamespace(relative_permeability=MU_R, coercivity_margin_eligible=False, coercivity_a_per_m=None,
                        coercivity_ineligible_reason=None))
    found = mesh(element_bx_t=bx, element_by_t=by, element_magnetization_deg=[40.0, 40.0, None])
    assert found.reverse_a_per_m.max() == pytest.approx(halbach["reverse_field_max_a_per_m"])
    mean = float((found.reverse_a_per_m * found.area_mm2).sum() / found.area_mm2.sum())
    assert mean == pytest.approx(halbach["segments"][0]["reverse_field_mean_a_per_m"])


def test_shares_are_of_volume_and_the_threshold_itself_is_not_above():
    found = screening_metrics(field([100.0, 200.0, 300.0], [6.0, 3.0, 1.0]), [0.0, 100.0, 250.0, 300.0])
    assert [row["share"] for row in found["volume_share_above"]] == pytest.approx([1.0, 0.4, 0.1, 0.0])
    assert [row["threshold_a_per_m"] for row in found["volume_share_above"]] == [0.0, 100.0, 250.0, 300.0]
    assert found["reverse_field_max_a_per_m"] == 300.0
    assert (found["magnet_area_mm2"], found["element_count"]) == (10.0, 3)


def test_a_tiny_corner_element_sets_the_maximum_but_not_p99():
    found = screening_metrics(field([100.0, 900.0], [999.0, 1.0]), [500.0])
    assert found["reverse_field_max_a_per_m"] == 900.0
    assert found["reverse_field_p99_a_per_m"] == 100.0
    assert found["volume_share_above"][0]["share"] == pytest.approx(0.001)


def test_splitting_elements_does_not_move_the_percentile_or_the_shares():
    whole = field([100.0, 200.0, 300.0], [97.0, 2.5, 0.5])
    # The corner element cut into 100: a percentile that counts elements would jump to 300.
    split = field([100.0, 200.0] + [300.0] * 100, [97.0, 2.5] + [0.005] * 100)
    assert np.percentile(split.reverse_a_per_m, 99) == 300.0
    for key in ("reverse_field_p99_a_per_m", "reverse_field_max_a_per_m"):
        assert screening_metrics(split, [])[key] == screening_metrics(whole, [])[key]
    assert screening_metrics(whole, [])["reverse_field_p99_a_per_m"] == 200.0
    assert screening_metrics(split, [250.0])["volume_share_above"][0]["share"] == pytest.approx(0.005)


def test_the_percentile_is_the_value_its_share_of_volume_stays_within():
    assert volume_percentile([3.0, 1.0, 2.0], [1.0, 1.0, 1.0], 1.0) == 3.0
    assert volume_percentile([3.0, 1.0, 2.0], [1.0, 1.0, 1.0], 1 / 3) == 1.0
    assert volume_percentile([1.0, 2.0], [99.0, 1.0], 0.99) == 1.0
    assert volume_percentile([1.0, 2.0], [98.9, 1.1], 0.99) == 2.0
    with pytest.raises(ValueError, match="fraction"):
        volume_percentile([1.0], [1.0], 0.0)


def test_positions_that_push_different_parts_add_up():
    first, second = field([900.0, 100.0], [1.0, 1.0]), field([100.0, 900.0], [1.0, 1.0])
    each = [screening_metrics(one, [500.0])["volume_share_above"][0]["share"] for one in (first, second)]
    together = worst_over_positions([first, second])
    assert each == [0.5, 0.5]
    assert screening_metrics(together, [500.0])["volume_share_above"][0]["share"] == 1.0


@pytest.mark.parametrize("other", [
    field([1.0], [1.0]), field([1.0, 1.0], [1.0, 2.0]), field([1.0, 1.0], [1.0, 1.0], ["m", "n"])])
def test_positions_on_different_magnet_meshes_are_refused(other):
    with pytest.raises(ValueError, match="differs between positions"):
        worst_over_positions([field([1.0, 1.0], [1.0, 1.0]), other])


@pytest.mark.parametrize("changes, message", [
    ({"element_magnetization_deg": [0.0, None, None]}, "Magnet element 1"),
    ({"element_bx_t": [float("nan"), 0.0, 0.0]}, "Magnet element 0"),
    ({"triangles": [[0, 1, 2], [0, 4, 4], [0, 2, 4]]}, "Magnet element 1"),
    ({"element_by_t": [0.0]}, "element_by_t has 1 values for 3"),
    ({"regions": ["Air", "Air", "Air"]}, "no magnet elements"),
    ({"br_t": 0.0}, "must be positive"),
    ({"mu_r": float("nan")}, "must be positive"),
])
def test_unusable_input_is_refused_rather_than_left_out(changes, message):
    with pytest.raises(ValueError, match=message):
        mesh(**changes)


@pytest.mark.parametrize("level", [-1.0, float("nan")])
def test_thresholds_must_be_usable(level):
    with pytest.raises(ValueError, match="thresholds"):
        screening_metrics(field([1.0], [1.0]), [level])


def test_coercivity_context_follows_temperature():
    assert coercivity_context("N38SH", None)["intrinsic_coercivity_a_per_m"] == pytest.approx(1_592_000)
    hot = coercivity_context("N38SH", 120.0)
    assert hot["intrinsic_coercivity_a_per_m"] == pytest.approx(1_592_000 * (1 - 0.00535 * 100))
    assert (hot["temperature_C"], hot["reason"]) == (120.0, None)


@pytest.mark.parametrize("grade, temperature, words", [
    ("Ferrite_Y30", 20.0, "No cited coercivity data for Ferrite_Y30"), ("N35", 190.0, "N35 coercivity data cover")])
def test_missing_coercivity_data_give_a_reason_in_ascii(grade, temperature, words):
    found = coercivity_context(grade, temperature)
    assert found["intrinsic_coercivity_a_per_m"] is None
    assert words in found["reason"] and found["reason"].isascii()


# --- One run: the highest value of every magnet element over the solved positions ---------------------------------------

KA = 1000.0 * MU_0 * MU_R  # B along the magnet falls by this much for 1 kA/m of reverse field
SPLIT = [[0, 1, 2], [0, 2, 3]]  # a 2 x 1 mm magnet, cut along one diagonal
OTHER_SPLIT = [[1, 2, 3], [0, 1, 3]]  # the same magnet, cut along the other one, listed in another order


def run_config(grade="N38SH", temperature=None, composition="resultant"):
    """One magnet and no winding: an imported drawing, unless a magnet temperature is set, which drawings do not take."""

    return SimpleNamespace(
        materials=SimpleNamespace(magnet_grade=grade), geometry_reference=None if temperature else "drawing",
        solve_params=SimpleNamespace(magnet_temperature_C=temperature, field_composition_source=composition))


def turned(points, angle_deg):
    angle = math.radians(angle_deg)
    return [[x * math.cos(angle) - y * math.sin(angle), x * math.sin(angle) + y * math.cos(angle)] for x, y in points]


def artifact(angle_deg=0.0, triangles=SPLIT, direction=30.0):
    return {
        "physics_contract": {"regions": [{"id": "air", "kind": "Air"}, {"id": "m1", "kind": "Magnet"}]},
        "mesh": {"nodes": turned(NODES[:4] + [[9.0, 9.0]], angle_deg), "triangles": [[2, 3, 4], *triangles]},
        "element_region_ids": ["air", "m1", "m1"], "element_magnetization": [None, direction + angle_deg, direction + angle_deg],
    }


def drawn(reverse_kA_per_m, angle_deg=0.0, triangles=SPLIT, direction=30.0, **more):
    """One drawn position whose magnet elements see these reverse fields."""

    along = [BR - value * KA for value in reverse_kA_per_m]
    axis = math.radians(direction + angle_deg)
    return {
        "nodes_mm": turned(NODES[:4] + [[9.0, 9.0]], angle_deg), "triangles": [[2, 3, 4], *triangles], "regions": ["air", "magnet", "magnet"],
        "element_bx_t": [0.0, *(b * math.cos(axis) for b in along)], "element_by_t": [0.0, *(b * math.sin(axis) for b in along)], **more,
    }


def shares(record):
    return [row.share_pct for row in record.volume_share_above]


def test_a_run_keeps_each_elements_highest_value_in_any_order_of_positions_and_before_its_mesh_arrives():
    positions = [(drawn([700.0, 100.0]), 0.0), (drawn([300.0, 900.0], 12.0), 12.0), (drawn([500.0, 500.0], -7.0), -7.0)]
    records = []
    for order, mesh_after in (((0, 1, 2), 0), ((2, 1, 0), 2), ((1, 0, 2), 3)):
        history = ReverseFieldHistory(run_config())
        for count, index in enumerate(order):
            if count == mesh_after:
                history.use_mesh(artifact(5.0), 5.0)
            frame, angle = positions[index]
            history.add(magnet_field_sample(frame), angle)
        if mesh_after == 3:
            history.use_mesh(artifact(5.0), 5.0)
        records.append(history.record())
    for record in records:
        assert record.status == "experimental" and record.positions == 3
        assert [row.threshold_kA_per_m for row in record.volume_share_above] == list(THRESHOLDS_KA_PER_M)
        assert shares(record) == [100.0, 100.0, 50.0, 0.0, 0.0]
        assert record.reverse_field_max_kA_per_m == pytest.approx(900.0)
        assert record.intrinsic_coercivity_kA_per_m == 1592.0 and record.intrinsic_coercivity_reason is None


def test_a_position_with_the_magnet_cut_another_way_is_read_by_place_and_not_by_element_number():
    history = ReverseFieldHistory(run_config())
    history.use_mesh(artifact(), 0.0)
    history.add(magnet_field_sample(drawn([100.0, 100.0])), 0.0)
    # The first listed element now covers the far corner, where the second element of the other cut lies.
    history.add(magnet_field_sample(drawn([850.0, 850.0], 3.0, OTHER_SPLIT)), 3.0)
    assert history.record().positions == 2 and shares(history.record())[:3] == [100.0, 100.0, 100.0]


def test_a_small_stressed_corner_of_a_later_mesh_sets_the_highest_value_but_not_the_shares():
    history = ReverseFieldHistory(run_config())
    history.use_mesh(artifact(), 0.0)
    history.add(magnet_field_sample(drawn([100.0, 100.0])), 0.0)
    # The next position cuts off the corner at (2, 0). No centre of the first mesh lies in that small element.
    frame = drawn([100.0, 100.0], 3.0)
    axis = math.radians(33.0)
    values = [BR - value * KA for value in (100.0, 100.0, 1300.0, 100.0)]
    frame.update(
        nodes_mm=turned([*NODES[:4], [1.9, 0.0], [2.0, 0.1]], 3.0), triangles=[[0, 4, 2], [4, 5, 2], [4, 1, 5], [0, 2, 3]],
        regions=["magnet"] * 4, element_bx_t=[b * math.cos(axis) for b in values], element_by_t=[b * math.sin(axis) for b in values])
    history.add(magnet_field_sample(frame), 3.0)
    record = history.record()
    assert record.reverse_field_max_kA_per_m == pytest.approx(1300.0)
    assert record.reverse_field_p99_kA_per_m == pytest.approx(100.0) and shares(record) == [0.0] * 5


def test_a_sector_solve_reads_the_copies_drawn_after_its_sector_too():
    whole = drawn([700.0, 100.0], mesh_info={"sector_tiling": {"triangles": 2}})
    assert len(magnet_field_sample(whole).bx_t) == 2


@pytest.mark.parametrize("break_it", ["no field", "moved", "not finite", "no magnets", "no direction", "no area", "a node nowhere"])
def test_a_field_that_cannot_be_read_gives_a_reason_and_no_values(break_it):
    history, mesh, sample = ReverseFieldHistory(run_config()), artifact(), magnet_field_sample(drawn([700.0, 100.0]))
    if break_it == "no field":
        sample = magnet_field_sample({"regions": ["magnet"]})
    elif break_it == "moved":
        sample = magnet_field_sample({**drawn([700.0, 100.0]), "nodes_mm": [[x + 5.0, y] for x, y in NODES]})
    elif break_it == "not finite":
        sample.bx_t[0] = math.nan
    elif break_it == "no magnets":
        mesh["element_region_ids"] = ["air"] * 3
    elif break_it == "no area":
        mesh["mesh"]["triangles"][1] = [0, 1, 1]
    elif break_it == "a node nowhere":
        mesh["mesh"]["nodes"][1] = [math.nan, 0.0]
    else:
        mesh["element_magnetization"][1] = None
    history.use_mesh(mesh, 0.0)
    history.add(sample, 0.0)
    record = history.record()
    assert record.status == "unavailable" and record.volume_share_above == [] and record.reverse_field_max_kA_per_m is None
    assert record.status_reason.startswith("The field in the magnets could not be read.")


def test_the_magnet_temperature_lowers_both_the_remanence_and_the_coercivity_beside_it(monkeypatch):
    monkeypatch.setattr("backend.demag_screening.equal_magnet_span_deg", lambda config: None)
    history = ReverseFieldHistory(run_config(temperature=100.0))
    history.use_mesh(artifact(), 0.0)
    history.add(magnet_field_sample(drawn([700.0, 100.0])), 0.0)
    record = history.record()
    assert record.magnet_temperature_C == 100.0 and record.remanence_T == pytest.approx(1.26 * (1 - 0.0012 * 80))
    assert record.intrinsic_coercivity_kA_per_m == pytest.approx(1592.0 * (1 - 0.00535 * 80))
    assert record.reverse_field_max_kA_per_m == pytest.approx(700.0 - 1.26 * 0.0012 * 80 / KA)


def test_part_of_a_cycle_and_turned_magnets_are_named_beside_the_values():
    config = run_config()
    config.rotor = SimpleNamespace(magnet_angle_deg=7.5)
    history = ReverseFieldHistory(config)
    history.use_mesh(artifact(), 0.0)
    history.add(magnet_field_sample(drawn([700.0, 100.0])), 0.0)
    part, share, turn = history.record(whole_cycle=False).notes
    assert "part of an electrical cycle" in part and "turns its magnets by 7.5 degrees" in turn
    assert share == "The volume shares grow with the rotor positions solved, so compare only runs with the same positions."
    config.rotor.magnet_angle_deg = 0.0
    assert history.record().notes == [share] and history.record().equal_magnets_combined is False


def test_a_run_with_the_magnets_off_says_so():
    record = ReverseFieldHistory(run_config(composition="armature")).record()
    assert record.status == "unavailable" and "switched off" in record.status_reason


# --- Equal magnets: a short run gives the shares of a long one ----------------------------------------------------------

LOSS_FIXTURES = Path(__file__).resolve().parents[1] / "benchmarks/g-v2.0/fixtures"
CELLS = 4  # places across each magnet, two triangles each


def ring_motor(name="inner_spm", drive="sinusoidal"):
    raw = json.loads((LOSS_FIXTURES / f"loss_{name}_loaded_3000rpm.json").read_text(encoding="utf-8"))
    config = MotorConfig.model_validate(raw.get("config", raw))
    config.solve_params.excitation_mode = drive
    return config


def ring(config, angle_deg, value, magnets=None, small=None):
    """A ring of equal magnets and the reverse field ``value(magnet, place)`` in kA/m, as mesh and as one position.

    With ``magnets`` the mesh holds only so many of them, and the position is drawn as the whole ring, like a solved sector.
    """

    poles, corners, directions, reverse = config.rotor.pole_count, [], [], []
    for magnet in range(poles):
        axis = (magnet + 0.5) * 360.0 / poles + angle_deg
        height = 0.5 if magnet == small else 1.0
        for place in range(CELLS):
            low, high = place - 0.5 * CELLS, place + 1 - 0.5 * CELLS
            a, b, c, d = (20.0, low), (20.0 + height, low), (20.0 + height, high), (20.0, high)
            # Every other magnet is cut along the other diagonal.
            for triangle in (((a, b, c), (a, c, d)) if magnet % 2 else ((b, c, d), (a, b, d))):
                corners.append(turned(triangle, axis))
                directions.append(axis + 180.0 * (magnet % 2))
                reverse.append(value(magnet, place))
    along, axes = BR - np.asarray(reverse) * KA, np.radians(directions)
    meshed = 2 * CELLS * (magnets or poles)
    mesh = {
        "physics_contract": {"regions": [{"id": "m", "kind": "Magnet"}]}, "element_region_ids": ["m"] * meshed,
        "mesh": {"nodes": np.reshape(corners, (-1, 2)).tolist(), "triangles": np.arange(3 * meshed).reshape(-1, 3).tolist()},
        "element_magnetization": directions[:meshed],
    }
    return mesh, MagnetFieldSample(np.asarray(corners), along * np.cos(axes), along * np.sin(axes), poles // (magnets or poles))


def ring_record(config, span_deg, step_deg=3.75, electrical_deg=None, **more):
    """A run whose field depends only on where a magnet stands to the winding: it repeats after one part of the turn."""

    config.materials.magnet_grade, config.solve_params.magnet_temperature_C = "N38SH", None
    poles, history = config.rotor.pole_count, ReverseFieldHistory(config)
    part = 360.0 / _winding_parts(config)
    for electrical in np.arange(0.0, span_deg + 1.0e-9, step_deg) if electrical_deg is None else electrical_deg:
        angle = -electrical / (poles / 2)

        def value(magnet, place, angle=angle):
            along_part = ((magnet * 360.0 / poles + angle) % part) / part
            return 600.0 + 350.0 * math.sin(2.0 * math.pi * along_part + 0.9 * place)

        mesh, sample = ring(config, angle, value, **more)
        if history.needs_mesh:
            history.use_mesh(mesh, angle)
        history.add(sample, angle)
    return history.record(whole_cycle=span_deg >= 180.0)


@pytest.mark.parametrize("drive", ["sinusoidal", "ideal_six_step_120"])
@pytest.mark.parametrize("name", ["inner_spm", "flat_ipm", "outer_spm", "distributed_spm"])
def test_sixty_degrees_of_equal_magnets_give_the_shares_of_a_full_turn(name, drive):
    config = ring_motor(name, drive)
    short = ring_record(config, 60.0)
    assert short.equal_magnets_combined is True and short.notes == [] and short.positions == 17
    # The same motor as an imported drawing: every magnet alone, over a full mechanical turn.
    alone = ring_motor(name, drive).model_copy(update={"geometry_reference": "drawing"})
    long = ring_record(alone, 180.0 * config.rotor.pole_count)
    assert long.equal_magnets_combined is False
    assert shares(short) == pytest.approx(shares(long)) and 0.0 < shares(short)[2] <= 100.0
    assert short.reverse_field_p99_kA_per_m == pytest.approx(long.reverse_field_p99_kA_per_m)
    assert short.reverse_field_max_kA_per_m == pytest.approx(long.reverse_field_max_kA_per_m)


def test_each_magnet_alone_would_depend_on_the_positions_solved():
    alone = ring_motor().model_copy(update={"geometry_reference": "drawing"})
    assert shares(ring_record(alone, 60.0))[2] < shares(ring_record(ring_motor(), 60.0))[2] - 5.0


@pytest.mark.parametrize("span, more", [(45.0, {}), (0.0, {}), (60.0, {"small": 3})])
def test_a_run_too_short_or_magnets_that_differ_keep_each_magnet_alone(span, more):
    record = ring_record(ring_motor(), span, **more)
    assert record.status == "experimental" and record.equal_magnets_combined is False
    assert record.notes[-1].startswith("The volume shares grow with the rotor positions solved")


def test_an_open_ended_sweep_counts_the_step_after_its_last_position():
    assert ring_record(ring_motor(), 56.25).equal_magnets_combined is True


@pytest.mark.parametrize("positions, combined", [
    ([0.0, 30.0, 60.0], True), ([0.0, 30.0], True), ([0.0, 30.0, 44.0], True), ([0.0, 11.0, 22.0, 33.0, 44.0], False),
    ([0.0, 44.0], False), ([0.0, 59.0], False), ([0.0], False),
])
def test_a_wide_gap_between_the_solved_positions_is_not_a_full_span(positions, combined):
    record = ring_record(ring_motor(), max(positions), electrical_deg=positions)
    assert record.positions == len(positions) and record.equal_magnets_combined is combined
    assert bool(record.notes) is not combined


def test_a_small_stressed_element_of_one_pole_counts_in_the_shares():
    """One magnet, not the first, has a triangle split in three. One small part, where no other magnet has a centre, is stressed."""

    config, split = ring_motor(), 3 * 2 * CELLS
    config.materials.magnet_grade, config.solve_params.magnet_temperature_C = "N38SH", None
    mesh, _ = ring(config, 0.0, lambda *_: 300.0)
    corners = np.asarray(mesh["mesh"]["nodes"]).reshape(-1, 3, 2)
    a, b, c = corners[split]
    inner = 0.05 * a + 0.05 * b + 0.9 * c
    corners = np.concatenate([corners, [[a, b, inner], [b, c, inner]]])
    corners[split] = [c, a, inner]
    direction = np.asarray([*mesh["element_magnetization"], *[mesh["element_magnetization"][split]] * 2])
    reverse = np.full(len(corners), 300.0)
    reverse[-1] = 1400.0
    mesh.update(
        mesh={"nodes": corners.reshape(-1, 2).tolist(), "triangles": np.arange(corners.size // 2).reshape(-1, 3).tolist()},
        element_magnetization=direction.tolist(), element_region_ids=["m"] * len(corners))
    history = ReverseFieldHistory(config)
    history.use_mesh(mesh, 0.0)
    for electrical in (0.0, 30.0):
        angle = -electrical / (config.rotor.pole_count / 2)
        axes, along = np.radians(direction + angle), BR - reverse * KA
        moved = np.asarray(turned(corners.reshape(-1, 2), angle)).reshape(corners.shape)
        history.add(MagnetFieldSample(moved, along * np.cos(axes), along * np.sin(axes)), angle)
    record = history.record()
    assert record.equal_magnets_combined is True and record.reverse_field_max_kA_per_m == pytest.approx(1400.0)
    assert all(share > 0.0 for share in shares(record)), "what the maximum exceeds is not 0 %"


@pytest.mark.parametrize("magnets", [1, 2, 4])
def test_a_solved_sector_gives_the_shares_of_the_whole_motor(magnets):
    config = ring_motor("distributed_spm")
    assert config.rotor.pole_count % magnets == 0 and _winding_parts(config) * magnets % config.rotor.pole_count == 0
    whole, sector = ring_record(config, 60.0), ring_record(ring_motor("distributed_spm"), 60.0, magnets=magnets)
    assert sector.equal_magnets_combined is True
    assert shares(sector) == pytest.approx(shares(whole))


def test_a_result_from_before_the_combination_still_loads():
    record = ring_record(ring_motor(), 60.0).model_dump(mode="json")
    assert record["method"] == "linear_magnet_reverse_field/v2"
    del record["equal_magnets_combined"]
    old = MagnetReverseFieldRecord.model_validate({**record, "method": "linear_magnet_reverse_field/v1"})
    assert old.equal_magnets_combined is None
