"""Unit and planted-mutation proof tests for the US CCSS Math Knowledge Graph (12 gates)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.app.routes import parent as parent_route
from backend.app.us_graph.validate_us_kg import (
    US_KG_PATH,
    compute_part_of_effective_maps,
    validate_us_kg,
)


@pytest.fixture(scope="module")
def us_kg_data() -> dict:
    return json.loads(US_KG_PATH.read_text(encoding="utf-8"))


def _gates_triggered(violations: list[dict[str, str]]) -> set[str]:
    return {v["gate"] for v in violations}


def test_us_kg_passes_all_12_gates_and_parent_payload(us_kg_data: dict) -> None:
    violations = validate_us_kg(us_kg_data)
    assert violations == [], f"Unexpected US KG violations: {violations[:10]}"

    # Reset cache and verify parent._load_us_graph_payload() exposes clean inheritance
    parent_route._US_GRAPH_CACHE = None
    payload = parent_route._load_us_graph_payload()
    assert payload["summary"]["total_us_nodes"] == 509
    assert payload["summary"]["is_plus_nodes"] == 55
    assert payload["summary"]["hasse_edges"] > 0

    by_id = {n["id"]: n for n in payload["nodes"]}
    eff_in = {nid: set(n["effective_prerequisites"]) for nid, n in by_id.items()}
    eff_out = {nid: set(n["effective_dependents"]) for nid, n in by_id.items()}

    # Verify parent.py's computed inheritance maps pass us_kg_part_of_sound with 0 leaks & 0 blind subs
    part_of_violations = [
        v
        for v in validate_us_kg(
            us_kg_data,
            check_idempotence=False,
            part_of_eff_maps=(eff_in, eff_out),
        )
        if v["gate"] == "us_kg_part_of_sound"
    ]
    assert part_of_violations == [], f"parent.py inheritance violations: {part_of_violations[:10]}"


# --- 12 Planted-Mutation Proof Tests (one per gate) ---


def test_mutation_gate_01_us_kg_inventory(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    mutated["nodes"]["1.OA.D.8"]["description"] += " \ufffd"
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_inventory" in _gates_triggered(violations)


def test_mutation_gate_02_us_kg_dag_connected(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    # Plant a 2-cycle in builds_towards
    mutated["edges"].append({
        "source": "2.MD.C.7",
        "target": "1.MD.B.3",
        "relation": "builds_towards",
        "stage": "entry",
        "is_transitive": False,
        "provenance": "mutation",
    })
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_dag_connected" in _gates_triggered(violations)


def test_mutation_gate_03_us_kg_k_grounded(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    # Sever all incoming builds_towards edges to Grade 3 time standard 3.MD.A.1
    mutated["edges"] = [
        e for e in mutated["edges"] if not (e["relation"] == "builds_towards" and e["target"] == "3.MD.A.1")
    ]
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_k_grounded" in _gates_triggered(violations)


def test_mutation_gate_04_us_kg_no_k7_sinks(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    # Sever all outgoing builds_towards edges from Grade 2 fluency standard 2.NBT.B.5
    mutated["edges"] = [
        e for e in mutated["edges"] if not (e["relation"] == "builds_towards" and e["source"] == "2.NBT.B.5")
    ]
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_no_k7_sinks" in _gates_triggered(violations)


def test_mutation_gate_05_us_kg_monotonicity(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    # Flip Algebra 2 -> Algebra 1 extension edge F-LE.A.4 -> A-CED.A.1 back to entry
    flipped = False
    for e in mutated["edges"]:
        if e["relation"] == "builds_towards" and e["source"] == "F-LE.A.4" and e["target"] == "A-CED.A.1":
            e["stage"] = "entry"
            flipped = True
    assert flipped
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_monotonicity" in _gates_triggered(violations)


def test_mutation_gate_06_us_kg_part_of_sound(us_kg_data: dict) -> None:
    eff_in, eff_out = compute_part_of_effective_maps(us_kg_data["nodes"], us_kg_data["edges"])
    # Plant a sibling prerequisite leak onto 7.EE.B.4a (inequalities 6.EE.B.8 from 7.EE.B.4b)
    eff_in["7.EE.B.4a"].add("6.EE.B.8")
    violations = validate_us_kg(us_kg_data, check_idempotence=False, part_of_eff_maps=(eff_in, eff_out))
    assert "us_kg_part_of_sound" in _gates_triggered(violations)


def test_mutation_gate_07_us_kg_transitive_exact(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    for e in mutated["edges"]:
        if e["relation"] == "builds_towards":
            e["is_transitive"] = not e["is_transitive"]
            break
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_transitive_exact" in _gates_triggered(violations)


def test_mutation_gate_08_us_kg_plus_wap_clean(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    mutated["nodes"]["A-REI.C.8"]["cluster_type"] = "widely applicable prerequisite"
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_plus_wap_clean" in _gates_triggered(violations)


def test_mutation_gate_09_us_kg_k8_course_clean(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    mutated["nodes"]["5.G.B.3"]["hs_courses_traditional"] = ["Geometry"]
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_k8_course_clean" in _gates_triggered(violations)


def test_mutation_gate_10_us_kg_rigor_modeling(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    mutated["nodes"]["A-CED.A.1"]["modeling"] = False
    mutated["nodes"]["2.NBT.B.5"]["aspects"] = ["conceptual understanding"]
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_rigor_modeling" in _gates_triggered(violations)


def test_mutation_gate_11_us_kg_lc_structured(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    mutated["nodes"]["K.OA.A.1"]["learning_components"][0]["order_index"] = 99
    violations = validate_us_kg(mutated, check_idempotence=False)
    assert "us_kg_lc_structured" in _gates_triggered(violations)


def test_mutation_gate_12_us_kg_rebuild_idempotent(us_kg_data: dict) -> None:
    mutated = copy.deepcopy(us_kg_data)
    mutated["_metadata"]["summary"]["total_nodes"] = 508
    violations = validate_us_kg(mutated, check_idempotence=True)
    assert "us_kg_rebuild_idempotent" in _gates_triggered(violations)
