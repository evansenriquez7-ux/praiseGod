"""
rebuild_us_math_kg.py

Deterministically builds data/us/us_math_kg_v1.json from the immutable upstream
snapshot data/us/us_math_kg_raw_v1.json (Achieve the Core + Learning Commons v1.17.0).

Run:
    .venv/bin/python scripts/rebuild_us_math_kg.py
"""

from __future__ import annotations

import copy
import json
import re
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_KG_PATH = REPO_ROOT / "data" / "us" / "us_math_kg_raw_v1.json"
OUT_KG_PATH = REPO_ROOT / "data" / "us" / "us_math_kg_v1.json"

# Official CCSSM (+) STEM-extension standards (48 roots -> 55 nodes with sub-standards)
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

# Official 100%-Modeling CCSSM domains (★)
MODELING_DOMAINS: frozenset[str] = frozenset({
    "N-Q", "A-CED", "F-LE", "G-MG", "S-ID", "S-IC", "S-MD",
})

EXTRA_MODELING_PREFIXES: tuple[str, ...] = (
    "G-SRT.C.8",
    "S-CP.",
)

# Spurious IM v.360 Integrated Math 1 readiness leaks on HS Geometry/IM2 standards
HS_INTEGRATED_COURSE_FIXES: dict[str, list[str]] = {
    "G-SRT.A.3": ["Integrated Math 2"],
    "G-GMD.A.3": ["Integrated Math 2", "Integrated Math 3"],
    "G-GPE.A.1": ["Integrated Math 2", "Integrated Math 3"],
}

CANONICAL_ASPECT_ORDER: tuple[str, ...] = (
    "Conceptual Understanding",
    "Procedural Skill and Fluency",
    "Application",
)

EXPLICIT_APPLICATION_NODES: frozenset[str] = frozenset({
    "2.MD.B.5", "2.MD.C.8", "3.MD.A.1", "3.MD.A.2",
    "4.MD.A.2", "4.OA.A.2", "5.NF.A.2", "7.EE.B.4a", "7.EE.B.4b",
})

# Inverted upstream builds_towards edge to remove
REMOVED_BT_EDGES: frozenset[tuple[str, str]] = frozenset({
    ("G-SRT.A.1", "G-CO.A.5"),
})

