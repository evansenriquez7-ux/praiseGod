"""
§4 is the adapter's runtime gate (owner ruling 65, 2026-10-21).

`VisualSchemaRegistry.validate` raises the named `VisualSchemaViolation`, and the matrix
reports it as `visual_schema_integrity` by TYPE wherever a generation surfaces it -- most
importantly in the §1C-reverse checks, which count any OTHER `ValueError` as a correct
rejection and so used to count a schema refusal as one.
"""

from __future__ import annotations

import pytest

from backend.app.practice_gen.schemas.visuals import VisualSchemaRegistry, VisualSchemaViolation
from backend.app.practice_gen.validation import validate_matrix as vm

_BAD_NUMBER_LINE = {"correct_position": 1, "divisions": 2, "content_type": "planted_unknown"}


def test_a_payload_its_schema_refuses_raises_the_named_type():
    with pytest.raises(VisualSchemaViolation) as info:
        VisualSchemaRegistry.validate("NumberLine", _BAD_NUMBER_LINE)
    assert info.value.visual_type == "NumberLine"


def test_a_visual_type_with_no_schema_raises_the_named_type():
    with pytest.raises(VisualSchemaViolation):
        VisualSchemaRegistry.validate("NoSuchVisual", {})


def test_the_named_type_is_still_a_value_error():
    """Every caller that caught ValueError (the pydantic error is one) behaves as before."""
    assert issubclass(VisualSchemaViolation, ValueError)


def test_a_schema_refusal_is_reported_as_visual_schema_integrity():
    failures: list = []
    try:
        VisualSchemaRegistry.validate("NumberLine", _BAD_NUMBER_LINE)
    except VisualSchemaViolation as exc:
        assert vm._refused_by_schema(failures, "dna_x", "fmt_y", 7, exc) is True
    assert [f["check"] for f in failures] == ["visual_schema_integrity"]
    assert failures[0]["seed"] == 7 and "NumberLine" in failures[0]["error"]


def test_any_other_generation_error_keeps_its_own_label():
    failures: list = []
    assert vm._refused_by_schema(failures, "dna_x", "fmt_y", 7, ValueError("excluded")) is False
    assert vm._refused_by_schema(failures, "dna_x", "fmt_y", 7, RuntimeError("boom")) is False
    assert failures == []
