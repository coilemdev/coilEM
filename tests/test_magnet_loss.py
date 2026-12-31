"""Magnet eddy loss against exact solutions, with no field solve."""

from __future__ import annotations

import math

import numpy as np
import pytest

from backend.loss_breakdown import operating_point_losses
from backend.magnet_loss import (
    MagnetHistory,
    MagnetMesh,
    cut_magnet,
    magnet_eddy_loss,
    magnet_eddy_record,
    magnet_resistivity,
    plate_length_factor,
    skin_depth_m,
)
from backend.models import LossTable
from backend.rotor_iron_loss import RotorSamplingPlan
from tests.test_rotor_loss_accounting import config, rotor, stator

RHO, SPEED_HZ, LENGTH = 1.5e-6, 50.0, 0.05
WIDTH, HEIGHT = 16.0, 3.0  # mm


def slab(nx=7, ny=3, middle=(20.0, 0.0)):
    """A flat magnet, its width along y, as triangles that do not line up with any cut."""

    x = middle[0] + np.linspace(-HEIGHT / 2, HEIGHT / 2, ny + 1)
    y = middle[1] + WIDTH * (np.linspace(0, 1, nx + 1) - 0.5)
    nodes = np.array([[a, b] for b in y for a in x])
    cells = [(j * (ny + 1) + i, j * (ny + 1) + i + 1, (j + 1) * (ny + 1) + i + 1, (j + 1) * (ny + 1) + i) for j in range(nx) for i in range(ny)]
    return nodes[np.array([t for a, b, c, d in cells for t in ((a, b, c), (a, c, d))])]


def turning(corners, shape, order=12, positions=96):
    """A(node, time) = shape(node) * cos(order * angle) over one turn, with three nodes of its own for each triangle."""

    angle = 2 * math.pi * np.arange(positions) / positions
    return np.cos(order * angle)[:, None] * shape(corners).reshape(1, -1)


def own_nodes(corners):
    return np.arange(3 * len(corners)).reshape(-1, 3)


def loss(corners, potential, segments=1, speed_hz=SPEED_HZ, **kwargs):
    pieces = cut_magnet(corners, segments=segments, center_angle_rad=0.0, half_width_mm=WIDTH / 2)
    return magnet_eddy_loss(potential, own_nodes(corners), pieces, mechanical_frequency_hz=speed_hz, resistivity_ohm_m=RHO, length_m=LENGTH, **kwargs)


def even_field_loss(width_mm, order=12, peak_t=0.05):
    """An endless slab in an even alternating field across its width: w^2 omega^2 B^2 / (24 rho) per volume."""

    omega = 2 * math.pi * SPEED_HZ * order
    return (width_mm * 1e-3 * omega * peak_t) ** 2 / (24 * RHO) * WIDTH * HEIGHT * 1e-6 * LENGTH


EVEN = lambda corners: 0.05 * corners[..., 1] * 1e-3  # noqa: E731  B = 0.05 T across the magnet's thickness


@pytest.mark.parametrize("segments", [1, 2, 3, 5])
def test_a_slab_in_an_even_field_matches_the_exact_loss(segments):
    corners = slab()
    found = loss(corners, turning(corners, EVEN), segments)
    assert found.total_w == pytest.approx(even_field_loss(WIDTH / segments), rel=1e-9)
    assert found.loss_w == pytest.approx([found.total_w / segments] * segments, rel=1e-9)
    assert found.net_current_share < 1e-9
    assert int(np.argmax(found.by_order_w)) + 1 == 12


def test_a_constant_or_even_potential_drives_no_loss():
    corners = slab()
    still = np.broadcast_to(EVEN(corners).ravel(), (96, 3 * len(corners)))
    assert loss(corners, still).total_w == pytest.approx(0, abs=1e-20)
    # The same change of A everywhere is a net current, which an insulated piece cannot carry.
    assert loss(corners, turning(corners, lambda c: 0.01 + 0 * c[..., 0])).total_w == pytest.approx(0, abs=1e-20)


