"""
validate_us_kg.py

Deterministic 12-gate validator for data/us/us_math_kg_v1.json.
Each gate returns named violations {gate, node_id, detail} and fails loudly on CLI exit 1.

Run:
    .venv/bin/python -m backend.app.us_graph.validate_us_kg
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
US_KG_PATH = REPO_ROOT / "data" / "us" / "us_math_kg_v1.json"
US_KG_RAW_PATH = REPO_ROOT / "data" / "us" / "us_math_kg_raw_v1.json"

GRADE_RANK: dict[str, int] = {
    "K": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "HS": 9,
}
TRAD_RANK: dict[str, int] = {"Algebra 1": 1, "Geometry": 2, "Algebra 2": 3}
INT_RANK: dict[str, int] = {"Integrated Math 1": 1, "Integrated Math 2": 2, "Integrated Math 3": 3}

CANONICAL_ASPECTS: frozenset[str] = frozenset({
    "Conceptual Understanding",
    "Procedural Skill and Fluency",
    "Application",
})
VALID_ASSESSABLE_MODES: frozenset[str] = frozenset({"digital", "classroom_observational"})
VALID_HS_COURSE_STAGES: frozenset[str] = frozenset({"Algebra 1", "Geometry", "Algebra 2", "Plus"})

MODELING_DOMAINS: frozenset[str] = frozenset({
    "N-Q", "A-CED", "F-LE", "G-MG", "S-ID", "S-IC", "S-MD",
})

PLUS_ROOTS: frozenset[str] = frozenset({
    "N-CN.A.3", "N-CN.B.4", "N-CN.B.5", "N-CN.B.6", "N-CN.C.8", "N-CN.C.9",
    "N-VM.A.1", "N-VM.A.2", "N-VM.A.3", "N-VM.B.4", "N-VM.B.5",
    "N-VM.C.6", "N-VM.C.7", "N-VM.C.8", "N-VM.C.9", "N-VM.C.10", "N-VM.C.11", "N-VM.C.12",
    "A-APR.C.5", "A-APR.D.7", "A-REI.C.8", "A-REI.C.9",
    "F-IF.C.7d", "F-BF.A.1c", "F-BF.B.4b", "F-BF.B.4c", "F-BF.B.4d", "F-BF.B.5",
    "F-TF.A.3", "F-TF.A.4", "F-TF.B.6", "F-TF.B.7", "F-TF.C.9",
    "G-GMD.A.2", "G-GPE.A.3", "G-SRT.D.9", "G-SRT.D.10", "G-SRT.D.11", "G-C.A.4",
    "S-CP.B.8", "S-CP.B.9",
    "S-MD.A.1", "S-MD.A.2", "S-MD.A.3", "S-MD.A.4", "S-MD.B.5", "S-MD.B.6", "S-MD.B.7",
})


def expected_is_plus(nid: str) -> bool:
    return nid in PLUS_ROOTS or (len(nid) > 1 and nid[:-1] in PLUS_ROOTS and nid[-1].isalpha())


def compute_part_of_effective_maps(
    nodes: dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """
    Leak-free part_of inheritance:
    - Sub-standard S (part_of P): effective_in = bt_in[S] | bt_in[P] (never sibling bt_in);
      effective_out = bt_out[S] | bt_out[P].
    - Parent P (has children C): effective_in = bt_in[P] | external bt_in[C];
      effective_out = bt_out[P] | external bt_out[C].
    """
    bt_in: dict[str, set[str]] = defaultdict(set)
    bt_out: dict[str, set[str]] = defaultdict(set)
    po_parent: dict[str, str] = {}
    po_children: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        s, t, r = e["source"], e["target"], e["relation"]
        if r == "builds_towards":
            bt_out[s].add(t)
            bt_in[t].add(s)
        elif r == "part_of":
            po_parent[s] = t
            po_children[t].add(s)

    eff_in: dict[str, set[str]] = {}
    eff_out: dict[str, set[str]] = {}
    for nid in nodes:
        if nid in po_parent:
            p = po_parent[nid]
            eff_in[nid] = bt_in[nid] | bt_in[p]
            eff_out[nid] = bt_out[nid] | bt_out[p]
        elif nid in po_children:
            kids = po_children[nid]
            ext_in = {src for c in kids for src in bt_in[c] if src not in kids and src != nid}
            ext_out = {tgt for c in kids for tgt in bt_out[c] if tgt not in kids and tgt != nid}
            eff_in[nid] = bt_in[nid] | ext_in
            eff_out[nid] = bt_out[nid] | ext_out
        else:
            eff_in[nid] = set(bt_in[nid])
            eff_out[nid] = set(bt_out[nid])
    return eff_in, eff_out


def _find_cycles(node_ids: list[str], edge_pairs: set[tuple[str, str]]) -> list[list[str]]:
    adj: dict[str, list[str]] = defaultdict(list)
    for s, t in edge_pairs:
        adj[s].append(t)
    color: dict[str, int] = defaultdict(int)
    cycles: list[list[str]] = []
    path: list[str] = []

    def dfs(u: str) -> None:
        color[u] = 1
        path.append(u)
        for v in adj[u]:
            if color[v] == 1:
                cycles.append(path[path.index(v):] + [v])
            elif color[v] == 0:
                dfs(v)
        path.pop()
        color[u] = 2

    for nid in sorted(node_ids):
        if color[nid] == 0:
            dfs(nid)
    return cycles


def validate_us_kg(
    kg_data: dict[str, Any],
    *,
    check_idempotence: bool = True,
    raw_kg_path: Path = US_KG_RAW_PATH,
    part_of_eff_maps: tuple[dict[str, set[str]], dict[str, set[str]]] | None = None,
) -> list[dict[str, str]]:
    """Run all 12 binding US Math KG gates. Returns list of violation dicts."""
    violations: list[dict[str, str]] = []

    def fail(gate: str, node_id: str, detail: str) -> None:
        violations.append({"gate": gate, "node_id": node_id, "detail": detail})

    nodes: dict[str, dict[str, Any]] = kg_data.get("nodes", {})
    edges: list[dict[str, Any]] = kg_data.get("edges", [])

    # 1. us_kg_inventory
    if len(nodes) != 509:
        fail("us_kg_inventory", "*", f"Expected 509 canonical CCSSM nodes, found {len(nodes)}")
    by_gdom: dict[str, list[int]] = defaultdict(list)
    for nid, n in sorted(nodes.items()):
        if "\ufffd" in n.get("description", ""):
            fail("us_kg_inventory", nid, "Corrupted U+FFFD glyph in node description")
        for lc in n.get("learning_components", []):
            if "\ufffd" in lc.get("description", ""):
                fail("us_kg_inventory", nid, f"Corrupted U+FFFD glyph in LC {lc.get('id')}")
        if n.get("level") == "Standard":
            m = re.match(r"^(.+)\.[A-Z]\.(\d+)$", nid)
            if not m:
                fail("us_kg_inventory", nid, "Standard ID does not match CCSSM pattern")
            else:
                by_gdom[m.group(1)].append(int(m.group(2)))
    for gdom, nums in sorted(by_gdom.items()):
        expected = list(range(1, max(nums) + 1))
        missing = sorted(set(expected) - set(nums))
        if missing:
            fail("us_kg_inventory", gdom, f"Missing sequential standard numbers: {missing}")

    # Build edge indices
    seen_edges: set[tuple[str, str, str]] = set()
    bt_pairs: set[tuple[str, str]] = set()
    entry_bt_pairs: set[tuple[str, str]] = set()
    po_pairs: set[tuple[str, str]] = set()
    bt_in: dict[str, set[str]] = defaultdict(set)
    bt_out: dict[str, set[str]] = defaultdict(set)
    entry_bt_in: dict[str, set[str]] = defaultdict(set)
    entry_bt_out: dict[str, set[str]] = defaultdict(set)
    po_parent: dict[str, str] = {}
    po_children: dict[str, set[str]] = defaultdict(set)

    # 2. us_kg_dag_connected
    for e in edges:
        s, t, r = e["source"], e["target"], e["relation"]
        if s not in nodes or t not in nodes:
            fail("us_kg_dag_connected", f"{s}->{t}", f"Dangling endpoint on {r} edge")
            continue
        if s == t:
            fail("us_kg_dag_connected", s, f"Self-loop on {r} edge")
        key = (s, t, r)
        if key in seen_edges:
            fail("us_kg_dag_connected", f"{s}->{t}", f"Duplicate {r} edge")
        seen_edges.add(key)
        if r == "builds_towards":
            bt_pairs.add((s, t))
            bt_out[s].add(t)
            bt_in[t].add(s)
            if e.get("stage", "entry") == "entry":
                entry_bt_pairs.add((s, t))
                entry_bt_out[s].add(t)
                entry_bt_in[t].add(s)
        elif r == "part_of":
            po_pairs.add((s, t))
            po_parent[s] = t
            po_children[t].add(s)

    all_node_ids = list(nodes.keys())
    for label, epairs in (
        ("builds_towards", bt_pairs),
        ("builds_towards+part_of(sub->parent)", bt_pairs | po_pairs),
        ("builds_towards+part_of(parent->sub)", bt_pairs | {(t, s) for s, t in po_pairs}),
    ):
        cycs = _find_cycles(all_node_ids, epairs)
        if cycs:
            fail("us_kg_dag_connected", cycs[0][0], f"Cycle detected in {label}: {cycs[0]}")

    undir: dict[str, set[str]] = defaultdict(set)
    for s, t in bt_pairs | po_pairs:
        undir[s].add(t)
        undir[t].add(s)
    vis: set[str] = set()
    wccs = 0
    for nid in sorted(nodes):
        if nid not in vis:
            wccs += 1
            q = deque([nid])
            vis.add(nid)
            while q:
                u = q.popleft()
                for v in undir[u]:
                    if v not in vis:
                        vis.add(v)
                        q.append(v)
    if wccs != 1:
        fail("us_kg_dag_connected", "*", f"Expected 1 weakly connected component across bt+part_of, found {wccs}")

    # 3. us_kg_k_grounded
    for nid, n in sorted(nodes.items()):
        if n.get("grade") == "K":
            continue
        if n.get("level") == "Standard":
            kids = po_children[nid]
            eff_entry_in = entry_bt_in[nid] | {
                src for c in kids for src in entry_bt_in[c] if src not in kids and src != nid
            }
            if not eff_entry_in:
                fail("us_kg_k_grounded", nid, "Non-K Standard has 0 effective entry prerequisites")
        elif n.get("level") == "Sub-standard":
            p = po_parent.get(nid)
            eff_entry_in = entry_bt_in[nid] | (entry_bt_in[p] if p else set())
            if not eff_entry_in:
                fail("us_kg_k_grounded", nid, "Non-K Sub-standard has 0 effective entry prerequisites")

    # Verify full reachability from Kindergarten roots via entry builds_towards + part_of
    reach_adj: dict[str, set[str]] = defaultdict(set)
    for s, t in entry_bt_pairs:
        reach_adj[s].add(t)
    for sub, par in po_pairs:
        reach_adj[sub].add(par)
        reach_adj[par].add(sub)
    k_seeds = [nid for nid, n in nodes.items() if n.get("grade") == "K"]
    reached = set(k_seeds)
    q = deque(k_seeds)
    while q:
        u = q.popleft()
        for v in reach_adj[u]:
            if v not in reached:
                reached.add(v)
                q.append(v)
    unreached = sorted(set(nodes.keys()) - reached)
    if unreached:
        fail("us_kg_k_grounded", unreached[0], f"{len(unreached)} nodes unreachable from Kindergarten: {unreached[:5]}")

    # 4. us_kg_no_k7_sinks
    for nid, n in sorted(nodes.items()):
        if n.get("grade") in ("8", "HS"):
            continue
        if n.get("level") == "Standard":
            kids = po_children[nid]
            eff_out = bt_out[nid] | {
                tgt for c in kids for tgt in bt_out[c] if tgt not in kids and tgt != nid
            }
            if not eff_out:
                fail("us_kg_no_k7_sinks", nid, "K-7 Standard family has 0 outgoing builds_towards edges")
        elif n.get("level") == "Sub-standard":
            p = po_parent.get(nid)
            eff_out = bt_out[nid] | (bt_out[p] if p else set())
            if not eff_out:
                fail("us_kg_no_k7_sinks", nid, "K-7 Sub-standard has 0 effective outgoing builds_towards edges")

    # 5. us_kg_monotonicity
    def _min_course(n: dict[str, Any], field: str, rmap: dict[str, int]) -> int:
        cs = n.get(field, [])
        return min((rmap[c] for c in cs if c in rmap), default=4)

    for e in edges:
        if e["relation"] != "builds_towards":
            continue
        s, t = e["source"], e["target"]
        if s not in nodes or t not in nodes:
            continue
        ns, nt = nodes[s], nodes[t]
        if GRADE_RANK[ns["grade"]] > GRADE_RANK[nt["grade"]]:
            fail("us_kg_monotonicity", f"{s}->{t}", f"Grade regression {ns['grade']} -> {nt['grade']}")
        if e.get("stage", "entry") == "entry" and ns["grade"] == "HS" and nt["grade"] == "HS":
            if _min_course(ns, "hs_courses_traditional", TRAD_RANK) > _min_course(nt, "hs_courses_traditional", TRAD_RANK):
                fail(
                    "us_kg_monotonicity",
                    f"{s}->{t}",
                    f"HS Traditional entry course inversion: {ns['hs_courses_traditional']} -> {nt['hs_courses_traditional']}",
                )
            if _min_course(ns, "hs_courses_integrated", INT_RANK) > _min_course(nt, "hs_courses_integrated", INT_RANK):
                fail(
                    "us_kg_monotonicity",
                    f"{s}->{t}",
                    f"HS Integrated entry course inversion: {ns['hs_courses_integrated']} -> {nt['hs_courses_integrated']}",
                )

    # 6. us_kg_part_of_sound
    eff_in_map, eff_out_map = (
        part_of_eff_maps if part_of_eff_maps is not None else compute_part_of_effective_maps(nodes, edges)
    )
    for sub_id, par_id in sorted(po_parent.items()):
        allowed_in = bt_in[sub_id] | bt_in[par_id]
        leaked = sorted(eff_in_map.get(sub_id, set()) - allowed_in)
        if leaked:
            fail("us_kg_part_of_sound", sub_id, f"Sub-standard inherited sibling prerequisites: {leaked}")
        missing_down = sorted(bt_out[par_id] - eff_out_map.get(sub_id, set()))
        if missing_down:
            fail("us_kg_part_of_sound", sub_id, f"Sub-standard blind to parent downstream targets: {missing_down}")

    # 7. us_kg_transitive_exact
    bt_adj: dict[str, set[str]] = defaultdict(set)
    for s, t in bt_pairs:
        bt_adj[s].add(t)
    for e in edges:
        if e["relation"] != "builds_towards":
            continue
        s, t = e["source"], e["target"]
        q = deque(nxt for nxt in bt_adj[s] if nxt != t)
        seen = set(q)
        actual_trans = False
        while q:
            u = q.popleft()
            if u == t:
                actual_trans = True
                break
            for v in bt_adj[u]:
                if v not in seen:
                    seen.add(v)
                    q.append(v)
        if bool(e.get("is_transitive")) != actual_trans:
            fail(
                "us_kg_transitive_exact",
                f"{s}->{t}",
                f"is_transitive={e.get('is_transitive')} does not match exact reachability={actual_trans}",
            )

    # 8. us_kg_plus_wap_clean
    plus_count = 0
    for nid, n in sorted(nodes.items()):
        exp_plus = expected_is_plus(nid)
        got_plus = bool(n.get("is_plus"))
        if got_plus != exp_plus:
            fail("us_kg_plus_wap_clean", nid, f"is_plus={got_plus}, expected {exp_plus}")
        if got_plus:
            plus_count += 1
            if n.get("cluster_type") == "widely applicable prerequisite":
                fail("us_kg_plus_wap_clean", nid, "(+) STEM node mislabelled 'widely applicable prerequisite'")
        if n.get("description", "").startswith("(+)"):
            fail("us_kg_plus_wap_clean", nid, "Stray '(+)' prefix left in description")
        if n.get("grade") == "HS":
            has_courses = bool(n.get("hs_courses_traditional") or n.get("hs_courses_integrated"))
            if got_plus and has_courses:
                fail("us_kg_plus_wap_clean", nid, "(+) node should not carry required core IM courses")
            if not got_plus and not has_courses:
                fail("us_kg_plus_wap_clean", nid, "Core non-(+) HS node missing IM course tags")
    if plus_count != 55:
        fail("us_kg_plus_wap_clean", "*", f"Expected 55 is_plus nodes, found {plus_count}")

    # 9. us_kg_k8_course_clean
    for nid, n in sorted(nodes.items()):
        if n.get("grade") != "HS":
            if n.get("hs_courses_traditional") or n.get("hs_courses_integrated"):
                fail(
                    "us_kg_k8_course_clean",
                    nid,
                    f"K-8 node carries HS course tags: trad={n.get('hs_courses_traditional')} int={n.get('hs_courses_integrated')}",
                )

    # 10. us_kg_rigor_modeling
    for nid, n in sorted(nodes.items()):
        for asp in n.get("aspects", []):
            if asp not in CANONICAL_ASPECTS:
                fail("us_kg_rigor_modeling", nid, f"Non-canonical aspect value: {asp!r}")
        if n.get("domain") in MODELING_DOMAINS and not n.get("modeling"):
            fail("us_kg_rigor_modeling", nid, f"Node in 100%-Modeling domain {n.get('domain')} has modeling=False")
        low_desc = n.get("description", "").lower()
        if ("fluent" in low_desc or "fluency" in low_desc) and "Procedural Skill and Fluency" not in n.get("aspects", []):
            fail("us_kg_rigor_modeling", nid, "Fluency standard missing 'Procedural Skill and Fluency' aspect")
        if ("word problem" in low_desc or "real-world" in low_desc or "real world" in low_desc) and "Application" not in n.get("aspects", []):
            fail("us_kg_rigor_modeling", nid, "Word-problem/real-world standard missing 'Application' aspect")

    # 11. us_kg_lc_structured
    for nid, n in sorted(nodes.items()):
        lcs = n.get("learning_components", [])
        if not lcs:
            fail("us_kg_lc_structured", nid, "Node has 0 learning_components")
            continue
        indices = [lc.get("order_index") for lc in lcs]
        if indices != list(range(len(lcs))):
            fail("us_kg_lc_structured", nid, f"order_index not 0..{len(lcs)-1}: {indices[:10]}")
        for lc in lcs:
            if lc.get("assessable_mode") not in VALID_ASSESSABLE_MODES:
                fail("us_kg_lc_structured", nid, f"Invalid assessable_mode on LC {lc.get('id')}: {lc.get('assessable_mode')!r}")
            if n.get("grade") == "HS":
                if lc.get("course_stage") not in VALID_HS_COURSE_STAGES:
                    fail("us_kg_lc_structured", nid, f"Invalid HS course_stage on LC {lc.get('id')}: {lc.get('course_stage')!r}")
                if nid == "A-CED.A.1" and "trigonometric" in lc.get("description", "").lower():
                    if "G-SRT.C.8" not in lc.get("component_prerequisites", []):
                        fail("us_kg_lc_structured", nid, f"Trig LC {lc.get('id')} missing G-SRT.C.8 component_prerequisite")

    # 12. us_kg_rebuild_idempotent
    if check_idempotence:
        if not raw_kg_path.exists():
            fail("us_kg_rebuild_idempotent", "*", f"Missing raw snapshot: {raw_kg_path}")
        else:
            from scripts.rebuild_us_math_kg import build_us_math_kg

            raw_data = json.loads(raw_kg_path.read_text(encoding="utf-8"))
            rebuilt = build_us_math_kg(raw_data)
            if rebuilt != kg_data:
                fail("us_kg_rebuild_idempotent", "*", "data/us/us_math_kg_v1.json drifted from scripts/rebuild_us_math_kg.py output")

    return violations


def main() -> int:
    kg_data = json.loads(US_KG_PATH.read_text(encoding="utf-8"))
    violations = validate_us_kg(kg_data)
    if violations:
        by_gate = Counter(v["gate"] for v in violations)
        print(f"US Math KG VALIDATION FAILED: {len(violations)} violations across {len(by_gate)} gates")
        for gate, cnt in sorted(by_gate.items()):
            print(f"  {gate}: {cnt}")
        for v in violations[:25]:
            print(f"    [{v['gate']}] {v['node_id']}: {v['detail']}")
        return 1
    summary = kg_data.get("_metadata", {}).get("summary", {})
    print(
        f"US Math KG VALIDATION PASSED (12/12 gates, 0 violations) — "
        f"nodes={summary.get('total_nodes')}, edges={summary.get('edges_total')}, "
        f"hasse={summary.get('edges_builds_towards_hasse')}, wcc={summary.get('wcc_count')}, "
        f"is_plus={summary.get('is_plus_nodes')}, modeling={summary.get('modeling_nodes')}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
