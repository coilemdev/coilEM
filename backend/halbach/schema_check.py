"""Check a document against its JSON schema without going through a long list number by number.

``jsonschema`` puts every number of a mesh through all of its machinery, which was 20 of the 27 seconds of a Fine
Halbach solve. Here a plain function, made from the schema of the items, looks at a list first. When every item is
right, the list is done. When one is not, or the schema says something this module does not know, ``jsonschema``
checks the list as before, so the verdict and the message are always its own.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.validators import extend
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

_TYPES: dict[str, tuple[type, ...]] = {"number": (int, float), "integer": (int,), "string": (str,), "array": (list,), "object": (dict,)}
_KNOWN = {
    "number": {"minimum"},
    "integer": {"minimum"},
    "string": set(),
    "array": {"prefixItems", "items"},
    "object": {"required", "properties", "additionalProperties"},
}
_REMARKS = {"type", "title", "description", "default"}


def _right(schema: Any) -> Callable[[Any], bool] | None:
    """A function that is true only for values the schema accepts, or None for a schema it cannot stand in for."""
    kind = schema.get("type") if isinstance(schema, dict) else None
    if not isinstance(kind, str) or kind not in _KNOWN or schema.keys() - _KNOWN[kind] - _REMARKS:
        return None
    types = _TYPES[kind]
    if kind in ("number", "integer") and "minimum" in schema:
        least = schema["minimum"]
        return lambda value: type(value) in types and value >= least
    if kind == "array" and schema.keys() & _KNOWN[kind]:
        return _right_list(schema)
    if kind == "object":
        return _right_object(schema)
    return lambda value: type(value) in types


def _right_list(schema: dict[str, Any]) -> Callable[[Any], bool] | None:
    if "prefixItems" not in schema:
        one = _right(schema["items"])
        return one and (lambda value: type(value) is list and all(map(one, value)))
    first = [_right(item) for item in schema["prefixItems"]]
    if None in first or schema.get("items") is not False:
        return None
    return lambda value: type(value) is list and len(value) <= len(first) and all(right(item) for right, item in zip(first, value))


def _right_object(schema: dict[str, Any]) -> Callable[[Any], bool] | None:
    named = {name: _right(value) for name, value in schema.get("properties", {}).items()}
    closed = "additionalProperties" in schema
    if None in named.values() or (closed and schema["additionalProperties"] is not False):
        return None
    required = frozenset(schema.get("required", ()))

    def right(value: Any) -> bool:
        if type(value) is not dict or not required <= value.keys():
            return False
        for name, item in value.items():
            check = named.get(name)
            if check is None:
                if closed:
                    return False
            elif not check(item):
                return False
        return True

    return right


def _items(validator: Any, items: Any, instance: Any, schema: dict[str, Any]) -> Iterator[Any]:
    if "prefixItems" not in schema and type(instance) is list:
        right = _right(items)
        if right is not None and all(map(right, instance)):
            return
    yield from Draft202012Validator.VALIDATORS["items"](validator, items, instance, schema)


#: ``Draft202012Validator`` with the quick look at long lists.
SchemaCheck = extend(Draft202012Validator, {"items": _items})


def schema_registry(schemas: dict[str, dict[str, Any]]) -> Registry:
    """The schemas another one refers to, by address.

    They go in without ``$schema``: ``jsonschema`` would take it as a request for its own class and leave the quick one.
    A schema of another draft is refused, because without its ``$schema`` it would be read as this one.
    """
    draft = Draft202012Validator.META_SCHEMA["$id"]
    for address, schema in schemas.items():
        if schema.get("$schema", draft) != draft:
            raise ValueError(f"{address} is written for {schema['$schema']}, not for {draft}")
    return Registry().with_resources(
        (address, Resource.from_contents({key: value for key, value in schema.items() if key != "$schema"}, default_specification=DRAFT202012))
        for address, schema in schemas.items()
    )