def test_the_loss_grows_with_speed_squared_and_falls_with_resistivity():
    corners = slab()
    pieces = cut_magnet(corners, segments=1, center_angle_rad=0.0, half_width_mm=WIDTH / 2)
    potential = turning(corners, EVEN)

    def at(speed, resistivity):
        return magnet_eddy_loss(potential, own_nodes(corners), pieces, mechanical_frequency_hz=speed,
                                resistivity_ohm_m=resistivity, length_m=LENGTH).total_w

    assert at(0.0, RHO) == 0.0
    assert at(100.0, RHO) == pytest.approx(4 * at(50.0, RHO)) and at(50.0, 2 * RHO) == pytest.approx(at(50.0, RHO) / 2)


def test_cutting_a_magnet_keeps_its_area_and_gives_equal_pieces():
    corners = slab()
    for segments in (1, 3, 7):
        pieces = cut_magnet(corners, segments=segments, center_angle_rad=0.0, half_width_mm=WIDTH / 2)
        areas = np.bincount(pieces.piece, weights=pieces.area_m2, minlength=segments)
        assert areas == pytest.approx([WIDTH * HEIGHT * 1e-6 / segments] * segments, rel=1e-9)
        assert pieces.weights.sum(axis=2) == pytest.approx(1.0) and pieces.weights.min() > -1e-12


def test_an_arc_magnet_is_cut_along_radii_wherever_it_sits():
    inner, outer, half = 24.0, 27.0, math.radians(17)
    for middle in (0.0, math.radians(100), math.radians(180)):
        angle, radius = np.linspace(-half, half, 41) + middle, np.linspace(inner, outer, 4)
        nodes = np.array([[r * math.cos(a), r * math.sin(a)] for a in angle for r in radius])
        quads = [(4 * j + i, 4 * j + i + 1, 4 * j + i + 5, 4 * j + i + 4) for j in range(40) for i in range(3)]
        corners = nodes[np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])]
        pieces = cut_magnet(corners, segments=3, center_angle_rad=middle, half_angle_rad=half)
        areas = np.bincount(pieces.piece, weights=pieces.area_m2, minlength=3)
        assert areas == pytest.approx([areas.sum() / 3] * 3, rel=1e-3)
        points = (pieces.weights @ corners[pieces.triangle]).mean(axis=1)
        offset = np.angle(np.exp(1j * (np.arctan2(points[:, 1], points[:, 0]) - middle)))
        assert (np.clip(np.floor((offset + half) / (2 * half / 3)), 0, 2) == pieces.piece).all()


def test_harmonics_add_up_and_can_be_limited():
    corners = slab()
    both = turning(corners, EVEN, 12) + turning(corners, EVEN, 24) / 4
    assert loss(corners, both).total_w == pytest.approx(even_field_loss(WIDTH) * (1 + 4 / 16), rel=1e-9)
    assert loss(corners, both, highest_order=20).total_w == pytest.approx(even_field_loss(WIDTH), rel=1e-9)


