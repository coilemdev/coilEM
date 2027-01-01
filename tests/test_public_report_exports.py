"""Public single-run report and replay package contracts."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest

from backend.models import MotorConfig
from backend.public_report import (
    _angle_axis_end,
    _design_setting_groups,
    _electrical_angle_ticks,
    _flatten,
    _plain,
    build_public_run_csv,
    build_public_run_pdf,
    write_replayable_run_package,
)
from backend.qualification import BENCHMARKS_URL, BUILD_NOT_PUBLICLY_QUALIFIED_REASON
from backend.solve_workspace import SolveWorkspace, SolveWorkspaceError

pypdf = pytest.importorskip("pypdf")

CONFIG = json.loads(Path("tests/fixtures/spm_4p12s_simple.json").read_text(encoding="utf-8"))


def _result() -> dict:
    angles = [0.0, 30.0, 60.0, 90.0]
    return {
        "summary": {
            "avg_torque_Nm": 4.25,
            "torque_ripple_pct": 2.5,
            "back_emf_fundamental_V": 18.75,
            "back_emf_thd_pct": 3.2,
            "Kt_Nm_per_A": 0.425,
            "peak_flux_density_teeth_T": 1.62,
            "peak_flux_density_yoke_T": 1.34,
            "solve_time_s": 12.5,
        },
        "torque_waveform": {
            "electrical_angle_deg": angles,
            "torque_Nm": [4.1, 4.3, 4.2, 4.4],
        },
        "back_emf_waveform": {
            "electrical_angle_deg": angles,
            "phase_a_V": [0.0, 9.0, 18.0, 9.0],
            "phase_b_V": [-15.6, -18.0, -9.0, 0.0],
            "phase_c_V": [15.6, 9.0, -9.0, -9.0],
        },
        "solve_metadata": {
            "solver_name": "magneto2d-rust-0.3.2",
            "mesh_element_count": 12345,
            "rotor_positions": 4,
            "mesh_density": "normal",
        },
        "warnings": ["Peak tooth flux density is near the review threshold."],
    }


@pytest.mark.parametrize(
    "untrusted_text",
    ["=1+1", "+1+1", "-1+1", "@SUM(1,1)", "\t=1+1", "\r=1+1", "\n=1+1", "  =1+1"],
)
def test_csv_exports_untrusted_text_as_literals_without_changing_numeric_data(
    untrusted_text: str,
) -> None:
    arguments = {
        "project": {},
        "request": {"resolved_config": {"materials": {"source": untrusted_text}}},
        "result": {
            "summary": {"avg_torque_Nm": -4.25},
            "back_emf_waveform": {"phase_a_V": [-15.6, 0.0, 15.6]},
            "warnings": [untrusted_text],
        },
        "material": {"records": [{"material_name": untrusted_text}]},
        "manifest": {"project_name": untrusted_text},
    }
    original = deepcopy(arguments)

    rows = list(csv.reader(io.StringIO(build_public_run_csv(**arguments).decode("utf-8"))))

    assert ["identity", "project_name", "", "'" + untrusted_text, ""] in rows
    assert ["material", "material_name", "", "'" + untrusted_text, "0"] in rows
    assert ["setting", "materials.source", "", "'" + untrusted_text, ""] in rows
    # Warnings are intentionally stripped by the report's existing normalization.
    assert ["warning", "message", "", "'" + untrusted_text.strip(), "0"] in rows
    assert ["summary", "avg_torque_Nm", "N m", "-4.25", ""] in rows
    assert ["back_emf_waveform", "phase_a_V", "V", "-15.6", "0"] in rows
    assert ["back_emf_waveform", "phase_a_V", "V", "0", "1"] in rows
    assert arguments == original


def test_an_old_triangle_run_keeps_its_mesher_in_both_reports() -> None:
    """coilEM no longer includes that mesher. A run it made can still be exported, and says what made its mesh."""

    config = deepcopy(CONFIG)
    config["solve_params"] = {**config["solve_params"], "mesher": "triangle", "mesh_density": "normal"}
    result = _result()
    result["solve_metadata"].update(mesher="triangle", mesh_source_detail="triangle_stator_gmsh_rotor")
    arguments = {"project": {}, "request": {"resolved_config": config}, "result": result, "material": {"records": []},
                 "manifest": {"project_name": "Triangle run", "run_id": "old", "completed_at": "2026-12-01T12:00:00Z"}}
    rows = list(csv.reader(io.StringIO(build_public_run_csv(**arguments).decode("utf-8"))))
    assert ["setting", "solve_params.mesher", "", "triangle", ""] in rows
    text = " ".join(" ".join((page.extract_text() or "").split()) for page in pypdf.PdfReader(io.BytesIO(build_public_run_pdf(**arguments))).pages)
    assert "Mesher triangle" in text


@pytest.mark.parametrize("linked_directory", [False, True])
def test_replay_package_rejects_symlinks_without_reading_outside_files(
    tmp_path: Path,
    linked_directory: bool,
) -> None:
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    (run_directory / "project.openem").write_text("{}", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("private audit sentinel", encoding="utf-8")
    link = run_directory / "linked-evidence"
    try:
        link.symlink_to(outside if linked_directory else sentinel, target_is_directory=linked_directory)
    except OSError as exc:
        pytest.skip(f"Symlink creation unavailable on this platform: {exc}")
    target = tmp_path / "run-package.zip"

    with pytest.raises((ValueError, OSError)):
        write_replayable_run_package(
            run_directory,
            target,
            completed_at="2026-10-09T00:00:00Z",
        )

    assert sentinel.read_text(encoding="utf-8") == "private audit sentinel"
    assert link.is_symlink()
    if target.is_file() and zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as archive:
            assert not any("linked-evidence" in name for name in archive.namelist())


def test_replay_package_rejects_linked_output_without_overwriting_user_file(
    tmp_path: Path,
) -> None:
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    (run_directory / "project.openem").write_text("{}", encoding="utf-8")
    sentinel = tmp_path / "existing-user-file.txt"
    sentinel.write_text("preserve existing user data", encoding="utf-8")
    target = run_directory / "run-package.zip"
    try:
        target.symlink_to(sentinel)
    except OSError as exc:
        pytest.skip(f"Symlink creation unavailable on this platform: {exc}")

    with pytest.raises((ValueError, OSError)):
        write_replayable_run_package(
            run_directory,
            target,
            completed_at="2026-10-09T00:00:00Z",
        )

    assert sentinel.read_text(encoding="utf-8") == "preserve existing user data"
    assert target.is_symlink()


@pytest.mark.parametrize("used", ["weighted_stress", "contour", None])
def test_pdf_reports_actual_torque_method_separately_from_request(used):
    config = deepcopy(CONFIG)
    config["solve_params"]["torque_method"] = "weighted_stress"
    result = _result()
    result["solve_metadata"]["torque_method"] = used
    pdf = build_public_run_pdf(
        project=config, request={"resolved_config": config}, result=result, material={}, manifest={},
    )
    text = "\n".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf)).pages)
    assert f"Torque method used\n{ {'weighted_stress': 'Weighted stress', 'contour': 'contour'}.get(used, 'Not recorded')}" in text
    assert "Torque method requested\nWeighted stress" in text


def _complete_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("COILEM_BUILD_COMMIT", "a" * 40)
    workspace = SolveWorkspace(tmp_path / "data")
    writer = workspace.begin_run(
        project_name="M350 launch motor.coilem",
        config=CONFIG,
        submitted_request={"config": CONFIG, "project_name": "M350 launch motor"},
    )
    location = writer.complete(_result_with_motor_field())
    return workspace, location


def _result_with_motor_field() -> dict:
    result = _result()
    result["field_line_plot"] = {
        "nodes_mm": [[-2, -1], [2, -1], [2, 1], [-2, 1], [0, 0]],
        "triangles": [[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]],
        "regions": ["stator_yoke", "slot_winding", "magnet", "rotor_core"],
        "element_b_mag_t": [0.0, 1.0, 2.0, 3.0],
        "contour_levels": [{"level": 0.1, "segments_mm": [[-1, 0, 1, 0]]}],
    }
    result["field_line_frames"] = [{"angle_deg": 45.0}]
    return result


def test_pdf_embeds_stored_motor_and_field_with_correct_orientation_and_range():
    arguments = {
        "project": CONFIG, "request": {"resolved_config": CONFIG},
        "result": _result_with_motor_field(), "material": {}, "manifest": {},
    }
    pdf = build_public_run_pdf(**arguments)
    assert build_public_run_pdf(**arguments) == pdf
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    figure_page = reader.pages[1]
    text = figure_page.extract_text()
    assert "2D motor cross-section" in text
    assert "Solved flux-density heatmap" in text
    assert "45 deg electrical / 22.5 deg mechanical" in text
    assert "Flux density |B| (T)" in text
    assert "\n0\n" in text and "\n3\n" in text
    images = [image.image.convert("RGB") for image in figure_page.images]
    assert len(images) == 2
    geometry = next(image for image in images if image.getpixel((600, 800)) == (138, 155, 173))
    field = next(image for image in images if image.getpixel((600, 800)) == (20, 42, 97))
    assert geometry.getpixel((600, 400)) == (229, 62, 62)  # Magnet above center.
    assert field.getpixel((200, 650)) == (220, 61, 61)  # Highest |B| at left.
    # The app draws arrows along B now, not field lines, and so does the report (#348).
    assert field.getpixel((600, 600)) != (241, 194, 50)
    assert "White arrows" not in text  # This plot recorded no B components, so there are none to draw.
    assert field.getpixel((20, 20)) == (255, 255, 255)  # Preserve equal aspect.


def test_pdf_field_page_draws_the_apps_arrows_along_b():
    result = _result_with_motor_field()
    # B along +x in every element, as strong everywhere: every arrow is drawn at full strength.
    result["field_line_plot"].update(element_bx_t=[1.0] * 4, element_by_t=[0.0] * 4, element_b_mag_t=[1.0] * 4)
    pdf = build_public_run_pdf(project=CONFIG, request={"resolved_config": CONFIG}, result=result, material={}, manifest={})
    figure_page = pypdf.PdfReader(io.BytesIO(pdf)).pages[1]
    text = figure_page.extract_text()
    assert "White arrows: direction of B" in text and "Arrows show the direction of B" in text
    field = [image.image.convert("RGB") for image in figure_page.images][-1]
    pixels = field.getdata()
    arrow = sum(1 for pixel in pixels if min(pixel) >= 240 and pixel != (255, 255, 255))
    assert arrow > 500, "the arrows' light fill is drawn over the heatmap"
    assert not any(pixel == (241, 194, 50) for pixel in pixels), "no yellow field lines"


@pytest.mark.parametrize("bad_values", [[0.0], [0.0, 1.0, float("nan"), 3.0], [0.0, -1.0, 2.0, 3.0]])
def test_invalid_field_values_keep_geometry_but_explain_unavailable_heatmap(bad_values):
    result = _result_with_motor_field()
    result["field_line_plot"]["element_b_mag_t"] = bad_values
    reader = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(
        project=CONFIG, request={"resolved_config": CONFIG},
        result=result, material={}, manifest={},
    )))
    page = reader.pages[1]
    assert len(page.images) == 1
    assert "Heatmap unavailable" in page.extract_text()


def test_invalid_saved_mesh_does_not_draw_a_partial_motor():
    result = _result_with_motor_field()
    result["field_line_plot"]["triangles"][0] = [-1, 1, 4]
    reader = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(
        project=CONFIG, request={"resolved_config": CONFIG},
        result=result, material={}, manifest={},
    )))
    page = reader.pages[1]
    assert len(page.images) == 0
    assert "Motor figure unavailable" in page.extract_text()
    assert "Heatmap unavailable" in page.extract_text()


def test_stored_pdf_csv_and_package_are_bound_to_one_immutable_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, location = _complete_run(tmp_path, monkeypatch)
    loaded = workspace.load_run(location.project_slug, location.run_id)
    manifest = loaded["manifest"]
    project = loaded["project"]
    request = loaded["request"]
    result = loaded["result"]
    material = json.loads((location.path / "material.json").read_text(encoding="utf-8"))

    pdf_path = workspace.resolve_export(
        location.project_slug,
        location.run_id,
        "pdf",
    )
    csv_path = workspace.resolve_export(
        location.project_slug,
        location.run_id,
        "csv",
    )
    package_path = workspace.resolve_export(
        location.project_slug,
        location.run_id,
        "package",
    )
    pdf_bytes = pdf_path.read_bytes()
    csv_bytes = csv_path.read_bytes()

    # ReportLab is run in invariant mode and reads no current/live state.
    arguments = {
        "project": project,
        "request": request,
        "result": result,
        "material": material,
        "manifest": manifest,
    }
    assert build_public_run_pdf(**arguments) == pdf_bytes
    assert build_public_run_csv(**arguments) == csv_bytes

    text = "\n".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)
    for expected in (
        "M350 launch motor.coilem",
        location.run_id,
        manifest["completed_at"],
        "M350-50A",
        "d6096df7cc7103e8b9fc77407b1750e8ddf9f5d0cd1fdf8ad748d9febf896c3d",
        "magneto2d-rust-0.3.2",
        "12345",
        "4.25 N m",
        "Peak tooth flux density is near the review threshold.",
        "temperature prediction is not included",
        "Resolved settings for this design",
        "Every stored setting, including those left out here, is in the setting rows of",
        manifest["bindings"]["resolved_request_sha256"],
    ):
        assert expected in text

    rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8"))))
    assert ["report_schema", "coilem.single_run_report.v1"] in rows
    assert [
        "identity",
        "run_id",
        "",
        location.run_id,
        "",
    ] in rows
    assert [
        "identity",
        "completed_at",
        "",
        manifest["completed_at"],
        "",
    ] in rows
    assert ["summary", "avg_torque_Nm", "N m", "4.25", ""] in rows
    assert ["setting", "materials.stator_steel", "", "M350-50A", ""] in rows
    # The CSV keeps every resolved setting, also those the PDF leaves out.
    assert [row[1:4] for row in rows if row[0] == "setting"] == [
        [field, "", _plain(value)] for field, value in _flatten(request["resolved_config"])
    ]
    assert [
        "solve_metadata",
        "solver_name",
        "",
        "magneto2d-rust-0.3.2",
        "",
    ] in rows

    with zipfile.ZipFile(package_path) as archive:
        assert {
            "manifest.json",
            "project.coilem",
            "request.json",
            "result.json",
            "material.json",
            "report/report.pdf",
            "report/report.csv",
            "report/summary.json",
        } <= set(archive.namelist())
        packaged_manifest = json.loads(archive.read("manifest.json"))
        expected_packaged_manifest = deepcopy(manifest)
        expected_packaged_manifest["exports"]["package_sha256"] = None
        assert packaged_manifest == expected_packaged_manifest
        assert json.loads(archive.read("project.coilem")) == project
        assert archive.read("report/report.pdf") == pdf_bytes
        assert archive.read("report/report.csv") == csv_bytes

    # The package is not stored with the run (it repeated every artifact); it
    # is built for the download, outside the run budget, and always the same.
    assert manifest["exports"]["package_sha256"] is None
    assert manifest["exports"]["package_mode"] == "on_demand"
    assert not (location.path / "report" / "run-package.zip").exists()
    assert workspace.is_export_scratch(package_path)
    assert not workspace.is_export_scratch(location.path)
    rebuilt = workspace.resolve_export(location.project_slug, location.run_id, "package")
    assert rebuilt != package_path
    assert rebuilt.read_bytes() == package_path.read_bytes()


def test_six_step_exports_preserve_drive_identity_waveforms_and_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COILEM_BUILD_COMMIT", "b" * 40)
    config = deepcopy(CONFIG)
    config["solve_params"].update(
        {
            "excitation_mode": "ideal_six_step_120",
            "current_amplitude_A": 42.0,
            "current_amplitude_convention": "plateau",
            "commutation_advance_deg": 7.5,
            "phase_connection": "wye",
        }
    )
    result = _result()
    result["phase_current_waveform"] = {
        "electrical_angle_deg": [0.0, 30.0, 60.0, 90.0],
        "phase_a_A": [42.0, 42.0, 0.0, 0.0],
        "phase_b_A": [-42.0, -42.0, -42.0, -42.0],
        "phase_c_A": [0.0, 0.0, 42.0, 42.0],
    }
    result["back_emf_waveform"].update(
        {
            "line_ab_V": [15.6, 27.0, 27.0, 9.0],
            "line_bc_V": [-31.2, -27.0, 0.0, 9.0],
            "line_ca_V": [15.6, 0.0, -27.0, -18.0],
        }
    )
    result["solve_metadata"].update(
        {
            "excitation_mode": "ideal_six_step_120",
            "current_amplitude_A": 42.0,
            "current_amplitude_convention": "plateau",
            "commutation_advance_deg": 7.5,
            "phase_connection": "wye",
            "excitation_convention_version": "openem.bldc_six_step/v1",
            "loaded_cycle_complete": False,
        }
    )
    workspace = SolveWorkspace(tmp_path / "data")
    writer = workspace.begin_run(
        project_name="six-step.coilem",
        config=config,
        submitted_request={"config": config, "project_name": "six-step"},
    )
    location = writer.complete(result)
    loaded = workspace.load_run(location.project_slug, location.run_id)

    excitation = loaded["manifest"]["provenance"]["excitation"]
    assert excitation == {
        "mode": "ideal_six_step_120",
        "current_amplitude_A": 42.0,
        "current_amplitude_convention": "plateau",
        "commutation_advance_deg": 7.5,
        "phase_connection": "wye",
    }
    pdf_text = "\n".join(
        page.extract_text() or ""
        for page in pypdf.PdfReader(location.path / "report" / "report.pdf").pages
    )
    assert "Ideal six-step (120 deg)" in pdf_text
    assert "Conducting phase current" in pdf_text
    assert "42 A plateau" in pdf_text or "42.0 A plateau" in pdf_text
    assert "7.5 deg" in pdf_text
    assert "PWM, switching ripple" in pdf_text

    csv_text = (location.path / "report" / "report.csv").read_text(encoding="utf-8")
    assert "phase_current_waveform,phase_a_A,A,42,0" in csv_text
    assert "back_emf_waveform,line_ab_V,V,15.6,0" in csv_text
    assert "setting,solve_params.commutation_advance_deg,,7.5," in csv_text
    assert "Ideal six-step is an ideal current excitation only" in csv_text

    package_path = workspace.resolve_export(location.project_slug, location.run_id, "package")
    with zipfile.ZipFile(package_path) as archive:
        packaged_result = json.loads(archive.read("result.json"))
        assert packaged_result["phase_current_waveform"] == result["phase_current_waveform"]
        packaged_request = json.loads(archive.read("request.json"))
        assert packaged_request["resolved_config"]["solve_params"]["excitation_mode"] == "ideal_six_step_120"


def test_tampered_run_builds_no_replay_package(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, location = _complete_run(tmp_path, monkeypatch)
    pdf_path = location.path / "report" / "report.pdf"
    pdf_path.write_bytes(pdf_path.read_bytes() + b"tampered")

    loaded = workspace.load_run(location.project_slug, location.run_id)

    assert loaded["integrity"]["valid"] is False
    assert loaded["integrity"]["export_mismatches"] == ["pdf"]
    with pytest.raises(SolveWorkspaceError, match="integrity check"):
        workspace.resolve_export(
            location.project_slug,
            location.run_id,
            "package",
        )
    assert not list(workspace.export_scratch_root.glob("*.zip"))


def test_stored_replay_package_of_an_older_run_is_still_verified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Runs saved before packages were built on download keep their stored zip."""

    workspace, location = _complete_run(tmp_path, monkeypatch)
    manifest_path = location.path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    del manifest["exports"]["package_mode"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    package_path = location.path / "report" / "run-package.zip"
    write_replayable_run_package(location.path, package_path, completed_at=manifest["completed_at"])
    manifest["exports"]["package_sha256"] = hashlib.sha256(package_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    loaded = workspace.load_run(location.project_slug, location.run_id)
    assert loaded["integrity"]["valid"] is True
    assert workspace.resolve_export(location.project_slug, location.run_id, "package") == package_path.resolve()

    package_path.write_bytes(package_path.read_bytes() + b"tampered")
    loaded = workspace.load_run(location.project_slug, location.run_id)
    assert loaded["integrity"]["valid"] is False
    assert loaded["integrity"]["export_mismatches"] == ["package"]
    with pytest.raises(SolveWorkspaceError, match="integrity check"):
        workspace.resolve_export(location.project_slug, location.run_id, "package")


def test_package_download_is_built_for_the_request_and_removed_after(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from backend.public_main import app

    workspace, location = _complete_run(tmp_path, monkeypatch)
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(tmp_path / "data"))
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.get(f"/runs/{location.project_slug}/{location.run_id}/package.zip")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert "result.json" in archive.namelist()
    assert not list(workspace.export_scratch_root.glob("*.zip"))
    assert not (location.path / "report" / "run-package.zip").exists()


def test_missing_or_older_run_export_fails_with_migration_guidance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, location = _complete_run(tmp_path, monkeypatch)
    (location.path / "report" / "report.pdf").unlink()

    with pytest.raises(SolveWorkspaceError, match="integrity check"):
        workspace.resolve_export(location.project_slug, location.run_id, "pdf")

    workspace, location = _complete_run(tmp_path / "older", monkeypatch)
    manifest_path = location.path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] = "coilem.solve_run.v1"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(SolveWorkspaceError, match="older manifest"):
        workspace.resolve_export(location.project_slug, location.run_id, "csv")


# The PDF lists the settings that define the design (#52); the CSV and
# request.json keep every resolved value.
EXAMPLES = Path("frontend/src/public/examples")
_POCKET_SETTINGS = {
    "flat_buried": {"Flat buried magnet shape", "Bridge thickness", "Side bridge thickness"},
    "v_shape": {"V angle", "V depth", "Inner web thickness", "Outer bridge thickness"},
}


def _resolved(raw: dict) -> dict:
    """A resolved_config as the solve route stores it."""

    return MotorConfig.model_validate(raw).model_dump(mode="json")


def _setting_labels(config: dict) -> dict[str, dict[str, str]]:
    return {title: dict(entries) for title, entries in _design_setting_groups(config)}


def _settings_page_text(config: dict) -> str:
    """The text of the PDF page holding the settings section, which must fit on it."""

    pdf = build_public_run_pdf(
        project={"topology": config["topology"]},
        request={"resolved_config": config},
        result=_result(),
        material={},
        manifest={"bindings": {"resolved_request_sha256": "f" * 64}},
    )
    pages = [page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf)).pages]
    first = next(index for index, text in enumerate(pages) if "Resolved settings for this design" in text)
    last = next(index for index, text in enumerate(pages) if "Every stored setting" in text)
    assert first == last, "the settings section fits on one page"
    return pages[first]


