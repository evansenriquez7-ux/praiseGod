"""Build the unified 58-DNA interactive Stage A Visualizer (review/review_site/index.html).

Every segment of the top 58-DNA proportional coverage bar is clickable and loads that
Root DNA's live specs directly from review/ (Tier 1 deep specs + Tier 2 live KG slices),
with clickable Standard & LC Inspector Modals, deterministic Stage A/B obligations,
and persistent per-DNA review notes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from review.spec_locks import build_lock_record, compute_dna_lock, verify_ledger_locks

REVIEW_DIR = Path(__file__).resolve().parent
REPO_ROOT = REVIEW_DIR.parent
SITE_DIR = REVIEW_DIR / "review_site"
PLAN_PATH = REVIEW_DIR / "us_specs_plan.json"
US_KG_PATH = REVIEW_DIR / "source" / "knowledge_graph" / "us_math_kg_v1.json"
LEDGER_PATH = REVIEW_DIR / "review_ledger.json"
OBLIGATIONS_PATH = REVIEW_DIR / "us_lc_obligations.json"
DEFAULT_HERENOW_SLUG = "poppy-quartz-m5dr"
SITE_DATA_COLLECTION = "dna_approvals"

SITE_DATA_MANIFEST = {
    "collections": {
        SITE_DATA_COLLECTION: {
            "fields": {
                "root_name": {"type": "string", "required": True, "maxLength": 80, "trim": True},
                "approved": {"type": "boolean", "required": True},
                "closure_sha256": {"type": "string", "required": True, "maxLength": 64, "trim": True},
                "toggled_at": {"type": "datetime", "required": True},
                "note": {"type": "string", "required": False, "maxLength": 500, "trim": True},
            },
            "access": {
                "read": "public",
                "insert": "public",
                "update": "owner",
                "delete": "owner",
            },
            "rateLimit": "120/hour/ip",
        }
    }
}


def _load_plan() -> dict:
    return json.load(PLAN_PATH.open(encoding="utf-8"))


def _load_kg() -> dict:
    return json.load(US_KG_PATH.open(encoding="utf-8"))


def _load_ledger() -> dict:
    if LEDGER_PATH.exists():
        return json.load(LEDGER_PATH.open(encoding="utf-8"))
    return {"stage_a": {}, "stage_b": {}}


def _save_ledger(ledger: dict) -> None:
    LEDGER_PATH.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")


def _extract_stage_b_tags(lc_desc: str, rules: List[dict]) -> List[str]:
    return [r["tag"] for r in rules if re.search(r["regex"], lc_desc, flags=re.IGNORECASE)]


def _is_explicit(node: dict, lcs: List[dict], regex_str: str) -> bool:
    if not regex_str:
        return False
    if re.search(regex_str, node.get("description", ""), flags=re.IGNORECASE):
        return True
    return any(re.search(regex_str, lc["description"], flags=re.IGNORECASE) for lc in lcs)


def _slice_lcs_map(root_doc: dict, nodes: dict) -> Dict[str, List[dict]]:
    """Map node_id -> list of digital LC dicts for a root directly from plan slices."""
    out: Dict[str, List[dict]] = defaultdict(list)
    seen_per_nid: Dict[str, set] = defaultdict(set)
    for sl in root_doc["slices"]:
        nid = sl["node_id"]
        lc_map = {lc["id"]: lc for lc in nodes[nid].get("learning_components", [])}
        for u in sl["lc_uuids"]:
            if u not in seen_per_nid[nid]:
                seen_per_nid[nid].add(u)
                out[nid].append(lc_map[u])
    return out


def _case_expr(case: dict) -> str:
    """Compact bound expression for one LC case in Column-3 style, e.g. 'compose_decompose: a, b: [0, 10] · c: [10, 10]'."""
    parts: List[str] = []
    syms = [s for s in ("a", "b", "c", "d", "e") if s in case]
    i = 0
    while i < len(syms):
        j = i
        while j + 1 < len(syms) and case[syms[j + 1]] == case[syms[i]]:
            j += 1
        lo, hi = case[syms[i]]
        parts.append(f"{', '.join(syms[i:j + 1])}: [{lo:,}, {hi:,}]")
        i = j + 1
    return "+".join(case["operation"]) + ": " + " · ".join(parts)


def _format_case_chips(rname: str, cases: List[dict], roles: dict) -> List[dict]:
    out: List[dict] = []
    multi = len(cases) > 1
    for case in cases:
        ops = case["operation"]
        of = case.get("operand_form", [])
        tag = f"[{'+'.join(ops)}{'/' + ','.join(of) if of else ''}] " if multi else ""
        form_roles = roles.get(case["form_id"], {})
        role_map = form_roles.get("subtract") if ("subtract" in ops and "add" not in ops) else form_roles.get("add")
        if role_map is None:
            role_map = next(iter(form_roles.values()))
        role_txt = ", ".join(f"{s}={r}" for s, r in role_map.items())
        assertion = " · truth-value assertion" if case.get("relation") == "assertion" else ""
        out.append({"key": tag + "form", "val": f"{case['form_id']} · {role_txt}{assertion}", "example": "", "is_canonical": True})
        out.append({"key": tag + "operation", "val": json.dumps(ops), "example": "", "is_canonical": False})
        if of:
            out.append({"key": tag + "operand_form", "val": json.dumps(of), "example": _slice_constraint_example(rname, "operand_form", of), "is_canonical": True})
        if case.get("multiple_of") is not None:
            out.append({"key": tag + "multiple_of", "val": str(case["multiple_of"]), "example": _slice_constraint_example(rname, "multiple_of", case["multiple_of"], case), "is_canonical": True})
        out.append({"key": tag + "regrouping", "val": json.dumps(case["regrouping"]), "example": "", "is_canonical": False})
        pconds = case.get("param_conditions", {}) or {}
        grouped: Dict[str, List[str]] = {}
        order: List[str] = []
        for s in ("a", "b", "c", "d", "e"):
            if s not in case:
                continue
            v = json.dumps(case[s]) + (f", {pconds[s]}" if s in pconds else "")
            if v not in grouped:
                grouped[v] = []
                order.append(v)
            grouped[v].append(s)
        for v in order:
            out.append({"key": tag + ", ".join(grouped[v]), "val": v, "example": "", "is_canonical": False})
        if case.get("note"):
            out.append({"key": tag + "note", "val": case["note"], "example": "", "is_canonical": False})
    return out


def _slice_constraint_example(rname: str, k: str, val: Any, nb: Optional[dict] = None) -> str:
    if k == "operand_form" and isinstance(val, list):
        ex_map = {
            "2d_plus_1d": "47 + 6 = 53",
            "2d_plus_mult10": "47 + 30 = 77",
            "step_10": "47 + 10 = 57  |  47 − 10 = 37",
            "step_100": "340 + 100 = 440  |  340 − 100 = 240",
            "2d_plus_2d": "47 + 25 = 72",
            "4d_x_1d": "1,234 × 5 = 6,170",
            "2d_x_2d": "24 × 35 = 840",
            "like_denom": "2/5 + 1/5 = 3/5",
            "unlike_denom": "1/2 + 1/3 = 5/6",
            "tenths_hundredths": "3/10 + 4/100 = 34/100",
            "whole_x_frac": "3 × 2/5 = 6/5",
            "unit_fraction_div": "(1/3) ÷ 4 = 1/12  |  4 ÷ (1/3) = 12",
            "fraction_div_fraction": "(2/3) ÷ (4/5) = 5/6",
            "step_10_or_100": "340 + 10 = 350  |  340 − 100 = 240",
            "fractional_edges": "V = (3/2) × (5/2) × 4 = 15",
            "whole_or_simple_ratio": "12 miles / 3 hours = 4 mph",
            "complex_fraction_ratio": "(1/2) mile / (1/4) hour = 2 mph",
            "5d_add_sub": "34,512 − 8,295",
            "4d_x_1d_or_2d_x_2d": "2,415 × 6  |  34 × 28",
            "4d_div_2d": "1,512 ÷ 24 = 63",
            "whole": "12 − 3 × 2",
            "fraction": "3/4 + 1/2",
            "decimal": "2.5 × 0.4",
            "negative": "−4.5 + 2/3",
            "sci_notation_and_decimal": "(3.2 × 10^4) + 4,500",
            "rational_exp_num1to4_den2to5": "x^(3/4) = ⁴√(x^3)",
        }
        ex_parts = [ex_map[v] for v in val if v in ex_map]
        if ex_parts:
            return " · e.g. " + "  |  ".join(ex_parts)
    elif k == "multiple_of":
        if isinstance(val, int) and not isinstance(val, bool):
            if rname == "addition_subtraction":
                ops = (nb or {}).get("operation", [])
                mods = sorted(
                    s for s, t in ((nb or {}).get("param_conditions") or {}).items() if f"% {val} == 0" in t
                )
                who = ", ".join(mods) if mods else "operand"
                if "subtract" in ops and "add" not in ops:
                    return f" · e.g. 70 − {val * 3} = {70 - val * 3} ({who} % {val} == 0)"
                return f" · e.g. 47 + {val * 3} = {47 + val * 3} ({who} % {val} == 0)"
            if rname == "multiplication_division":
                return f" · e.g. 4 × {val * 3} = {4 * val * 3} (b % {val} == 0)"
            return f" · step/operand % {val} == 0"
        if isinstance(val, list) and val:
            if rname == "data_displays":
                return " · graph scale ∈ {" + ", ".join(str(x) for x in val) + "}"
            return " · step ∈ {" + ", ".join(str(x) for x in val) + "}"
    elif k == "param_range":
        if rname == "counting" and isinstance(val, (int, float)):
            return f" · scattered arrangement ≤ {val}"
        if rname == "order_of_operations" and isinstance(val, (int, float)):
            return f" · mul/div operand cap ≤ {val}"
        if rname == "exponents" and isinstance(val, list) and len(val) == 2:
            return f" · n ∈ [{val[0]}, {val[1]}]"
    elif k == "allowed_ops" and isinstance(val, list) and val:
        return " · ops: " + ", ".join(str(x) for x in val)
    return ""


def _is_narrower_stage_param(val: Any, sv: Any) -> bool:
    if val == sv:
        return False
    is_num_pair = (
        isinstance(val, list) and len(val) == 2
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in val)
    )
    is_sv_pair = (
        isinstance(sv, list) and len(sv) == 2
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in sv)
    )
    if is_num_pair:
        if val[0] == val[1]:
            return True
        if is_sv_pair:
            return val[1] < sv[1] or val[0] > sv[0]
        if isinstance(sv, (int, float)) and not isinstance(sv, bool):
            return val[1] < sv
    if isinstance(val, (int, float)) and not isinstance(val, bool) and isinstance(sv, (int, float)) and not isinstance(sv, bool):
        return val < sv
    if (
        isinstance(val, list) and len(val) > 2
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in val)
        and is_sv_pair
    ):
        return max(val) < sv[1] or min(val) > sv[0]
    if (
        isinstance(val, list) and isinstance(sv, list)
        and all(isinstance(x, str) for x in val)
        and all(isinstance(x, str) for x in sv)
    ):
        return set(val) < set(sv)
    return False


def _matrix_from_symbolic_forms(
    root_doc: dict, nodes: dict, nid_lcs: Dict[str, List[dict]]
) -> Tuple[List[dict], List[dict], List[dict]]:
    """Build the 4-column visualizer matrix directly from root_doc['symbolic_forms'] in us_specs_plan.json."""
    rname = root_doc["root_name"]
    abk = set(root_doc.get("accepted_bound_keys", []))
    vkeys = set(root_doc.get("variants", {}).keys())
    dkeys = {ax["name"] for ax in root_doc.get("difficulty_axes", [])}
    spb = root_doc.get("stage_param_bounds", {})

    nid_constraints: Dict[str, List[dict]] = defaultdict(list)
    seen_c: set = set()
    for sl in root_doc.get("slices", []):
        nid = sl["node_id"]
        sk = sl["stage_key"]
        stage_b = spb.get(sk, {})
        nb = sl.get("numeric_and_scope_bounds", {})
        for k in sorted(abk):
            if k not in nb:
                continue
            val = nb[k]
            val_str = json.dumps(val) if not isinstance(val, str) else val
            sig = (nid, k, val_str)
            if sig in seen_c:
                continue
            seen_c.add(sig)
            nid_constraints[nid].append({
                "nid": nid,
                "key": k,
                "val": val_str,
                "example": _slice_constraint_example(rname, k, val, nb),
                "is_canonical": True,
            })
        for k in sorted(nb.keys()):
            if k in abk or k in vkeys or k in dkeys or k not in stage_b:
                continue
            val = nb[k]
            if not _is_narrower_stage_param(val, stage_b[k]):
                continue
            val_str = json.dumps(val) if not isinstance(val, str) else val
            sig = (nid, k, val_str)
            if sig in seen_c:
                continue
            seen_c.add(sig)
            nid_constraints[nid].append({
                "nid": nid,
                "key": k,
                "val": val_str,
                "example": "",
                "is_canonical": False,
            })

    def chips_for(nids: List[str], rx: str, ctx: str) -> List[dict]:
        out = []
        for nid in nids:
            if nid not in nid_lcs:
                continue
            sl_lcs = nid_lcs[nid]
            st = "EXPLICIT" if _is_explicit(nodes[nid], sl_lcs, rx) else "INFERRED"
            out.append({"nid": nid, "lc_count": len(sl_lcs), "status": st, "regex": rx, "ctx": ctx})
        return out

    form_rows = []
    for sf in root_doc["symbolic_forms"]:
        general_expr = sf.get("general_dd_form", "")
        if general_expr:
            all_chips: List[dict] = []
            seen_nids: set = set()
            for b in sf["bounds"]:
                for c in chips_for(b["node_ids"], b["evidence_regex"], f"Bounds: {b['expr']}"):
                    if c["nid"] not in seen_nids:
                        seen_nids.add(c["nid"])
                        all_chips.append(c)
            bounds_out = [{
                "expr": general_expr,
                "feasible": "",
                "note": "General DD form — click any standard to inspect its written LCs and exact DD slice.",
                "chips": all_chips,
                "constraints": [],
            }]
        else:
            coalesced: Dict[str, dict] = {}
            bound_order: List[str] = []
            for b in sf["bounds"]:
                b_chips = chips_for(b["node_ids"], b["evidence_regex"], f"Bounds: {b['expr']}")
                expr = b["expr"]
                if expr not in coalesced:
                    coalesced[expr] = {
                        "expr": expr,
                        "feasible": b.get("feasible", ""),
                        "note": b.get("note", ""),
                        "chips": list(b_chips),
                        "seen_nids": {c["nid"] for c in b_chips},
                    }
                    bound_order.append(expr)
                else:
                    entry = coalesced[expr]
                    for c in b_chips:
                        if c["nid"] not in entry["seen_nids"]:
                            entry["seen_nids"].add(c["nid"])
                            entry["chips"].append(c)
                    if b.get("feasible") and b["feasible"] not in entry["feasible"]:
                        entry["feasible"] = (
                            f"{entry['feasible']}  |  {b['feasible']}" if entry["feasible"] else b["feasible"]
                        )
                    if b.get("note") and b["note"] not in entry["note"]:
                        entry["note"] = f"{entry['note']} {b['note']}".strip() if entry["note"] else b["note"]

            bounds_out = [
                {
                    "expr": coalesced[expr]["expr"],
                    "feasible": coalesced[expr]["feasible"],
                    "note": coalesced[expr]["note"],
                    "chips": coalesced[expr]["chips"],
                    "constraints": [],
                }
                for expr in bound_order
            ]
        form_rows.append({
            "id": sf["id"],
            "form": sf["form"],
            "form_chips": chips_for(sf["node_ids"], sf["evidence_regex"], f"Form: {sf['form']}"),
            "bounds": bounds_out,
            "variants": [
                {
                    "expr": v["expr"],
                    "label": v["label"],
                    "binds_variant": v.get("binds_variant", {}),
                    "required_answer_form": v.get("required_answer_form", []),
                    "chips": chips_for(v["node_ids"], v["evidence_regex"], f"Variant: {v['expr']}"),
                }
                for v in sf["variants"]
            ],
        })

    primary_bound_axes = []
    other_dd_rows = []
    for ax in root_doc.get("difficulty_axes", []):
        if ax["dim_type"] == "continuous" and ax["name"] != "number_difficulty":
            div_n = ax.get("divisions_or_levels", 5)
            primary_bound_axes.append({
                "name": ax.get("symbol") or ax["name"],
                "levels": f"{div_n} div ({ax['scale']} · {ax['bound_kind']})",
                "measured_metric": ax.get("measured_metric", ""),
                "metric_check_kind": ax.get("metric_check_kind", ""),
            })
            continue
        if ax["dim_type"] == "continuous":
            div_n = ax.get("divisions_or_levels", 5)
            lvl_desc = f"{div_n} continuous divisions ({ax['scale']} · {ax['bound_kind']})"
        else:
            lvl_desc = f"{tuple(ax['divisions_or_levels'])} ({ax['dim_type']} · {ax['scale']} · {ax['bound_kind']})"
        if ax["name"] in ("regrouping", "regrouping_or_remainder"):
            rx = (
                r"\b(?:compos(?:e|ing) a ten|compose or decompose tens or hundreds)\b"
                if ax["name"] == "regrouping"
                else r"\b(?:no remainders|with remainders)\b"
            )
            matched_nids = [
                nid for nid, lcs in nid_lcs.items()
                if _is_explicit(nodes[nid], lcs, rx)
            ]
            other_dd_rows.append({
                "name": ax["name"],
                "levels": lvl_desc,
                "status": "EXPLICIT" if matched_nids else "INFERRED",
                "note": ax["applies_predicate_desc"],
                "measured_metric": ax.get("measured_metric", ""),
                "metric_check_kind": ax.get("metric_check_kind", ""),
                "chips": chips_for(matched_nids, rx, f"DD Axis: {ax['name']}"),
            })
        else:
            other_dd_rows.append({
                "name": ax["name"],
                "levels": lvl_desc,
                "status": "INFERRED",
                "note": ax["applies_predicate_desc"],
                "measured_metric": ax.get("measured_metric", ""),
                "metric_check_kind": ax.get("metric_check_kind", ""),
                "chips": [],
            })
    return form_rows, other_dd_rows, primary_bound_axes


def build_visualizer() -> Path:
    plan = _load_plan()
    kg = _load_kg()
    nodes = kg["nodes"]
    ledger = _load_ledger()
    stage_order = plan["stage_order"]
    sb_rules = plan["stage_b_delivery_rules"]
    fmt_by_name = {f["name"]: f for f in plan["formatters"]}
    route_to_fam = {rt: f["name"] for f in plan["formatters"] for rt in f["routes"]}
    homonym_guards = plan.get("vocab_homonym_guards", {})
    vocab_registry = plan.get("us_math_vocab_registry", {})
    banned_non_ccssm = plan.get("non_ccssm_banned_math_terms", [])
    eng_gates = plan.get("english_language_gates", {})
    stage_tier = plan["stage_tier"]
    stage_to_band: Dict[str, dict] = {}
    for band in eng_gates.get("bands", []):
        for s in band.get("stages", []):
            stage_to_band[s] = band

    total_digital_kg = int(plan["totals"]["digital_lcs"])
    lc_errata_map = {
        (o["standard"], o["lc_uuid"]): o["corrected_text"]
        for o in plan.get("lc_errata_overrides", [])
    }
    glyph_rules = plan.get("glyph_normalization_rules", [])
    tech_widget_map = {
        (w["standard"], w["lc_uuid"]): {"widget_id": w["widget_id"], "widget_spec": w["widget_spec"]}
        for w in plan.get("tech_assisted_lc_widgets", [])
    }
    proof_mode_map = {
        (p["standard"], p["lc_uuid"]): {
            "proof_category": p["proof_category"],
            "component_modes": p["component_modes"],
        }
        for p in plan.get("component_proof_lc_registry", [])
    }

    def _normalize_glyphs(text: str) -> str:
        out = text
        for gr in glyph_rules:
            if gr["corrupt"] in out:
                out = out.replace(gr["corrupt"], gr["normalized"])
        return out

    textual_routes = {
        rt
        for f in plan.get("formatters", [])
        if f.get("kind") == "textual"
        for rt in f.get("routes", [])
    }

    all_roots_payload: Dict[str, Any] = {}
    all_obligations: Dict[str, Any] = {}
    bar_meta: List[dict] = []

    for root_doc in plan["roots"]:
        rname = root_doc["root_name"]
        rank = root_doc["rank"]
        tier = root_doc["tier"]
        lc_cnt = root_doc["digital_lc_count"]
        status = ledger.get("stage_a", {}).get(rname, {}).get("status", "PENDING")
        ledger_lock = ledger.get("stage_a", {}).get(rname, {}).get("lock") or {}
        live_lock = compute_dna_lock(plan, rname)
        nid_lcs = _slice_lcs_map(root_doc, nodes)
        nid_stages_map: Dict[str, List[str]] = defaultdict(list)
        for sl in root_doc["slices"]:
            if sl["stage_key"] not in nid_stages_map[sl["node_id"]]:
                nid_stages_map[sl["node_id"]].append(sl["stage_key"])
        nid_stage = {
            nid: ", ".join(sorted(sks, key=lambda s: stage_order.get(s, 99)))
            for nid, sks in nid_stages_map.items()
        }

        if not root_doc.get("symbolic_forms"):
            raise ValueError(f"{rname}: missing symbolic_forms — preview fallbacks are forbidden")
        form_rows, other_dd_rows, primary_bound_axes = _matrix_from_symbolic_forms(root_doc, nodes, nid_lcs)
        detail_level = "curated"

        nid_to_forms: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_bounds: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_variants: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_var_meta: Dict[str, List[Tuple[Dict[str, List[str]], List[str], str]]] = defaultdict(list)
        for sf, frow in zip(root_doc["symbolic_forms"], form_rows):
            for c in frow["form_chips"]:
                nid_to_forms[c["nid"]].append((frow["form"], c["regex"]))
            for b_raw in sf["bounds"]:
                for nid in b_raw["node_ids"]:
                    if nid in nid_lcs:
                        nid_to_bounds[nid].append((b_raw["expr"], b_raw.get("evidence_regex", "")))
            for v in frow["variants"]:
                for c in v["chips"]:
                    nid_to_variants[c["nid"]].append((v["expr"], c["regex"]))
                    nid_to_var_meta[c["nid"]].append((
                        v.get("binds_variant", {}),
                        v.get("required_answer_form", []),
                        c["regex"],
                    ))

        def _pick_for_lc(items: List[Tuple[str, str]], lc_desc: str) -> List[str]:
            if not items:
                return []
            matched = [txt for txt, rx in items if rx and re.search(rx, lc_desc, flags=re.IGNORECASE)]
            return matched if matched else [txt for txt, _ in items]

        def _pick_meta_for_lc(items: List[Tuple[Dict[str, List[str]], List[str], str]], lc_desc: str) -> Tuple[Dict[str, List[str]], List[str]]:
            if not items:
                return {}, []
            matched = [(bv, raf) for bv, raf, rx in items if rx and re.search(rx, lc_desc, flags=re.IGNORECASE)]
            chosen = matched if matched else [(bv, raf) for bv, raf, _ in items]
            merged_bv: Dict[str, List[str]] = {}
            merged_raf: List[str] = []
            for bv, raf in chosen:
                for ax, vals in bv.items():
                    dst = merged_bv.setdefault(ax, [])
                    for val in vals:
                        if val not in dst:
                            dst.append(val)
                for form_id in raf:
                    if form_id not in merged_raf:
                        merged_raf.append(form_id)
            return merged_bv, merged_raf

        std_modal: Dict[str, Any] = {}
        orphaned: List[dict] = []
        sb_tag_counts: Dict[str, int] = defaultdict(int)
        sb_lc_count = 0
        seen_uids = set()

        nid_stage_slice: Dict[Tuple[str, str], dict] = {}
        for sl in root_doc["slices"]:
            nid_stage_slice[(sl["node_id"], sl["stage_key"])] = sl
        vkeys_root = set(root_doc.get("variants", {}).keys())
        abk_root = set(root_doc.get("accepted_bound_keys", []))
        disc_dkeys_root = {
            ax["name"] for ax in root_doc.get("difficulty_axes", [])
            if ax.get("dim_type") == "discrete"
        }

        lc_tailored = root_doc.get("lc_case_status") == "tailored"
        lc_cases_map: Dict[Tuple[str, str, str], List[dict]] = {}
        lc_vars_map: Dict[Tuple[str, str, str], List[dict]] = {}
        if lc_tailored:
            for sl_t in root_doc["slices"]:
                for ls_t in sl_t["lc_slices"]:
                    for u_t in ls_t["lc_uuids"]:
                        lc_vars_map[(sl_t["node_id"], sl_t["stage_key"], u_t)] = ls_t.get("variants", [])
                        lc_cases_map[(sl_t["node_id"], sl_t["stage_key"], u_t)] = ls_t["cases"]

        def _format_lc_dd_slice(nid_k: str, sk_k: str, uid_k: str = "") -> List[dict]:
            if (nid_k, sk_k, uid_k) in lc_cases_map:
                return _format_case_chips(rname, lc_cases_map[(nid_k, sk_k, uid_k)], root_doc.get("operand_roles", {}))
            if lc_tailored:
                raise ValueError(f"{rname} {nid_k} ({sk_k}) {uid_k}: tailored root but LC has no lc_slices case")
            sl = nid_stage_slice.get((nid_k, sk_k))
            if not sl:
                return []
            nb = sl.get("numeric_and_scope_bounds", {})
            pconds = sl.get("param_conditions", {}) or {}
            out = []
            for k in sorted(k for k in nb if k in abk_root):
                val = nb[k]
                val_str = json.dumps(val) if not isinstance(val, str) else val
                out.append({
                    "key": k,
                    "val": val_str,
                    "example": _slice_constraint_example(rname, k, val, nb),
                    "is_canonical": True,
                })
            for k in sorted(k for k in nb if k in disc_dkeys_root and k not in vkeys_root and k not in abk_root):
                val = nb[k]
                val_str = json.dumps(val) if not isinstance(val, str) else val
                out.append({
                    "key": k,
                    "val": val_str,
                    "example": "",
                    "is_canonical": False,
                })
            sym_keys = sorted(
                (k for k in nb if k not in vkeys_root and k not in abk_root and k not in disc_dkeys_root),
                key=lambda s: (s.lower(), s),
            )
            grouped: Dict[str, List[str]] = {}
            val_order: List[str] = []
            for k in sym_keys:
                val = nb[k]
                val_str = pconds[k] if k in pconds else (json.dumps(val) if not isinstance(val, str) else val)
                if val_str not in grouped:
                    grouped[val_str] = []
                    val_order.append(val_str)
                grouped[val_str].append(k)
            for val_str in val_order:
                out.append({
                    "key": ", ".join(grouped[val_str]),
                    "val": val_str,
                    "example": "",
                    "is_canonical": False,
                })
            return out

        for nid, lcs in sorted(nid_lcs.items()):
            n = nodes[nid]
            f_items = nid_to_forms.get(nid, [])
            b_items = nid_to_bounds.get(nid, [])
            v_items = nid_to_variants.get(nid, [])
            missing = []
            if not f_items:
                missing.append("Form")
            if not b_items:
                missing.append("DD Bound")
            if not v_items:
                missing.append("Variant")

            enriched = []
            for lc in sorted(lcs, key=lambda x: x["order_index"]):
                uid = lc["id"]
                lc_desc = _normalize_glyphs(lc_errata_map.get((nid, uid), lc["description"]))
                lc_stage = "k" if n["grade"] == "K" else (
                    {"Algebra 1": "alg1", "Geometry": "geom", "Algebra 2": "alg2", "Plus": "plus"}.get(lc.get("course_stage", ""), "")
                    if n["grade"] == "HS" else f"g{n['grade']}"
                )
                f_list = _pick_for_lc(f_items, lc_desc)
                b_list = _pick_for_lc(b_items, lc_desc)
                v_list = _pick_for_lc(v_items, lc_desc)
                lc_case_list = lc_cases_map.get((nid, lc_stage, uid))
                lc_var_list = lc_vars_map.get((nid, lc_stage, uid))
                if lc_tailored:
                    if lc_case_list is None or not lc_var_list:
                        raise ValueError(f"{rname} {nid} {uid}: tailored root but LC has no case/variants")
                    b_list = [" \u2225 ".join(_case_expr(c) for c in lc_case_list)]
                    v_list = [e["expr"] + " [" + "+".join(e["bind"]["operation"]) + "]" for e in lc_var_list]
                bound_vars_lc, req_forms_lc = _pick_meta_for_lc(nid_to_var_meta.get(nid, []), lc_desc)
                if lc_tailored:
                    bound_vars_lc = {}
                    req_forms_lc = []
                    for e in lc_var_list:
                        for ax, vals in e["bind"].items():
                            dst = bound_vars_lc.setdefault(ax, [])
                            dst.extend(x for x in vals if x not in dst)
                        for sf_t in root_doc["symbolic_forms"]:
                            for v_t in sf_t["variants"]:
                                if v_t["expr"] == e["expr"] and nid in v_t["node_ids"]:
                                    req_forms_lc.extend(x for x in v_t.get("required_answer_form", []) if x not in req_forms_lc)
                sb_tags = _extract_stage_b_tags(lc_desc, sb_rules)
                link_key = f"{nid}::{uid}"
                tw = tech_widget_map.get((nid, uid))
                pm = proof_mode_map.get((nid, uid))
                all_obligations[link_key] = {
                    "standard": nid,
                    "lc_uuid": uid,
                    "stage_key": lc_stage,
                    "stage_a": {
                        "root": rname,
                        "forms": f_list,
                        "bounds": b_list,
                        "variants": v_list,
                        "bound_variants": bound_vars_lc,
                        "required_answer_forms": req_forms_lc,
                        "covered": len(missing) == 0,
                        **({"dd_cases": lc_case_list, "operand_roles": root_doc.get("operand_roles", {}), "variant_bindings": lc_var_list} if lc_case_list else {}),
                        **({"component_proof": pm} if pm else {}),
                    },
                    "stage_b": sb_tags,
                    **({"stage_b_widget": tw} if tw else {}),
                }
                if uid not in seen_uids:
                    seen_uids.add(uid)
                    if sb_tags:
                        sb_lc_count += 1
                        for t in sb_tags:
                            sb_tag_counts[t] += 1
                    if missing:
                        orphaned.append({"nid": nid, "uid": uid[:8], "missing": ", ".join(missing), "desc": lc_desc})
                enriched.append({
                    "id": uid[:8],
                    "stage": lc_stage,
                    "description": lc_desc,
                    "stage_a_ptr": f"{f_list[0] if f_list else 'MISSING'}  |  {b_list[0] if b_list else 'MISSING'}" + (f"  |  variants: {'; '.join(v_list)}" if lc_tailored else ""),
                    "dd_slice": _format_lc_dd_slice(nid, lc_stage, uid),
                    "stage_b": sb_tags,
                })
            std_modal[nid] = {
                "node_id": nid,
                "stage": nid_stage[nid],
                "description": _normalize_glyphs(n.get("description", "")),
                "lcs": enriched,
            }

        bar_meta.append({
            "rank": rank,
            "tier": tier,
            "root_name": rname,
            "lc_count": lc_cnt,
            "pct": round(100.0 * lc_cnt / total_digital_kg, 2),
            "status": status,
            "closure_sha256": live_lock["closure_sha256"],
            "locked_sha256": ledger_lock.get("closure_sha256", ""),
            "approved_commit": ledger_lock.get("approved_commit", ""),
            "locked_at": ledger_lock.get("locked_at", ""),
            "detail_level": detail_level,
        })
        vgt_terms = root_doc.get("vocab_gated_terms", [])
        enriched_vgt = []
        for row in vgt_terms:
            t_key = row[0].lower().strip()
            reg = vocab_registry.get(t_key, {})
            enriched_vgt.append([row[0], row[1], row[2], reg.get("intro_stage", ""), reg.get("intro_node_id", "")])
        matched_homonyms = {
            row[0]: homonym_guards[row[0]]
            for row in vgt_terms
            if row and row[0] in homonym_guards
        }
        root_stages = root_doc["stages"]
        min_stage = root_stages[0]
        min_tier = stage_tier[min_stage]
        auto_blocked_count = sum(
            1 for m in vocab_registry.values() if stage_tier[m["intro_stage"]] > min_tier
        )
        # Collect ALL English readability bands applicable across this root's grades/stages
        root_bands = []
        seen_band_ids = set()
        for sk in root_stages:
            b = stage_to_band.get(sk)
            if b and b["band_id"] not in seen_band_ids:
                seen_band_ids.add(b["band_id"])
                active_stages = [s for s in b["stages"] if s in root_stages]
                root_bands.append({
                    "band_id": b["band_id"],
                    "active_stages": active_stages,
                    "lexicon_tier": b["lexicon_tier"],
                    "max_words_per_sentence": b["max_words_per_sentence"],
                    "max_sentences_per_stem": b["max_sentences_per_stem"],
                    "max_syllables_non_math": b["max_syllables_non_math"],
                })
        all_roots_payload[rname] = {
            "rank": rank,
            "tier": tier,
            "root_name": rname,
            "domain": root_doc["domain"],
            "dna_type": root_doc["dna_type"],
            "matatag_status": root_doc["matatag_status"],
            "lc_case_status": root_doc.get("lc_case_status", "pending"),
            "scope": _normalize_glyphs(root_doc.get("scope", "")),
            "givens_and_answer_model": _normalize_glyphs(root_doc.get("givens_and_answer_model", "")),
            "sympy_formula_summary": _normalize_glyphs(root_doc.get("sympy_formula_summary", "")),
            "hint_contract_notes": _normalize_glyphs(root_doc.get("hint_contract_notes", "")),
            "open_decisions": root_doc.get("open_decisions", []),
            "node_count": root_doc.get("node_count", len(std_modal)),
            "stages": root_stages,
            "answer_contracts": root_doc.get("answer_contracts", []),
            "textual_formatters": [f for f in root_doc.get("compatible_formatters", []) if f in textual_routes],
            "visual_formatters": [f for f in root_doc.get("compatible_formatters", []) if f not in textual_routes],
            "error_patterns": [
                {
                    "label": ep.get("label", ""),
                    "description": _normalize_glyphs(ep.get("description", "")),
                    "applies_when": _normalize_glyphs(ep.get("applies_when", "")),
                }
                for ep in root_doc.get("error_patterns", [])
            ],
            "lc_count": lc_cnt,
            "pct": round(100.0 * lc_cnt / total_digital_kg, 1),
            "status": status,
            "closure_sha256": live_lock["closure_sha256"],
            "locked_sha256": ledger_lock.get("closure_sha256", ""),
            "approved_commit": ledger_lock.get("approved_commit", ""),
            "locked_at": ledger_lock.get("locked_at", ""),
            "detail_level": detail_level,
            "stage_a_covered": lc_cnt - len(orphaned),
            "orphaned": orphaned,
            "stage_b_lc_count": sb_lc_count,
            "stage_b_tags": sorted(sb_tag_counts.items(), key=lambda kv: (-kv[1], kv[0])),
            "form_rows": form_rows,
            "primary_bound_axes": primary_bound_axes,
            "other_dd_rows": other_dd_rows,
            "phase1_hooks": {
                "vocab_gated_terms": enriched_vgt,
                "min_stage": min_stage,
                "stages": root_stages,
                "auto_blocked_count": auto_blocked_count,
                "banned_non_ccssm_count": len(banned_non_ccssm),
                "banned_non_ccssm_preview": banned_non_ccssm[:3],
                "english_bands": root_bands,
                "homonym_guards": matched_homonyms,
                "global_homonym_count": len(homonym_guards),
            },
            "std_modal": std_modal,
        }

    payload_json = json.dumps(
        {"total_digital_lcs": total_digital_kg, "bar": bar_meta, "roots": all_roots_payload},
        separators=(",", ":"),
    ).replace("</", "<\\/")

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>US Math KG — Stage A Live Spec Visualizer (58 DNAs)</title>
<style>
  :root {{
    --bg: #0f172a; --panel: #1e293b; --panel2: #162033; --border: #334155;
    --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8;
    --exp-bg: #064e3b; --exp-fg: #6ee7b7; --exp-bd: #10b981;
    --inf-bg: #78350f; --inf-fg: #fcd34d; --inf-bd: #f59e0b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 22px 26px 110px;
    background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    line-height: 1.5; font-size: 14px;
  }}
  .wrap {{ max-width: 1440px; margin: 0 auto; }}
  .hero {{
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 12px; padding: 18px 22px; margin-bottom: 20px;
  }}
  .hero-head {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 12px; }}
  h1 {{ margin: 0; font-size: 22px; color: #f8fafc; }}
  h1 code {{ color: var(--accent); font-size: 21px; }}
  .cov-inline {{ font-size: 18px; font-weight: 700; color: #f8fafc; }}
  .cov-inline span {{ color: var(--accent); }}
  .subtitle {{ color: var(--muted); font-size: 12.5px; margin-top: 2px; }}

  /* Clickable full-width 58-DNA proportional bar */
  .dna-bar-wrap {{ margin: 14px 0 10px; }}
  .dna-bar-label {{ display: flex; justify-content: space-between; align-items: center; font-size: 11.5px; color: var(--muted); margin-bottom: 6px; gap: 10px; flex-wrap: wrap; }}
  .dna-bar {{
    display: flex; width: 100%; height: 26px; background: #0b1220;
    border: 1px solid var(--border); border-radius: 6px; overflow: hidden;
  }}
  .seg {{
    height: 100%; background: #334155; border-right: 1px solid #0f172a;
    cursor: pointer; transition: background .12s, filter .12s; padding: 0; border-top: 0; border-bottom: 0; border-left: 0;
  }}
  .seg:last-child {{ border-right: none; }}
  .seg:hover {{ background: #64748b; }}
  .seg-approved {{ background: #14532d; }}
  .seg-approved:hover {{ background: #166534; }}
  .seg-active {{
    background: linear-gradient(90deg, #38bdf8, #34d399) !important;
    box-shadow: inset 0 0 0 1px rgba(255,255,255,0.45);
  }}

  .nav-row {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 8px; }}
  .nav-btn {{
    background: #0b1220; color: #e2e8f0; border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 10px; font-size: 12px; font-weight: 600; cursor: pointer;
  }}
  .nav-btn:hover {{ border-color: var(--accent); color: #fff; }}
  .dna-select {{
    background: #0b1220; color: #e2e8f0; border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 10px; font-size: 12px; max-width: 380px;
  }}
  .detail-pill {{
    font-size: 11px; padding: 2px 8px; border-radius: 99px; font-weight: 700;
    background: #0f2942; color: #7dd3fc; border: 1px solid #1e4976;
  }}
  .approve-box-wrap {{
    display: inline-flex; align-items: center; gap: 10px; flex-wrap: wrap;
    background: #0b1220; border: 1px solid var(--border); border-radius: 10px;
    padding: 8px 14px; margin-top: 8px;
  }}
  .approve-box-wrap.is-approved {{
    background: rgba(6, 78, 59, 0.45); border-color: #10b981;
  }}
  .approve-label {{
    display: inline-flex; align-items: center; gap: 8px; cursor: pointer;
    font-weight: 700; font-size: 13px; color: #f8fafc; user-select: none;
  }}
  .approve-label input[type=checkbox] {{
    width: 17px; height: 17px; accent-color: #10b981; cursor: pointer;
  }}
  .lock-meta {{
    font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: var(--muted);
  }}
  .approve-sync-msg {{
    font-size: 11.5px; color: #7dd3fc;
  }}
  .approve-sync-msg.err {{
    color: #fca5a5;
  }}

  .legend {{ display: flex; gap: 12px; flex-wrap: wrap; margin-top: 10px; align-items: center; font-size: 12px; color: var(--muted); }}
  .cov-audit-row {{ display: flex; align-items: flex-start; gap: 12px; flex-wrap: wrap; margin-top: 10px; }}
  .cov-pill-ok {{
    background: rgba(6, 78, 59, 0.55); color: #6ee7b7; border: 1px solid #10b981;
    padding: 4px 11px; border-radius: 99px; font-size: 12px;
  }}
  .cov-alert-bad {{
    background: rgba(127, 29, 29, 0.55); color: #fecaca; border: 1px solid #ef4444;
    padding: 10px 14px; border-radius: 8px; margin-top: 10px; font-size: 12.5px; width: 100%;
  }}
  .dna-desc-card {{
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 16px 20px; margin-bottom: 18px;
  }}
  .dna-desc-head {{
    display: flex; justify-content: space-between; align-items: center;
    flex-wrap: wrap; gap: 8px; margin-bottom: 10px;
  }}
  .dna-desc-title {{
    font-size: 13px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .05em; color: #93c5fd;
  }}
  .dna-meta-bar {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
  .dna-scope-lead {{
    font-size: 15px; font-weight: 600; color: #f8fafc; margin: 0 0 8px; line-height: 1.5;
  }}
  .dna-model-text {{
    font-size: 13.5px; color: #cbd5e1; margin: 0 0 12px; line-height: 1.55;
  }}
  .dna-model-text code, .dna-scope-lead code, .dna-note-text code {{
    background: #0b1220; color: #7dd3fc; padding: 1px 5px; border-radius: 4px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px;
  }}
  .dna-desc-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 10px; margin-top: 10px; padding-top: 12px; border-top: 1px solid #263245;
  }}
  .dna-desc-cell {{
    background: #141e30; border: 1px solid #263245; border-radius: 8px; padding: 10px 12px;
  }}
  .dna-cell-lbl {{
    font-size: 10.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .04em; color: var(--muted); margin-bottom: 5px;
  }}
  .dna-ep-details {{
    margin-top: 10px; padding-top: 10px; border-top: 1px solid #263245; font-size: 12.5px;
  }}
  .dna-ep-details summary {{ cursor: pointer; color: #cbd5e1; font-weight: 600; }}
  .dna-ep-list {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 6px; margin-top: 8px;
  }}
  .dna-ep-item {{
    background: #0b1220; border: 1px solid #263245; border-radius: 6px;
    padding: 6px 9px; font-size: 12px; color: #cbd5e1;
  }}
  .dna-ep-item code {{ color: #fca5a5; font-size: 11px; }}
  .dna-note-text {{ font-size: 12px; color: var(--muted); margin-top: 8px; }}
  .sb-summary {{ font-size: 12px; color: #c4b5fd; background: rgba(76, 29, 149, 0.35); border: 1px solid #7c3aed; border-radius: 8px; padding: 4px 11px; }}
  .sb-summary summary {{ cursor: pointer; }}
  .sb-pill-wrap {{ display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }}
  .sb-pill {{
    display: inline-block; font-family: ui-monospace, Menlo, monospace; font-size: 11px;
    background: rgba(76, 29, 149, 0.55); color: #ddd6fe; border: 1px solid #8b5cf6;
    padding: 1px 7px; border-radius: 99px;
  }}
  .sa-only-pill {{
    display: inline-block; font-family: ui-monospace, Menlo, monospace; font-size: 10.5px;
    background: #0b1220; color: #94a3b8; border: 1px solid #334155;
    padding: 1px 7px; border-radius: 99px;
  }}

  h2 {{ font-size: 16px; margin: 22px 0 10px; color: #f8fafc; border-bottom: 1px solid var(--border); padding-bottom: 6px; }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 99px;
    font-size: 10.5px; font-weight: 700; letter-spacing: .03em; flex-shrink: 0;
  }}
  .b-exp {{ background: var(--exp-bg); color: var(--exp-fg); }}
  .b-inf {{ background: var(--inf-bg); color: var(--inf-fg); }}
  .meta-chip {{
    display: inline-block; margin-top: 4px;
    background: #0b1220; color: var(--muted); border: 1px solid var(--border);
    padding: 1px 7px; border-radius: 5px; font-size: 11px;
  }}
  .math-form {{
    background: #0b1220; color: #7dd3fc; padding: 7px 11px;
    border-radius: 6px; font-size: 13.5px; font-weight: 700; display: inline-block; word-break: break-word;
  }}
  .bound-code {{
    background: #0b1220; color: #fde68a; padding: 3px 8px;
    border-radius: 5px; font-size: 12.5px; font-weight: 600;
  }}
  .var-code {{
    background: #0b1220; color: #c4b5fd; padding: 3px 8px;
    border-radius: 5px; font-size: 12.5px; font-weight: 600;
  }}
  .mono-title {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 700; color: #f8fafc; }}
  .card-table-wrap {{
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; overflow: hidden; margin-bottom: 16px;
  }}
  table.data-table {{ width: 100%; border-collapse: collapse; }}
  table.data-table th {{
    text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .04em;
    color: var(--muted); padding: 10px 14px; border-bottom: 1px solid var(--border); background: #141e30;
  }}
  table.data-table td {{
    padding: 14px; border-bottom: 1px solid #263245; vertical-align: top;
  }}
  table.data-table tr:last-child td {{ border-bottom: none; }}
  .col-form {{ width: 24%; border-right: 1px solid #263245; }}
  .col-vars {{ width: 30%; border-right: 1px solid #263245; }}
  .col-bounds {{ width: 32%; border-right: 1px solid #263245; }}
  .col-act {{ width: 14%; }}

  .stack-item {{
    padding: 9px 10px; background: #141e30; border: 1px solid #263245;
    border-radius: 8px; margin-bottom: 10px;
  }}
  .stack-item:last-child {{ margin-bottom: 0; }}
  .stack-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .sub-note {{ color: var(--muted); font-size: 11.5px; margin-top: 4px; }}
  .feas-chip {{
    display: inline-block; margin-top: 5px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; font-weight: 600;
    background: #0f2942; color: #7dd3fc; border: 1px solid #1e4976;
    padding: 1px 7px; border-radius: 5px;
  }}
  .slice-filter-box {{
    margin-top: 8px; padding: 6px 8px; background: rgba(15, 41, 66, 0.35);
    border: 1px dashed #26486d; border-radius: 6px;
  }}
  .slice-filter-lbl {{
    font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em;
    color: #93c5fd; margin-bottom: 2px;
  }}
  .muted-tag {{ color: var(--muted); font-size: 12px; font-style: italic; }}

  .chip-wrap {{ display: flex; flex-wrap: wrap; gap: 5px; }}
  .std-chip {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11.5px; font-weight: 600; padding: 3px 8px; border-radius: 5px;
    cursor: pointer; border: 1px solid transparent; transition: transform .08s, filter .15s;
  }}
  .std-chip:hover {{ transform: translateY(-1px); filter: brightness(1.18); }}
  .chip-exp {{ background: var(--exp-bg); color: var(--exp-fg); border-color: var(--exp-bd); }}
  .chip-inf {{ background: var(--inf-bg); color: var(--inf-fg); border-color: var(--inf-bd); }}
  .chip-cnt {{ opacity: 0.78; font-weight: 400; font-size: 10.5px; }}

  .chk {{ display: inline-flex; align-items: center; gap: 5px; font-size: 12px; cursor: pointer; color: #cbd5e1; }}
  .note-input-sm, .note-area {{
    background: #0b1220; border: 1px solid var(--border); color: var(--text);
    border-radius: 6px; padding: 6px 8px; font-size: 12px; width: 100%; margin-top: 6px; font-family: inherit;
  }}

  /* Modal Inspector */
  .modal-backdrop {{
    display: none; position: fixed; inset: 0; background: rgba(2, 6, 23, 0.78);
    backdrop-filter: blur(4px); z-index: 100; align-items: center; justify-content: center; padding: 20px;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .modal {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    max-width: 800px; width: 100%; max-height: 85vh; display: flex; flex-direction: column;
    box-shadow: 0 24px 60px rgba(0,0,0,0.55);
  }}
  .modal-head {{
    padding: 16px 20px; border-bottom: 1px solid var(--border);
    display: flex; justify-content: space-between; align-items: flex-start; gap: 12px;
  }}
  .modal-body {{ padding: 16px 20px; overflow-y: auto; }}
  .modal-close {{
    background: #0b1220; color: var(--muted); border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 13px; font-weight: 700;
  }}
  .modal-close:hover {{ color: #f8fafc; }}
  .std-box {{
    background: #0b1220; border-left: 3px solid var(--accent); padding: 10px 14px;
    border-radius: 0 8px 8px 0; margin-bottom: 14px; font-size: 13px; color: #e2e8f0;
  }}
  .lc-card {{
    padding: 8px 12px; border-radius: 8px; margin-bottom: 7px; font-size: 13px;
    border: 1px solid #263245; background: #141e30;
  }}
  .lc-card.lc-hit {{
    border-color: var(--exp-bd); border-left: 4px solid var(--exp-bd);
    background: rgba(6, 78, 59, 0.38); color: #f8fafc;
  }}
  .lc-card.lc-dim {{ opacity: 0.78; }}
  .uid {{ font-family: ui-monospace, Menlo, monospace; color: #64748b; font-size: 11px; margin-right: 4px; }}
  mark.hl {{ background: rgba(52, 211, 153, 0.42); color: #a7f3d0; padding: 1px 4px; border-radius: 3px; font-weight: 700; box-shadow: 0 0 0 1px rgba(52, 211, 153, 0.45); }}
  .lc-meta-row {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-top: 5px; font-size: 11px; color: #94a3b8; }}
  .lc-ptr {{ font-family: ui-monospace, Menlo, monospace; color: #7dd3fc; font-size: 10.5px; }}
  .lc-slice-row {{ display: flex; gap: 5px; flex-wrap: wrap; align-items: center; margin-top: 6px; padding-top: 5px; border-top: 1px dashed #263245; }}
  .lc-slice-lbl {{ font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: #93c5fd; margin-right: 2px; }}
  .lc-slice-chip {{
    display: inline-block; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 10.5px; font-weight: 600; background: #0b1220; color: #cbd5e1;
    border: 1px solid #334155; padding: 1px 6px; border-radius: 4px;
  }}
  .lc-slice-canon {{ background: #0f2942; color: #7dd3fc; border-color: #1e4976; }}

  /* Bottom Dock */
  .dock {{
    position: fixed; bottom: 0; left: 0; right: 0;
    background: rgba(15, 23, 42, 0.96); backdrop-filter: blur(8px);
    border-top: 1px solid var(--border); padding: 12px 26px;
    display: flex; justify-content: space-between; align-items: center; gap: 16px; z-index: 50;
  }}
  .dock-left {{ display: flex; align-items: center; gap: 12px; flex: 1; }}
  .dock-note {{
    flex: 1; max-width: 560px; background: #1e293b; border: 1px solid var(--border);
    color: var(--text); border-radius: 8px; padding: 8px 12px; font-size: 13px;
  }}
  .btn {{
    border: none; border-radius: 8px; padding: 9px 16px; font-weight: 700;
    font-size: 13px; cursor: pointer;
  }}
  .btn-primary {{ background: #38bdf8; color: #0f172a; }}
  .btn-primary:hover {{ background: #7dd3fc; }}
  .btn-ghost {{ background: #1e293b; color: #e2e8f0; border: 1px solid var(--border); }}
  .toast {{ color: #6ee7b7; font-size: 12.5px; font-weight: 600; display: none; }}
</style>
</head>
<body>
<div class="wrap">
  <div id="hero" class="hero"></div>
  <div id="content"></div>
</div>

<!-- Standard & LC Inspector Modal -->
<div id="stdModal" class="modal-backdrop" onclick="if(event.target===this) closeStdModal()">
  <div class="modal">
    <div class="modal-head">
      <div>
        <div id="mCtx" class="subtitle"></div>
        <h2 id="mTitle" style="margin:2px 0 0;border:none;padding:0;font-size:19px;"></h2>
      </div>
      <button type="button" class="modal-close" onclick="closeStdModal()">✕ Close</button>
    </div>
    <div id="mBody" class="modal-body"></div>
  </div>
</div>

<div class="dock">
  <div class="dock-left">
    <strong id="dockTitle" style="color:#f8fafc;"></strong>
    <input id="globalNote" class="dock-note" type="text" autocomplete="off" placeholder="Overall feedback on this DNA or visualizer..." oninput="saveNotes()">
  </div>
  <div style="display:flex;align-items:center;gap:10px;">
    <span id="toast" class="toast">Copied! Paste into chat.</span>
    <button class="btn btn-ghost" onclick="toggleInferred()">Toggle INFERRED Only</button>
    <button class="btn btn-primary" onclick="copyReview()">Copy Review Notes for Chat</button>
  </div>
</div>

<script>
const APP = {payload_json};
let CURRENT_ROOT = null;
let inferredOnly = false;

function esc(s) {{
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}}

function renderInlineCode(s) {{
  return esc(s).replace(/`([^`]+)`/g, '<code>$1</code>');
}}

const DOMAIN_LABELS = {{
  na: 'Number & Algebra',
  mg: 'Measurement & Geometry',
  dp: 'Data & Probability',
}};

const STAGE_LABELS = {{
  k: 'K', g1: 'G1', g2: 'G2', g3: 'G3', g4: 'G4', g5: 'G5', g6: 'G6', g7: 'G7', g8: 'G8',
  alg1: 'Alg 1', geom: 'Geom', alg2: 'Alg 2', plus: 'Plus (+)',
}};

function badgeHtml(st) {{
  return st === 'EXPLICIT'
    ? '<span class="badge b-exp">EXPLICIT</span>'
    : '<span class="badge b-inf">INFERRED</span>';
}}

function chipHtml(c) {{
  const cls = c.status === 'EXPLICIT' ? 'chip-exp' : 'chip-inf';
  return `<button type="button" class="std-chip ${{cls}}" data-nid="${{esc(c.nid)}}" data-regex="${{esc(c.regex)}}" data-ctx="${{esc(c.ctx)}}" onclick="openStdModal(this)">${{esc(c.nid)}} <span class="chip-cnt">(${{c.lc_count}})</span></button>`;
}}

const NOTES_BY_ROOT = {{}};

function clearLegacyStoredNotes() {{
  try {{
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i++) {{
      const k = localStorage.key(i);
      if (k && k.startsWith('us_stageA_notes_')) toRemove.push(k);
    }}
    toRemove.forEach(k => localStorage.removeItem(k));
  }} catch (e) {{}}
}}
clearLegacyStoredNotes();

function saveNotes() {{
  if (!CURRENT_ROOT) return;
  const state = {{ globalNote: document.getElementById('globalNote').value, items: {{}} }};
  document.querySelectorAll('[data-item]').forEach(el => {{
    const k = el.getAttribute('data-item');
    state.items[k] = {{
      ok: el.querySelector('.ok-box')?.checked ?? true,
      note: el.querySelector('.note-input-sm, .note-area')?.value || ''
    }};
  }});
  NOTES_BY_ROOT[CURRENT_ROOT] = state;
}}

function restoreNotes(rname) {{
  const state = NOTES_BY_ROOT[rname] || null;
  document.getElementById('globalNote').value = state?.globalNote || '';
  document.querySelectorAll('[data-item]').forEach(el => {{
    const k = el.getAttribute('data-item');
    const item = state?.items?.[k];
    const box = el.querySelector('.ok-box');
    if (box) box.checked = item ? item.ok : true;
    const inp = el.querySelector('.note-input-sm, .note-area');
    if (inp) inp.value = item ? (item.note || '') : '';
  }});
}}

function selectDNA(rname, pushHash = true) {{
  if (!APP.roots[rname]) rname = APP.bar[0].root_name;
  CURRENT_ROOT = rname;
  inferredOnly = false;
  if (pushHash) {{
    try {{ history.replaceState(null, '', '#' + rname); }} catch (e) {{}}
  }}
  const d = APP.roots[rname];
  document.title = `Stage A — #${{d.rank}} ${{d.root_name}}`;
  document.getElementById('dockTitle').textContent = `#${{d.rank}} ${{d.root_name}}`;

  // Bar segments (clickable!)
  const barHtml = APP.bar.map(b => {{
    const isCur = b.root_name === rname;
    const cls = isCur ? 'seg seg-active' : (b.status === 'APPROVED' ? 'seg seg-approved' : 'seg');
    const tip = `#${{b.rank}} ${{b.root_name}} — ${{b.lc_count}} / ${{APP.total_digital_lcs}} LCs (${{b.pct}}%) [${{b.status}}]`;
    return `<button type="button" class="${{cls}}" style="width:${{(100 * b.lc_count / APP.total_digital_lcs).toFixed(4)}}%" title="${{esc(tip)}}" onclick="selectDNA('${{b.root_name}}')"></button>`;
  }}).join('');

  // Dropdown options
  const idx = APP.bar.findIndex(b => b.root_name === rname);
  const prevRoot = APP.bar[Math.max(0, idx - 1)].root_name;
  const nextRoot = APP.bar[Math.min(APP.bar.length - 1, idx + 1)].root_name;
  const optsHtml = APP.bar.map(b =>
    `<option value="${{b.root_name}}" ${{b.root_name === rname ? 'selected' : ''}}>#${{b.rank}} ${{b.root_name}} (${{b.lc_count}} LCs · ${{b.pct}}% · ${{b.status}})</option>`
  ).join('');

  const detailLbl = d.detail_level === 'curated' ? `Tier ${{d.tier}} Curated Matrix`
                  : (d.detail_level === 'tier1_auto' ? 'Tier 1 Live Spec' : 'Tier 2 Live Preview');

  // Coverage audit pill
  let covHtml = '';
  if (d.orphaned.length > 0) {{
    const li = d.orphaned.map(o => `<li><strong>${{esc(o.nid)}}</strong> <span class="uid">${{esc(o.uid)}}</span> [missing ${{esc(o.missing)}}]: ${{esc(o.desc)}}</li>`).join('');
    covHtml = `<div class="cov-alert-bad">⚠️ Stage A Math Coverage: <strong>${{d.stage_a_covered}} / ${{d.lc_count}} LCs</strong> (${{d.orphaned.length}} ORPHANED)<ul>${{li}}</ul></div>`;
  }} else {{
    const sbPills = d.stage_b_tags.map(([t, cnt]) => `<span class="sb-pill">${{esc(t)}} <strong>(${{cnt}})</strong></span>`).join(' ');
    covHtml = `<div class="cov-audit-row">
      <span class="cov-pill-ok">✓ Stage A Math Coverage: <strong>${{d.stage_a_covered}} / ${{d.lc_count}} LCs</strong> (0 orphaned)</span>
      <details class="sb-summary"><summary>Stage B Delivery Carry-Over: <strong>${{d.stage_b_lc_count}} / ${{d.lc_count}} LCs</strong> (click to expand)</summary>
      <div class="sb-pill-wrap">${{sbPills || '<span class="sa-only-pill">None — 100% Stage A only</span>'}}</div></details>
    </div>`;
  }}

  document.getElementById('hero').innerHTML = `
    <div class="hero-head">
      <div>
        <div class="subtitle">STAGE A LIVE SPEC VISUALIZER &nbsp;·&nbsp; Status: <strong id="heroStatusText">${{esc(d.status)}}</strong> &nbsp;·&nbsp; <span class="detail-pill">${{detailLbl}}</span></div>
        <h1>#${{d.rank}}. <code>${{esc(d.root_name)}}</code></h1>
        <div class="approve-box-wrap${{d.status === 'APPROVED' ? ' is-approved' : ''}}" id="approveBoxWrap">
          <label class="approve-label">
            <input type="checkbox" id="dnaApproveChk" ${{d.status === 'APPROVED' ? 'checked' : ''}} onchange="toggleDnaApproval(this.checked)">
            ${{d.status === 'APPROVED' ? '🔒 Approved &amp; Spec Locked' : 'Approve &amp; Lock Spec (DNA + DDs + CVs + Shared Deps)'}}
          </label>
          <span class="lock-meta" title="Canonical 6-bucket effective closure SHA-256">sha256:${{esc(d.closure_sha256.slice(0, 12))}}</span>
          <span class="approve-sync-msg" id="approveSyncMsg">${{esc(APPROVAL_SYNC_MSG[d.root_name] || '')}}</span>
        </div>
      </div>
      <div class="cov-inline"><span>${{d.lc_count}}</span> / ${{APP.total_digital_lcs.toLocaleString()}} LCs &nbsp;(${{d.pct}}%)</div>
    </div>
    <div class="dna-bar-wrap">
      <div class="dna-bar-label">
        <span>Click any segment to jump across all 58 US Root DNAs (largest left → smallest right)</span>
        <span>Viewing: <strong>#${{d.rank}} ${{esc(d.root_name)}}</strong></span>
      </div>
      <div class="dna-bar">${{barHtml}}</div>
      <div class="nav-row">
        <button type="button" class="nav-btn" onclick="selectDNA('${{prevRoot}}')">◀ Prev</button>
        <select class="dna-select" onchange="selectDNA(this.value)">${{optsHtml}}</select>
        <button type="button" class="nav-btn" onclick="selectDNA('${{nextRoot}}')">Next ▶</button>
      </div>
    </div>
    <div class="legend">
      <span>Click any Standard chip to inspect the full written Standard &amp; LCs with explicit references highlighted:</span>
      <span class="badge b-exp">EXPLICIT</span> Explicitly mentioned in Standard or LC
      <span class="badge b-inf">INFERRED</span> Not explicitly mentioned — verify carefully
    </div>
    ${{covHtml}}
  `;

  // Section 1: Unified 4-column matrix
  const matrixRows = d.form_rows.map(frow => {{
    const fChips = frow.form_chips.map(chipHtml).join(' ');
    const bBlocks = frow.bounds.map(b => {{
      const bSt = (b.chips.length && b.chips.every(c => c.status === 'EXPLICIT')) ? 'EXPLICIT' : 'INFERRED';
      const bFeas = b.feasible ? `<div class="feas-chip">${{esc(b.feasible)}}</div>` : '';
      const bNote = b.note ? `<div class="sub-note">${{esc(b.note)}}</div>` : '';
      const bChips = b.chips.map(chipHtml).join(' ');
      return `<div class="stack-item" data-sub-status="${{bSt}}">
        <div class="stack-head"><code class="bound-code">${{esc(b.expr)}}</code>${{badgeHtml(bSt)}}</div>
        ${{bFeas}}${{bNote}}
        <div class="chip-wrap" style="margin-top:6px;">${{bChips}}</div>
      </div>`;
    }}).join('');

    const vBlocks = frow.variants.map(v => {{
      const vSt = v.chips.some(c => c.status === 'EXPLICIT') ? 'EXPLICIT' : 'INFERRED';
      const vChips = v.chips.map(chipHtml).join(' ');
      const bvStr = Object.entries(v.binds_variant || {{}}).map(([ax, vals]) => `${{ax}}=${{vals.join('|')}}`).join(', ');
      const bvHtml = bvStr ? `<div class="feas-chip">binds: ${{esc(bvStr)}}</div>` : '';
      const rafHtml = (v.required_answer_form && v.required_answer_form.length)
        ? `<div class="meta-chip">form: ${{esc(v.required_answer_form.join(' | '))}}</div>` : '';
      return `<div class="stack-item" data-sub-status="${{vSt}}">
        <div class="stack-head"><code class="var-code">${{esc(v.expr)}}</code>${{badgeHtml(vSt)}}</div>
        <div class="sub-note">${{esc(v.label)}}</div>
        ${{bvHtml}} ${{rafHtml}}
        <div class="chip-wrap" style="margin-top:6px;">${{vChips}}</div>
      </div>`;
    }}).join('');

    return `<tr data-item="Form: ${{esc(frow.form)}}">
      <td class="col-form"><code class="math-form">${{esc(frow.form)}}</code><div class="chip-wrap" style="margin-top:10px;">${{fChips}}</div></td>
      <td class="col-vars">${{vBlocks}}</td>
      <td class="col-bounds">${{bBlocks}}</td>
      <td class="col-act">
        <label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label>
        <textarea class="note-area" rows="3" autocomplete="off" placeholder="Notes / fixes..." oninput="saveNotes()"></textarea>
      </td>
    </tr>`;
  }}).join('');

  // Section 2: Additional DDs
  const ddRows = d.other_dd_rows.map(dd => {{
    const ddChips = dd.chips.length
      ? dd.chips.map(chipHtml).join(' ')
      : '<span class="muted-tag">Inferred pipeline dimension (no explicit standard citation)</span>';
    const mmHtml = dd.measured_metric
      ? `<br><span class="feas-chip">§1A/1B metric: ${{esc(dd.measured_metric)}} (${{esc(dd.metric_check_kind)}})</span>`
      : '';
    return `<tr data-item="DD Axis: ${{esc(dd.name)}}">
      <td class="col-form"><span class="mono-title">${{esc(dd.name)}}</span><br><span class="meta-chip">${{esc(dd.levels)}}</span>${{mmHtml}}</td>
      <td colspan="2">${{badgeHtml(dd.status)}}<div class="sub-note" style="margin-top:5px;">${{esc(dd.note)}}</div><div class="chip-wrap" style="margin-top:8px;">${{ddChips}}</div></td>
      <td class="col-act">
        <label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label>
        <input type="text" class="note-input-sm" autocomplete="off" placeholder="Fix..." oninput="saveNotes()">
      </td>
    </tr>`;
  }}).join('');

  // Section 3: Language & Vocabulary Gates (Stage A only)
  const p1 = d.phase1_hooks || {{}};
  const vgtChips = (p1.vocab_gated_terms || []).map(([t, pref, fb, stg, nid]) => {{
    const stgBadge = stg ? ` @ ${{stg}}` : '';
    const titleAttr = nid ? ` title="Introduced in ${{esc(nid)}}"` : '';
    return `<span class="meta-chip"${{titleAttr}}>${{esc(t)}}${{esc(stgBadge)}} → ${{esc(pref)}} / ${{esc(fb || '∅')}}</span>`;
  }}).join(' ');
  const vgtHtml = `<div><span class="sub-note" style="display:block;margin-bottom:6px;">Substitution Map (term @ intro_stage → preferred / fallback before intro_stage):</span>${{vgtChips}}</div>`;

  const bandsHtml = (p1.english_bands || []).map(b =>
    `<span class="feas-chip" style="margin:2px 4px 2px 0;display:inline-block;"><strong>${{esc(b.active_stages.join(', '))}}</strong>: ${{esc(b.lexicon_tier)}} · ≤${{b.max_words_per_sentence}} words/sentence · ≤${{b.max_sentences_per_stem}} sentences/stem · ≤${{b.max_syllables_non_math}} syllables/non-math word</span>`
  ).join('');
  const bannedPrev = (p1.banned_non_ccssm_preview || []).join(', ');
  const autoGateHtml = `<div class="sub-note" style="margin-top:8px;"><strong>Auto-blocked math terms</strong> @ earliest stage (<strong>${{esc(p1.min_stage || '')}}</strong>): <strong>${{p1.auto_blocked_count || 0}}</strong> later-stage CCSSM terms + <strong>${{p1.banned_non_ccssm_count || 0}}</strong> non-CCSSM terms (${{esc(bannedPrev)}}, …)</div>`
    + `<div style="margin-top:6px;"><span class="sub-note" style="display:block;margin-bottom:4px;">English Readability Whitelist Bands across this DNA's grades (${{esc((p1.stages || []).join(', '))}}):</span>${{bandsHtml}}</div>`;

  const homEntries = Object.entries(p1.homonym_guards || {{}});
  const homChips = homEntries.map(([t, g]) => {{
    const kind = (g.allowed_everyday_regexes && g.allowed_everyday_regexes.length) ? 'homonym' : 'inflection-guard';
    return `<span class="feas-chip">${{kind}}[${{esc(t)}}] @ ${{esc(g.math_intro_stage)}}</span>`;
  }}).join(' ');
  const homHtml = `<div class="sub-note" style="margin-top:8px;">${{homChips ? homChips + ' · ' : ''}}All <strong>${{p1.global_homonym_count || 0}}</strong> global homonym guards (e.g. table, point, mean, product, line, face) are active on every stem across all grades.</div>`;

  const primaryDdHdr = (d.primary_bound_axes && d.primary_bound_axes.length)
    ? '<div style="margin-top:4px;text-transform:none;letter-spacing:0;font-weight:500;">' + d.primary_bound_axes.map(ax => {{
        const mm = ax.measured_metric ? ` · §1A/1B: ${{esc(ax.measured_metric)}}` : '';
        return `<span class="feas-chip" style="margin-top:2px;">${{esc(ax.name)}} · ${{esc(ax.levels)}}${{mm}}</span>`;
      }}).join(' ') + '</div>'
    : '';

  // DNA Overview & Pedagogical Scope card (plain-English description above symbolic forms)
  const domLabel = DOMAIN_LABELS[d.domain] || d.domain;
  const stageList = (d.stages || []).map(s => STAGE_LABELS[s] || s).join(' · ');
  const acPills = (d.answer_contracts || []).map(a => `<span class="feas-chip" style="margin:2px 4px 2px 0;">${{esc(a)}}</span>`).join('');
  const txtFmtPills = (d.textual_formatters || []).map(f => `<span class="meta-chip" style="margin:2px 4px 2px 0;">${{esc(f)}}</span>`).join('');
  const visFmtPills = (d.visual_formatters || []).map(f => `<span class="feas-chip" style="margin:2px 4px 2px 0;">${{esc(f)}}</span>`).join('');
  const odPills = (d.open_decisions || []).map(od => `<span class="sb-pill" style="margin:0 4px 0 0;">${{esc(od)}}</span>`).join('');
  const epItems = (d.error_patterns || []).map(ep =>
    `<div class="dna-ep-item"><code>${{esc(ep.label)}}</code> — ${{renderInlineCode(ep.description)}}${{ep.applies_when ? ` <span class="muted-tag">(${{esc(ep.applies_when)}})</span>` : ''}}</div>`
  ).join('');
  const epHtml = (d.error_patterns && d.error_patterns.length)
    ? `<details class="dna-ep-details"><summary>Targeted Misconceptions / Distractor Families (${{d.error_patterns.length}} patterns — click to expand)</summary><div class="dna-ep-list">${{epItems}}</div></details>`
    : '';
  const notesRow = (d.hint_contract_notes || odPills)
    ? `<div class="dna-note-text">${{d.hint_contract_notes ? '<strong>Contract Notes:</strong> ' + renderInlineCode(d.hint_contract_notes) : ''}}${{odPills ? ' &nbsp;' + odPills : ''}}</div>`
    : '';
  const descCardHtml = `
    <div class="dna-desc-card">
      <div class="dna-desc-head">
        <span class="dna-desc-title">DNA Description &amp; Pedagogical Scope</span>
        <div class="dna-meta-bar">
          <span class="detail-pill">${{esc(domLabel)}}</span>
          <span class="meta-chip" style="margin-top:0;">type: <strong>${{esc(d.dna_type)}}</strong></span>
          <span class="meta-chip" style="margin-top:0;">grades: <strong>${{esc(stageList)}}</strong></span>
          <span class="meta-chip" style="margin-top:0;"><strong>${{d.node_count}}</strong> standards · <strong>${{d.lc_count}}</strong> LCs</span>
          <span class="meta-chip" style="margin-top:0;">LC cases: <strong>${{esc(d.lc_case_status || 'pending')}}</strong></span>
        </div>
      </div>
      <p class="dna-scope-lead">${{renderInlineCode(d.scope || '')}}</p>
      <p class="dna-model-text"><strong>Givens &amp; Answer Model:</strong> ${{renderInlineCode(d.givens_and_answer_model || '')}}</p>
      <div class="dna-desc-grid">
        <div class="dna-desc-cell">
          <div class="dna-cell-lbl">Core Mathematical Model &amp; Answer Contracts</div>
          <div class="dna-model-text" style="margin-bottom:6px;">${{renderInlineCode(d.sympy_formula_summary || '')}}</div>
          <div>${{acPills}}</div>
        </div>
        <div class="dna-desc-cell">
          <div class="dna-cell-lbl">Compatible Formatters (${{(d.textual_formatters || []).length}} textual · ${{(d.visual_formatters || []).length}} visual)</div>
          <div>${{txtFmtPills}}</div>
          <div style="margin-top:4px;">${{visFmtPills || '<span class="muted-tag">Textual only</span>'}}</div>
        </div>
      </div>
      ${{notesRow}}
      ${{epHtml}}
    </div>
  `;

  document.getElementById('content').innerHTML = `
    ${{descCardHtml}}
    <h2>1. Symbolic Output Forms · Contextual Variants · DD Bounds</h2>
    <div class="card-table-wrap">
      <table class="data-table">
        <thead><tr>
          <th>Symbolic Output Form &amp; Standards</th>
          <th>Contextual Variants (derived from symbolic outputs) &amp; Standards</th>
          <th>DD Bounds (in form symbols)${{primaryDdHdr}}</th>
          <th>Review</th>
        </tr></thead>
        <tbody>${{matrixRows}}</tbody>
      </table>
    </div>
    <h2>2. Additional Difficulty Dimensions</h2>
    <div class="card-table-wrap">
      <table class="data-table">
        <thead><tr>
          <th>Difficulty Axis &amp; Levels</th>
          <th colspan="2">Evidence &amp; Standards</th>
          <th>Review</th>
        </tr></thead>
        <tbody>${{ddRows}}</tbody>
      </table>
    </div>
    <h2>3. Language &amp; Vocabulary Gates</h2>
    <div class="card-table-wrap">
      <table class="data-table">
        <thead><tr>
          <th>Gate Family</th>
          <th colspan="2">Compiled Phase-1 Language Contract</th>
          <th>Review</th>
        </tr></thead>
        <tbody>
          <tr data-item="Phase-1 Hook: Vocab & Homonym Gates">
            <td class="col-form"><span class="mono-title">Term Substitution Map &amp; Grade-Band Language Gates</span></td>
            <td colspan="2">${{vgtHtml}}${{autoGateHtml}}${{homHtml}}</td>
            <td class="col-act"><label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label><input type="text" class="note-input-sm" autocomplete="off" placeholder="Fix..." oninput="saveNotes()"></td>
          </tr>
        </tbody>
      </table>
    </div>
  `;
  restoreNotes(rname);
}}

function highlightText(text, rxStr) {{
  const safe = esc(text);
  if (!rxStr) return {{ html: safe, matched: false }};
  const rx = new RegExp(rxStr, 'gi');
  let matched = false;
  const html = safe.replace(rx, m => {{ matched = true; return '<mark class="hl">' + m + '</mark>'; }});
  return {{ html, matched }};
}}

function openStdModal(btn) {{
  const nid = btn.getAttribute('data-nid');
  const rxStr = btn.getAttribute('data-regex') || '';
  const ctx = btn.getAttribute('data-ctx') || '';
  const data = APP.roots[CURRENT_ROOT]?.std_modal?.[nid];
  if (!data) return;

  document.getElementById('mCtx').textContent = 'Checking explicit references for: ' + ctx;
  document.getElementById('mTitle').textContent = `${{nid}}  (${{data.lcs.length}} digital LCs · stage: ${{data.stage}})`;

  const stdRes = highlightText(data.description, rxStr);
  let body = '<div class="std-box"><strong>Standard:</strong> ' + stdRes.html + '</div>';

  const scored = data.lcs.map(lc => ({{ lc, res: highlightText(lc.description, rxStr) }}));
  scored.sort((a, b) => (b.res.matched ? 1 : 0) - (a.res.matched ? 1 : 0));

  const hitCount = scored.filter(x => x.res.matched).length;
  const explicitAnywhere = hitCount > 0 || stdRes.matched;
  body += '<div class="subtitle" style="margin-bottom:8px;">' +
          (explicitAnywhere ? '<strong>EXPLICIT</strong> — highlighted below' : '<strong>INFERRED</strong> — not explicitly written in this standard/LC text') +
          '</div>';

  scored.forEach(({{ lc, res }}) => {{
    const cls = res.matched ? 'lc-card lc-hit' : (hitCount > 0 ? 'lc-card lc-dim' : 'lc-card');
    const sbHtml = (lc.stage_b && lc.stage_b.length)
      ? lc.stage_b.map(t => '<span class="sb-pill">Stage B: ' + esc(t) + '</span>').join(' ')
      : '<span class="sa-only-pill">Stage A only</span>';
    const ptrHtml = '<span class="lc-ptr">Stage A → ' + esc(lc.stage_a_ptr || '') + '</span>';
    const sliceHtml = (lc.dd_slice && lc.dd_slice.length)
      ? '<div class="lc-slice-row"><span class="lc-slice-lbl">DD Slice:</span>' + lc.dd_slice.map(s =>
          `<span class="lc-slice-chip${{s.is_canonical ? ' lc-slice-canon' : ''}}">${{esc(s.key)}} = ${{esc(s.val)}}${{esc(s.example || '')}}</span>`
        ).join('') + '</div>'
      : '';
    body += `<div class="${{cls}}"><div><span class="uid">${{esc(lc.id)}}</span> ${{res.html}}</div><div class="lc-meta-row">${{ptrHtml}} ${{sbHtml}}</div>${{sliceHtml}}</div>`;
  }});

  document.getElementById('mBody').innerHTML = body;
  document.getElementById('stdModal').classList.add('open');
}}

function closeStdModal() {{ document.getElementById('stdModal').classList.remove('open'); }}
document.addEventListener('keydown', e => {{ if (e.key === 'Escape') closeStdModal(); }});

function toggleInferred() {{
  inferredOnly = !inferredOnly;
  document.querySelectorAll('.stack-item').forEach(el => {{
    if (!inferredOnly) {{ el.style.display = ''; return; }}
    const hasInf = el.querySelector('.b-inf, .chip-inf');
    el.style.display = hasInf ? '' : 'none';
  }});
}}

function copyReview() {{
  const d = APP.roots[CURRENT_ROOT];
  const lines = [];
  const flagged = [];
  document.querySelectorAll('[data-item]').forEach(el => {{
    const name = el.getAttribute('data-item');
    const ok = el.querySelector('.ok-box')?.checked ?? true;
    const note = (el.querySelector('.note-input-sm, .note-area')?.value || '').trim();
    if (!ok || note) {{
      flagged.push(`- [${{ok ? 'NOTE' : 'NEEDS_FIX'}}] ${{name}}${{note ? ': ' + note : ''}}`);
    }}
  }});
  const gnote = document.getElementById('globalNote').value.trim();
  const verdict = flagged.length === 0 ? 'APPROVED' : 'NEEDS_FIX';
  lines.push(`Stage A Review — #${{d.rank}} ${{d.root_name}}: ${{verdict}}`);
  if (gnote) lines.push(`General Note: ${{gnote}}`);
  if (flagged.length) {{
    lines.push('Items:');
    lines.push(...flagged);
  }}
  navigator.clipboard.writeText(lines.join('\\n')).then(() => {{
    const t = document.getElementById('toast');
    t.style.display = 'inline';
    setTimeout(() => t.style.display = 'none', 3000);
  }});
}}

window.addEventListener('hashchange', () => {{
  const h = location.hash.replace(/^#/, '');
  if (h && APP.roots[h] && h !== CURRENT_ROOT) selectDNA(h, false);
}});

window.addEventListener('pageshow', (e) => {{
  if (e.persisted) {{
    Object.keys(NOTES_BY_ROOT).forEach(k => delete NOTES_BY_ROOT[k]);
    if (CURRENT_ROOT) restoreNotes(CURRENT_ROOT);
  }}
}});

const initHash = location.hash.replace(/^#/, '');
const APPROVAL_SYNC_MSG = {{}};

function _setRootApprovalLocal(rname, isApproved, msg, isErr = false) {{
  const st = isApproved ? 'APPROVED' : 'PENDING';
  if (APP.roots[rname]) APP.roots[rname].status = st;
  const b = APP.bar.find(x => x.root_name === rname);
  if (b) b.status = st;
  if (msg !== undefined) APPROVAL_SYNC_MSG[rname] = msg;
  if (CURRENT_ROOT === rname) {{
    selectDNA(rname, false);
    const el = document.getElementById('approveSyncMsg');
    if (el) {{
      el.textContent = msg || '';
      el.className = isErr ? 'approve-sync-msg err' : 'approve-sync-msg';
    }}
  }}
}}

async function loadLiveApprovals() {{
  if (location.protocol === 'file:') return;
  try {{
    const latest = {{}};
    let cursor = null;
    for (let page = 0; page < 20; page++) {{
      const q = cursor ? `?limit=100&cursor=${{encodeURIComponent(cursor)}}` : '?limit=100';
      const resp = await fetch(`./.herenow/data/{SITE_DATA_COLLECTION}${{q}}`);
      if (!resp.ok) {{
        const body = await resp.json().catch(() => ({{}}));
        const code = body.code || resp.statusText || 'error';
        APPROVAL_SYNC_MSG[CURRENT_ROOT] = `Site Data read error (${{resp.status}} ${{code}})`;
        const el = document.getElementById('approveSyncMsg');
        if (el) {{ el.textContent = APPROVAL_SYNC_MSG[CURRENT_ROOT]; el.className = 'approve-sync-msg err'; }}
        return;
      }}
      const payload = await resp.json();
      for (const rec of (payload.records || [])) {{
        const d = rec.data || {{}};
        if (d.root_name && !(d.root_name in latest)) {{
          latest[d.root_name] = d;
        }}
      }}
      if (!payload.nextCursor) break;
      cursor = payload.nextCursor;
    }}
    for (const [rname, rec] of Object.entries(latest)) {{
      if (!APP.roots[rname]) continue;
      const isApp = !!rec.approved;
      const st = isApp ? 'APPROVED' : 'PENDING';
      APP.roots[rname].status = st;
      const b = APP.bar.find(x => x.root_name === rname);
      if (b) b.status = st;
      const stale = isApp && rec.closure_sha256 && rec.closure_sha256 !== APP.roots[rname].closure_sha256;
      APPROVAL_SYNC_MSG[rname] = stale
        ? '⚠️ Spec changed since browser approval — re-check to re-lock'
        : (isApp ? '✓ Synced (here.now)' : '');
    }}
    if (CURRENT_ROOT) selectDNA(CURRENT_ROOT, false);
  }} catch (err) {{
    APPROVAL_SYNC_MSG[CURRENT_ROOT] = `Site Data unreachable: ${{err.message || err}}`;
    const el = document.getElementById('approveSyncMsg');
    if (el) {{ el.textContent = APPROVAL_SYNC_MSG[CURRENT_ROOT]; el.className = 'approve-sync-msg err'; }}
  }}
}}

async function toggleDnaApproval(checked) {{
  const rname = CURRENT_ROOT;
  const d = APP.roots[rname];
  if (!d) return;
  const chk = document.getElementById('dnaApproveChk');
  const msgEl = document.getElementById('approveSyncMsg');
  if (location.protocol === 'file:') {{
    const cmd = checked
      ? `PYTHONPATH=. .venv/bin/python review/build_visualizer.py --approve ${{rname}}`
      : `PYTHONPATH=. .venv/bin/python review/build_visualizer.py --set-pending ${{rname}}`;
    if (msgEl) {{ msgEl.textContent = `Local file mode — run: ${{cmd}}`; msgEl.className = 'approve-sync-msg'; }}
    return;
  }}
  if (chk) chk.disabled = true;
  if (msgEl) {{ msgEl.textContent = 'Saving to here.now...'; msgEl.className = 'approve-sync-msg'; }}
  const gnote = (document.getElementById('globalNote')?.value || '').trim().slice(0, 500);
  const body = {{
    root_name: rname,
    approved: !!checked,
    closure_sha256: d.closure_sha256,
    toggled_at: new Date().toISOString(),
  }};
  if (gnote) body.note = gnote;
  try {{
    const resp = await fetch(`./.herenow/data/{SITE_DATA_COLLECTION}`, {{
      method: 'POST',
      headers: {{
        'Content-Type': 'application/json',
        'Idempotency-Key': (crypto && crypto.randomUUID) ? crypto.randomUUID() : `${{rname}}-${{Date.now()}}`,
      }},
      body: JSON.stringify(body),
    }});
    if (!resp.ok) {{
      const errJson = await resp.json().catch(() => ({{}}));
      const code = errJson.code || resp.statusText || 'error';
      if (chk) {{ chk.checked = !checked; chk.disabled = false; }}
      _setRootApprovalLocal(rname, !checked, `Save failed (${{resp.status}} ${{code}}): ${{errJson.message || ''}}`, true);
      return;
    }}
    _setRootApprovalLocal(
      rname,
      checked,
      checked ? '✓ Saved to here.now — run --sync-approvals locally to lock in git' : 'Unlocked on here.now — run --sync-approvals locally',
      false,
    );
  }} catch (err) {{
    if (chk) {{ chk.checked = !checked; chk.disabled = false; }}
    _setRootApprovalLocal(rname, !checked, `Network error: ${{err.message || err}}`, true);
  }}
}}

selectDNA(initHash && APP.roots[initHash] ? initHash : 'addition_subtraction', false);
loadLiveApprovals();
</script>
</body>
</html>
"""
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SITE_DIR / "index.html"
    out_path.write_text(html_doc, encoding="utf-8")
    herenow_dir = SITE_DIR / ".herenow"
    herenow_dir.mkdir(parents=True, exist_ok=True)
    data_manifest_path = herenow_dir / "data.json"
    data_manifest_path.write_text(json.dumps(SITE_DATA_MANIFEST, indent=2) + "\n", encoding="utf-8")
    OBLIGATIONS_PATH.write_text(json.dumps(all_obligations, indent=2) + "\n", encoding="utf-8")

    total_covered = sum(r["stage_a_covered"] for r in all_roots_payload.values())
    total_orphaned = sum(len(r["orphaned"]) for r in all_roots_payload.values())
    if total_orphaned > 0 or total_covered != total_digital_kg:
        raise ValueError(
            f"Incomplete Stage A coverage: covered={total_covered}/{total_digital_kg}, orphaned={total_orphaned}"
        )
    print(
        f"Built 58-DNA Stage A Visualizer: {out_path} "
        f"(roots={len(all_roots_payload)}, digital_lcs_covered={total_covered}/{total_digital_kg}, "
        f"orphaned={total_orphaned}, obligations_written={len(all_obligations)})"
    )
    return out_path