def test_the_length_factor_is_the_exact_plate():
    assert plate_length_factor(1.0, 1e6) == pytest.approx(1.0, abs=1e-5)
    assert plate_length_factor(1.0, 1.0) == pytest.approx(0.42173, abs=1e-5)  # a square plate
    # The same plate either way round: the loss per unit area scales with the square of the width used.
    assert plate_length_factor(2.0, 1.0) * 4 == pytest.approx(plate_length_factor(1.0, 2.0), rel=1e-6)

    # A very short piece is a strip as wide as its length, with one end effect: (l/w)^2 (1 - 0.63025 l/w).
    for width, length in ((11.96, 0.004), (10.0, 0.1), (1.0, 0.2)):
        assert plate_length_factor(width, length) == pytest.approx((length / width) ** 2 * (1 - 0.63025 * length / width), rel=1e-5)

    # An independent answer: the stream function on a grid, for a 13 x 15 plate like the outer rotor's magnets.
    width, length, cells = 13.0, 15.0, 120
    hx, hy = width / cells, length / cells
    k = np.arange(1, cells)
    ex, ey = (2 - 2 * np.cos(math.pi * k / cells)) / hx**2, (2 - 2 * np.cos(math.pi * k / cells)) / hy**2
    sines = np.sin(math.pi * np.outer(k, k) / cells)
    source = sines @ np.ones((cells - 1, cells - 1)) @ sines
    stream = sines @ (source / (ex[:, None] + ey[None, :])) @ sines * (2 / cells) ** 2
    grid = stream.sum() * hx * hy / (width**3 * length / 12)
    assert plate_length_factor(width, length) == pytest.approx(grid, rel=1e-3)
    assert length**2 / (length**2 + width**2) / plate_length_factor(width, length) > 1.15, "why the shortcut is not used"


def own_field_ratio(shape, frequency, segments=1):
    """The rule's answer for a potential with this shape across the slab, alternating once a turn."""

    corners = slab(nx=60)
    return loss(corners, turning(corners, shape, 1), segments, frequency).own_field_ratio


def test_the_own_field_of_the_currents_is_the_exact_slab_in_an_even_field():
    # The field in a slab follows cosh(kx)/cosh(kw/2). Integrate its loss and compare.
    for x in (0.5, 1.0, 2.0, 4.0):
        frequency = RHO / (math.pi * 1.05 * 4e-7 * math.pi) * (x / (WIDTH * 1e-3)) ** 2
        assert WIDTH * 1e-3 / skin_depth_m(RHO, frequency) == pytest.approx(x)
        k = (1 + 1j) * x
        y = (np.arange(4000) + 0.5) / 4000 - 0.5
        true = np.mean(np.abs(k * np.sinh(k * y) / np.cosh(k / 2)) ** 2) / (4 * x**4 / 12)
        assert own_field_ratio(EVEN, frequency) == pytest.approx(true, rel=5e-3)
    assert own_field_ratio(EVEN, 0.01) == pytest.approx(1.0, abs=1e-9)


def test_the_own_field_estimate_is_kept_for_every_order():
    corners = slab(nx=60)
    found = loss(corners, turning(corners, EVEN, 12) + turning(corners, EVEN, 36), speed_hz=20 * SPEED_HZ)
    each = found.own_field_ratio_by_order
    assert len(each) == len(found.by_order_w) and each[35] < each[11] < 1, "a faster field is weakened more"
    assert found.own_field_ratio == pytest.approx((found.by_order_w * each).sum() / found.total_w)


@pytest.mark.parametrize("ripples", [0.5, 1.5, 2.5])
def test_a_narrow_ripple_hardly_feels_the_currents_own_field(ripples):
    """Against the same equation solved by finite differences, for a ripple with this many periods across the slab."""

    frequency, width, cells = 20000.0, WIDTH * 1e-3, 600
    depth, x = skin_depth_m(RHO, frequency), (np.arange(cells) + 0.5) / cells
    given = np.cos(2 * math.pi * ripples * (x - 0.5) + 0.7)
    second = (np.diag(np.full(cells, -2.0)) + np.eye(cells, k=1) + np.eye(cells, k=-1)) * (cells / width) ** 2
    second[0, 0] = second[-1, -1] = -((cells / width) ** 2)  # no net current: the own field is zero at both edges
    even = np.eye(cells) - np.full((cells, cells), 1 / cells)  # what the piece's constant takes away
    own = np.linalg.solve(second - 2j / depth**2 * even, 2j / depth**2 * even @ given)
    true = np.sum(np.abs(even @ (given + own)) ** 2) / np.sum(np.abs(even @ given) ** 2)

    def ripple(points):
        return np.cos(2 * math.pi * ripples * points[..., 1] / WIDTH + 0.7) * 1e-4

    found = own_field_ratio(ripple, frequency)
    assert found == pytest.approx(true, abs=0.01)
    assert found > own_field_ratio(EVEN, frequency), "narrower than an even field, so weakened less"


