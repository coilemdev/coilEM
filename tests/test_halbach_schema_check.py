"""The quick look at long lists gives the same answers as ``jsonschema`` itself."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from backend.halbach import (
    LINEAR_HALBACH_REPORT_SCHEMA,
    LINEAR_HALBACH_SCHEMA_REGISTRY,
    schema_check,
    solve_halbach,
    solve_linear_halbach,
)
from backend.halbach.schema_check import SchemaCheck
from backend.halbach.solver import (
    FIELD_REPORT_SCHEMA,
    HALBACH_CONFIG_SCHEMA,
    HALBACH_REPORT_SCHEMA,
    HALBACH_SCHEMA_REGISTRY,
    PROBLEM_SCHEMA,
)

ROOT = Path(__file__).resolve().parent.parent
PLAIN_REGISTRY = Registry().with_resources(
    (f"https://coilem.com/schemas/v1/{name}.schema.json", Resource.from_contents(schema))
    for name, schema in (("halbach_array_config", HALBACH_CONFIG_SCHEMA), ("magnetostatic_problem", PROBLEM_SCHEMA))
)
MESH = ("magnetostatic_problem", "mesh")
WRONG = {
    "a word for a number": (*MESH, "nodes", 5, 0, "far"),
    "a truth value for a number": (*MESH, "nodes", 5, 0, True),
    "nothing for a number": (*MESH, "nodes", 5, 0, None),
    "a third coordinate": (*MESH, "nodes", 5, [1.0, 2.0, 3.0]),
    "a negative node": (*MESH, "triangles", 7, 1, -1),
    "half a node": (*MESH, "triangles", 7, 1, 1.5),
    "a triangle with four nodes": (*MESH, "triangles", 7, [1, 2, 3, 4]),
    "a triangle that is no list": (*MESH, "triangles", 7, {"a": 1}),
    "an element without a material": ("magnetostatic_problem", "elements", 3, {"remanence_t": [0.0, 1.0]}),
    "an element with an unknown name": ("magnetostatic_problem", "elements", 3, "size", 0.5),
    "a remanence with a word in it": ("magnetostatic_problem", "elements", 3, "remanence_t", [0.0, "up"]),
    "a boundary node that is listed twice": ("magnetostatic_problem", "boundaries", "dirichlet_az_zero_nodes", [4, 4]),
    "no nodes at all": (*MESH, "nodes", []),
}
# These are unusual, but jsonschema accepts them.
RIGHT = {
    "a whole number for a coordinate": (*MESH, "nodes", 5, 0, 3),
    "a node written as 4.0": (*MESH, "triangles", 7, 1, 4.0),
    "a coordinate that is no number": (*MESH, "nodes", 5, 0, math.nan),
    "a point with one coordinate": (*MESH, "nodes", 5, [1.0]),
}


@pytest.fixture(scope="module")
def solved():
    return solve_halbach(json.loads((ROOT / "schemas/v1/examples/halbach_array_16_segment.json").read_text(encoding="utf-8")))


def _short(value: Any) -> Any:
    """The document with at most 50 entries in every list: jsonschema takes seconds for the whole mesh."""
    if isinstance(value, dict):
        return {name: _short(entry) for name, entry in value.items()}
    return [_short(entry) for entry in value[:50]] if isinstance(value, list) else value


def _changed(document: dict[str, Any], change: tuple[Any, ...]) -> dict[str, Any]:
    *path, name, value = change
    document = place = copy.copy(document)
    for step in path:
        place[step] = copy.copy(place[step])
        place = place[step]
    place[name] = value
    return document


def _errors(validator: Any, document: dict[str, Any]) -> list[tuple[Any, ...]]:
    return sorted(
        (list(map(str, error.absolute_path)), error.message, list(map(str, error.absolute_schema_path)))
        for error in validator.iter_errors(document)
    )


@pytest.mark.parametrize("change", [*WRONG, *RIGHT])
def test_a_changed_report_gets_the_same_errors(change: str, solved) -> None:
    document = _changed(_short(solved.halbach_report), {**WRONG, **RIGHT}[change])
    errors = _errors(SchemaCheck(HALBACH_REPORT_SCHEMA, registry=HALBACH_SCHEMA_REGISTRY), document)
    assert errors == _errors(Draft202012Validator(HALBACH_REPORT_SCHEMA, registry=PLAIN_REGISTRY), document)
    assert bool(errors) == (change in WRONG)


@pytest.mark.parametrize("field", [{"bx": 1.0, "by": 2.0}, {"bx": 1.0, "by": 2.0, "b_mag": "2"}, [1.0, 2.0, 2.2]])
def test_a_wrong_field_value_is_found(field: Any, solved) -> None:
    document = _changed(_short(solved.generic_field_report), ("solution", "element_fields", 9, field))
    errors = _errors(SchemaCheck(FIELD_REPORT_SCHEMA), document)
    assert errors and errors == _errors(Draft202012Validator(FIELD_REPORT_SCHEMA), document)


@pytest.fixture
def looked_at(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The length of every list that jsonschema itself goes through, also where it has gone back to its own class."""
    lengths: list[int] = []
    standard = Draft202012Validator.VALIDATORS["items"]
    monkeypatch.setitem(Draft202012Validator.VALIDATORS, "items", lambda *args: lengths.append(len(args[2])) or standard(*args))
    return lengths


def test_a_right_document_is_not_checked_number_by_number(solved, looked_at) -> None:
    linear = solve_linear_halbach(json.loads((ROOT / "schemas/v1/examples/linear_halbach_array_4_period.json").read_text(encoding="utf-8")))
    # The materials are left to jsonschema, and so are the 129 field samples on each side of a linear array.
    # Neither list grows with the mesh.
    for schema, registry, document, longest in (
        (PROBLEM_SCHEMA, None, solved.magnetostatic_problem, 2),
        (FIELD_REPORT_SCHEMA, None, solved.generic_field_report, 0),
        (HALBACH_REPORT_SCHEMA, HALBACH_SCHEMA_REGISTRY, solved.halbach_report, 2),
        (LINEAR_HALBACH_REPORT_SCHEMA, LINEAR_HALBACH_SCHEMA_REGISTRY, linear.linear_halbach_report, 129),
    ):
        looked_at.clear()
        SchemaCheck(schema, **({"registry": registry} if registry else {})).validate(document)
        assert max(looked_at, default=0) == longest


def test_a_check_that_goes_back_to_jsonschema_is_noticed(solved, looked_at) -> None:
    SchemaCheck(HALBACH_REPORT_SCHEMA, registry=PLAIN_REGISTRY).validate(solved.halbach_report)
    assert max(looked_at) > 100


def test_a_schema_of_another_draft_is_refused() -> None:
    old = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object", "dependencies": {"a": ["b"]}}
    with pytest.raises(ValueError, match="draft-07"):
        schema_check.schema_registry({"https://example.com/old.json": old})
    schema_check.schema_registry({"https://example.com/none.json": {"type": "object"}})