def _bundled_configs() -> dict[str, dict]:
    configs = {"spm_4p12s_simple": _resolved(CONFIG)}
    for path in sorted(EXAMPLES.glob("*.openem")):
        configs[path.stem] = _resolved(json.loads(path.read_text(encoding="utf-8")))
    return configs


@pytest.mark.parametrize("name", sorted(_bundled_configs()))
def test_pdf_settings_list_only_the_settings_of_the_designs_topology(name: str) -> None:
    config = _bundled_configs()[name]
    groups = _setting_labels(config)
    labels = {label for entries in groups.values() for label in entries}
    values = [value for entries in groups.values() for value in entries.values()]
    rotor_type = config["rotor"]["ipm_topology"] if config["topology"] == "IPM" else None

    assert list(groups) == ["Stator", "Rotor", "Winding", "Materials", "Operating point", "Solve plan"] + (
        ["Analyses"] if config["solve_options"] else []
    )
    assert all(value.strip() and value not in {"[]", "{}"} for value in values), "no empty values"
    assert not any(label.startswith("HoleM50") for label in labels), "HoleM50 fields only for a HoleM50 rotor"
    assert not labels & {"Flux barrier count", "Barrier widths", "Magneto2d workers", "Stream noload field lines"}
    for pocket_type, pocket_labels in _POCKET_SETTINGS.items():
        if pocket_type == rotor_type:
            assert pocket_labels <= set(groups["Rotor"])
        else:
            assert not pocket_labels & set(groups["Rotor"]), f"{pocket_type} fields on a {rotor_type or 'SPM'} rotor"
    if config["topology"] == "SPM":
        assert "IPM rotor type" not in groups["Rotor"] and "Pocket clearance" not in groups["Rotor"]
    assert ("Tooth shoe height" in groups["Stator"]) == bool(config["stator"]["tooth_shoe_enabled"])
    assert ("Coil span" in groups["Winding"]) == (config["winding"]["coil_span"] is not None)
    assert groups["Operating point"]["Requested phase current"] == (
        f"{_plain(config['solve_params']['current_amplitude_A'])} A "
        f"{config['solve_params']['current_amplitude_convention']}"
    )

    page = _settings_page_text(config)
    assert "f" * 64 in page
    assert "holem50" not in page.lower()


