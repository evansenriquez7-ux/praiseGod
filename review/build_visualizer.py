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
    """Compact bound expression for one LC case in Column-3 style, e.g. 'add: a, b, c: [0, 5] (a + b == c)'."""
    parts: List[str] = []
    pconds = case.get("param_conditions") or {}
    is_frac = case.get("case_shape") in ("frac_single", "frac_pair")
    syms = [s for s in ("a", "b", "c", "d", "e") if s in case]
    i = 0
    while i < len(syms):
        j = i
        while (
            j + 1 < len(syms)
            and case[syms[j + 1]] == case[syms[i]]
            and pconds.get(syms[j + 1]) == pconds.get(syms[i])
        ):
            j += 1
        val = case[syms[i]]
        cond = pconds.get(syms[i])
        cond_str = f" ({cond})" if cond else ""
        if is_frac:
            set_str = "{" + ", ".join(str(x) for x in val) + "}"
            parts.append(f"{', '.join(syms[i:j + 1])} ∈ {set_str}{cond_str}")
        else:
            lo, hi = val
            parts.append(f"{', '.join(syms[i:j + 1])}: [{lo:,}, {hi:,}]{cond_str}")
        i = j + 1
    dc = case.get("domain_constraints") or []
    guard_str = f" ({'; '.join(dc)})" if dc else ""
    return "+".join(case["operation"]) + ": " + " · ".join(parts) + guard_str


def _format_lc_variant_expr(expr: str, bind: dict) -> str:
    """Narrow a dual-operation '|' variant expression to the operation(s) bound to this LC."""
    if "|" not in expr:
        return expr
    parts = [p.strip() for p in expr.split("|")]
    ops = bind.get("operation") or []
    if len(parts) == 2 and ops:
        lhs, rhs = parts
        op_set = set(ops)
        is_add_sub = ("+" in lhs and "−" not in lhs and "-" not in lhs) and ("−" in rhs or "-" in rhs)
        is_mul_div = ("×" in lhs and "÷" not in lhs) and ("÷" in rhs)
        if is_add_sub:
            if op_set == {"add"}:
                return lhs
            if op_set == {"subtract"}:
                return rhs
            if op_set == {"add", "subtract"}:
                return f"{lhs}; {rhs}"
        if is_mul_div:
            if op_set == {"multiply"}:
                return lhs
            if op_set == {"divide"}:
                return rhs
            if op_set == {"multiply", "divide"}:
                return f"{lhs}; {rhs}"
    return expr


_REGROUPING_EVIDENCE_RX = (
    r"\b(?:regroup\w*|"
    r"(?:compos\w*|decompos\w*)(?:\s+or\s+(?:compos\w*|decompos\w*))?\s+(?:a\s+)?(?:tens?|hundreds?)|"
    r"carry|borrow)\b"
)


def _text_matches_any(std_desc: str, lc_desc: str, rx: str) -> bool:
    return bool(rx and (re.search(rx, std_desc, flags=re.IGNORECASE) or re.search(rx, lc_desc, flags=re.IGNORECASE)))


def _text_matches_lc(lc_desc: str, rx: str) -> bool:
    return bool(rx and re.search(rx, lc_desc, flags=re.IGNORECASE))


def _inherited_or_reason(std_desc: str, rxs: List[str], fallback: str) -> str:
    if std_desc and any(rx and re.search(rx, std_desc, flags=re.IGNORECASE) for rx in rxs):
        return "Inherited from parent standard (not explicitly stated in this LC's text)."
    return fallback


def _case_bound_evidence_regex(case: dict) -> str:
    if case.get("case_shape") in ("frac_single", "frac_pair"):
        return ""
    hi_vals = []
    digit_pats: List[str] = []
    for s in ("a", "b", "c", "d", "e"):
        v = case.get(s)
        if isinstance(v, list) and len(v) == 2 and isinstance(v[0], (int, float)) and isinstance(v[1], (int, float)):
            lo, hi = int(v[0]), int(v[1])
            hi_vals.append(hi)
            if lo in (0, 1, 2) and hi == 9 and "(?:one|1)[- ]digit" not in digit_pats:
                digit_pats.append("(?:one|1)[- ]digit")
            elif lo in (0, 1, 10) and hi == 99 and "(?:two|2)[- ]digit" not in digit_pats:
                digit_pats.append("(?:two|2)[- ]digit")
            elif lo in (0, 1, 100) and hi == 999 and "(?:three|3)[- ]digit" not in digit_pats:
                digit_pats.append("(?:three|3)[- ]digit")
            elif lo in (0, 1, 1000) and hi == 9999 and "(?:four|4)[- ]digit" not in digit_pats:
                digit_pats.append("(?:four|4)[- ]digit")
    if not hi_vals:
        return ""
    hi = max(hi_vals)
    if hi <= 0:
        return ""
    hi_pat = f"{hi:,}".replace(",", ",?")
    alts = [
        rf"within\s+{hi_pat}",
        rf"less\s+than\s+(?:or\s+equal\s+to\s+)?{hi_pat}",
        rf"make(?:s)?\s+{hi_pat}",
        rf"up\s+to\s+{hi_pat}",
    ] + digit_pats
    return rf"\b(?:{'|'.join(alts)})\b"


