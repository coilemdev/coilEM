"""Saved runs keep field frames compact and drop older runs' field playback (#212)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import shutil
import struct
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from backend import field_frame_codec, public_field_playback
from backend.field_artifacts import (
    AIRGAP_RECORD_ARTIFACT_SCHEMA,
    FIELD_LINE_FRAME_ARTIFACT_SCHEMA,
    encode_solve_cache_artifact_id,
    read_field_line_frame_artifact,
    resolve_solve_cache_artifact_id,
    solve_cache_root,
    write_field_line_frame_artifact,
)
from backend.field_frame_drawing import SCHEMA_VERSION as FIELD_DRAWING_SCHEMA
from backend.field_frame_drawing import encode_field_drawing
from backend.run_field_playback import run_playback_dir
from backend.solve_workspace import (
    FIELD_PLAYBACK_REMOVED_REASON,
    SolveWorkspace,
    resolve_run_artifact_id,
)

VALID_CONFIG = json.loads(Path("tests/fixtures/spm_4p12s_simple.json").read_text(encoding="utf-8"))


def _plot(scale: float, count: int = 40) -> dict[str, object]:
    return {
        "nodes_mm": [[0.1 * index, 0.2 * index + 1.0 / 3.0] for index in range(count + 2)],
        "triangles": [[index, index + 1, index + 2] for index in range(count)],
        "regions": ["stator_steel" if index % 3 else "airgap" for index in range(count)],
        "element_b_mag_t": [scale * (0.5 + index / 7.0) for index in range(count)],
        "element_bx_t": [scale * (0.3 - index / 11.0) for index in range(count)],
        "element_by_t": [scale * (0.4 + index / 13.0) for index in range(count)],
        "contour_levels": [{"level": 0.0012345678901234567, "segments_mm": [[0.1 * index, 0.0, 1.0, 1.0] for index in range(count)]}],
        "az_min": -0.0123456789012345,
        "az_max": 0.0123456789012345,
    }


def _frame() -> dict[str, object]:
    return {**_plot(1.0), "noload_plot": _plot(0.75)}


def _close(stored: object, original: object) -> None:
    """Assert a decoded value equals the original, floats to float32 precision."""

    if isinstance(original, dict):
        assert isinstance(stored, dict) and set(stored) == set(original)
        for key, value in original.items():
            _close(stored[key], value)
    elif isinstance(original, list):
        assert isinstance(stored, list) and len(stored) == len(original)
        for stored_value, value in zip(stored, original):
            _close(stored_value, value)
    elif isinstance(original, float):
        assert stored == pytest.approx(original, rel=1e-7, abs=1e-30)
    else:
        assert stored == original and type(stored) is type(original)


def test_compact_frames_round_trip_arrays_as_float32_and_everything_else_exactly() -> None:
    payload = {
        "schema_version": FIELD_LINE_FRAME_ARTIFACT_SCHEMA,
        "electrical_angle_deg": 1.0 / 3.0,
        "short": [1.0 / 3.0, 2.0 / 3.0],
        "flags": [True, False] * 10,
        "empty": [],
        "huge_ints": [2**70 + index for index in range(20)],
        "$dollar": {"$array": "a literal key, not a marker"},
        "field_line_frame": _frame(),
    }

    raw = field_frame_codec.encode_compact_field_frame(payload)
    decoded = field_frame_codec.decode_compact_field_frame(raw)

    _close(decoded, payload)
    # Scalars, short lists, booleans, integers and strings are exact.
    assert decoded["electrical_angle_deg"] == payload["electrical_angle_deg"]
    assert decoded["short"] == payload["short"]
    assert decoded["flags"] == payload["flags"]
    assert decoded["huge_ints"] == payload["huge_ints"]
    assert decoded["$dollar"] == payload["$dollar"]
    frame = decoded["field_line_frame"]
    assert frame["triangles"] == payload["field_line_frame"]["triangles"]
    assert frame["regions"] == payload["field_line_frame"]["regions"]
    assert frame["contour_levels"][0]["level"] == payload["field_line_frame"]["contour_levels"][0]["level"]
    # Long real-valued arrays are float32.
    stored = np.asarray(frame["element_bx_t"])
    assert np.array_equal(stored, np.asarray(payload["field_line_frame"]["element_bx_t"], dtype=np.float32))
    with pytest.raises(ValueError, match="not a compact field frame"):
        field_frame_codec.decode_compact_field_frame(b"{}")


def test_frame_writer_stores_one_compact_file(data_root: Path) -> None:
    ref = write_field_line_frame_artifact(_frame(), solve_cache_root() / "magneto2d-test", pos_idx=3, elec_angle_deg=45.0)

    assert ref is not None
    path = resolve_solve_cache_artifact_id(ref["artifact_id"])
    assert path.name == "pos003_45p000deg_field_frame.f32.xz"
    assert field_frame_codec.is_compact_field_frame(path)
    # One copy: no gzipped JSON beside it, and no staging file left behind.
    assert [entry.name for entry in path.parent.iterdir()] == [path.name]
    # The ref says how the frame is stored and how the artifact route serves it.
    assert (ref["format"], ref["media_type"]) == ("f32.xz", "application/json+gzip")
    assert ref["byte_count"] == path.stat().st_size
    stored = read_field_line_frame_artifact(path)
    assert (stored["position_index"], stored["electrical_angle_deg"]) == (3, 45.0)
    _close(stored["field_line_frame"], _frame())
    # The PM-only plot's shared mesh is restored on reading.
    assert stored["field_line_frame"]["noload_plot"]["triangles"] == _frame()["triangles"]


def test_frame_the_compact_form_cannot_hold_is_kept_as_gzipped_json(
    data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_payload):
        raise OverflowError("not encodable")

    monkeypatch.setattr(field_frame_codec, "encode_compact_field_frame", refuse)
    ref = write_field_line_frame_artifact(_frame(), solve_cache_root() / "magneto2d-test", pos_idx=3, elec_angle_deg=45.0)

    assert ref is not None and ref["format"] == "json.gz"
    path = resolve_solve_cache_artifact_id(ref["artifact_id"])
    assert path.name == "pos003_45p000deg_field_frame.json.gz"
    assert [entry.name for entry in path.parent.iterdir()] == [path.name]
    assert read_field_line_frame_artifact(path)["field_line_frame"] == _frame()


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "data"
    monkeypatch.setenv("COILEM_USER_DATA_ROOT", str(root))
    return root


def _cached_run_result(tag: str, sources: dict[str, Path]) -> dict:
    """A result whose frame, playback image and air-gap record live in the solve cache."""

    cache = solve_cache_root() / f"magneto2d-{tag}"
    ref = write_field_line_frame_artifact(_frame(), cache, pos_idx=0, elec_angle_deg=0.0)
    assert ref is not None
    image = cache / "field_playback" / "resultant" / "frame_0000_resultant_flux.webp"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"RIFF" + tag.encode() * 64)
    airgap = cache / "airgap_records" / "pos000_0p000deg_airgap_records.json.gz"
    airgap.parent.mkdir(parents=True)
    with gzip.open(airgap, "wt", encoding="utf-8") as handle:
        json.dump({"schema_version": AIRGAP_RECORD_ARTIFACT_SCHEMA, "airgap_b_records": {}}, handle)
    sources.update({f"frame-{tag}": resolve_solve_cache_artifact_id(ref["artifact_id"]), f"image-{tag}": image, f"airgap-{tag}": airgap})
    return {
        "summary": {"avg_torque_Nm": 1.0},
        "solve_metadata": {"solver_name": "magneto2d-rust-test"},
        "field_line_frames": [{"angle_deg": 0.0, "field_frame_artifact": dict(ref), "full_field_frame_artifact": dict(ref)}],
        "field_playback": {
            "frames": [{"compositions": {"resultant": {"flux": {"artifact_id": encode_solve_cache_artifact_id(image), "media_type": "image/webp"}}}}]
        },
        "airgap_records": [{"artifact_id": encode_solve_cache_artifact_id(airgap), "schema_version": AIRGAP_RECORD_ARTIFACT_SCHEMA}],
    }


def _save(workspace: SolveWorkspace, result: dict):
    writer = workspace.begin_run(project_name="Retention Motor", config=VALID_CONFIG, submitted_request={"config": deepcopy(VALID_CONFIG)})
    return writer.complete(result)


def _records(run: Path) -> dict[str, dict]:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    return {record["kind"]: record for record in manifest["artifacts"]}


def test_saved_run_keeps_the_compact_frame_and_links_cache_files(data_root: Path) -> None:
    sources: dict[str, Path] = {}
    location = _save(SolveWorkspace(data_root), _cached_run_result("a", sources))

    loaded = SolveWorkspace(data_root).load_run(location.project_slug, location.run_id)
    assert loaded["integrity"]["valid"] is True
    assert loaded["field_playback"] == {"available": True, "removed_at": None, "message": None}
    ref = loaded["result"]["field_line_frames"][0]["field_frame_artifact"]
    assert ref == loaded["result"]["field_line_frames"][0]["full_field_frame_artifact"]
    assert ref["relative_path"].endswith(".f32.xz")
    # The ref still describes the frame as served; the file says how it is stored.
    assert ref["media_type"] == "application/json+gzip"
    stored = resolve_run_artifact_id(ref["artifact_id"])
    assert field_frame_codec.is_compact_field_frame(stored)
    assert ref["byte_count"] == stored.stat().st_size
    # The run shares the cache's bytes instead of copying them.
    assert os.stat(stored).st_ino == os.stat(sources["frame-a"]).st_ino
    _close(read_field_line_frame_artifact(stored), read_field_line_frame_artifact(sources["frame-a"]))
    # Playback images stay out of the run: they wait in its playback cache folder.
    assert set(_records(location.path)) == {"field_frame", "other"}
    image_ref = loaded["result"]["field_playback"]["frames"][0]["compositions"]["resultant"]["flux"]
    assert image_ref["relative_path"] == "playback/resultant/frame_0000_resultant_flux.webp"
    cached = run_playback_dir(location.project_slug, location.run_id) / "resultant" / "frame_0000_resultant_flux.webp"
    assert os.stat(cached).st_ino == os.stat(sources["image-a"]).st_ino


def test_older_runs_give_up_field_playback_but_keep_results_and_other_artifacts(
    data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COILEM_FIELD_PLAYBACK_KEEP_RUNS", "2")
    workspace = SolveWorkspace(data_root)
    sources: dict[str, Path] = {}
    locations = [_save(workspace, _cached_run_result(tag, sources)) for tag in ("a", "b", "c")]
    oldest, *newest = locations

    records = _records(oldest.path)
    assert records["field_frame"]["removed_at"]
    assert not (oldest.path / records["field_frame"]["relative_path"]).exists()
    # Without frames its images cannot be drawn again, so their cache folder goes too.
    assert not run_playback_dir(oldest.project_slug, oldest.run_id).exists()
    assert all(run_playback_dir(location.project_slug, location.run_id).is_dir() for location in newest)
    # The air-gap record is not playback and stays, as do the results and report.
    assert "removed_at" not in records["other"]
    assert (oldest.path / records["other"]["relative_path"]).is_file()
    assert (oldest.path / "result.json").is_file() and (oldest.path / "report" / "report.pdf").is_file()
    loaded = workspace.load_run(oldest.project_slug, oldest.run_id)
    assert loaded["integrity"]["valid"] is True
    assert loaded["field_playback"]["available"] is False
    assert loaded["field_playback"]["message"] == FIELD_PLAYBACK_REMOVED_REASON
    assert loaded["field_playback"]["removed_at"] == records["field_frame"]["removed_at"]
    assert workspace.load_run_comparison(oldest.project_slug, oldest.run_id)["result"]["summary"]["avg_torque_Nm"] == 1.0
    # The previous-runs dialog marks the run and states the rule.
    listed = {record["run_id"]: record for record in workspace.list_runs()}
    assert listed[oldest.run_id]["field_playback_removed_at"] == records["field_frame"]["removed_at"]
    assert all("field_playback_removed_at" not in listed[location.run_id] for location in newest)
    assert workspace.storage_policy()["field_playback_keep_latest_per_project"] == 2
    for location in newest:
        kept = _records(location.path)
        assert all("removed_at" not in record for record in kept.values())
        assert workspace.load_run(location.project_slug, location.run_id)["field_playback"]["available"] is True

    # A later pass leaves an already pruned run's manifest alone.
    manifest_path = oldest.path / "manifest.json"
    before = manifest_path.read_bytes()
    assert workspace.prune_field_playback(oldest.project_slug) == 0
    assert manifest_path.read_bytes() == before


def test_runs_saved_before_artifact_kinds_are_classified_from_their_files(data_root: Path) -> None:
    workspace = SolveWorkspace(data_root)
    sources: dict[str, Path] = {}
    result = _cached_run_result("a", sources)
    # Older apps kept the frame as gzipped JSON.
    compact = sources["frame-a"]
    legacy = compact.with_name(compact.name.removesuffix(field_frame_codec.SUFFIX) + ".json.gz")
    with gzip.open(legacy, "wt", encoding="utf-8") as handle:
        json.dump(read_field_line_frame_artifact(compact), handle)
    compact.unlink()
    for key in ("field_frame_artifact", "full_field_frame_artifact"):
        result["field_line_frames"][0][key]["artifact_id"] = encode_solve_cache_artifact_id(legacy)
    old = _save(workspace, result)
    manifest_path = old.path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for record in manifest["artifacts"]:
        record.pop("kind")
    # Older apps also kept playback images in the run.
    legacy_image = old.path / "artifacts" / "0099-0123456789ab.webp"
    legacy_image.write_bytes(b"RIFF legacy layer")
    manifest["artifacts"].append(
        {"relative_path": "artifacts/0099-0123456789ab.webp", "sha256": hashlib.sha256(b"RIFF legacy layer").hexdigest(), "size_bytes": 17}
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    _save(workspace, _cached_run_result("b", sources))

    assert workspace.prune_field_playback(old.project_slug, keep_latest=1) > 0

    records = json.loads(manifest_path.read_text(encoding="utf-8"))["artifacts"]
    by_suffix = {Path(record["relative_path"]).suffixes[-1]: record for record in records}
    assert by_suffix[".webp"]["kind"] == "field_playback_image" and by_suffix[".webp"]["removed_at"]
    removed = sorted(record["kind"] for record in records if record.get("removed_at"))
    assert removed == ["field_frame", "field_playback_image"]
    # The gzipped air-gap record is told apart from the gzipped frame by its schema.
    kept = [record for record in records if not record.get("removed_at")]
    assert len(kept) == 1 and (old.path / kept[0]["relative_path"]).is_file()
    assert workspace.load_run(old.project_slug, old.run_id)["integrity"]["valid"] is True


def test_a_full_workspace_frees_older_playback_before_refusing_a_solve(data_root: Path) -> None:
    sources: dict[str, Path] = {}
    roomy = SolveWorkspace(data_root)
    first = _save(roomy, _cached_run_result("a", sources))
    second = _save(roomy, _cached_run_result("b", sources))
    playback = sum(
        (first.path / record["relative_path"]).stat().st_size
        for record in json.loads((first.path / "manifest.json").read_text(encoding="utf-8"))["artifacts"]
        if record["kind"] != "other"
    )

    full = SolveWorkspace(data_root, max_bytes=roomy.usage_bytes() - playback // 2)
    writer = full.begin_run(project_name="Retention Motor", config=VALID_CONFIG, submitted_request={"config": VALID_CONFIG})
    writer.fail(error_code="TEST", message="not needed")

    assert full.load_run(first.project_slug, first.run_id)["field_playback"]["available"] is False
    # The project's newest run keeps its playback.
    assert full.load_run(second.project_slug, second.run_id)["field_playback"]["available"] is True


def test_the_field_frame_route_serves_a_saved_runs_compact_frame(data_root: Path) -> None:
    from fastapi.testclient import TestClient

    from backend.public_main import app

    sources: dict[str, Path] = {}
    location = _save(SolveWorkspace(data_root), _cached_run_result("a", sources))
    ref = SolveWorkspace(data_root).load_run(location.project_slug, location.run_id)["result"]["field_line_frames"][0]["field_frame_artifact"]

    response = TestClient(app, base_url="http://127.0.0.1").get(f"/solve/field-frame/{ref['artifact_id']}")

    assert response.status_code == 200, response.text
    frame = response.json()["field_line_frame"]
    assert frame["triangles"] == _frame()["triangles"]
    assert frame["noload_plot"]["regions"] == _frame()["regions"]
    _close(frame["element_bx_t"], _frame()["element_bx_t"])


def test_the_field_drawing_route_serves_the_frames_arrays(data_root: Path) -> None:
    from fastapi.testclient import TestClient

    from backend.public_main import app

    location = _save(SolveWorkspace(data_root), _cached_run_result("a", {}))
    ref = SolveWorkspace(data_root).load_run(location.project_slug, location.run_id)["result"]["field_line_frames"][0]["field_frame_artifact"]
    client = TestClient(app, base_url="http://127.0.0.1")
    url = f"/solve/field-frame/{ref['artifact_id']}"

    for composition in ("frame", "pm"):
        plot = client.get(url).json()["field_line_frame"]
        plot = plot["noload_plot"] if composition == "pm" else plot
        response = client.get(f"{url}/drawing", params={"composition": composition})
        assert response.status_code == 200, response.text
        header, arrays = _read_drawing(response.content)
        assert (header["nodes"], header["triangles"]) == (len(plot["nodes_mm"]), len(plot["triangles"]))
        assert arrays["triangles"].tolist() == plot["triangles"]
        _close(arrays["nodes"].tolist(), plot["nodes_mm"])
        _close(arrays["b"].tolist(), plot["element_b_mag_t"])

    assert client.get(f"{url}/drawing", params={"composition": "other"}).status_code == 422
    assert client.get("/solve/field-frame/not-an-id/drawing").status_code in {400, 404}


def test_the_loaded_field_route_serves_the_frame_without_its_pm_only_field(data_root: Path) -> None:
    from fastapi.testclient import TestClient

    from backend.public_main import app

    location = _save(SolveWorkspace(data_root), _cached_run_result("a", {}))
    ref = SolveWorkspace(data_root).load_run(location.project_slug, location.run_id)["result"]["field_line_frames"][0]["field_frame_artifact"]
    client = TestClient(app, base_url="http://127.0.0.1")
    url = f"/solve/field-frame/{ref['artifact_id']}"
    frame = client.get(url).json()["field_line_frame"]
    assert frame.pop("noload_plot")
    frame.pop("az_nodal", None)

    response = client.get(f"{url}/loaded")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == field_frame_codec.PLAIN_MEDIA_TYPE
    assert response.content.startswith(field_frame_codec.PLAIN_MAGIC)
    assert field_frame_codec.decode_compact_field_frame(response.content) == frame
    assert client.get("/solve/field-frame/not-an-id/loaded").status_code in {400, 404}


def test_the_page_reads_the_form_that_is_written() -> None:
    """The bytes that frontend/scripts/test-compact-field-frame.mjs reads are those of today's encoder."""

    example = json.loads((Path(__file__).parents[1] / "frontend/scripts/compact-field-frame.json").read_text(encoding="utf-8"))
    raw = field_frame_codec.encode_compact_field_frame(example["frame"], compressed=False)
    assert base64.b64encode(raw).decode("ascii") == example["base64"]
    again = field_frame_codec.decode_compact_field_frame(raw, arrays=True)
    assert field_frame_codec.encode_compact_field_frame(again, compressed=False) == raw, "arrays are written as the lists were"


