"""Check the consolidated reference bundle without an installed FEMM solver."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools.femm_reference import __main__ as command
from tools.femm_reference import e_producer, f_producer, runtime

ROOT = Path(__file__).resolve().parents[1]


def test_replay_collectors_share_the_existing_environment_boundary(monkeypatch):
    monkeypatch.setenv("COILEM_FEMM_BIN", "chosen-install")
    monkeypatch.setenv("COILEM_TEST_CONTROL", "remove")
    monkeypatch.setenv("FEMM_TEST_CONTROL", "remove")
    monkeypatch.setenv("UNRELATED_TEST_SETTING", "preserve")
    e_producer.clear_solver_environment()
    assert os.environ["COILEM_FEMM_BIN"] == "chosen-install"
    assert os.environ["UNRELATED_TEST_SETTING"] == "preserve"
    assert "COILEM_TEST_CONTROL" not in os.environ
    assert "FEMM_TEST_CONTROL" not in os.environ


def test_imported_sources_and_original_physics_definitions_are_intact():
    manifest = runtime.verify_sources()
    for name, entry in manifest["files"].items():
        definitions = entry.get("definition_ast_sha256", {})
        if not definitions:
            continue
        tree = ast.parse((runtime.PACKAGE / name).read_text(encoding="utf-8"))
        nodes = {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        for definition, expected in definitions.items():
            actual = runtime.ast_fingerprint(nodes[definition])
            assert actual == expected, (name, definition)


def test_source_verification_rejects_tampering(tmp_path):
    source = tmp_path / "model.py"
    source.write_bytes(b"preserved model")
    manifest = {"files": {"model.py": {"sha256": hashlib.sha256(source.read_bytes()).hexdigest()}}}
    (tmp_path / "source-manifest.json").write_text(json.dumps(manifest))
    runtime.verify_sources(tmp_path)
    source.write_bytes(b"changed mesh")
    with pytest.raises(ValueError, match="source changed"):
        runtime.verify_sources(tmp_path)


def test_definition_fingerprint_ignores_empty_optional_ast_fields():
    complete = ast.arguments(posonlyargs=[], args=[ast.arg(arg="point")], kwonlyargs=[], kw_defaults=[], defaults=[])
    sparse = ast.arguments(args=[ast.arg(arg="point")])
    assert runtime.ast_fingerprint(complete) == runtime.ast_fingerprint(sparse)


@pytest.mark.parametrize("source", ["import numpy as np", "from numpy import array"])
def test_definition_fingerprint_normalizes_ordinary_imports_across_python_versions(source):
    legacy = ast.parse(source).body[0]
    legacy._fields = tuple(name for name in legacy._fields if name != "is_lazy")
    current = ast.parse(source).body[0]
    current._fields = legacy._fields + ("is_lazy",)
    current.is_lazy = 0
    assert runtime.ast_fingerprint(legacy) == runtime.ast_fingerprint(current)
    current.is_lazy = 1
    assert runtime.ast_fingerprint(legacy) != runtime.ast_fingerprint(current)


def test_standard_selection_preserves_all_grids_and_controls():
    selection = runtime.read(runtime.DATA / "standard-selection.json")
    catalog = {**e_producer.cases(), **f_producer.cases()}
    assert len(selection) == 26
    assert sum(len(points) for points in selection.values()) == 1502
    assert sum(len(points) for alias, points in selection.items() if alias.startswith("e")) == 350
    for alias, selected in selection.items():
        positions = catalog[alias]["positions"]
        assert selected == [p["id"] for p in positions]
        if alias.startswith("e"):
            assert len(positions) == 25
            assert positions[0]["electrical_angle_deg"] == 0
        else:
            assert len(positions) == 96
            for stage in ("loaded", "noload"):
                assert [p["electrical_angle_deg"] for p in positions if p["stage"] == stage] == [i * 7.5 for i in range(48)]
    assert catalog["f09"]["request"]["bulk_mesh_mm"] == 0.5
    assert catalog["f10"]["request"]["airgap_mesh_scale"] == 0.5
    assert catalog["f11"]["request"]["airgap_mesh_scale"] == 0.5
    assert catalog["e01"]["mesh_scale"] == catalog["e13"]["mesh_scale"] == 0.5


def test_cli_filters_phase_without_populating_new_run_directory(tmp_path, monkeypatch):
    output = tmp_path / "new-run"
    captured = {}

    def execute(args):
        captured.update(runtime.read(args.selection))
        assert not output.exists()
        assert [p.name for p in args.producer] == ["f_producer.py"]
        assert args.prepare_only
        return 0

    monkeypatch.setattr(command.positions, "execute", execute)
    assert command.main(["--phases", "F", "--prepare-only", "--out-dir", str(output)]) == 0
    assert len(captured) == 12 and all(alias.startswith("f") for alias in captured)


def test_namespace_guard_does_not_replace_application_backend():
    script = """