# Curated builds_towards edges closing islands, false roots, dead ends, and HS gaps
CURATED_BT_EDGES: tuple[tuple[str, str], ...] = (
    # Time, Counting, Money, Line Plots, Graphs, Irrationals, Pythagorean
    ("K.CC.A.1", "1.MD.B.3"), ("K.CC.A.3", "1.MD.B.3"), ("2.MD.C.7", "3.MD.A.1"), ("3.MD.A.1", "4.MD.A.2"),
    ("K.CC.A.1", "K.CC.A.2"), ("K.CC.A.2", "1.OA.C.5"), ("K.CC.A.2", "1.NBT.A.1"),
    ("K.CC.A.1", "K.CC.A.3"), ("K.CC.B.4a", "K.CC.A.3"), ("K.CC.A.3", "K.CC.B.5"), ("K.CC.A.3", "K.CC.C.7"), ("K.CC.A.3", "1.NBT.A.1"),
    ("1.NBT.A.1", "2.MD.C.8"), ("2.NBT.A.2", "2.MD.C.8"), ("2.NBT.B.5", "2.MD.C.8"), ("2.MD.C.8", "4.MD.A.2"),
    ("2.MD.A.1", "2.MD.D.9"), ("2.MD.D.9", "3.MD.B.4"), ("3.NF.A.2", "3.MD.B.4"),
    ("2.MD.D.10", "3.MD.B.3"), ("3.OA.A.3", "3.MD.B.3"), ("3.MD.B.3", "6.SP.B.4"),
    ("8.NS.A.1", "8.NS.A.2"), ("8.EE.A.2", "8.NS.A.2"), ("8.NS.A.2", "N-RN.B.3"),
    ("8.EE.A.2", "8.G.B.7"), ("8.G.B.6", "8.G.B.7"),
    # Remaining G1-8 False Roots
    ("K.OA.A.1", "1.OA.D.7"), ("K.OA.A.3", "1.OA.D.7"),
    ("1.G.A.2", "2.G.A.2"),
    ("1.MD.A.2", "2.MD.B.6"), ("1.NBT.A.1", "2.MD.B.6"),
    ("1.NBT.A.1", "2.NBT.A.2"),
    ("2.MD.A.1", "3.MD.A.2"), ("2.MD.B.5", "3.MD.A.2"),
    ("3.OA.A.1", "3.OA.A.4"), ("3.OA.A.2", "3.OA.A.4"),
    ("3.OA.A.1", "3.OA.B.6"), ("3.OA.A.2", "3.OA.B.6"),
    ("3.G.A.1", "4.MD.C.5"), ("4.G.A.1", "4.MD.C.5"),
    ("4.NF.C.5", "4.NF.C.6"), ("4.NBT.A.1", "4.NF.C.6"),
    ("4.NF.B.4a", "4.NF.B.4c"), ("4.NF.B.4b", "4.NF.B.4c"),
    ("3.OA.D.8", "5.OA.A.1"), ("4.OA.A.3", "5.OA.A.1"),
    ("3.NF.A.2", "6.NS.C.5"), ("4.MD.A.2", "6.NS.C.5"),
    ("6.EE.A.2", "7.EE.A.2"), ("6.EE.A.3", "7.EE.A.2"),
    ("4.G.A.1", "7.G.A.2"), ("4.G.A.2", "7.G.A.2"), ("4.MD.C.6", "7.G.A.2"),
    ("6.G.A.4", "7.G.A.3"),
    ("4.NF.C.6", "7.SP.C.5"), ("6.RP.A.1", "7.SP.C.5"), ("6.RP.A.3c", "7.SP.C.5"),
    ("6.RP.A.3c", "8.SP.A.4"), ("6.SP.B.5", "8.SP.A.4"),
    # K-7 Dead-End Sinks (2.NBT.B.7 -> 2.NBT.B.6 already exists; route 2.NBT.B.6 -> 3.NBT.A.2)
    ("K.CC.B.5", "1.OA.A.1"), ("K.CC.B.5", "1.NBT.A.1"),
    ("1.NBT.B.3", "2.NBT.A.4"), ("2.NBT.A.4", "4.NBT.A.2"), ("2.NBT.A.3", "4.NBT.A.2"),
    ("2.NBT.B.5", "2.NBT.B.6"), ("2.NBT.B.5", "2.NBT.B.7"), ("2.NBT.B.5", "3.NBT.A.2"),
    ("2.NBT.B.6", "3.NBT.A.2"), ("2.NBT.B.9", "3.NBT.A.2"),
    ("2.MD.B.5", "3.MD.D.8"),
    ("3.G.A.2", "3.MD.C.6"), ("3.G.A.2", "4.NF.A.1"),
    ("4.G.A.3", "8.G.A.1"), ("4.MD.C.6", "4.MD.C.7"),
    ("5.G.B.4", "G-CO.C.11"), ("5.MD.A.1", "6.RP.A.3d"), ("5.NBT.A.4", "6.NS.B.3"), ("5.NBT.A.4", "N-Q.A.3"),
    ("6.EE.C.9", "7.RP.A.2"), ("6.EE.C.9", "8.F.A.1"),
    # Sub-Standard Sibling Chains, Roots, & Sinks
    ("K.CC.B.4b", "K.CC.B.4c"),
    ("3.NF.A.3a", "3.NF.A.3b"), ("3.NF.A.3a", "3.NF.A.3d"),
    ("4.MD.C.5a", "4.MD.C.5b"),
    ("5.MD.C.3a", "5.MD.C.3b"),
    ("5.NF.B.4a", "5.NF.B.4b"),
    ("7.NS.A.1a", "7.NS.A.1b"),
    ("6.NS.A.1", "7.NS.A.2b"), ("7.NS.A.2a", "7.NS.A.2b"), ("7.NS.A.2a", "7.NS.A.2c"), ("7.NS.A.2b", "7.NS.A.2c"),
    ("7.EE.B.4a", "8.EE.C.7a"), ("8.EE.C.7a", "8.EE.C.7b"),
    ("F-IF.A.2", "F-BF.A.1c"), ("F-BF.A.1a", "F-BF.A.1c"),
    ("8.SP.A.1", "S-ID.B.6a"), ("8.SP.A.2", "S-ID.B.6a"), ("F-IF.B.4", "S-ID.B.6a"),
    ("3.MD.C.7d", "4.MD.A.3"), ("3.MD.C.7d", "6.G.A.1"),
    ("5.MD.C.5c", "6.G.A.2"), ("5.MD.C.5c", "7.G.B.6"),
    ("6.NS.C.7d", "7.NS.A.1b"), ("6.NS.C.7d", "7.NS.A.1c"),
    ("F-LE.A.1a", "F-LE.A.1b"), ("F-LE.A.1a", "F-LE.A.1c"),
    # Core HS, Vectors/Matrices (N-VM, A-REI.C.8-9), & Decision Theory (S-MD)
    ("8.G.A.1", "G-CO.A.5"), ("8.G.A.3", "G-CO.A.5"), ("G-CO.A.4", "G-CO.A.5"), ("G-CO.A.5", "G-SRT.A.2"),
    ("F-LE.A.1", "F-LE.A.4"), ("F-LE.A.2", "F-LE.A.4"), ("F-BF.B.4", "F-LE.A.4"), ("N-RN.A.2", "F-LE.A.4"),
    ("8.EE.A.2", "F-IF.C.7b"),
    ("A-APR.A.1", "F-IF.C.7c"), ("A-APR.B.3", "F-IF.C.7c"),
    ("A-APR.B.3", "F-IF.C.7d"), ("A-APR.D.6", "F-IF.C.7d"),
    ("F-LE.A.1", "F-IF.C.7e"), ("F-BF.B.5", "F-IF.C.7e"), ("F-TF.A.2", "F-IF.C.7e"),
    ("A-APR.A.1", "A-APR.D.6"),
    ("F-TF.A.2", "N-CN.B.4"), ("G-SRT.C.8", "N-CN.B.4"),
    ("7.SP.C.5", "S-CP.A.5"), ("S-CP.A.2", "S-CP.A.5"), ("S-CP.A.3", "S-CP.A.5"),
    ("5.NBT.A.4", "N-Q.A.2"), ("6.RP.A.3d", "N-Q.A.2"), ("6.RP.A.3d", "N-Q.A.3"),
    ("8.G.B.7", "N-VM.A.1"), ("G-SRT.C.8", "N-VM.A.1"), ("G-CO.A.5", "N-VM.A.1"),
    ("N-VM.A.1", "N-VM.A.2"), ("N-VM.A.2", "N-VM.A.3"), ("N-VM.A.2", "N-VM.B.4"), ("N-VM.A.2", "N-VM.B.5"),
    ("A-REI.C.6", "N-VM.C.6"), ("N-VM.C.6", "N-VM.C.7"), ("N-VM.C.7", "N-VM.C.8"),
    ("N-VM.C.8", "N-VM.C.9"), ("N-VM.C.8", "N-VM.C.10"),
    ("N-VM.B.4", "N-VM.C.11"), ("N-VM.C.8", "N-VM.C.11"),
    ("N-VM.C.11", "N-VM.C.12"), ("G-CO.A.2", "N-VM.C.12"), ("G-CO.A.5", "N-VM.C.12"),
    ("A-REI.C.6", "A-REI.C.8"), ("N-VM.C.8", "A-REI.C.8"), ("N-VM.C.11", "A-REI.C.8"),
    ("A-REI.C.8", "A-REI.C.9"), ("N-VM.C.10", "A-REI.C.9"),
    ("S-CP.A.1", "S-MD.A.1"), ("S-ID.A.2", "S-MD.A.1"),
    ("S-MD.A.1", "S-MD.A.2"), ("S-MD.A.2", "S-MD.A.3"), ("S-MD.A.2", "S-MD.A.4"),
    ("7.SP.C.7", "S-MD.A.3"), ("7.SP.C.8", "S-MD.A.4"),
    ("S-MD.A.3", "S-MD.B.5"), ("S-MD.A.4", "S-MD.B.5"),
    ("S-MD.B.5", "S-MD.B.6"), ("S-MD.B.5", "S-MD.B.7"),
)