def test_pdf_settings_follow_rotor_type_plan_and_tooth_shoe() -> None:
    raw = deepcopy(CONFIG)
    raw["topology"] = "IPM"
    raw["rotor"]["ipm_topology"] = "pyleecan_holem50"
    raw["stator"]["tooth_shoe_enabled"] = False
    raw["solve_params"].update(solve_quality="custom", rotor_step_deg=2.5, rotor_sweep_range_deg=120, magneto2d_workers=4)
    config = _resolved(raw)
    groups = _setting_labels(config)

    holem50 = {f"HoleM50 W{index}" for index in range(5)} | {f"HoleM50 H{index}" for index in range(5)}
    assert holem50 <= set(groups["Rotor"])
    assert groups["Rotor"]["HoleM50 W0"] == f"{_plain(config['rotor']['holem50_w0_mm'])} mm"
    assert groups["Rotor"]["IPM rotor type"] == "pyleecan_holem50"
    assert not set().union(*_POCKET_SETTINGS.values()) & set(groups["Rotor"])
    assert "Tooth shoe height" not in groups["Stator"] and groups["Stator"]["Tooth shoe enabled"] == "No"
    assert groups["Solve plan"]["Rotor step"] == "2.5 deg"
    assert groups["Solve plan"]["Rotor sweep range"] == "120 deg"
    assert "Magneto2d workers" not in groups["Solve plan"]
    assert "HoleM50 W0" in _settings_page_text(config)

    # Every preset sets its own step; Preview uses the stored sweep range, capped
    # at 60 deg (SolveParams.effective_native_loaded_sweep_range_deg).
    for plan in ("quick", "standard", "fine"):
        raw = deepcopy(CONFIG)
        raw["solve_params"].update(solve_quality=plan, rotor_sweep_range_deg=45)
        plan_settings = _setting_labels(_resolved(raw))["Solve plan"]
        assert "Rotor step" not in plan_settings, plan
        if plan == "quick":
            assert plan_settings["Rotor sweep range"] == "45 deg", "a Preview run solved this 45 deg window"
        else:
            assert "Rotor sweep range" not in plan_settings, plan
    assert "settings the solve plan does not use" in _settings_page_text(_resolved(CONFIG))


