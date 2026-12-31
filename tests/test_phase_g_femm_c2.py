"""C2 field and mesh checks independent of the Windows FEMM installation."""

import math

import numpy as np
import pytest

from tools.phase_g_femm import c2, contract


def test_answer_and_curl_use_signed_dc_solution_in_si_units(tmp_path):
    path = tmp_path / "solution.ans"
    path.write_text(
        '<BlockName> = "Magnet_N_1"\n[NumBlockLabels] = 1\n0 0 1 -1 0 0 1001 1 0\n'
        "[Solution]\n3\n0 0 0.1 -1\n2 0 0.094 -1\n0 1 0.102 -1\n1\n0 1 2 0 -1 -1 -1 2.31\n",
        encoding="ascii",
    )
    corners, az, groups = c2.answer_fields(path)
    assert groups.tolist() == [1001]
    for order in ([0, 1, 2], [2, 1, 0]):
        np.testing.assert_allclose(c2.curl(corners[:, order], az[:, order]), [[2, 3]])
    with pytest.raises(ValueError, match="Degenerate"):
        c2.curl(corners[:, [0, 1, 1]], az)


@pytest.mark.parametrize("motor", c2.SHAPES)
def test_segment_boundaries_and_whole_magnet_area(motor):
    poles = 10 if motor == "outer_spm" else 8
    r0, r1, half = c2.SHAPES[motor]
    triangles = []
    for pole in range(poles):
        theta = math.tau * pole / poles
        for a, b in zip(np.linspace(-half, half, 4)[:-1], np.linspace(-half, half, 4)[1:], strict=True):
            p, q, r, s = (c2.local_point(motor, theta, radius, side)
                          for radius, side in ((r0, a), (r1, a), (r1, b), (r0, b)))
            triangles.extend(((p, q, r), (p, r, s)))
    corners = np.array(triangles)
    segment = np.arange(len(corners)) // 2
    # Refine arcs to meet the same 0.5% area audit as a FEMM mesh.
    if motor != "flat_ipm":
        sections = []
        for tri1, tri2 in zip(corners[::2], corners[1::2], strict=True):
            p, q, r = tri1
            s = tri2[2]
            mid = (q + r) / np.linalg.norm(q + r)
            u, v = mid * r0, mid * r1
            sections.extend(((p, q, v), (p, v, u), (u, v, r), (u, r, s)))
        corners, segment = np.array(sections), np.repeat(segment, 2)
    areas = c2.audit_segments(corners, segment, motor, poles)
    assert len(areas) == poles * 3
    with pytest.raises(ValueError, match="Missing"):
        c2.audit_segments(corners[segment > 0], segment[segment > 0], motor, poles)
    with pytest.raises(ValueError, match="crosses"):
        c2.audit_segments(corners, np.roll(segment, 1), motor, poles)
    with pytest.raises(ValueError, match="areas"):
        c2.audit_segments(corners[1:], segment[1:], motor, poles)


def test_c2_requires_external_storage_and_a_registered_motor(tmp_path):
    with pytest.raises(ValueError, match="external"):
        c2.register(contract.ROOT / "results", "inner_spm")
    with pytest.raises(ValueError, match="registered"):
        c2.register(tmp_path, "distributed_spm")