import backend
from tools.femm_reference import runtime
original = backend
try:
    runtime.activate('f')
except RuntimeError:
    import backend
    assert backend is original
else:
    raise AssertionError('Application backend was replaced')
"""
    result = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_reference_sources_carry_no_steel_curve_without_a_license():
    """MATERIALS.md says that M19, M27, M36, NO20, NO27 and 1018 steel curves are not distributed."""
    sources = list((runtime.PACKAGE / "_vendor").rglob("*.py"))
    assert sources
    table = re.compile(r"[\[(]\s*[\[(]\s*0(?:\.0*)?\s*,\s*0(?:\.0*)?\s*[\])]\s*,\s*[\[(]\s*\d")
    assert [path.name for path in sources if table.search(path.read_text(encoding="utf-8"))] == []


def test_phase_e_refuses_a_steel_whose_curve_is_not_distributed():
    script = """
import types
from tools.femm_reference import runtime
runtime.activate('e')
import path_compat
from backend import geometry_drawer
geometry_drawer.get_wine_compatible_path = path_compat.get_wine_compatible_path  # As v3_adapter does.
geometry_drawer.get_native_path_from_wine_path = path_compat.get_native_path_from_wine_path
from backend.femm_solver import FEMMSolver
solver = object.__new__(FEMMSolver)
solver._linear_steel_mu_rel_override = None
solver._loaded_steel_materials, solver._electrical_steel_material_records = {}, {}
calls = []
femm = types.SimpleNamespace(**{name: lambda *args, name=name: calls.append(name) for name in
                                ('mi_addmaterial', 'mi_addbhpoint', 'mi_getmaterial')})
assert solver._load_steel_material(femm, 'M350-50A').startswith('coilEM_M350_50A_')
assert calls.count('mi_addmaterial') == 1 and calls.count('mi_addbhpoint') > 200
calls.clear()
for steel in ('NO20', 'NO27'):
    try:
        solver._load_steel_material(femm, steel)
    except RuntimeError as error:
        assert 'does not distribute a B-H curve for ' + steel in str(error)
    else:
        raise AssertionError(steel + ' was solved without a curve')
assert calls == []
for steel in ('M19', 'M27', 'M36', '1018_steel'):  # These come from the FEMM installation of the user.
    solver._load_steel_material(femm, steel)
assert calls == ['mi_getmaterial'] * 4
"""
    result = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_f_models_match_measured_preflight_from_relocated_source(tmp_path):
    # This checkout deliberately contains no .git, product backend, old output,
    # tmp, or external adapter directories. -I also removes PYTHONPATH/user site.
    checkout = tmp_path / "relocated"
    shutil.copytree(runtime.PACKAGE, checkout / "tools/femm_reference", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools/benchmark_suite", checkout / "tools/benchmark_suite", ignore=shutil.ignore_patterns("__pycache__"))
    script = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tools.femm_reference import f_producer, runtime
expected = json.loads(sys.argv[2])
for alias in f_producer.cases():
    prepared = f_producer.prepare(alias)
    assert prepared['preflight']['status'] == 'PASS'
    assert prepared['field_solves_executed'] == 0
    # These exact floating-point hashes were measured on Windows. Other hosts
    # still exercise the relocated bundle without assuming identical libm bits.
    if sys.platform == 'win32':
        actual = runtime.canonical(prepared)
        assert actual == expected[alias], (alias, actual, expected[alias])
    for name, module in tuple(sys.modules.items()):
        if name == 'backend' or name.startswith('backend.'):
            assert Path(module.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()), name
print('12 F cases/controls: exact prepared model data; no COM sessions')
"""
    expected = runtime.read(ROOT / "tests/fixtures/femm_reference_preflight.json")["prepared_sha256"]
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(checkout), json.dumps(expected)],
                            cwd=checkout, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