def test_pdf_settings_follow_the_excitation() -> None:
    sinusoidal = _setting_labels(_resolved(CONFIG))["Operating point"]
    assert "Current angle" in sinusoidal
    assert not {"Commutation advance", "Phase connection"} & set(sinusoidal)

    raw = deepcopy(CONFIG)
    raw["solve_params"].update(excitation_mode="ideal_six_step_120", current_amplitude_convention="plateau")
    six_step = _setting_labels(_resolved(raw))["Operating point"]
    assert {"Commutation advance", "Phase connection"} <= set(six_step)
    assert "Current angle" not in six_step
    assert six_step["Requested phase current"].endswith(" A plateau")


def test_pdf_settings_keep_fields_this_report_does_not_know_yet() -> None:
    config = _resolved(CONFIG)
    config["rotor"]["sleeve_thickness_mm"] = 0.5
    config["solve_params"]["mesh_smoothing_passes"] = 3
    config["solve_params"]["nested"] = {"left": "to the CSV"}
    groups = _setting_labels(config)

    assert groups["Rotor"]["Sleeve thickness"] == "0.5 mm"
    assert groups["Solve plan"]["Mesh smoothing passes"] == "3"
    assert "Nested" not in groups["Solve plan"]


@pytest.mark.parametrize("connection", ["wye", "delta"])
def test_pdf_first_page_holds_the_whole_provenance_table(connection: str) -> None:
    """Owner QA of #61: the provenance table split across pages 1 and 2."""

    config = _resolved(CONFIG | {"winding": CONFIG["winding"] | {"connection": connection}})
    manifest = {
        "run_id": "20261013t000000000000z-qa",
        "project_name": "A project name long enough to take a full line in the header table",
        "provenance": {
            "solver_name": "magneto2d-rust-0.3.3",
            "application_version": "0.3.0",
            "application_commit": "a" * 40,
            # An installed package records three more provenance rows.
            "build": {
                "installation": "package",
                "magneto2d_version": "0.3.3",
                "magneto2d_target": "aarch64-apple-darwin",
                "magneto2d_sha256": "b" * 64,
                "ui_bundle_sha256": "c" * 64,
            },
            "platform": {"machine": "arm64", "python": "3.12.13", "system": "Darwin"},
            "qualification": {
                "status": "experimental",
                "reason": "V-shape IPM rotors: two of the six benchmark fixtures fail their torque gates, so results are experimental.",
                "basis": "coilEM benchmark report v1.1",
            },
        },
        "bindings": {"result_sha256": "d" * 64, "resolved_request_sha256": "e" * 64},
    }
    result = _result()
    # A delta run's first page also gives its line current: the fixture asks for rms, the metadata holds the peak.
    result["solve_metadata"] |= {"current_amplitude_A": 10.0 * 2**0.5, "phase_connection": "delta" if connection == "delta" else None}
    # The longest setup name the app accepts (100 characters) is shortened to one line.
    result["solve_metadata"]["run_setup"] = {"id": "user-1", "name": "Wide " * 19 + "name.", "version": 12, "kind": "user", "includes_numerics": True}
    pdf = build_public_run_pdf(
        project={"topology": "SPM"}, request={"resolved_config": config}, result=result, material={}, manifest=manifest,
    )
    first_page = pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text() or ""
    for row in ("Solver and build provenance", "UI bundle SHA-256", "Platform", "Result SHA-256", "Resolved request SHA-256", "e" * 64):
        assert row in first_page, row
    assert "Torque method requested" in first_page
    assert "Run setup" in first_page and "… · version 12" in first_page
    assert ("Delta, line current 17.321 A rms" in first_page) == (connection == "delta")