def test_a_stored_frame_reads_the_same_as_arrays(data_root: Path) -> None:
    sources: dict[str, Path] = {}
    _save(SolveWorkspace(data_root), _cached_run_result("a", sources))
    path = sources["frame-a"]
    lists = read_field_line_frame_artifact(path)
    kept = read_field_line_frame_artifact(path, arrays=True)

    assert isinstance(kept["field_line_frame"]["triangles"], np.ndarray)
    assert field_frame_codec.plain_lists(kept) == lists
    assert encode_field_drawing(kept["field_line_frame"]) == encode_field_drawing(lists["field_line_frame"])


def _read_drawing(content: bytes) -> tuple[dict[str, object], dict[str, np.ndarray]]:
    (length,) = struct.unpack_from("<I", content)
    header = json.loads(content[4 : 4 + length])
    nodes, triangles, segments = header["nodes"], header["triangles"], sum(header["levels"])
    parts = [("nodes", "<f4", (nodes, 2)), ("triangles", "<u4", (triangles, 3)), ("b", "<f4", (triangles,))]
    if header["directions"]:
        parts += [("bx", "<f4", (triangles,)), ("by", "<f4", (triangles,))]
    parts += [("segments", "<f4", (segments, 4)), ("segment_b", "<f4", (segments,))]
    arrays, offset = {}, 4 + length
    assert offset % 4 == 0
    for name, dtype, shape in parts:
        count = int(np.prod(shape))
        arrays[name] = np.frombuffer(content, dtype, count, offset).reshape(shape)
        offset += 4 * count
    assert offset == len(content)
    return header, arrays