# Later-course spiral prerequisites on multi-course HS standards
EXTENSION_BT_EDGES: frozenset[tuple[str, str]] = frozenset({
    ("F-LE.A.4", "A-CED.A.1"),
    ("A-REI.B.4b", "A-CED.A.1"),
    ("F-IF.C.7c", "F-BF.B.3"),
    ("F-IF.C.7d", "F-BF.B.3"),
    ("A-REI.A.2", "F-BF.B.4"),
    ("G-GPE.A.1", "A-REI.C.7"),
    ("N-RN.A.2", "A-SSE.B.3c"),
    ("N-RN.A.2", "F-IF.C.8b"),
    ("F-TF.A.2", "F-TF.C.8"),
    ("F-TF.A.2", "F-IF.C.7e"),
    ("F-BF.B.5", "F-IF.C.7e"),
    ("G-GPE.A.1", "G-GPE.B.4"),
    ("G-SRT.A.3", "G-SRT.B.5"),
})

TRAD_COURSE_RANK: dict[str, int] = {
    "Algebra 1": 1,
    "Geometry": 2,
    "Algebra 2": 3,
    "Plus": 4,
}

CLASSROOM_OBSERVATIONAL_PATTERNS: tuple[str, ...] = (
    "with sounds",
    "with fingers",
    "with mental images",
    "acting out",
    "verbal explanations",
    "tracing paper",
    "compass and straightedge",
    "paper folding",
    "reflective devices",
)