@pytest.mark.parametrize("change", [
    dict(segments=0, half_width_mm=8.0), dict(segments=1), dict(segments=1, half_width_mm=8.0, half_angle_rad=0.1)])
def test_a_magnet_that_cannot_be_cut_is_refused(change):
    with pytest.raises(ValueError):
        cut_magnet(slab(), center_angle_rad=0.0, **change)


POLES, ORDER = 4, 12


def flat_motor(**rotor):
    """A flat-magnet motor with the slab above at each of four poles."""

    motor = config()
    rotor = {"pole_count": POLES, "magnet_shape": "bread_loaf", "magnet_segments_across_width": None, "magnet_segments_along_stack": None, **rotor}
    materials = motor.materials.model_copy(update={"magnet_resistivity_uohm_m": RHO * 1e6})
    return motor.model_copy(update={"rotor": motor.rotor.model_copy(update=rotor), "materials": materials,
                                    "stator": motor.stator.model_copy(update={"stack_length_mm": LENGTH * 1e3})})


def rotate(points, degrees):
    angle = math.radians(degrees)
    return points @ np.array([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])


def solved(angle_deg, wave=None):
    """The mesh sent to the solver with the rotor at this angle, and the field that came back."""

    corners = np.concatenate([rotate(slab().reshape(-1, 2), 90 * pole) for pole in range(POLES)])
    steel = np.array([[0.0, 0.0], [5.0, 0.0], [0.0, 5.0]])
    nodes = np.concatenate([steel, corners])
    triangles = np.arange(len(nodes)).reshape(-1, 3)
    ids = ["rotor_core", *(f"magnet_{pole}" for pole in range(POLES) for _ in range(len(slab())))]
    # B across each magnet's thickness, alternating 12 times a turn, plus a large constant part.
    across = np.concatenate([np.zeros(3), np.tile(slab().reshape(-1, 2)[:, 1], POLES)]) * 1e-3
    potential = across * (0.4 + 0.05 * math.cos(ORDER * math.radians(angle_deg)))
    turned = rotate(nodes, angle_deg)
    kinds = [{"id": "rotor_core", "kind": "RotorCore"}, *({"id": f"magnet_{pole}", "kind": "Magnet"} for pole in range(POLES))]
    artifact = {"mesh": {"nodes": turned.tolist(), "triangles": triangles.tolist()},
                "element_region_ids": ids, "physics_contract": {"regions": kinds}}
    report = {"field_plot": {"nodes_mm": turned.tolist(), "triangles": triangles.tolist(), "az_nodal": potential.tolist(),
                             "regions": ["rotor_core", *["magnet"] * (len(ids) - 1)]}}
    return artifact, report


def measured(motor, positions=96, direction=-1, parts=1):
    plan = RotorSamplingPlan(60 * SPEED_HZ, positions, direction, parts=parts)
    first, _ = solved(plan.mechanical_angles_deg[0])
    mesh = MagnetMesh.from_artifact(first, plan.mechanical_angles_deg[0])
    return magnet_eddy_record(motor, plan, mesh, [mesh.potential(solved(angle)[1], angle) for angle in plan.mechanical_angles_deg])


@pytest.mark.parametrize("across, along", [(None, None), (3, None), (1, 5)])
def test_the_record_of_a_whole_turn_matches_the_exact_slabs(across, along):
    found = measured(flat_motor(magnet_segments_across_width=across, magnet_segments_along_stack=along))
    width, length = WIDTH / (across or 1), LENGTH * 1e3 / (along or 1)
    assert found.piece_width_mm == pytest.approx(width) and found.piece_length_mm == pytest.approx(length)
    assert found.magnet_loss_2d_W == pytest.approx(POLES * even_field_loss(width), rel=1e-9)
    assert found.length_factor == pytest.approx(plate_length_factor(width, length))
    assert found.magnet_loss_W == pytest.approx(found.magnet_loss_2d_W * found.length_factor)
    assert found.loss_by_magnet_W == pytest.approx([found.magnet_loss_W / POLES] * POLES)
    assert (found.main_order, found.main_frequency_Hz) == (ORDER, ORDER * SPEED_HZ) and found.net_current_share < 1e-9
    assert found.piece_skin_depths == pytest.approx(width * 1e-3 / skin_depth_m(RHO, ORDER * SPEED_HZ))
    assert 0 <= found.ignored_field_error_pct < 1