def _read_herenow_api_key() -> str:
    env_key = os.environ.get("HERENOW_API_KEY", "").strip()
    if env_key:
        return env_key
    cred_path = Path.home() / ".herenow" / "credentials"
    if cred_path.exists():
        key = cred_path.read_text(encoding="utf-8").strip()
        if key:
            return key
    raise RuntimeError(
        "Missing here.now API key (set HERENOW_API_KEY or save to ~/.herenow/credentials)"
    )


def _sync_approvals_from_herenow(plan: dict, ledger: dict, slug: str) -> List[str]:
    """Pull latest per-DNA approval toggles from here.now Site Data and lock in review_ledger.json."""
    api_key = _read_herenow_api_key()
    latest: Dict[str, dict] = {}
    cursor: Optional[str] = None
    for _ in range(50):
        qs = f"?limit=100&cursor={cursor}" if cursor else "?limit=100"
        url = f"https://here.now/api/v1/publishes/{slug}/data/{SITE_DATA_COLLECTION}{qs}"
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "X-HereNow-Client": "antigravity/build_visualizer",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"here.now Site Data sync failed ({exc.code}) for {url}: {err_body}"
            ) from exc
        for rec in payload.get("records", []):
            data = rec.get("data") or {}
            rn = data.get("root_name")
            if rn and rn not in latest:
                latest[rn] = data
        cursor = payload.get("nextCursor")
        if not cursor:
            break

    plan_roots = {r["root_name"] for r in plan["roots"]}
    changes: List[str] = []
    stage_a = ledger.setdefault("stage_a", {})
    for rname, rec in sorted(latest.items()):
        if rname not in plan_roots:
            raise ValueError(f"Unknown root_name {rname!r} in here.now Site Data")
        want_approved = bool(rec.get("approved"))
        entry = stage_a.setdefault(rname, {})
        cur_status = entry.get("status", "PENDING")
        if want_approved:
            cur_lock = compute_dna_lock(plan, rname)
            rec_sha = rec.get("closure_sha256", "")
            if rec_sha != cur_lock["closure_sha256"]:
                raise ValueError(
                    f"Stale browser approval for '{rname}': visualizer approved sha256 "
                    f"{rec_sha[:12]} != local plan sha256 {cur_lock['closure_sha256'][:12]}. "
                    f"Rebuild/republish the visualizer and re-approve the updated page."
                )
            if cur_status != "APPROVED" or (entry.get("lock") or {}).get("closure_sha256") != rec_sha:
                entry["status"] = "APPROVED"
                entry["lock"] = build_lock_record(
                    plan,
                    rname,
                    REPO_ROOT,
                    reason=rec.get("note", "") or f"Approved on here.now ({slug})",
                    source=f"here.now:{slug}",
                )
                changes.append(f"APPROVED & LOCKED {rname} (sha256:{rec_sha[:12]})")
        else:
            if cur_status != "PENDING" or "lock" in entry:
                entry["status"] = "PENDING"
                entry.pop("lock", None)
                changes.append(f"UNLOCKED (PENDING) {rname}")
    return changes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--approve", default="", help="Mark a root APPROVED and lock its 6-bucket closure in review_ledger.json")
    parser.add_argument("--relock", default="", help="Refresh lock hashes for an already-APPROVED root after human review (requires --reason)")
    parser.add_argument("--relock-affected", action="store_true", help="Refresh lock hashes for all APPROVED roots whose closure changed (requires --reason)")
    parser.add_argument("--set-pending", default="", help="Reset a root to PENDING and remove its lock in review_ledger.json")
    parser.add_argument("--reason", default="", help="Human-judgment reason recorded on --approve / --relock / --relock-affected")
    parser.add_argument("--sync-approvals", action="store_true", help="Sync live Approved checkboxes from here.now Site Data into review_ledger.json")
    parser.add_argument("--slug", default=DEFAULT_HERENOW_SLUG, help="here.now slug for --sync-approvals")
    args = parser.parse_args()

    plan = _load_plan()
    valid_roots = {r["root_name"] for r in plan["roots"]}

    if args.sync_approvals:
        ledger = _load_ledger()
        changes = _sync_approvals_from_herenow(plan, ledger, args.slug)
        _save_ledger(ledger)
        if changes:
            for c in changes:
                print(f"[sync] {c}")
        else:
            print(f"[sync] No approval changes from here.now ({args.slug})")

    if args.approve:
        if args.approve not in valid_roots:
            raise ValueError(f"Unknown root_name {args.approve!r}")
        ledger = _load_ledger()
        entry = ledger.setdefault("stage_a", {}).setdefault(args.approve, {})
        entry["status"] = "APPROVED"
        entry["lock"] = build_lock_record(
            plan, args.approve, REPO_ROOT, reason=args.reason or "Owner approved via CLI", source="cli"
        )
        _save_ledger(ledger)
        print(
            f"Marked Stage A '{args.approve}' as APPROVED & LOCKED "
            f"(sha256:{entry['lock']['closure_sha256'][:12]}) in {LEDGER_PATH}"
        )

    if args.relock:
        if args.relock not in valid_roots:
            raise ValueError(f"Unknown root_name {args.relock!r}")
        if not args.reason.strip():
            raise ValueError("--relock requires a non-empty --reason recording human judgment permission")
        ledger = _load_ledger()
        entry = ledger.setdefault("stage_a", {}).setdefault(args.relock, {})
        if entry.get("status") != "APPROVED":
            raise ValueError(f"Cannot --relock '{args.relock}': status is {entry.get('status')!r}, not 'APPROVED'")
        entry["lock"] = build_lock_record(
            plan, args.relock, REPO_ROOT, reason=args.reason.strip(), source="cli_relock"
        )
        _save_ledger(ledger)
        print(
            f"Re-locked Stage A '{args.relock}' "
            f"(sha256:{entry['lock']['closure_sha256'][:12]}, reason={args.reason.strip()!r}) in {LEDGER_PATH}"
        )

    if args.relock_affected:
        if not args.reason.strip():
            raise ValueError("--relock-affected requires a non-empty --reason recording human judgment permission")
        ledger = _load_ledger()
        stage_a = ledger.get("stage_a", {})
        relocked: List[str] = []
        for rname, entry in sorted(stage_a.items()):
            if entry.get("status") != "APPROVED":
                continue
            cur = compute_dna_lock(plan, rname)
            old_sha = (entry.get("lock") or {}).get("closure_sha256")
            if cur["closure_sha256"] != old_sha:
                entry["lock"] = build_lock_record(
                    plan, rname, REPO_ROOT, reason=args.reason.strip(), source="cli_relock_affected"
                )
                relocked.append(rname)
        _save_ledger(ledger)
        print(f"Re-locked {len(relocked)} affected APPROVED root(s): {relocked}")

    if args.set_pending:
        if args.set_pending not in valid_roots:
            raise ValueError(f"Unknown root_name {args.set_pending!r}")
        ledger = _load_ledger()
        entry = ledger.setdefault("stage_a", {}).setdefault(args.set_pending, {})
        entry["status"] = "PENDING"
        entry.pop("lock", None)
        _save_ledger(ledger)
        print(f"Reset Stage A '{args.set_pending}' to PENDING (unlocked) in {LEDGER_PATH}")

    build_visualizer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
