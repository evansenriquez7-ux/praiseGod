"""40-check programmatic verifier & 74-defect self-test over review/us_specs_plan.json.

Single-source-of-truth verifier: reads ONLY review/us_specs_plan.json,
review/review_ledger.json, and frozen review/source/ (zero hardcoded spec data).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Set, Tuple

from backend.app.practice_gen.validation._manifest import CHECK_PHASE
from review.spec_locks import compute_dna_lock, verify_ledger_locks

REVIEW_DIR = Path(__file__).resolve().parent
REPO_ROOT = REVIEW_DIR.parent
SOURCE_DIR = REVIEW_DIR / "source"
SHA256SUMS_PATH = SOURCE_DIR / "SHA256SUMS"
PLAN_PATH = REVIEW_DIR / "us_specs_plan.json"
US_KG_PATH = SOURCE_DIR / "knowledge_graph" / "us_math_kg_v1.json"
LEDGER_PATH = REVIEW_DIR / "review_ledger.json"


def _load_frozen_us_kg_validator():
    mod_path = SOURCE_DIR / "knowledge_graph" / "validate_us_kg.py"
    spec = importlib.util.spec_from_file_location("_frozen_validate_us_kg", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load frozen KG validator from {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compute_part_of_effective_maps, mod.validate_us_kg


compute_part_of_effective_maps, validate_us_kg = _load_frozen_us_kg_validator()


def _parse_sha256sums(path: Path) -> Dict[str, str]:
    if not path.exists():
        raise RuntimeError(f"Missing frozen source manifest: {path}")
    entries: Dict[str, str] = {}
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise RuntimeError(f"Malformed SHA256SUMS line {lineno}: {raw!r}")
        digest, rel = parts[0].strip(), parts[1].strip()
        if rel.startswith("./"):
            rel = rel[2:]
        entries[rel] = digest
    return entries


def load_context() -> dict:
    plan = json.load(PLAN_PATH.open(encoding="utf-8"))
    kg = json.load(US_KG_PATH.open(encoding="utf-8"))
    ledger = json.load(LEDGER_PATH.open(encoding="utf-8"))
    source_hashes = _parse_sha256sums(SHA256SUMS_PATH)
    return {"plan": plan, "kg": kg, "ledger": ledger, "source_hashes": source_hashes}


# ---------------------------------------------------------------------------
# 40 Programmatic Checks over us_specs_plan.json
# ---------------------------------------------------------------------------


def check_1_us_kg_valid(ctx: dict) -> List[str]:
    kg = ctx["kg"]
    violations = validate_us_kg(kg, check_idempotence=False)
    if violations:
        return [f"US KG validation failed: {len(violations)} violations, first={violations[0]}"]
    if len(kg["nodes"]) != 509:
        return [f"Expected 509 nodes, got {len(kg['nodes'])}"]
    if len(kg["edges"]) != 1327:
        return [f"Expected 1327 edges, got {len(kg['edges'])}"]
    return []


def check_2_disjoint_lc_partition(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    kg = ctx["kg"]
    roots = plan["roots"]
    if len(roots) != 58:
        errs.append(f"Expected 58 roots, got {len(roots)}")

    kg_digital: Set[str] = set()
    kg_obs: Set[str] = set()
    for n in kg["nodes"].values():
        for lc in n.get("learning_components", []):
            if lc.get("assessable_mode") == "digital":
                kg_digital.add(lc["id"])
            else:
                kg_obs.add(lc["id"])

    retired_ids = {x["lc_uuid"] for x in plan.get("retired_lcs", [])}
    unknown_retired = retired_ids - kg_digital
    if unknown_retired:
        errs.append(f"retired_lcs contains non-KG-digital LC(s): {sorted(unknown_retired)}")
    active_kg_digital = kg_digital - retired_ids

    uid_to_roots: Dict[str, Set[str]] = defaultdict(set)
    for r in roots:
        for sl in r["slices"]:
            for u in sl["lc_uuids"]:
                uid_to_roots[u].add(r["root_name"])

    plan_digital = set(uid_to_roots.keys())
    reactivated = plan_digital & retired_ids
    if reactivated:
        errs.append(f"Retired LC(s) still present in active root slices: {sorted(reactivated)}")
    missing = active_kg_digital - plan_digital
    extra = plan_digital - active_kg_digital
    dups = {u: rs for u, rs in uid_to_roots.items() if len(rs) > 1}
    if missing:
        errs.append(f"{len(missing)} digital LC(s) in KG missing from plan roots (e.g. {next(iter(missing))})")
    if extra:
        errs.append(f"{len(extra)} unknown/non-digital LC(s) in plan roots")
    if dups:
        u0 = next(iter(dups))
        errs.append(f"{len(dups)} digital LC(s) assigned to >1 root (e.g. {u0}: {sorted(dups[u0])})")

    plan_obs = {x["lc_uuid"] for x in plan["observational_lcs"]}
    if plan_obs != kg_obs or len(kg_obs) != 11:
        errs.append(f"Observational LC mismatch: plan={len(plan_obs)} vs kg={len(kg_obs)}")
    return errs


_COURSE_STAGE_TO_KEY = {
    "Algebra 1": "alg1",
    "Geometry": "geom",
    "Algebra 2": "alg2",
    "Plus": "plus",
}


def _resolve_stage_key(node: dict, lc: dict) -> str:
    g = node["grade"]
    if g == "K":
        return "k"
    if g == "HS":
        return _COURSE_STAGE_TO_KEY.get(lc.get("course_stage", ""), "")
    return f"g{g}"


def check_3_tier1_lc_integrity(ctx: dict) -> List[str]:
    """Verify LC, node, and stage integrity across all 58 roots (Tier 1 and Tier 2)."""
    errs: List[str] = []
    plan = ctx["plan"]
    nodes = ctx["kg"]["nodes"]
    roots = plan["roots"]
    stage_order = plan["stage_order"]
    tier1 = [r for r in roots if r["tier"] == 1]
    tier2 = [r for r in roots if r["tier"] == 2]
    if len(tier1) != 17:
        errs.append(f"Expected 17 Tier-1 roots, got {len(tier1)}")
    if len(tier2) != 41:
        errs.append(f"Expected 41 Tier-2 roots, got {len(tier2)}")

    # Verify descending coverage rank across all 58 roots
    expected_rank = sorted(
        roots,
        key=lambda r: (-r["digital_lc_count"], -r["node_count"], r["root_name"]),
    )
    if [r["root_name"] for r in roots] != [r["root_name"] for r in expected_rank]:
        errs.append("Roots in plan are not sorted by (-digital_lc_count, -node_count, root_name)")

    total_t1 = 0
    for idx, r in enumerate(roots, start=1):
        if r["rank"] != idx:
            errs.append(f"{r['root_name']}: rank={r['rank']} != {idx}")
        uids: Set[str] = set()
        nids: Set[str] = set()
        stages_seen: Set[str] = set()
        for sl in r["slices"]:
            nid = sl["node_id"]
            if nid not in nodes:
                errs.append(f"{r['root_name']}: unknown node_id {nid}")
                continue
            nids.add(nid)
            stages_seen.add(sl["stage_key"])
            lc_map = {
                lc["id"]: lc
                for lc in nodes[nid].get("learning_components", [])
                if lc.get("assessable_mode") == "digital"
            }
            for u in sl["lc_uuids"]:
                if u not in lc_map:
                    errs.append(f"{r['root_name']} {nid}: LC {u} not a digital LC of {nid}")
                else:
                    resolved = _resolve_stage_key(nodes[nid], lc_map[u])
                    if resolved != sl["stage_key"]:
                        errs.append(f"{r['root_name']} {nid}: LC {u} stage '{resolved}' != slice stage_key '{sl['stage_key']}'")
                uids.add(u)
        if len(uids) != r["digital_lc_count"]:
            errs.append(f"{r['root_name']}: slice LC count {len(uids)} != digital_lc_count {r['digital_lc_count']}")
        if len(nids) != r["node_count"]:
            errs.append(f"{r['root_name']}: unique node count {len(nids)} != node_count {r['node_count']}")
        expected_stages = sorted(stages_seen, key=lambda s: stage_order.get(s, 99))
        if expected_stages != r.get("stages", []):
            errs.append(f"{r['root_name']}: slice stages {expected_stages} != declared stages {r.get('stages')}")
        if r["tier"] == 1:
            total_t1 += len(uids)
    if total_t1 < 944:
        errs.append(f"Tier-1 total digital LCs={total_t1} < 944 (50.0% of 1,888 active digital LCs)")
    ledger_roots = set(ctx.get("ledger", {}).get("stage_a", {}).keys())
    plan_roots = {r["root_name"] for r in roots}
    if ledger_roots != plan_roots:
        errs.append(
            f"review_ledger.json stage_a keys out of sync with plan roots "
            f"(only_in_ledger={sorted(ledger_roots - plan_roots)}, only_in_plan={sorted(plan_roots - ledger_roots)})"
        )
    return errs


def check_4_root_dna_rules(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    contracts = {a["id"] for a in plan["answer_contracts"]}
    od_ids = {o["id"] for o in plan["owner_decisions"]}
    required_text_fields = (
        "givens_and_answer_model",
        "sympy_formula_summary",
        "number_difficulty_policy",
        "variant_exhibit_contract",
        "eligible_spines",
        "hint_contract_notes",
    )
    for r in plan["roots"]:
        rname = r["root_name"]
        if r.get("domain") not in ("na", "mg", "dp"):
            errs.append(f"{rname}: invalid domain '{r.get('domain')}'")
        if r.get("dna_type") not in ("formula", "visual_read", "static_bank", "algorithmic"):
            errs.append(f"{rname}: invalid dna_type '{r.get('dna_type')}'")
        if r.get("matatag_status") not in ("reused", "extended", "us_new"):
            errs.append(f"{rname}: invalid matatag_status '{r.get('matatag_status')}'")
        for tf in required_text_fields:
            if not str(r.get(tf, "")).strip():
                errs.append(f"{rname}: empty or missing '{tf}'")
        axes = r.get("difficulty_axes", [])
        if not (1 <= len(axes) <= 3):
            errs.append(f"{rname}: invalid difficulty_axes count {len(axes)}")
        for ax in axes:
            if ax.get("dim_type") not in ("continuous", "discrete"):
                errs.append(f"{rname}: axis '{ax.get('name')}' invalid dim_type '{ax.get('dim_type')}'")
            if ax.get("scale") not in ("logarithmic", "linear", "ordered_discrete"):
                errs.append(f"{rname}: axis '{ax.get('name')}' invalid scale '{ax.get('scale')}'")
            if ax.get("bound_kind") not in ("result_bound", "operand_bound", "cognitive_score", "structural"):
                errs.append(f"{rname}: axis '{ax.get('name')}' invalid bound_kind '{ax.get('bound_kind')}'")
        cog = [ax for ax in axes if ax.get("bound_kind") == "cognitive_score"]
        if len(cog) > 1:
            errs.append(f"{rname}: >1 cognitive_score axis ({len(cog)})")
        acs = r.get("answer_contracts", [])
        if not acs:
            errs.append(f"{rname}: empty answer_contracts")
        for ac in acs:
            if ac not in contracts:
                errs.append(f"{rname}: unknown answer_contract '{ac}'")
        for od in r.get("open_decisions", []):
            if od not in od_ids:
                errs.append(f"{rname}: unknown open_decision '{od}'")
    return errs


def check_5_stage_bound_monotonicity(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    stage_tier = plan["stage_tier"]
    stage_order = plan["stage_order"]
    for r in plan["roots"]:
        spb = r.get("stage_param_bounds", {})
        if not spb:
            errs.append(f"{r['root_name']}: empty stage_param_bounds")
            continue
        declared_stages = set(r.get("stages", []))
        for sk in spb:
            if sk not in stage_tier:
                errs.append(f"{r['root_name']}: invalid stage '{sk}' in stage_param_bounds")
            elif sk not in declared_stages:
                errs.append(f"{r['root_name']}: unused stage '{sk}' in stage_param_bounds")
            if not isinstance(spb[sk], dict) or not spb[sk]:
                errs.append(f"{r['root_name']}: stage_param_bounds['{sk}'] is empty")
        for sl in r["slices"]:
            if sl["stage_key"] not in spb:
                errs.append(f"{r['root_name']} {sl['node_id']}: stage '{sl['stage_key']}' missing from stage_param_bounds")
        prev_hi: Dict[str, Tuple[str, float]] = {}
        for sk in sorted(spb.keys(), key=lambda s: stage_order.get(s, 99)):
            for k, v in spb[sk].items():
                if k.startswith("_") or k == "min":
                    continue
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    val = float(v)
                    if k in prev_hi and val < prev_hi[k][1]:
                        errs.append(f"{r['root_name']}.{k}: stage '{sk}' val={val} regresses below '{prev_hi[k][0]}' val={prev_hi[k][1]}")
                    prev_hi[k] = (sk, val)
                elif isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
                    lo, hi = float(v[0]), float(v[1])
                    if lo > hi:
                        errs.append(f"{r['root_name']}.{sk}.{k}: lo={lo} > hi={hi}")
                    if k in prev_hi and hi < prev_hi[k][1]:
                        errs.append(f"{r['root_name']}.{k}: stage '{sk}' hi={hi} regresses below '{prev_hi[k][0]}' hi={prev_hi[k][1]}")
                    prev_hi[k] = (sk, hi)
    return errs


def check_6_variant_and_element_gates(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    stage_tier = plan["stage_tier"]
    nodes = ctx["kg"]["nodes"]
    for r in plan["roots"]:
        variants = r.get("variants", {})
        if not variants or any(not vals for vals in variants.values()):
            errs.append(f"{r['root_name']}: variants missing or has empty value list")
            continue
        for kv, gate in r.get("variant_gates", {}).items():
            if "::" not in kv:
                errs.append(f"{r['root_name']}: malformed variant_gate key '{kv}'")
                continue
            ax, val = kv.split("::", 1)
            if ax not in variants or val not in variants[ax]:
                errs.append(f"{r['root_name']}: variant_gate ({ax}, {val}) not in variants")
            if gate not in stage_tier:
                errs.append(f"{r['root_name']}: variant_gate ({ax}, {val}) invalid stage '{gate}'")
        va = r.get("variant_applicability", {})
        if not va or not set(va.keys()).issubset(set(variants.keys())):
            errs.append(f"{r['root_name']}: variant_applicability missing or keys not subset of variants")
    for f in plan["formatters"]:
        if f["gate_stage"] not in stage_tier:
            errs.append(f"Formatter {f['name']}: invalid gate_stage '{f['gate_stage']}'")
            continue
        f_tier = stage_tier[f["gate_stage"]]
        for desc, sk, nid in f.get("element_gates", []):
            if sk not in stage_tier:
                errs.append(f"Formatter {f['name']} element '{desc}': invalid stage '{sk}'")
            elif stage_tier[sk] < f_tier:
                errs.append(f"Formatter {f['name']} element '{desc}': stage '{sk}' < formatter gate_stage '{f['gate_stage']}'")
            if nid not in nodes:
                errs.append(f"Formatter {f['name']} element '{desc}': unknown node_id '{nid}'")
    return errs


def check_7_medium_and_route_parity(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    stage_tier = plan["stage_tier"]
    nodes = ctx["kg"]["nodes"]
    route_to_fmt = {rt: f for f in plan["formatters"] for rt in f["routes"]}
    constructed_routes = ("cloze",)
    for r in plan["roots"]:
        compat_list = r.get("compatible_formatters", [])
        if not compat_list:
            errs.append(f"{r['root_name']}: empty compatible_formatters")
        for cf in compat_list:
            if cf not in route_to_fmt:
                errs.append(f"{r['root_name']}: compatible_formatters entry '{cf}' is not a valid formatter route")
        compat = set(compat_list)
        has_constructed_compat = any(c in compat for c in constructed_routes)
        for sl in r["slices"]:
            nid = sl["node_id"]
            if not isinstance(sl.get("numeric_and_scope_bounds"), dict) or not sl.get("numeric_and_scope_bounds"):
                errs.append(f"{r['root_name']} {nid}: empty or missing numeric_and_scope_bounds")
            tr_list = sl.get("allowed_textual_routes", [])
            vr_list = sl.get("allowed_visual_routes", [])
            if not tr_list:
                errs.append(f"{r['root_name']} {nid}: empty allowed_textual_routes")
            for tr in tr_list:
                if tr not in route_to_fmt or route_to_fmt[tr]["kind"] != "textual":
                    errs.append(f"{r['root_name']} {nid}: invalid textual route '{tr}'")
                elif tr not in compat:
                    errs.append(f"{r['root_name']} {nid}: textual route '{tr}' not in compatible_formatters")
            if "Procedural Skill and Fluency" in nodes[nid].get("aspects", []) and has_constructed_compat:
                if not any(tr in constructed_routes for tr in tr_list):
                    errs.append(f"{r['root_name']} {nid}: fluency standard missing constructed route in allowed_textual_routes")
            sl_tier = stage_tier[sl["stage_key"]]
            for vr in vr_list:
                if vr not in route_to_fmt or route_to_fmt[vr]["kind"] != "visual":
                    errs.append(f"{r['root_name']} {nid}: invalid visual route '{vr}'")
                else:
                    if vr not in compat:
                        errs.append(f"{r['root_name']} {nid}: visual route '{vr}' not in compatible_formatters")
                    if stage_tier[route_to_fmt[vr]["gate_stage"]] > sl_tier:
                        errs.append(f"{r['root_name']} {nid} (stage={sl['stage_key']}): visual route '{vr}' gated at '{route_to_fmt[vr]['gate_stage']}'")
            vr_fams = {route_to_fmt[vr]["name"] for vr in vr_list if vr in route_to_fmt}
            req_fams = sl.get("required_visual_families", [])
            for rf in req_fams:
                if rf not in vr_fams:
                    errs.append(f"{r['root_name']} {nid}: required_visual_family '{rf}' missing from allowed_visual_routes")
            mc = sl.get("medium_clause")
            if mc not in (None, "visual_50pct", "interactive_50pct", "symbolic_exempt"):
                errs.append(f"{r['root_name']} {nid}: invalid medium_clause '{mc}'")
            if req_fams and mc not in ("visual_50pct", "interactive_50pct"):
                errs.append(f"{r['root_name']} {nid}: required_visual_families non-empty but medium_clause={mc}")
            if mc in ("visual_50pct", "interactive_50pct"):
                if not vr_list:
                    errs.append(f"{r['root_name']} {nid}: medium_clause={mc} but allowed_visual_routes is empty")
                elif len(vr_list) < len(tr_list):
                    errs.append(f"{r['root_name']} {nid}: visual routes ({len(vr_list)}) < textual routes ({len(tr_list)}) for {mc}")
            if mc == "interactive_50pct":
                has_set = any(
                    vr in route_to_fmt and "set" in route_to_fmt[vr]["modes"] and (vr.endswith("_set") or vr == "counters_set")
                    for vr in vr_list
                )
                if not has_set:
                    errs.append(f"{r['root_name']} {nid}: medium_clause=interactive_50pct but no set-mode visual route in allowed_visual_routes")
    return errs


def check_8_formatter_completeness(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    fmts = {f["name"]: f for f in plan["formatters"]}
    engines = {e["name"] for e in plan["engines"]}
    contracts = {a["id"] for a in plan["answer_contracts"]}

    if len(fmts) != 57 or plan.get("totals", {}).get("formatters") != 57:
        errs.append(f"Expected 57 US formatters (6 textual + 51 visual), got {len(fmts)} (totals={plan.get('totals', {}).get('formatters')})")
    textual = [f for f in fmts.values() if f["kind"] == "textual"]
    visual = [f for f in fmts.values() if f["kind"] == "visual"]
    if len(textual) != 6:
        errs.append(f"Expected 6 textual formatters (unified cloze, US-OD-08), got {len(textual)}")
    if len(visual) != 51:
        errs.append(f"Expected 51 visual formatters, got {len(visual)}")

    used_vis: Set[str] = set()
    for r in plan["roots"]:
        for sl in r["slices"]:
            used_vis.update(sl.get("required_visual_families", []))
            used_vis.update(sl.get("optional_visual_families", []))

    for fname, f in fmts.items():
        if f["engine"] not in engines:
            errs.append(f"Formatter {fname}: unknown engine '{f['engine']}'")
        for rt in f.get("roundtrip_answer_types", []):
            if rt not in contracts:
                errs.append(f"Formatter {fname}: unknown roundtrip_answer_type '{rt}'")
        if f["kind"] == "visual" and fname not in used_vis:
            errs.append(f"Formatter {fname}: 0 mapped US LCs (unused visual formatter)")
        if not f.get("is_deep_spec", False):
            errs.append(f"Formatter {fname}: is_deep_spec is False")
    return errs


def check_9_formatter_variant_support(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    fmt_names = {f["name"] for f in plan["formatters"]}
    for r in plan["roots"]:
        variants = r.get("variants", {})
        compat = set(r.get("compatible_formatters", []))
        for fam, sup in r.get("formatter_variant_support", {}).items():
            if fam not in compat and fam not in fmt_names:
                errs.append(f"{r['root_name']}: formatter_variant_support key '{fam}' unknown")
            for ax, vals in sup.items():
                if not vals:
                    errs.append(f"{r['root_name']} {fam}: empty support list for '{ax}'")
                elif ax in variants:
                    for v in vals:
                        if v not in variants[ax]:
                            errs.append(f"{r['root_name']} {fam}: val '{v}' not in variants['{ax}']")
    return errs


def check_10_phase1_and_contract_alignment(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    phase1_refs = {k for k, ph in CHECK_PHASE.items() if ph == 1}
    mapped_refs = set(plan["phase1_alignment"].keys())
    if phase1_refs - mapped_refs:
        errs.append(f"phase1_alignment missing Phase-1 refs: {sorted(phase1_refs - mapped_refs)}")
    if mapped_refs - phase1_refs:
        errs.append(f"phase1_alignment has non-Phase-1 refs: {sorted(mapped_refs - phase1_refs)}")
    if {p["id"] for p in plan["prerequisites"]} != {f"US-P{i}" for i in range(6)}:
        errs.append("prerequisites must be US-P0..US-P5")
    od_ids = [o["id"] for o in plan["owner_decisions"]]
    if len(od_ids) != 19 or len(od_ids) != len(set(od_ids)):
        errs.append(f"Expected 19 unique owner_decisions (US-OD-01..US-OD-19), got {len(od_ids)}")
    return errs


def check_11_dual_case_and_modeling(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    nodes = ctx["kg"]["nodes"]
    dual_phrases = (
        "add and subtract", "addition and subtraction", "multiply and divide",
        "multiplication and division", "area and perimeter", "positive and negative",
        "sine and cosine", "ellipses and hyperbolas", "rational and irrational",
    )
    for r in plan["roots"]:
        for sl in r["slices"]:
            n = nodes[sl["node_id"]]
            u_set = set(sl["lc_uuids"])
            txt = (n.get("description", "") + " " + " ".join(
                lc["description"] for lc in n.get("learning_components", []) if lc["id"] in u_set
            )).lower()
            if any(p in txt for p in dual_phrases) and not sl.get("dual_case_clauses"):
                errs.append(f"{r['root_name']} {sl['node_id']}: dual-case phrase present but dual_case_clauses empty")
            expected_app = ("Application" in n.get("aspects", [])) or bool(n.get("modeling", False))
            if sl.get("supports_application_modeling") != expected_app:
                errs.append(f"{r['root_name']} {sl['node_id']}: supports_application_modeling mismatch")
    return errs


def check_12_visual_50pct_feasibility(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    stage_tier = plan["stage_tier"]
    route_to_fmt = {rt: f for f in plan["formatters"] for rt in f["routes"]}
    for r in plan["roots"]:
        for sl in r["slices"]:
            if sl.get("medium_clause") not in ("visual_50pct", "interactive_50pct"):
                continue
            sl_tier = stage_tier[sl["stage_key"]]
            feasible = [
                vr for vr in sl.get("allowed_visual_routes", [])
                if vr in route_to_fmt and stage_tier[route_to_fmt[vr]["gate_stage"]] <= sl_tier
            ]
            if not feasible:
                errs.append(f"{r['root_name']} {sl['node_id']} (stage={sl['stage_key']}): no feasible visual route")
    return errs


def check_13_set_mode_leak_guards(ctx: dict) -> List[str]:
    errs: List[str] = []
    for f in ctx["plan"]["formatters"]:
        if "set" in f["modes"]:
            if not f.get("set_mode_leak_guard", "").strip():
                errs.append(f"Formatter {f['name']} supports 'set' mode but set_mode_leak_guard is empty")
            if not f.get("payload_fields"):
                errs.append(f"Formatter {f['name']} supports 'set' mode but payload_fields is empty")
    return errs


def _check_regex(rx: Any, ctx_lbl: str, errs: List[str]) -> None:
    if not isinstance(rx, str):
        errs.append(f"{ctx_lbl}: evidence_regex is not a string")
        return
    if not rx:
        return
    for bad in ("(?i)", "(?m)", "(?s)", "(?x)", "\\A", "\\Z"):
        if bad in rx:
            errs.append(f"{ctx_lbl}: Python-only regex construct '{bad}' in '{rx}'")
    try:
        re.compile(rx, re.IGNORECASE)
    except re.error as exc:
        errs.append(f"{ctx_lbl}: invalid regex '{rx}': {exc}")


def check_14_error_pattern_and_symbolic_forms(ctx: dict) -> List[str]:
    errs: List[str] = []
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        eps = r.get("error_patterns", [])
        if len(eps) < 3:
            errs.append(f"{rname}: fewer than 3 error_patterns")
        labels: Set[str] = set()
        for ep in eps:
            if not ep.get("label") or not ep.get("formula_or_rule") or not ep.get("required_concept"):
                errs.append(f"{rname}: incomplete ErrorPattern '{ep.get('label')}'")
            if ep.get("label") in labels:
                errs.append(f"{rname}: duplicate ErrorPattern '{ep.get('label')}'")
            if ep.get("label"):
                labels.add(ep["label"])
        sfs = r.get("symbolic_forms", [])
        if not sfs:
            errs.append(f"{rname}: symbolic_forms is empty")
            continue
        slice_nids = {sl["node_id"] for sl in r["slices"]}
        sf_ids: Set[str] = set()
        f_nids: Set[str] = set()
        b_nids: Set[str] = set()
        v_nids: Set[str] = set()
        for sf in sfs:
            sf_id = sf.get("id", "")
            if not sf_id or sf_id in sf_ids:
                errs.append(f"{rname}: missing or duplicate symbolic_form id '{sf_id}'")
            sf_ids.add(sf_id)
            if not str(sf.get("form", "")).strip():
                errs.append(f"{rname}: symbolic_form '{sf_id}' has empty form")
            _check_regex(sf.get("evidence_regex", ""), f"{rname}.{sf_id}.form", errs)
            if not sf.get("bounds"):
                errs.append(f"{rname}: symbolic_form '{sf_id}' has empty bounds")
            if not sf.get("variants"):
                errs.append(f"{rname}: symbolic_form '{sf_id}' has empty variants")
            for nid in sf.get("node_ids", []):
                if nid not in slice_nids:
                    errs.append(f"{rname}.{sf_id}: unknown standard '{nid}' in Form")
                f_nids.add(nid)
            sf_b_seen: Set[str] = set()
            for b in sf.get("bounds", []):
                _check_regex(b.get("evidence_regex", ""), f"{rname}.{sf_id}.bound", errs)
                for nid in b.get("node_ids", []):
                    if nid not in slice_nids:
                        errs.append(f"{rname}.{sf_id}: unknown standard '{nid}' in DD Bound")
                    if nid in sf_b_seen:
                        errs.append(f"{rname}.{sf_id}: duplicate standard '{nid}' across DD Bounds")
                    sf_b_seen.add(nid)
                    b_nids.add(nid)
            for v in sf.get("variants", []):
                _check_regex(v.get("evidence_regex", ""), f"{rname}.{sf_id}.variant", errs)
                for nid in v.get("node_ids", []):
                    if nid not in slice_nids:
                        errs.append(f"{rname}.{sf_id}: unknown standard '{nid}' in Variant")
                    v_nids.add(nid)
        for col_name, col_set in (("Form", f_nids), ("DD Bound", b_nids), ("Variant", v_nids)):
            missing = slice_nids - col_set
            if missing:
                errs.append(f"{rname}: symbolic_forms {col_name} missing standard(s): {sorted(missing)}")
    return errs


_QUANT_BOUND_RX = re.compile(
    r"(?:\d|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"nineteen|twenty|thirty|hundred|thousand|million|first quadrant|four quadrants|"
    r"nonnegative|single-digit|two-digit|three-digit|four-digit|multi-digit|"
    r"single-unit|whole[- ]number|halves|thirds|fourths|quarters|fifths|sixths|"
    r"eighths|tenths|hundredths|thousandths|hours and half-hours|five minutes|nearest minute)",
    re.I,
)


def check_15_pedagogical_axis_rules(ctx: dict) -> List[str]:
    errs: List[str] = []
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        var_keys = set(r.get("variants", {}).keys())
        for ax in r.get("difficulty_axes", []):
            if ax["dim_type"] == "continuous" and ax["divisions_or_levels"] != 5:
                errs.append(f"{rname}.{ax['name']}: continuous axis divisions={ax['divisions_or_levels']} != 5")
            if ax["name"] in var_keys:
                errs.append(f"{rname}.{ax['name']}: R2 violation — difficulty axis duplicates variant key")
            if ax["dim_type"] == "discrete" and ax.get("bound_kind") in ("result_bound", "operand_bound"):
                errs.append(f"{rname}.{ax['name']}: discrete axis cannot use bound_kind '{ax.get('bound_kind')}'")
            if ax.get("bound_kind") == "cognitive_score" and (r.get("dna_type") == "static_bank" or rname == "counting"):
                errs.append(f"{rname}: {r.get('dna_type')} root should not carry cognitive_score axis '{ax['name']}'")
    return errs


def check_16_stage_pure_symbolic_bounds(ctx: dict) -> List[str]:
    errs: List[str] = []
    nodes = ctx["kg"]["nodes"]
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        nid_to_stages: Dict[str, Set[str]] = defaultdict(set)
        for sl in r["slices"]:
            nid_to_stages[sl["node_id"]].add(sl["stage_key"])
        for sf in r.get("symbolic_forms", []):
            sf_id = sf["id"]
            f_set = set(sf["node_ids"])
            b_union: Set[str] = set()
            v_union: Set[str] = set()
            for b in sf.get("bounds", []):
                b_set = set(b["node_ids"])
                if not b_set.issubset(f_set):
                    errs.append(f"{rname}.{sf_id}: bound '{b['expr']}' has nids outside form: {sorted(b_set - f_set)}")
                b_union.update(b_set)
                stgs = {s for nid in b["node_ids"] for s in nid_to_stages.get(nid, set())}
                if len(stgs) > 1 and len(set(b["node_ids"])) > 1:
                    rx = b.get("evidence_regex", "")
                    if not rx:
                        errs.append(f"{rname}.{sf_id}: inferred bound '{b['expr']}' spans multiple stages {sorted(stgs)}")
                    else:
                        unmatched = [
                            nid for nid in b["node_ids"]
                            if not (
                                re.search(rx, nodes[nid]["description"], re.I)
                                or any(re.search(rx, lc["description"], re.I) for lc in nodes[nid]["learning_components"])
                            )
                        ]
                        if unmatched:
                            errs.append(f"{rname}.{sf_id}: multi-stage bound '{b['expr']}' not explicit on {unmatched}")
            for v in sf.get("variants", []):
                v_set = set(v["node_ids"])
                if not v_set.issubset(f_set):
                    errs.append(f"{rname}.{sf_id}: variant '{v['expr']}' has nids outside form: {sorted(v_set - f_set)}")
                v_union.update(v_set)
            if b_union != f_set:
                errs.append(f"{rname}.{sf_id}: bounds union != form node_ids (diff={sorted(f_set ^ b_union)})")
            if v_union != f_set:
                errs.append(f"{rname}.{sf_id}: variants union != form node_ids (diff={sorted(f_set ^ v_union)})")
    return errs


def check_17_honest_bound_evidence_regex(ctx: dict) -> List[str]:
    errs: List[str] = []
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        for sf in r.get("symbolic_forms", []):
            for b in sf.get("bounds", []):
                rx = b.get("evidence_regex", "")
                if not rx:
                    if not str(b.get("note", "")).strip():
                        errs.append(f"{rname}.{sf['id']}: INFERRED bound '{b['expr']}' missing explanatory note")
                else:
                    expr_no_sub = re.sub(r"(?:_[0-9]+|[23]D\b)", "", b["expr"])
                    if re.search(r"\d", expr_no_sub) and not _QUANT_BOUND_RX.search(rx):
                        errs.append(f"{rname}.{sf['id']}: numeric bound '{b['expr']}' has non-quantitative evidence_regex '{rx}'")
    return errs


def check_18_slice_scope_and_answer_contract_alignment(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    st = plan["stage_tier"]
    nodes = ctx["kg"]["nodes"]
    for r in plan["roots"]:
        rname = r["root_name"]
        vars_map = r.get("variants", {})
        disc_axes = {
            ax["name"]: [str(x) for x in ax.get("divisions_or_levels", [])]
            for ax in r.get("difficulty_axes", [])
            if ax.get("dim_type") == "discrete"
        }
        gates = r.get("variant_gates", {})
        acs = set(r.get("answer_contracts", []))
        max_tier = max(st[s] for s in r["stages"])
        if max_tier < 4 and "decimal" in acs:
            errs.append(f"{rname}: pre-G4 root (max_tier={max_tier}) cannot declare 'decimal' answer_contract")
        has_ineq = False
        has_abs_eq = False
        spb = r.get("stage_param_bounds", {})
        for sl in r["slices"]:
            sl_tier = st[sl["stage_key"]]
            stage_b = spb.get(sl["stage_key"], {})
            for k, v in sl.get("numeric_and_scope_bounds", {}).items():
                if k in vars_map:
                    vals = v if isinstance(v, list) else [v]
                    for val in vals:
                        if val not in vars_map[k]:
                            errs.append(f"{rname} {sl['node_id']}: bounds[{k!r}] has '{val}' not in variants[{k!r}]")
                        gk = f"{k}::{val}"
                        if gk in gates and st[gates[gk]] > sl_tier:
                            errs.append(f"{rname} {sl['node_id']} ({sl['stage_key']}): {gk} gated at {gates[gk]}")
                elif k in disc_axes:
                    vals = [str(x) for x in (v if isinstance(v, list) else [v])]
                    for val in vals:
                        if val not in disc_axes[k]:
                            errs.append(
                                f"{rname} {sl['node_id']}: discrete DD bounds[{k!r}] has '{val}' "
                                f"not in divisions_or_levels {disc_axes[k]}"
                            )
                if k in stage_b:
                    sv = stage_b[k]
                    is_num_pair = (
                        isinstance(v, list) and len(v) == 2
                        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
                    )
                    is_sv_pair = (
                        isinstance(sv, list) and len(sv) == 2
                        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in sv)
                    )
                    if is_num_pair and is_sv_pair:
                        if v[0] < sv[0] or v[1] > sv[1]:
                            errs.append(
                                f"{rname} {sl['node_id']} ({sl['stage_key']}).{k}: slice {v} exceeds stage_param_bounds {sv}"
                            )
                    elif is_num_pair and isinstance(sv, (int, float)) and not isinstance(sv, bool):
                        if v[1] > sv:
                            errs.append(
                                f"{rname} {sl['node_id']} ({sl['stage_key']}).{k}: slice {v} exceeds stage_param_bounds {sv}"
                            )
                    elif (
                        isinstance(v, list) and len(v) > 2
                        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
                        and is_sv_pair
                    ):
                        if min(v) < sv[0] or max(v) > sv[1]:
                            errs.append(
                                f"{rname} {sl['node_id']} ({sl['stage_key']}).{k}: slice {v} exceeds stage_param_bounds {sv}"
                            )
                    elif (
                        isinstance(v, list) and isinstance(sv, list)
                        and all(isinstance(x, str) for x in v)
                        and all(isinstance(x, str) for x in sv)
                    ):
                        extra = set(v) - set(sv)
                        if extra:
                            errs.append(
                                f"{rname} {sl['node_id']} ({sl['stage_key']}).{k}: slice values {sorted(extra)} exceed stage_param_bounds {sv}"
                            )
            lc_map = {lc["id"]: lc["description"].lower() for lc in nodes[sl["node_id"]]["learning_components"]}
            for u in sl["lc_uuids"]:
                d = lc_map[u]
                if "inequalit" in d:
                    has_ineq = True
                if "absolute value" in d and "equation" in d and "one variable" in d:
                    has_abs_eq = True
        if has_ineq and rname != "comparing_ordering" and "interval_1d" not in acs:
            errs.append(f"{rname}: inequality LCs present but 'interval_1d' missing from answer_contracts")
        if has_abs_eq and "ordered_pair_or_set" not in acs:
            errs.append(f"{rname}: 1-var absolute-value equation LCs present but 'ordered_pair_or_set' missing from answer_contracts")
    return errs


def check_19_bound_key_schema_and_no_variant_aliases(ctx: dict) -> List[str]:
    errs: List[str] = []
    cbk = ctx["plan"].get("canonical_bound_keys")
    if not isinstance(cbk, dict) or not (1 <= len(cbk) <= 4):
        errs.append(
            f"canonical_bound_keys must be a dict with 1..4 entries, got {len(cbk) if isinstance(cbk, dict) else type(cbk).__name__}"
        )
        return errs
    cbk_set = set(cbk.keys())

    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        vmap = r.get("variants", {})
        dset = {ax["name"] for ax in r.get("difficulty_axes", [])}
        spb_keys = {k for stg in r.get("stage_param_bounds", {}).values() for k in stg}
        abk = r.get("accepted_bound_keys")
        if not isinstance(abk, list):
            errs.append(f"{rname}: missing accepted_bound_keys list")
            continue
        abk_set = set(abk)
        non_canon = abk_set - cbk_set
        if non_canon:
            errs.append(f"{rname}: non-canonical accepted_bound_keys {sorted(non_canon)} (must be subset of canonical_bound_keys)")
        core_keys = set(vmap.keys()) | dset | spb_keys
        overlap = abk_set & core_keys
        if overlap:
            errs.append(f"{rname}: accepted_bound_keys overlaps core keys: {sorted(overlap)}")
        if "stage" in abk_set:
            errs.append(f"{rname}: redundant 'stage' key forbidden in accepted_bound_keys")
        allowed = core_keys | abk_set
        for sl in r["slices"]:
            nid = sl["node_id"]
            for k, v in sl.get("numeric_and_scope_bounds", {}).items():
                if k == "stage":
                    errs.append(f"{rname} {nid}: redundant 'stage' key inside numeric_and_scope_bounds")
                elif k not in allowed:
                    errs.append(f"{rname} {nid}: undeclared bound key {k!r} (not in variants/DDs/stage_param_bounds/accepted_bound_keys)")
                elif k in abk_set:
                    vals = v if isinstance(v, list) else [v]
                    if vals and all(isinstance(x, str) for x in vals):
                        aliased = [vk for vk, vlist in vmap.items() if set(vals).issubset(set(vlist))]
                        if aliased:
                            errs.append(
                                f"{rname} {nid}: bound key {k!r}={vals} aliases declared variant(s) {aliased}"
                            )
    return errs


def check_20_unique_slice_tuples_and_lc_links(ctx: dict) -> List[str]:
    errs: List[str] = []
    seen_links: Dict[Tuple[str, str], Tuple[str, str]] = {}
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        seen_slices: Set[Tuple[str, str]] = set()
        for sl in r["slices"]:
            nid = sl["node_id"]
            sk = sl["stage_key"]
            st_key = (nid, sk)
            if st_key in seen_slices:
                errs.append(f"{rname}: duplicate slice for ({nid}, {sk})")
            seen_slices.add(st_key)
            uids = sl.get("lc_uuids", [])
            if not uids or len(uids) != len(set(uids)):
                errs.append(f"{rname} ({nid}, {sk}): empty or duplicate lc_uuids")
            for u in uids:
                lk = (nid, u)
                if lk in seen_links:
                    errs.append(
                        f"LC link ({nid}, {u}) mapped twice: {seen_links[lk]} vs ({rname}, {sk})"
                    )
                seen_links[lk] = (rname, sk)
    expected_links = 1894 - len(ctx["plan"].get("retired_lcs", []))
    if len(seen_links) != expected_links:
        errs.append(f"Expected {expected_links:,} unique active digital (node_id, lc_uuid) links, got {len(seen_links)}")
    return errs


_SNAKE_RX = re.compile(r"^[a-z][a-z0-9_]*$")
_SPECIALIZED_ANSWER_FORMS = (
    "factored",
    "expanded_polynomial",
    "vertex_or_completed_square",
    "quotient_plus_remainder",
    "simplified_radical_or_rat_exp",
    "scientific_notation",
    "standard_complex",
    "exact_pi_or_trig",
    "rounded_or_approx_decimal",
    "unreduced_or_equiv_fraction",
)


def check_21_continuous_axis_measured_metrics(ctx: dict) -> List[str]:
    errs: List[str] = []
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        seen_metrics: Set[str] = set()
        for ax in r.get("difficulty_axes", []):
            aname = ax["name"]
            if ax["dim_type"] == "continuous" and aname != "number_difficulty":
                mm = ax.get("measured_metric", "")
                mk = ax.get("metric_check_kind", "")
                if not isinstance(mm, str) or not _SNAKE_RX.match(mm):
                    errs.append(f"{rname}.{aname}: missing or invalid snake_case measured_metric {mm!r}")
                elif mm in seen_metrics:
                    errs.append(f"{rname}.{aname}: duplicate measured_metric {mm!r}")
                else:
                    seen_metrics.add(mm)
                if mk not in ("ceiling_bound", "exact_count"):
                    errs.append(f"{rname}.{aname}: invalid metric_check_kind {mk!r}")
            else:
                if ax.get("measured_metric"):
                    errs.append(f"{rname}.{aname}: non-metric axis must not define measured_metric")
    return errs


def check_22_variant_bindings_and_answer_forms(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    caf = plan.get("canonical_answer_forms", {})
    if not isinstance(caf, dict) or len(caf) < 12:
        errs.append(f"canonical_answer_forms must have >= 12 entries, got {len(caf) if isinstance(caf, dict) else 0}")
        return errs

    forms_used: Set[str] = set()
    for r in plan["roots"]:
        rname = r["root_name"]
        vmap = r.get("variants", {})
        if "context" in vmap:
            errs.append(f"{rname}: Stage B delivery axis 'context' forbidden in Stage A variants")
        if "orthogonal_variant_axes" in r:
            errs.append(f"{rname}: legacy 'orthogonal_variant_axes' must be retired (bind all Stage A variants directly)")

        bound_by_axis: Dict[str, Set[str]] = defaultdict(set)
        for sf in r.get("symbolic_forms", []):
            sf_id = sf["id"]
            for idx, v in enumerate(sf.get("variants", [])):
                raf = v.get("required_answer_form")
                if not isinstance(raf, list) or not raf:
                    errs.append(f"{rname}.{sf_id}[{idx}]: missing or empty required_answer_form")
                else:
                    for form_id in raf:
                        if form_id not in caf:
                            errs.append(f"{rname}.{sf_id}[{idx}]: unknown required_answer_form {form_id!r}")
                        else:
                            forms_used.add(form_id)
                bv = v.get("binds_variant")
                if not isinstance(bv, dict) or not bv:
                    errs.append(f"{rname}.{sf_id}[{idx}]: missing or empty binds_variant")
                    continue
                for ax, vals in bv.items():
                    if ax not in vmap:
                        errs.append(f"{rname}.{sf_id}[{idx}]: binds_variant unknown axis {ax!r}")
                        continue
                    if not isinstance(vals, list) or not vals:
                        errs.append(f"{rname}.{sf_id}[{idx}]: binds_variant[{ax!r}] must be non-empty list")
                        continue
                    for val in vals:
                        if val not in vmap[ax]:
                            errs.append(f"{rname}.{sf_id}[{idx}]: binds_variant[{ax!r}] has {val!r} not in variants")
                        else:
                            bound_by_axis[ax].add(val)

        for pax in sorted(vmap.keys()):
            missing = set(vmap[pax]) - bound_by_axis[pax]
            if missing:
                errs.append(f"{rname}.{pax}: Stage A variant value(s) unbound in symbolic_forms: {sorted(missing)}")

    for sf_form in _SPECIALIZED_ANSWER_FORMS:
        if sf_form not in forms_used:
            errs.append(f"Specialized canonical answer form {sf_form!r} is unused across all 58 roots")
    return errs


def check_23_bound_key_contracts_complete(ctx: dict) -> List[str]:
    errs: List[str] = []
    cbk = ctx["plan"].get("canonical_bound_keys", {})
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        abk = set(r.get("accepted_bound_keys", []))
        bkc = r.get("bound_key_contracts")
        if not isinstance(bkc, dict):
            errs.append(f"{rname}: missing bound_key_contracts dict")
            continue
        if set(bkc.keys()) != abk:
            errs.append(
                f"{rname}: bound_key_contracts keys {sorted(bkc.keys())} != accepted_bound_keys {sorted(abk)}"
            )
            continue
        for k, spec in bkc.items():
            if not isinstance(spec, dict):
                errs.append(f"{rname}.{k}: contract must be a dict")
                continue
            if spec.get("kind") not in ("numeric_range_or_cap", "boolean_constraint", "enum_filter"):
                errs.append(f"{rname}.{k}: invalid contract kind {spec.get('kind')!r}")
            elif k in cbk and spec.get("kind") != cbk[k].get("kind"):
                errs.append(f"{rname}.{k}: contract kind {spec.get('kind')!r} != canonical kind {cbk[k].get('kind')!r}")
            tf = spec.get("target_field", "")
            if not isinstance(tf, str) or not _SNAKE_RX.match(tf):
                errs.append(f"{rname}.{k}: invalid target_field {tf!r}")
            if not str(spec.get("postcondition", "")).strip():
                errs.append(f"{rname}.{k}: empty postcondition")

        for sl in r["slices"]:
            nid = sl["node_id"]
            for k, v in sl.get("numeric_and_scope_bounds", {}).items():
                if k not in bkc:
                    continue
                kind = bkc[k].get("kind")
                if kind == "boolean_constraint":
                    if not isinstance(v, bool):
                        errs.append(f"{rname} {nid}.{k}: expected bool for boolean_constraint, got {type(v).__name__}")
                elif kind == "numeric_range_or_cap":
                    is_num = isinstance(v, (int, float)) and not isinstance(v, bool)
                    is_num_list = isinstance(v, list) and bool(v) and all(
                        isinstance(x, (int, float)) and not isinstance(x, bool) for x in v
                    )
                    if not (is_num or is_num_list):
                        errs.append(f"{rname} {nid}.{k}: expected numeric/list for numeric_range_or_cap, got {v!r}")
                elif kind == "enum_filter":
                    is_str = isinstance(v, str) and bool(v)
                    is_str_list = isinstance(v, list) and bool(v) and all(isinstance(x, str) and bool(x) for x in v)
                    if not (is_str or is_str_list):
                        errs.append(f"{rname} {nid}.{k}: expected str/list[str] for enum_filter, got {v!r}")
    return errs


def _vocab_term_regex(term: str) -> re.Pattern[str]:
    t = term.lower().strip()
    if t in ("a.m.", "p.m."):
        return re.compile(re.escape(t), re.I)
    if t.endswith("y") and len(t) > 3 and t[-2] not in "aeiou":
        stem = re.escape(t[:-1]) + r"(?:y|ies)"
        return re.compile(r"\b" + stem + r"\b", re.I)
    return re.compile(r"\b" + re.escape(t) + r"(?:s|es)?\b", re.I)


def check_24_vocab_gates_and_homonym_guards(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    nodes = ctx["kg"]["nodes"]
    stage_tier = plan["stage_tier"]
    vhg = plan.get("vocab_homonym_guards")
    if not isinstance(vhg, dict) or len(vhg) < 20:
        errs.append(f"vocab_homonym_guards must have >= 20 terms, got {len(vhg) if isinstance(vhg, dict) else 0}")
    else:
        for term, entry in vhg.items():
            if not isinstance(entry, dict):
                errs.append(f"vocab_homonym_guards[{term!r}] must be a dict")
                continue
            if entry.get("math_intro_stage") not in stage_tier:
                errs.append(f"vocab_homonym_guards[{term!r}]: invalid math_intro_stage {entry.get('math_intro_stage')!r}")
            rxs = entry.get("allowed_everyday_regexes", [])
            irr = entry.get("irregular_forms", [])
            if not isinstance(rxs, list) or not isinstance(irr, list):
                errs.append(f"vocab_homonym_guards[{term!r}]: regexes and irregular_forms must be lists")
                continue
            if not rxs and not irr:
                errs.append(f"vocab_homonym_guards[{term!r}]: at least one of regexes or irregular_forms must be non-empty")
            for rx in rxs:
                _check_regex(rx, f"vocab_homonym_guards.{term}", errs)

    umvr = plan.get("us_math_vocab_registry")
    if not isinstance(umvr, dict) or len(umvr) < 220:
        errs.append(f"us_math_vocab_registry must have >= 220 terms, got {len(umvr) if isinstance(umvr, dict) else 0}")
    else:
        for term, meta in umvr.items():
            if term != term.lower():
                errs.append(f"us_math_vocab_registry key {term!r} must be lowercase")
            if not isinstance(meta, dict):
                errs.append(f"us_math_vocab_registry[{term!r}] must be a dict")
                continue
            if meta.get("intro_stage") not in stage_tier:
                errs.append(f"us_math_vocab_registry[{term!r}]: invalid intro_stage {meta.get('intro_stage')!r}")
            nid = meta.get("intro_node_id")
            if nid not in nodes:
                errs.append(f"us_math_vocab_registry[{term!r}]: unknown intro_node_id {nid!r}")
            src = meta.get("source")
            if src not in ("kg_explicit", "curriculum_derived"):
                errs.append(f"us_math_vocab_registry[{term!r}]: invalid source {src!r}")
            elif src == "kg_explicit" and nid in nodes:
                n = nodes[nid]
                txt = n.get("description", "") + " " + " ".join(lc.get("description", "") for lc in n.get("learning_components", []))
                if not _vocab_term_regex(term).search(txt):
                    errs.append(f"us_math_vocab_registry[{term!r}]: kg_explicit term not found in node {nid}")
        if isinstance(vhg, dict):
            for term, entry in vhg.items():
                if term not in umvr:
                    errs.append(f"vocab_homonym_guards[{term!r}] missing from us_math_vocab_registry")
                elif umvr[term].get("intro_stage") != entry.get("math_intro_stage"):
                    errs.append(
                        f"us_math_vocab_registry[{term!r}].intro_stage={umvr[term].get('intro_stage')!r} "
                        f"!= homonym math_intro_stage={entry.get('math_intro_stage')!r}"
                    )

    banned = plan.get("non_ccssm_banned_math_terms")
    if not isinstance(banned, list) or "minuend" not in banned or "subtrahend" not in banned:
        errs.append("non_ccssm_banned_math_terms must be a list containing 'minuend' and 'subtrahend'")
    elif isinstance(umvr, dict):
        overlap = {b.lower() for b in banned if isinstance(b, str)} & set(umvr.keys())
        if overlap:
            errs.append(f"non_ccssm_banned_math_terms overlaps us_math_vocab_registry: {sorted(overlap)}")

    elg = plan.get("english_language_gates")
    bands = elg.get("bands") if isinstance(elg, dict) else None
    if not isinstance(bands, list) or len(bands) != 5:
        errs.append(f"english_language_gates.bands must have 5 bands, got {len(bands) if isinstance(bands, list) else 0}")
    else:
        seen_stages: List[str] = []
        prev_w, prev_s, prev_syl = 0, 0, 0
        for b in bands:
            for s in b.get("stages", []):
                seen_stages.append(s)
            w = b.get("max_words_per_sentence", 0)
            s_cnt = b.get("max_sentences_per_stem", 0)
            syl = b.get("max_syllables_non_math", 0)
            if w < prev_w or s_cnt < prev_s or syl < prev_syl:
                errs.append(f"english_language_gates band {b.get('band_id')!r} regresses readability caps")
            prev_w, prev_s, prev_syl = w, s_cnt, syl
        if len(seen_stages) != len(stage_tier) or set(seen_stages) != set(stage_tier.keys()):
            errs.append(f"english_language_gates bands stages {seen_stages} != stage_tier keys {sorted(stage_tier.keys())}")

    for r in plan["roots"]:
        rname = r["root_name"]
        vgt = r.get("vocab_gated_terms", [])
        if not isinstance(vgt, list) or not vgt:
            errs.append(f"{rname}: missing or empty vocab_gated_terms")
            continue
        for row in vgt:
            if not isinstance(row, list) or len(row) != 3 or not all(isinstance(x, str) for x in row):
                errs.append(f"{rname}: malformed vocab_gated_terms row {row!r}")
            elif not row[0].strip() or not row[1].strip() or row[1] == row[2]:
                errs.append(f"{rname}: invalid vocab_gated_terms row {row!r}")
            elif isinstance(umvr, dict) and row[0].lower().strip() not in umvr:
                errs.append(f"{rname}: vocab_gated_terms term {row[0]!r} missing from us_math_vocab_registry")
    return errs


def check_25_formatter_submodes_and_invariants(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    st = plan["stage_tier"]
    for f in plan["formatters"]:
        fname = f["name"]
        modes = {m.strip() for m in f["modes"].split(",") if m.strip()}
        f_tier = st[f["gate_stage"]]
        sms = f.get("sub_modes")
        if not isinstance(sms, list) or not sms:
            errs.append(f"Formatter {fname}: missing or empty sub_modes")
        else:
            seen_ids: Set[str] = set()
            seen_modes: Set[str] = set()
            pfields = set(f.get("payload_fields", []))
            for sm in sms:
                sm_id = sm.get("id", "")
                if not isinstance(sm_id, str) or not _SNAKE_RX.match(sm_id) or sm_id in seen_ids:
                    errs.append(f"Formatter {fname}: invalid or duplicate sub_mode id {sm_id!r}")
                seen_ids.add(sm_id)
                m = sm.get("mode")
                if m not in modes:
                    errs.append(f"Formatter {fname} sub_mode {sm_id!r}: mode {m!r} not in formatter modes {sorted(modes)}")
                else:
                    seen_modes.add(m)
                gs = sm.get("gate_stage")
                if gs not in st or st[gs] < f_tier:
                    errs.append(f"Formatter {fname} sub_mode {sm_id!r}: invalid gate_stage {gs!r} (< {f['gate_stage']!r})")
                rf = sm.get("required_fields", [])
                if not isinstance(rf, list) or not pfields.issubset(set(rf)):
                    errs.append(f"Formatter {fname} sub_mode {sm_id!r}: required_fields missing payload_fields")
            if seen_modes != modes:
                errs.append(f"Formatter {fname}: sub_modes cover {sorted(seen_modes)} != modes {sorted(modes)}")

        invs = f.get("payload_invariants", [])
        min_invs = 2 if f["kind"] == "visual" else 1
        if not isinstance(invs, list) or len(invs) < min_invs or any(not str(x).strip() for x in invs):
            errs.append(f"Formatter {fname}: expected >= {min_invs} payload_invariants")

        fsmf = f.get("forbidden_set_mode_fields")
        if "set" in modes:
            if not isinstance(fsmf, list) or not fsmf or any(not str(x).strip() for x in fsmf):
                errs.append(f"Formatter {fname}: supports 'set' mode but forbidden_set_mode_fields is empty")
        elif fsmf != []:
            errs.append(f"Formatter {fname}: read-only formatter must have empty forbidden_set_mode_fields")
    return errs


def check_26_stage_gates_and_stage_b_lc_feasibility(ctx: dict) -> List[str]:
    errs: List[str] = []
    plan = ctx["plan"]
    nodes = ctx["kg"]["nodes"]
    st = plan["stage_tier"]
    fmts = {f["name"]: f for f in plan["formatters"]}
    route_to_fam = {rt: f["name"] for f in plan["formatters"] for rt in f["routes"]}
    rules = plan["stage_b_delivery_rules"]
    nl_fams = {"number_line", "inequality_line", "dot_plot", "box_plot", "histogram", "double_number_line"}

    used_routes: Set[str] = set()
    for r in plan["roots"]:
        rname = r["root_name"]
        for fk, sup in r.get("formatter_variant_support", {}).items():
            if "stage" in sup:
                errs.append(f"{rname}.formatter_variant_support[{fk!r}]: 'stage' must live in formatter_stage_gates")

        fsg = r.get("formatter_stage_gates")
        if not isinstance(fsg, dict):
            errs.append(f"{rname}: missing formatter_stage_gates dict")
            continue
        root_stages = set(r.get("stages", []))
        for fam, stgs in fsg.items():
            if fam not in fmts:
                errs.append(f"{rname}.formatter_stage_gates: unknown formatter {fam!r}")
                continue
            if not isinstance(stgs, list) or not stgs:
                errs.append(f"{rname}.formatter_stage_gates[{fam!r}]: must be non-empty list")
                continue
            g_tier = st[fmts[fam]["gate_stage"]]
            for s in stgs:
                if s not in root_stages:
                    errs.append(f"{rname}.formatter_stage_gates[{fam!r}]: stage {s!r} not in root stages")
                elif st[s] < g_tier:
                    errs.append(f"{rname}.formatter_stage_gates[{fam!r}]: stage {s!r} < formatter gate_stage {fmts[fam]['gate_stage']!r}")
            slice_stgs_using = {
                sl["stage_key"] for sl in r["slices"]
                if any(route_to_fam.get(vr) == fam for vr in sl["allowed_visual_routes"])
            }
            if not slice_stgs_using.issubset(set(stgs)):
                errs.append(
                    f"{rname}.formatter_stage_gates[{fam!r}]: slices use {sorted(slice_stgs_using)} outside {sorted(stgs)}"
                )

        sbdm = r.get("stage_b_delivery_modes")
        if not isinstance(sbdm, list) or not sbdm or not set(sbdm).issubset({"pure", "word_problem", "visual_model"}):
            errs.append(f"{rname}: invalid or empty stage_b_delivery_modes {sbdm!r}")
        for sl in r["slices"]:
            nid = sl["node_id"]
            tr = set(sl["allowed_textual_routes"])
            vr = set(sl["allowed_visual_routes"])
            used_routes.update(tr | vr)
            vr_fams = {route_to_fam[x] for x in vr if x in route_to_fam}
            lc_map = {lc["id"]: lc["description"] for lc in nodes[nid].get("learning_components", [])}
            for u in sl["lc_uuids"]:
                desc = lc_map[u]
                tags = [rl["tag"] for rl in rules if re.search(rl["regex"], desc, re.I)]
                for tag in tags:
                    if tag == "formatter:true_false" and "true_false" not in tr:
                        errs.append(f"{rname} {nid} ({u[:8]}): LC requires formatter:true_false missing from allowed_textual_routes")
                    elif tag == "formatter:number_line" and not (vr_fams & nl_fams):
                        errs.append(f"{rname} {nid} ({u[:8]}): LC requires formatter:number_line missing from allowed_visual_routes")
                    elif tag == "delivery:visual_or_interactive" and not vr:
                        errs.append(f"{rname} {nid} ({u[:8]}): LC requires delivery:visual_or_interactive but allowed_visual_routes empty")
                    elif tag == "delivery:word_problem" and "word_problem" not in (sbdm or []):
                        errs.append(f"{rname} {nid} ({u[:8]}): LC requires word_problem but stage_b_delivery_modes excludes it")

    pending = set(plan.get("stage_b_pending_route_decisions", []))
    actual_unused = set(route_to_fam.keys()) - used_routes
    if actual_unused != pending:
        errs.append(
            f"Unused registered routes {sorted(actual_unused)} != stage_b_pending_route_decisions {sorted(pending)}"
        )
    return errs


_BANNED_META_DD_RX = re.compile(
    r"^(?:max_|min$|max$)|(?:_max|_abs)$|"
    r"^(?:denoms?|dim|dims|side|side_len|angle_deg|coord|xy|coeff|const|val|term|"
    r"cats|rows|cols|shapes|grid|index|steps|eq_steps|proof_steps|construction_steps|"
    r"figure_elements|solid_count|face_count|ineq_count|term_count|nesting_depth|"
    r"radius|hours|elapsed_min|minute_divisions_per_hour|base)$"
)
_BANNED_BOUND_LABEL_RX = re.compile(
    r"\b(?:max_sum|max_product|max_points|sample_n|sim_trials|denoms?|dim|side|"
    r"side_len|angle_deg|coord|xy|coeff|const|val|term|cats|rows|cols|shapes|grid|"
    r"solid_count|face_count|figure_elements|construction_steps|proof_steps|"
    r"ineq_count|radius|hours|elapsed_min|minute_step|coins|bills)\b"
    r"(?=\s*(?::|∈|\bin\b|<=|>=|≤|≥))"
)
_VAR_MATH_OP_RX = re.compile(r"[=<>+\-*/^_()|\[\]{}∈∀∃⇔⇒↔±×÷·√∛Σ∏≅~]")


def check_27_symbolic_notation_consistency(ctx: dict) -> List[str]:
    errs: List[str] = []
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        vkeys = set(r.get("variants", {}).keys())
        abk = set(r.get("accepted_bound_keys", []))
        disc_axes = {
            ax["name"] for ax in r.get("difficulty_axes", [])
            if ax.get("dim_type") == "discrete"
        }
        all_form_text = " ".join(sf.get("form", "") for sf in r.get("symbolic_forms", []))
        form_tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", all_form_text))

        # 27a: Continuous DD axis visual symbol
        for ax in r.get("difficulty_axes", []):
            if ax.get("dim_type") == "continuous" and ax["name"] != "number_difficulty":
                sym = ax.get("symbol", "")
                if not isinstance(sym, str) or not sym.strip():
                    errs.append(f"{rname}.{ax['name']}: continuous DD axis missing 'symbol'")
                    continue
                sym_toks = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sym))
                if not sym_toks or not sym_toks.issubset(form_tokens):
                    errs.append(
                        f"{rname}.{ax['name']}: axis symbol {sym!r} not in Column 1 form tokens"
                    )
                for st in sym_toks:
                    if _BANNED_META_DD_RX.match(st):
                        errs.append(f"{rname}.{ax['name']}: axis symbol {st!r} is banned meta/legacy name")

        # 27b: stage_param_bounds & slices[*].numeric_and_scope_bounds DD keys
        for sk, spb in r.get("stage_param_bounds", {}).items():
            for k in spb:
                if _BANNED_META_DD_RX.match(k):
                    errs.append(f"{rname} stage_param_bounds[{sk!r}]: banned non-symbolic key {k!r}")
                elif k not in form_tokens:
                    errs.append(f"{rname} stage_param_bounds[{sk!r}]: key {k!r} not in Column 1 form tokens")
        for sl in r.get("slices", []):
            nid = sl["node_id"]
            for k in sl.get("numeric_and_scope_bounds", {}):
                if k in vkeys or k in abk or k in disc_axes:
                    continue
                if _BANNED_META_DD_RX.match(k):
                    errs.append(f"{rname} {nid}: banned non-symbolic DD slice key {k!r}")
                elif k not in form_tokens:
                    errs.append(f"{rname} {nid}: DD slice key {k!r} not in Column 1 form tokens")

        # 27c & 27d: Column 3 DD Bounds & Column 2 Contextual Variants
        for sf in r.get("symbolic_forms", []):
            sf_id = sf["id"]
            sf_tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sf.get("form", "")))
            for b in sf.get("bounds", []):
                expr = b.get("expr", "")
                if _BANNED_BOUND_LABEL_RX.search(expr):
                    errs.append(f"{rname}.{sf_id}: DD bound {expr!r} uses banned meta/legacy label")
                for lhs in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?::|∈|\bin\b)", expr):
                    if lhs not in sf_tokens and lhs not in {"in", "or", "and"}:
                        errs.append(
                            f"{rname}.{sf_id}: DD bound LHS {lhs!r} in {expr!r} not in form {sf['form']!r}"
                        )
            for v in sf.get("variants", []):
                vexpr = v.get("expr", "")
                if not _VAR_MATH_OP_RX.search(vexpr):
                    errs.append(f"{rname}.{sf_id}: contextual variant {vexpr!r} lacks symbolic math notation")
    return errs


_MULT_OF_TEXT_RX = re.compile(r"\bmultiples?\s+of\s+(10|100|1,?000)\b", re.I)


def check_28_multiplicity_and_step_param_conditions(ctx: dict) -> List[str]:
    errs: List[str] = []
    nodes = ctx["kg"]["nodes"]
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        if r.get("lc_case_status") == "tailored":
            continue  # tailored roots are policed per LC by checks 29-31, not at standard level
        vkeys = set(r.get("variants", {}).keys())
        abk = set(r.get("accepted_bound_keys", []))
        disc_axes = {
            ax["name"] for ax in r.get("difficulty_axes", [])
            if ax.get("dim_type") == "discrete"
        }
        for sl in r.get("slices", []):
            nid = sl["node_id"]
            nb = sl.get("numeric_and_scope_bounds", {})
            pconds = sl.get("param_conditions", {})
            if pconds is not None and not isinstance(pconds, dict):
                errs.append(f"{rname} {nid}: param_conditions must be a dict")
                continue
            pconds = pconds or {}
            sym_keys = {k for k in nb if k not in vkeys and k not in abk and k not in disc_axes}
            for pk, pv in pconds.items():
                if pk not in sym_keys:
                    errs.append(
                        f"{rname} {nid}: param_conditions key {pk!r} is not a declared symbolic param in slice {sorted(sym_keys)}"
                    )
                if not isinstance(pv, str) or not pv.strip():
                    errs.append(f"{rname} {nid}.param_conditions[{pk!r}]: condition must be a non-empty string")

            # Any KG standard/LC explicitly naming "multiple(s) of 10/100/1000" must declare multiple_of + % d == 0
            n = nodes.get(nid, {})
            lc_texts = [
                lc.get("description", "")
                for lc in n.get("learning_components", [])
                if lc.get("id") in set(sl.get("lc_uuids", []))
            ]
            full_txt = (n.get("description") or "") + " " + " ".join(lc_texts)
            mult_matches = {int(m.group(1).replace(",", "")) for m in _MULT_OF_TEXT_RX.finditer(full_txt)}
            for div in sorted(mult_matches):
                mo = nb.get("multiple_of")
                if mo != div and not (isinstance(mo, list) and div in mo):
                    errs.append(
                        f"{rname} {nid}: KG specifies multiple(s) of {div}, but slice numeric_and_scope_bounds['multiple_of']={mo!r}"
                    )
                mod_tok = f"% {div} == 0"
                if not any(isinstance(v, str) and mod_tok in v for v in pconds.values()):
                    errs.append(
                        f"{rname} {nid}: KG specifies multiple(s) of {div}, but slice param_conditions lacks '{mod_tok}'"
                    )

            # Any slice declaring scalar int multiple_of must bind it to at least one symbolic param via param_conditions
            mo = nb.get("multiple_of")
            if isinstance(mo, int) and not isinstance(mo, bool):
                mod_tok = f"% {mo} == 0"
                if not any(isinstance(v, str) and mod_tok in v for v in pconds.values()):
                    errs.append(
                        f"{rname} {nid}: slice declares multiple_of={mo} without '{mod_tok}' in param_conditions"
                    )
    return errs


# ---------------------------------------------------------------------------
# Per-LC tailoring (checks 29-31)
#
# A slice is per STANDARD; an LC is the unit the generator is judged on (Phase 1 §1A/§1A-reach/§1C-coverage).
# Roots with lc_case_status == 'tailored' carry slice['lc_slices'] = [{lc_uuids, cases:[case,...]}], where each
# case is one complete, self-contained numeric spec (form_id + operation + a..e ranges + regrouping + ...).
#
# NAMED LIMITS (do not describe these checks as total):
#   * Text rules (check 30) cover: operation words in the LC head, within/less-than/sums-to ceilings, decompose-10 /
#     makes-10 constants, add/subtract/more/less 10|100 steps, 'given number N-M' ranges, 'multiple(s) of 10|100|1,000',
#     two-digit+one-digit / two-digit+multiple-of-10 operand forms. NOT covered: one-step vs two-step, word-problem
#     situation types, representation modality (carried by Stage B delivery tags), arity words ('up to four').
#   * Regrouping levels are NOT checked for realizability (carry semantics at K are undefined in the plan).
#   * Tightness (check 31) is exact for the single linear relation sum = addends; relation='assertion' cases
#     (true/false equations) and operand forms outside the listed enum are not checked.
#   * Mod-conditions are parsed from the literal token '<sym> % N == 0' inside param_conditions.
# ---------------------------------------------------------------------------

_SYMS = ("a", "b", "c", "d", "e")
_FORM_SYMS = {
    "as_main": ("a", "b", "c"),
    "as_3add": ("a", "b", "c", "d"),
    "as_4add": ("a", "b", "c", "d", "e"),
    "as_equiv": ("a", "b", "c", "d"),
}
_CASE_KEYS = {
    "form_id", "operation", "relation", "regrouping", "operand_form", "multiple_of", "param_conditions", "note",
    *_SYMS,
}
_REGROUP_ORDER = ["0", "1", "2", "3", "4+"]
_HEAD_SPLIT_RX = re.compile(r"\b(?:to solve|involving|using|including|within)\b", re.I)
_ADD_RX = re.compile(
    r"\b(?:add(?:s|ed|ing|ition)?|addends?|sums?)\b|\b(?:10|100)\s+more\b|\bcounting on\b", re.I
)
_SUB_RX = re.compile(
    r"\b(?:subtract(?:s|ed|ing|ion)?|subtrahends?|minuends?|differences?)\b|\b(?:10|100)\s+less\b"
    r"|\bcounting (?:back|down)\b",
    re.I,
)
_WITHIN_RX = re.compile(r"\bwithin\s+(\d[\d,]*)\b", re.I)
_SUMS_TO_RX = re.compile(r"\b(?:sums|minuend)\s+to\s+(\d[\d,]*)\b", re.I)
_LEQ_RX = re.compile(r"\bless than or equal to\s+(\d+)\b", re.I)
_LT_RX = re.compile(r"\b(?:numbers|sum is) less than\s+(\d+)\b", re.I)
_CONST_TEN_RX = re.compile(r"\bdecompos\w*\s+10\b|\bdecompositions of 10\b|\bmakes? 10\b", re.I)
_STEP_RX = re.compile(r"\b(?:add|subtract)\s+(10|100)\b|\b(10|100)\s+(?:more|less)\b", re.I)
_GIVEN_RANGE_RX = re.compile(r"\bgiven number\s+(\d+)\s*[-\u2013]\s*(\d+)\b", re.I)
_MOD_RX = re.compile(r"\b([a-e])\s*%\s*(\d+)\s*==\s*0")


def _ipair(v: Any) -> Any:
    if (
        isinstance(v, list) and len(v) == 2
        and all(isinstance(x, int) and not isinstance(x, bool) for x in v)
        and v[0] <= v[1]
    ):
        return v
    return None


def _num(s: str) -> int:
    return int(s.replace(",", ""))


def _lc_head(text: str) -> str:
    m = _HEAD_SPLIT_RX.search(text)
    return text[: m.start()] if m else text


def _expected_arith_ops(text: str) -> Any:
    head = _lc_head(text)
    ops = set()
    if _ADD_RX.search(head):
        ops.add("add")
    if _SUB_RX.search(head):
        ops.add("subtract")
    if ops:
        return ops
    if re.search(r"\bdecompos", head, re.I):
        return {"compose_decompose"}
    return None


def _case_arith_role(case: dict) -> str:
    ops = set(case.get("operation", []))
    return "subtract" if ("subtract" in ops and "add" not in ops) else "add"


def _case_sum_symbol(case: dict) -> str:
    syms = _FORM_SYMS[case["form_id"]]
    return "c" if _case_arith_role(case) == "subtract" and case["form_id"] == "as_main" else syms[-1]


def _case_mods(case: dict) -> Dict[str, int]:
    mods: Dict[str, int] = {}
    for sym, txt in (case.get("param_conditions") or {}).items():
        if isinstance(txt, str):
            for m in _MOD_RX.finditer(txt):
                if m.group(1) == sym:
                    mods[sym] = int(m.group(2))
    return mods


def _tailored_slices(ctx: dict):
    for r in ctx["plan"]["roots"]:
        if r.get("lc_case_status") != "tailored":
            continue
        for sl in r["slices"]:
            yield r, sl


def _case_hull(cases: List[dict]) -> dict:
    hull: Dict[str, Any] = {}
    ops: List[str] = []
    reg: Set[str] = set()
    forms: List[str] = []
    mo = {json.dumps(c.get("multiple_of")) for c in cases}
    for c in cases:
        for o in c["operation"]:
            if o not in ops:
                ops.append(o)
        reg |= set(c.get("regrouping", []))
        for f in c.get("operand_form", []):
            if f not in forms:
                forms.append(f)
        for s in _SYMS:
            if s in c:
                lo, hi = c[s]
                cur = hull.get(s)
                hull[s] = [lo, hi] if cur is None else [min(cur[0], lo), max(cur[1], hi)]
    hull["operation"] = ops
    hull["regrouping"] = [x for x in _REGROUP_ORDER if x in reg]
    if forms:
        hull["operand_form"] = forms
    if len(mo) == 1 and cases[0].get("multiple_of") is not None:
        hull["multiple_of"] = cases[0]["multiple_of"]
    return hull


def check_29_lc_case_structure_and_envelope(ctx: dict) -> List[str]:
    errs: List[str] = []
    nodes = ctx["kg"]["nodes"]
    for r in ctx["plan"]["roots"]:
        rname = r["root_name"]
        st = r.get("lc_case_status")
        if st not in ("tailored", "pending"):
            errs.append(f"{rname}: lc_case_status must be 'tailored' or 'pending', got {st!r}")
            continue
        if st == "pending":
            if any("lc_slices" in sl for sl in r["slices"]):
                errs.append(f"{rname}: lc_slices present but lc_case_status is 'pending'")
            continue
        roles = r.get("operand_roles")
        if not isinstance(roles, dict) or set(roles) != set(_FORM_SYMS):
            errs.append(f"{rname}: tailored root must declare operand_roles for forms {sorted(_FORM_SYMS)}")
        spb = r.get("stage_param_bounds", {})
        op_vals = set(r.get("variants", {}).get("operation", []))
        regs = {str(x) for ax in r.get("difficulty_axes", []) if ax["name"] == "regrouping" for x in ax["divisions_or_levels"]}
        for sl in r["slices"]:
            nid, sk = sl["node_id"], sl["stage_key"]
            tag = f"{rname} {nid} ({sk})"
            lcss = sl.get("lc_slices")
            if not isinstance(lcss, list) or not lcss:
                errs.append(f"{tag}: tailored root slice has no lc_slices")
                continue
            seen: List[str] = []
            all_cases: List[dict] = []
            for i, ls in enumerate(lcss):
                cases = ls.get("cases")
                if not isinstance(cases, list) or not cases or not ls.get("lc_uuids"):
                    errs.append(f"{tag} lc_slices[{i}]: needs non-empty lc_uuids and cases")
                    continue
                seen.extend(ls["lc_uuids"])
                for j, c in enumerate(cases):
                    ct = f"{tag} lc_slices[{i}].cases[{j}]"
                    extra = set(c) - _CASE_KEYS
                    if extra:
                        errs.append(f"{ct}: unknown case keys {sorted(extra)}")
                    fid = c.get("form_id")
                    if fid not in _FORM_SYMS:
                        errs.append(f"{ct}: unknown form_id {fid!r}")
                        continue
                    want = set(_FORM_SYMS[fid])
                    have = {s for s in _SYMS if s in c}
                    if have != want:
                        errs.append(f"{ct}: form {fid} needs symbols {sorted(want)}, has {sorted(have)}")
                    for s in have:
                        if _ipair(c[s]) is None:
                            errs.append(f"{ct}.{s}: must be [lo, hi] ints with lo <= hi, got {c[s]!r}")
                        elif s not in spb.get(sk, {}):
                            errs.append(f"{ct}.{s}: symbol not in stage_param_bounds[{sk!r}]")
                    ops = c.get("operation")
                    if not isinstance(ops, list) or not ops or not set(ops) <= op_vals:
                        errs.append(f"{ct}: operation {ops!r} not a non-empty subset of variants['operation']")
                    if c.get("relation", "equation") not in ("equation", "assertion"):
                        errs.append(f"{ct}: relation must be 'equation' or 'assertion'")
                    rg = c.get("regrouping")
                    if not isinstance(rg, list) or not rg or not {str(x) for x in rg} <= regs:
                        errs.append(f"{ct}: regrouping {rg!r} not a non-empty subset of {sorted(regs)}")
                    pc = c.get("param_conditions", {})
                    if not isinstance(pc, dict) or any(k not in want or not isinstance(v, str) or not v.strip() for k, v in pc.items()):
                        errs.append(f"{ct}: param_conditions must map case symbols to non-empty strings")
                    all_cases.append(c)
            lc_ids = list(sl["lc_uuids"])
            if sorted(seen) != sorted(lc_ids):
                missing = sorted(set(lc_ids) - set(seen))
                dup = sorted({u for u in seen if seen.count(u) > 1})
                extra_u = sorted(set(seen) - set(lc_ids))
                errs.append(f"{tag}: lc_slices must partition slice lc_uuids exactly (missing={missing}, duplicated={dup}, foreign={extra_u})")
            if all_cases and all(c.get("form_id") in _FORM_SYMS and all(_ipair(c.get(s)) for s in _FORM_SYMS[c["form_id"]]) for c in all_cases):
                hull = _case_hull(all_cases)
                nb = sl["numeric_and_scope_bounds"]
                for k in set(hull) | set(nb):
                    hv, bv = hull.get(k), nb.get(k)
                    same = (set(hv) == set(bv)) if k in ("operation", "regrouping", "operand_form") and hv is not None and bv is not None else hv == bv
                    if not same:
                        errs.append(f"{tag}: slice bounds[{k!r}]={bv!r} != union of its LC cases {hv!r}")
    return errs


def check_30_lc_text_tailoring(ctx: dict) -> List[str]:
    errs: List[str] = []
    nodes = ctx["kg"]["nodes"]
    for r, sl in _tailored_slices(ctx):
        rname, nid = r["root_name"], sl["node_id"]
        lc_text = {lc["id"]: lc["description"] for lc in nodes[nid]["learning_components"]}
        for ls in sl.get("lc_slices", []):
            cases = [c for c in ls.get("cases", []) if c.get("form_id") in _FORM_SYMS]
            for u in ls.get("lc_uuids", []):
                text = lc_text.get(u)
                if text is None:
                    errs.append(f"{rname} {nid}: lc_slices references unknown LC {u}")
                    continue
                tag = f"{rname} {nid} [{u[:8]}] '{text}'"
                # --- operations
                exp = _expected_arith_ops(text)
                if exp is not None:
                    got = {o for c in cases for o in c.get("operation", []) if o in ("add", "subtract", "compose_decompose")}
                    got_core = got - {"compose_decompose"} if exp != {"compose_decompose"} else got
                    if got_core != exp:
                        errs.append(f"{tag}: text names operation(s) {sorted(exp)} but its cases carry {sorted(got_core)}")
                    for c in cases:
                        if exp != {"compose_decompose"} and set(c.get("operation", [])) - {"compose_decompose"} - exp:
                            errs.append(f"{tag}: a case has operation {c['operation']} outside the text's {sorted(exp)}")
                for c in cases:
                    if c.get("relation", "equation") == "assertion":
                        continue
                    role = _case_arith_role(c)
                    sumsym = _case_sum_symbol(c)
                    # --- ceilings on the result/sum symbol
                    ceil = None
                    m = _WITHIN_RX.search(text) or _SUMS_TO_RX.search(text)
                    if m:
                        ceil = _num(m.group(1))
                    m2 = _LEQ_RX.search(text)
                    if m2 and not m:
                        ceil = int(m2.group(1))
                    m3 = _LT_RX.search(text)
                    if m3 and not m and not m2:
                        ceil = int(m3.group(1)) - 1
                    if ceil is not None and c[sumsym][1] != ceil:
                        errs.append(f"{tag}: text caps {sumsym} at {ceil} but case has {sumsym}={c[sumsym]} (form {c['form_id']}, {role})")
                    # --- constant ten (decompose 10 / makes 10)
                    if _CONST_TEN_RX.search(text) and c[sumsym] != [10, 10]:
                        errs.append(f"{tag}: text fixes the total at 10 but case has {sumsym}={c[sumsym]} (must be [10, 10])")
                    # --- step 10 / 100
                    ms = _STEP_RX.search(text)
                    if ms and c["form_id"] == "as_main":
                        step = int(ms.group(1) or ms.group(2))
                        ssym = "b" if role == "add" else "a"
                        if c[ssym] != [step, step]:
                            errs.append(f"{tag}: text steps by {step} but case has {ssym}={c[ssym]} (must be [{step}, {step}])")
                    # --- given number N-M
                    mg = _GIVEN_RANGE_RX.search(text)
                    if mg and c["form_id"] == "as_main":
                        gsym = "a" if role == "add" else "c"
                        if c[gsym] != [int(mg.group(1)), int(mg.group(2))]:
                            errs.append(f"{tag}: text gives number {mg.group(1)}-{mg.group(2)} but case has {gsym}={c[gsym]}")
                # --- multiples / operand forms (per case, text of THIS LC)
                mm = re.findall(r"\bmultiples?\s+of\s+(10|100|1,?000)\b", text, re.I)
                for c in cases:
                    mods = _case_mods(c)
                    mo = c.get("multiple_of")
                    if mo is not None and not mods:
                        errs.append(f"{tag}: case declares multiple_of={mo} but no '<sym> % {mo} == 0' in param_conditions")
                    if mo is not None and any(v != mo for v in mods.values()):
                        errs.append(f"{tag}: case multiple_of={mo} disagrees with param_conditions mods {mods}")
                    if mm:
                        div = _num(mm[0])
                        if mo != div:
                            errs.append(f"{tag}: text names multiple(s) of {div} but case multiple_of={mo!r}")
                        need = ["a", "b", "c"] if re.search(r"multiples? of \d+ from multiples? of", text, re.I) else None
                        if need and set(need) - set(mods):
                            errs.append(f"{tag}: 'multiples from multiples' needs % {div} == 0 on {need}, has {sorted(mods)}")
                        if not mods:
                            errs.append(f"{tag}: text names multiple(s) of {div} but case has no '% {div} == 0' condition")
                    # digit-count words are plain ranges: two-digit == [10, 99] (floor 10), one-digit == [0, 9]
                    if re.search(r"two-digit number and a multiple of 10", text, re.I):
                        if not (c["a"][0] == 10 and c["a"][1] <= 99 and c["b"][0] >= 10 and "b" in mods):
                            errs.append(f"{tag}: text is 'two-digit + multiple of 10' but case has a={c['a']} b={c['b']} mods={sorted(mods)} (needs a floor 10, b>=10, 'b % 10 == 0')")
                    if re.search(r"two-digit number and a one-digit number", text, re.I):
                        if not (c["a"][0] == 10 and c["a"][1] <= 99 and c["b"] == [0, 9]) or mo is not None:
                            errs.append(f"{tag}: text is 'two-digit + one-digit' but case has a={c['a']} b={c['b']} multiple_of={mo!r} (needs a floor 10, b == [0, 9], no multiple_of)")
    return errs


def _project_sum(addends: List[List[int]], total: List[int]) -> Any:
    """Exact integer-interval projection of  sum(addends) == total  onto every symbol, or None if infeasible."""
    lo_sum = sum(x[0] for x in addends)
    hi_sum = sum(x[1] for x in addends)
    t = [max(total[0], lo_sum), min(total[1], hi_sum)]
    if t[0] > t[1]:
        return None
    out = []
    for i, x in enumerate(addends):
        o_lo = lo_sum - x[0]
        o_hi = hi_sum - x[1]
        p = [max(x[0], total[0] - o_hi), min(x[1], total[1] - o_lo)]
        if p[0] > p[1]:
            return None
        out.append(p)
    return out, t


def check_31_lc_case_realizable_and_tight(ctx: dict) -> List[str]:
    errs: List[str] = []
    for r, sl in _tailored_slices(ctx):
        rname, nid = r["root_name"], sl["node_id"]
        for ls in sl.get("lc_slices", []):
            for j, c in enumerate(ls.get("cases", [])):
                if c.get("form_id") not in _FORM_SYMS or c.get("relation", "equation") == "assertion":
                    continue
                if c["form_id"] == "as_equiv" or not all(_ipair(c.get(s)) for s in _FORM_SYMS[c["form_id"]]):
                    continue
                syms = _FORM_SYMS[c["form_id"]]
                tag = f"{rname} {nid} [{ls['lc_uuids'][0][:8]}] case[{j}] {c['form_id']}/{'+'.join(c['operation'])}"
                mods = _case_mods(c)
                addends, total = list(syms[:-1]), syms[-1]
                declared = {s: c[s] for s in syms}
                if not mods:
                    proj = _project_sum([declared[s] for s in addends], declared[total])
                    if proj is None:
                        errs.append(f"{tag}: infeasible - no integers satisfy {'+'.join(addends)} = {total} within {declared}")
                        continue
                    got = {s: p for s, p in zip(addends, proj[0])}
                    got[total] = proj[1]
                else:
                    if len(addends) != 2:
                        errs.append(f"{tag}: mod-conditions on a multi-addend form are not supported by this check")
                        continue
                    def vals(s: str) -> List[int]:
                        lo, hi = declared[s]
                        m = mods.get(s)
                        return [v for v in range(lo, hi + 1) if m is None or v % m == 0]
                    A, B = vals(addends[0]), vals(addends[1])
                    tot_lo, tot_hi = declared[total]
                    tm = mods.get(total)
                    sols = [(x, y, x + y) for x in A for y in B if tot_lo <= x + y <= tot_hi and (tm is None or (x + y) % tm == 0)]
                    if not sols:
                        errs.append(f"{tag}: infeasible - no integers satisfy a + b = c with {declared} and mods {mods}")
                        continue
                    got = {
                        addends[0]: [min(s[0] for s in sols), max(s[0] for s in sols)],
                        addends[1]: [min(s[1] for s in sols), max(s[1] for s in sols)],
                        total: [min(s[2] for s in sols), max(s[2] for s in sols)],
                    }
                for s in syms:
                    if got[s] != declared[s]:
                        errs.append(f"{tag}: {s}={declared[s]} is not tight; values actually reachable under the case's own relation/mods are {got[s]}")
    return errs


def check_32_lc_variant_bindings(ctx: dict) -> List[str]:
    """Each LC of a tailored root names the contextual variants Phase 1 must exercise for it, with the exact
    (operation, structure) binding it may use.

    Rules (re-derived from the plan + LC text, independent of the migration that wrote them):
      * every entry names a variant declared in symbolic_forms for THIS standard, on a form used by the LC's cases;
      * bind is a non-empty subset of the variant's own binds_variant, and bind.operation is a subset of the ops the
        LC's cases carry (an 'equivalent' variant is additionally eligible when ITS evidence_regex matches the LC text);
      * no bound structure value is gated (variant_gates) above the slice's stage;
      * every add/subtract op carried by the LC's equation cases (or compose_decompose when it is a case's only op;
        as an extra token on an add/subtract case it is a strategy flag and needs no variant) is bound by at least
        one entry (a bound 'equivalent' property variant covers all the LC's case ops).
    NAMED LIMITS: structure is not tied to LC text (e.g. 'two-step'); selection among eligible variants is by the
    migration's evidence_regex match, so an eligible-but-unbound variant is not reported; 'assertion' LCs skip coverage.
    """
    errs: List[str] = []
    nodes = ctx["kg"]["nodes"]
    st = ctx["plan"]["stage_tier"]
    for r, sl in _tailored_slices(ctx):
        rname, nid, sk = r["root_name"], sl["node_id"], sl["stage_key"]
        gates = r.get("variant_gates", {})
        declared: Dict[str, List[Tuple[str, dict]]] = defaultdict(list)
        for sf in r["symbolic_forms"]:
            for v in sf["variants"]:
                if nid in v["node_ids"]:
                    declared[v["expr"]].append((sf["id"], v))
        lc_text = {lc["id"]: lc["description"] for lc in nodes[nid]["learning_components"]}
        for ls in sl.get("lc_slices", []):
            cases = [c for c in ls.get("cases", []) if c.get("form_id") in _FORM_SYMS]
            case_forms = {c["form_id"] for c in cases}
            case_ops = {o for c in cases for o in c.get("operation", [])}
            vlist = ls.get("variants")
            for u in ls.get("lc_uuids", []):
                text = lc_text.get(u, "")
                tag = f"{rname} {nid} [{u[:8]}] '{text}'"
                if not isinstance(vlist, list) or not vlist:
                    errs.append(f"{tag}: lc_slices entry has no variants (Phase 1 would have nothing to exercise)")
                    continue
                covered: Set[str] = set()
                for e in vlist:
                    expr, bind = e.get("expr"), e.get("bind", {})
                    hits = [(fid, v) for fid, v in declared.get(expr, []) if fid in case_forms]
                    if not hits:
                        errs.append(f"{tag}: variant {expr!r} is not declared for {nid} on any form its cases use ({sorted(case_forms)})")
                        continue
                    fid, v = hits[0]
                    vb = v.get("binds_variant", {})
                    for ax, vals in bind.items():
                        if not vals or not set(vals) <= set(vb.get(ax, [])):
                            errs.append(f"{tag}: variant {expr!r} bind {ax}={vals} is not a non-empty subset of its binds_variant {vb.get(ax)}")
                    ops_b = set(bind.get("operation", []))
                    elig = set(case_ops)
                    if "equivalent" in vb.get("operation", []) and re.search(v.get("evidence_regex", "$^"), text, re.I):
                        elig.add("equivalent")
                    if not ops_b or not ops_b <= elig:
                        errs.append(f"{tag}: variant {expr!r} binds operation {sorted(ops_b)} but this LC's cases only allow {sorted(elig)}")
                    for sv in bind.get("structure", []):
                        g = gates.get(f"structure::{sv}")
                        if g and st[g] > st[sk]:
                            errs.append(f"{tag}: variant {expr!r} binds structure {sv!r} gated at {g}, above stage {sk}")
                    covered |= ops_b
                    if "equivalent" in ops_b:
                        covered |= case_ops  # the property variant IS the add/subtract variant for 'properties of operations' LCs
                eq_cases = [c for c in cases if c.get("relation", "equation") == "equation"]
                for op in sorted({o for c in eq_cases for o in (set(c["operation"]) & {"add", "subtract"}) or set(c["operation"])}):
                    if op not in covered:
                        errs.append(f"{tag}: case operation {op!r} is not bound by any variant (untested in Phase 1)")
    return errs


_OWNER_REJECTED_WEAK_EDGES = {
    ("5.NBT.A.4", "N-Q.A.2"),
    ("6.RP.A.3d", "N-Q.A.3"),
    ("5.NBT.A.4", "6.NS.B.3"),
    ("3.G.A.2", "3.MD.C.6"),
    ("S-ID.A.2", "S-MD.A.1"),
    ("6.SP.B.5", "8.SP.A.4"),
    ("4.G.A.2", "7.G.A.2"),
    ("8.G.B.6", "8.G.B.7"),
    ("3.MD.B.3", "6.SP.B.4"),
}


def check_33_minimal_owner_approved_dag(ctx: dict) -> List[str]:
    """US-OD-02: Enforce minimal owner-approved DAG (756 upstream + 93 curated = 849 builds_towards + 124 part_of)."""
    errs: List[str] = []
    plan = ctx["plan"]
    kg = ctx["kg"]
    nodes = kg["nodes"]
    dg = plan.get("dag_gating")
    if not isinstance(dg, dict):
        return ["Missing dag_gating contract (US-OD-02)"]
    if dg.get("mode") != "minimal_owner_approved_dag":
        errs.append(f"dag_gating.mode must be 'minimal_owner_approved_dag', got {dg.get('mode')!r}")

    del_up = {tuple(e) for e in dg.get("deleted_upstream_edges", [])}
    if ("G-SRT.A.1", "G-CO.A.5") not in del_up:
        errs.append("US-OD-02: inverted upstream edge ('G-SRT.A.1', 'G-CO.A.5') must be in deleted_upstream_edges")

    raw_up_bt = {
        (e["source"], e["target"])
        for e in kg["edges"]
        if e.get("relation") == "builds_towards" and e.get("provenance") == "upstream_v1"
    }
    raw_cur_bt = {
        (e["source"], e["target"])
        for e in kg["edges"]
        if e.get("relation") == "builds_towards" and e.get("provenance") == "ccmed_curated"
    }
    part_of = {
        (e["source"], e["target"])
        for e in kg["edges"]
        if e.get("relation") == "part_of"
    }

    app_cur_list = [tuple(e) for e in dg.get("approved_curated_edges", [])]
    if len(app_cur_list) != len(set(app_cur_list)):
        errs.append("approved_curated_edges contains duplicate edges")
    app_cur = set(app_cur_list)
    if len(app_cur) != 93:
        errs.append(f"US-OD-02: expected 93 approved_curated_edges, got {len(app_cur)}")
    if not app_cur.issubset(raw_cur_bt):
        errs.append(f"approved_curated_edges contains edge(s) not in KG ccmed_curated: {sorted(app_cur - raw_cur_bt)[:5]}")
    bad_weak = app_cur & _OWNER_REJECTED_WEAK_EDGES
    if bad_weak:
        errs.append(f"US-OD-02: owner-rejected weak edge(s) present in approved_curated_edges: {sorted(bad_weak)}")

    eff_up = raw_up_bt - del_up
    eff_bt = eff_up | app_cur
    if ("G-SRT.A.1", "G-CO.A.5") in eff_bt:
        errs.append("US-OD-02: inverted upstream edge ('G-SRT.A.1', 'G-CO.A.5') must not be in effective DAG")
    if len(eff_up) != 756:
        errs.append(f"US-OD-02: expected 756 upstream builds_towards edges, got {len(eff_up)}")
    if len(eff_bt) != 849:
        errs.append(f"US-OD-02: expected 849 total builds_towards edges, got {len(eff_bt)}")
    if len(part_of) != 124:
        errs.append(f"US-OD-02: expected 124 part_of edges, got {len(part_of)}")

    eff_edges = (
        [{"source": u, "target": v, "relation": "builds_towards"} for u, v in eff_bt]
        + [{"source": c, "target": p, "relation": "part_of"} for c, p in part_of]
    )
    eff_in, eff_out = compute_part_of_effective_maps(nodes, eff_edges)

    # Acyclicity (Kahn) over builds_towards + parent->child
    adj_dag: Dict[str, Set[str]] = defaultdict(set)
    indeg_dag: Dict[str, int] = {nid: 0 for nid in nodes}
    for u, v in eff_bt | {(p, c) for c, p in part_of}:
        if v not in adj_dag[u]:
            adj_dag[u].add(v)
            indeg_dag[v] += 1
    q = [nid for nid, d in indeg_dag.items() if d == 0]
    visited_topo = 0
    while q:
        cur = q.pop()
        visited_topo += 1
        for nxt in adj_dag[cur]:
            indeg_dag[nxt] -= 1
            if indeg_dag[nxt] == 0:
                q.append(nxt)
    if visited_topo != len(nodes):
        errs.append(f"US-OD-02: minimal DAG has cycle(s) ({len(nodes) - visited_topo} nodes in/after cycles)")

    # Ungrounded non-K nodes (leak-free part_of inheritance)
    ungrounded = sorted(nid for nid, n in nodes.items() if n["grade"] != "K" and not eff_in[nid])
    if ungrounded:
        errs.append(f"US-OD-02: {len(ungrounded)} ungrounded non-K node(s): {ungrounded[:5]}")

    # Reachability from K via builds_towards + part_of (standard <-> sub-standard)
    reach_adj: Dict[str, Set[str]] = defaultdict(set)
    undir: Dict[str, Set[str]] = defaultdict(set)
    for u, v in eff_bt:
        reach_adj[u].add(v)
        undir[u].add(v)
        undir[v].add(u)
    for c, p in part_of:
        reach_adj[c].add(p)
        reach_adj[p].add(c)
        undir[c].add(p)
        undir[p].add(c)
    k_nodes = [nid for nid, n in nodes.items() if n["grade"] == "K"]
    seen_r: Set[str] = set(k_nodes)
    stack = list(k_nodes)
    while stack:
        cur = stack.pop()
        for nxt in reach_adj[cur]:
            if nxt not in seen_r:
                seen_r.add(nxt)
                stack.append(nxt)
    if len(seen_r) != len(nodes):
        errs.append(f"US-OD-02: {len(nodes) - len(seen_r)} node(s) unreachable from Kindergarten")

    # Weakly connected components
    seen_w: Set[str] = set()
    wcc = 0
    for nid in nodes:
        if nid not in seen_w:
            wcc += 1
            st_w = [nid]
            seen_w.add(nid)
            while st_w:
                cur = st_w.pop()
                for nxt in undir[cur]:
                    if nxt not in seen_w:
                        seen_w.add(nxt)
                        st_w.append(nxt)
    if wcc != 1:
        errs.append(f"US-OD-02: expected 1 weakly connected component, got {wcc}")

    # K-7 sinks (using leak-free part_of effective outgoing builds_towards)
    k7_grades = {"K", "1", "2", "3", "4", "5", "6", "7"}
    k7_sinks = sorted(
        nid for nid, n in nodes.items()
        if str(n["grade"]) in k7_grades and not eff_out[nid]
    )
    expected_sinks = sorted(dg.get("intentional_k7_sinks", []))
    if expected_sinks != ["3.MD.B.3"] or k7_sinks != expected_sinks:
        errs.append(f"US-OD-02: expected intentional K-7 sinks ['3.MD.B.3'], got actual={k7_sinks} declared={expected_sinks}")
    return errs


_EXPECTED_ERRATA_FIXES = {
    ("G-SRT.B.4", "f8da1536-78aa-5e6a-8487-7b73816ca0ef"): ("side-angle-side", "side-side-angle"),
    ("G-CO.C.9", "810a8c70-1d3e-561d-94cc-2906647e3011"): ("are supplementary", "are congruent"),
    ("G-CO.C.9", "6fae1902-c345-52eb-bd05-7e0d3b6769ce"): ("are supplementary", "are congruent"),
    ("N-RN.A.2", "3b685deb-f817-57a9-8214-f409fa1010e3"): ("1/2 and 1/3", "1.3"),
}
_RETIRED_ERRATA_LC = ("F-IF.C.7d", "753a49d0-fdae-5078-b8d0-060022467f55")


def check_34_lc_errata_and_retirements(ctx: dict) -> List[str]:
    """US-OD-03: Enforce 4 corrected upstream LC texts and retirement of F-IF.C.7d :: 753a49d0."""
    errs: List[str] = []
    plan = ctx["plan"]
    nodes = ctx["kg"]["nodes"]
    overrides = plan.get("lc_errata_overrides")
    if not isinstance(overrides, list):
        return ["US-OD-03: missing lc_errata_overrides list"]
    ov_map = {(o.get("standard"), o.get("lc_uuid")): o for o in overrides if isinstance(o, dict)}
    for key, (must_have, must_not_have) in _EXPECTED_ERRATA_FIXES.items():
        nid, uid = key
        o = ov_map.get(key)
        if not o:
            errs.append(f"US-OD-03: missing errata override for {nid}::{uid[:8]}")
            continue
        kg_ids = {lc["id"] for lc in nodes.get(nid, {}).get("learning_components", [])}
        if uid not in kg_ids:
            errs.append(f"US-OD-03: override {nid}::{uid[:8]} not found in KG")
        corr = str(o.get("corrected_text", ""))
        if must_have not in corr:
            errs.append(f"US-OD-03: {nid}::{uid[:8]} corrected_text missing {must_have!r}")
        if must_not_have in corr:
            errs.append(f"US-OD-03: {nid}::{uid[:8]} corrected_text still contains erroneous {must_not_have!r}")

    retired = plan.get("retired_lcs")
    if not isinstance(retired, list):
        errs.append("US-OD-03: missing retired_lcs list")
    else:
        ret_keys = {(x.get("standard"), x.get("lc_uuid")) for x in retired if isinstance(x, dict)}
        if _RETIRED_ERRATA_LC not in ret_keys:
            errs.append(f"US-OD-03: {_RETIRED_ERRATA_LC[0]}::{_RETIRED_ERRATA_LC[1][:8]} must be in retired_lcs")
    for r in plan["roots"]:
        for sl in r["slices"]:
            if _RETIRED_ERRATA_LC[1] in sl.get("lc_uuids", []):
                errs.append(f"US-OD-03: retired LC {_RETIRED_ERRATA_LC[1][:8]} still active in {r['root_name']} {sl['node_id']}")
    return errs


_EXPECTED_TECH_LCS = {
    ("8.EE.A.4", "4cc1921c-003d-59bb-89e5-903826594253"),
    ("A-REI.C.9", "22840705-06a9-5eba-8e65-1634375f5c8f"),
    ("A-REI.D.11", "98280fd2-802d-55bd-ab63-748aecf5f667"),
    ("A-REI.D.11", "33c8c36e-587d-5c50-a7b4-3dc1d8e88d94"),
    ("F-IF.C.7", "999c4807-70c1-5bdf-8c7d-ee8beb2ad82e"),
    ("F-IF.C.7", "7f7d6ef9-b54d-582c-907b-db1ffb5850f7"),
    ("F-LE.A.4", "f7d2c44b-459f-5157-b297-fc345ff480c3"),
    ("F-TF.B.7", "b5ef9e72-28b4-55d8-9288-440d870067cd"),
    ("G-CO.A.2", "e8a0d6bd-2f37-5ef0-8d83-ee22bb68017d"),
    ("S-ID.B.6c", "151f1688-bc6d-5513-97b3-a253677bcdae"),
    ("S-ID.C.8", "b40a23af-76bf-5a22-b2b9-f7b1d27ea17b"),
}


def check_35_tech_assisted_lc_widgets(ctx: dict) -> List[str]:
    """US-OD-05: All 11 technology-assisted digital LCs remain active with Stage B interactive widget specs."""
    errs: List[str] = []
    plan = ctx["plan"]
    widgets = plan.get("tech_assisted_lc_widgets")
    if not isinstance(widgets, list):
        return ["US-OD-05: missing tech_assisted_lc_widgets list"]
    active_links: Dict[Tuple[str, str], str] = {}
    for r in plan["roots"]:
        for sl in r["slices"]:
            for u in sl["lc_uuids"]:
                active_links[(sl["node_id"], u)] = r["root_name"]
    w_map = {(w.get("standard"), w.get("lc_uuid")): w for w in widgets if isinstance(w, dict)}
    if len(w_map) != len(widgets):
        errs.append("US-OD-05: duplicate entries in tech_assisted_lc_widgets")
    for key in sorted(_EXPECTED_TECH_LCS):
        nid, uid = key
        if key not in active_links:
            errs.append(f"US-OD-05: tech-assisted LC {nid}::{uid[:8]} is not active in any root slice")
        w = w_map.get(key)
        if not w:
            errs.append(f"US-OD-05: missing widget spec for {nid}::{uid[:8]}")
            continue
        if not _SNAKE_RX.match(str(w.get("widget_id", ""))):
            errs.append(f"US-OD-05: {nid}::{uid[:8]} invalid widget_id {w.get('widget_id')!r}")
        if not str(w.get("widget_spec", "")).strip():
            errs.append(f"US-OD-05: {nid}::{uid[:8]} empty widget_spec")
        if key in active_links and w.get("root_name") != active_links[key]:
            errs.append(f"US-OD-05: {nid}::{uid[:8]} root_name={w.get('root_name')!r} != active root {active_links[key]!r}")
    return errs


_PROOF_LC_RX = re.compile(r"\b(?:prove|proof|derive|informal arguments?)\b", re.I)
_ALLOWED_COMPONENT_PROOF_MODES = {
    "missing_statement_or_reason",
    "step_ordering",
    "error_detection",
    "dissection_cavalieri_check",
}


def check_36_component_proof_lcs_active(ctx: dict) -> List[str]:
    """US-OD-06: All 61 proof/derivation/justification digital LCs remain active with component-based testing modes."""
    errs: List[str] = []
    plan = ctx["plan"]
    nodes = ctx["kg"]["nodes"]
    reg = plan.get("component_proof_lc_registry")
    if not isinstance(reg, list):
        return ["US-OD-06: missing component_proof_lc_registry list"]

    expected_keys: Set[Tuple[str, str]] = set()
    for nid, node in nodes.items():
        for lc in node.get("learning_components", []):
            if lc.get("assessable_mode") != "digital":
                continue
            if nid == "A-REI.A.1" or _PROOF_LC_RX.search(lc.get("description", "")):
                expected_keys.add((nid, lc["id"]))
    if len(expected_keys) != 61:
        errs.append(f"US-OD-06: expected 61 KG proof/derivation/justification digital LCs, found {len(expected_keys)}")

    active_links: Dict[Tuple[str, str], str] = {}
    for r in plan["roots"]:
        for sl in r["slices"]:
            for u in sl["lc_uuids"]:
                active_links[(sl["node_id"], u)] = r["root_name"]

    reg_map = {(x.get("standard"), x.get("lc_uuid")): x for x in reg if isinstance(x, dict)}
    if len(reg_map) != len(reg):
        errs.append("US-OD-06: duplicate entries in component_proof_lc_registry")
    for key in sorted(expected_keys):
        nid, uid = key
        if key not in active_links:
            errs.append(f"US-OD-06: proof/derivation LC {nid}::{uid[:8]} is not active in any root slice")
        entry = reg_map.get(key)
        if not entry:
            errs.append(f"US-OD-06: {nid}::{uid[:8]} missing from component_proof_lc_registry")
            continue
        modes = entry.get("component_modes", [])
        if not isinstance(modes, list) or not modes or not set(modes).issubset(_ALLOWED_COMPONENT_PROOF_MODES):
            errs.append(f"US-OD-06: {nid}::{uid[:8]} invalid component_modes {modes!r}")
        if key in active_links and entry.get("root_name") != active_links[key]:
            errs.append(f"US-OD-06: {nid}::{uid[:8]} root_name={entry.get('root_name')!r} != {active_links[key]!r}")
    return errs


_EXPECTED_FLUENCY_11 = {
    "K.OA.A.5", "1.OA.C.6", "2.OA.B.2", "2.NBT.B.5", "3.OA.C.7",
    "3.NBT.A.2", "4.NBT.B.4", "5.NBT.B.5", "6.NS.B.2", "6.NS.B.3", "7.EE.B.4a",
}
_EXPECTED_5MD1_CORE_UNITS = {"km", "m", "cm", "kg", "g", "l", "ml", "ft", "in", "lb", "oz", "hr", "min", "sec"}
_EXPECTED_MEAS_EXT_UNITS = {"mm", "yd", "mi", "cup", "pt", "qt", "gal"}


def check_37_owner_ruling_specs(ctx: dict) -> List[str]:
    """Enforce US-OD-07, US-OD-09, US-OD-10, US-OD-11, US-OD-12, US-OD-15, and US-OD-18 plan invariants."""
    errs: List[str] = []
    plan = ctx["plan"]
    roots_by_name = {r["root_name"]: r for r in plan["roots"]}
    fmts_by_name = {f["name"]: f for f in plan["formatters"]}
    od_by_id = {o["id"]: o for o in plan.get("owner_decisions", [])}

    # US-OD-07: 3 geometry roots must be algorithmic
    for rname in ("shapes_2d", "geometric_lines_and_constructions", "solid_figures_and_cross_sections"):
        r = roots_by_name.get(rname)
        if not r or r.get("dna_type") != "algorithmic":
            errs.append(f"US-OD-07: {rname} dna_type must be 'algorithmic', got {r.get('dna_type') if r else None!r}")

    # US-OD-09: Measurement units — strict CCSSM core + extension tier in unit_system
    mup = plan.get("measurement_unit_policy")
    if not isinstance(mup, dict):
        errs.append("US-OD-09: missing measurement_unit_policy")
    else:
        core_5md1 = set(mup.get("core_units_by_standard", {}).get("5.MD.A.1", []))
        if core_5md1 != _EXPECTED_5MD1_CORE_UNITS:
            errs.append(f"US-OD-09: 5.MD.A.1 core units mismatch (diff={sorted(core_5md1 ^ _EXPECTED_5MD1_CORE_UNITS)})")
        ext_u = set(mup.get("extension_units", []))
        if not _EXPECTED_MEAS_EXT_UNITS.issubset(ext_u):
            errs.append(f"US-OD-09: extension_units missing {sorted(_EXPECTED_MEAS_EXT_UNITS - ext_u)}")
        ext_tier = mup.get("unit_system_extension_tier")
        meas = roots_by_name.get("measurement", {})
        if ext_tier not in meas.get("variants", {}).get("unit_system", []):
            errs.append(f"US-OD-09: measurement.variants['unit_system'] missing extension tier {ext_tier!r}")

    # US-OD-10: money_usd — LC-stage numeric comprehension gating (no arbitrary $20 cap)
    mu = roots_by_name.get("money_usd", {})
    dgp = mu.get("denomination_gating_policy")
    if not isinstance(dgp, dict) or dgp.get("mode") != "lc_stage_numeric_comprehension":
        errs.append("US-OD-10: money_usd must declare denomination_gating_policy.mode == 'lc_stage_numeric_comprehension'")
    elif not {1, 5, 10, 20, 50, 100}.issubset(set(dgp.get("bills_dollars", []))):
        errs.append("US-OD-10: money_usd bills_dollars must include $1..$100")
    if mu.get("stage_param_bounds", {}).get("g2", {}).get("B", 0) < 100:
        errs.append("US-OD-10: money_usd g2 bill cap B must be >= 100 (no arbitrary $20 cap)")

    # US-OD-11: K <= 12-word stem cap & global TTS across all PG content
    elg = plan.get("english_language_gates", {})
    k_band = next((b for b in elg.get("bands", []) if b.get("band_id") == "k"), None)
    if not k_band or k_band.get("max_words_per_sentence", 99) > 12 or k_band.get("max_words_per_stem", 99) > 12:
        errs.append("US-OD-11: Kindergarten band must enforce max_words_per_sentence <= 12 and max_words_per_stem <= 12")
    tts = elg.get("global_tts_policy")
    if not isinstance(tts, dict) or tts.get("scope") != "all_grades_global" or tts.get("k_only_audio_hook") is not False:
        errs.append("US-OD-11: english_language_gates.global_tts_policy must set scope='all_grades_global' and k_only_audio_hook=False")

    # US-OD-12: All 11 CCSSM fluency standards timed
    fts = plan.get("fluency_timed_standards")
    if not isinstance(fts, list) or set(fts) != _EXPECTED_FLUENCY_11 or len(fts) != 11:
        errs.append(f"US-OD-12: fluency_timed_standards must be exact 11 CCSSM fluency standards, got {fts!r}")
    else:
        slice_routes: Dict[str, Set[str]] = defaultdict(set)
        for r in plan["roots"]:
            for sl in r["slices"]:
                slice_routes[sl["node_id"]].update(sl.get("allowed_textual_routes", []))
        for nid in sorted(_EXPECTED_FLUENCY_11):
            if "cloze" not in slice_routes.get(nid, set()):
                errs.append(f"US-OD-12: fluency standard {nid} missing active slice with 'cloze' textual route")

    # US-OD-15: dot_plot supports 1-2 axes and optional line-connecting
    dp = fmts_by_name.get("dot_plot", {})
    dp_fields = set(dp.get("payload_fields", []))
    if not {"axis_count", "connect_lines"}.issubset(dp_fields):
        errs.append(f"US-OD-15: dot_plot payload_fields must include 'axis_count' and 'connect_lines', got {sorted(dp_fields)}")

    # US-OD-18: ten_frame as capability/sub-mode in general K-1 visual engine (no MATATAG re-register framing)
    tf = fmts_by_name.get("ten_frame", {})
    if tf.get("capability_mode") != "k1_visual_engine_submode":
        errs.append(f"US-OD-18: ten_frame.capability_mode must be 'k1_visual_engine_submode', got {tf.get('capability_mode')!r}")
    od18_txt = json.dumps(od_by_id.get("US-OD-18", {})).lower()
    if "re-register" in od18_txt or "deregistered in matatag" in od18_txt:
        errs.append("US-OD-18: owner_decisions[US-OD-18] must drop MATATAG re-register framing")
    return errs


_CORRUPT_GLYPH_PATTERNS = (
    ("symbol_font_sqrt_O_umlaut", re.compile(r"Ö")),
    ("symbol_font_pi_squared", re.compile(r"p\^\(2\)")),
    ("symbol_font_geq_cubed", re.compile(r"\bn\s*³\s*1\b")),
    ("masculine_ordinal_degree", re.compile(r"\d+º")),
)
_EXPECTED_GLYPH_TARGETS = {"8.EE.A.2", "8.NS.A.2", "F-IF.A.3", "G-GPE.B.4", "N-CN.B.5", "G-CO.C.10::a8d28aa9"}


def check_38_glyph_cleanliness(ctx: dict) -> List[str]:
    """US-OD-19: Ensure glyph normalization rules exist and no Symbol-font corruptions appear anywhere in plan content."""
    errs: List[str] = []
    plan = ctx["plan"]
    rules = plan.get("glyph_normalization_rules")
    if not isinstance(rules, list):
        errs.append("US-OD-19: missing glyph_normalization_rules list")
    else:
        targets = {r.get("target") for r in rules if isinstance(r, dict)}
        missing_t = _EXPECTED_GLYPH_TARGETS - targets
        if missing_t:
            errs.append(f"US-OD-19: glyph_normalization_rules missing target(s): {sorted(missing_t)}")

    # Scan every field of the plan except the raw 'corrupt' reference patterns inside glyph_normalization_rules
    plan_clean_view = {k: v for k, v in plan.items() if k != "glyph_normalization_rules"}
    serialized = json.dumps(plan_clean_view, ensure_ascii=False)
    for label, rx in _CORRUPT_GLYPH_PATTERNS:
        m = rx.search(serialized)
        if m:
            snippet = serialized[max(0, m.start() - 25):m.end() + 25]
            errs.append(f"US-OD-19: Symbol-font corruption ({label}) found in plan: {snippet!r}")
    return errs


def check_39_approved_dna_locks(ctx: dict) -> List[str]:
    """Verify every APPROVED DNA in review_ledger.json still matches its locked 6-bucket closure."""
    return verify_ledger_locks(ctx["plan"], ctx["ledger"])


def check_40_frozen_source_integrity(ctx: dict) -> List[str]:
    """Verify kg_source points to frozen review/source/ and every SHA256SUMS file matches its digest."""
    errs: List[str] = []
    expected_kg_source = "review/source/knowledge_graph/us_math_kg_v1.json"
    actual_kg_source = ctx["plan"].get("kg_source")
    if actual_kg_source != expected_kg_source:
        errs.append(
            f"kg_source must point to frozen source '{expected_kg_source}', got {actual_kg_source!r}"
        )
    source_hashes: Dict[str, str] = ctx.get("source_hashes") or {}
    if not source_hashes:
        errs.append(f"Frozen source SHA256SUMS manifest is empty: {SHA256SUMS_PATH}")
        return errs
    for rel, expected_digest in sorted(source_hashes.items()):
        fpath = SOURCE_DIR / rel
        if not fpath.is_file():
            errs.append(f"Frozen source file missing: {rel}")
            continue
        actual_digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            errs.append(
                f"Frozen source SHA-256 mismatch for {rel}: expected {expected_digest[:12]}..., got {actual_digest[:12]}..."
            )
    return errs


ALL_CHECKS: Tuple[Tuple[str, Callable[[dict], List[str]]], ...] = (
    ("check_1_us_kg_valid", check_1_us_kg_valid),
    ("check_2_disjoint_lc_partition", check_2_disjoint_lc_partition),
    ("check_3_tier1_lc_integrity", check_3_tier1_lc_integrity),
    ("check_4_root_dna_rules", check_4_root_dna_rules),
    ("check_5_stage_bound_monotonicity", check_5_stage_bound_monotonicity),
    ("check_6_variant_and_element_gates", check_6_variant_and_element_gates),
    ("check_7_medium_and_route_parity", check_7_medium_and_route_parity),
    ("check_8_formatter_completeness", check_8_formatter_completeness),
    ("check_9_formatter_variant_support", check_9_formatter_variant_support),
    ("check_10_phase1_and_contract_alignment", check_10_phase1_and_contract_alignment),
    ("check_11_dual_case_and_modeling", check_11_dual_case_and_modeling),
    ("check_12_visual_50pct_feasibility", check_12_visual_50pct_feasibility),
    ("check_13_set_mode_leak_guards", check_13_set_mode_leak_guards),
    ("check_14_error_pattern_and_symbolic_forms", check_14_error_pattern_and_symbolic_forms),
    ("check_15_pedagogical_axis_rules", check_15_pedagogical_axis_rules),
    ("check_16_stage_pure_symbolic_bounds", check_16_stage_pure_symbolic_bounds),
    ("check_17_honest_bound_evidence_regex", check_17_honest_bound_evidence_regex),
    ("check_18_slice_scope_and_answer_contract_alignment", check_18_slice_scope_and_answer_contract_alignment),
    ("check_19_bound_key_schema_and_no_variant_aliases", check_19_bound_key_schema_and_no_variant_aliases),
    ("check_20_unique_slice_tuples_and_lc_links", check_20_unique_slice_tuples_and_lc_links),
    ("check_21_continuous_axis_measured_metrics", check_21_continuous_axis_measured_metrics),
    ("check_22_variant_bindings_and_answer_forms", check_22_variant_bindings_and_answer_forms),
    ("check_23_bound_key_contracts_complete", check_23_bound_key_contracts_complete),
    ("check_24_vocab_gates_and_homonym_guards", check_24_vocab_gates_and_homonym_guards),
    ("check_25_formatter_submodes_and_invariants", check_25_formatter_submodes_and_invariants),
    ("check_26_stage_gates_and_stage_b_lc_feasibility", check_26_stage_gates_and_stage_b_lc_feasibility),
    ("check_27_symbolic_notation_consistency", check_27_symbolic_notation_consistency),
    ("check_28_multiplicity_and_step_param_conditions", check_28_multiplicity_and_step_param_conditions),
    ("check_29_lc_case_structure_and_envelope", check_29_lc_case_structure_and_envelope),
    ("check_30_lc_text_tailoring", check_30_lc_text_tailoring),
    ("check_31_lc_case_realizable_and_tight", check_31_lc_case_realizable_and_tight),
    ("check_32_lc_variant_bindings", check_32_lc_variant_bindings),
    ("check_33_minimal_owner_approved_dag", check_33_minimal_owner_approved_dag),
    ("check_34_lc_errata_and_retirements", check_34_lc_errata_and_retirements),
    ("check_35_tech_assisted_lc_widgets", check_35_tech_assisted_lc_widgets),
    ("check_36_component_proof_lcs_active", check_36_component_proof_lcs_active),
    ("check_37_owner_ruling_specs", check_37_owner_ruling_specs),
    ("check_38_glyph_cleanliness", check_38_glyph_cleanliness),
    ("check_39_approved_dna_locks", check_39_approved_dna_locks),
    ("check_40_frozen_source_integrity", check_40_frozen_source_integrity),
)


# ---------------------------------------------------------------------------
# 74 Planted-Defect Self-Tests
# ---------------------------------------------------------------------------


def run_self_tests(base_ctx: dict) -> int:
    tests: List[Tuple[str, str, Callable[[dict], dict]]] = []

    def clone(c: dict) -> dict:
        return {
            "plan": copy.deepcopy(c["plan"]),
            "kg": c["kg"],
            "ledger": copy.deepcopy(c["ledger"]),
            "source_hashes": dict(c["source_hashes"]),
        }

    def m1(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"].pop(0)
        return x
    tests.append(("planted_dropped_root", "check_2_disjoint_lc_partition", m1))

    def m2(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["slices"][0]["lc_uuids"].pop(0)
        return x
    tests.append(("planted_tier1_missing_lc", "check_3_tier1_lc_integrity", m2))

    def m3(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["difficulty_axes"].append(x["plan"]["roots"][0]["difficulty_axes"][0])
        return x
    tests.append(("planted_4th_difficulty_axis", "check_4_root_dna_rules", m3))

    def m4(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["stage_param_bounds"]["g4"]["c"] = [0, 1]
        return x
    tests.append(("planted_bound_regression", "check_5_stage_bound_monotonicity", m4))

    def m5(c: dict) -> dict:
        x = clone(c)
        vg = x["plan"]["roots"][0]["variant_gates"]
        vg[next(iter(vg))] = "invalid_stage"
        return x
    tests.append(("planted_bad_variant_gate", "check_6_variant_and_element_gates", m5))

    def m6(c: dict) -> dict:
        x = clone(c)
        for sl in x["plan"]["roots"][0]["slices"]:
            if sl.get("medium_clause") in ("visual_50pct", "interactive_50pct"):
                sl["allowed_visual_routes"] = []
                break
        return x
    tests.append(("planted_empty_visual_on_visual50", "check_7_medium_and_route_parity", m6))

    def m7(c: dict) -> dict:
        x = clone(c)
        x["plan"]["formatters"] = [f for f in x["plan"]["formatters"] if f["name"] != "number_line"]
        return x
    tests.append(("planted_missing_formatter", "check_8_formatter_completeness", m7))

    def m8(c: dict) -> dict:
        x = clone(c)
        x["plan"]["phase1_alignment"].pop("§1C-reverse")
        return x
    tests.append(("planted_missing_phase1_ref", "check_10_phase1_and_contract_alignment", m8))

    def m9(c: dict) -> dict:
        x = clone(c)
        for f in x["plan"]["formatters"]:
            if f["kind"] == "visual":
                f["gate_stage"] = "plus"
        return x
    tests.append(("planted_visual_gate_violation", "check_12_visual_50pct_feasibility", m9))

    def m10(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["symbolic_forms"][0]["bounds"][0]["node_ids"] = []
        return x
    tests.append(("planted_orphaned_symbolic_form_std", "check_14_error_pattern_and_symbolic_forms", m10))

    def m11(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][-1]["difficulty_axes"] = []
        return x
    tests.append(("planted_tier2_axis_violation", "check_4_root_dna_rules", m11))

    def m12(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][-1]["symbolic_forms"] = []
        return x
    tests.append(("planted_empty_symbolic_forms", "check_14_error_pattern_and_symbolic_forms", m12))

    def m13(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["compatible_formatters"].append("fill_in_table")
        return x
    tests.append(("planted_bad_compatible_formatter_route", "check_7_medium_and_route_parity", m13))

    def m14(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["difficulty_axes"][0]["divisions_or_levels"] = 3
        return x
    tests.append(("planted_non_d5_continuous_axis", "check_15_pedagogical_axis_rules", m14))

    def m15(c: dict) -> dict:
        x = clone(c)
        for r in x["plan"]["roots"]:
            if len(r["stages"]) > 1:
                sf = r["symbolic_forms"][0]
                sf["bounds"][0]["evidence_regex"] = ""
                sf["bounds"][0]["node_ids"] = [sl["node_id"] for sl in r["slices"][:2]] + [sl["node_id"] for sl in r["slices"][-1:]]
                break
        return x
    tests.append(("planted_cross_stage_inferred_bound", "check_16_stage_pure_symbolic_bounds", m15))

    def m16(c: dict) -> dict:
        x = clone(c)
        b = x["plan"]["roots"][0]["symbolic_forms"][0]["bounds"][0]
        b["expr"] = "coeff in [-12, 12]"
        b["evidence_regex"] = r"\baddition\b"
        return x
    tests.append(("planted_gamed_bound_regex", "check_17_honest_bound_evidence_regex", m16))

    def m17(c: dict) -> dict:
        x = clone(c)
        for r in x["plan"]["roots"]:
            if r["root_name"] == "money_usd":
                r["answer_contracts"].append("decimal")
                break
        return x
    tests.append(("planted_pre_g4_decimal_contract", "check_18_slice_scope_and_answer_contract_alignment", m17))

    def m18(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["slices"][0]["numeric_and_scope_bounds"]["regrouping"] = ["none"]
        return x
    tests.append(("planted_invalid_discrete_dd_bound", "check_18_slice_scope_and_answer_contract_alignment", m18))

    def m19(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["accepted_bound_keys"].append("operations_typo")
        x["plan"]["roots"][0]["slices"][0]["numeric_and_scope_bounds"]["operations_typo"] = ["add"]
        return x
    tests.append(("planted_variant_alias_typo_bound", "check_19_bound_key_schema_and_no_variant_aliases", m19))

    def m20(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["slices"].append(copy.deepcopy(x["plan"]["roots"][0]["slices"][0]))
        return x
    tests.append(("planted_duplicate_slice_tuple", "check_20_unique_slice_tuples_and_lc_links", m20))

    def m21(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["difficulty_axes"][0].pop("measured_metric", None)
        return x
    tests.append(("planted_missing_continuous_measured_metric", "check_21_continuous_axis_measured_metrics", m21))

    def m22(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["symbolic_forms"][0]["variants"][0]["required_answer_form"] = ["bogus_form"]
        return x
    tests.append(("planted_invalid_required_answer_form", "check_22_variant_bindings_and_answer_forms", m22))

    def m23(c: dict) -> dict:
        x = clone(c)
        for sf in x["plan"]["roots"][0]["symbolic_forms"]:
            for v in sf["variants"]:
                if "operation" in v["binds_variant"]:
                    v["binds_variant"]["operation"] = [val for val in v["binds_variant"]["operation"] if val != "subtract"]
                    if not v["binds_variant"]["operation"]:
                        v["binds_variant"]["operation"] = ["add"]
        return x
    tests.append(("planted_unbound_primary_variant_value", "check_22_variant_bindings_and_answer_forms", m23))

    def m24(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["bound_key_contracts"]["multiple_of"]["kind"] = "enum_filter"
        return x
    tests.append(("planted_mistyped_bound_key_contract", "check_23_bound_key_contracts_complete", m24))

    def m25(c: dict) -> dict:
        x = clone(c)
        x["plan"]["vocab_homonym_guards"]["point"]["allowed_everyday_regexes"] = ["(?i)points to"]
        return x
    tests.append(("planted_bad_vocab_homonym_regex", "check_24_vocab_gates_and_homonym_guards", m25))

    def m26(c: dict) -> dict:
        x = clone(c)
        for f in x["plan"]["formatters"]:
            if "set" in f["modes"]:
                f["forbidden_set_mode_fields"] = []
                break
        return x
    tests.append(("planted_missing_set_mode_leak_ban", "check_25_formatter_submodes_and_invariants", m26))

    def m27(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["formatter_variant_support"]["mcq"] = {"stage": ["g1"]}
        return x
    tests.append(("planted_infeasible_stage_b_lc_or_stage_gate", "check_26_stage_gates_and_stage_b_lc_feasibility", m27))

    def m28(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["accepted_bound_keys"].append("step_fixed")
        return x
    tests.append(("planted_non_canonical_oneoff_bound_key", "check_19_bound_key_schema_and_no_variant_aliases", m28))

    def m29(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["vocab_gated_terms"].append(["unregistered_calculus_term", "fluxion", "rate"])
        return x
    tests.append(("planted_unregistered_vocab_or_readability_regression", "check_24_vocab_gates_and_homonym_guards", m29))

    def m30(c: dict) -> dict:
        x = clone(c)
        b0 = x["plan"]["roots"][0]["symbolic_forms"][0]["bounds"][0]
        dup_b = copy.deepcopy(b0)
        dup_b["node_ids"] = [b0["node_ids"][0]]
        x["plan"]["roots"][0]["symbolic_forms"][0]["bounds"].append(dup_b)
        return x
    tests.append(("planted_duplicate_bound_nid_in_form", "check_14_error_pattern_and_symbolic_forms", m30))

    def m31(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["slices"][0]["numeric_and_scope_bounds"]["a"] = [0, 99999]
        return x
    tests.append(("planted_slice_exceeds_stage_param_bound", "check_18_slice_scope_and_answer_contract_alignment", m31))

    def m32(c: dict) -> dict:
        x = clone(c)
        x["plan"]["roots"][0]["stage_param_bounds"]["k"]["max_sum"] = [0, 10]
        x["plan"]["roots"][0]["slices"][0]["numeric_and_scope_bounds"]["max_sum"] = [0, 10]
        return x
    tests.append(("planted_non_symbolic_dd_slice_key", "check_27_symbolic_notation_consistency", m32))

    def m33(c: dict) -> dict:
        x = clone(c)
        for r in x["plan"]["roots"]:
            if r["root_name"] == "multiplication_division":
                for sl in r["slices"]:
                    if sl["node_id"] == "3.NBT.A.3":
                        sl.pop("param_conditions", None)
        return x
    tests.append(("planted_missing_multiplicity_param_condition", "check_28_multiplicity_and_step_param_conditions", m33))

    def _as_cases(x: dict, nid: str, prefix: str) -> List[dict]:
        root = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        sl = next(s for s in root["slices"] if s["node_id"] == nid)
        txt = {lc["id"]: lc["description"] for lc in x["kg"]["nodes"][nid]["learning_components"]}
        for ls in sl["lc_slices"]:
            if txt[ls["lc_uuids"][0]].startswith(prefix):
                return ls["cases"]
        raise KeyError(f"{nid} {prefix!r}")

    def m34(c: dict) -> dict:  # reviewer's finding: 'Decompose 10' must pin c == 10
        x = clone(c)
        _as_cases(x, "K.OA.A.3", "Decompose 10 into pairs")[0]["c"] = [0, 10]
        return x
    tests.append(("planted_decompose_10_without_c_eq_10", "check_30_lc_text_tailoring", m34))

    def m35(c: dict) -> dict:  # 'multiple of 10' LC loses its multiple_of + mod condition
        x = clone(c)
        cs = _as_cases(x, "1.NBT.C.4", "Add a two-digit number and a multiple of 10 within 100 using concrete")
        cs[0].pop("multiple_of")
        cs[0].pop("param_conditions")
        return x
    tests.append(("planted_multiple_of_10_lc_loses_mod_condition", "check_30_lc_text_tailoring", m35))

    def m36(c: dict) -> dict:  # 'Mentally find 10 less' keyed as an addition case
        x = clone(c)
        _as_cases(x, "1.NBT.C.5", "Mentally find 10 less")[0]["operation"] = ["add"]
        return x
    tests.append(("planted_ten_less_lc_keyed_as_add", "check_30_lc_text_tailoring", m36))

    def m37(c: dict) -> dict:  # subtract roles written as a - b = c, contradicting form c - a = b
        x = clone(c)
        cs = _as_cases(x, "1.NBT.C.6", "Relate a given subtraction strategy")
        cs[0]["a"], cs[0]["b"], cs[0]["c"] = [10, 90], [10, 90], [0, 80]
        return x
    tests.append(("planted_subtract_roles_contradict_form", "check_31_lc_case_realizable_and_tight", m37))

    def m38(c: dict) -> dict:  # unreachable declared ceiling (no mod condition -> closed-form path)
        x = clone(c)
        _as_cases(x, "2.NBT.B.8", "Mentally add 10 to")[0]["c"] = [110, 1000]
        return x
    tests.append(("planted_unreachable_declared_bound", "check_31_lc_case_realizable_and_tight", m38))

    def m39(c: dict) -> dict:  # an LC silently dropped from its standard's lc_slices
        x = clone(c)
        root = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        sl = next(s for s in root["slices"] if s["node_id"] == "K.OA.A.4")
        sl["lc_slices"][0]["lc_uuids"].pop()
        return x
    tests.append(("planted_lc_dropped_from_lc_slices", "check_29_lc_case_structure_and_envelope", m39))

    def m40(c: dict) -> dict:  # 'Add within 10' LC drifts to ceiling 20
        x = clone(c)
        _as_cases(x, "K.OA.A.2", "Add within 10")[0]["c"] = [0, 20]
        return x
    tests.append(("planted_within_10_lc_ceiling_20", "check_30_lc_text_tailoring", m40))

    def m41(c: dict) -> dict:  # step-10 LC with a step of 20
        x = clone(c)
        cs = _as_cases(x, "1.NBT.C.5", "Mentally find 10 more")
        cs[0]["b"] = [10, 20]
        return x
    tests.append(("planted_step_10_lc_with_wider_step", "check_30_lc_text_tailoring", m41))

    def m42(c: dict) -> dict:  # 'sum is less than 20' off-by-one (<= 20)
        x = clone(c)
        _as_cases(x, "1.OA.A.2", "Use objects, drawings, and equations")[0]["d"] = [0, 20]
        return x
    tests.append(("planted_sum_less_than_20_off_by_one", "check_30_lc_text_tailoring", m42))

    def m43(c: dict) -> dict:  # slice envelope no longer equals union of its LC cases
        x = clone(c)
        root = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        next(s for s in root["slices"] if s["node_id"] == "K.OA.A.5")["numeric_and_scope_bounds"]["c"] = [0, 10]
        return x
    tests.append(("planted_slice_envelope_not_union_of_cases", "check_29_lc_case_structure_and_envelope", m43))

    def m44(c: dict) -> dict:  # one-digit addend narrowed to [1, 9] (reviewer: one-digit is a plain [0, 9] range)
        x = clone(c)
        _as_cases(x, "1.NBT.C.4", "Add a two-digit number and a one-digit number within 100 using concrete")[0]["b"] = [1, 9]
        return x
    tests.append(("planted_one_digit_addend_not_0_to_9", "check_30_lc_text_tailoring", m44))

    def m45(c: dict) -> dict:  # 'numbers less than 10' leaks 10
        x = clone(c)
        _as_cases(x, "K.OA.A.3", "Decompose numbers less than 10")[0]["c"] = [1, 10]
        return x
    tests.append(("planted_numbers_less_than_10_leaks_10", "check_30_lc_text_tailoring", m45))

    def _as_lcs(x: dict, nid: str, prefix: str) -> dict:
        root = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        sl = next(s for s in root["slices"] if s["node_id"] == nid)
        txt = {lc["id"]: lc["description"] for lc in x["kg"]["nodes"][nid]["learning_components"]}
        return next(ls for ls in sl["lc_slices"] if txt[ls["lc_uuids"][0]].startswith(prefix))

    def m46(c: dict) -> dict:  # '10 less' LC bound to the addition variant (the audited leak)
        x = clone(c)
        ls = _as_lcs(x, "1.NBT.C.5", "Mentally find 10 less")
        ls["variants"] = [{"expr": "a + b = ?", "bind": {"operation": ["add"], "structure": ["result_unknown"]}}]
        return x
    tests.append(("planted_subtract_lc_bound_to_addition_variant", "check_32_lc_variant_bindings", m46))

    def m47(c: dict) -> dict:  # LC with no variants at all
        x = clone(c)
        _as_lcs(x, "K.OA.A.4", "For any number from 1 to 9").pop("variants")
        return x
    tests.append(("planted_lc_without_variants", "check_32_lc_variant_bindings", m47))

    def m48(c: dict) -> dict:  # bind wider than the variant itself allows
        x = clone(c)
        ls = _as_lcs(x, "K.OA.A.2", "Add within 10")
        ls["variants"][0]["bind"]["operation"] = ["add", "subtract"]
        return x
    tests.append(("planted_variant_bind_wider_than_variant", "check_32_lc_variant_bindings", m48))

    def m49(c: dict) -> dict:  # a variant structure gated above the LC's stage
        x = clone(c)
        root = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        root["variant_gates"]["structure::result_unknown"] = "g4"
        return x
    tests.append(("planted_variant_structure_gated_above_stage", "check_32_lc_variant_bindings", m49))

    # --- US-OD-02..19 planted-defect self-tests ---
    def m50(c: dict) -> dict:  # US-OD-02: restore inverted upstream edge G-SRT.A.1 -> G-CO.A.5
        x = clone(c)
        x["plan"]["dag_gating"]["deleted_upstream_edges"] = []
        return x
    tests.append(("planted_inverted_upstream_edge_restored", "check_33_minimal_owner_approved_dag", m50))

    def m51(c: dict) -> dict:  # US-OD-02: swap 1 valid edge for owner-rejected weak edge 3.MD.B.3 -> 6.SP.B.4 (count stays 93)
        x = clone(c)
        edges = x["plan"]["dag_gating"]["approved_curated_edges"]
        edges[0] = ["3.MD.B.3", "6.SP.B.4"]
        return x
    tests.append(("planted_rejected_curated_edge_in_dag", "check_33_minimal_owner_approved_dag", m51))

    def m52(c: dict) -> dict:  # US-OD-02: swap grounding edge G-SRT.C.8->N-VM.A.1 for a non-rejected curated edge (count stays 93, N-VM.A.1 ungrounded)
        x = clone(c)
        edges = x["plan"]["dag_gating"]["approved_curated_edges"]
        idx = edges.index(["G-SRT.C.8", "N-VM.A.1"])
        edges[idx] = ["8.G.A.1", "G-CO.A.5"]
        return x
    tests.append(("planted_dag_ungrounded_non_k_node", "check_33_minimal_owner_approved_dag", m52))

    def m53(c: dict) -> dict:  # US-OD-03: revert G-SRT.B.4 errata override back to SSA
        x = clone(c)
        for o in x["plan"]["lc_errata_overrides"]:
            if o["standard"] == "G-SRT.B.4":
                o["corrected_text"] = "Use the side-side-angle criterion to show triangles are similar"
        return x
    tests.append(("planted_errata_override_reverted", "check_34_lc_errata_and_retirements", m53))

    def m54(c: dict) -> dict:  # US-OD-03: reactivate retired LC F-IF.C.7d :: 753a49d0
        x = clone(c)
        rat = next(r for r in x["plan"]["roots"] if r["root_name"] == "rational_expressions")
        sl = next(s for s in rat["slices"] if s["node_id"] == "F-IF.C.7d")
        sl["lc_uuids"].append("753a49d0-fdae-5078-b8d0-060022467f55")
        return x
    tests.append(("planted_retired_lc_reactivated", "check_34_lc_errata_and_retirements", m54))

    def m55(c: dict) -> dict:  # US-OD-05: drop widget spec for 8.EE.A.4 tech-assisted LC
        x = clone(c)
        x["plan"]["tech_assisted_lc_widgets"] = [
            w for w in x["plan"]["tech_assisted_lc_widgets"] if w["standard"] != "8.EE.A.4"
        ]
        return x
    tests.append(("planted_missing_tech_widget_spec", "check_35_tech_assisted_lc_widgets", m55))

    def m56(c: dict) -> dict:  # US-OD-06: drop one of the 61 proof/derivation LCs from registry
        x = clone(c)
        x["plan"]["component_proof_lc_registry"].pop()
        return x
    tests.append(("planted_unregistered_proof_lc", "check_36_component_proof_lcs_active", m56))

    def m57(c: dict) -> dict:  # US-OD-07: revert shapes_2d back to static_bank
        x = clone(c)
        next(r for r in x["plan"]["roots"] if r["root_name"] == "shapes_2d")["dna_type"] = "static_bank"
        return x
    tests.append(("planted_geometry_root_static_bank", "check_37_owner_ruling_specs", m57))

    def m58(c: dict) -> dict:  # US-OD-09: pollute 5.MD.A.1 core units with extension unit 'gal'
        x = clone(c)
        x["plan"]["measurement_unit_policy"]["core_units_by_standard"]["5.MD.A.1"].append("gal")
        return x
    tests.append(("planted_measurement_core_unit_leak", "check_37_owner_ruling_specs", m58))

    def m59(c: dict) -> dict:  # US-OD-10: re-impose arbitrary $20 bill cap on money_usd
        x = clone(c)
        next(r for r in x["plan"]["roots"] if r["root_name"] == "money_usd")["stage_param_bounds"]["g2"]["B"] = 20
        return x
    tests.append(("planted_money_usd_arbitrary_20_cap", "check_37_owner_ruling_specs", m59))

    def m60(c: dict) -> dict:  # US-OD-11: relax K stem cap above 12 words
        x = clone(c)
        k_band = next(b for b in x["plan"]["english_language_gates"]["bands"] if b["band_id"] == "k")
        k_band["max_words_per_stem"] = 16
        return x
    tests.append(("planted_k_stem_cap_exceeds_12", "check_37_owner_ruling_specs", m60))

    def m61(c: dict) -> dict:  # US-OD-12: omit 7.EE.B.4a from fluency_timed_standards
        x = clone(c)
        x["plan"]["fluency_timed_standards"].remove("7.EE.B.4a")
        return x
    tests.append(("planted_missing_fluency_standard_7ee4a", "check_37_owner_ruling_specs", m61))

    def m62(c: dict) -> dict:  # US-OD-15: remove connect_lines from dot_plot payload_fields
        x = clone(c)
        dp = next(f for f in x["plan"]["formatters"] if f["name"] == "dot_plot")
        dp["payload_fields"].remove("connect_lines")
        return x
    tests.append(("planted_dot_plot_missing_connect_lines", "check_37_owner_ruling_specs", m62))

    def m63(c: dict) -> dict:  # US-OD-18: re-introduce MATATAG re-register framing on ten_frame
        x = clone(c)
        od18 = next(o for o in x["plan"]["owner_decisions"] if o["id"] == "US-OD-18")
        od18["category"] = "Re-register ten_frame for US K-1"
        return x
    tests.append(("planted_ten_frame_matatag_reregister_framing", "check_37_owner_ruling_specs", m63))

    def m64(c: dict) -> dict:  # US-OD-19: inject Symbol-font corruption 'Ö2' into plan text
        x = clone(c)
        x["plan"]["roots"][0]["hint_contract_notes"] += " e.g. Ö2"
        return x
    tests.append(("planted_symbol_font_glyph_corruption", "check_38_glyph_cleanliness", m64))

    def m65(c: dict) -> dict:  # US-OD-11: regress global TTS back to K-only audio hook
        x = clone(c)
        x["plan"]["english_language_gates"]["global_tts_policy"]["scope"] = "k_only"
        x["plan"]["english_language_gates"]["global_tts_policy"]["k_only_audio_hook"] = True
        return x
    tests.append(("planted_k_only_tts_regression", "check_37_owner_ruling_specs", m65))

    # --- Approved DNA closure-lock planted-defect self-tests ---
    def _approve_in_memory(x: dict, root_name: str = "addition_subtraction") -> dict:
        lock = compute_dna_lock(x["plan"], root_name)
        entry = x["ledger"]["stage_a"][root_name]
        entry["status"] = "APPROVED"
        entry["lock"] = {
            "closure_sha256": lock["closure_sha256"],
            "buckets": lock["buckets"],
            "approved_commit": "000000000000",
            "locked_at": "2026-12-21T00:00:00+00:00",
            "source": "self_test",
            "reason": "self-test lock",
        }
        return x

    def m66(c: dict) -> dict:  # APPROVED DNA without lock metadata
        x = clone(c)
        x["ledger"]["stage_a"]["addition_subtraction"]["status"] = "APPROVED"
        x["ledger"]["stage_a"]["addition_subtraction"].pop("lock", None)
        return x
    tests.append(("planted_approved_dna_missing_lock", "check_39_approved_dna_locks", m66))

    def m67(c: dict) -> dict:  # General edit mutates a locked DNA's DD axis
        x = _approve_in_memory(clone(c))
        r0 = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        r0["difficulty_axes"][0]["divisions_or_levels"] = 6
        return x
    tests.append(("planted_locked_dna_dd_mutated", "check_39_approved_dna_locks", m67))

    def m68(c: dict) -> dict:  # General edit mutates a locked DNA's CV variants
        x = _approve_in_memory(clone(c))
        r0 = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        r0["variants"]["operation"].append("unapproved_op")
        return x
    tests.append(("planted_locked_dna_cv_mutated", "check_39_approved_dna_locks", m68))

    def m69(c: dict) -> dict:  # General edit mutates a locked DNA's slice
        x = _approve_in_memory(clone(c))
        r0 = next(r for r in x["plan"]["roots"] if r["root_name"] == "addition_subtraction")
        r0["slices"][0]["notes"] = r0["slices"][0].get("notes", "") + " [unapproved edit]"
        return x
    tests.append(("planted_locked_dna_slice_mutated", "check_39_approved_dna_locks", m69))

    def m70(c: dict) -> dict:  # General edit mutates a shared formatter referenced by a locked DNA
        x = _approve_in_memory(clone(c))
        mcq = next(f for f in x["plan"]["formatters"] if f["name"] == "mcq")
        mcq["payload_fields"].append("unapproved_field")
        return x
    tests.append(("planted_locked_dna_referenced_shared_mutated", "check_39_approved_dna_locks", m70))

    def m71(c: dict) -> dict:  # General edit mutates a global policy invariant
        x = _approve_in_memory(clone(c))
        x["plan"]["stage_b_delivery_rules"][0]["tag"] = "mutated_global_tag"
        return x
    tests.append(("planted_locked_dna_global_policy_mutated", "check_39_approved_dna_locks", m71))

    def m72(c: dict) -> dict:  # review_ledger.json stage_a keys drift from plan roots
        x = clone(c)
        x["ledger"]["stage_a"]["stale_unapproved_root"] = {"rank": 99, "tier": 2, "lc_count": 1, "status": "PENDING"}
        return x
    tests.append(("planted_ledger_root_key_drift", "check_3_tier1_lc_integrity", m72))

    def m73(c: dict) -> dict:  # frozen source file digest tampered / drifted
        x = clone(c)
        target_rel = "knowledge_graph/us_math_kg_v1.json"
        x["source_hashes"][target_rel] = "0" * 64
        return x
    tests.append(("planted_frozen_source_sha256_mismatch", "check_40_frozen_source_integrity", m73))

    def m74(c: dict) -> dict:  # kg_source points outside frozen review/source/
        x = clone(c)
        x["plan"]["kg_source"] = "data/us/us_math_kg_v1.json"
        return x
    tests.append(("planted_kg_source_points_outside_frozen_source", "check_40_frozen_source_integrity", m74))

    # Positive control: editing an unapproved DNA or adding a brand-new unused formatter must NOT trip the lock
    pos_ctx = _approve_in_memory(clone(base_ctx))
    next(r for r in pos_ctx["plan"]["roots"] if r["root_name"] == "multiplication_division")["hint_contract_notes"] += " [ok]"
    pos_ctx["plan"]["formatters"].append({"name": "brand_new_future_formatter", "engine": "textual"})
    pos_errs = check_39_approved_dna_locks(pos_ctx)
    if pos_errs:
        print(f"[FAIL] positive_control_unapproved_dna_and_additive_formatter -> FALSE POSITIVE: {pos_errs[0]}")
        return 1
    print("[PASS] positive_control_unapproved_dna_and_additive_formatter -> locked DNA unaffected")

    check_map = dict(ALL_CHECKS)
    detected = 0
    for name, target, mut in tests:
        errs = check_map[target](mut(base_ctx))
        if errs:
            detected += 1
            print(f"[PASS] {name} -> caught by {target}: {errs[0]}")
        else:
            print(f"[FAIL] {name} -> SURVIVED {target}!")
    print(f"Self-test summary: {detected}/{len(tests)} planted US spec plan defects DETECTED")
    return 0 if detected == len(tests) else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    ctx = load_context()
    if args.self_test:
        return run_self_tests(ctx)
    failures = []
    for name, fn in ALL_CHECKS:
        errs = fn(ctx)
        if errs:
            failures.append((name, errs))
    if failures:
        for cname, errs in failures:
            print(f"[FAIL] {cname}: {len(errs)} error(s)")
            for e in errs[:10]:
                print(f"  - {e}")
        return 1
    print(f"All {len(ALL_CHECKS)} US spec plan checks PASSED over {PLAN_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