def test_a_field_that_does_not_belong_to_the_mesh_is_refused():
    artifact, report = solved(0.0)
    mesh = MagnetMesh.from_artifact(artifact, 0.0)
    plot = report["field_plot"]
    swapped = {"field_plot": {**plot, "regions": ["magnet", "rotor_core", *plot["regions"][2:]]}}
    shorter = {"field_plot": {**plot, "triangles": plot["triangles"][:-1]}}
    for wrong, angle, reason in ((swapped, 0.0, "not the mesh's magnets"), (shorter, 0.0, "sent to the solver"), (report, 7.0, "moved")):
        with pytest.raises(ValueError, match=reason):
            mesh.potential(wrong, angle)
    plan = RotorSamplingPlan(60 * SPEED_HZ, 96)
    with pytest.raises(ValueError, match="every planned position"):
        magnet_eddy_record(flat_motor(), plan, mesh, [mesh.potential(report, 0.0)] * 95)


def test_the_solver_gives_the_potential_in_webers_per_metre():
    """The unit the loss assumes: the app's own field routine turns 0.05 T times metres into 0.05 T."""

    from backend.field_lines import generate_element_b_components

    nodes = [[0.0, 0.0], [2.0, 0.0], [0.0, 2.0]]
    bx, by = generate_element_b_components(nodes, [[0, 1, 2]], [0.05 * y * 1e-3 for _, y in nodes])
    assert (bx[0], by[0]) == pytest.approx((0.05, 0.0), abs=1e-12)


def test_every_resistivity_names_its_source():
    motor = config()

    def of(grade, entered=None):
        return magnet_resistivity(motor.model_copy(update={"materials": motor.materials.model_copy(
            update={"magnet_grade": grade, "magnet_resistivity_uohm_m": entered})}))

    assert of("N42")[0] == of("N38SH")[0] == 1.3e-6 and "Arnold" in of("N42")[1]
    assert of("Ferrite_Y30")[0] == 100.0 and "Dexter" in of("Ferrite_Y30")[1]
    assert of("N42", 1.5) == (1.5e-6, "Entered in the design")


def test_one_repeating_part_of_the_turn_gives_the_record_of_the_whole_turn():
    whole, part = measured(flat_motor()), measured(flat_motor(), positions=16, parts=6)
    assert part.samples_per_mechanical_turn == whole.samples_per_mechanical_turn == 96
    assert (part.main_order, part.main_frequency_Hz) == (ORDER, ORDER * SPEED_HZ)
    assert part.magnet_loss_W == pytest.approx(whole.magnet_loss_W, rel=1e-9)
    assert part.piece_skin_depths == pytest.approx(whole.piece_skin_depths)
    assert part.ignored_field_error_pct == pytest.approx(whole.ignored_field_error_pct)


PLAN = RotorSamplingPlan(60 * SPEED_HZ, 96)


def history(change=lambda index, angle: angle):
    collected = MagnetHistory(97)
    for index, angle in enumerate((*PLAN.mechanical_angles_deg, -360.0)):
        artifact, report = solved(angle)
        collected.add(index, artifact, solved(change(index, angle))[1] if change(index, angle) != angle else report, angle)
    return collected


