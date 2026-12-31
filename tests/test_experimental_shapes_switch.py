"""COILEM_EXPERIMENTAL_SHAPES hides the new magnet and slot shapes from the app until it is set."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def capabilities() -> dict:
    from backend.public_main import app

    return TestClient(app, base_url="http://127.0.0.1").get("/health").json()["capabilities"]


def test_app_does_not_offer_new_shapes_by_default(monkeypatch):
    monkeypatch.delenv("COILEM_EXPERIMENTAL_SHAPES", raising=False)
    found = capabilities()
    assert found["experimental_slot_shapes"] is False
    assert found["experimental_surface_magnets"] is False


@pytest.mark.parametrize("value", ["0", "true", "yes"])
def test_only_the_documented_value_turns_them_on(monkeypatch, value):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", value)
    found = capabilities()
    assert not found["experimental_slot_shapes"] and not found["experimental_surface_magnets"]


def test_switch_offers_new_shapes(monkeypatch):
    monkeypatch.setenv("COILEM_EXPERIMENTAL_SHAPES", "1")
    found = capabilities()
    assert found["experimental_slot_shapes"] is True
    assert found["experimental_surface_magnets"] is True