def is_plus_node(nid: str) -> bool:
    return nid in PLUS_ROOTS or (len(nid) > 1 and nid[:-1] in PLUS_ROOTS and nid[-1].isalpha())


def _classify_lc_assessable_mode(desc: str) -> str:
    low = desc.lower()
    if any(pat in low for pat in CLASSROOM_OBSERVATIONAL_PATTERNS):
        return "classroom_observational"
    return "digital"


def _classify_lc_ped_tier(desc: str) -> int:
    low = desc.lower().strip()
    # Tier 2: application / synthesis / proof / multi-transformation
    if any(
        kw in low
        for kw in (
            "word problem",
            "contextual",
            "real-world",
            "real world",
            "prove ",
            "derive ",
            "justify",
            "combination of multiple",
            "multi-step",
            "multistep",
        )
    ):
        return 2
    # Tier 0: concrete / conceptual recognition & representation
    if any(
        low.startswith(prefix)
        for prefix in (
            "understand ",
            "recognize ",
            "identify ",
            "represent ",
            "model ",
            "describe ",
            "interpret ",
            "know ",
            "distinguish ",
            "define ",
            "explain ",
        )
    ):
        return 0
    # Tier 1: core procedural / computational / graphing / solving
    return 1


def _classify_hs_lc_course_stage(nid: str, node: dict[str, Any], desc: str) -> str:
    if node.get("is_plus"):
        return "Plus"
    trad = node.get("hs_courses_traditional", [])
    if len(trad) == 1:
        return trad[0]
    earliest = min(trad, key=lambda c: TRAD_COURSE_RANK.get(c, 99)) if trad else "Plus"
    low = desc.lower()
    if "trigonometric" in low or "sin(" in low or "cos(" in low or "tan(" in low:
        return "Geometry" if "Geometry" in trad or nid == "A-CED.A.1" else "Algebra 2"
    if any(
        kw in low
        for kw in (
            "rational ",
            "radical ",
            "square root",
            "cube root",
            "cubic ",
            "polynomial ",
            "logarithm",
            "inverse variation",
            "complex ",
            "extraneous",
        )
    ):
        return "Algebra 2" if "Algebra 2" in trad else earliest
    if "circle" in low and "Geometry" in trad:
        return "Geometry"
    return earliest