def _format_case_chips(
    rname: str,
    cases: List[dict],
    roles: dict,
    evidence_ctx: Optional[dict] = None,
) -> List[dict]:
    out: List[dict] = []
    multi = len(cases) > 1
    std_desc = (evidence_ctx or {}).get("std_desc", "")
    lc_desc = (evidence_ctx or {}).get("lc_desc", "")
    form_rx_map = (evidence_ctx or {}).get("form_rx_map", {})
    bound_ev_map = (evidence_ctx or {}).get("bound_ev_map", {})
    op_ev_map = (evidence_ctx or {}).get("op_ev_map", {})
    nid = (evidence_ctx or {}).get("nid", "")

    for case in cases:
        sf_id = case["form_id"]
        shape = case.get("case_shape", "binary")
        ops = case["operation"]
        of = case.get("operand_form", [])
        tag = f"[{'+'.join(ops)}{'/' + ','.join(of) if of else ''}] " if multi else ""
        form_roles = roles.get(shape, {})
        if "subtract" in ops and "add" not in ops:
            role_map = form_roles.get("subtract")
        elif "add" in ops:
            role_map = form_roles.get("add")
        elif "divide" in ops and "multiply" not in ops:
            role_map = form_roles.get("divide")
        elif "even_odd" in ops and "multiply" not in ops and "divide" not in ops:
            role_map = form_roles.get("even_odd")
        else:
            role_map = form_roles.get(ops[0]) if ops else None
        if role_map is None:
            role_map = next(iter(form_roles.values()))
        role_txt = ", ".join(f"{s}={r}" for s, r in role_map.items())
        shape_tag = f" ({shape})" if shape != "binary" else ""
        assertion = " · truth-value assertion" if case.get("relation") == "assertion" else ""

        sf_rx = form_rx_map.get((sf_id, nid), "")
        form_inf = bool(evidence_ctx and sf_rx and not _text_matches_any(std_desc, lc_desc, sf_rx))
        out.append({
            "key": tag + "form",
            "val": f"{sf_id}{shape_tag} · {role_txt}{assertion}",
            "example": "",
            "is_canonical": True,
            "inferred": form_inf,
            "explicit": bool(evidence_ctx and not form_inf),
            "inferred_reason": "Symbolic form not explicitly named in Standard/LC text." if form_inf else "",
        })

        op_rxs = [rx for op in ops for rx in op_ev_map.get((sf_id, nid, op), [])]
        op_inf = bool(evidence_ctx and op_rxs and not any(_text_matches_any(std_desc, lc_desc, rx) for rx in op_rxs))
        out.append({
            "key": tag + "operation",
            "val": json.dumps(ops),
            "example": "",
            "is_canonical": False,
            "inferred": op_inf,
            "explicit": bool(evidence_ctx and not op_inf),
            "inferred_reason": "Operation not explicitly stated in Standard/LC text." if op_inf else "",
        })

        b_evs = list(bound_ev_map.get((sf_id, nid), []))
        case_brx = _case_bound_evidence_regex(case)
        if case_brx and _text_matches_any(std_desc, lc_desc, case_brx):
            bound_inf = False
        else:
            bound_inf = bool(evidence_ctx and b_evs and not any(_text_matches_any(std_desc, lc_desc, rx) for rx, _ in b_evs))
        bound_note = next((nt for _, nt in b_evs if nt), "") if bound_inf else ""
        bound_reason = (bound_note or "Numeric bound is inferred (not explicitly stated in Standard/LC text).") if bound_inf else ""

        if of:
            of_rx_map = {
                "2d_plus_1d": r"\btwo-digit\b.*\bone-digit\b|\bone-digit\b.*\btwo-digit\b",
                "2d_plus_mult10": r"\bmultiples?\s+of\s+10\b|\btens\b",
                "step_10": r"\b10\s+more\b|\b10\s+less\b",
                "step_100": r"\b100\s+more\b|\b100\s+less\b",
                "2d_plus_2d": r"\btwo-digit\b|\bwithin\s+100\b",
                "4d_x_1d": r"\bfour-digit\b.*\bone-digit\b",
                "3d_x_1d": r"\bthree-digit\b.*\bone-digit\b",
                "2d_x_1d": r"\btwo-digit\b.*\bone-digit\b",
                "2d_x_2d": r"\btwo-digit\b.*\btwo-digit\b|\btwo\s+two-digit\b",
                "like_denom": r"\b(?:like|same)\s+denominators?\b|\bsame\s+whole\b|\bsum\s+of\s+fractions?\s+1/b\b|\bdecompos\w*\b",
                "tenths_hundredths": r"\bdenominators?\s+10\s+and\s+100\b|\bdenominator\s+10\b",
                "unlike_denom": r"\b(?:unlike|different)\s+denominators?\b",
                "whole_x_frac": r"\bfraction\s+by\s+a\s+whole\s+number\b|\bmultiple\s+of\s+(?:a/b|1/b)\b|\bsum\s+of\s+fractions?\s+1/b\b",
                "unit_fraction_div": r"\bunit\s+fractions?\b",
                "fraction_div_fraction": r"\bdivision\s+of\s+fractions\s+by\s+fractions\b|\bquotients?\s+of\s+fractions\b",
            }
            of_rxs = [of_rx_map[x] for x in of if x in of_rx_map]
            of_inf = bool(evidence_ctx and of_rxs and not any(_text_matches_any(std_desc, lc_desc, rx) for rx in of_rxs))
            out.append({
                "key": tag + "operand_form",
                "val": json.dumps(of),
                "example": _slice_constraint_example(rname, "operand_form", of),
                "is_canonical": True,
                "inferred": of_inf,
                "explicit": bool(evidence_ctx and not of_inf),
                "inferred_reason": "Operand form inferred from stage/domain scope." if of_inf else "",
            })
        if case.get("multiple_of") is not None:
            m_val = case["multiple_of"]
            m_rx = rf"\b(?:multiples?\s+of\s+{m_val}|{m_val}\s+(?:more|less))\b"
            m_inf = bool(evidence_ctx and not _text_matches_any(std_desc, lc_desc, m_rx))
            out.append({
                "key": tag + "multiple_of",
                "val": str(m_val),
                "example": _slice_constraint_example(rname, "multiple_of", m_val, case),
                "is_canonical": True,
                "inferred": m_inf,
                "explicit": bool(evidence_ctx and not m_inf),
                "inferred_reason": f"Multiple-of-{m_val} constraint inferred from stage/domain scope." if m_inf else "",
            })

        reg_key = next((k for k in ("regrouping", "regrouping_or_remainder") if k in case), None)
        if reg_key is not None:
            reg_inf = bool(evidence_ctx and not _text_matches_any(std_desc, lc_desc, _REGROUPING_EVIDENCE_RX))
            out.append({
                "key": tag + reg_key,
                "val": json.dumps(case[reg_key]),
                "example": "",
                "is_canonical": False,
                "inferred": reg_inf,
                "explicit": bool(evidence_ctx and not reg_inf),
                "inferred_reason": "Regrouping/remainder level inferred from grade/range scope (not explicitly stated in Standard/LC text)." if reg_inf else "",
            })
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
            out.append({
                "key": tag + ", ".join(grouped[v]),
                "val": v,
                "example": "",
                "is_canonical": False,
                "inferred": bound_inf,
                "explicit": not bound_inf,
                "inferred_reason": bound_reason if bound_inf else "",
            })
        if case.get("decomp_modes"):
            out.append({
                "key": tag + "decomp_modes",
                "val": json.dumps(case["decomp_modes"]),
                "example": "",
                "is_canonical": True,
                "inferred": False,
                "explicit": True,
                "inferred_reason": "",
            })
        if case.get("domain_constraints"):
            out.append({
                "key": tag + "guards",
                "val": " · ".join(case["domain_constraints"]),
                "example": "",
                "is_canonical": True,
                "inferred": False,
                "explicit": True,
                "inferred_reason": "",
            })
        if case.get("note"):
            out.append({
                "key": tag + "note",
                "val": case["note"],
                "example": "",
                "is_canonical": False,
                "inferred": False,
                "inferred_reason": "",
            })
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
    root_doc: dict,
    nodes: dict,
    nid_lcs: Dict[str, List[dict]],
    stage_order: Optional[Dict[str, int]] = None,
    lc_errata_map: Optional[Dict[Tuple[str, str], str]] = None,
    norm_glyphs_fn=None,
) -> Tuple[List[dict], List[dict], List[dict]]:
    """Build the 4-column visualizer matrix directly from root_doc['symbolic_forms'] in us_specs_plan.json."""
    rname = root_doc["root_name"]
    abk = set(root_doc.get("accepted_bound_keys", []))
    vkeys = set(root_doc.get("variants", {}).keys())
    dkeys = {ax["name"] for ax in root_doc.get("difficulty_axes", [])}
    spb = root_doc.get("stage_param_bounds", {})
    stage_ord = stage_order or {}

    nid_stage_rank: Dict[str, int] = {}
    nid_special_family: Dict[str, str] = {}
    for sl in root_doc.get("slices", []):
        nid_s = sl["node_id"]
        nid_stage_rank[nid_s] = min(nid_stage_rank.get(nid_s, 99), stage_ord.get(sl["stage_key"], 99))
        nb_s = sl.get("numeric_and_scope_bounds", {})
        of_s = nb_s.get("operand_form") or []
        if any(str(x).startswith("step_") for x in of_s):
            nid_special_family[nid_s] = "step"
        elif nb_s.get("multiple_of") is not None and not isinstance(nb_s.get("multiple_of"), list):
            nid_special_family[nid_s] = f"mult:{nb_s['multiple_of']}"
        for ls_s in sl.get("lc_slices", []):
            for cs_s in ls_s.get("cases", []):
                cs_of = cs_s.get("operand_form") or []
                if any(str(x).startswith("step_") for x in cs_of):
                    nid_special_family[nid_s] = "step"
                elif cs_s.get("multiple_of") is not None and nid_s not in nid_special_family:
                    nid_special_family[nid_s] = f"mult:{cs_s['multiple_of']}"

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

    def chips_for(nids: List[str], rx: str, ctx: str, form_id: str = "") -> List[dict]:
        out = []
        for nid in nids:
            if nid not in nid_lcs:
                continue
            sl_lcs = nid_lcs[nid]
            st = "EXPLICIT" if _is_explicit(nodes[nid], sl_lcs, rx) else "INFERRED"
            out.append({"nid": nid, "lc_count": len(sl_lcs), "status": st, "regex": rx, "ctx": ctx, "form_id": form_id})
        return out

    form_rows = []
    for sf in root_doc["symbolic_forms"]:
        sf_variants = sf.get("variants", [])
        nid_var_idxs: Dict[str, List[int]] = defaultdict(list)
        for vi, v in enumerate(sf_variants):
            for nid_v in v.get("node_ids", []):
                if vi not in nid_var_idxs[nid_v]:
                    nid_var_idxs[nid_v].append(vi)
        nid_bound_idx: Dict[str, int] = {}
        nid_bound_max: Dict[str, float] = {}
        for bi, b in enumerate(sf.get("bounds", [])):
            nums = [
                float(x.replace(",", ""))
                for x in re.findall(r"(?<![A-Za-z_])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)", b.get("expr", ""))
            ]
            b_max = max(nums) if nums else float(bi)
            for nid_b in b.get("node_ids", []):
                nid_bound_idx.setdefault(nid_b, bi)
                nid_bound_max.setdefault(nid_b, b_max)

        def _primary_cv_idx(nid_c: str) -> int:
            sig = nid_var_idxs.get(nid_c, [])
            return max(sig) if sig else -1

        def _dd_bound_sort_key(chip: dict) -> tuple:
            nid_c = chip["nid"]
            return (
                nid_bound_max.get(nid_c, float("inf")),
                nid_bound_idx.get(nid_c, 999),
                nid_stage_rank.get(nid_c, 99),
                nid_c,
            )

        def _cv_then_bound_sort_key(chip: dict) -> tuple:
            return (_primary_cv_idx(chip["nid"]), *_dd_bound_sort_key(chip))

        def _build_cv_groups(chips_list: List[dict]) -> List[dict]:
            grouped_by_vi: Dict[int, List[dict]] = defaultdict(list)
            for c in chips_list:
                vis = nid_var_idxs.get(c["nid"], [])
                if not vis:
                    grouped_by_vi[-1].append(c)
                else:
                    for vi in vis:
                        grouped_by_vi[vi].append(c)
            groups_out: List[dict] = []
            for vi in sorted(grouped_by_vi.keys()):
                members = sorted(grouped_by_vi[vi], key=_dd_bound_sort_key)
                if 0 <= vi < len(sf_variants):
                    v_expr = sf_variants[vi]["expr"]
                else:
                    v_expr = "General"
                groups_out.append({"cv_expr": v_expr, "chips": members})
            return groups_out

        general_expr = sf.get("general_dd_form", "")
        if general_expr:
            all_chips: List[dict] = []
            seen_nids: set = set()
            for b in sf["bounds"]:
                for c in chips_for(b["node_ids"], b["evidence_regex"], f"Bounds: {b['expr']}", sf["id"]):
                    if c["nid"] not in seen_nids:
                        seen_nids.add(c["nid"])
                        all_chips.append(c)
            cv_groups = _build_cv_groups(all_chips)
            ordered_chips: List[dict] = []
            seen_ord: set = set()
            for g in cv_groups:
                for c in g["chips"]:
                    if c["nid"] not in seen_ord:
                        seen_ord.add(c["nid"])
                        ordered_chips.append(c)
            bounds_out = [{
                "expr": general_expr,
                "feasible": "",
                "note": "General DD form — organized by Contextual Variant (CV) and ordered by DD bounds. Click any standard to inspect its written LCs and exact DD slice.",
                "chips": ordered_chips,
                "cv_groups": cv_groups,
                "constraints": [],
                "domain_constraints": [],
            }]
        else:
            coalesced: Dict[tuple, dict] = {}
            bound_order: List[tuple] = []
            for b in sf["bounds"]:
                b_chips = chips_for(b["node_ids"], b["evidence_regex"], f"Bounds: {b['expr']}", sf["id"])
                expr = b["expr"]
                dc = list(b.get("domain_constraints") or [])
                key = (expr, tuple(dc))
                if key not in coalesced:
                    coalesced[key] = {
                        "expr": expr,
                        "feasible": b.get("feasible", ""),
                        "note": b.get("note", ""),
                        "chips": list(b_chips),
                        "seen_nids": {c["nid"] for c in b_chips},
                        "domain_constraints": dc,
                    }
                    bound_order.append(key)
                else:
                    entry = coalesced[key]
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
                    "expr": coalesced[key]["expr"],
                    "feasible": coalesced[key]["feasible"],
                    "note": coalesced[key]["note"],
                    "chips": sorted(coalesced[key]["chips"], key=_cv_then_bound_sort_key),
                    "cv_groups": [],
                    "constraints": [],
                    "domain_constraints": coalesced[key]["domain_constraints"],
                }
                for key in bound_order
            ]
        variants_out = []
        for vi, v in enumerate(sf_variants):
            anchor_id = f"{rname}--{sf['id']}--{vi}"
            pg_raw = v.get("pg_example")
            pg_out = None
            if isinstance(pg_raw, dict):
                p_nid = pg_raw.get("node_id", "")
                p_uid = pg_raw.get("lc_uuid", "")
                lc_desc_raw = ""
                if p_nid in nodes:
                    for lc_obj in nodes[p_nid].get("learning_components", []):
                        if lc_obj["id"] == p_uid:
                            lc_desc_raw = (lc_errata_map or {}).get((p_nid, p_uid), lc_obj["description"])
                            break
                lc_desc_clean = norm_glyphs_fn(lc_desc_raw) if (norm_glyphs_fn and lc_desc_raw) else lc_desc_raw
                pg_out = {**pg_raw, "lc_description": lc_desc_clean, "anchor_id": anchor_id}
            variants_out.append({
                "expr": v["expr"],
                "label": v["label"],
                "symbol_legend": v.get("symbol_legend", []),
                "pg_example": pg_out,
                "anchor_id": anchor_id if pg_out else "",
                "binds_variant": v.get("binds_variant", {}),
                "required_answer_form": v.get("required_answer_form", []),
                "chips": chips_for(v["node_ids"], v["evidence_regex"], f"Variant: {v['expr']}", sf["id"]),
            })
        form_rows.append({
            "id": sf["id"],
            "form": sf["form"],
            "distinct_form_rationale": sf.get("distinct_form_rationale", ""),
            "form_chips": chips_for(sf["node_ids"], sf["evidence_regex"], f"Form: {sf['form']}", sf["id"]),
            "bounds": bounds_out,
            "variants": variants_out,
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
        rx = ax.get("evidence_regex", "")
        if rx:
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
        form_rows, other_dd_rows, primary_bound_axes = _matrix_from_symbolic_forms(
            root_doc, nodes, nid_lcs, stage_order, lc_errata_map=lc_errata_map, norm_glyphs_fn=_normalize_glyphs
        )
        detail_level = "curated"

        nid_to_forms: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_form_ids: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_bounds: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_variants: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        nid_to_var_meta: Dict[str, List[Tuple[Dict[str, List[str]], List[str], str]]] = defaultdict(list)
        for sf, frow in zip(root_doc["symbolic_forms"], form_rows):
            for c in frow["form_chips"]:
                nid_to_forms[c["nid"]].append((frow["form"], c["regex"]))
                nid_to_form_ids[c["nid"]].append((sf["id"], c["regex"]))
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
        disc_ax_rx_root = {
            ax["name"]: ax["evidence_regex"]
            for ax in root_doc.get("difficulty_axes", [])
            if ax.get("dim_type") == "discrete" and ax.get("evidence_regex")
        }

        lc_cases_map: Dict[Tuple[str, str, str], List[dict]] = {}
        lc_vars_map: Dict[Tuple[str, str, str], List[dict]] = {}
        for sl_t in root_doc["slices"]:
            for ls_t in sl_t.get("lc_slices", []):
                for u_t in ls_t["lc_uuids"]:
                    lc_vars_map[(sl_t["node_id"], sl_t["stage_key"], u_t)] = ls_t.get("variants", [])
                    lc_cases_map[(sl_t["node_id"], sl_t["stage_key"], u_t)] = ls_t["cases"]

        form_nid_bound_guards: Dict[Tuple[str, str], List[Tuple[List[str], List[dict]]]] = defaultdict(list)
        form_rx_map: Dict[Tuple[str, str], str] = {}
        bound_ev_map: Dict[Tuple[str, str], List[Tuple[str, str]]] = defaultdict(list)
        nid_bound_ev: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        op_ev_map: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
        for sf_g in root_doc.get("symbolic_forms", []):
            sf_gid = sf_g["id"]
            sf_grx = sf_g.get("evidence_regex", "")
            for n_g in sf_g.get("node_ids", []):
                form_rx_map[(sf_gid, n_g)] = sf_grx
            for b_g in sf_g.get("bounds", []):
                b_grx = b_g.get("evidence_regex", "")
                b_gnote = b_g.get("note", "")
                dc_g = list(b_g.get("domain_constraints") or [])
                lc_dc_g = list(b_g.get("lc_domain_constraints") or [])
                for n_g in b_g.get("node_ids", []):
                    bound_ev_map[(sf_gid, n_g)].append((b_grx, b_gnote))
                    nid_bound_ev[n_g].append((b_grx, b_gnote))
                    if dc_g or lc_dc_g:
                        form_nid_bound_guards[(sf_gid, n_g)].append((dc_g, lc_dc_g))
            for v_g in sf_g.get("variants", []):
                v_grx = v_g.get("evidence_regex", "")
                v_gops = v_g.get("binds_variant", {}).get("operation", [])
                for n_g in v_g.get("node_ids", []):
                    for op_g in v_gops:
                        if v_grx and v_grx not in op_ev_map[(sf_gid, n_g, op_g)]:
                            op_ev_map[(sf_gid, n_g, op_g)].append(v_grx)

        def _format_lc_dd_slice(
            nid_k: str,
            sk_k: str,
            uid_k: str = "",
            std_desc: str = "",
            lc_desc: str = "",
            matched_form_ids: Optional[List[str]] = None,
            matched_cv_exprs: Optional[List[str]] = None,
            all_cv_exprs: Optional[List[str]] = None,
        ) -> List[dict]:
            if (nid_k, sk_k, uid_k) in lc_cases_map:
                return _format_case_chips(
                    rname,
                    lc_cases_map[(nid_k, sk_k, uid_k)],
                    root_doc.get("operand_roles", {}),
                    evidence_ctx={
                        "nid": nid_k,
                        "std_desc": std_desc,
                        "lc_desc": lc_desc,
                        "form_rx_map": form_rx_map,
                        "bound_ev_map": bound_ev_map,
                        "op_ev_map": op_ev_map,
                    },
                )
            sl = nid_stage_slice.get((nid_k, sk_k))
            if sl and "lc_slices" in sl:
                raise ValueError(f"{rname} {nid_k} ({sk_k}) {uid_k}: slice has lc_slices override but LC has no case")
            if not sl:
                return []
            nb = dict(sl.get("numeric_and_scope_bounds", {}))
            lc_overridden_keys: Set[str] = set()
            seen_sf_b: set = set()
            for sf_gid in (matched_form_ids or []):
                if sf_gid in seen_sf_b:
                    continue
                seen_sf_b.add(sf_gid)
                for _dc_list, lc_dc_list in form_nid_bound_guards.get((sf_gid, nid_k), []):
                    for rule in lc_dc_list:
                        lrx = rule.get("lc_regex", "")
                        if not (lrx and re.search(lrx, lc_desc, flags=re.IGNORECASE)):
                            continue
                        for bk, bv in (rule.get("bounds") or {}).items():
                            if (
                                bk in nb
                                and isinstance(nb[bk], list)
                                and len(nb[bk]) == 2
                                and all(isinstance(v, (int, float)) for v in nb[bk])
                                and isinstance(bv, list)
                                and len(bv) == 2
                                and all(isinstance(v, (int, float)) for v in bv)
                            ):
                                lo = max(nb[bk][0], bv[0])
                                hi = min(nb[bk][1], bv[1])
                                if lo > hi:
                                    raise ValueError(
                                        f"{rname} {nid_k} ({sk_k}) {uid_k}: empty LC bound intersection "
                                        f"for {bk!r}: slice={nb[bk]} vs lc_bounds={bv}"
                                    )
                                nb[bk] = [lo, hi]
                            else:
                                nb[bk] = bv
                            lc_overridden_keys.add(bk)
            pconds = sl.get("param_conditions", {}) or {}
            b_evs_k = nid_bound_ev.get(nid_k, [])
            bound_inf_k = bool(b_evs_k and not any(_text_matches_any(std_desc, lc_desc, rx) for rx, _ in b_evs_k))
            bound_note_k = next((nt for _, nt in b_evs_k if nt), "") if bound_inf_k else ""
            bound_reason_k = (bound_note_k or "Numeric bound is inferred (not explicitly stated in Standard/LC text).") if bound_inf_k else ""
            out = []
            for k in sorted(k for k in nb if k in abk_root):
                val = nb[k]
                val_str = json.dumps(val) if not isinstance(val, str) else val
                out.append({
                    "key": k,
                    "val": val_str,
                    "example": _slice_constraint_example(rname, k, val, nb),
                    "is_canonical": True,
                    "inferred": False,
                    "explicit": True,
                    "inferred_reason": "",
                })
            for k in sorted(k for k in nb if k in disc_dkeys_root and k not in vkeys_root and k not in abk_root):
                val = nb[k]
                val_str = json.dumps(val) if not isinstance(val, str) else val
                if k in disc_ax_rx_root:
                    d_inf = not _text_matches_any(std_desc, lc_desc, disc_ax_rx_root[k])
                elif k == "regrouping":
                    d_inf = not _text_matches_any(std_desc, lc_desc, _REGROUPING_EVIDENCE_RX)
                elif k == "regrouping_or_remainder":
                    d_inf = not _text_matches_any(std_desc, lc_desc, r"\b(?:no remainders|with remainders)\b")
                else:
                    d_inf = True
                out.append({
                    "key": k,
                    "val": val_str,
                    "example": "",
                    "is_canonical": False,
                    "inferred": d_inf,
                    "explicit": not d_inf,
                    "inferred_reason": (
                        "Regrouping/remainder level inferred from grade/range scope (not explicitly stated in Standard/LC text)."
                        if k in ("regrouping", "regrouping_or_remainder")
                        else "Discrete difficulty progression inferred from stage/domain scope (not explicitly stated in Standard/LC text)."
                    ) if d_inf else "",
                })
            sym_keys = sorted(
                (k for k in nb if k not in vkeys_root and k not in abk_root and k not in disc_dkeys_root),
                key=lambda s: (s.lower(), s),
            )
            cv_strict_subset = bool(
                matched_cv_exprs
                and all_cv_exprs
                and len(all_cv_exprs) > 1
                and len(matched_cv_exprs) < len(all_cv_exprs)
            )
            matched_cv_toks: Set[str] = set()
            if cv_strict_subset:
                matched_cv_toks = set(re.findall(r"\b[A-Za-z](?:_[A-Za-z0-9]+)?\b", " ".join(matched_cv_exprs or [])))
                matched_cv_bases = {t.split("_")[0] for t in matched_cv_toks}
                filtered_sym_keys = [
                    k for k in sym_keys if k in matched_cv_toks or k.split("_")[0] in matched_cv_bases
                ]
                if filtered_sym_keys:
                    sym_keys = filtered_sym_keys
            grouped: Dict[str, List[str]] = {}
            val_order: List[str] = []
            for k in sym_keys:
                val = nb[k]
                val_str = pconds[k] if (k in pconds and k not in lc_overridden_keys) else (json.dumps(val) if not isinstance(val, str) else val)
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
                    "inferred": bound_inf_k,
                    "explicit": not bound_inf_k,
                    "inferred_reason": bound_reason_k if bound_inf_k else "",
                })
            guard_groups: List[Tuple[str, List[str]]] = []
            seen_sf_g: set = set()
            for sf_gid in (matched_form_ids or []):
                if sf_gid in seen_sf_g:
                    continue
                seen_sf_g.add(sf_gid)
                b_entries = form_nid_bound_guards.get((sf_gid, nid_k), [])
                gs: List[str] = []
                for dc_list, lc_dc_list in b_entries:
                    for g_item in dc_list:
                        if g_item not in gs:
                            gs.append(g_item)
                    if lc_dc_list:
                        matched_lc_guards: List[str] = []
                        for rule in lc_dc_list:
                            lrx = rule.get("lc_regex", "")
                            if lrx and re.search(lrx, lc_desc, flags=re.IGNORECASE):
                                for g_item in rule.get("guards", []):
                                    if g_item not in matched_lc_guards:
                                        matched_lc_guards.append(g_item)
                        for g_item in matched_lc_guards:
                            if g_item not in gs:
                                gs.append(g_item)
                if gs:
                    if cv_strict_subset and matched_cv_toks:
                        matched_bases_g = {t.split("_")[0] for t in matched_cv_toks} | set(sym_keys)
                        gs_filt = []
                        for g_item in gs:
                            g_clean = re.sub(r"\([^)]*\)", "", g_item)
                            g_syms = set(re.findall(r"\b[A-Za-z](?:_[A-Za-z0-9]+)?\b", g_clean)) - {
                                "in", "or", "and", "not", "for", "when", "all", "no", "non", "negative",
                                "negatives", "nonzero", "denominator", "denominators", "divisor", "finite",
                                "sum", "min", "max", "det", "sin", "cos", "tan", "sqrt", "abs", "round",
                                "Z", "N", "Q", "R", "W",
                            }
                            if not g_syms or all((s in matched_cv_toks or s in sym_keys or s.split("_")[0] in matched_bases_g) for s in g_syms):
                                gs_filt.append(g_item)
                        if gs_filt:
                            gs = gs_filt
                    guard_groups.append((sf_gid, gs))
            for sf_gid, gs in guard_groups:
                gkey = "guards" if len(guard_groups) == 1 else f"[{sf_gid}] guards"
                defs, cons = _split_guard_items(gs)
                if defs:
                    out.append({
                        "key": gkey.replace("guards", "function"),
                        "val": " · ".join(defs),
                        "example": "",
                        "is_canonical": True,
                        "inferred": False,
                        "explicit": True,
                        "inferred_reason": "",
                    })
                if cons:
                    out.append({
                        "key": gkey,
                        "val": " · ".join(cons),
                        "example": "",
                        "is_canonical": False,
                        "inferred": True,
                        "explicit": False,
                        "inferred_reason": "Domain guard/range chosen by the spec; not stated in Standard/LC text (only the LC's function definition is explicit).",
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
                f_id_list = _pick_for_lc(nid_to_form_ids.get(nid, []), lc_desc)
                b_list = _pick_for_lc(b_items, lc_desc)
                v_list = _pick_for_lc(v_items, lc_desc)
                sl_for_lc = nid_stage_slice.get((nid, lc_stage)) or {}
                has_lc_override = "lc_slices" in sl_for_lc
                lc_case_list = lc_cases_map.get((nid, lc_stage, uid))
                lc_var_list = lc_vars_map.get((nid, lc_stage, uid))
                v_display_list: List[str] = []
                if has_lc_override:
                    if lc_case_list is None or not lc_var_list:
                        raise ValueError(f"{rname} {nid} {uid}: slice has lc_slices override but LC has no case/variants")
                    b_list = [" \u2225 ".join(_case_expr(c) for c in lc_case_list)]
                    for e in lc_var_list:
                        v_disp = _format_lc_variant_expr(e["expr"], e.get("bind", {}))
                        if v_disp not in v_display_list:
                            v_display_list.append(v_disp)
                    v_list = [
                        f"{_format_lc_variant_expr(e['expr'], e.get('bind', {}))} [{'+'.join(e['bind']['operation'])}]"
                        for e in lc_var_list
                    ]
                bound_vars_lc, req_forms_lc = _pick_meta_for_lc(nid_to_var_meta.get(nid, []), lc_desc)
                if not has_lc_override:
                    sl_nb_lc = sl_for_lc.get("numeric_and_scope_bounds", {})
                    vg_root = root_doc.get("variant_gates", {})
                    lc_tier_val = stage_tier.get(lc_stage, 99)
                    filtered_bv: Dict[str, List[str]] = {}
                    for ax, vals in bound_vars_lc.items():
                        allowed_ax = [
                            val for val in vals
                            if stage_tier.get(vg_root.get(f"{ax}::{val}", lc_stage), -1) <= lc_tier_val
                        ]
                        if ax in sl_nb_lc:
                            sl_vals = sl_nb_lc[ax] if isinstance(sl_nb_lc[ax], list) else [sl_nb_lc[ax]]
                            narrowed = [val for val in allowed_ax if val in sl_vals]
                            if narrowed:
                                allowed_ax = narrowed
                        if allowed_ax:
                            filtered_bv[ax] = allowed_ax
                    bound_vars_lc = filtered_bv
                if has_lc_override:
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
                sb_required_tags = [
                    t for t in sb_tags
                    if t in ("delivery:visual_or_interactive", "formatter:number_line", "delivery:word_problem")
                ]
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
                    if sb_required_tags:
                        sb_lc_count += 1
                    for t in sb_tags:
                        sb_tag_counts[t] += 1
                    if missing:
                        orphaned.append({"nid": nid, "uid": uid[:8], "missing": ", ".join(missing), "desc": lc_desc})
                std_desc_norm = _normalize_glyphs(n.get("description", ""))
                all_cv_exprs_nid = [txt for txt, _ in v_items]
                lc_dd_chips = _format_lc_dd_slice(
                    nid, lc_stage, uid, std_desc_norm, lc_desc, f_id_list,
                    matched_cv_exprs=v_list, all_cv_exprs=all_cv_exprs_nid,
                )
                lc_bound_evs = nid_bound_ev.get(nid, [])
                lc_case_brxs: List[str] = []
                if has_lc_override and lc_case_list:
                    lc_bound_evs = [
                        ev for c in lc_case_list for ev in bound_ev_map.get((c["form_id"], nid), [])
                    ] or lc_bound_evs
                    for c in lc_case_list:
                        brx = _case_bound_evidence_regex(c)
                        if brx and brx not in lc_case_brxs:
                            lc_case_brxs.append(brx)
                lc_bound_rx = "|".join(lc_case_brxs)
                lc_bound_inferred = bool(
                    lc_bound_evs
                    and not (lc_bound_rx and _text_matches_any(std_desc_norm, lc_desc, lc_bound_rx))
                    and not any(_text_matches_any(std_desc_norm, lc_desc, rx) for rx, _ in lc_bound_evs)
                )
                lc_bound_reason = (
                    next((nt for _, nt in lc_bound_evs if nt), "")
                    or "Numeric bound is inferred (not explicitly stated in Standard/LC text)."
                ) if lc_bound_inferred else ""
                stage_a_left = '; '.join(v_display_list) if has_lc_override else ('; '.join(v_list) if v_list else (f_list[0] if f_list else 'MISSING'))
                stage_a_bound = b_list[0] if b_list else 'MISSING'
                enriched.append({
                    "id": uid[:8],
                    "stage": lc_stage,
                    "description": lc_desc,
                    "stage_a_ptr": stage_a_left,
                    "stage_a_left": stage_a_left,
                    "stage_a_bound": stage_a_bound,
                    "stage_a_bound_inferred": lc_bound_inferred,
                    "stage_a_bound_reason": lc_bound_reason,
                    "stage_a_bound_regex": lc_bound_rx,
                    "form_ids": sorted({c["form_id"] for c in lc_case_list}) if lc_case_list else f_id_list,
                    "dd_slice": lc_dd_chips,
                    "stage_b": sb_tags,
                    "stage_b_required": sb_required_tags,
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
        variant_gates = root_doc.get("variant_gates", {})
        variant_app = root_doc.get("variant_applicability", {})
        # Build per-(nid) allowed values from slices so each CV value shows only standards that actually allow it
        nid_slices_map: Dict[str, List[dict]] = defaultdict(list)
        for sl in root_doc["slices"]:
            nid_slices_map[sl["node_id"]].append(sl)

        def _nid_allows_cv(nid: str, ax: str, val: str, unlock_tier: int) -> bool:
            sls = nid_slices_map.get(nid, [])
            if not sls:
                return True
            for sl in sls:
                sl_tier = stage_tier.get(sl["stage_key"], 99)
                if sl_tier < unlock_tier:
                    continue
                nb = sl.get("numeric_and_scope_bounds", {})
                if ax in nb and isinstance(nb[ax], list):
                    if val in nb[ax]:
                        return True
                else:
                    return True
            return False

        _CV_PHRASE_MAP = {
            "substitution_test": r"\bsubstitut\w*\b",
            "solve_equation": r"\b(?:solve|solving|isolat\w*|equation|equations)\b",
            "solution_count_0_1_inf": r"\b(?:one,?\s*no,?\s*or\s*infinit\w*|no\s+solutions?|infinitely\s+many|many\s+solutions|number\s+of\s+solutions)\b",
            "justify_steps": r"\b(?:justif\w*|convincing\s+argument|each\s+step)\b",
            "literal_formula": r"\b(?:formula|formulas|literal|letters|quantity\s+of\s+interest|specific\s+variable)\b",
            "contextual_model": r"\b(?:real-world|contextual\s+situation|context|constraints?)\b",
            "parenthesized": r"p\(x\s*\+\s*q\)|\b(?:parenthes\w*|distributive)\b",
            "absolute_value": r"\babsolute\s+value\b",
            "square_root_radical": r"\b(?:square\s+root|radical)\b",
            "inverse_variation": r"\binverse\s+variation\b",
            "dep_indep_vars": r"\b(?:dependent|independent)\b",
            "proportional_slope": r"\b(?:proportional|unit\s+rate|slope)\b",
            "derive_slope_intercept": r"\b(?:y\s*=\s*mx\s*\+\s*b|slope|intercept|similar\s+triangles)\b",
            "linear_vs_nonlinear": r"\b(?:non-?linear|not\s+linear|linear\s+function)\b",
            "rate_and_initial": r"\b(?:rate\s+of\s+change|initial\s+value)\b",
            "avg_rate_of_change": r"\baverage\s+rate\s+of\s+change\b",
            "graph_intercepts": r"\b(?:graph\w*|intercepts?)\b",
            "construct_linear": r"\b(?:construct\w*|create|write\s+a\s+linear)\b",
            "result_unknown": r"\b(?:result\s+unknown|put\s+together|take\s+apart|add\s+to|take\s+from|sum|difference|total)\b",
            "change_unknown": r"\b(?:change\s+unknown|unknown[- ]addend|missing|unknown\s+number)\b",
            "start_unknown": r"\b(?:start\s+unknown|unknown\s+in\s+all\s+positions)\b",
            "compare": r"\b(?:compar\w*|how\s+many\s+more|how\s+many\s+fewer)\b",
            "add": r"\b(?:add\w*|sum|put\s+together)\b",
            "subtract": r"\b(?:subtract\w*|difference|take\s+from|take\s+apart)\b",
            "equivalent": r"\b(?:equal\s+sign|equivalen\w*|true\s+or\s+false|commutative|associative)\b",
            "multiply": r"\b(?:multipl\w*|product|times|equal\s+groups|arrays?)\b",
            "divide": r"\b(?:divid\w*|division|quotient|partition\w*)\b",
            "even_odd": r"\b(?:even|odd)\b",
            "equal_groups_array": r"\b(?:equal\s+groups|arrays?|area\s+model)\b",
            "multiplicative_comparison": r"\b(?:multiplicative\s+comparison|times\s+as\s+many)\b",
            "graph": r"\bgraph\w*\b",
            "table": r"\btables?\b",
            "equation": r"\bequations?\b",
            "verbal": r"\b(?:verbal\w*|descriptions?|words?|real-world|context)\b",
            "standard": r"\b(?:linear\s+equation|equation|equations|x\s*\+\s*p\s*=\s*q|px\s*=\s*q|px\s*\+\s*q\s*=\s*r)\b",
        }
        _CV_STOPWORDS = {
            "of", "and", "or", "the", "to", "in", "by", "on", "at", "for", "with",
            "from", "as", "vs", "var", "vars", "form", "type", "set", "one", "two",
            "only", "all", "non", "step", "steps", "both", "sides",
        }

        def _cv_evidence_regex(ax: str, val: str, bound_v_objs: List[dict]) -> str:
            # 1. Exact phrase mapping for common cross-grade CV values
            if val in _CV_PHRASE_MAP:
                return _CV_PHRASE_MAP[val]
            # 2. If val is exclusively bound by 1+ symbolic form templates, reuse their curated evidence_regex
            excl_rxs = []
            for v in bound_v_objs:
                vals_on_ax = (v.get("binds_variant") or {}).get(ax, [])
                rx = (v.get("evidence_regex") or "").strip()
                if len(vals_on_ax) == 1 and rx and rx not in excl_rxs:
                    excl_rxs.append(rx)
            if excl_rxs:
                return "|".join(f"(?:{r})" for r in excl_rxs) if len(excl_rxs) > 1 else excl_rxs[0]
            # 3. Synthesize token regex from the CV value's meaningful snake_case words
            toks = [t for t in re.split(r"[^a-zA-Z0-9]+", val.lower()) if len(t) >= 3 and t not in _CV_STOPWORDS]
            if toks:
                parts = [re.escape(t[:-1] if len(t) > 4 and t.endswith("s") else t) + r"\w*" for t in toks]
                return r"\b(?:" + "|".join(parts) + r")\b"
            # 4. Fallback to union of bound templates' evidence_regex
            any_rxs = [(v.get("evidence_regex") or "").strip() for v in bound_v_objs if (v.get("evidence_regex") or "").strip()]
            return "|".join(f"(?:{r})" for r in dict.fromkeys(any_rxs)) if any_rxs else ""

        # DNA-wide CV axes aggregated across ALL form_rows (never split across multi-form rows)
        cv_axes_out = []
        for ax, vals in root_doc.get("variants", {}).items():
            val_cards = []
            for val in vals:
                unlock_stage = variant_gates.get(f"{ax}::{val}", min_stage)
                unlock_tier = stage_tier.get(unlock_stage, 0)
                bound_tpls = []
                bound_v_objs = []
                seen_tpls = set()
                seen_nids = set()
                cand_nids = []
                for sf_raw, frow in zip(root_doc["symbolic_forms"], form_rows):
                    for v_raw, v in zip(sf_raw.get("variants", []), frow["variants"]):
                        if val not in (v.get("binds_variant") or {}).get(ax, []):
                            continue
                        bound_v_objs.append(v_raw)
                        tpl_key = (v["expr"], v.get("anchor_id", ""))
                        if tpl_key not in seen_tpls:
                            seen_tpls.add(tpl_key)
                            pg = v.get("pg_example")
                            anc = v.get("anchor_id", "")
                            bound_tpls.append({
                                "expr": v["expr"],
                                "pg_node": pg.get("node_id", "") if pg else "",
                                "pg_uid8": pg.get("lc_uuid", "")[:8] if pg else "",
                                "anchor_id": anc if (pg and anc) else "",
                                "exact_example": bool(pg and (pg.get("variant_values") or {}).get(ax) == val),
                            })
                        for ch in v.get("chips", []):
                            nid = ch["nid"]
                            if nid in seen_nids:
                                continue
                            if _nid_allows_cv(nid, ax, val, unlock_tier):
                                seen_nids.add(nid)
                                cand_nids.append(nid)
                cv_rx = _cv_evidence_regex(ax, val, bound_v_objs)
                cv_chips = []
                for nid in cand_nids:
                    if nid not in nid_lcs:
                        continue
                    sl_lcs = nid_lcs[nid]
                    st = "EXPLICIT" if (cv_rx and _is_explicit(nodes[nid], sl_lcs, cv_rx)) else "INFERRED"
                    cv_chips.append({
                        "nid": nid,
                        "lc_count": len(sl_lcs),
                        "status": st,
                        "regex": cv_rx,
                        "ctx": f"CV: {ax}={val}",
                        "form_id": "",
                    })
                val_cards.append({
                    "val": val,
                    "unlock_stage": unlock_stage,
                    "gated": f"{ax}::{val}" in variant_gates,
                    "templates": bound_tpls,
                    "chips": cv_chips,
                })
            cv_axes_out.append({
                "axis": ax,
                "applicability": _normalize_glyphs(variant_app.get(ax, "")),
                "values": val_cards,
            })
        all_roots_payload[rname] = {
            "rank": rank,
            "tier": tier,
            "root_name": rname,
            "domain": root_doc["domain"],
            "dna_type": root_doc["dna_type"],
            "matatag_status": root_doc["matatag_status"],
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
            "cv_axes": cv_axes_out,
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
    display: inline-block; margin-top: 4px; max-width: 100%;
    background: #0b1220; color: var(--muted); border: 1px solid var(--border);
    padding: 1px 7px; border-radius: 5px; font-size: 11px;
    overflow-wrap: anywhere; word-break: break-word;
  }}
  .math-form {{
    background: #0b1220; color: #7dd3fc; padding: 7px 11px; max-width: 100%;
    border-radius: 6px; font-size: 13.5px; font-weight: 700; display: inline-block;
    overflow-wrap: anywhere; word-break: break-word;
  }}
  .bound-code {{
    background: #0b1220; color: #fde68a; padding: 3px 8px; max-width: 100%;
    border-radius: 5px; font-size: 12.5px; font-weight: 600;
    overflow-wrap: anywhere; word-break: break-word;
  }}
  .var-code {{
    background: #0b1220; color: #c4b5fd; padding: 3px 8px; max-width: 100%;
    border-radius: 5px; font-size: 12.5px; font-weight: 600;
    overflow-wrap: anywhere; word-break: break-word;
  }}
  .mono-title {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 700; color: #f8fafc; }}
  .card-table-wrap {{
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; overflow: hidden; margin-bottom: 16px;
  }}
  table.data-table {{ width: 100%; table-layout: fixed; border-collapse: collapse; height: 1px; }}
  table.data-table th {{
    text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .04em;
    color: var(--muted); padding: 10px 14px; border-bottom: 1px solid var(--border); background: #141e30;
  }}
  table.data-table td {{
    padding: 14px; border-bottom: 1px solid #263245; vertical-align: top;
    overflow-wrap: anywhere; word-break: break-word;
  }}
  table.data-table tr:last-child td {{ border-bottom: none; }}
  .col-form {{ width: 42%; border-right: 1px solid #263245; }}
  .col-vars {{ width: 24%; border-right: 1px solid #263245; }}
  .col-bounds {{ width: 40%; border-right: 1px solid #263245; }}
  .col-cv-body {{ width: 58%; border-right: 1px solid #263245; }}
  .col-act {{ width: 18%; height: 100%; }}
  .act-cell-fill {{
    display: flex; flex-direction: column; height: 100%; min-height: 100%;
  }}
  .act-cell-fill .note-area {{
    flex: 1; width: 100%; min-height: 110px; resize: vertical; line-height: 1.45;
  }}

  .stack-item {{
    padding: 9px 10px; background: #141e30; border: 1px solid #263245;
    border-radius: 8px; margin-bottom: 10px;
  }}
  .stack-item:last-child {{ margin-bottom: 0; }}
  .stack-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .sub-note {{ color: var(--muted); font-size: 11.5px; margin-top: 4px; }}
  .feas-chip {{
    display: inline-block; margin-top: 5px; max-width: 100%;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; font-weight: 600;
    background: #0f2942; color: #7dd3fc; border: 1px solid #1e4976;
    padding: 1px 7px; border-radius: 5px;
    overflow-wrap: anywhere; word-break: break-word;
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
  .dd-chip-group {{
    display: inline-flex; align-items: center; border-radius: 5px; overflow: hidden;
    border: 1px solid transparent; transition: transform .08s, filter .15s, opacity .15s;
  }}
  .dd-chip-group:hover {{ transform: translateY(-1px); filter: brightness(1.14); }}
  .dd-chip-group.chip-exp {{ background: var(--exp-bg); border-color: var(--exp-bd); }}
  .dd-chip-group.chip-inf {{ background: var(--inf-bg); border-color: var(--inf-bd); }}
  .dd-chip-group.dd-reviewed {{
    box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.7);
    opacity: 0.72;
  }}
  .dd-rev-wrap {{
    display: inline-flex; align-items: center; padding: 0 4px 0 6px;
    cursor: pointer; align-self: stretch; border-right: 1px solid rgba(255,255,255,0.14);
  }}
  .dd-rev-chk {{
    margin: 0; width: 13px; height: 13px; accent-color: #38bdf8; cursor: pointer;
  }}
  .dd-chip-group .std-chip {{
    border: none; border-radius: 0; background: transparent; padding: 3px 7px 3px 6px;
  }}
  .dd-chip-group .std-chip:hover {{ transform: none; filter: none; }}
  .dd-rev-counter {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 10.5px; color: #7dd3fc; background: #0f2942; border: 1px solid #1e4976;
    padding: 1px 7px; border-radius: 99px; font-weight: 600;
  }}
  .dd-cv-group {{
    margin-top: 8px; padding-top: 7px; border-top: 1px dashed #263245;
  }}
  .dd-cv-group:first-of-type {{ margin-top: 8px; }}
  .dd-cv-hdr {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 10.5px; font-weight: 700; color: #c4b5fd; margin-bottom: 5px;
  }}
  .modal-head-actions {{
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap; flex-shrink: 0;
  }}
  .modal-nav-btn {{
    background: #0b1220; color: #e2e8f0; border: 1px solid var(--border);
    border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 12px; font-weight: 700;
  }}
  .modal-nav-btn:hover:not(:disabled) {{ border-color: var(--accent); color: #fff; }}
  .modal-nav-btn:disabled {{ opacity: 0.35; cursor: not-allowed; }}
  .modal-pos {{
    font-family: ui-monospace, Menlo, monospace; font-size: 11.5px; color: var(--muted);
  }}
  .modal-rev-lbl {{
    display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
    background: #0b1220; border: 1px solid var(--border); border-radius: 6px;
    padding: 4px 10px; font-size: 12px; font-weight: 700; color: #e2e8f0; user-select: none;
  }}
  .modal-rev-lbl.is-checked {{
    background: rgba(15, 41, 66, 0.85); border-color: #38bdf8; color: #7dd3fc;
  }}
  .modal-rev-lbl input[type=checkbox] {{
    margin: 0; width: 14px; height: 14px; accent-color: #38bdf8; cursor: pointer;
  }}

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
  .lc-ptr-inf {{
    display: inline-flex; align-items: center; gap: 4px;
    background: var(--inf-bg); color: var(--inf-fg); border: 1px solid var(--inf-bd);
    padding: 0 5px; border-radius: 4px; font-weight: 600;
  }}
  .lc-ptr-exp {{
    display: inline-flex; align-items: center; gap: 4px;
    background: var(--exp-bg); color: var(--exp-fg); border: 1px solid var(--exp-bd);
    padding: 0 5px; border-radius: 4px; font-weight: 600;
  }}
  .lc-slice-row {{ display: flex; gap: 5px; flex-wrap: wrap; align-items: center; margin-top: 6px; padding-top: 5px; border-top: 1px dashed #263245; }}
  .lc-slice-lbl {{ font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: #93c5fd; margin-right: 2px; }}
  .lc-slice-chip {{
    display: inline-flex; align-items: center; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 10.5px; font-weight: 600; background: #0b1220; color: #cbd5e1;
    border: 1px solid #334155; padding: 1px 6px; border-radius: 4px;
  }}
  .lc-slice-canon {{ background: #0f2942; color: #7dd3fc; border-color: #1e4976; }}
  .lc-slice-exp {{ background: var(--exp-bg); color: var(--exp-fg); border-color: var(--exp-bd); }}
  .lc-slice-exp-tag {{
    font-size: 8.5px; font-weight: 800; letter-spacing: .04em; text-transform: uppercase;
    margin-left: 5px; padding: 0 4px; border-radius: 3px;
    background: rgba(16, 185, 129, 0.22); color: #a7f3d0; border: 1px solid rgba(16, 185, 129, 0.55);
  }}
  .lc-slice-inf {{ background: var(--inf-bg); color: var(--inf-fg); border-color: var(--inf-bd); }}
  .lc-slice-inf-tag {{
    font-size: 8.5px; font-weight: 800; letter-spacing: .04em; text-transform: uppercase;
    margin-left: 5px; padding: 0 4px; border-radius: 3px;
    background: rgba(245, 158, 11, 0.22); color: #fde68a; border: 1px solid rgba(245, 158, 11, 0.55);
  }}
  .lc-note-row {{
    margin-top: 6px; padding-top: 6px; border-top: 1px dashed #263245;
  }}
  .lc-note-input {{
    background: #0b1220; border: 1px solid var(--border); color: var(--text);
    border-radius: 6px; padding: 5px 8px; font-size: 12px; width: 100%;
    font-family: inherit; resize: vertical; min-height: 28px; display: block;
  }}
  .lc-note-input:focus {{ outline: none; border-color: var(--accent); }}
  .lc-note-input.has-note {{ border-color: #f59e0b; background: rgba(69, 26, 3, 0.28); }}
  .dd-chip-group.has-lc-notes {{ box-shadow: 0 0 0 1.5px #f59e0b; }}

  .cv-sym-list {{
    margin: 5px 0 6px; padding: 6px 9px 6px 20px; list-style: disc;
    background: #0b1220; border: 1px solid #263245; border-radius: 6px;
    font-size: 11.5px; color: #cbd5e1; line-height: 1.45;
  }}
  .cv-sym-list li {{ margin: 1px 0; }}
  .cv-sym-list code {{
    color: #c4b5fd; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px; font-weight: 700;
  }}
  .pg-ex-link {{
    display: inline-flex; align-items: center; gap: 4px; margin-top: 5px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; font-weight: 700;
    background: rgba(14, 116, 144, 0.28); color: #67e8f9; border: 1px solid #06b6d4;
    padding: 2px 8px; border-radius: 5px; text-decoration: none; cursor: pointer;
  }}
  .pg-ex-link:hover {{ background: rgba(14, 116, 144, 0.5); color: #ecfeff; }}
  .pg-ui-card {{
    background: #0b1220; border: 1px solid #334155; border-radius: 10px;
    padding: 14px 16px; margin: 10px 0 14px;
  }}
  .pg-ui-stem {{ font-size: 14px; font-weight: 700; color: #f8fafc; margin: 0 0 10px; }}
  .pg-ui-pre {{
    background: #111a2c; border: 1px solid #263245; border-radius: 6px;
    padding: 10px 12px; margin: 0 0 10px; overflow-x: auto;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px;
    color: #e2e8f0; white-space: pre-wrap; line-height: 1.45;
  }}
  .pg-ui-ans {{
    background: rgba(6, 78, 59, 0.25); border: 1px solid #10b981; border-radius: 6px;
    padding: 10px 12px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 12px; color: #a7f3d0; white-space: pre-wrap; line-height: 1.5; margin: 0;
  }}
  table.vm-table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12px; }}
  table.vm-table th {{
    text-align: left; font-size: 10.5px; text-transform: uppercase; letter-spacing: .04em;
    color: var(--muted); padding: 7px 10px; border-bottom: 1px solid var(--border); background: #141e30;
  }}
  table.vm-table td {{
    padding: 7px 10px; border-bottom: 1px solid #263245; vertical-align: top; color: #cbd5e1;
  }}
  table.vm-table td code {{ color: #c4b5fd; font-weight: 700; font-family: ui-monospace, Menlo, monospace; font-size: 11.5px; }}
  .pg-meta-grid {{
    display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px;
  }}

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
      <div class="modal-head-actions">
        <label id="mRevLbl" class="modal-rev-lbl" title="Track whether you have reviewed this standard (persists across page refreshes)">
          <input type="checkbox" id="mRevChk" onchange="toggleDdReviewed(MODAL_STATE.nid, this.checked)">
          Reviewed
        </label>
        <span id="mPos" class="modal-pos"></span>
        <button type="button" id="mPrevBtn" class="modal-nav-btn" onclick="stepStdModal(-1)" title="Previous standard (Left Arrow)">◀ Prev</button>
        <button type="button" id="mNextBtn" class="modal-nav-btn" onclick="stepStdModal(1)" title="Next standard (Right Arrow)">Next ▶</button>
        <button type="button" class="modal-close" onclick="closeStdModal()">✕ Close</button>
      </div>
    </div>
    <div id="mBody" class="modal-body"></div>
  </div>
</div>

<!-- PG Output Example Modal -->
<div id="pgExModal" class="modal-backdrop" style="z-index:110;" onclick="if(event.target===this) closePgExModal()">
  <div class="modal" style="max-width:860px;">
    <div class="modal-head">
      <div>
        <div id="pgCtx" class="subtitle"></div>
        <h2 id="pgTitle" style="margin:2px 0 0;border:none;padding:0;font-size:17px;"></h2>
      </div>
      <div class="modal-head-actions">
        <a id="pgNewTabLink" class="pg-ex-link" style="margin-top:0;" href="examples.html" target="_blank" rel="noopener">Open in new tab ↗</a>
        <span id="pgPos" class="modal-pos"></span>
        <button type="button" id="pgPrevBtn" class="modal-nav-btn" onclick="stepPgExModal(-1)" title="Previous CV example (Left Arrow)">◀ Prev</button>
        <button type="button" id="pgNextBtn" class="modal-nav-btn" onclick="stepPgExModal(1)" title="Next CV example (Right Arrow)">Next ▶</button>
        <button type="button" class="modal-close" onclick="closePgExModal()">✕ Close</button>
      </div>
    </div>
    <div id="pgBody" class="modal-body"></div>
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
  return `<button type="button" class="std-chip ${{cls}}" data-nid="${{esc(c.nid)}}" data-regex="${{esc(c.regex)}}" data-ctx="${{esc(c.ctx)}}" data-form-id="${{esc(c.form_id || '')}}" onclick="openStdModal(this)">${{esc(c.nid)}} <span class="chip-cnt">(${{c.lc_count}})</span></button>`;
}}

const DD_REVIEWED_STORAGE_KEY = 'us_stageA_dd_reviewed_v1';
let DD_REVIEWED_MAP = {{}};

function loadDdReviewedMap() {{
  try {{
    const raw = localStorage.getItem(DD_REVIEWED_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : {{}};
    DD_REVIEWED_MAP = (parsed && typeof parsed === 'object') ? parsed : {{}};
  }} catch (e) {{
    DD_REVIEWED_MAP = {{}};
  }}
}}
loadDdReviewedMap();

function saveDdReviewedMap() {{
  try {{
    localStorage.setItem(DD_REVIEWED_STORAGE_KEY, JSON.stringify(DD_REVIEWED_MAP));
  }} catch (e) {{}}
}}

function ddReviewedKey(rname, nid) {{
  return `${{rname}}::${{nid}}`;
}}

function isDdReviewed(rname, nid) {{
  return !!DD_REVIEWED_MAP[ddReviewedKey(rname, nid)];
}}

function syncDdReviewedUI(nid) {{
  if (!CURRENT_ROOT || !nid) return;
  const checked = isDdReviewed(CURRENT_ROOT, nid);
  document.querySelectorAll(`.dd-chip-group[data-dd-nid="${{CSS.escape(nid)}}"]`).forEach(grp => {{
    grp.classList.toggle('dd-reviewed', checked);
    const chk = grp.querySelector('.dd-rev-chk');
    if (chk) chk.checked = checked;
  }});
  if (MODAL_STATE.open && MODAL_STATE.nid === nid) {{
    const mChk = document.getElementById('mRevChk');
    const mLbl = document.getElementById('mRevLbl');
    if (mChk) mChk.checked = checked;
    if (mLbl) mLbl.classList.toggle('is-checked', checked);
  }}
  updateDdReviewedCounters();
}}

function updateDdReviewedCounters() {{
  document.querySelectorAll('.dd-bounds-block').forEach(blk => {{
    const seen = new Map();
    blk.querySelectorAll('.dd-chip-group').forEach(grp => {{
      const nid = grp.dataset.ddNid;
      const chk = grp.querySelector('.dd-rev-chk');
      if (nid && chk && !seen.has(nid)) {{
        seen.set(nid, !!chk.checked);
      }}
    }});
    const done = Array.from(seen.values()).filter(Boolean).length;
    const ctr = blk.querySelector('.dd-rev-counter');
    if (ctr) ctr.textContent = `Reviewed: ${{done}} / ${{seen.size}}`;
  }});
}}

function toggleDdReviewed(nid, checked) {{
  if (!CURRENT_ROOT || !nid) return;
  const k = ddReviewedKey(CURRENT_ROOT, nid);
  if (checked) {{
    DD_REVIEWED_MAP[k] = true;
  }} else {{
    delete DD_REVIEWED_MAP[k];
  }}
  saveDdReviewedMap();
  syncDdReviewedUI(nid);
}}

function ddChipHtml(c) {{
  const cls = c.status === 'EXPLICIT' ? 'chip-exp' : 'chip-inf';
  const checked = isDdReviewed(CURRENT_ROOT, c.nid);
  const revCls = checked ? ' dd-reviewed' : '';
  return `<span class="dd-chip-group ${{cls}}${{revCls}}" data-dd-nid="${{esc(c.nid)}}">`
    + `<label class="dd-rev-wrap" title="Mark ${{esc(c.nid)}} as reviewed (persists across refreshes)" onclick="event.stopPropagation()">`
    + `<input type="checkbox" class="dd-rev-chk" autocomplete="off" ${{checked ? 'checked' : ''}} onchange="toggleDdReviewed('${{esc(c.nid)}}', this.checked)">`
    + `</label>`
    + `<button type="button" class="std-chip ${{cls}}" data-nid="${{esc(c.nid)}}" data-regex="${{esc(c.regex)}}" data-ctx="${{esc(c.ctx)}}" data-form-id="${{esc(c.form_id || '')}}" onclick="openStdModal(this)">${{esc(c.nid)}} <span class="chip-cnt">(${{c.lc_count}})</span></button>`
    + `</span>`;
}}

const NOTES_BY_ROOT = {{}};

function _ensureRootNotes(rname) {{
  if (!NOTES_BY_ROOT[rname]) NOTES_BY_ROOT[rname] = {{ globalNote: '', items: {{}}, lcNotes: {{}} }};
  if (!NOTES_BY_ROOT[rname].lcNotes) NOTES_BY_ROOT[rname].lcNotes = {{}};
  return NOTES_BY_ROOT[rname];
}}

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
  const prev = _ensureRootNotes(CURRENT_ROOT);
  const state = {{ globalNote: document.getElementById('globalNote').value, items: {{}}, lcNotes: prev.lcNotes }};
  document.querySelectorAll('[data-item]').forEach(el => {{
    const k = el.getAttribute('data-item');
    state.items[k] = {{
      ok: el.querySelector('.ok-box')?.checked ?? true,
      note: el.querySelector('.note-input-sm, .note-area')?.value || ''
    }};
  }});
  NOTES_BY_ROOT[CURRENT_ROOT] = state;
}}

function saveLcNote(nid, lcId, ctx, el) {{
  if (!CURRENT_ROOT) return;
  const state = _ensureRootNotes(CURRENT_ROOT);
  const key = `${{nid}}::${{lcId}}`;
  const val = el.value;
  if (val.trim()) {{
    state.lcNotes[key] = {{ nid, lcId, ctx, note: val }};
    el.classList.add('has-note');
  }} else {{
    delete state.lcNotes[key];
    el.classList.remove('has-note');
  }}
  refreshDdNoteBadges();
}}

function refreshDdNoteBadges() {{
  const lcNotes = (CURRENT_ROOT && NOTES_BY_ROOT[CURRENT_ROOT]?.lcNotes) || {{}};
  const notedNids = new Set();
  Object.values(lcNotes).forEach(entry => {{
    if (entry && (entry.note || '').trim()) notedNids.add(entry.nid);
  }});
  document.querySelectorAll('.dd-chip-group[data-dd-nid]').forEach(grp => {{
    const nid = grp.getAttribute('data-dd-nid');
    grp.classList.toggle('has-lc-notes', notedNids.has(nid));
  }});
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
  refreshDdNoteBadges();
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
    covHtml = `<div class="cov-audit-row">
      <span class="cov-pill-ok">✓ Stage A Math Coverage: <strong>${{d.stage_a_covered}} / ${{d.lc_count}} LCs</strong> (0 orphaned)</span>
      <span class="sb-pill" title="LCs whose text explicitly requires a visual, interactive, or word-problem formatter in Stage B">Stage B Required (visual/interactive/word): <strong>${{d.stage_b_lc_count}} / ${{d.lc_count}} LCs</strong></span>
    </div>`;
  }}

  document.getElementById('hero').innerHTML = `
    <div class="hero-head">
      <div>
        <div class="subtitle">PHASE 1 · STAGE A LIVE SPEC VISUALIZER &nbsp;·&nbsp; Status: <strong id="heroStatusText">${{esc(d.status)}}</strong> &nbsp;·&nbsp; <span class="detail-pill">${{detailLbl}}</span></div>
        <h1>#${{d.rank}}. <code>${{esc(d.root_name)}}</code></h1>
        <div class="approve-box-wrap${{d.status === 'APPROVED' ? ' is-approved' : ''}}" id="approveBoxWrap">
          <label class="approve-label">
            <input type="checkbox" id="dnaApproveChk" ${{d.status === 'APPROVED' ? 'checked' : ''}} onchange="toggleDnaApproval(this.checked)">
            ${{d.status === 'APPROVED' ? '🔒 Stage A Approved &amp; Locked' : 'Approve &amp; Lock Stage A Spec (Pure Math Core: Symbolic Forms + DDs + Vocab; CVs, Answer Contracts &amp; Formatters locked in Stage B)'}}
          </label>
          <span class="lock-meta" title="Canonical 6-bucket Stage A math-core closure SHA-256">sha256:${{esc(d.closure_sha256.slice(0, 12))}}</span>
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
      const bGuards = (b.domain_constraints && b.domain_constraints.length)
        ? `<div class="meta-chip" style="margin-top:4px;">guards: ${{esc(b.domain_constraints.join(' · '))}}</div>` : '';
      const bFeas = b.feasible ? `<div class="feas-chip">${{esc(b.feasible)}}</div>` : '';
      const bNote = b.note ? `<div class="sub-note">${{esc(b.note)}}</div>` : '';
      const revDone = b.chips.filter(c => isDdReviewed(CURRENT_ROOT, c.nid)).length;
      const revCtr = b.chips.length ? `<span class="dd-rev-counter">Reviewed: ${{revDone}} / ${{b.chips.length}}</span>` : '';
      const chipsBody = (b.cv_groups && b.cv_groups.length > 1)
        ? b.cv_groups.map(g =>
            `<div class="dd-cv-group"><div class="dd-cv-hdr">${{esc(g.cv_expr)}}</div><div class="chip-wrap">${{g.chips.map(ddChipHtml).join(' ')}}</div></div>`
          ).join('')
        : `<div class="chip-wrap" style="margin-top:6px;">${{b.chips.map(ddChipHtml).join(' ')}}</div>`;
      return `<div class="stack-item dd-bounds-block" data-sub-status="${{bSt}}">
        <div class="stack-head"><code class="bound-code">${{esc(b.expr)}}</code><div style="display:flex;align-items:center;gap:6px;">${{revCtr}}${{badgeHtml(bSt)}}</div></div>
        ${{bGuards}}${{bFeas}}${{bNote}}
        ${{chipsBody}}
      </div>`;
    }}).join('');

    const vBlocks = frow.variants.map(v => {{
      const vSt = v.chips.some(c => c.status === 'EXPLICIT') ? 'EXPLICIT' : 'INFERRED';
      const vChips = v.chips.map(chipHtml).join(' ');
      const symLegHtml = (v.symbol_legend && v.symbol_legend.length)
        ? `<ul class="cv-sym-list">${{v.symbol_legend.map(([t, m]) => `<li><code>${{esc(t)}}</code> = ${{esc(m)}}</li>`).join('')}}</ul>`
        : '';
      const pgLinkHtml = (v.pg_example && v.anchor_id)
        ? `<div><a class="pg-ex-link" href="examples.html#${{esc(v.anchor_id)}}" target="_blank" rel="noopener" onclick="return openPgExByAnchor(event, '${{esc(v.anchor_id)}}')">📄 PG Example: ${{esc(v.pg_example.node_id)}} :: ${{esc(v.pg_example.lc_uuid.slice(0, 8))}} ↗</a></div>`
        : '';
      return `<div class="stack-item" data-sub-status="${{vSt}}">
        <div class="stack-head"><code class="var-code">${{esc(v.expr)}}</code>${{badgeHtml(vSt)}}</div>
        <div class="sub-note">${{esc(v.label)}}</div>
        ${{symLegHtml}}
        ${{pgLinkHtml}}
        <div class="chip-wrap" style="margin-top:6px;">${{vChips}}</div>
      </div>`;
    }}).join('');

    const ratHtml = frow.distinct_form_rationale
      ? `<div class="sub-note" style="margin-top:4px;">Phase 2 form boundary: ${{esc(frow.distinct_form_rationale)}}</div>` : '';
    const formGroupHdr = (d.form_rows.length > 1 || frow.distinct_form_rationale)
      ? `<div style="margin-bottom:8px;padding-bottom:6px;border-bottom:1px dashed #263245;"><span class="meta-chip" style="margin-top:0;">Form Group</span> <code class="math-form" style="font-size:12px;">${{esc(frow.form)}}</code>${{ratHtml}}</div>`
      : '';
    return `<tr data-item="Form: ${{esc(frow.form)}}">
      <td class="col-form">${{formGroupHdr}}${{vBlocks}}</td>
      <td class="col-bounds">${{bBlocks}}</td>
      <td class="col-act">
        <div class="act-cell-fill">
          <label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label>
          <textarea class="note-area" autocomplete="off" placeholder="Notes / fixes..." oninput="saveNotes()"></textarea>
        </div>
      </td>
    </tr>`;
  }}).join('');

  // Section 2: DNA-wide Contextual Variants (CVs) & Stage Gates
  const cvRows = (d.cv_axes && d.cv_axes.length)
    ? d.cv_axes.map(axObj => {{
        const appNote = axObj.applicability
          ? `<div class="sub-note" style="margin-top:5px;">${{esc(axObj.applicability)}}</div>` : '';
        return axObj.values.map((vo, vi) => {{
          const stgCls = vo.gated ? 'feas-chip' : 'meta-chip';
          const stgBadge = vo.unlock_stage ? `<span class="${{stgCls}}" style="margin-top:4px;display:inline-block;">@ ${{esc(vo.unlock_stage)}}</span>` : '';
          const tpls = vo.templates || [];
          const tplCountLbl = `<div class="sub-note" style="margin-bottom:4px;"><strong>Applies to ${{tpls.length}} symbolic form${{tpls.length === 1 ? '' : 's'}}:</strong></div>`;
          const tplLines = tpls.length
            ? tpls.map(t => {{
                const pgInline = t.anchor_id
                  ? ` <a class="pg-ex-link" style="margin-left:6px;display:inline-block;" href="examples.html#${{esc(t.anchor_id)}}" target="_blank" rel="noopener" onclick="return openPgExByAnchor(event, '${{esc(t.anchor_id)}}')">📄 ${{esc(t.pg_node)}} :: ${{esc(t.pg_uid8)}} ↗</a>`
                  : '';
                return `<div style="margin-top:3px;"><code class="var-code" style="font-size:11.5px;">${{esc(t.expr)}}</code>${{pgInline}}</div>`;
              }}).join('')
            : '<div class="muted-tag">Not bound to a symbolic form template</div>';
          const chipsHtml = (vo.chips && vo.chips.length)
            ? `<div class="chip-wrap" style="margin-top:8px;">${{vo.chips.map(chipHtml).join(' ')}}</div>`
            : '<div class="muted-tag" style="margin-top:6px;">No standards mapped</div>';
          return `<tr data-item="CV: ${{esc(axObj.axis)}}=${{esc(vo.val)}}">
            <td class="col-vars">
              <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);">${{esc(axObj.axis)}}</div>
              <div style="margin-top:2px;"><code class="var-code">${{esc(vo.val)}}</code></div>
              ${{stgBadge}}
              ${{vi === 0 ? appNote : ''}}
            </td>
            <td class="col-cv-body">${{tplCountLbl}}${{tplLines}}${{chipsHtml}}</td>
            <td class="col-act">
              <div class="act-cell-fill">
                <label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label>
                <textarea class="note-area" autocomplete="off" placeholder="Notes / fixes..." oninput="saveNotes()"></textarea>
              </div>
            </td>
          </tr>`;
        }}).join('');
      }}).join('')
    : '<tr><td colspan="3" class="muted-tag" style="padding:12px;">None — no contextual variant axes declared for this DNA.</td></tr>';

  // Section 3: Additional DDs
  const ddRows = d.other_dd_rows.length
    ? d.other_dd_rows.map(dd => {{
    const ddChips = dd.chips.length
      ? dd.chips.map(chipHtml).join(' ')
      : '<span class="muted-tag">Inferred pipeline dimension (no explicit standard citation)</span>';
    const mmHtml = dd.measured_metric
      ? `<br><span class="feas-chip">§1A/1B metric: ${{esc(dd.measured_metric)}} (${{esc(dd.metric_check_kind)}})</span>`
      : '';
    return `<tr data-item="DD Axis: ${{esc(dd.name)}}">
      <td class="col-vars"><span class="mono-title">${{esc(dd.name)}}</span><br><span class="meta-chip">${{esc(dd.levels)}}</span>${{mmHtml}}</td>
      <td class="col-cv-body">${{badgeHtml(dd.status)}}<div class="sub-note" style="margin-top:5px;">${{esc(dd.note)}}</div><div class="chip-wrap" style="margin-top:8px;">${{ddChips}}</div></td>
      <td class="col-act">
        <div class="act-cell-fill">
          <label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label>
          <textarea class="note-area" autocomplete="off" placeholder="Notes / fixes..." oninput="saveNotes()"></textarea>
        </div>
      </td>
    </tr>`;
  }}).join('')
    : '<tr><td colspan="3" class="muted-tag" style="padding:12px;">None — no LC-prescribed additional difficulty dimensions for this DNA.</td></tr>';

  // Section 3: Language & Vocabulary Gates (Stage A only)
  const p1 = d.phase1_hooks || {{}};
  const vgtChips = (p1.vocab_gated_terms || []).map(([t, pref, fb, stg, nid]) => {{
    const stgBadge = stg ? ` @ ${{stg}}` : '';
    const titleAttr = nid ? ` title="Introduced in ${{esc(nid)}}"` : '';
    return `<span class="meta-chip"${{titleAttr}}>${{esc(t)}}${{esc(stgBadge)}} → ${{esc(pref)}} / ${{esc(fb || '∅')}}</span>`;
  }}).join(' ');
  const homEntries = Object.entries(p1.homonym_guards || {{}});
  const homChips = homEntries.map(([t, g]) => {{
    const kind = (g.allowed_everyday_regexes && g.allowed_everyday_regexes.length) ? 'homonym' : 'inflection-guard';
    return `<span class="feas-chip">${{kind}}[${{esc(t)}}] @ ${{esc(g.math_intro_stage)}}</span>`;
  }}).join(' ');
  const vgtHtml = `<div><span class="sub-note" style="display:block;margin-bottom:6px;"><strong>Gated Math Terms</strong> (term @ intro_stage → math term / plain-language guide before intro_stage):</span>${{vgtChips}}</div>`
    + (homChips ? `<div style="margin-top:6px;"><span class="sub-note" style="margin-right:6px;">DNA-specific homonym guards:</span>${{homChips}}</div>` : '');

  const bandsHtml = (p1.english_bands || []).map(b =>
    `<span class="feas-chip" style="margin:2px 4px 2px 0;display:inline-block;"><strong>${{esc(b.active_stages.join(', '))}}</strong>: ${{esc(b.lexicon_tier)}} · ≤${{b.max_words_per_sentence}} words/sentence · ≤${{b.max_sentences_per_stem}} sentences/stem · ≤${{b.max_syllables_non_math}} syllables/non-math word</span>`
  ).join('');
  const bannedPrev = (p1.banned_non_ccssm_preview || []).join(', ');
  const autoGateHtml = `<details class="dna-ep-details" style="margin-top:8px;">`
    + `<summary>Global Phase 3 Gates (${{(p1.english_bands || []).length}} readability bands · ${{p1.auto_blocked_count || 0}} auto-blocked later-stage terms @ ${{esc(p1.min_stage || '')}} · ${{p1.banned_non_ccssm_count || 0}} banned · ${{p1.global_homonym_count || 0}} homonym guards — click to expand)</summary>`
    + `<div class="dna-ep-list">`
    + `<div class="sub-note"><strong>Phase 2 Authoring &amp; Phase 3 Gate Policy:</strong> Source-authored grade- and age-appropriate English (no rigid everyday-English token whitelist); Phase 3 deterministically enforces externalized vocab tables + readability caps.</div>`
    + `<div class="sub-note" style="margin-top:6px;"><strong>Auto-blocked math terms</strong> @ earliest stage (<strong>${{esc(p1.min_stage || '')}}</strong>): <strong>${{p1.auto_blocked_count || 0}}</strong> later-stage CCSSM terms + <strong>${{p1.banned_non_ccssm_count || 0}}</strong> non-CCSSM terms (${{esc(bannedPrev)}}, …)</div>`
    + `<div style="margin-top:6px;"><span class="sub-note" style="display:block;margin-bottom:4px;"><strong>Grade-Band Readability Caps</strong> across this DNA's grades (${{esc((p1.stages || []).join(', '))}}):</span>${{bandsHtml}}</div>`
    + `<div class="sub-note" style="margin-top:6px;">All <strong>${{p1.global_homonym_count || 0}}</strong> global homonym guards (e.g. table, point, mean, product, line, face) are active on every stem across all grades.</div>`
    + `</div></details>`;
  const homHtml = '';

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
    <h2>1. Symbolic Form Templates &amp; DD Bounds</h2>
    <div class="card-table-wrap">
      <table class="data-table">
        <thead><tr>
          <th>Symbolic Form Templates &amp; Standards</th>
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
          <th>Evidence &amp; Standards</th>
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
          <th>Compiled Phase-1 Language Contract</th>
          <th>Review</th>
        </tr></thead>
        <tbody>
          <tr data-item="Phase-1 Hook: Vocab & Homonym Gates">
            <td class="col-vars"><span class="mono-title">Gated Math Terms &amp; Grade-Band Readability Caps</span></td>
            <td class="col-cv-body">${{vgtHtml}}${{autoGateHtml}}${{homHtml}}</td>
            <td class="col-act"><div class="act-cell-fill"><label class="chk"><input type="checkbox" class="ok-box" autocomplete="off" checked onchange="saveNotes()"> OK</label><textarea class="note-area" autocomplete="off" placeholder="Notes / fixes..." oninput="saveNotes()"></textarea></div></td>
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

const MODAL_STATE = {{ open: false, list: [], idx: -1, nid: '' }};

function openStdModal(btn) {{
  const scope = btn.closest('.dd-bounds-block') || btn.closest('.chip-wrap');
  const list = scope ? Array.from(scope.querySelectorAll('.std-chip')) : [btn];
  const idx = Math.max(0, list.indexOf(btn));
  MODAL_STATE.list = list;
  MODAL_STATE.idx = idx;
  renderStdModalAt(idx);
}}

function stepStdModal(delta) {{
  if (!MODAL_STATE.open || !MODAL_STATE.list.length) return;
  const nextIdx = MODAL_STATE.idx + delta;
  if (nextIdx < 0 || nextIdx >= MODAL_STATE.list.length) return;
  MODAL_STATE.idx = nextIdx;
  renderStdModalAt(nextIdx);
}}

function renderStdModalAt(idx) {{
  const btn = MODAL_STATE.list[idx];
  if (!btn) return;
  const nid = btn.getAttribute('data-nid');
  const rxStr = btn.getAttribute('data-regex') || '';
  const ctx = btn.getAttribute('data-ctx') || '';
  const formId = btn.getAttribute('data-form-id') || '';
  const data = APP.roots[CURRENT_ROOT]?.std_modal?.[nid];
  if (!data) return;

  MODAL_STATE.open = true;
  MODAL_STATE.nid = nid;

  document.getElementById('mCtx').textContent = 'Checking explicit references for: ' + ctx;
  document.getElementById('mTitle').textContent = `${{nid}}  (${{data.lcs.length}} digital LCs · stage: ${{data.stage}})`;

  const mChk = document.getElementById('mRevChk');
  const mLbl = document.getElementById('mRevLbl');
  const isRev = isDdReviewed(CURRENT_ROOT, nid);
  if (mChk) mChk.checked = isRev;
  if (mLbl) mLbl.classList.toggle('is-checked', isRev);

  const total = MODAL_STATE.list.length;
  const mPos = document.getElementById('mPos');
  const mPrev = document.getElementById('mPrevBtn');
  const mNext = document.getElementById('mNextBtn');
  if (mPos) mPos.textContent = total > 1 ? `${{idx + 1}} / ${{total}}` : '';
  if (mPrev) {{ mPrev.style.display = total > 1 ? '' : 'none'; mPrev.disabled = idx <= 0; }}
  if (mNext) {{ mNext.style.display = total > 1 ? '' : 'none'; mNext.disabled = idx >= total - 1; }}

  const stdRes = highlightText(data.description, rxStr);
  let body = '<div class="std-box"><strong>Standard:</strong> ' + stdRes.html + '</div>';

  const isBoundCtx = ctx.startsWith('Bounds:');
  const scored = data.lcs.map(lc => {{
    const inForm = !formId || !lc.form_ids || !lc.form_ids.length || lc.form_ids.includes(formId);
    if (!inForm) {{
      return {{ lc, res: {{ html: esc(lc.description), matched: false }}, inheritedBound: false }};
    }}
    const effRx = (isBoundCtx && lc.stage_a_bound_regex)
      ? (rxStr ? `(?:${{rxStr}})|(?:${{lc.stage_a_bound_regex}})` : lc.stage_a_bound_regex)
      : rxStr;
    const res = highlightText(lc.description, effRx);
    const inheritedBound = !res.matched && isBoundCtx && stdRes.matched && !lc.stage_a_bound_inferred;
    return {{ lc, res, inheritedBound }};
  }});
  scored.sort((a, b) => ((b.res.matched || b.inheritedBound) ? 1 : 0) - ((a.res.matched || a.inheritedBound) ? 1 : 0));

  const hitCount = scored.filter(x => x.res.matched || x.inheritedBound).length;
  const explicitAnywhere = hitCount > 0 || stdRes.matched;
  body += '<div class="subtitle" style="margin-bottom:8px;">' +
          (explicitAnywhere ? '<strong>EXPLICIT</strong> — highlighted below' : '<strong>INFERRED</strong> — not explicitly written in this standard/LC text') +
          '</div>';

  const SB_REQ_LABELS = {{
    'delivery:visual_or_interactive': 'visual/interactive',
    'formatter:number_line': 'number line',
    'delivery:word_problem': 'word problem'
  }};
  scored.forEach(({{ lc, res, inheritedBound }}) => {{
    const cls = (res.matched || inheritedBound) ? 'lc-card lc-hit' : (hitCount > 0 ? 'lc-card lc-dim' : 'lc-card');
    const sbReq = lc.stage_b_required || [];
    const sbHtml = sbReq.length
      ? `<span class="sb-pill" title="LC explicitly requires this formatter in Stage B (${{esc(sbReq.join(', '))}})">Stage B: ${{esc(sbReq.map(t => SB_REQ_LABELS[t] || t).join(' · '))}}</span>`
      : '';
    const boundPartHtml = lc.stage_a_bound_inferred
      ? `<span class="lc-ptr-inf" title="${{esc(lc.stage_a_bound_reason || 'Inferred — not explicitly stated in Standard/LC text')}}">${{esc(lc.stage_a_bound || '')}}<span class="lc-slice-inf-tag">INFERRED</span></span>`
      : `<span class="lc-ptr-exp" title="Explicitly stated in Standard/LC text">${{esc(lc.stage_a_bound || '')}}<span class="lc-slice-exp-tag">EXPLICIT</span></span>`;
    const ptrHtml = '<span class="lc-ptr">Stage A → ' + esc(lc.stage_a_left !== undefined ? lc.stage_a_left : (lc.stage_a_ptr || '')) + '</span>';
    const sliceHtml = (lc.dd_slice && lc.dd_slice.length)
      ? '<div class="lc-slice-row"><span class="lc-slice-lbl">DD Slice:</span>' + lc.dd_slice.map(s => {{
          const chipCls = s.inferred
            ? 'lc-slice-chip lc-slice-inf'
            : (s.explicit ? 'lc-slice-chip lc-slice-exp' : (s.is_canonical ? 'lc-slice-chip lc-slice-canon' : 'lc-slice-chip'));
          const tip = s.inferred
            ? ` title="${{esc(s.inferred_reason || 'Inferred — not explicitly stated in Standard/LC text')}}"`
            : (s.explicit ? ' title="Explicitly stated / enforced in Stage A spec"' : '');
          const tag = s.inferred
            ? '<span class="lc-slice-inf-tag">INFERRED</span>'
            : (s.explicit ? '<span class="lc-slice-exp-tag">EXPLICIT</span>' : '');
          return `<span class="${{chipCls}}"${{tip}}>${{esc(s.key)}} = ${{esc(s.val)}}${{esc(s.example || '')}}${{tag}}</span>`;
        }}).join('') + '</div>'
      : (lc.stage_a_bound
          ? `<div class="lc-slice-row"><span class="lc-slice-lbl">DD Slice:</span>${{boundPartHtml}}</div>`
          : '');
    const lcKey = `${{nid}}::${{lc.id}}`;
    const existingLcNote = (NOTES_BY_ROOT[CURRENT_ROOT]?.lcNotes?.[lcKey]?.note) || '';
    const lcNoteHtml = isBoundCtx
      ? `<div class="lc-note-row"><textarea class="lc-note-input${{existingLcNote.trim() ? ' has-note' : ''}}" rows="1" autocomplete="off" placeholder="Fix note for ${{esc(nid)}} :: ${{esc(lc.id)}}..." data-lc-nid="${{esc(nid)}}" data-lc-id="${{esc(lc.id)}}" data-lc-ctx="${{esc(ctx)}}" oninput="saveLcNote(this.dataset.lcNid, this.dataset.lcId, this.dataset.lcCtx, this)">${{esc(existingLcNote)}}</textarea></div>`
      : '';
    body += `<div class="${{cls}}"><div><span class="uid">${{esc(lc.id)}}</span> ${{res.html}}</div><div class="lc-meta-row">${{ptrHtml}} ${{sbHtml}}</div>${{sliceHtml}}${{lcNoteHtml}}</div>`;
  }});

  const mBody = document.getElementById('mBody');
  mBody.innerHTML = body;
  mBody.scrollTop = 0;
  document.getElementById('stdModal').classList.add('open');
}}

const PG_EX_STATE = {{ open: false, list: [], idx: -1 }};

function _currentDnaPgExamples() {{
  const d = APP.roots[CURRENT_ROOT];
  if (!d) return [];
  const items = [];
  (d.form_rows || []).forEach(frow => {{
    (frow.variants || []).forEach(v => {{
      if (v.pg_example && v.anchor_id) {{
        items.push({{ root_name: CURRENT_ROOT, rank: d.rank, form: frow.form, sf_id: frow.id, v }});
      }}
    }});
  }});
  return items;
}}

function openPgExByAnchor(ev, anchorId) {{
  if (ev && (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button === 1)) return true;
  if (ev) ev.preventDefault();
  const list = _currentDnaPgExamples();
  const idx = list.findIndex(it => it.v.anchor_id === anchorId);
  if (idx < 0) return true;
  PG_EX_STATE.list = list;
  PG_EX_STATE.idx = idx;
  renderPgExAt(idx);
  return false;
}}

function stepPgExModal(delta) {{
  if (!PG_EX_STATE.open || !PG_EX_STATE.list.length) return;
  const next = PG_EX_STATE.idx + delta;
  if (next < 0 || next >= PG_EX_STATE.list.length) return;
  PG_EX_STATE.idx = next;
  renderPgExAt(next);
}}

function renderPgExAt(idx) {{
  const item = PG_EX_STATE.list[idx];
  if (!item) return;
  const v = item.v;
  const pg = v.pg_example;
  PG_EX_STATE.open = true;
  document.getElementById('pgCtx').textContent = `#${{item.rank}} ${{item.root_name}}  ·  ${{item.sf_id}}  ·  CV PG Output Example (Phase 1 spec-derived mockup)`;
  document.getElementById('pgTitle').textContent = `${{v.expr}}`;
  const nt = document.getElementById('pgNewTabLink');
  if (nt) nt.href = `examples.html#${{v.anchor_id}}`;
  const total = PG_EX_STATE.list.length;
  document.getElementById('pgPos').textContent = total > 1 ? `${{idx + 1}} / ${{total}}` : '';
  document.getElementById('pgPrevBtn').disabled = idx <= 0;
  document.getElementById('pgNextBtn').disabled = idx >= total - 1;
  const vvStr = Object.entries(pg.variant_values || {{}}).map(([k, val]) => `${{k}}=${{val}}`).join(', ');
  const visHtml = pg.visual_or_setup ? `<pre class="pg-ui-pre">${{esc(pg.visual_or_setup)}}</pre>` : '';
  const vmRows = (pg.var_mapping || []).map(([t, val, how]) =>
    `<tr><td><code>${{esc(t)}}</code></td><td><code>${{esc(val)}}</code></td><td>${{esc(how)}}</td></tr>`
  ).join('');
  document.getElementById('pgBody').innerHTML = `
    <div class="pg-meta-grid">
      <span class="detail-pill">${{esc(pg.node_id)}} :: ${{esc(pg.lc_uuid.slice(0, 8))}}</span>
      <span class="meta-chip" style="margin-top:0;">stage: <strong>${{esc(pg.stage_key)}}</strong></span>
      <span class="meta-chip" style="margin-top:0;">formatter: <strong>${{esc(pg.formatter)}}</strong></span>
      <span class="feas-chip" style="margin-top:0;">${{esc(vvStr)}}</span>
    </div>
    <div class="std-box" style="margin-bottom:10px;">
      <strong>LC (<code>${{esc(pg.lc_uuid.slice(0, 8))}}</code>):</strong> ${{esc(pg.lc_description || '')}}
      <div class="sub-note" style="margin-top:5px;"><strong>DD Bounds &amp; Guards:</strong> ${{esc(pg.dd_and_guards)}}</div>
    </div>
    <div class="pg-ui-card">
      <div class="dna-cell-lbl" style="margin-bottom:6px;">Student-Facing PG Output Mockup</div>
      <div class="pg-ui-stem">${{esc(pg.stem)}}</div>
      ${{visHtml}}
      <pre class="pg-ui-ans">${{esc(pg.answer_ui)}}</pre>
    </div>
    <div class="dna-cell-lbl" style="margin-top:10px;">CV Variable → PG UI / LC / Guard Mapping</div>
    <table class="vm-table">
      <thead><tr><th style="width:18%;">CV Term</th><th style="width:24%;">Value in Example</th><th>How Applied in LC, UI &amp; Guards</th></tr></thead>
      <tbody>${{vmRows}}</tbody>
    </table>
  `;
  document.getElementById('pgBody').scrollTop = 0;
  document.getElementById('pgExModal').classList.add('open');
}}

function closePgExModal() {{
  PG_EX_STATE.open = false;
  document.getElementById('pgExModal').classList.remove('open');
}}

function closeStdModal() {{
  MODAL_STATE.open = false;
  document.getElementById('stdModal').classList.remove('open');
}}
document.addEventListener('keydown', e => {{
  const tag = (e.target && e.target.tagName) || '';
  if (PG_EX_STATE.open) {{
    if (e.key === 'Escape') {{ closePgExModal(); return; }}
    if (tag === 'INPUT' || tag === 'TEXTAREA') return;
    if (e.key === 'ArrowRight') {{ e.preventDefault(); stepPgExModal(1); }}
    else if (e.key === 'ArrowLeft') {{ e.preventDefault(); stepPgExModal(-1); }}
    return;
  }}
  if (!MODAL_STATE.open) return;
  if (e.key === 'Escape') {{ closeStdModal(); return; }}
  if (tag === 'INPUT' || tag === 'TEXTAREA') return;
  if (e.key === 'ArrowRight') {{ e.preventDefault(); stepStdModal(1); }}
  else if (e.key === 'ArrowLeft') {{ e.preventDefault(); stepStdModal(-1); }}
}});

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
  const lcNotes = NOTES_BY_ROOT[CURRENT_ROOT]?.lcNotes || {{}};
  Object.values(lcNotes).forEach(entry => {{
    const note = (entry.note || '').trim();
    if (note) {{
      const ctxPart = entry.ctx ? ` (${{entry.ctx}})` : '';
      flagged.push(`- [LC_FIX] ${{entry.nid}} :: ${{entry.lcId}}${{ctxPart}}: ${{note}}`);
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
    examples_path = _write_examples_page(all_roots_payload, bar_meta)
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
        f"Built 58-DNA Stage A Visualizer: {out_path} + {examples_path.name} "
        f"(roots={len(all_roots_payload)}, digital_lcs_covered={total_covered}/{total_digital_kg}, "
        f"orphaned={total_orphaned}, obligations_written={len(all_obligations)})"
    )
    return out_path


def _write_examples_page(all_roots_payload: Dict[str, Any], bar_meta: List[dict]) -> Path:
    """Generate companion review_site/examples.html listing all CV PG Output Examples by anchor."""
    import html as _html

    def _e(s: Any) -> str:
        return _html.escape(str(s if s is not None else ""), quote=True)

    sections: List[str] = []
    options: List[str] = []
    total_examples = 0

    for b in bar_meta:
        rn = b["root_name"]
        d = all_roots_payload[rn]
        cards: List[str] = []
        for frow in d.get("form_rows", []):
            for v in frow.get("variants", []):
                pg = v.get("pg_example")
                if not pg or not v.get("anchor_id"):
                    continue
                total_examples += 1
                aid = v["anchor_id"]
                vv_str = ", ".join(f"{k}={val}" for k, val in (pg.get("variant_values") or {}).items())
                leg_html = "".join(
                    f"<li><code>{_e(t)}</code> = {_e(m)}</li>" for t, m in (v.get("symbol_legend") or [])
                )
                vis_html = (
                    f'<pre class="pg-ui-pre">{_e(pg["visual_or_setup"])}</pre>'
                    if pg.get("visual_or_setup") else ""
                )
                vm_rows = "".join(
                    f"<tr><td><code>{_e(t)}</code></td><td><code>{_e(val)}</code></td><td>{_e(how)}</td></tr>"
                    for t, val, how in (pg.get("var_mapping") or [])
                )
                cards.append(
                    f'<article class="ex-card" id="{_e(aid)}">'
                    f'  <div class="ex-head">'
                    f'    <div>'
                    f'      <div class="ex-sub">#{d["rank"]} {_e(rn)} · {_e(frow["id"])} · <a href="index.html#{_e(rn)}">Back to visualizer</a></div>'
                    f'      <code class="var-code">{_e(v["expr"])}</code>'
                    f'      <div class="ex-lbl">{_e(v["label"])}</div>'
                    f'    </div>'
                    f'    <div class="pg-meta-grid">'
                    f'      <span class="detail-pill">{_e(pg["node_id"])} :: {_e(pg["lc_uuid"][:8])}</span>'
                    f'      <span class="meta-chip">stage: <strong>{_e(pg["stage_key"])}</strong></span>'
                    f'      <span class="meta-chip">formatter: <strong>{_e(pg["formatter"])}</strong></span>'
                    f'      <span class="feas-chip">{_e(vv_str)}</span>'
                    f'    </div>'
                    f'  </div>'
                    f'  <ul class="cv-sym-list">{leg_html}</ul>'
                    f'  <div class="std-box"><strong>LC (<code>{_e(pg["lc_uuid"][:8])}</code>):</strong> {_e(pg.get("lc_description", ""))}'
                    f'    <div class="ex-guards"><strong>DD Bounds &amp; Guards:</strong> {_e(pg["dd_and_guards"])}</div>'
                    f'  </div>'
                    f'  <div class="pg-ui-card">'
                    f'    <div class="dna-cell-lbl">Student-Facing PG Output Mockup</div>'
                    f'    <div class="pg-ui-stem">{_e(pg["stem"])}</div>'
                    f'    {vis_html}'
                    f'    <pre class="pg-ui-ans">{_e(pg["answer_ui"])}</pre>'
                    f'  </div>'
                    f'  <table class="vm-table">'
                    f'    <thead><tr><th style="width:18%;">CV Term</th><th style="width:24%;">Value in Example</th><th>How Applied in LC, UI &amp; Guards</th></tr></thead>'
                    f'    <tbody>{vm_rows}</tbody>'
                    f'  </table>'
                    f'</article>'
                )
        if cards:
            options.append(f'<option value="dna-{_e(rn)}">#{d["rank"]} {_e(rn)} ({len(cards)} CVs)</option>')
            sections.append(
                f'<section class="dna-sec" id="dna-{_e(rn)}">'
                f'<h2>#{d["rank"]} <code>{_e(rn)}</code> <span class="cnt">{len(cards)} CV examples</span></h2>'
                + "\n".join(cards)
                + '</section>'
            )

    ex_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>US Math KG — CV PG Output Examples ({total_examples} CVs)</title>
<style>
  :root {{ --bg:#0f172a; --panel:#1e293b; --border:#334155; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:0 0 60px; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; line-height:1.5; font-size:14px; }}
  .topbar {{ position:sticky; top:0; z-index:40; background:rgba(15,23,42,0.96); backdrop-filter:blur(8px); border-bottom:1px solid var(--border); padding:10px 24px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }}
  .topbar a {{ color:#7dd3fc; text-decoration:none; font-weight:700; font-size:13px; }}
  .topbar select {{ background:#0b1220; color:#e2e8f0; border:1px solid var(--border); border-radius:6px; padding:5px 10px; font-size:12.5px; }}
  .wrap {{ max-width:1100px; margin:0 auto; padding:20px 24px; }}
  h1 {{ margin:0 0 4px; font-size:21px; color:#f8fafc; }}
  h2 {{ font-size:18px; color:#f8fafc; border-bottom:1px solid var(--border); padding-bottom:6px; margin:28px 0 14px; }}
  h2 code {{ color:var(--accent); }}
  .cnt {{ font-size:12px; color:var(--muted); font-weight:500; margin-left:8px; }}
  .ex-card {{ background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:16px 18px; margin-bottom:16px; scroll-margin-top:64px; }}
  .ex-card:target {{ border-color:#38bdf8; box-shadow:0 0 0 2px rgba(56,189,248,0.35); }}
  .ex-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap; margin-bottom:8px; }}
  .ex-sub {{ font-size:11.5px; color:var(--muted); margin-bottom:4px; }}
  .ex-sub a {{ color:#7dd3fc; text-decoration:none; }}
  .var-code {{ background:#0b1220; color:#c4b5fd; padding:4px 9px; border-radius:6px; font-size:13.5px; font-weight:700; display:inline-block; }}
  .ex-lbl {{ font-size:12.5px; color:#cbd5e1; margin-top:4px; }}
  .pg-meta-grid {{ display:flex; flex-wrap:wrap; gap:6px; align-items:center; }}
  .detail-pill {{ font-size:11px; padding:2px 8px; border-radius:99px; font-weight:700; background:#0f2942; color:#7dd3fc; border:1px solid #1e4976; }}
  .meta-chip {{ font-size:11px; background:#0b1220; color:var(--muted); border:1px solid var(--border); padding:2px 7px; border-radius:5px; }}
  .feas-chip {{ font-family:ui-monospace,Menlo,monospace; font-size:11px; font-weight:600; background:#0f2942; color:#7dd3fc; border:1px solid #1e4976; padding:2px 7px; border-radius:5px; }}
  .cv-sym-list {{ margin:8px 0 10px; padding:7px 12px 7px 26px; list-style:disc; background:#0b1220; border:1px solid #263245; border-radius:6px; font-size:12px; color:#cbd5e1; }}
  .cv-sym-list code {{ color:#c4b5fd; font-weight:700; font-family:ui-monospace,Menlo,monospace; font-size:11.5px; }}
  .std-box {{ background:#0b1220; border-left:3px solid var(--accent); padding:10px 14px; border-radius:0 8px 8px 0; margin-bottom:10px; font-size:12.5px; color:#e2e8f0; }}
  .ex-guards {{ color:var(--muted); font-size:11.5px; margin-top:5px; }}
  .pg-ui-card {{ background:#0b1220; border:1px solid #334155; border-radius:10px; padding:14px 16px; margin-bottom:12px; }}
  .dna-cell-lbl {{ font-size:10.5px; font-weight:700; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); margin-bottom:6px; }}
  .pg-ui-stem {{ font-size:14px; font-weight:700; color:#f8fafc; margin-bottom:8px; }}
  .pg-ui-pre {{ background:#111a2c; border:1px solid #263245; border-radius:6px; padding:10px 12px; margin:0 0 10px; overflow-x:auto; font-family:ui-monospace,Menlo,monospace; font-size:12px; color:#e2e8f0; white-space:pre-wrap; }}
  .pg-ui-ans {{ background:rgba(6,78,59,0.25); border:1px solid #10b981; border-radius:6px; padding:10px 12px; font-family:ui-monospace,Menlo,monospace; font-size:12px; color:#a7f3d0; white-space:pre-wrap; margin:0; }}
  table.vm-table {{ width:100%; border-collapse:collapse; font-size:12px; }}
  table.vm-table th {{ text-align:left; font-size:10.5px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); padding:7px 10px; border-bottom:1px solid var(--border); background:#141e30; }}
  table.vm-table td {{ padding:7px 10px; border-bottom:1px solid #263245; vertical-align:top; color:#cbd5e1; }}
  table.vm-table td code {{ color:#c4b5fd; font-weight:700; font-family:ui-monospace,Menlo,monospace; font-size:11.5px; }}
</style>
</head>
<body>
<div class="topbar">
  <div><strong>US Math KG — CV PG Output Examples</strong> <span class="cnt">({total_examples} Phase 1 spec-derived examples · DNAs #8–#58)</span></div>
  <div style="display:flex;align-items:center;gap:12px;">
    <select onchange="if(this.value) document.getElementById(this.value)?.scrollIntoView({{behavior:'smooth'}})">
      <option value="">Jump to DNA...</option>
      {"".join(options)}
    </select>
    <a href="index.html">← Back to Stage A Visualizer</a>
  </div>
</div>
<div class="wrap">
  <h1>Phase 1 Spec-Derived PG Output Examples</h1>
  <p style="color:var(--muted);margin:0 0 14px;font-size:12.5px;">Companion reference for the Stage A Visualizer. Each card maps one Contextual Variant (CV) to a real LC, DD slice bounds &amp; guards, student-facing UI mockup, and variable-by-variable trace. Approved DNAs #1–#7 are locked and unchanged.</p>
  {"".join(sections)}
</div>
</body>
</html>
"""
    ex_path = SITE_DIR / "examples.html"
    ex_path.write_text(ex_html, encoding="utf-8")
    return ex_path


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


_GUARD_DEF_RX = re.compile(r"^\s*y\s*=\s*[^,]+")


def _split_guard_items(gs: List[str]) -> Tuple[List[str], List[str]]:
    """Split guard strings into (function definitions, constraints).

    HEURISTIC (named limit): an item is the LC's explicit function definition only when its first
    top-level comma-separated part is a pure 'y = ...' equation; every other part (a != 0, b in [2, 5],
    x in I_k, non-negativity, ...) is a spec-declared constraint, i.e. inferred.
    """
    defs: List[str] = []
    cons: List[str] = []
    for g in gs:
        parts, depth, cur = [], 0, ""
        for ch in g:
            depth += ch in "([{"
            depth -= ch in ")]}"
            if ch == "," and depth == 0:
                parts.append(cur.strip())
                cur = ""
            else:
                cur += ch
        parts.append(cur.strip())
        if _GUARD_DEF_RX.match(parts[0]) and not re.search(r"[≠∈≤≥<>]", parts[0]):
            defs.append(parts[0])
            cons.extend(parts[1:])
        else:
            cons.extend(parts)
    return defs, [c for c in cons if c]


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