def test_a_field_drawing_holds_the_field_lines_and_marks_missing_values() -> None:
    plot = _drawable_plot(1.0)
    plot["element_b_mag_t"] = [0.5, None]
    plot["contour_levels"] = [*plot["contour_levels"], {"level": 0.5, "segments_mm": []}, {"level": 1.0, "segments_mm": [[0.0, 0.0, 1.0, 0.5]]}]
    header, arrays = _read_drawing(encode_field_drawing(plot))

    assert f"FIELD_DRAWING_SCHEMA = '{FIELD_DRAWING_SCHEMA}';" in Path("frontend/src/public/fieldDrawing.ts").read_text(encoding="utf-8")
    first = plot["contour_levels"][0]["segments_mm"]
    assert header["levels"] == [len(first), 0, 1]
    assert arrays["segments"].tolist() == [*first, [0.0, 0.0, 1.0, 0.5]]
    assert np.isnan(arrays["segment_b"][-1])
    assert arrays["b"][0] == 0.5 and np.isnan(arrays["b"][1])
    for broken in ({"triangles": []}, {"triangles": [[0, 1, 9], [0, 2, 3]]}, {"element_b_mag_t": [0.5]}, {"nodes_mm": [[0.0], [1.0], [2.0], [3.0]]}):
        with pytest.raises(ValueError, match="field drawing"):
            encode_field_drawing({**plot, **broken})