def _compute_transitive_bt(bt_pairs: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """Return exact subset of bt_pairs reachable via a >=2-hop path in bt_pairs."""
    adj: dict[str, list[str]] = defaultdict(list)
    for s, t in bt_pairs:
        adj[s].append(t)

    transitive: set[tuple[str, str]] = set()
    for s, t in bt_pairs:
        q = deque(nxt for nxt in adj[s] if nxt != t)
        vis = set(q)
        found = False
        while q:
            u = q.popleft()
            if u == t:
                found = True
                break
            for v in adj[u]:
                if v not in vis:
                    vis.add(v)
                    q.append(v)
        if found:
            transitive.add((s, t))
    return transitive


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


def _count_wccs(node_ids: list[str], edge_pairs: set[tuple[str, str]]) -> int:
    undir: dict[str, set[str]] = defaultdict(set)
    for s, t in edge_pairs:
        undir[s].add(t)
        undir[t].add(s)
    vis: set[str] = set()
    count = 0
    for nid in node_ids:
        if nid not in vis:
            count += 1
            q = deque([nid])
            vis.add(nid)
            while q:
                u = q.popleft()
                for v in undir[u]:
                    if v not in vis:
                        vis.add(v)
                        q.append(v)
    return count


def build_us_math_kg(raw_data: dict[str, Any]) -> dict[str, Any]:
    """Deterministically curate and normalize the US Math KG from raw upstream data."""
    data = copy.deepcopy(raw_data)
    raw_nodes: dict[str, dict[str, Any]] = data["nodes"]
    raw_edges: list[dict[str, Any]] = data["edges"]

    # 1. Node metadata transformations
    nodes_out: dict[str, dict[str, Any]] = {}
    for nid in sorted(raw_nodes.keys()):
        node = raw_nodes[nid]

        # Restore corrupted Unicode U+FFFD -> □
        desc = node.get("description", "")
        desc = re.sub(r"\ufffd+", "□", desc)

        # is_plus & (+) stripping
        plus = is_plus_node(nid)
        desc = re.sub(r"^\(\+\)\s*", "", desc)
        node["description"] = desc
        node["is_plus"] = plus

        # Reclassify (+) nodes mislabelled as widely applicable prerequisite
        if plus and node.get("cluster_type") == "widely applicable prerequisite":
            node["cluster_type"] = "none"

        # Course-tag isolation on K-8 and IM1 readiness leak fixes on HS
        if node.get("grade") != "HS":
            trad = list(node.get("hs_courses_traditional", []))
            integ = list(node.get("hs_courses_integrated", []))
            if trad or integ:
                node["hs_readiness_courses"] = {
                    "traditional": trad,
                    "integrated": integ,
                }
            else:
                node["hs_readiness_courses"] = {}
            node["hs_courses_traditional"] = []
            node["hs_courses_integrated"] = []
        else:
            node["hs_readiness_courses"] = {}
            if nid in HS_INTEGRATED_COURSE_FIXES:
                node["hs_courses_integrated"] = list(HS_INTEGRATED_COURSE_FIXES[nid])

        # Modeling (★) tagging
        is_mod = bool(node.get("modeling", False))
        if node.get("domain") in MODELING_DOMAINS:
            is_mod = True
        if any(nid == pref or nid.startswith(pref) for pref in EXTRA_MODELING_PREFIXES):
            is_mod = True
        node["modeling"] = is_mod

        # Normalize aspects casing & backfill fluency/application/conceptual gaps
        aspects_set: set[str] = set()
        for asp in node.get("aspects", []):
            if asp == "conceptual understanding":
                aspects_set.add("Conceptual Understanding")
            else:
                aspects_set.add(asp)

        low_desc = desc.lower()
        if nid == "1.OA.C.6" or "fluent" in low_desc or "fluency" in low_desc:
            aspects_set.add("Procedural Skill and Fluency")
        if (
            nid in EXPLICIT_APPLICATION_NODES
            or "word problem" in low_desc
            or "real-world" in low_desc
            or "real world" in low_desc
        ):
            aspects_set.add("Application")
        if not aspects_set and desc.startswith(("Understand ", "Recognize ", "Explain ")):
            aspects_set.add("Conceptual Understanding")

        node["aspects"] = [a for a in CANONICAL_ASPECT_ORDER if a in aspects_set]

        # Structure learning_components deterministically
        lcs_structured = []
        for lc in node.get("learning_components", []):
            lc_desc = re.sub(r"\ufffd+", "□", lc.get("description", ""))
            lc_entry: dict[str, Any] = {
                "id": lc["id"],
                "description": lc_desc,
                "examples": list(lc.get("examples", [])),
                "assessable_mode": _classify_lc_assessable_mode(lc_desc),
            }
            if node.get("grade") == "HS":
                cstage = _classify_hs_lc_course_stage(nid, node, lc_desc)
                lc_entry["course_stage"] = cstage
                if nid == "A-CED.A.1" and "trigonometric" in lc_desc.lower():
                    lc_entry["component_prerequisites"] = ["G-SRT.C.8"]
            lcs_structured.append(lc_entry)

        lcs_structured.sort(
            key=lambda lc: (
                TRAD_COURSE_RANK.get(lc.get("course_stage", ""), 0),
                _classify_lc_ped_tier(lc["description"]),
                lc["description"].lower(),
                lc["id"],
            )
        )
        for idx, lc in enumerate(lcs_structured):
            lc["order_index"] = idx
        node["learning_components"] = lcs_structured

        nodes_out[nid] = node

    # Propagate modeling=True from modeling=True parent standards to their sub-standards
    for nid, node in nodes_out.items():
        if node.get("level") == "Sub-standard":
            parent_id = node.get("parent")
            if parent_id in nodes_out and nodes_out[parent_id].get("modeling"):
                node["modeling"] = True

    # 2. Edge transformations
    upstream_bt: set[tuple[str, str]] = set()
    po_pairs: set[tuple[str, str]] = set()
    rel_pairs: set[tuple[str, str]] = set()
    for e in raw_edges:
        s, t, r = e["source"], e["target"], e["relation"]
        if r == "builds_towards":
            if (s, t) not in REMOVED_BT_EDGES:
                upstream_bt.add((s, t))
        elif r == "part_of":
            po_pairs.add((s, t))
        elif r == "relates_to":
            rel_pairs.add((s, t))

    curated_bt_set: set[tuple[str, str]] = set()
    for s, t in CURATED_BT_EDGES:
        if s not in nodes_out or t not in nodes_out:
            raise ValueError(f"Curated edge references unknown node: {s} -> {t}")
        if (s, t) not in upstream_bt:
            curated_bt_set.add((s, t))

    all_bt = upstream_bt | curated_bt_set
    transitive_bt = _compute_transitive_bt(all_bt)

    edges_out: list[dict[str, Any]] = []
    for s, t in sorted(all_bt):
        edges_out.append({
            "source": s,
            "target": t,
            "relation": "builds_towards",
            "stage": "extension" if (s, t) in EXTENSION_BT_EDGES else "entry",
            "is_transitive": (s, t) in transitive_bt,
            "provenance": "ccmed_curated" if (s, t) in curated_bt_set else "upstream_v1",
        })
    for s, t in sorted(po_pairs):
        edges_out.append({
            "source": s,
            "target": t,
            "relation": "part_of",
            "provenance": "upstream_v1",
        })
    for s, t in sorted(rel_pairs):
        edges_out.append({
            "source": s,
            "target": t,
            "relation": "relates_to",
            "provenance": "upstream_v1",
        })

    # Sort deterministically by (relation, source, target)
    edges_out.sort(key=lambda e: (e["relation"], e["source"], e["target"]))

    # 3. Recompute metadata summary
    all_node_ids = list(nodes_out.keys())
    bt_cycles = _find_cycles(all_node_ids, all_bt)
    bt_po_cycles = _find_cycles(all_node_ids, all_bt | po_pairs)
    wcc_count = _count_wccs(all_node_ids, all_bt | po_pairs)

    connected_nodes: set[str] = set()
    for e in edges_out:
        connected_nodes.add(e["source"])
        connected_nodes.add(e["target"])
    orphan_ids = sorted(set(all_node_ids) - connected_nodes)

    sub_with_bt = {
        nid
        for nid, n in nodes_out.items()
        if n.get("level") == "Sub-standard"
        and any(s == nid or t == nid for s, t in all_bt)
    }
    unique_lc_ids = {lc["id"] for n in nodes_out.values() for lc in n["learning_components"]}
    total_lc_links = sum(len(n["learning_components"]) for n in nodes_out.values())

    grade_order = {"K": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "HS": 9}
    grade_regressions = sum(
        1 for s, t in all_bt if grade_order[nodes_out[s]["grade"]] > grade_order[nodes_out[t]["grade"]]
    )

    metadata = copy.deepcopy(data.get("_metadata", {}))
    metadata["description"] = (
        "Unified US CCSS Math Knowledge Graph combining Achieve the Core + Learning Commons KG v1.17.0 "
        "with CCMED conceptual curation, multi-course HS staging, and Hasse cover tagging"
    )
    metadata["built_by"] = "scripts/rebuild_us_math_kg.py"
    metadata["summary"] = {
        "total_nodes": len(nodes_out),
        "standards": sum(1 for n in nodes_out.values() if n["level"] == "Standard"),
        "sub_standards": sum(1 for n in nodes_out.values() if n["level"] == "Sub-standard"),
        "is_plus_nodes": sum(1 for n in nodes_out.values() if n["is_plus"]),
        "modeling_nodes": sum(1 for n in nodes_out.values() if n["modeling"]),
        "lc_enrichment_match_pct": 100.0,
        "edges_builds_towards": len(all_bt),
        "edges_builds_towards_hasse": len(all_bt) - len(transitive_bt),
        "edges_builds_towards_transitive": len(transitive_bt),
        "edges_builds_towards_extension": sum(1 for e in edges_out if e.get("stage") == "extension"),
        "edges_builds_towards_curated": len(curated_bt_set),
        "edges_part_of": len(po_pairs),
        "edges_relates_to": len(rel_pairs),
        "edges_total": len(edges_out),
        "sub_standards_with_builds_towards": len(sub_with_bt),
        "dag_builds_towards_valid": len(bt_cycles) == 0,
        "dag_builds_towards_cycles": bt_cycles,
        "dag_with_part_of_valid": len(bt_po_cycles) == 0,
        "dag_with_part_of_cycles": bt_po_cycles,
        "wcc_count": wcc_count,
        "grade_regressions": grade_regressions,
        "self_loops": sum(1 for e in edges_out if e["source"] == e["target"]),
        "orphans_zero_edges": len(orphan_ids),
        "orphan_ids": orphan_ids,
        "unique_learning_components": len(unique_lc_ids),
        "total_learning_component_links": total_lc_links,
        "nodes_with_learning_components": sum(1 for n in nodes_out.values() if n["learning_components"]),
        "hs_nodes_with_im_traditional_course": sum(
            1 for n in nodes_out.values() if n["grade"] == "HS" and n["hs_courses_traditional"]
        ),
        "hs_nodes_with_im_integrated_course": sum(
            1 for n in nodes_out.values() if n["grade"] == "HS" and n["hs_courses_integrated"]
        ),
    }

    output = {
        "_metadata": metadata,
        "nodes": nodes_out,
        "edges": edges_out,
    }

    serialized = json.dumps(output, indent=2, ensure_ascii=False, sort_keys=False)
    if "\ufffd" in serialized:
        raise ValueError("Corrupted U+FFFD replacement character detected in rebuilt US Math KG.")

    return output


def rebuild(raw_path: Path = RAW_KG_PATH, out_path: Path = OUT_KG_PATH) -> dict[str, Any]:
    raw_data = json.loads(raw_path.read_text(encoding="utf-8"))
    rebuilt = build_us_math_kg(raw_data)
    out_path.write_text(
        json.dumps(rebuilt, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    summary = rebuilt["_metadata"]["summary"]
    print(
        f"Rebuilt US Math KG -> {out_path}\n"
        f"  nodes={summary['total_nodes']} (standards={summary['standards']}, sub_standards={summary['sub_standards']}, is_plus={summary['is_plus_nodes']}, modeling={summary['modeling_nodes']})\n"
        f"  edges={summary['edges_total']} (builds_towards={summary['edges_builds_towards']} [hasse={summary['edges_builds_towards_hasse']}, transitive={summary['edges_builds_towards_transitive']}, extension={summary['edges_builds_towards_extension']}, curated={summary['edges_builds_towards_curated']}], part_of={summary['edges_part_of']}, relates_to={summary['edges_relates_to']})\n"
        f"  wcc_count={summary['wcc_count']} orphans={summary['orphans_zero_edges']} cycles={len(summary['dag_builds_towards_cycles'])} grade_regressions={summary['grade_regressions']}"
    )
    return rebuilt


if __name__ == "__main__":
    rebuild()