def test_pdf_names_the_run_setup_as_the_results_page_does() -> None:
    def text(result: dict) -> str:
        pdf = build_public_run_pdf(project={"topology": "SPM"}, request={}, result=result, material={}, manifest={"run_id": "r"})
        return pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text() or ""

    labelled = _result()
    labelled["solve_metadata"]["run_setup"] = {"id": "user-2", "name": "QA Standard 20deg", "version": 1, "kind": "user"}
    assert "QA Standard 20deg · version 1" in text(labelled)
    assert "Run setup" not in text(_result()), "a run solved from the design's own settings has no setup row"


def test_pdf_plot_angle_axis_matches_the_apps_steps() -> None:
    assert _electrical_angle_ticks(0, 360) == [0, 45, 90, 135, 180, 225, 270, 315, 360]
    assert _electrical_angle_ticks(0, 60) == [0, 7.5, 15, 22.5, 30, 37.5, 45, 52.5, 60]
    assert _electrical_angle_ticks(0, 45) == [0, 7.5, 15, 22.5, 30, 37.5, 45]
    assert _electrical_angle_ticks(30, 30) == [30]
    # A full cycle sampled from 0 ends at 360; a partial window at its last angle.
    assert _angle_axis_end([index * 7.5 for index in range(48)]) == 360.0
    assert _angle_axis_end([index * 3.75 for index in range(13)]) == 45.0
    assert _angle_axis_end([0.0, 30.0, 60.0, 90.0]) == 90.0


@pytest.mark.parametrize("case_id,temperature", [
    ("prius-2004-tutorial-bemf-v1", 20), ("prius-2004-loaded-torque-v1", 60),
])
def test_reference_export_keeps_case_temperature_and_angle_convention(case_id, temperature):
    from backend.reference_models.prius import case_config

    groups = dict(_design_setting_groups(case_config(case_id)))
    reference = dict(groups["Published software reference"])
    assert reference["Case ID"] == case_id
    assert reference["Current angle convention"] == "Pyleecan d-axis Phi0"
    assert reference["Magnet temperature"] == f"{temperature} C"