def _drawable_plot(scale: float) -> dict[str, object]:
    return {
        "nodes_mm": [[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]],
        "triangles": [[0, 1, 2], [0, 2, 3]],
        "regions": ["steel", "steel"],
        "element_b_mag_t": [0.5 * scale, 1.25 * scale],
        "contour_levels": [
            {
                "level": 0.125,
                "segments_mm": [[-0.75, 0.0, 0.75, 0.0], [0.0, -0.75, 0.0, 0.75]],
                "segment_b_mag_t": [0.5 * scale, 0.75 * scale],
                "segment_bx_t": [0.5 * scale, 0.0],
                "segment_by_t": [0.0, 0.75 * scale],
            }
        ],
        "az_min": -0.125,
        "az_max": 0.125,
        "n_pole_pitches": 2,
        "total_span_deg": 360.0,
    }


def test_a_saved_runs_playback_is_drawn_again_from_its_frames(data_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient
    from PIL import Image

    from backend import run_field_playback
    from backend.public_main import app

    def finish_background_images() -> None:
        output = run_playback_dir(location.project_slug, location.run_id) / "resultant_pm"
        for future in run_field_playback._JOBS.get(output, {}).values():
            future.result(timeout=60)

    monkeypatch.setenv("COILEM_FIELD_PLAYBACK_KEEP_RUNS", "1")
    cache = solve_cache_root() / "magneto2d-drawable"
    frames = []
    for index, angle in enumerate((0.0, 15.0)):
        frame = {**_drawable_plot(1.0), "noload_plot": _drawable_plot(0.75)}
        ref = write_field_line_frame_artifact(frame, cache, pos_idx=index, elec_angle_deg=angle)
        frames.append({"angle_deg": angle, "field_frame_artifact": ref, "full_field_frame_artifact": ref})
    playback, _ = public_field_playback.build_public_field_playback(frames, mode="resultant_pm")
    assert playback is not None
    workspace = SolveWorkspace(data_root)
    result = {"summary": {"avg_torque_Nm": 1.0}, "solve_metadata": {"solver_name": "test"}, "field_line_frames": frames, "field_playback": playback}
    location = _save(workspace, result)
    stored = workspace.load_run(location.project_slug, location.run_id)["result"]["field_playback"]
    layer = stored["frames"][1]["compositions"]["pm"]["layers"]["field_lines"]
    assert layer["relative_path"] == "playback/resultant_pm/frame_0001_pm_lines.webp"
    original = cache / "field_playback" / "resultant_pm" / "frame_0001_pm_lines.webp"
    original_pixels = np.asarray(Image.open(original))
    client = TestClient(app, base_url="http://127.0.0.1")

    served = client.get(f"/solve/playback-frame/{layer['artifact_id']}")
    assert served.status_code == 200 and served.headers["content-type"] == "image/webp"
    assert served.content == original.read_bytes()
    finish_background_images()

    # Cache pruning removed every copy: the image is drawn again from the run's frames.
    shutil.rmtree(cache / "field_playback")
    shutil.rmtree(run_playback_dir(location.project_slug, location.run_id))
    redrawn = client.get(f"/solve/playback-frame/{layer['artifact_id']}")
    assert redrawn.status_code == 200, redrawn.text
    from io import BytesIO

    assert np.array_equal(np.asarray(Image.open(BytesIO(redrawn.content))), original_pixels)
    # The requested frame is ready first; the rest finish in the background.
    finish_background_images()
    assert len(list(run_playback_dir(location.project_slug, location.run_id).rglob("*.webp"))) == 16

    # Once retention has removed its frames, nothing is left to draw from.
    _save(workspace, {"summary": {"avg_torque_Nm": 2.0}, "solve_metadata": {"solver_name": "test"}})
    assert client.get(f"/solve/playback-frame/{layer['artifact_id']}").status_code == 404


def _without_image_identity(value: object) -> object:
    """A playback manifest minus what names or sizes its images and itself."""

    if isinstance(value, dict):
        return {
            key: _without_image_identity(item)
            for key, item in value.items()
            if key not in {"artifact_id", "byte_count", "manifest_artifact_id"}
        }
    if isinstance(value, list):
        return [_without_image_identity(item) for item in value]
    return value


def _drawable_frames(cache: Path) -> list[dict]:
    frames = []
    for index, angle in enumerate((0.0, 15.0)):
        frame = {**_drawable_plot(1.0), "noload_plot": _drawable_plot(0.75)}
        ref = write_field_line_frame_artifact(frame, cache, pos_idx=index, elec_angle_deg=angle)
        frames.append({"angle_deg": angle, "field_frame_artifact": ref, "full_field_frame_artifact": ref})
    return frames


def test_a_solves_playback_images_are_drawn_after_its_run_is_saved(data_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from io import BytesIO

    from fastapi.testclient import TestClient
    from PIL import Image

    from backend import run_field_playback
    from backend.public_main import app

    monkeypatch.setenv("COILEM_FIELD_PLAYBACK_KEEP_RUNS", "1")
    eager_cache = solve_cache_root() / "magneto2d-eager"
    eager, _ = public_field_playback.build_public_field_playback(_drawable_frames(eager_cache), mode="resultant_pm")
    deferred_cache = solve_cache_root() / "magneto2d-deferred"
    frames = _drawable_frames(deferred_cache)
    deferred, retained = public_field_playback.build_public_field_playback(frames, mode="resultant_pm", draw_images=False)

    # Everything but the images' names and sizes is what drawing them would give, and no image is drawn yet.
    assert eager is not None and deferred is not None and retained
    assert _without_image_identity(deferred) == _without_image_identity(eager)
    assert not list((deferred_cache / "field_playback").rglob("*.webp"))
    layers = [ref for frame in deferred["frames"] for composition in frame["compositions"].values() for ref in composition["layers"].values()]
    assert layers and all(ref["byte_count"] is None for ref in layers)

    # Saving names the run's images; drawing then fills them in, with the eager images' pixels.
    workspace = SolveWorkspace(data_root)
    result = {"summary": {"avg_torque_Nm": 1.0}, "solve_metadata": {"solver_name": "test"}, "field_line_frames": frames, "field_playback": deferred}
    location = _save(workspace, result)
    stored = workspace.load_run(location.project_slug, location.run_id)["result"]["field_playback"]
    layer = stored["frames"][1]["compositions"]["pm"]["layers"]["field_lines"]
    assert layer["relative_path"] == "playback/resultant_pm/frame_0001_pm_lines.webp"
    assert layer["byte_count"] is None
    run_field_playback.start_drawing(workspace, location.project_slug, location.run_id)
    served = TestClient(app, base_url="http://127.0.0.1").get(f"/solve/playback-frame/{layer['artifact_id']}")
    assert served.status_code == 200 and served.headers["content-type"] == "image/webp"
    eager_image = eager_cache / "field_playback" / "resultant_pm" / "frame_0001_pm_lines.webp"
    assert np.array_equal(np.asarray(Image.open(BytesIO(served.content))), np.asarray(Image.open(eager_image)))
    for future in run_field_playback._JOBS[run_playback_dir(location.project_slug, location.run_id) / "resultant_pm"].values():
        future.result(timeout=60)
    drawn = sorted(path.name for path in run_playback_dir(location.project_slug, location.run_id).rglob("*.webp"))
    assert drawn == sorted(path.name for path in (eager_cache / "field_playback").rglob("*.webp"))
    assert len(drawn) == 16


def test_starting_to_draw_a_run_without_playback_does_nothing(data_root: Path) -> None:
    from backend import run_field_playback

    workspace = SolveWorkspace(data_root)
    location = _save(workspace, {"summary": {"avg_torque_Nm": 1.0}, "solve_metadata": {"solver_name": "test"}})
    run_field_playback.start_drawing(workspace, location.project_slug, location.run_id)
    run_field_playback.start_drawing(workspace, location.project_slug, location.run_id, mode="not-a-mode")
    assert not run_playback_dir(location.project_slug, location.run_id).exists()


def test_playback_images_an_older_renderer_drew_are_drawn_again(data_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run saved before the field arrows plays them, not the cached flux-line images."""

    from PIL import Image

    from backend import run_field_playback

    monkeypatch.setenv("COILEM_FIELD_PLAYBACK_KEEP_RUNS", "1")
    workspace = SolveWorkspace(data_root)
    location, _ = _deferred_run(workspace, "older-renderer")
    output = run_playback_dir(location.project_slug, location.run_id) / "resultant_pm"
    relative = "playback/resultant_pm/frame_0000_resultant_lines.webp"

    def finish_background_images() -> None:
        for future in run_field_playback._JOBS.get(output, {}).values():
            future.result(timeout=60)

    # The folder an older version left: its images, stamped with its renderer.
    output.mkdir(parents=True)
    old = output / "frame_0000_resultant_lines.webp"
    old.write_bytes(b"flux lines")
    (output / "frame_0001_base.webp").write_bytes(b"older base")
    (output / ".renderer_revision").write_text("medium-contours-mesh-fixed-flux-scale-v3", encoding="utf-8")
    image = run_field_playback.playback_image(workspace, location.project_slug, location.run_id, relative)
    finish_background_images()
    assert image == old
    with Image.open(image) as drawn:
        assert drawn.format == "WEBP"
    assert (output / "frame_0001_base.webp").read_bytes() != b"older base"
    assert (output / ".renderer_revision").read_text(encoding="utf-8") == public_field_playback.PLAYBACK_RENDERER_REVISION

    # Images the current renderer drew stay, after a restart too.
    run_field_playback._CURRENT_DIRS.discard(output)
    drawn_bytes = old.read_bytes()
    run_field_playback.playback_image(workspace, location.project_slug, location.run_id, relative)
    assert old.read_bytes() == drawn_bytes
    # A folder without a stamp is an older version's as well.
    run_field_playback._CURRENT_DIRS.discard(output)
    (output / ".renderer_revision").unlink()
    run_field_playback.drawing_progress(workspace, location.project_slug, location.run_id, "resultant_pm", "resultant")
    finish_background_images()
    assert (output / ".renderer_revision").is_file()


def _deferred_run(workspace: SolveWorkspace, tag: str):
    """A saved run whose two positions' playback images are named but not drawn yet."""

    frames = _drawable_frames(solve_cache_root() / f"magneto2d-{tag}")
    deferred, _ = public_field_playback.build_public_field_playback(frames, mode="resultant_pm", draw_images=False)
    result = {"summary": {"avg_torque_Nm": 1.0}, "solve_metadata": {"solver_name": "test"}, "field_line_frames": frames, "field_playback": deferred}
    location = _save(workspace, result)
    stored = workspace.load_run(location.project_slug, location.run_id)["result"]["field_playback"]
    return location, stored["frames"][0]["compositions"]["resultant"]["layers"]["geometry"]["artifact_id"]


def test_playback_status_holds_play_until_every_position_is_drawn(data_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import Future

    from fastapi.testclient import TestClient

    from backend import run_field_playback
    from backend.public_main import app

    monkeypatch.setenv("COILEM_FIELD_PLAYBACK_KEEP_RUNS", "1")
    location, base_id = _deferred_run(SolveWorkspace(data_root), "status")
    output = run_playback_dir(location.project_slug, location.run_id) / "resultant_pm"
    pending: Future = Future()
    started: list[int] = []

    def fake_render_job(workspace, project_slug, run_id, mode, output_dir, index):
        started.append(index)
        run_field_playback._JOBS[output_dir] = {0: pending, 1: pending}
        return pending

    monkeypatch.setattr(run_field_playback, "_render_job", fake_render_job)
    monkeypatch.setitem(run_field_playback._JOBS, output, None)
    del run_field_playback._JOBS[output]
    client = TestClient(app, base_url="http://127.0.0.1")

    def status(composition: str = "resultant"):
        return client.get(f"/solve/playback-status/{base_id}", params={"composition": composition})

    # Nothing drawn and nothing drawing: the status starts drawing, once.
    first = status()
    assert first.status_code == 200, first.text
    assert first.json() == {"frames_total": 2, "frames_drawn": 0, "drawing": True, "ready": False}
    assert status().json()["drawing"] is True and started == [0]

    # A position counts once its base, flux, field-arrow and flux-line layers for the viewed composition exist.
    output.mkdir(parents=True, exist_ok=True)
    for layer in ("base", "resultant_flux", "resultant_lines", "resultant_fluxlines_white"):
        (output / f"frame_0000_{layer}.webp").write_bytes(b"RIFF")
    assert status().json()["frames_drawn"] == 1
    assert status("pm").json()["frames_drawn"] == 0

    # A finished job with positions still missing stops the wait: those draw on request.
    pending.set_result(0)
    assert status().json() == {"frames_total": 2, "frames_drawn": 1, "drawing": False, "ready": False}
    for layer in ("base", "resultant_flux", "resultant_lines", "resultant_fluxlines_white"):
        (output / f"frame_0001_{layer}.webp").write_bytes(b"RIFF")
    assert status().json() == {"frames_total": 2, "frames_drawn": 2, "drawing": False, "ready": True}
    assert started == [0]

    # A composition the mode does not draw, an image that is not a run's, and a run without frames.
    assert status("armature").status_code == 404
    unsaved = client.get("/solve/playback-status/not-a-run-image")
    assert unsaved.status_code == 200 and unsaved.json()["ready"] is True
    _save(SolveWorkspace(data_root), {"summary": {"avg_torque_Nm": 2.0}, "solve_metadata": {"solver_name": "test"}})
    assert status().status_code == 404


def test_playback_status_reports_ready_once_background_drawing_finishes(data_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from backend import run_field_playback
    from backend.public_main import app

    monkeypatch.setenv("COILEM_FIELD_PLAYBACK_KEEP_RUNS", "1")
    workspace = SolveWorkspace(data_root)
    location, base_id = _deferred_run(workspace, "status-real")
    run_field_playback.start_drawing(workspace, location.project_slug, location.run_id)
    for future in run_field_playback._JOBS[run_playback_dir(location.project_slug, location.run_id) / "resultant_pm"].values():
        future.result(timeout=60)
    client = TestClient(app, base_url="http://127.0.0.1")
    for composition in ("resultant", "pm"):
        response = client.get(f"/solve/playback-status/{base_id}", params={"composition": composition})
        assert response.json() == {"frames_total": 2, "frames_drawn": 2, "drawing": False, "ready": True}