def test_a_full_turn_is_collected_and_becomes_a_record():
    found = history().record(flat_motor(), PLAN)
    assert found.status == "experimental" and found.magnet_loss_W == pytest.approx(measured(flat_motor()).magnet_loss_W, rel=1e-9)
    assert "% high" not in found.status_reason, "narrow, slow magnets need no warning"


def test_a_turn_that_cannot_be_used_makes_the_loss_unavailable_with_its_reason():
    moved = history(lambda index, angle: angle + (3 if index == 5 else 0)).record(flat_motor(), PLAN)
    assert moved.status == "unavailable" and "moved within the rotor" in moved.status_reason and moved.magnet_loss_W is None
    assert "A position is missing" in MagnetHistory(97).record(flat_motor(), PLAN).status_reason
    drifted = history()
    drifted.potentials[-1] = drifted.potentials[-1] + 1e-4
    assert "does not return to its start" in drifted.record(flat_motor(), PLAN).status_reason


def test_wide_magnets_at_high_speed_say_how_much_too_high_the_loss_reads():
    fast = RotorSamplingPlan(60 * 40 * SPEED_HZ, 96)
    collected = history()
    found = collected.record(flat_motor(), fast)
    assert found.ignored_field_error_pct > 5
    assert f"An estimate puts it up to about {found.ignored_field_error_pct:.0f}% high here." in found.status_reason
    # The slab's field is even, so this is the exact slab: 1 - 17/420 x^4 for a narrow one.
    slow = history().record(flat_motor(), PLAN)
    assert slow.ignored_field_error_pct == pytest.approx(100 * 17 / 420 * slow.piece_skin_depths**4, rel=0.05)
    assert "% high" not in slow.status_reason


def test_loss_in_the_highest_harmonics_says_the_positions_may_be_too_few():
    collected, plan = history(), PLAN
    assert collected.record(flat_motor(), plan).last_harmonics_share < 1e-9
    fine = collected.mesh.nodes_mm[:, 1] * 1e-3 * 0.05 * ORDER / 40
    angles = np.radians(np.append(plan.mechanical_angles_deg, plan.mechanical_angles_deg[0]))
    collected.potentials = [potential + fine * math.cos(40 * angle) for potential, angle in zip(collected.potentials, angles)]
    found = collected.record(flat_motor(), plan)
    assert found.last_harmonics_share > 0.05 and "highest quarter of the harmonics" in found.status_reason


def test_the_magnets_brake_the_rotor_and_join_the_total_once():
    motor = config()
    magnets = history().record(flat_motor(), PLAN)
    _, without = operating_point_losses(motor, 2.0, stator(), rotor_iron_loss=rotor())
    _, losses = operating_point_losses(motor, 2.0, stator(), rotor_iron_loss=rotor().model_copy(update={"magnets": magnets}))
    watts = magnets.magnet_loss_W
    assert losses.magnet_loss_W == watts > 0
    assert losses.total_loss_W == pytest.approx(without.total_loss_W + watts, rel=1e-12)
    assert losses.shaft_power_W == pytest.approx(without.shaft_power_W - watts, rel=1e-12)
    assert losses.input_power_W == pytest.approx(without.input_power_W, rel=1e-12)
    assert losses.efficiency_pct < without.efficiency_pct and losses.efficiency_status_reason.endswith("rotor iron loss and magnet loss.")
    part = LossTable.from_breakdown(losses, stator()).part("magnets")
    assert (part.loss_W, part.status) == (watts, "experimental")
    assert LossTable.from_breakdown(without, stator()).part("magnets").status == "not_calculated"


def test_a_magnet_loss_that_failed_withholds_the_efficiency():
    failed = rotor().model_copy(update={"magnets": MagnetHistory(97).record(flat_motor(), PLAN)})
    _, losses = operating_point_losses(config(), 2.0, stator(), rotor_iron_loss=failed)
    assert losses.efficiency_pct is None and "Efficiency needs the magnet loss" in losses.efficiency_status_reason
    assert losses.rotor_iron_loss_W is not None and losses.magnet_loss_W is None