def test_torque_constant_states_its_current_convention_in_pdf_and_csv() -> None:
    """#153: the summary stores Kt per peak ampere; Results shows it per rms ampere."""

    result = _result()
    result["summary"]["Ke_Vs_per_rad_mech"] = 0.2
    result["summary"]["lambda_pm_Wb"] = 0.05
    arguments = {"project": {}, "request": {}, "result": result, "material": {}, "manifest": {}}
    rows = list(csv.reader(io.StringIO(build_public_run_csv(**arguments).decode("utf-8"))))
    summary = {row[1]: row for row in rows if row[0] == "summary"}
    assert summary["Kt_Nm_per_A"][2:4] == ["N m/A peak", "0.425"]
    assert summary["Kt_Nm_per_A_rms"][2] == "N m/A rms"
    assert float(summary["Kt_Nm_per_A_rms"][3]) == pytest.approx(0.425 * 2**0.5)
    assert summary["Ke_Vs_per_rad_mech"][2] == "V s/rad (phase peak per mech rad/s)"
    assert summary["lambda_pm_Wb"][2] == "Wb peak"

    pdf = build_public_run_pdf(**arguments)
    text = " ".join(" ".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf)).pages).split())
    assert "Torque constant" in text
    assert "0.601 N m/A rms" in text
    assert _plain(0.425 * 2**0.5) not in text
    assert "0.425 N m/A peak" in text


def _report_of(connection: str) -> tuple[dict[str, list[str]], dict[str, list[str]], str]:
    """The CSV's summary and terminal rows and the PDF's first page, for one run solved at 30 A rms per winding."""

    result = _result()
    result["summary"] |= {"Ke_Vs_per_rad_mech": 0.2, "winding_resistance": {"phase_resistance_ohm": 0.03, "phase_resistance_20C_ohm": 0.024}}
    # A sinusoidal run records only a delta; the six-step convention field in solve_params stays "wye".
    result["solve_metadata"] |= {"current_amplitude_A": 30.0 * 2**0.5, "phase_connection": "delta" if connection == "delta" else None}
    raw = deepcopy(CONFIG)
    raw["winding"]["connection"] = connection
    raw["solve_params"] |= {"current_amplitude_A": 30.0, "current_amplitude_convention": "rms"}
    config = _resolved(raw)
    assert config["solve_params"]["phase_connection"] == "wye"
    arguments = {"project": {}, "request": {"resolved_config": config}, "result": result, "material": {}, "manifest": {}}
    rows = list(csv.reader(io.StringIO(build_public_run_csv(**arguments).decode("utf-8"))))
    first_page = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(**arguments))).pages[0].extract_text() or ""
    return ({row[1]: row for row in rows if row[0] == "summary"}, {row[1]: row for row in rows if row[0] == "terminal"},
            " ".join(first_page.split()))


def test_a_delta_run_is_reported_at_its_leads() -> None:
    """QA of 0.5.11: a delta run's PDF said "Phase connection Wye" and gave Kt per winding ampere, not as Results does."""

    summary, terminal, page = _report_of("delta")
    kt_rms_winding = 0.425 * 2**0.5
    assert "Phase connection Delta, line current 51.962 A rms" in page and "Phase connection Wye" not in page
    assert "Winding current 30 A rms" in page and "Phase current" not in page
    assert "Torque constant, per line ampere 0.347 N m/A rms 0.425 N m/A peak winding" in page
    assert "Back EMF fundamental, line to line 18.75 V" in page

    assert summary["Kt_Nm_per_A"][2:4] == ["N m/A peak winding", "0.425"]
    assert summary["Kt_Nm_per_A_rms"][2] == "N m/A rms winding"
    assert float(summary["Kt_Nm_per_A_rms"][3]) == pytest.approx(kt_rms_winding)
    assert terminal["connection"][3] == "delta"
    assert terminal["Kt_Nm_per_A_rms_line"][2] == "N m/A rms line"
    assert float(terminal["Kt_Nm_per_A_rms_line"][3]) == pytest.approx(kt_rms_winding / 3**0.5)
    assert terminal["Km_Nm_per_sqrt_W"][2] == "N m/sqrt(W)"
    assert float(terminal["Km_Nm_per_sqrt_W"][3]) == pytest.approx(0.425 / (1.5 * 0.03) ** 0.5)
    assert float(terminal["line_current_rms_A"][3]) == pytest.approx(30.0 * 3**0.5)
    assert float(terminal["back_emf_line_to_line_rms_V"][3]) == pytest.approx(18.75)
    assert float(terminal["line_to_line_resistance_ohm"][3]) == pytest.approx(0.02)
    assert float(terminal["line_to_line_resistance_20C_ohm"][3]) == pytest.approx(0.016)


def test_a_wye_run_keeps_its_first_page_and_gains_the_terminal_rows() -> None:
    summary, terminal, page = _report_of("wye")
    assert "Phase connection Wye" in page and "Phase current 30 A rms" in page
    assert "line current" not in page and "Winding current" not in page
    assert "Torque constant 0.601 N m/A rms 0.425 N m/A peak" in page and "peak winding" not in page
    assert "Back EMF fundamental 18.75 V" in page

    assert summary["Kt_Nm_per_A"][2] == "N m/A peak" and summary["Kt_Nm_per_A_rms"][2] == "N m/A rms"
    assert terminal["connection"][3] == "wye"
    assert float(terminal["Kt_Nm_per_A_rms_line"][3]) == pytest.approx(float(summary["Kt_Nm_per_A_rms"][3]))
    assert float(terminal["line_current_rms_A"][3]) == pytest.approx(30.0)
    assert float(terminal["back_emf_line_to_line_rms_V"][3]) == pytest.approx(18.75 * 3**0.5)
    assert float(terminal["Ke_V_per_krpm"][3]) == pytest.approx(0.2 * 1000 * 2 * 3.141592653589793 / 60 * 3**0.5 / 2**0.5)
    assert float(terminal["Kv_rpm_per_V"][3]) == pytest.approx(1000 / 2**0.5 / float(terminal["Ke_V_per_krpm"][3]))
    assert float(terminal["Km_Nm_per_sqrt_W"][3]) == pytest.approx(0.425 / (1.5 * 0.03) ** 0.5)
    assert float(terminal["line_to_line_resistance_ohm"][3]) == pytest.approx(0.06)


def test_pdf_winding_section_includes_motor_constant_km() -> None:
    result = _result()
    result["summary"]["winding_resistance"] = {
        "strands_in_hand": 1,
        "strand_diameter_mm": 0.8,
        "wire_source": "specified",
        "conductor": "copper",
        "series_turns_per_phase": 120,
        "parallel_paths": 1,
        "mean_turn_length_mm": 110.0,
        "end_turn_length_mm": 25.0,
        "copper_fill": 0.45,
        "slot_area_mm2": 80.0,
        "copper_fill_limit": 0.65,
        "winding_temperature_C": 80.0,
        "phase_resistance_20C_ohm": 0.024,
        "phase_resistance_ohm": 0.03,
        "notes": [],
    }
    pdf = build_public_run_pdf(project=CONFIG, request={"resolved_config": CONFIG}, result=result, material={}, manifest={})
    text = " ".join(" ".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf)).pages).split())
    assert "Motor constant (Km) 2.003 N m/sqrt(W)" in text


@pytest.mark.parametrize(("current", "expected_label"), [(0.0, "Cogging torque p-p"), (10.0, "Torque p-p")])
def test_pdf_does_not_normalize_cogging_by_near_zero_mean(current, expected_label):
    result = _result()
    result["summary"].update(avg_torque_Nm=0.005, torque_ripple_pct=329698.82)
    result["solve_metadata"]["current_amplitude_A"] = current
    result["torque_waveform"]["torque_Nm"] = [0.1, 8.3, -8.4, 2.0]
    original = deepcopy(result)
    pdf = build_public_run_pdf(project=CONFIG, request={"resolved_config": CONFIG}, result=result, material={}, manifest={})
    text = "\n".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(pdf)).pages)
    assert expected_label in text
    assert "16.7 N m" in text
    assert "329698" not in text and "329,698" not in text
    assert result == original, "Presentation must not rewrite stored numerical evidence"


def test_pdf_loss_shares_add_up_like_the_losses_card() -> None:
    """#333: shares are rounded by largest remainder, so each group's parts add up to the group."""

    from backend.public_report import _loss_share_texts

    # The owner's 24-pole SPM: 13 % + 84 % under a 97 % stator iron row, 2 % + 1 % copper.
    parts = [("copper", 2.04), ("copper", 0.578), ("stator", 11.7), ("stator", 79.1), ("rotor", 0.0005), ("rotor", 0.0127)]
    texts = _loss_share_texts(parts)
    assert texts[:4] == ["2%", "1%", "13%", "84%"] or sum(int(t[:-1]) for t in texts[2:4]) == 97
    assert texts[4:] == ["<1%", "<1%"]
    numbers = [int(text[:-1]) for text in texts if text != "<1%"]
    assert sum(numbers) == 100


def test_the_run_report_shows_the_magnets_reverse_field_or_why_there_is_none():
    from backend.demag_screening import STATUS_REASON, unavailable
    from backend.models.magnet_reverse_field import MagnetReverseFieldRecord

    def report(record) -> tuple[str, str]:
        result = _result()
        if record is not None:
            result["summary"]["magnet_reverse_field"] = record.model_dump(mode="json")
        arguments = dict(project=CONFIG, request={"resolved_config": CONFIG}, material={}, manifest={}, result=result)
        pages = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(**arguments))).pages
        return " ".join("\n".join(page.extract_text() for page in pages).split()), build_public_run_csv(**arguments).decode()

    levels = {200.0: 99.96, 400.0: 8.16, 600.0: 0.02, 800.0: 0.0}
    record = MagnetReverseFieldRecord(
        status="experimental", status_reason=STATUS_REASON, positions=48,
        volume_share_above=[{"threshold_kA_per_m": level, "share_pct": share} for level, share in levels.items()],
        reverse_field_p99_kA_per_m=462.2, reverse_field_max_kA_per_m=481.4, magnet_grade="N38SH", magnet_temperature_C=80.0,
        remanence_T=1.169, intrinsic_coercivity_kA_per_m=1080.97, notes=["The run covers part of an electrical cycle."])
    text, csv_text = report(record)
    assert "Magnet reverse field" in text and "Magnet volume above 400 kA/m 8.2%" in text
    assert "above 600 kA/m <0.1%" in text and "above 800 kA/m 0%" in text, "a small stressed corner must not read as none"
    assert "above 200 kA/m >99.9%" in text, "nor a small relieved one as all"
    assert "462 kA/m" in text and "N38SH minimum HcJ at 80 C 1081 kA/m" in text and "no safe or unsafe verdict" in text
    assert "over 48 rotor positions" in text and "part of an electrical cycle" in text
    assert "magnet_reverse_field,reverse_field_p99_kA_per_m,kA/m,462.2," in csv_text and "status,magnet_reverse_field,,experimental," in csv_text
    assert "summary,magnet_reverse_field," not in csv_text, "one value per row, not one record in a cell"

    no_data = {"intrinsic_coercivity_kA_per_m": None, "intrinsic_coercivity_reason": "No cited coercivity data for N38SH"}
    text, _ = report(record.model_copy(update=no_data))
    assert "No cited coercivity data for N38SH" in text
    text, _ = report(unavailable("The magnets are switched off."))
    assert "Unavailable: The magnets are switched off." in text and "Magnet volume above" not in text
    text, csv_text = report(None)
    assert "Magnet reverse field" not in text and "magnet_reverse_field" not in csv_text, "a run saved before it existed"


def test_the_run_report_names_the_winding_ac_loss_or_why_there_is_none():
    from backend.loss_breakdown import AC_LEFT_OUT_REASON
    from tests.test_winding_ac_loss import FIELD, NO_WIRE_REASON, design, operating_point_losses, record, spectrum, stator

    def report(motor, field=FIELD) -> tuple[str, str]:
        result = _result()
        ac = record(motor, field)
        winding, losses = operating_point_losses(motor, 2.0, stator(), winding_ac=ac)
        result["summary"].update(loss_breakdown=losses.model_dump(mode="json"), winding_ac_loss=ac.model_dump(mode="json"),
                                 winding_resistance=winding.model_dump(mode="json"))
        arguments = dict(project=CONFIG, request={"resolved_config": CONFIG}, material={}, manifest={}, result=result)
        pages = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(**arguments))).pages
        text = " ".join("\n".join(page.extract_text() for page in pages).split())
        return text, build_public_run_csv(**arguments).decode()

    text, csv_text = report(design())
    assert "Winding, AC loss: " in text and "Winding AC loss: Skin and proximity loss of round wire" in text
    assert "circulates between parallel strands" in text and "AC copper loss (skin and proximity effects)" not in text
    assert "losses,winding_ac_loss_status,,experimental," in csv_text and "winding_ac_loss,winding_proximity_loss_W,W," in csv_text
    assert "summary,winding_ac_loss," not in csv_text, "one value per row, not one record in a cell"
    text, _ = report(design(wire=False))
    assert f"Winding AC loss: {NO_WIRE_REASON}" in text and "AC copper loss (skin and proximity effects)" in text
    assert "Winding, AC loss: " not in text, "no bar segment without a value"
    assert "Total loss" in text and "Known loss subtotal" not in text and AC_LEFT_OUT_REASON not in text, "without a wire nobody asked for it"
    # A wire is set, and it is too thick for the method: the sum is a subtotal and the efficiency says that it reads too high.
    text, csv_text = report(design(winding_temperature_C=20.0, rated_speed_rpm=25000), spectrum(n11=1e-6))
    assert "Known loss subtotal" in text and "Total loss" not in text and AC_LEFT_OUT_REASON in text and AC_LEFT_OUT_REASON in csv_text


def test_the_run_report_names_the_magnet_loss_or_why_there_is_none():
    from tests.test_magnet_loss import PLAN, MagnetHistory, config, flat_motor, history, operating_point_losses, rotor, stator

    def report(turn) -> tuple[str, str]:
        result = _result()
        iron = rotor() if turn is None else rotor().model_copy(update={"magnets": turn.record(flat_motor(), PLAN)})
        _, losses = operating_point_losses(config(), 2.0, stator(), rotor_iron_loss=iron)
        result["summary"].update(loss_breakdown=losses.model_dump(mode="json"), rotor_iron_loss=iron.model_dump(mode="json"))
        arguments = dict(project=CONFIG, request={"resolved_config": CONFIG}, material={}, manifest={}, result=result)
        pages = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(**arguments))).pages
        return " ".join("\n".join(page.extract_text() for page in pages).split()), build_public_run_csv(**arguments).decode()

    left_out = "magnet/component eddy-current loss"
    text, csv_text = report(history())
    assert "Magnet loss" in text and "less the iron, magnet and mechanical loss torque" in text and left_out not in text
    assert "losses,magnet_loss_W,W," in csv_text and "losses,magnet_loss_status,,experimental," in csv_text
    assert "Total loss" in text and "Known loss subtotal" not in text
    text, csv_text = report(MagnetHistory(97))
    assert "Magnet loss Unavailable" in text and "Magnet loss: The field in the magnets could not be read." in text and left_out in text
    assert "losses,magnet_loss_status,,unavailable," in csv_text
    assert "Known loss subtotal" in text and "Total loss" not in text, "the magnets belong to this run and have no number"
    text, _ = report(None)
    assert "Total loss" in text and "Known loss subtotal" not in text
    assert "Magnet loss" not in text and left_out in text, "a rotor iron loss from before the magnet loss reads as it did"


def test_the_run_report_is_named_after_its_design_and_carries_its_thermal_estimate():
    """The Results PDF holds the thermal estimate and its part heat map when the run has one."""
    from backend.public_report import _thermal_heatmap_figure

    result = _result_with_motor_field()
    nodes = {name: {"temperature_C": value, "heat_W": 1.0, "status": "experimental", "status_reason": "Estimate.", "margin_K": None}
             for name, value in {"winding": 120.0, "end_winding": 125.0, "teeth": 110.0, "yoke": 100.0, "magnets": 70.0, "rotor": 68.0}.items()}
    thermal = {"kind": "steady_state_thermal", "status": "experimental", "status_reason": "Uncalibrated estimate.",
               "inputs": {"ambient_C": 25.0}, "nodes": nodes, "hottest_node": "end_winding", "notes": []}
    figure = _thermal_heatmap_figure(result["field_line_plot"], CONFIG, thermal)
    assert figure is not None and figure.field_range == (25.0, 125.0) and figure.legend_title == "Part temperature (C)"
    # No temperatures, no picture; a run without an estimate has no thermal section at all.
    assert _thermal_heatmap_figure(result["field_line_plot"], CONFIG, {"nodes": {}}) is None

    arguments = dict(project=CONFIG, request={"resolved_config": CONFIG}, material={}, manifest={"project_name": "Bench motor", "run_id": "r1"})
    plain = "\n".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(build_public_run_pdf(result=result, **arguments))).pages)
    assert "Bench motor Solve Report" in plain and "Electromagnetic solve report" not in plain
    assert "Steady-state thermal estimate" not in plain and "temperature prediction is not included" in plain

    result["summary"] = {**result["summary"], "thermal": thermal}
    reader = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(result=result, **arguments)))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Steady-state thermal estimate" in text and "Part temperature (C)" in text
    assert "temperature prediction is not included" not in text
    page = next(page for page in reader.pages if "Part temperature (C)" in page.extract_text())
    assert len(page.images) >= 1


def test_a_saved_run_of_a_removed_reference_motor_still_gives_its_report():
    """coilEM no longer includes that motor, so the report leaves out what only its drawing knew."""
    from backend.reference_models import reference_model

    config = {**CONFIG, "geometry_reference": "lrk_12s14p"}
    with pytest.raises(ValueError, match="do not include it"):
        reference_model(config)
    result = _result_with_motor_field()
    node = {"temperature_C": 120.0, "heat_W": 1.0, "status": "experimental", "status_reason": "Estimate.", "margin_K": None}
    result["summary"] = {**result["summary"], "thermal": {
        "kind": "steady_state_thermal", "status": "experimental", "status_reason": "Uncalibrated estimate.",
        "inputs": {"ambient_C": 25.0}, "nodes": {"winding": node}, "hottest_node": "winding", "notes": []}}
    pdf = build_public_run_pdf(project=config, request={"resolved_config": config}, result=result, material={},
                               manifest={"project_name": "Old motor", "run_id": "r1"})
    text = "\n".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(pdf)).pages)
    assert "Steady-state thermal estimate" in text and "Current angle" in text
    assert "Published software reference" not in text


def _report_with_qualification(reason: str) -> tuple[str, str]:
    result = _result()
    result["summary"]["sizing"] = {
        "airgap_shear_stress_kPa": 3.12, "airgap_radius_mm": 38.45, "active_mass_kg": 0.105,
        "stator_steel_mass_kg": 0.05, "rotor_steel_mass_kg": 0.02, "magnet_mass_kg": 0.02, "winding_mass_kg": 0.015,
        "torque_per_active_mass_Nm_per_kg": 1.87, "steel_density_assumed": False,
    }
    arguments = {
        "project": CONFIG, "request": {"resolved_config": CONFIG}, "result": result, "material": {},
        "manifest": {"provenance": {"qualification": {"status": "experimental", "reason": reason, "caveats": [], "basis": "basis"}}},
    }
    pages = pypdf.PdfReader(io.BytesIO(build_public_run_pdf(**arguments))).pages
    return "\n".join(page.extract_text() or "" for page in pages), build_public_run_csv(**arguments).decode()


@pytest.mark.parametrize("reason", [
    BUILD_NOT_PUBLICLY_QUALIFIED_REASON,
    "This build's physics do not match the measured benchmark basis. Re-run the qualification.",
])
def test_reports_link_to_the_benchmarks_instead_of_labelling_the_build(reason):
    pdf, csv_text = _report_with_qualification(reason)
    assert BENCHMARKS_URL in "".join(pdf.split())  # The link may wrap in its table cell.
    assert BENCHMARKS_URL in csv_text and "qualification.status" not in csv_text
    for text in (pdf, csv_text):
        assert "Experimental combination" not in text
        assert reason not in text


def test_reports_keep_a_designs_own_experimental_reason():
    pdf, csv_text = _report_with_qualification("Fast mesh build.")
    assert "Experimental combination: Fast mesh build." in pdf
    assert "Experimental combination: Fast mesh build." in csv_text


def test_reports_carry_the_sizing_numbers():
    pdf, csv_text = _report_with_qualification("Fast mesh build.")
    assert "Size and mass" in pdf and "3.12 kPa" in pdf and "1.87 N m/kg" in pdf
    assert "airgap_shear_stress_kPa" in csv_text and "active_mass_kg" in csv_text
