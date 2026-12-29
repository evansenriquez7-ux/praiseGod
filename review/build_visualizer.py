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
import subprocess
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from verify_plan import compute_kernel_approval_state, compute_kernel_digest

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


def _current_git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), text=True
        ).strip()
    except Exception:
        return ""


def _build_visualizer_v2(plan: dict, nodes: dict, ledger: dict) -> Path:
    """Build the standalone 45-Kernel Stage A Visualizer & obligations directly from us_specs_plan.json (v2)."""
    # Extract the shared base dark-theme CSS once from our own source template (zero legacy roots[] dependency)
    src_text = Path(__file__).read_text(encoding="utf-8")
    m_css = re.search(r"<style>\n(.*?)\n</style>", src_text, re.S)
    if not m_css:
        raise RuntimeError("Could not locate base CSS block in build_visualizer.py")
    base_css = m_css.group(1).replace("{{", "{").replace("}}", "}")

    html_shell = (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<title>US Math KG — Stage A Live Spec Visualizer (58 DNAs)</title>\n"
        "<style>\n"
        f"{base_css}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        "<div class=\"wrap\"></div>\n"
        "<div class=\"dock\"></div>\n"
        "</body>\n"
        "</html>\n"
    )
    html_doc = _inject_pre_stage_1_mode(html_shell, nodes, plan)
    # Remove the obsolete legacy 58-DNA tab button in standalone v2 mode
    html_doc = re.sub(
        r'<button class="tab-btn tab-btn-arch"[^>]*>.*?</button>',
        "",
        html_doc,
        flags=re.S,
    )

    SITE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SITE_DIR / "index.html"
    out_path.write_text(html_doc, encoding="utf-8")

    herenow_dir = SITE_DIR / ".herenow"
    herenow_dir.mkdir(parents=True, exist_ok=True)
    (herenow_dir / "data.json").write_text(
        json.dumps(SITE_DATA_MANIFEST, indent=2) + "\n", encoding="utf-8"
    )

    # Emit deterministic per-LC obligations directly from us_specs_plan.json (v2)
    obligations: Dict[str, Any] = {}
    for b in plan["lc_bindings"]:
        obligations[b["binding"]] = {
            "standard": b["standard"],
            "lc_uuid": b["lc_uuid"],
            "grade": b["grade"],
            "is_plus": b.get("is_plus", False),
            "lc_description": b["lc_description"],
            "lc_medium_constraint": b.get("lc_medium_constraint"),
            "ruling_tags": b.get("ruling_tags", []),
            "task_shapes": [
                {
                    "id": ts["id"],
                    "kernel_refs": ts["kernel_refs"],
                    "composition": ts["composition"],
                    "combinator_id": ts["combinator_id"],
                    "form_id": ts.get("form_id"),
                    "answer_contract": ts["answer_contract"],
                    "required_answer_form": ts["required_answer_form"],
                    "domain_constraints": {
                        mk: cell.get("domain_constraints", [])
                        for mk, cell in ts.get("mode_dd_specs", {}).items()
                    },
                }
                for ts in b["task_shapes"]
            ],
        }
    OBLIGATIONS_PATH.write_text(json.dumps(obligations, indent=2) + "\n", encoding="utf-8")

    n_kernels = len(plan["math_kernels"])
    n_modes = sum(len(k["modes"]) for k in plan["math_kernels"])
    n_approved = sum(
        1 for k in plan["math_kernels"]
        if compute_kernel_approval_state(plan, ledger, k["kernel_id"])["state"] == "APPROVED"
    )
    n_stale = sum(
        1 for k in plan["math_kernels"]
        if compute_kernel_approval_state(plan, ledger, k["kernel_id"])["state"] == "MODIFIED_SINCE_APPROVAL"
    )
    print(
        f"Built Standalone Stage A Visualizer (us_specs_plan_v2): {out_path} "
        f"(kernels={n_kernels}, modes={n_modes}, active_digital_lcs={len(obligations)}, "
        f"approved={n_approved}, modified_since_approval={n_stale})"
    )
    return out_path


def build_visualizer() -> Path:
    plan = _load_plan()
    kg = _load_kg()
    nodes = kg["nodes"]
    ledger = _load_ledger()
    if plan.get("schema_version") == "us_specs_plan_v2":
        return _build_visualizer_v2(plan, nodes, ledger)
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
            ${{d.status === 'APPROVED' ? '✓ Stage A Approved' : 'Approve Stage A Spec (Pure Math Core: Symbolic Forms + DDs + Vocab; CVs, Answer Contracts &amp; Formatters reviewed in Stage B)'}}
          </label>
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
            <td class="col-act"><div class="act-cell-fill"><textarea class="note-area" autocomplete="off" placeholder="Notes / fixes..." oninput="saveNotes()"></textarea></div></td>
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
      APPROVAL_SYNC_MSG[rname] = isApp ? '✓ Synced (here.now)' : '';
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
      checked ? '✓ Saved to here.now — run --sync-approvals locally to update review_ledger.json' : 'Set to PENDING on here.now — run --sync-approvals locally',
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
    if plan.get("schema_version") == "us_specs_plan_v2":
        html_doc = _inject_pre_stage_1_mode(html_doc, nodes, plan)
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


def _build_ps1_payload(nodes: dict, plan: dict) -> dict:
    """Build the 45-Kernel Stage A visualizer payload directly from standalone us_specs_plan.json (v2)."""
    ps1_summary = {
        "kernels_count": len(plan["math_kernels"]),
        "modes_count": sum(len(k["modes"]) for k in plan["math_kernels"]),
        "sympy_expr_forms_count": sum(
            1 for k in plan["math_kernels"] for m in k["modes"] for f in m["forms"] if f.get("form_kind") == "sympy_expr"
        ),
        "typed_math_object_forms_count": sum(
            1 for k in plan["math_kernels"] for m in k["modes"] for f in m["forms"] if f.get("form_kind") == "typed_math_object"
        ),
        "combinators_count": len(plan["cv_combinators"]),
        "sympy_combinators_count": sum(1 for c in plan["cv_combinators"] if c.get("engine") == "sympy"),
        "custom_combinators_count": sum(1 for c in plan["cv_combinators"] if c.get("engine") != "sympy"),
        "standards_count": plan["totals"]["standards"],
        "active_digital_lc_pairs": len(plan["lc_bindings"]),
        "unique_active_digital_lcs": plan["totals"]["unique_active_digital_lcs"],
        "multi_kernel_lc_pairs": len(plan.get("multi_binding_edge_cases", [])),
    }
    ps1 = {
        "schema_version": plan["schema_version"],
        "math_kernels": plan["math_kernels"],
        "cv_combinators": plan["cv_combinators"],
        "cv_examples": plan["cv_examples"],
        "lc_bindings": plan["lc_bindings"],
        "multi_binding_edge_cases": plan.get("multi_binding_edge_cases", []),
        "summary_metrics": ps1_summary,
    }
    prov_meta = plan.get("legacy_provenance_meta", {})
    ps3_summary = prov_meta.get("summary_metrics") or {}
    ps2 = {
        "frozen_tag": prov_meta.get("frozen_tag") or "us-specs-58-dna-final",
        "frozen_tag_commit": prov_meta.get("frozen_tag_commit") or "standalone",
        "summary_metrics": {
            "mapped_cells_count": ps3_summary.get("total_cells", 0),
            "approved_lc_kernel_ref_cells_total": ps3_summary.get("total_cells", 0),
            "mapped_cells_pct": 100.0,
            "expected_solid_check_cells": ps3_summary.get("cell_indicator_tier_counts", {}).get("solid_check", 0),
            "expected_outlined_check_cells": ps3_summary.get("cell_indicator_tier_counts", {}).get("outlined_check", 0),
            "deferred_cells_count": ps3_summary.get("transfer_status_counts", {}).get("deferred_pre_stage_2", 0),
        },
    }
    ps3 = {
        "summary_metrics": ps3_summary,
        "standard_mode_rollups": plan.get("standard_mode_rollups", {}),
    }

    # Index inline mode_dd_specs by (binding, task_shape_id, kernel_mode) and by (kid, mid, binding)
    ps3_by_cell: Dict[Tuple[str, str, str], dict] = {}
    ps3_rollups: Dict[str, dict] = ps3.get("standard_mode_rollups", {})
    preapproved_cells: Dict[Tuple[str, str, str], dict] = {}
    inferred_by_km_std: Dict[Tuple[str, str, str], bool] = defaultdict(bool)
    for b in plan.get("lc_bindings", []):
        lck = b["binding"]
        std = b["standard"]
        for ts in b.get("task_shapes", []):
            ts_id = ts["id"]
            for mk, c in ts.get("mode_dd_specs", {}).items():
                kid, mid = mk.split(".", 1)
                ps3_by_cell[(lck, ts_id, mk)] = c
                if c.get("dd_inferred"):
                    inferred_by_km_std[(kid, mid, std)] = True
                prov = c.get("provenance", {})
                tier_raw = prov.get("indicator_tier")
                if tier_raw in ("solid_check", "outlined_check"):
                    lref = prov.get("legacy_ref") or {}
                    preapproved_cells[(kid, mid, lck)] = {
                        "tier": "solid" if tier_raw == "solid_check" else "outlined",
                        "root": lref.get("root", ""),
                        "symbolic_form": lref.get("symbolic_form", ""),
                        "confidence_pct": prov.get("confidence_pct", 0),
                        "symbol_map": lref.get("symbol_map", {}),
                    }

    mode_legacy_refs_meta: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for k in plan.get("math_kernels", []):
        kid = k["kernel_id"]
        for m in k.get("modes", []):
            mid = m["mode_id"]
            for ref in m.get("legacy_refs", []):
                tier = "solid" if ref.get("expected_pre_stage_3_tier") == "solid_check_candidate" else "outlined"
                mode_legacy_refs_meta[(kid, mid)].append({
                    "root": ref["root"],
                    "symbolic_form": ref["symbolic_form"],
                    "legacy_form_text": ref["legacy_form_text"],
                    "confidence_pct": ref["confidence_pct"],
                    "tier": tier,
                    "covered_cell_count": ref["covered_cell_count"],
                    "symbol_map": ref["symbol_map"],
                    "mapping_type": ref["mapping_type"],
                })
    retired_pairs = {(x["standard"], x["lc_uuid"]) for x in plan.get("retired_lcs", [])}
    retired_uuids = {x["lc_uuid"] for x in plan.get("retired_lcs", [])}
    kg_active_pairs = {
        f"{nid}::{lc['id']}"
        for nid, n in nodes.items()
        for lc in n.get("learning_components", [])
        if lc.get("assessable_mode") == "digital"
        and (nid, lc["id"]) not in retired_pairs
        and lc["id"] not in retired_uuids
    }
    bindings = ps1.get("lc_bindings", [])
    binding_keys = {b["binding"] for b in bindings}
    if len(bindings) != 1893 or len(binding_keys) != len(kg_active_pairs) or binding_keys != kg_active_pairs:
        raise ValueError(
            f"Pre-Stage 1 coverage check failed in build_visualizer.py: "
            f"bindings={len(bindings)}, expected={len(kg_active_pairs)}, "
            f"missing={len(kg_active_pairs - binding_keys)}, extra={len(binding_keys - kg_active_pairs)}"
        )

    multi_by_binding = {e["binding"]: e for e in ps1.get("multi_binding_edge_cases", [])}
    comb_idx = {c["combinator_id"]: c for c in ps1["cv_combinators"]}
    std_all_lcs: Dict[str, List[dict]] = defaultdict(list)
    lc_binding_counts: Dict[str, int] = {}
    for b in bindings:
        me = multi_by_binding.get(b["binding"])
        b_cnt = len({
            (kr["kernel"], kr["mode"], ts["combinator_id"])
            for ts in b["task_shapes"]
            for kr in ts["kernel_refs"]
        })
        lc_binding_counts[b["binding"]] = b_cnt
        std_all_lcs[b["standard"]].append({
            "lc_uuid": b["lc_uuid"],
            "description": b["lc_description"],
            "grade": b["grade"],
            "is_plus": b.get("is_plus", False),
            "medium": b.get("lc_medium_constraint"),
            "rulings": b.get("ruling_tags", []),
            "tech_widget_id": b.get("tech_widget_id"),
            "fluency_timed": b.get("fluency_timed", False),
            "multi_kind": me["multi_kind"] if me else ("multi-cv" if b_cnt > 1 else None),
            "binding_count": b_cnt,
            "task_shapes": b["task_shapes"],
        })

    total_lc_bindings = sum(lc_binding_counts.values())
    single_binding_lcs = sum(1 for c in lc_binding_counts.values() if c == 1)
    multi_binding_lcs = sum(1 for c in lc_binding_counts.values() if c > 1)
    multi_binding_obligations = sum(c for c in lc_binding_counts.values() if c > 1)

    # Per-kernel and per-mode aggregations
    mode_bindings: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    mode_binding_counts: Dict[Tuple[str, str], int] = defaultdict(int)
    kernel_bindings: Dict[str, Dict[str, dict]] = defaultdict(dict)
    kernel_binding_counts: Dict[str, int] = defaultdict(int)
    comb_bindings: Dict[str, List[dict]] = defaultdict(list)
    comb_binding_counts: Dict[str, int] = defaultdict(int)
    comb_kernels: Dict[str, Set[str]] = defaultdict(set)
    comb_stds: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for b in bindings:
        seen_km = set()
        seen_k = set()
        seen_kmc = set()
        for ts in b["task_shapes"]:
            cid = ts["combinator_id"]
            comb_bindings[cid].append(b)
            for kr in ts["kernel_refs"]:
                kk, mm = kr["kernel"], kr["mode"]
                comb_kernels[cid].add(kk)
                if (kk, mm, cid) not in seen_kmc:
                    seen_kmc.add((kk, mm, cid))
                    comb_binding_counts[cid] += 1
                    comb_stds[cid][b["standard"]] += 1
                    mode_binding_counts[(kk, mm)] += 1
                    kernel_binding_counts[kk] += 1
                if (kk, mm) not in seen_km:
                    seen_km.add((kk, mm))
                    mode_bindings[(kk, mm)].append(b)
                if kk not in seen_k:
                    seen_k.add(kk)
                    kernel_bindings[kk][b["binding"]] = b

    grade_order = {"K": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "HS": 9}

    # Build a fail-fast path lookup across all 45 kernels / 102 modes so every role_map slot
    # resolves to concrete symbol/form/property/step descriptions in the CV column.
    path_meta: Dict[str, dict] = {}
    for kern in ps1["math_kernels"]:
        kid = kern["kernel_id"]
        for m in kern["modes"]:
            mid = m["mode_id"]
            prefix = f"{kid}.{mid}"
            for fp in m["symbols"]["free_params"]:
                dv = fp.get("domain_values")
                dv_str = "|".join(str(v) for v in dv) if dv else ""
                detail = f"{fp['description']} ({dv_str})" if dv_str else fp["description"]
                short = f"{fp['name']} ({dv_str})" if dv_str else f"{fp['name']} ({fp['description']})"
                path_meta[f"{prefix}.symbols.free_params.{fp['name']}"] = {
                    "kernel": kid, "mode": mid, "kind": "free_param",
                    "name": fp["name"], "detail": detail, "short": short,
                }
            for ds in m["symbols"]["derived_symbols"]:
                detail = f"= {ds['formula_or_rule']} — {ds['description']}"
                short = f"{ds['name']} (= {ds['formula_or_rule']})"
                path_meta[f"{prefix}.symbols.derived_symbols.{ds['name']}"] = {
                    "kernel": kid, "mode": mid, "kind": "derived_symbol",
                    "name": ds["name"], "detail": detail, "short": short,
                }
            for fm in m["forms"]:
                detail = f"{fm['expr']} — {fm['description']}"
                short = f"{fm['expr']}"
                path_meta[f"{prefix}.forms.{fm['form_id']}"] = {
                    "kernel": kid, "mode": mid, "kind": "form",
                    "name": fm["form_id"], "detail": detail, "short": short,
                }
            for pr in m["properties"]:
                dv_str = "|".join(str(v) for v in pr["domain_values"])
                detail = f"{dv_str} — {pr['description']}"
                short = f"{pr['name']} ({dv_str})"
                path_meta[f"{prefix}.properties.{pr['name']}"] = {
                    "kernel": kid, "mode": mid, "kind": "property",
                    "name": pr["name"], "detail": detail, "short": short,
                }
            for st in m["step_trace"]:
                detail = f"{st['expr_or_invariant']}"
                short = f"{st['step_id']} ({st['expr_or_invariant']})"
                path_meta[f"{prefix}.step_trace.{st['step_id']}"] = {
                    "kernel": kid, "mode": mid, "kind": "step_trace",
                    "name": st["step_id"], "detail": detail, "short": short,
                }
            for mc in m["misconceptions_contract"]:
                detail = f"{mc['erroneous_expr_or_rule']} — {mc['description']}"
                short = f"{mc['id']} ({mc['erroneous_expr_or_rule']})"
                path_meta[f"{prefix}.misconceptions_contract.{mc['id']}"] = {
                    "kernel": kid, "mode": mid, "kind": "misconception",
                    "name": mc["id"], "detail": detail, "short": short,
                }

    std_grade_rank: Dict[str, int] = {
        b["standard"]: grade_order.get(b["grade"], 99) for b in bindings
    }

    def _std_natural_key(nid: str) -> tuple:
        return tuple(
            (0, int(p)) if p.isdigit() else (1, p)
            for p in re.split(r"(\d+)", nid)
        )

    def _cell_numeric_scale(cell: Optional[dict]) -> float:
        if not cell:
            return float("inf")
        ddb = cell.get("dd_bounds") or {}
        max_nums: List[float] = []

        def _walk(d: Any) -> None:
            if not isinstance(d, dict):
                return
            dk = d.get("kind")
            if dk in ("int_range", "rational_range", "decimal_range"):
                mx = d.get("max")
                if isinstance(mx, (int, float)):
                    max_nums.append(abs(float(mx)))
                dens = d.get("denominators")
                if isinstance(dens, list) and dens:
                    num_dens = [abs(float(x)) for x in dens if isinstance(x, (int, float))]
                    if num_dens:
                        max_nums.append(max(num_dens))
                elif isinstance(d.get("max_den"), (int, float)):
                    max_nums.append(abs(float(d["max_den"])))
            elif dk == "finite_set":
                vals = d.get("values") or []
                if vals and all(isinstance(v, (int, float)) for v in vals):
                    max_nums.append(max(abs(float(v)) for v in vals))
            elif dk == "composite_struct":
                for fv in (d.get("fields") or {}).values():
                    _walk(fv)

        for v in ddb.values():
            _walk(v)
        return max(max_nums) if max_nums else float("inf")

    def _std_progression_key(nid: str, scales: Optional[List[float]] = None) -> tuple:
        gr = std_grade_rank.get(nid, 99)
        finite = [s for s in (scales or []) if s != float("inf")]
        max_sc = max(finite) if finite else float("inf")
        min_sc = min(finite) if finite else float("inf")
        return (gr, max_sc, min_sc, _std_natural_key(nid))

    kernels_out = []
    for kern in ps1["math_kernels"]:
        kid = kern["kernel_id"]
        kb = list(kernel_bindings[kid].values())
        k_stds = sorted({b["standard"] for b in kb})
        k_grades = sorted({b["grade"] for b in kb}, key=lambda g: grade_order.get(g, 99))
        k_multi = sum(1 for b in kb if b["binding"] in multi_by_binding)
        k_proof = sum(1 for b in kb if "US-OD-06" in b.get("ruling_tags", []))
        k_tech = sum(1 for b in kb if b.get("tech_widget_id"))
        k_fluency = sum(1 for b in kb if b.get("fluency_timed"))

        modes_out = []
        std_modal: Dict[str, dict] = {}
        for m in kern["modes"]:
            mid = m["mode_id"]
            mb = mode_bindings[(kid, mid)]
            m_std_counts: Dict[str, int] = defaultdict(int)
            m_std_multi: Dict[str, bool] = defaultdict(bool)
            m_std_scales: Dict[str, List[float]] = defaultdict(list)
            m_form_lookup = {fm["form_id"]: fm["expr"] for fm in m["forms"]}
            m_comb_map: Dict[str, dict] = {}
            for b in mb:
                nid = b["standard"]
                is_multi = lc_binding_counts[b["binding"]] > 1
                m_std_counts[nid] += 1
                if is_multi:
                    m_std_multi[nid] = True
                if nid not in std_modal:
                    std_modal[nid] = {
                        "nid": nid,
                        "description": b["standard_description"],
                        "grade": b["grade"],
                        "lcs": std_all_lcs[nid],
                    }
                for ts in b["task_shapes"]:
                    match_cnt = sum(1 for kr in ts["kernel_refs"] if kr["kernel"] == kid and kr["mode"] == mid)
                    if match_cnt:
                        cid = ts["combinator_id"]
                        fid = ts.get("form_id")
                        if not fid:
                            rm_prefix = f"{kid}.{mid}.forms."
                            for rv in (ts.get("role_map") or {}).values():
                                rvals = rv if isinstance(rv, list) else [rv]
                                for rs in rvals:
                                    if isinstance(rs, str) and rs.startswith(rm_prefix):
                                        fid = rs[len(rm_prefix):]
                                        break
                                if fid:
                                    break
                        if not fid:
                            fid = m["forms"][0]["form_id"] if len(m["forms"]) == 1 else "_mode_level"
                        if fid != "_mode_level" and fid not in m_form_lookup:
                            raise ValueError(
                                f"Task shape {ts.get('id')} in {b['binding']} references unknown form_id={fid!r} for {kid}.{mid}"
                            )
                        ent = m_comb_map.setdefault(cid, {
                            "combinator_id": cid,
                            "engine": comb_idx[cid]["engine"],
                            "signature": comb_idx[cid]["signature"],
                            "category": comb_idx[cid]["category"],
                            "projection_output": comb_idx[cid]["projection_output"],
                            "sample_prompt_shape": comb_idx[cid]["sample_prompt_shape"],
                            "arity": comb_idx[cid]["arity"],
                            "contracts": set(),
                            "forms": set(),
                            "stds": defaultdict(int),
                            "std_multi": defaultdict(bool),
                            "std_scales": defaultdict(list),
                            "std_pa_solid": defaultdict(int),
                            "std_pa_outlined": defaultdict(int),
                            "std_seen_lcs": defaultdict(set),
                            "std_has_inferred": defaultdict(bool),
                            "form_stds": defaultdict(lambda: defaultdict(int)),
                            "form_std_multi": defaultdict(lambda: defaultdict(bool)),
                            "form_std_scales": defaultdict(lambda: defaultdict(list)),
                            "form_std_pa_solid": defaultdict(lambda: defaultdict(int)),
                            "form_std_pa_outlined": defaultdict(lambda: defaultdict(int)),
                            "form_std_seen_lcs": defaultdict(lambda: defaultdict(set)),
                            "form_std_has_inferred": defaultdict(lambda: defaultdict(bool)),
                            "wirings": {},
                            "lc_count": 0,
                        })
                        ent["contracts"].add(ts["answer_contract"])
                        ent["forms"].add(ts["required_answer_form"])
                        ent["stds"][nid] += match_cnt
                        ent["form_stds"][fid][nid] += match_cnt
                        c_ps3_ts = ps3_by_cell.get((b["binding"], ts["id"], f"{kid}.{mid}"))
                        c_scale = _cell_numeric_scale(c_ps3_ts)
                        m_std_scales[nid].append(c_scale)
                        ent["std_scales"][nid].append(c_scale)
                        ent["form_std_scales"][fid][nid].append(c_scale)
                        if c_ps3_ts and c_ps3_ts.get("dd_inferred"):
                            ent["std_has_inferred"][nid] = True
                            ent["form_std_has_inferred"][fid][nid] = True
                        if b["binding"] not in ent["std_seen_lcs"][nid]:
                            ent["std_seen_lcs"][nid].add(b["binding"])
                            ent["lc_count"] += 1
                            pa_m = preapproved_cells.get((kid, mid, b["binding"]))
                            if pa_m:
                                if pa_m["tier"] == "solid":
                                    ent["std_pa_solid"][nid] += 1
                                else:
                                    ent["std_pa_outlined"][nid] += 1
                        if b["binding"] not in ent["form_std_seen_lcs"][fid][nid]:
                            ent["form_std_seen_lcs"][fid][nid].add(b["binding"])
                            pa = preapproved_cells.get((kid, mid, b["binding"]))
                            if pa:
                                if pa["tier"] == "solid":
                                    ent["form_std_pa_solid"][fid][nid] += 1
                                else:
                                    ent["form_std_pa_outlined"][fid][nid] += 1
                        if is_multi:
                            ent["std_multi"][nid] = True
                            ent["form_std_multi"][fid][nid] = True

                        rmap = ts.get("role_map") or {}
                        comb_def = comb_idx[cid]
                        dag_mode = ts.get("dag_mode") or ""
                        partners_key = tuple(
                            sorted({(kr["kernel"], kr["mode"]) for kr in ts["kernel_refs"] if not (kr["kernel"] == kid and kr["mode"] == mid)})
                        )
                        comp_kind = ts.get("composition", "single")
                        comp_rat = ts.get("composition_rationale") or ""
                        rmap_key = tuple(
                            (k, tuple(v) if isinstance(v, list) else v)
                            for k, v in sorted(rmap.items())
                        )
                        w_key = (cid, dag_mode, rmap_key, comp_kind, partners_key)
                        if w_key not in ent["wirings"]:
                            slots_out = []
                            bound_local_names = set()
                            slot_short: Dict[str, str] = {}
                            ordered_slots = list(comb_def["input_interface"]) + [
                                s for s in comb_def.get("optional_slots", []) if s in rmap
                            ]
                            for slot_name in ordered_slots:
                                if slot_name not in rmap:
                                    raise ValueError(
                                        f"Missing role_map slot {slot_name!r} for {cid} on {b['binding']}"
                                    )
                                raw_val = rmap[slot_name]
                                target_paths = raw_val if isinstance(raw_val, list) else [raw_val]
                                short_parts: List[str] = []
                                detail_parts: List[str] = []
                                names_parts: List[str] = []
                                kinds_parts: List[str] = []
                                ext_parts: List[str] = []
                                for target_path in target_paths:
                                    pm = path_meta.get(target_path)
                                    if pm is None:
                                        raise ValueError(
                                            f"Unresolved role_map path {target_path!r} for {cid} on {b['binding']}"
                                        )
                                    is_ext = not (pm["kernel"] == kid and pm["mode"] == mid)
                                    if not is_ext:
                                        bound_local_names.add(pm["name"])
                                    ext_label = f"{pm['kernel']}.{pm['mode']}" if is_ext else ""
                                    short_parts.append(
                                        f"{pm['short']} [{ext_label}]" if is_ext else pm["short"]
                                    )
                                    detail_parts.append(pm["detail"])
                                    names_parts.append(pm["name"])
                                    if pm["kind"] not in kinds_parts:
                                        kinds_parts.append(pm["kind"])
                                    if ext_label and ext_label not in ext_parts:
                                        ext_parts.append(ext_label)
                                slot_short[slot_name] = (
                                    "[" + ", ".join(names_parts) + "]"
                                    if isinstance(raw_val, list)
                                    else short_parts[0]
                                )
                                slots_out.append({
                                    "slot": slot_name,
                                    "kind": "/".join(kinds_parts),
                                    "name": "[" + ", ".join(names_parts) + "]" if isinstance(raw_val, list) else names_parts[0],
                                    "detail": " | ".join(detail_parts),
                                    "external": ", ".join(ext_parts),
                                })
                            free_inputs = [
                                fp["name"] for fp in m["symbols"]["free_params"]
                                if fp["name"] not in bound_local_names
                            ] or [fp["name"] for fp in m["symbols"]["free_params"]]
                            givens_str = ", ".join(free_inputs)

                            def _sub_placeholder(match: re.Match) -> str:
                                key_name = match.group(1)
                                if key_name == "givens":
                                    return givens_str
                                if key_name in slot_short:
                                    return slot_short[key_name]
                                raise ValueError(
                                    f"Unresolved prompt placeholder <{key_name}> in combinator {cid!r} for {kid}.{mid}"
                                )

                            resolved_prompt = re.sub(r"<([a-z_]+)>", _sub_placeholder, comb_def["sample_prompt_shape"])
                            mode_expr = m_form_lookup[fid] if fid in m_form_lookup else " | ".join(fm["expr"] for fm in m["forms"])
                            if cid == "sympy.solve_for":
                                op_call = f"sympy.solve_for({slot_short.get('expr', mode_expr)}, target={slot_short.get('target', '?')})"
                            elif cid == "sympy.solveset_domain":
                                op_call = f"sympy.solveset_domain({slot_short.get('relation', mode_expr)}, {slot_short.get('solution_space', '?')})"
                            elif cid in ("sympy.factor", "sympy.simplify_or_convert"):
                                op_call = f"{cid}({slot_short.get('expr', mode_expr)}) -> {slot_short.get('target_form', '?')}"
                            elif cid == "sympy.equiv_model":
                                op_call = f"sympy.equiv_model({slot_short.get('model_form', mode_expr)})"
                            elif cid == "sympy.compose_eval":
                                op_call = f"sympy.compose_eval({slot_short.get('primary_expr', '?')}, {slot_short.get('secondary_expr', '?')}) -> {slot_short.get('target', '?')}"
                            elif cid == "custom.proof_or_construction_dag":
                                op_call = f"custom.proof_or_construction_dag({slot_short.get('step_trace', '?')}, dag_mode={dag_mode!r})"
                            else:
                                args_s = ", ".join(f"{s['slot']}={s['name']}" for s in slots_out)
                                op_call = f"{cid}({args_s})"

                            ent["wirings"][w_key] = {
                                "lc_count": 0,
                                "combinator_id": cid,
                                "op_engine": comb_def["engine"],
                                "op_signature": comb_def["signature"],
                                "op_call": op_call,
                                "dag_mode": dag_mode,
                                "composition": comp_kind,
                                "composition_rationales": set(),
                                "partners": [{"kernel": pk, "mode": pm_id} for pk, pm_id in partners_key],
                                "givens": free_inputs,
                                "slots": slots_out,
                                "resolved_prompt": resolved_prompt,
                            }
                        if comp_rat:
                            ent["wirings"][w_key]["composition_rationales"].add(comp_rat)
                        ent["wirings"][w_key]["lc_count"] += match_cnt

            m_std_pa_solid: Dict[str, int] = defaultdict(int)
            m_std_pa_outlined: Dict[str, int] = defaultdict(int)
            for b in mb:
                nid = b["standard"]
                pa = preapproved_cells.get((kid, mid, b["binding"]))
                if pa:
                    if pa["tier"] == "solid":
                        m_std_pa_solid[nid] += 1
                    else:
                        m_std_pa_outlined[nid] += 1

            std_chips = []
            mode_pa_total = 0
            for nid, cnt in sorted(m_std_counts.items(), key=lambda kv: _std_progression_key(kv[0], m_std_scales.get(kv[0]))):
                n_sol = m_std_pa_solid[nid]
                n_out = m_std_pa_outlined[nid]
                n_pa = n_sol + n_out
                mode_pa_total += n_pa
                if n_pa == 0:
                    pa_status = None
                elif n_pa == cnt:
                    pa_status = "solid" if n_out == 0 else "outlined"
                else:
                    pa_status = "partial"
                std_chips.append({
                    "nid": nid,
                    "lc_count": cnt,
                    "has_multi": m_std_multi[nid],
                    "pa_count": n_pa,
                    "pa_status": pa_status,
                    "has_inferred_dd": bool(inferred_by_km_std.get((kid, mid, nid), False)),
                })
            bound_combs = []
            for cid in sorted(m_comb_map.keys()):
                ent = m_comb_map[cid]
                form_groups = []
                form_iter = [(fm["form_id"], fm["expr"]) for fm in m["forms"]]
                if "_mode_level" in ent["form_stds"]:
                    form_iter.append(("_mode_level", " | ".join(fm["expr"] for fm in m["forms"])))
                for fid, f_expr in form_iter:
                    if fid in ent["form_stds"]:
                        fg_chips = []
                        for nid, cnt in sorted(ent["form_stds"][fid].items(), key=lambda kv: _std_progression_key(kv[0], ent["form_std_scales"][fid].get(kv[0]))):
                            uniq_lc_cnt = len(ent["form_std_seen_lcs"][fid][nid])
                            n_sol = ent["form_std_pa_solid"][fid][nid]
                            n_out = ent["form_std_pa_outlined"][fid][nid]
                            n_pa = n_sol + n_out
                            if n_pa == 0:
                                pa_status = None
                            elif n_pa == uniq_lc_cnt:
                                pa_status = "solid" if n_out == 0 else "outlined"
                            else:
                                pa_status = "partial"
                            fg_chips.append({
                                "nid": nid,
                                "lc_count": cnt,
                                "uniq_lc_count": uniq_lc_cnt,
                                "has_multi": ent["form_std_multi"][fid][nid],
                                "pa_count": n_pa,
                                "pa_status": pa_status,
                                "has_inferred_dd": bool(ent["form_std_has_inferred"][fid][nid]),
                            })
                        form_groups.append({
                            "form_id": "mode_level" if fid == "_mode_level" else fid,
                            "expr": f_expr,
                            "std_chips": fg_chips,
                        })
                wirings_out = [
                    {**w, "composition_rationales": sorted(w["composition_rationales"])}
                    for w in sorted(
                        ent["wirings"].values(),
                        key=lambda w: (-w["lc_count"], w["resolved_prompt"]),
                    )
                ]
                mode_comb_std_chips = []
                for nid, cnt in sorted(ent["stds"].items(), key=lambda kv: _std_progression_key(kv[0], ent["std_scales"].get(kv[0]))):
                    uniq_lc_cnt = len(ent["std_seen_lcs"][nid])
                    n_sol = ent["std_pa_solid"][nid]
                    n_out = ent["std_pa_outlined"][nid]
                    n_pa = n_sol + n_out
                    if n_pa == 0:
                        pa_status = None
                    elif n_pa == uniq_lc_cnt:
                        pa_status = "solid" if n_out == 0 else "outlined"
                    else:
                        pa_status = "partial"
                    mode_comb_std_chips.append({
                        "nid": nid,
                        "lc_count": cnt,
                        "uniq_lc_count": uniq_lc_cnt,
                        "has_multi": ent["std_multi"][nid],
                        "pa_count": n_pa,
                        "pa_status": pa_status,
                        "has_inferred_dd": bool(ent["std_has_inferred"][nid]),
                    })
                bound_combs.append({
                    "combinator_id": cid,
                    "engine": ent["engine"],
                    "signature": ent["signature"],
                    "category": ent["category"],
                    "projection_output": ent["projection_output"],
                    "sample_prompt_shape": ent["sample_prompt_shape"],
                    "arity": ent["arity"],
                    "contracts": sorted(ent["contracts"]),
                    "forms": sorted(ent["forms"]),
                    "lc_count": ent["lc_count"],
                    "wirings": wirings_out,
                    "std_chips": mode_comb_std_chips,
                    "form_groups": form_groups,
                })
            modes_out.append({
                "mode_id": mid,
                "label": m["label"],
                "pedagogical_focus": m["pedagogical_focus"],
                "dd_bounds": m["dd_bounds"],
                "domain_constraints": m["domain_constraints"],
                "symbols": m["symbols"],
                "forms": m["forms"],
                "properties": m["properties"],
                "step_trace": m["step_trace"],
                "misconceptions_contract": m["misconceptions_contract"],
                "lc_count": len(mb),
                "binding_count": mode_binding_counts[(kid, mid)],
                "pre_approved_count": mode_pa_total,
                "legacy_refs": mode_legacy_refs_meta.get((kid, mid), []),
                "std_chips": std_chips,
                "bound_combinators": bound_combs,
            })

        k_pa_total = sum(mo["pre_approved_count"] for mo in modes_out)
        k_cell_total = sum(mo["lc_count"] for mo in modes_out)
        _k_ledger = _load_ledger()
        _k_app = compute_kernel_approval_state(plan, _k_ledger, kid) if plan.get("schema_version") == "us_specs_plan_v2" else {"state": "PENDING", "approved_commit": ""}
        kernels_out.append({
            "kernel_id": kid,
            "domain_group": kern["domain_group"],
            "title": kern["title"],
            "solver_summary": kern["solver_summary"],
            "learning_and_testability_rationale": kern["learning_and_testability_rationale"],
            "approval_state": _k_app["state"],
            "approved_commit": (_k_app.get("approved_commit") or "")[:12],
            "lc_count": len(kb),
            "binding_count": kernel_binding_counts[kid],
            "pre_approved_count": k_pa_total,
            "mode_cell_count": k_cell_total,
            "std_count": len(k_stds),
            "grades": k_grades,
            "multi_count": k_multi,
            "proof_count": k_proof,
            "tech_count": k_tech,
            "fluency_count": k_fluency,
            "modes": modes_out,
            "std_modal": std_modal,
        })

    kernels_out.sort(key=lambda x: (-x["binding_count"], x["kernel_id"]))
    for i, ko in enumerate(kernels_out, 1):
        ko["rank"] = i

    combs_out = []
    for c in ps1["cv_combinators"]:
        cid = c["combinator_id"]
        cb = comb_bindings[cid]
        unique_b = len({b["binding"] for b in cb})
        combs_out.append({
            **c,
            "kernel_count": len(comb_kernels[cid]),
            "lc_count": unique_b,
            "binding_count": comb_binding_counts[cid],
            "std_count": len(comb_stds[cid]),
            "std_chips": [
                {"nid": nid, "lc_count": cnt}
                for nid, cnt in sorted(comb_stds[cid].items(), key=lambda kv: _std_progression_key(kv[0]))[:24]
            ],
        })

    # Fail-fast parity assertions across all 4 binding-count views (M2)
    sum_k = sum(k["binding_count"] for k in kernels_out)
    sum_m = sum(m["binding_count"] for k in kernels_out for m in k["modes"])
    sum_mc = sum(bc["lc_count"] for k in kernels_out for m in k["modes"] for bc in m["bound_combinators"])
    sum_c = sum(c["binding_count"] for c in combs_out)
    if not (sum_k == sum_m == sum_mc == sum_c == total_lc_bindings):
        raise ValueError(
            f"Pre-Stage 1 LC binding count parity mismatch: total={total_lc_bindings}, "
            f"kernels={sum_k}, modes={sum_m}, mode_combs={sum_mc}, combs={sum_c}"
        )

    # Fail-fast CV-input <-> Pre-Stage 3 DD & slice consistency check across all 2,090 cells (M2)
    mode_declared_fp = {
        f"{k['kernel_id']}.{m['mode_id']}": {p["name"] for p in m["symbols"]["free_params"]}
        for k in ps1["math_kernels"]
        for m in k["modes"]
    }
    ps3_cells_out: Dict[str, dict] = {}
    for b in bindings:
        lck = b["binding"]
        for ts in b["task_shapes"]:
            ts_id = ts["id"]
            for kr in ts["kernel_refs"]:
                mk = f"{kr['kernel']}.{kr['mode']}"
                c = ps3_by_cell.get((lck, ts_id, mk))
                if c is None:
                    raise ValueError(f"Missing Pre-Stage 3 DD cell for ({lck}, {ts_id}, {mk})")
                cv_inputs = c.get("cv_inputs", [])
                req_fp = {p["name"] for p in cv_inputs}
                if not req_fp or not req_fp.issubset(mode_declared_fp[mk]):
                    raise ValueError(
                        f"Invalid cv_inputs on ({lck}, {ts_id}, {mk}): "
                        f"cv_inputs={sorted(req_fp)}, declared={sorted(mode_declared_fp[mk])}"
                    )
                got_dd = set(c.get("dd_bounds", {}).keys())
                if req_fp != got_dd:
                    raise ValueError(
                        f"CV-input <-> DD mismatch on ({lck}, {ts_id}, {mk}): "
                        f"cv_inputs={sorted(req_fp)}, dd_bounds={sorted(got_dd)}"
                    )
                for sl in c.get("dd_slices", []):
                    skeys = set(sl.get("slice_bounds", {}).keys())
                    if not skeys.issubset(req_fp):
                        raise ValueError(
                            f"Slice key mismatch on ({lck}, {ts_id}, {mk}): "
                            f"slice={sl.get('slice_id')} keys={sorted(skeys - req_fp)} not in cv_inputs"
                        )
                prov = c.get("provenance", {})
                ps3_cells_out[f"{lck}::{ts_id}::{mk}"] = {
                    "cv_inputs": cv_inputs,
                    "dd_bounds": c["dd_bounds"],
                    "dd_slices": c.get("dd_slices", []),
                    "domain_constraints": c.get("domain_constraints", []),
                    "feasibility_witness": c.get("feasibility_witness", {}),
                    "dd_derivation": c.get("dd_derivation"),
                    "dd_inferred": bool(c.get("dd_inferred", False)),
                    "dd_derivation_evidence": c.get("dd_derivation_evidence", {}),
                    "visual_highlight": c.get("visual_highlight"),
                    "indicator_tier": prov.get("indicator_tier", "none"),
                    "transfer_status": prov.get("transfer_status"),
                    "suppressed": bool(prov.get("suppressed_by_lc_low_confidence_ruling", False)),
                }

    return {
        "schema_version": ps1["schema_version"],
        "dd_policy": "pre_stage_3_typed_dds_and_kg_inference",
        "pre_stage_2": {
            "frozen_tag": ps2["frozen_tag"],
            "frozen_tag_commit": ps2["frozen_tag_commit"][:12],
            "mapped_cells_count": ps2["summary_metrics"]["mapped_cells_count"],
            "approved_lc_kernel_ref_cells_total": ps2["summary_metrics"]["approved_lc_kernel_ref_cells_total"],
            "mapped_cells_pct": ps2["summary_metrics"]["mapped_cells_pct"],
            "expected_solid_check_cells": ps2["summary_metrics"]["expected_solid_check_cells"],
            "expected_outlined_check_cells": ps2["summary_metrics"]["expected_outlined_check_cells"],
            "deferred_cells_count": ps2["summary_metrics"]["deferred_cells_count"],
        },
        "pre_stage_3": ps3["summary_metrics"],
        "ps3_cells": ps3_cells_out,
        "ps3_rollups": ps3_rollups,
        "preapproved_cells": {
            f"{kid}.{mid}::{lck}": meta
            for (kid, mid, lck), meta in preapproved_cells.items()
        },
        "summary_metrics": {
            **ps1["summary_metrics"],
            "total_lc_bindings": total_lc_bindings,
            "single_binding_lcs": single_binding_lcs,
            "multi_binding_lcs": multi_binding_lcs,
            "multi_binding_obligations": multi_binding_obligations,
        },
        "kernels": kernels_out,
        "combinators": combs_out,
        "cv_examples": ps1["cv_examples"],
        "multi_edges": [
            {**e, "binding_count": lc_binding_counts[e["binding"]]}
            for e in ps1["multi_binding_edge_cases"]
        ],
        "std_all": {
            nid: {
                "nid": nid,
                "description": lcs[0] and nodes[nid]["description"],
                "grade": nodes[nid]["grade"],
                "binding_count": sum(x["binding_count"] for x in lcs),
                "lcs": lcs,
            }
            for nid, lcs in std_all_lcs.items()
        },
    }


def _inject_pre_stage_1_mode(html_doc: str, nodes: dict, plan: dict) -> str:
    """Wrap the existing 58-DNA HTML with the default Pre-Stage 1 MathKernels & CVCombinators view."""
    ps1_payload = _build_ps1_payload(nodes, plan)
    ps1_json = json.dumps(ps1_payload, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")

    ps1_css = """
  /* Pre-Stage 1 View Switcher & Theme Extensions */
  .top-tabs {
    position: sticky; top: 0; z-index: 65;
    background: rgba(15, 23, 42, 0.96); backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--border);
    padding: 9px 24px; margin: -22px -26px 18px;
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  }
  .tab-group { display: flex; gap: 7px; flex-wrap: wrap; align-items: center; }
  .tab-btn {
    background: #0b1220; color: #cbd5e1; border: 1px solid var(--border);
    border-radius: 7px; padding: 6px 12px; font-size: 12.5px; font-weight: 700; cursor: pointer;
  }
  .tab-btn:hover { border-color: var(--accent); color: #fff; }
  .tab-btn.active { background: #0f2942; color: #7dd3fc; border-color: #38bdf8; }
  .tab-btn-arch { color: #94a3b8; }
  .ps1-stat-pill {
    font-size: 11.5px; font-weight: 700; padding: 3px 10px; border-radius: 99px;
    background: rgba(16,185,129,0.16); color: #6ee7b7; border: 1px solid #10b981;
  }
  .approve-box-wrap.is-stale {
    background: rgba(245, 158, 11, 0.16) !important;
    border-color: #f59e0b !important;
    color: #fde68a !important;
  }
  .seg-stale {
    background: linear-gradient(180deg, #f59e0b, #b45309) !important;
  }
  .ps1-blank-pill {
    font-size: 10.5px; font-weight: 700; padding: 2px 8px; border-radius: 99px;
    background: rgba(245,158,11,0.16); color: #fcd34d; border: 1px solid #f59e0b;
    display: inline-block;
  }
  .ps1-multi-pill {
    font-size: 10px; font-weight: 800; padding: 1px 6px; border-radius: 99px;
    background: rgba(245,158,11,0.25); color: #fde68a; border: 1px solid #f59e0b;
    margin-left: 4px;
  }
  .ps1-dom-pill {
    background: #0b1220; color: #cbd5e1; border: 1px solid var(--border);
    border-radius: 99px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; cursor: pointer;
  }
  .ps1-dom-pill.active { background: #1e3a5f; color: #7dd3fc; border-color: #38bdf8; }
  .ps1-schema-sec { margin-top: 8px; padding-top: 7px; border-top: 1px dashed #263245; }
  .ps1-schema-lbl { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: #93c5fd; margin-bottom: 4px; }
  .ps1-sym-list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 3px; font-size: 11.5px; }
  .ps1-sym-list li { background: #0b1220; border: 1px solid #263245; border-radius: 5px; padding: 3px 7px; }
  .ps1-sym-list code { color: #7dd3fc; font-weight: 700; font-family: ui-monospace, Menlo, monospace; }
  .ps1-type-tag { color: #c4b5fd; font-family: ui-monospace, Menlo, monospace; font-size: 10.5px; margin-left: 4px; }
  .ps1-proof-tag { background: rgba(139,92,246,0.24); color: #ddd6fe; border: 1px solid #8b5cf6; border-radius: 4px; padding: 0 5px; font-size: 9.5px; font-weight: 700; margin-left: 4px; }
  .ps1-guard-tag { background: rgba(14,116,144,0.24); color: #67e8f9; border: 1px solid #06b6d4; border-radius: 4px; padding: 0 5px; font-size: 9.5px; font-weight: 700; margin-left: 4px; }
  .ps1-comb-card { background: #141e30; border: 1px solid #263245; border-radius: 8px; padding: 9px 11px; margin-bottom: 9px; }
  .ps1-comb-card:last-child { margin-bottom: 0; }
  .ps1-mode-subbox { background: #0b1220; border: 1px solid #263245; border-left: 3px solid #38bdf8; border-radius: 6px; padding: 8px 10px; margin-top: 8px; }
  .ps1-mode-subhead { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 4px; }
  .ps1-prompt-quote { font-size: 11.5px; color: #e2e8f0; background: #0b1220; border-left: 3px solid #a78bfa; padding: 5px 8px; border-radius: 0 5px 5px 0; margin: 5px 0; }
  .ps1-wiring-box { background: #0b1220; border: 1px solid #1e293b; border-radius: 6px; padding: 6px 8px; margin-top: 6px; font-size: 11px; }
  .ps1-slot-list { margin: 4px 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 3px; }
  .ps1-slot-list li { color: #cbd5e1; line-height: 1.35; }
  .ps1-slot-key { color: #c4b5fd; font-family: ui-monospace, Menlo, monospace; font-weight: 700; }
  .ps1-kind-tag { color: #94a3b8; font-family: ui-monospace, Menlo, monospace; font-size: 10px; margin-left: 3px; }
  .ps1-ext-tag { color: #fcd34d; font-family: ui-monospace, Menlo, monospace; font-size: 10px; margin-left: 4px; }
  .ps1-out-line { font-size: 11px; color: #94a3b8; margin: 4px 0 2px; line-height: 1.35; }
  .ps1-op-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 4px 0; }
  .ps1-sympy-pill {
    font-size: 10px; font-weight: 800; padding: 1px 7px; border-radius: 99px;
    background: rgba(16,185,129,0.20); color: #6ee7b7; border: 1px solid #10b981;
    font-family: ui-monospace, Menlo, monospace;
  }
  .ps1-exact-pill {
    font-size: 10px; font-weight: 800; padding: 1px 7px; border-radius: 99px;
    background: rgba(56,189,248,0.16); color: #7dd3fc; border: 1px solid #0284c7;
    font-family: ui-monospace, Menlo, monospace;
  }
  .ps1-op-call {
    font-family: ui-monospace, Menlo, monospace; font-size: 11px; color: #fde68a;
    background: #0f172a; border: 1px solid #334155; border-radius: 4px; padding: 1px 6px;
  }
  .ps1-xlink {
    display: inline-flex; align-items: center; gap: 4px; cursor: pointer;
    background: #0f2942; color: #7dd3fc; border: 1px solid #2563eb; border-radius: 5px;
    padding: 2px 7px; font-family: ui-monospace, Menlo, monospace; font-size: 11px; font-weight: 700; margin: 2px 4px 2px 0;
  }
  .ps1-xlink:hover { background: #1d4ed8; color: #fff; }
  .ps1-ts-box { background: #0b1220; border: 1px solid #263245; border-radius: 6px; padding: 7px 9px; margin-top: 6px; font-size: 11.5px; }
  .pa-solid {
    display: inline-flex; align-items: center; gap: 3px;
    font-size: 10px; font-weight: 800; padding: 1px 6px; border-radius: 99px;
    background: #10b981; color: #052e16; border: 1px solid #34d399; margin-left: 4px;
  }
  .pa-outlined {
    display: inline-flex; align-items: center; gap: 3px;
    font-size: 10px; font-weight: 800; padding: 1px 6px; border-radius: 99px;
    background: rgba(16,185,129,0.12); color: #6ee7b7; border: 1px solid #10b981; margin-left: 4px;
  }
  .pa-partial {
    display: inline-flex; align-items: center; gap: 3px;
    font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 99px;
    background: rgba(56,189,248,0.12); color: #7dd3fc; border: 1px dashed #38bdf8; margin-left: 4px;
  }
  .pa-ref-list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; font-size: 11px; }
  .pa-ref-list li { background: rgba(16,185,129,0.07); border: 1px solid rgba(16,185,129,0.32); border-radius: 5px; padding: 4px 7px; color: #cbd5e1; }
  mark.hl-dd {
    background: rgba(16, 185, 129, 0.28); color: #6ee7b7;
    padding: 0 4px; border-radius: 3px; font-weight: 700;
    box-shadow: 0 0 0 1px rgba(16, 185, 129, 0.58);
  }
  mark.hl-math {
    background: rgba(56, 189, 248, 0.28); color: #bae6fd;
    padding: 0 4px; border-radius: 3px; font-weight: 700;
    box-shadow: 0 0 0 1px rgba(56, 189, 248, 0.48);
  }
  .ps1-hl-legend {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    font-size: 11.5px; color: #94a3b8; margin-bottom: 8px;
    padding: 5px 9px; background: #0b1220; border: 1px solid #1e293b; border-radius: 6px;
  }
  /* Pre-Stage 3 Gold Highlights (KG-Inferred DDs) & LC CV-Input/DD Cards */
  .dd-chip-group.chip-gold {
    border-color: #eab308 !important;
    background: rgba(234, 179, 8, 0.16) !important;
    box-shadow: 0 0 0 1px rgba(234, 179, 8, 0.35);
  }
  .std-chip.chip-gold {
    color: #fde047 !important;
    background: rgba(234, 179, 8, 0.22) !important;
    border-color: #eab308 !important;
  }
  .std-chip.chip-gold:hover {
    background: rgba(234, 179, 8, 0.36) !important;
    color: #fef9c3 !important;
  }
  .std-box.std-gold {
    border: 2px solid #eab308 !important;
    background: rgba(234, 179, 8, 0.09) !important;
    box-shadow: 0 0 0 1px rgba(234, 179, 8, 0.28);
  }
  .std-box.std-green {
    border: 2px solid #10b981 !important;
    background: rgba(16, 185, 129, 0.08) !important;
    box-shadow: 0 0 0 1px rgba(16, 185, 129, 0.25);
  }
  .lc-card.lc-gold {
    border: 2px solid #eab308 !important;
    background: rgba(234, 179, 8, 0.08) !important;
    box-shadow: 0 0 0 1px rgba(234, 179, 8, 0.25);
  }
  .lc-card.lc-green {
    border: 2px solid #10b981 !important;
    background: rgba(16, 185, 129, 0.07) !important;
    box-shadow: 0 0 0 1px rgba(16, 185, 129, 0.22);
  }
  .ps3-gold-pill {
    display: inline-flex; align-items: center; gap: 3px;
    font-size: 10px; font-weight: 800; padding: 1px 7px; border-radius: 99px;
    background: rgba(234, 179, 8, 0.24); color: #fde047; border: 1px solid #eab308;
    margin-left: 4px;
  }
  .ps3-exp-pill {
    display: inline-flex; align-items: center; gap: 3px;
    font-size: 10px; font-weight: 700; padding: 1px 7px; border-radius: 99px;
    background: rgba(56, 189, 248, 0.16); color: #7dd3fc; border: 1px solid #0284c7;
    margin-left: 4px;
  }
  .ps3-leg-pill {
    display: inline-flex; align-items: center; gap: 3px;
    font-size: 10px; font-weight: 700; padding: 1px 7px; border-radius: 99px;
    background: rgba(16, 185, 129, 0.16); color: #6ee7b7; border: 1px solid #10b981;
    margin-left: 4px;
  }
  .ps3-dd-box {
    margin-top: 6px; padding: 7px 9px; border-radius: 6px;
    background: #0f172a; border: 1px solid #334155; font-size: 11px;
  }
  .ps3-dd-box.ps3-dd-gold {
    border-color: rgba(234, 179, 8, 0.65);
    background: rgba(234, 179, 8, 0.06);
  }
  .ps3-dd-table {
    width: 100%; border-collapse: collapse; margin-top: 5px; font-size: 11px;
    background: #0b1220; border: 1px solid #1e293b; border-radius: 5px; overflow: hidden;
  }
  .ps3-dd-table th {
    text-align: left; font-size: 9.5px; font-weight: 800; text-transform: uppercase;
    letter-spacing: .04em; color: #93c5fd; background: #111c30; padding: 4px 8px;
    border-bottom: 1px solid #1e293b;
  }
  .ps3-dd-table td {
    padding: 4px 8px; border-bottom: 1px solid #172338; vertical-align: top;
    font-family: ui-monospace, Menlo, monospace; font-size: 10.5px; color: #e2e8f0;
  }
  .ps3-dd-table tr:last-child td { border-bottom: none; }
  .ps3-sub-fields { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 2px; }
  .ps3-sub-fields li { color: #cbd5e1; font-size: 10.5px; }
  .ps3-sub-key { color: #93c5fd; font-weight: 700; }
  .ps3-slice-list { margin: 4px 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; }
  .ps3-slice-list li { background: #0b1220; border-left: 3px solid #10b981; padding: 4px 8px; border-radius: 0 4px 4px 0; color: #cbd5e1; font-size: 10.5px; line-height: 1.4; }
  #ps1ViewWrap { max-width: 1680px; }
  .ps1-split-grid {
    display: grid;
    grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.18fr);
    gap: 16px;
    align-items: start;
  }
  .ps1-split-col { min-width: 0; }
  .ps1-split-col > h2 { margin-top: 0; }
  @media (max-width: 1100px) {
    .ps1-split-grid { grid-template-columns: 1fr; }
  }
  .ps1-hidden { display: none !important; }
"""

    ps1_topbar_and_views = """
<div class="top-tabs">
  <div class="tab-group">
    <button type="button" class="tab-btn active" id="tabBtnPs1Kernels" onclick="switchTopTab('ps1_kernels')">Stage A: MathKernels &amp; Modes (45)</button>
    <button type="button" class="tab-btn" id="tabBtnPs1Combs" onclick="switchTopTab('ps1_combs')">Pure-Math CV Functions (12)</button>
    <button type="button" class="tab-btn" id="tabBtnPs1Multi" onclick="switchTopTab('ps1_multi')">Multi-Kernel / Mode Edge Cases</button>
    <button type="button" class="tab-btn tab-btn-arch" id="tabBtnLegacy" onclick="switchTopTab('legacy_dna')">Archived 58-DNA Baseline</button>
  </div>
  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
    <span class="ps3-gold-pill" id="ps3TopGoldPill" style="font-size:11px;padding:3px 10px;margin-left:0;">★ Gold = Inferred DDs (KG)</span>
    <span class="ps1-stat-pill" id="ps2TopPreAppPill">Stage A: Loading...</span>
    <span class="ps1-stat-pill" id="ps1TopReviewedCtr">Stage A Approved: 0 / 45 Kernels</span>
  </div>
</div>

<div id="ps1ViewWrap" class="wrap">
  <div id="ps1KernelsPane">
    <div id="ps1Hero" class="hero"></div>
    <div id="ps1Content"></div>
  </div>
  <div id="ps1CombsPane" class="ps1-hidden"></div>
  <div id="ps1MultiPane" class="ps1-hidden"></div>
</div>

<!-- Pre-Stage 1 Standard & LC Inspector Modal -->
<div id="ps1StdModal" class="modal-backdrop" style="z-index:105;" onclick="if(event.target===this) closePs1StdModal()">
  <div class="modal" style="max-width:920px;">
    <div class="modal-head">
      <div>
        <div id="ps1MCtx" class="subtitle"></div>
        <h2 id="ps1MTitle" style="margin:2px 0 0;border:none;padding:0;font-size:19px;"></h2>
      </div>
      <div class="modal-head-actions">
        <label id="ps1MRevLbl" class="modal-rev-lbl" title="Track whether you have reviewed this standard (persists across page refreshes)">
          <input type="checkbox" id="ps1MRevChk" autocomplete="off" onchange="togglePs1StdReviewed(PS1_MODAL_STATE.kid, PS1_MODAL_STATE.mid, PS1_MODAL_STATE.cid, PS1_MODAL_STATE.nid, this.checked)">
          Reviewed
        </label>
        <span id="ps1MPos" class="modal-pos"></span>
        <button type="button" id="ps1MPrevBtn" class="modal-nav-btn" onclick="stepPs1StdModal(-1)">◀ Prev</button>
        <button type="button" id="ps1MNextBtn" class="modal-nav-btn" onclick="stepPs1StdModal(1)">Next ▶</button>
        <button type="button" class="modal-close" onclick="closePs1StdModal()">✕ Close</button>
      </div>
    </div>
    <div id="ps1MBody" class="modal-body"></div>
  </div>
</div>

<div id="ps1ExModal" class="modal-backdrop" style="z-index:110;" onclick="if(event.target===this) closePs1Example()">
  <div class="modal" style="max-width:860px;">
    <div class="modal-head">
      <div>
        <div id="ps1ExCtx" class="subtitle"></div>
        <h2 id="ps1ExTitle" style="margin:2px 0 0;border:none;padding:0;font-size:18px;"></h2>
      </div>
      <div class="modal-head-actions"><button type="button" class="modal-close" onclick="closePs1Example()">✕ Close</button></div>
    </div>
    <div id="ps1ExBody" class="modal-body"></div>
  </div>
</div>

<div id="ps1Dock" class="dock">
  <div class="dock-left">
    <strong id="ps1DockTitle" style="color:#f8fafc;">Stage A Review</strong>
    <input id="ps1GlobalNote" class="dock-note" type="text" autocomplete="off" placeholder="Overall feedback on this kernel/tab..." oninput="savePs1GlobalNote(this.value)">
  </div>
  <div style="display:flex;align-items:center;gap:10px;">
    <span id="ps1Toast" class="toast">Copied! Paste into chat.</span>
    <button type="button" class="btn btn-primary" onclick="copyPs1Review()">Copy Stage A Notes for Chat</button>
  </div>
</div>
"""

    ps1_js = f"""
<script>
const PS1 = {ps1_json};
const PS1_REV_KEY = 'us_ps1_reviewed_v1';
const PS1_OK_KEY = 'us_ps1_ok_v1';
const PS1_LAST_KID_KEY = 'us_ps1_last_kid_v1';
const PS1_LEGACY_NOTES_KEY = 'us_ps1_notes_v1';
const PS1_DOM_LABELS = {{
  na: 'Number & Ops',
  alg_func: 'Algebra & Functions',
  geom: 'Geometry',
  data_prob: 'Data & Prob',
}};
let PS1_TAB = 'ps1_kernels';
function _resolveInitialPs1Kid() {{
  const fromHash = decodeURIComponent((location.hash || '').replace(/^#/, '').trim());
  if (fromHash && PS1.kernels.some(k => k.kernel_id === fromHash)) return fromHash;
  try {{
    const fromStorage = (localStorage.getItem(PS1_LAST_KID_KEY) || '').trim();
    if (fromStorage && PS1.kernels.some(k => k.kernel_id === fromStorage)) return fromStorage;
  }} catch (e) {{}}
  return PS1.kernels[0].kernel_id;
}}
let PS1_CURRENT_KID = _resolveInitialPs1Kid();
let PS1_DOM_FILTER = 'all';
let PS1_MULTI_FILTER = 'all';
let PS1_REV = {{}};
let PS1_OK = {{}};
// Text fix notes are session-only (in-memory) so refreshing the page clears all note fields.
let PS1_NOTES = {{ global: {{}}, items: {{}}, lcNotes: {{}} }};
try {{ PS1_REV = JSON.parse(localStorage.getItem(PS1_REV_KEY) || '{{}}') || {{}}; }} catch (e) {{}}
try {{ PS1_OK = JSON.parse(localStorage.getItem(PS1_OK_KEY) || '{{}}') || {{}}; }} catch (e) {{}}
// One-time migration: preserve previously saved OK checkbox states from us_ps1_notes_v1, then purge old saved text notes.
try {{
  const legacyParsed = JSON.parse(localStorage.getItem(PS1_LEGACY_NOTES_KEY) || 'null');
  if (legacyParsed && typeof legacyParsed === 'object' && legacyParsed.items) {{
    let migrated = false;
    Object.entries(legacyParsed.items).forEach(([k, v]) => {{
      if (v && typeof v.ok === 'boolean' && !(k in PS1_OK)) {{
        PS1_OK[k] = v.ok;
        migrated = true;
      }}
    }});
    if (migrated) localStorage.setItem(PS1_OK_KEY, JSON.stringify(PS1_OK));
  }}
  localStorage.removeItem(PS1_LEGACY_NOTES_KEY);
}} catch (e) {{}}

function ps1ExBtn(kid, mid, cid) {{
  const ex = (PS1.cv_examples || []).find(e => e.kernel === kid && e.mode === mid && e.combinator_id === cid);
  if (!ex) return '';
  return `<button type="button" class="ps1-xlink" onclick="openPs1Example('${{ps1Esc(ex.example_id)}}')">▶ Worked example</button>`;
}}
function ps1ExBtnForCvSection(kid, cid) {{
  const ex = (PS1.cv_examples || []).find(e => e.kernel === kid && e.combinator_id === cid);
  if (!ex) return '';
  return `<button type="button" class="ps1-xlink" style="margin-left:auto;" onclick="openPs1Example('${{ps1Esc(ex.example_id)}}')" title="Open SymPy-verified worked example (${{ps1Esc(ex.mode)}} · ${{ps1Esc(ex.binding)}})">▶ Worked example</button>`;
}}
function ps1ExBtnsForCv(cid) {{
  const list = (PS1.cv_examples || []).filter(e => e.combinator_id === cid);
  if (!list.length) return '';
  const sorted = [...list].sort((a, b) => (a.kernel === 'whole_add_sub' ? -1 : b.kernel === 'whole_add_sub' ? 1 : a.kernel.localeCompare(b.kernel)));
  const top = sorted.slice(0, 2).map(ex =>
    `<button type="button" class="ps1-xlink" onclick="openPs1Example('${{ps1Esc(ex.example_id)}}')">▶ ${{ps1Esc(ex.kernel)}}</button>`).join(' ');
  if (sorted.length <= 2) return top;
  const opts = sorted.map(ex => `<option value="${{ps1Esc(ex.example_id)}}">${{ps1Esc(ex.kernel)}} (${{ps1Esc(ex.mode)}})</option>`).join('');
  return `${{top}} <select class="ps1-xlink" style="padding:2px 6px;" onchange="if(this.value){{openPs1Example(this.value);this.value='';}}"><option value="">All ${{sorted.length}} kernels…</option>${{opts}}</select>`;
}}
function closePs1Example() {{ document.getElementById('ps1ExModal').classList.remove('open'); }}
function openPs1Example(id) {{
  const ex = PS1.cv_examples.find(e => e.example_id === id);
  if (!ex) return;
  const comb = PS1.combinators.find(c => c.combinator_id === ex.combinator_id) || {{}};
  const kern = PS1.kernels.find(k => k.kernel_id === ex.kernel);
  const mode = kern.modes.find(m => m.mode_id === ex.mode);
  const form = mode.forms.find(f => f.form_id === ex.form_id);
  const engCls = comb.engine === 'sympy' ? 'ps1-sympy-pill' : 'ps1-exact-pill';
  const rm = Object.entries(ex.role_map).map(([s, t]) => `<li><span class="ps1-slot-key">${{ps1Esc(s)}}</span> ← <code>${{ps1Esc(Array.isArray(t) ? '[' + t.join(', ') + ']' : t)}}</code></li>`).join('');
  const steps = ex.steps.map((st, i) => `<tr><td style="padding:5px 8px;color:#94a3b8;">${{i + 1}}</td><td style="padding:5px 8px;">${{ps1Esc(st.label)}}</td><td style="padding:5px 8px;"><code class="ps1-op-call">${{ps1Esc(st.shown)}}</code></td><td style="padding:5px 8px;"><strong>${{ps1Esc(st.result)}}</strong>${{st.check ? ' <span class="ps1-sympy-pill" title="' + ps1Esc(st.check.sympy) + ' → ' + ps1Esc(st.check.expected) + '">SymPy ✓</span>' : ''}}</td></tr>`).join('');
  document.getElementById('ps1ExCtx').textContent = `Worked example · ${{ex.kernel}}.${{ex.mode}} · form ${{ex.form_id}}`;
  document.getElementById('ps1ExTitle').innerHTML = `<span class="${{engCls}}">${{ps1Esc(comb.engine === 'sympy' ? 'SymPy' : 'Custom Exact')}}</span> <code>${{ps1Esc(ex.combinator_id)}}</code>`;
  document.getElementById('ps1ExBody').innerHTML = `
    <div class="std-box"><strong>Addresses LC</strong> <code>${{ps1Esc(ex.binding.slice(0, ex.binding.indexOf('::') + 10))}}</code>: ${{ps1Esc(ex.lc_description)}}${{ex.lc_medium_constraint ? ` <span class="sb-pill">medium: ${{ps1Esc(ex.lc_medium_constraint)}}</span>` : ''}}</div>
    <div class="sub-note" style="margin:6px 0;"><strong>Kernel form:</strong> <code class="math-form">${{ps1Esc(form.expr)}}</code> (${{ps1Esc(form.form_kind)}})</div>
    <div class="ps1-prompt-quote">${{ps1Esc(ex.headline)}}</div>
    <div class="ps1-schema-lbl" style="margin-top:8px;">role_map (from the real LC binding)</div>
    <ul class="ps1-slot-list">${{rm}}</ul>
    <div class="ps1-schema-lbl" style="margin-top:8px;">Worked steps (illustrative givens, not DD bounds)</div>
    <table class="vm-table" style="width:100%;border-collapse:collapse;font-size:12px;"><tbody>${{steps}}</tbody></table>
    <div class="sub-note" style="margin-top:8px;"><strong>Output:</strong> ${{ps1Esc(ex.output)}} · <span class="feas-chip">${{ps1Esc(ex.answer_contract)}}</span> <span class="meta-chip">${{ps1Esc(ex.required_answer_form)}}</span></div>
    <div class="sub-note" style="margin-top:4px;"><strong>Verification:</strong> ${{ps1Esc(ex.verification)}}</div>`;
  document.getElementById('ps1ExModal').classList.add('open');
}}

function ps1Esc(s) {{
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}}
function _savePs1Rev() {{ try {{ localStorage.setItem(PS1_REV_KEY, JSON.stringify(PS1_REV)); }} catch (e) {{}} }}
function _savePs1Ok() {{ try {{ localStorage.setItem(PS1_OK_KEY, JSON.stringify(PS1_OK)); }} catch (e) {{}} }}
function _getPs1ItemOk(key) {{ return (key in PS1_OK) ? !!PS1_OK[key] : true; }}
function _getPs1ItemNote(key) {{ return PS1_NOTES.items[key] || ''; }}

function updatePs1TopCounter() {{
  const nApp = PS1.kernels.filter(k => k.approval_state === 'APPROVED').length;
  const nStale = PS1.kernels.filter(k => k.approval_state === 'MODIFIED_SINCE_APPROVAL').length;
  const el = document.getElementById('ps1TopReviewedCtr');
  if (el) el.textContent = nStale
    ? `Stage A Approved: ${{nApp}} / ${{PS1.kernels.length}} Kernels · ↻ ${{nStale}} Modified`
    : `Stage A Approved: ${{nApp}} / ${{PS1.kernels.length}} Kernels`;
  const paEl = document.getElementById('ps2TopPreAppPill');
  if (paEl && PS1.pre_stage_3) {{
    const p3 = PS1.pre_stage_3;
    const t = p3.cell_indicator_tier_counts || {{}};
    const nSol = t.solid_check || 0;
    const nOut = t.outlined_check || 0;
    paEl.textContent = `✓ Pre-Approved: ${{nSol + nOut}} cells (${{nSol}} Solid + ${{nOut}} Outlined) · ${{p3.feasibility_witnesses_verified}}/${{p3.total_cells}} DD witnesses`;
    paEl.title = `Owner ruling 2026-12-27 applied: ${{p3.low_confidence_lcs_total}} low-confidence LCs kept NOT pre-approved (${{p3.cells_suppressed_by_lc_low_confidence_ruling}} sibling cells suppressed)`;
  }}
  const gEl = document.getElementById('ps3TopGoldPill');
  if (gEl && PS1.pre_stage_3) {{
    const p3 = PS1.pre_stage_3;
    const nGold = p3.gold_highlighted_cells_inferred || 0;
    const nGreen = p3.green_highlighted_cells_explicit || 0;
    gEl.textContent = `★ Gold (Inferred DDs): ${{nGold}} cells · Green (Explicit DDs): ${{nGreen}} cells`;
    gEl.title = 'Gold = inferred DDs (legacy inferred or KG-inferred). Green = explicit DDs from written standard/LC. Standard links are never colored by multi-kernel.';
  }}
}}

function switchTopTab(tab) {{
  PS1_TAB = tab;
  const map = {{
    ps1_kernels: 'tabBtnPs1Kernels',
    ps1_combs: 'tabBtnPs1Combs',
    ps1_multi: 'tabBtnPs1Multi',
    legacy_dna: 'tabBtnLegacy',
  }};
  Object.entries(map).forEach(([k, id]) => {{
    const btn = document.getElementById(id);
    if (btn) btn.classList.toggle('active', k === tab);
  }});
  const isLegacy = tab === 'legacy_dna';
  document.getElementById('ps1ViewWrap').classList.toggle('ps1-hidden', isLegacy);
  document.getElementById('ps1Dock').classList.toggle('ps1-hidden', isLegacy);
  const legacyWrap = document.getElementById('legacyWrap');
  const legacyDock = document.getElementById('legacyDock');
  if (legacyWrap) legacyWrap.classList.toggle('ps1-hidden', !isLegacy);
  if (legacyDock) legacyDock.classList.toggle('ps1-hidden', !isLegacy);

  if (!isLegacy) {{
    document.getElementById('ps1KernelsPane').classList.toggle('ps1-hidden', tab !== 'ps1_kernels');
    document.getElementById('ps1CombsPane').classList.toggle('ps1-hidden', tab !== 'ps1_combs');
    document.getElementById('ps1MultiPane').classList.toggle('ps1-hidden', tab !== 'ps1_multi');
    if (tab === 'ps1_kernels') renderPs1Kernel(PS1_CURRENT_KID);
    if (tab === 'ps1_combs') renderPs1Combs();
    if (tab === 'ps1_multi') renderPs1Multi();
    const gKey = tab === 'ps1_kernels' ? 'k:' + PS1_CURRENT_KID : tab;
    const gEl = document.getElementById('ps1GlobalNote');
    if (gEl) gEl.value = PS1_NOTES.global[gKey] || '';
    const dTitle = document.getElementById('ps1DockTitle');
    if (dTitle) dTitle.textContent = tab === 'ps1_kernels' ? `Kernel: ${{PS1_CURRENT_KID}}` : (tab === 'ps1_combs' ? `Pure-Math CV Functions (${{PS1.combinators.length}})` : 'Multi-Kernel/Mode Cohort');
  }}
}}

function savePs1GlobalNote(val) {{
  const gKey = PS1_TAB === 'ps1_kernels' ? 'k:' + PS1_CURRENT_KID : PS1_TAB;
  PS1_NOTES.global[gKey] = val;
}}
function savePs1ItemNote(key, val) {{
  if (val) PS1_NOTES.items[key] = val;
  else delete PS1_NOTES.items[key];
}}
function savePs1ItemOk(key, ok) {{
  PS1_OK[key] = !!ok;
  _savePs1Ok();
}}
function savePs1LcNote(key, val) {{
  if (val.trim()) PS1_NOTES.lcNotes[key] = val;
  else delete PS1_NOTES.lcNotes[key];
}}
function togglePs1KernelReviewed(kid, checked) {{
  if (checked) PS1_REV['k:' + kid] = true;
  else delete PS1_REV['k:' + kid];
  _savePs1Rev();
  updatePs1TopCounter();
  renderPs1Kernel(kid);
}}
function ps1StdRevKey(kid, mid, cid, nid) {{
  return `s:${{kid}}::${{mid || ''}}::${{cid || ''}}::${{nid}}`;
}}
function togglePs1StdReviewed(kid, mid, cid, nid, checked) {{
  if (!kid || !nid) return;
  const k = ps1StdRevKey(kid, mid, cid, nid);
  if (checked) PS1_REV[k] = true;
  else delete PS1_REV[k];
  _savePs1Rev();
  document.querySelectorAll(`.dd-chip-group[data-rev-key="${{CSS.escape(k)}}"]`).forEach(el => {{
    el.classList.toggle('dd-reviewed', checked);
    const inp = el.querySelector('input.dd-rev-chk');
    if (inp) inp.checked = checked;
  }});
  if (PS1_MODAL_STATE.open && PS1_MODAL_STATE.kid === kid && PS1_MODAL_STATE.mid === (mid || '') && PS1_MODAL_STATE.cid === (cid || '') && PS1_MODAL_STATE.nid === nid) {{
    const mChk = document.getElementById('ps1MRevChk');
    const mLbl = document.getElementById('ps1MRevLbl');
    if (mChk) mChk.checked = !!checked;
    if (mLbl) mLbl.classList.toggle('is-checked', !!checked);
  }}
}}
function setPs1DomFilter(dom) {{
  PS1_DOM_FILTER = dom;
  renderPs1Kernel(PS1_CURRENT_KID);
}}
function jumpToPs1Kernel(kid) {{
  closePs1StdModal();
  PS1_CURRENT_KID = kid;
  switchTopTab('ps1_kernels');
  window.scrollTo({{ top: 0, behavior: 'smooth' }});
}}

const PS1_APPROVAL_SYNC_MSG = {{}};

async function loadPs1LiveApprovals() {{
  if (location.protocol === 'file:') return;
  try {{
    const latest = {{}};
    let cursor = null;
    for (let page = 0; page < 20; page++) {{
      const q = cursor ? `?limit=100&cursor=${{encodeURIComponent(cursor)}}` : '?limit=100';
      const resp = await fetch(`./.herenow/data/{SITE_DATA_COLLECTION}${{q}}`);
      if (!resp.ok) return;
      const payload = await resp.json();
      for (const rec of (payload.records || [])) {{
        const d = rec.data || {{}};
        if (d.root_name && !(d.root_name in latest)) latest[d.root_name] = d;
      }}
      if (!payload.nextCursor) break;
      cursor = payload.nextCursor;
    }}
    const byId = Object.fromEntries(PS1.kernels.map(k => [k.kernel_id, k]));
    let changed = false;
    for (const [kid, rec] of Object.entries(latest)) {{
      const k = byId[kid];
      if (!k) continue;
      if (rec.approved && k.approval_state === 'PENDING') {{
        k.approval_state = 'APPROVED';
        PS1_APPROVAL_SYNC_MSG[kid] = '✓ Synced (here.now)';
        changed = true;
      }} else if (!rec.approved && k.approval_state !== 'PENDING') {{
        k.approval_state = 'PENDING';
        PS1_APPROVAL_SYNC_MSG[kid] = '';
        changed = true;
      }}
    }}
    if (changed && PS1_TAB === 'ps1_kernels') renderPs1Kernel(PS1_CURRENT_KID);
    else updatePs1TopCounter();
  }} catch (_) {{}}
}}

async function togglePs1KernelApproval(kid, checked) {{
  const k = PS1.kernels.find(x => x.kernel_id === kid);
  if (!k) return;
  if (location.protocol === 'file:') {{
    const cmd = checked
      ? `.venv/bin/python review/build_visualizer.py --approve ${{kid}}`
      : `.venv/bin/python review/build_visualizer.py --set-pending ${{kid}}`;
    PS1_APPROVAL_SYNC_MSG[kid] = `Local file mode — run: ${{cmd}}`;
    renderPs1Kernel(kid);
    return;
  }}
  const prevState = k.approval_state;
  k.approval_state = checked ? 'APPROVED' : 'PENDING';
  PS1_APPROVAL_SYNC_MSG[kid] = 'Saving to here.now...';
  renderPs1Kernel(kid);
  const gnote = (PS1_NOTES.global['k:' + kid] || '').trim().slice(0, 500);
  const body = {{ root_name: kid, approved: !!checked, toggled_at: new Date().toISOString() }};
  if (gnote) body.note = gnote;
  try {{
    const resp = await fetch(`./.herenow/data/{SITE_DATA_COLLECTION}`, {{
      method: 'POST',
      headers: {{
        'Content-Type': 'application/json',
        'Idempotency-Key': (crypto && crypto.randomUUID) ? crypto.randomUUID() : `${{kid}}-${{Date.now()}}`,
      }},
      body: JSON.stringify(body),
    }});
    if (!resp.ok) {{
      k.approval_state = prevState;
      PS1_APPROVAL_SYNC_MSG[kid] = `Save failed (${{resp.status}})`;
      renderPs1Kernel(kid);
      return;
    }}
    PS1_APPROVAL_SYNC_MSG[kid] = checked
      ? '✓ Saved to here.now — run --sync-approvals locally to stamp review_ledger.json'
      : 'Reset to PENDING on here.now — run --sync-approvals locally';
    renderPs1Kernel(kid);
  }} catch (err) {{
    k.approval_state = prevState;
    PS1_APPROVAL_SYNC_MSG[kid] = `Network error: ${{err.message || err}}`;
    renderPs1Kernel(kid);
  }}
}}

function renderPs1Kernel(kid) {{
  const kern = PS1.kernels.find(x => x.kernel_id === kid) || PS1.kernels[0];
  PS1_CURRENT_KID = kern.kernel_id;
  try {{ localStorage.setItem(PS1_LAST_KID_KEY, kern.kernel_id); }} catch (e) {{}}
  try {{
    const wantHash = '#' + encodeURIComponent(kern.kernel_id);
    if (location.hash !== wantHash) history.replaceState(null, '', wantHash);
  }} catch (e) {{}}
  updatePs1TopCounter();
  const sm = PS1.summary_metrics;
  const totalBindings = sm.total_lc_bindings;
  const appState = kern.approval_state || 'PENDING';
  const isApproved = appState === 'APPROVED';
  const isStale = appState === 'MODIFIED_SINCE_APPROVAL';
  const syncMsg = PS1_APPROVAL_SYNC_MSG[kern.kernel_id] || '';

  const barHtml = PS1.kernels.map(k => {{
    const isCur = k.kernel_id === kern.kernel_id;
    const st = k.approval_state || 'PENDING';
    const dimmed = PS1_DOM_FILTER !== 'all' && k.domain_group !== PS1_DOM_FILTER;
    const cls = isCur ? 'seg seg-active' : (st === 'APPROVED' ? 'seg seg-approved' : (st === 'MODIFIED_SINCE_APPROVAL' ? 'seg seg-stale' : 'seg'));
    const style = `width:${{(100 * k.binding_count / Math.max(1, totalBindings)).toFixed(4)}}%;${{dimmed ? 'opacity:0.28;' : ''}}`;
    const tip = `#${{k.rank}} ${{k.kernel_id}} [${{st}}] — ${{k.binding_count}} / ${{totalBindings}} LC bindings (${{k.modes.length}} modes) [${{PS1_DOM_LABELS[k.domain_group]}}]`;
    return `<button type="button" class="${{cls}}" style="${{style}}" title="${{ps1Esc(tip)}}" onclick="renderPs1Kernel('${{k.kernel_id}}')"></button>`;
  }}).join('');

  const filtered = PS1_DOM_FILTER === 'all' ? PS1.kernels : PS1.kernels.filter(k => k.domain_group === PS1_DOM_FILTER);
  const idx = PS1.kernels.findIndex(k => k.kernel_id === kern.kernel_id);
  const prevKid = PS1.kernels[Math.max(0, idx - 1)].kernel_id;
  const nextKid = PS1.kernels[Math.min(PS1.kernels.length - 1, idx + 1)].kernel_id;
  const optsHtml = filtered.map(k => {{
    const badge = k.approval_state === 'APPROVED' ? '✓ ' : (k.approval_state === 'MODIFIED_SINCE_APPROVAL' ? '↻ ' : '');
    return `<option value="${{k.kernel_id}}" ${{k.kernel_id === kern.kernel_id ? 'selected' : ''}}>${{badge}}#${{k.rank}} ${{k.kernel_id}} (${{k.binding_count}} bindings · ${{k.modes.length}}m · ${{PS1_DOM_LABELS[k.domain_group]}})</option>`;
  }}).join('');
  const domBtns = ['all', 'na', 'alg_func', 'geom', 'data_prob'].map(d =>
    `<button type="button" class="ps1-dom-pill${{PS1_DOM_FILTER === d ? ' active' : ''}}" onclick="setPs1DomFilter('${{d}}')">${{d === 'all' ? 'All (45)' : PS1_DOM_LABELS[d]}}</button>`
  ).join('');

  const approveWrapCls = isApproved ? 'approve-box-wrap is-approved' : (isStale ? 'approve-box-wrap is-stale' : 'approve-box-wrap');
  const approveLabelText = isApproved
    ? `✓ Approved (Stage A${{kern.approved_commit ? ' · ' + kern.approved_commit : ''}})`
    : (isStale
      ? `↻ Modified since approval${{kern.approved_commit ? ' (' + kern.approved_commit + ')' : ''}} — check to re-approve`
      : 'Approve Kernel (Stage A — saves to here.now Site Data)');

  document.getElementById('ps1Hero').innerHTML = `
    <div class="hero-head">
      <div>
        <div class="subtitle">STAGE A · STANDALONE us_specs_plan_v2 &nbsp;·&nbsp; <span class="detail-pill">${{ps1Esc(PS1_DOM_LABELS[kern.domain_group])}}</span> &nbsp;·&nbsp; <span class="ps3-gold-pill" style="margin-left:0;">★ Gold = Inferred DDs (KG)</span></div>
        <h1>#${{kern.rank}}. <code>${{ps1Esc(kern.kernel_id)}}</code> — ${{ps1Esc(kern.title)}}</h1>
        <div class="${{approveWrapCls}}">
          <label class="approve-label">
            <input type="checkbox" autocomplete="off" ${{isApproved ? 'checked' : ''}} onchange="togglePs1KernelApproval('${{kern.kernel_id}}', this.checked)">
            ${{ps1Esc(approveLabelText)}}
          </label>
          ${{syncMsg ? `<span class="approve-sync-msg">${{ps1Esc(syncMsg)}}</span>` : ''}}
        </div>
      </div>
      <div class="cov-inline"><span>${{kern.binding_count}} / ${{totalBindings}}</span> LC bindings &nbsp;·&nbsp; ${{kern.std_count}} stds &nbsp;·&nbsp; ${{kern.modes.length}} mode${{kern.modes.length === 1 ? '' : 's'}}</div>
    </div>
    <div class="dna-bar-wrap">
      <div class="dna-bar-label">
        <span>Click any segment across all 45 MathKernels (${{totalBindings}} total LC bindings = ${{sm.single_binding_lcs}} single + ${{sm.multi_binding_obligations}} from ${{sm.multi_binding_lcs}} multi-binding LCs · ${{sm.active_digital_lc_pairs}} active digital LC pairs · ${{sm.modes_count}} modes · ${{sm.combinators_count}} combinators)</span>
        <span style="display:flex;gap:5px;flex-wrap:wrap;">${{domBtns}}</span>
      </div>
      <div class="dna-bar">${{barHtml}}</div>
      <div class="nav-row">
        <button type="button" class="nav-btn" onclick="renderPs1Kernel('${{prevKid}}')">◀ Prev</button>
        <select class="dna-select" onchange="renderPs1Kernel(this.value)">${{optsHtml}}</select>
        <button type="button" class="nav-btn" onclick="renderPs1Kernel('${{nextKid}}')">Next ▶</button>
      </div>
    </div>
    <div class="dna-desc-card" style="margin:12px 0 0;background:#141e30;">
      <p class="dna-scope-lead" style="font-size:14px;">${{ps1Esc(kern.solver_summary)}}</p>
      <p class="dna-model-text" style="margin-bottom:8px;"><strong>Phase 2–3 Rationale:</strong> ${{ps1Esc(kern.learning_and_testability_rationale)}}</p>
      <div class="dna-meta-bar">
        <span class="meta-chip">grades: <strong>${{ps1Esc(kern.grades.join(' · '))}}</strong></span>
        ${{kern.pre_approved_count ? `<span class="pa-outlined" style="font-size:11px;padding:2px 8px;margin-left:0;">✓ Pre-approved: ${{kern.pre_approved_count}} / ${{kern.mode_cell_count}} mode cells</span>` : ''}}
        ${{kern.multi_count ? `<span class="ps1-multi-pill">${{kern.multi_count}} multi-kernel/mode LC${{kern.multi_count === 1 ? '' : 's'}}</span>` : ''}}
        ${{kern.proof_count ? `<span class="sb-pill">US-OD-06 proof: ${{kern.proof_count}}</span>` : ''}}
        ${{kern.tech_count ? `<span class="feas-chip">US-OD-05 tech widget: ${{kern.tech_count}}</span>` : ''}}
        ${{kern.fluency_count ? `<span class="cov-pill-ok" style="padding:1px 7px;font-size:11px;">US-OD-12 fluency: ${{kern.fluency_count}}</span>` : ''}}
      </div>
    </div>
  `;

  const modeRows = kern.modes.map(m => {{
    const fpHtml = m.symbols.free_params.map(s =>
      `<li><code>${{ps1Esc(s.name)}}</code><span class="ps1-type-tag">${{ps1Esc(s.math_type)}}</span> — ${{ps1Esc(s.description)}}</li>`
    ).join('');
    const dsHtml = m.symbols.derived_symbols.map(s =>
      `<li><code>${{ps1Esc(s.name)}}</code><span class="ps1-type-tag">${{ps1Esc(s.math_type)}}</span> = <code>${{ps1Esc(s.formula_or_rule)}}</code></li>`
    ).join('');
    const fmHtml = m.forms.map(f => {{
      const isSympy = f.form_kind === 'sympy_expr';
      const fBadge = isSympy
        ? `<span class="ps1-sympy-pill" style="margin-right:5px;">SymPy</span>`
        : `<span class="ps1-exact-pill" style="margin-right:5px;" title="object_type: ${{ps1Esc(f.object_type || '')}}">Typed Obj</span>`;
      return `<div style="margin:3px 0;">${{fBadge}}<code class="math-form" style="font-size:12px;margin:2px 0;">${{ps1Esc(f.expr)}}</code> <span class="sub-note">${{ps1Esc(f.description)}}</span></div>`;
    }}).join('');
    const prHtml = m.properties.map(p => `<span class="meta-chip" title="${{ps1Esc(p.description)}}"><strong>${{ps1Esc(p.name)}}</strong>: ${{ps1Esc(p.domain_values.join('|'))}}</span>`).join(' ');
    const stHtml = m.step_trace.map(st =>
      `<li><span class="${{st.role === 'proof_or_derivation_step' ? 'ps1-proof-tag' : 'ps1-guard-tag'}}">${{ps1Esc(st.role === 'proof_or_derivation_step' ? 'PROOF STEP' : 'PASS A GUARD')}}</span> <code>${{ps1Esc(st.step_id)}}</code>: ${{ps1Esc(st.expr_or_invariant)}}</li>`
    ).join('');
    const mcHtml = m.misconceptions_contract.map(mc => `<li><code>${{ps1Esc(mc.id)}}</code>: ${{ps1Esc(mc.erroneous_expr_or_rule)}} — ${{ps1Esc(mc.description)}}</li>`).join('');
    const legRefsHtml = (m.legacy_refs && m.legacy_refs.length)
      ? `<div class="ps1-schema-sec"><div class="ps1-schema-lbl">Legacy Pre-Approved Mapping (${{m.pre_approved_count}} / ${{m.lc_count}} LCs)</div><ul class="pa-ref-list">`
        + m.legacy_refs.map(lr => {{
          const smapStr = Object.entries(lr.symbol_map || {{}}).map(([s, d]) => `${{s}}→${{d}}`).join(', ');
          const tCls = lr.tier === 'solid' ? 'pa-solid' : 'pa-outlined';
          const tLbl = lr.tier === 'solid' ? '✓ Solid' : '✓ Outlined';
          return `<li><span class="${{tCls}}" style="margin-left:0;margin-right:5px;">${{tLbl}} · ${{lr.confidence_pct}}%</span><code>${{ps1Esc(lr.root)}}.${{ps1Esc(lr.symbolic_form)}}</code> (${{lr.covered_cell_count}} LC${{lr.covered_cell_count === 1 ? '' : 's'}})<br><span class="sub-note">symbol_map: <code>${{ps1Esc(smapStr)}}</code></span></li>`;
        }}).join('')
        + `</ul></div>`
      : '';

    return `<tr>
      <td class="col-form" style="width:100%;border-right:none;">
        <div class="stack-head">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <code class="bound-code" style="color:#7dd3fc;">${{ps1Esc(m.mode_id)}}</code>
            <span class="meta-chip" style="margin-top:0;">${{m.std_chips.length}} stds · ${{m.binding_count}} LC bindings</span>
            ${{m.pre_approved_count ? `<span class="pa-outlined" style="margin-left:0;">✓ ${{m.pre_approved_count}}/${{m.lc_count}} pre-approved</span>` : ''}}
            <span class="ps3-leg-pill" style="margin-left:0;">Typed DDs + Witnesses</span>
          </div>
        </div>
        <div style="font-weight:700;color:#f8fafc;margin-top:4px;">${{ps1Esc(m.label)}}</div>
        <div class="sub-note" style="margin-bottom:6px;">${{ps1Esc(m.pedagogical_focus)}}</div>
        ${{legRefsHtml}}
        <div class="ps1-schema-sec"><div class="ps1-schema-lbl">Canonical Forms</div>${{fmHtml}}</div>
        <div class="ps1-schema-sec"><div class="ps1-schema-lbl">Free Params (${{m.symbols.free_params.length}}) &amp; Derived Symbols (${{m.symbols.derived_symbols.length}})</div>
          <ul class="ps1-sym-list">${{fpHtml}}${{dsHtml}}</ul>
        </div>
        <div class="ps1-schema-sec"><div class="ps1-schema-lbl">Properties (Finite Predicate AST)</div><div>${{prHtml}}</div></div>
        <div class="ps1-schema-sec"><div class="ps1-schema-lbl">Step Trace &amp; Misconception Hooks</div>
          <ul class="ps1-sym-list">${{stHtml}}${{mcHtml}}</ul>
        </div>
      </td>
    </tr>`;
  }}).join('');

  // Deduplicate CV categories across the kernel so each combinator appears ONCE, organized by kernel mode
  const cvGroupMap = new Map();
  kern.modes.forEach(m => {{
    (m.bound_combinators || []).forEach(bc => {{
      if (!cvGroupMap.has(bc.combinator_id)) {{
        cvGroupMap.set(bc.combinator_id, {{
          combinator_id: bc.combinator_id,
          engine: bc.engine,
          category: bc.category,
          arity: bc.arity,
          projection_output: bc.projection_output,
          total_lc_count: 0,
          contracts: new Set(),
          forms: new Set(),
          by_mode: [],
        }});
      }}
      const grp = cvGroupMap.get(bc.combinator_id);
      grp.total_lc_count += bc.lc_count || 0;
      (bc.contracts || []).forEach(a => grp.contracts.add(a));
      (bc.forms || []).forEach(a => grp.forms.add(a));
      grp.by_mode.push({{ mode: m, bc }});
    }});
  }});
  const cvGroups = Array.from(cvGroupMap.values()).sort((a, b) => a.combinator_id.localeCompare(b.combinator_id));

  const cvRows = cvGroups.map(grp => {{
    const cvKey = `kc:${{kern.kernel_id}}.${{grp.combinator_id}}`;
    const cvNote = _getPs1ItemNote(cvKey);
    const engCls = grp.engine === 'sympy' ? 'ps1-sympy-pill' : 'ps1-exact-pill';
    const engTxt = grp.engine === 'sympy' ? 'SymPy' : 'Custom Exact';
    const acPills = Array.from(grp.contracts).sort().map(a => `<span class="feas-chip" style="margin:2px 3px 0 0;">${{ps1Esc(a)}}</span>`).join('');
    const afPills = Array.from(grp.forms).sort().map(a => `<span class="meta-chip" style="margin:2px 3px 0 0;">${{ps1Esc(a)}}</span>`).join('');

    const modeBlocksHtml = grp.by_mode.map(({{ mode: m, bc }}) => {{
      const cChips = (bc.std_chips || []).map(c => {{
        const revKey = ps1StdRevKey(kern.kernel_id, m.mode_id, bc.combinator_id, c.nid);
        const sRev = !!PS1_REV[revKey];
        const cls = c.has_inferred_dd ? 'chip-gold' : 'chip-exp';
        const ddTip = c.has_inferred_dd
          ? ' · ★ Gold: ≥1 relevant LC has inferred DD bounds/slices'
          : ' · ✓ Green: all relevant LCs have explicit DD bounds/slices';
        const uCnt = c.uniq_lc_count || c.lc_count;
        let paBadge = '';
        if (c.pa_status === 'solid') {{
          paBadge = `<span class="pa-solid" title="All ${{uCnt}} LC(s) of ${{ps1Esc(c.nid)}} in this mode/CV are pre-approved (Solid ✓)">✓</span>`;
        }} else if (c.pa_status === 'outlined') {{
          paBadge = `<span class="pa-outlined" title="All ${{uCnt}} LC(s) of ${{ps1Esc(c.nid)}} in this mode/CV are pre-approved (Outlined ✓)">✓</span>`;
        }} else if (c.pa_status === 'partial') {{
          paBadge = `<span class="pa-partial" title="${{c.pa_count}} of ${{uCnt}} LC(s) of ${{ps1Esc(c.nid)}} in this mode/CV are pre-approved">${{c.pa_count}}/${{uCnt}} ✓</span>`;
        }}
        const cntTip = uCnt === c.lc_count
          ? `${{uCnt}} LC binding${{uCnt === 1 ? '' : 's'}}`
          : `${{uCnt}} LC${{uCnt === 1 ? '' : 's'}} (${{c.lc_count}} task shapes)`;
        return `<span class="dd-chip-group ${{cls}}${{sRev ? ' dd-reviewed' : ''}}" data-rev-key="${{ps1Esc(revKey)}}">`
          + `<label class="dd-rev-wrap" title="Mark ${{ps1Esc(c.nid)}} reviewed"><input type="checkbox" autocomplete="off" class="dd-rev-chk" ${{sRev ? 'checked' : ''}} onchange="togglePs1StdReviewed('${{kern.kernel_id}}','${{m.mode_id}}','${{bc.combinator_id}}','${{c.nid}}',this.checked)"></label>`
          + `<button type="button" class="std-chip ${{cls}}" title="${{ps1Esc(c.nid)}} (${{cntTip}}${{ddTip}})" data-nid="${{ps1Esc(c.nid)}}" data-kid="${{ps1Esc(kern.kernel_id)}}" data-mid="${{ps1Esc(m.mode_id)}}" data-cid="${{ps1Esc(bc.combinator_id)}}" onclick="openPs1StdModal(this)">${{ps1Esc(c.nid)}} <span class="chip-cnt">(${{uCnt}})</span>${{paBadge}}${{c.has_multi ? '<span class="ps1-multi-pill">multi</span>' : ''}}</button>`
          + `</span>`;
      }}).join(' ');
      const fgHtml = `<div class="chip-wrap" style="margin-top:6px;">${{cChips}}</div>`;
      const wirings = bc.wirings || [];
      const targetList = [];
      const dagModes = [];
      const partnerMap = new Map();
      wirings.forEach(w => {{
        (w.slots || []).forEach(sl => {{
          if ((sl.slot === 'target' || sl.slot === 'predicate_target' || sl.slot === 'sequence_target' || sl.slot === 'feature_target' || sl.slot === 'solution_space' || sl.slot === 'estimate_target') && sl.name && !targetList.includes(sl.name)) {{
            targetList.push(sl.name);
          }}
        }});
        if (w.dag_mode && !dagModes.includes(w.dag_mode)) dagModes.push(w.dag_mode);
        (w.partners || []).forEach(pt => {{
          const pk = `${{pt.kernel}}::${{pt.mode}}`;
          if (!partnerMap.has(pk)) partnerMap.set(pk, {{ ...pt, comp: w.composition }});
        }});
      }});
      const targetsHtml = targetList.length
        ? `<div class="sub-note" style="margin-top:4px;"><strong>Targets:</strong> ${{targetList.map(t => `<code>${{ps1Esc(t)}}</code>`).join(' · ')}}</div>`
        : '';
      const dagHtml = dagModes.length
        ? `<div class="sub-note" style="margin-top:4px;"><strong>DAG modes:</strong> ${{dagModes.map(d => `<span class="meta-chip" style="margin-top:0;">${{ps1Esc(d)}}</span>`).join(' ')}}</div>`
        : '';
      const partnersHtml = partnerMap.size
        ? `<div style="margin-top:5px;"><span class="sub-note"><strong>Composes / pairs with:</strong></span> ${{Array.from(partnerMap.values()).map(pt => `<button type="button" class="ps1-xlink" onclick="jumpToPs1Kernel('${{pt.kernel}}')">${{ps1Esc(pt.kernel)}}[${{ps1Esc(pt.mode)}}]</button>`).join(' ')}}</div>`
        : '';
      return `<div class="ps1-mode-subbox">
        <div class="ps1-mode-subhead">
          <code class="bound-code" style="color:#7dd3fc;">${{ps1Esc(m.mode_id)}}</code>
          <span class="sub-note" style="color:#e2e8f0;font-weight:600;">${{ps1Esc(m.label)}}</span>
          <span class="meta-chip" style="margin-top:0;">${{bc.lc_count}} LC binding${{bc.lc_count === 1 ? '' : 's'}}</span>
        </div>
        ${{targetsHtml}}${{dagHtml}}${{partnersHtml}}
        ${{fgHtml}}
      </div>`;
    }}).join('');

    return `<tr>
      <td class="col-bounds" style="width:78%;">
        <div class="stack-head">
          <span class="${{engCls}}">${{engTxt}}</span>
          <code class="var-code">${{ps1Esc(grp.combinator_id)}}</code>
          <span class="detail-pill" style="margin:0;">${{ps1Esc(grp.category)}}</span>
          <span class="meta-chip" style="margin-top:0;">${{grp.total_lc_count}} LC binding${{grp.total_lc_count === 1 ? '' : 's'}} · ${{grp.by_mode.length}} mode${{grp.by_mode.length === 1 ? '' : 's'}} · ${{ps1Esc(grp.arity)}}</span>
          ${{ps1ExBtnForCvSection(kern.kernel_id, grp.combinator_id)}}
        </div>
        <div class="ps1-out-line"><strong>Produces:</strong> ${{ps1Esc(grp.projection_output)}}</div>
        <div style="margin-top:4px;">${{acPills}} ${{afPills}}</div>
        ${{modeBlocksHtml}}
      </td>
      <td class="col-act" style="width:22%;"><div class="act-cell-fill">
        <textarea class="note-area" autocomplete="off" placeholder="Notes on ${{ps1Esc(grp.combinator_id)}}..." oninput="savePs1ItemNote('${{cvKey}}', this.value)">${{ps1Esc(cvNote)}}</textarea>
      </div></td>
    </tr>`;
  }}).join('');

  document.getElementById('ps1Content').innerHTML = `
    <div class="ps1-split-grid">
      <div class="ps1-split-col">
        <h2>Kernel Modes · Solver Schemas (${{kern.modes.length}} mode${{kern.modes.length === 1 ? '' : 's'}})</h2>
        <div class="card-table-wrap">
          <table class="data-table">
            <thead><tr><th style="width:100%;">Kernel Mode · Solver Schema (Typed DDs)</th></tr></thead>
            <tbody>${{modeRows}}</tbody>
          </table>
        </div>
      </div>
      <div class="ps1-split-col">
        <h2>Bound CV Categories (${{cvGroups.length}} unique CV${{cvGroups.length === 1 ? '' : 's'}}, organized by Kernel Mode)</h2>
        <div class="card-table-wrap">
          <table class="data-table">
            <thead><tr><th style="width:78%;">CV Category · Organized by Kernel Mode &amp; Standards (Gold = KG-Inferred DD)</th><th style="width:22%;">Notes</th></tr></thead>
            <tbody>${{cvRows || '<tr><td colspan="2" class="muted-tag" style="padding:14px;">No combinators bound</td></tr>'}}</tbody>
          </table>
        </div>
      </div>
    </div>
  `;
  const gEl = document.getElementById('ps1GlobalNote');
  if (gEl) gEl.value = PS1_NOTES.global['k:' + kern.kernel_id] || '';
  const dTitle = document.getElementById('ps1DockTitle');
  if (dTitle) dTitle.textContent = `Kernel: ${{kern.kernel_id}}`;
}}

function renderPs1Combs() {{
  const rows = PS1.combinators.map(c => {{
    const key = `comb:${{c.combinator_id}}`;
    const note = _getPs1ItemNote(key);
    const stdChips = c.std_chips.map(sc =>
      `<button type="button" class="std-chip chip-exp" data-nid="${{ps1Esc(sc.nid)}}" data-kid="" data-mid="" data-cid="${{ps1Esc(c.combinator_id)}}" onclick="openPs1StdModal(this)">${{ps1Esc(sc.nid)}} <span class="chip-cnt">(${{sc.lc_count}})</span></button>`
    ).join(' ');
    const engCls = c.engine === 'sympy' ? 'ps1-sympy-pill' : 'ps1-exact-pill';
    const engTxt = c.engine === 'sympy' ? 'SymPy' : 'Custom Exact';
    const optHtml = (c.optional_slots && c.optional_slots.length)
      ? ` &nbsp;·&nbsp; <strong>Optional:</strong> <code>${{ps1Esc(c.optional_slots.join(', '))}}</code>`
      : '';
    return `<tr>
      <td class="col-vars" style="width:28%;">
        <div style="margin-bottom:4px;"><span class="${{engCls}}">${{engTxt}}</span></div>
        <code class="var-code">${{ps1Esc(c.combinator_id)}}</code>
        <div style="margin-top:5px;"><span class="detail-pill">${{ps1Esc(c.category)}}</span> <span class="meta-chip" style="margin-top:0;">${{ps1Esc(c.arity)}}</span></div>
        <div class="sub-note" style="margin-top:6px;">Used in <strong>${{c.kernel_count}}</strong> kernels · <strong>${{c.std_count}}</strong> stds · <strong>${{c.binding_count}}</strong> LC bindings (${{c.lc_count}} unique LCs)</div>
        <div style="margin-top:6px;">${{ps1ExBtnsForCv(c.combinator_id)}}</div>
      </td>
      <td class="col-cv-body" style="width:54%;">
        <div class="ps1-op-row"><code class="ps1-op-call">${{ps1Esc(c.signature || '')}}</code></div>
        <div class="ps1-prompt-quote">“${{ps1Esc(c.sample_prompt_shape)}}”</div>
        <div class="sub-note"><strong>Required Slots:</strong> <code>${{ps1Esc(c.input_interface.join(', '))}}</code>${{optHtml}} → ${{ps1Esc(c.projection_output)}}</div>
        <div class="sub-note" style="margin-top:4px;"><strong>Rationale:</strong> ${{ps1Esc(c.learning_and_testability_rationale)}}</div>
        <div style="margin-top:6px;">${{c.compatible_answer_contracts.map(a => `<span class="feas-chip" style="margin:2px 3px 0 0;">${{ps1Esc(a)}}</span>`).join('')}}</div>
        <div class="chip-wrap" style="margin-top:8px;">${{stdChips}}</div>
      </td>
      <td class="col-act" style="width:18%;"><div class="act-cell-fill">
        <textarea class="note-area" autocomplete="off" placeholder="Notes on ${{ps1Esc(c.combinator_id)}}..." oninput="savePs1ItemNote('${{key}}', this.value)">${{ps1Esc(note)}}</textarea>
      </div></td>
    </tr>`;
  }}).join('');
  const sm = PS1.summary_metrics;
  document.getElementById('ps1CombsPane').innerHTML = `
    <div class="hero">
      <h1>Pure-Math CV Functions Catalog (${{PS1.combinators.length}} functions: ${{sm.sympy_combinators_count}} SymPy · ${{sm.custom_combinators_count}} Custom Exact)</h1>
      <div class="subtitle">Ruling R-H (§1.1): Zero Stage B visual/interactive CVs in Stage A (preserved via lc_medium_constraint). Zero kernel_id or lc_uuid branches (verified by check_3_combinators_schema).</div>
    </div>
    <div class="card-table-wrap"><table class="data-table">
      <thead><tr><th style="width:28%;">Combinator &amp; Usage</th><th style="width:54%;">1-Line Prompt Shape · Interface · Contracts</th><th style="width:18%;">Notes</th></tr></thead>
      <tbody>${{rows}}</tbody>
    </table></div>
  `;
}}

function setPs1MultiFilter(f) {{
  PS1_MULTI_FILTER = f;
  renderPs1Multi();
}}

function renderPs1Multi() {{
  const all = PS1.multi_edges;
  const filtered = PS1_MULTI_FILTER === 'all' ? all : all.filter(e =>
    e.multi_kind === PS1_MULTI_FILTER || (e.composition_kinds || []).includes(PS1_MULTI_FILTER)
  );
  const fBtns = ['all', 'multi-kernel', 'multi-mode', 'compose', 'alternatives'].map(f =>
    `<button type="button" class="ps1-dom-pill${{PS1_MULTI_FILTER === f ? ' active' : ''}}" onclick="setPs1MultiFilter('${{f}}')">${{f}}</button>`
  ).join(' ');
  const rows = filtered.map(e => {{
    const key = `multi:${{e.binding}}`;
    const note = _getPs1ItemNote(key);
    const kChips = e.kernel_modes.map(km =>
      `<button type="button" class="ps1-xlink" onclick="jumpToPs1Kernel('${{km.kernel}}')">${{ps1Esc(km.kernel)}}[${{ps1Esc(km.mode)}}]</button>`
    ).join(' ');
    return `<tr>
      <td class="col-vars" style="width:24%;">
        <button type="button" class="std-chip chip-inf" data-nid="${{ps1Esc(e.standard)}}" data-kid="" data-mid="" data-cid="" onclick="openPs1StdModal(this)">${{ps1Esc(e.standard)}} :: ${{ps1Esc(e.lc_uuid.slice(0, 8))}}</button>
        <div style="margin-top:5px;"><span class="ps1-multi-pill" style="margin-left:0;">${{e.binding_count}} LC bindings</span> <span class="ps1-multi-pill" style="margin-left:0;">${{ps1Esc(e.multi_kind)}}</span> <span class="meta-chip">${{ps1Esc(e.composition_kinds.join(', '))}}</span></div>
      </td>
      <td class="col-cv-body" style="width:58%;">
        <div style="color:#f8fafc;font-size:13px;margin-bottom:5px;">${{ps1Esc(e.lc_description)}}</div>
        <div style="margin-bottom:5px;">${{kChips}}</div>
        <div class="sub-note"><strong>Combinators:</strong> <code>${{ps1Esc(e.combinator_ids.join(', '))}}</code></div>
        <div class="sub-note"><strong>Rationale:</strong> ${{ps1Esc(e.rationale)}}</div>
      </td>
      <td class="col-act" style="width:18%;"><div class="act-cell-fill">
        <textarea class="note-area" autocomplete="off" placeholder="Notes on edge case..." oninput="savePs1ItemNote('${{key}}', this.value)">${{ps1Esc(note)}}</textarea>
      </div></td>
    </tr>`;
  }}).join('');
  document.getElementById('ps1MultiPane').innerHTML = `
    <div class="hero">
      <div class="hero-head">
        <div>
          <h1>Multi-Kernel / Multi-Mode LC Edge Cases (R-D Cohort)</h1>
          <div class="subtitle">${{all.length}} LCs bind to &gt;1 distinct (kernel, mode) pair. Click any kernel[mode] chip to cross-link directly to that kernel.</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">${{fBtns}}</div>
      </div>
    </div>
    <div class="card-table-wrap"><table class="data-table">
      <thead><tr><th style="width:24%;">Standard :: LC</th><th style="width:58%;">LC Wording · Cross-Linked Kernels/Modes · Rationale</th><th style="width:18%;">Notes</th></tr></thead>
      <tbody>${{rows || '<tr><td colspan="3" class="muted-tag" style="padding:14px;">No edge cases match this filter.</td></tr>'}}</tbody>
    </table></div>
  `;
}}

const PS1_MODAL_STATE = {{ open: false, list: [], idx: -1, kid: '', mid: '', cid: '', nid: '' }};
function openPs1StdModal(btn) {{
  const scope = btn.closest('.card-table-wrap') || document;
  const list = Array.from(scope.querySelectorAll('button.std-chip[data-nid]'));
  const idx = Math.max(0, list.indexOf(btn));
  PS1_MODAL_STATE.list = list;
  PS1_MODAL_STATE.idx = idx;
  renderPs1StdModalAt(idx);
}}
function stepPs1StdModal(delta) {{
  if (!PS1_MODAL_STATE.open) return;
  const next = PS1_MODAL_STATE.idx + delta;
  if (next < 0 || next >= PS1_MODAL_STATE.list.length) return;
  PS1_MODAL_STATE.idx = next;
  renderPs1StdModalAt(next);
}}
function closePs1StdModal() {{
  PS1_MODAL_STATE.open = false;
  document.getElementById('ps1StdModal').classList.remove('open');
}}
const PS1_DD_REGEX = /(?:\\bwithin\\s+[0-9,]+(?:\\s+and\\s+[0-9,]+)?\\b|\\bup\\s+to\\s+(?:three|four|five|3|4|5)\\s+categories\\b|\\bup\\s+to\\s+(?:[0-9,]+|three|four|five|ten|twenty|hundred)\\b|\\bfrom\\s+[0-9,]+\\s+to\\s+[0-9,]+\\b|\\bbetween\\s+[0-9,]+\\s+and\\s+[0-9,]+\\b|\\b(?:at\\s+least|at\\s+most|less\\s+than|greater\\s+than|equal\\s+to)\\s+[0-9,/]+\\b|\\bdenominators?\\s+(?:(?:of|to)\\s+)?(?:[0-9]+(?:\\s*,\\s*[0-9]+)*(?:\\s*,?\\s*and\\s+[0-9]+)?|10\\s+and\\s+100)\\b|\\b(?:one|two|three|four|five|multi|1|2|3|4)-?digit\\b|\\b(?:one|two|multi)-?step\\b|\\bmultiples?\\s+of\\s+(?:10|100|1,?000|[0-9]+)\\b|\\b(?:nearest\\s+(?:10\\s+or\\s+100|10|100|whole\\s+unit|half|fourth|quarter|eighth|tenth|hundredth|five\\s+minutes|minute|hour)(?:\\s+of\\s+an?\\s+\\w+)?)\\b|\\b(?:hours?\\s+and\\s+half-hours?|whole-number\\s+degrees|360\\s+degrees|180\\s+degrees|90\\s+degrees)\\b|\\b(?:halves|thirds|fourths|quarters|sixths|eighths|tenths|hundredths|thousandths)\\b|\\b(?:1\\/2|1\\/3|1\\/4|1\\/8|1\\/10|1\\/100|a\\/b|p\\/q|a\\s*<\\s*b|a\\s*>\\s*b)\\b|\\b(?:whole\\s+numbers?|natural\\s+numbers?|integers?|rational\\s+numbers?|irrational\\s+numbers?|real\\s+numbers?|complex\\s+numbers?|unit\\s+fractions?|mixed\\s+numbers?|improper\\s+fractions?|proper\\s+fractions?|positive\\s+and\\s+negative|negative\\s+numbers?|non-?negative|decimals?|fractions?\\s+with\\s+(?:like|unlike|the\\s+same)\\s+denominators?|same\\s+denominators?|unlike\\s+denominators?|same\\s+units?|different\\s+units?|fractional\\s+(?:side\\s+lengths?|edge\\s+lengths?)|whole-?number\\s+(?:exponents?|quotients?|side\\s+lengths?)|leading\\s+coefficient\\s+(?:of\\s+1|other\\s+than\\s+1)|non-?overlapping|first\\s+quadrant|all\\s+four\\s+quadrants|two\\s+variables?|one\\s+variable|three\\s+whole\\s+numbers|four\\s+two-digit\\s+numbers|by\\s+2s|by\\s+5s|by\\s+10s|by\\s+100s|specified\\s+interval|in\\s+all\\s+positions)\\b)/gi;

const PS1_CV_TERMS = {{
  'sympy.solve_for': ['solve', 'find', 'compute', 'evaluate', 'calculate', 'determine', 'unknown', 'missing', 'add', 'addition', 'subtract', 'subtraction', 'multiply', 'multiplication', 'divide', 'division', 'sum', 'difference', 'product', 'quotient', 'remainder', 'area', 'perimeter', 'volume', 'surface area', 'unit rate', 'average rate of change', 'slope', 'intercept', 'probability', 'mean', 'median', 'interquartile range', 'mean absolute deviation', 'distance', 'length', 'measure', 'total'],
  'sympy.solveset_domain': ['solve', 'solution', 'solutions', 'inequality', 'inequalities', 'system', 'systems', 'zeros', 'roots', 'extraneous', 'no solution', 'infinitely many', 'one solution', 'interval', 'domain', 'range', 'quadratic formula', 'completing the square'],
  'sympy.factor': ['factor', 'factored form', 'factoring', 'difference of squares', 'trinomial', 'completing the square', 'vertex form', 'distributive property', 'greatest common factor'],
  'sympy.simplify_or_convert': ['equivalent', 'convert', 'conversion', 'conversions', 'rewrite', 'simplify', 'expand', 'distributive property', 'binomial theorem', 'express', 'scientific notation', 'rational exponents', 'radicals', 'expanded form', 'standard form', 'word form', 'unit', 'units'],
  'sympy.equiv_model': ['write an equation', 'write an expression', 'write', 'create', 'represent', 'model', 'equation', 'equations', 'expression', 'expressions', 'inequality', 'inequalities', 'formula', 'function', 'graph'],
  'sympy.compose_eval': ['multi-step', 'two-step', 'decompose', 'decomposing', 'composed of', 'combined', 'total', 'using information presented'],
  'custom.order_or_generate_sequence': ['count', 'skip-count', 'order', 'ordering', 'sequence', 'sequences', 'pattern', 'patterns', 'recursive', 'explicit', 'arithmetic', 'geometric', 'factor pairs', 'multiples', 'read', 'write numerals'],
  'sympy.compare_relation': ['compare', 'comparison', 'greater', 'less', 'equal', 'true or false', 'inequality', 'symbols', 'order', 'same value', 'even', 'odd', 'prime', 'composite', 'rational', 'irrational', 'function', 'congruent', 'similar', 'independent', 'growth', 'decay'],
  'custom.proof_or_construction_dag': ['prove', 'proof', 'verify', 'construct', 'construction', 'justify', 'explain why', 'show that', 'theorem', 'derive', 'deduce'],
}};

const PS1_STOP = new Set([
  'the','and','for','with','from','that','this','into','over','under','using','used','use','uses',
  'between','within','without','their','through','about','where','when','which','given','such','each',
  'other','both','only','more','less','than','same','also','form','forms','mode','modes','math','pure',
  'values','value','number','numbers','problem','problems','real','world','student','students','state',
  'states','exact','general','canonical','basic','simple','single','multi','based','rule','rules','like'
]);

function _buildModeMathTerms(kid, mid, cid) {{
  const terms = new Set();
  if (cid && PS1_CV_TERMS[cid]) PS1_CV_TERMS[cid].forEach(t => terms.add(t));
  if (kid) {{
    const k = PS1.kernels.find(x => x.kernel_id === kid);
    if (k) {{
      const m = mid ? k.modes.find(x => x.mode_id === mid) : null;
      const src = [k.title || '', m ? (m.label || '') : '', m ? (m.pedagogical_focus || '') : ''].join(' ');
      // Keep meaningful multi-word math phrases & domain nouns
      const knownPhrases = [
        'place value','expanded form','number line','coordinate plane','coordinate grid','ordered pair','ordered pairs',
        'absolute value','opposite','opposites','unit fraction','unit fractions','equivalent fractions','common denominator',
        'fraction','fractions','decimal','decimals','percent','percents','ratio','ratios','unit rate','proportional',
        'inverse variation','linear','quadratic','exponential','logarithm','logarithmic','polynomial','polynomials',
        'rational','radical','radicals','square root','cube root','exponent','exponents','scientific notation',
        'equation','equations','inequality','inequalities','expression','expressions','function','functions',
        'slope','y-intercept','x-intercept','rate of change','average rate of change','piecewise','vertex','parabola',
        'system of equations','matrix','matrices','vector','vectors','complex','trigonometric','sine','cosine','tangent',
        'pythagorean','right triangle','triangle','triangles','rectangle','rectangles','rectilinear','polygon','polygons',
        'quadrilateral','circle','circles','prism','prisms','cylinder','cylinders','cone','cones','pyramid','pyramids','sphere','spheres',
        'area','perimeter','volume','surface area','density','cross section','net','nets','angle','angles',
        'translation','rotation','reflection','dilation','rigid motion','rigid motions','congruent','congruence','similar','similarity','symmetry',
        'bar graph','picture graph','line plot','dot plot','histogram','box plot','scatter plot','two-way','frequency table',
        'mean','median','mode','range','interquartile range','standard deviation','normal distribution','correlation','regression',
        'probability','conditional probability','independent','permutation','permutations','combination','combinations','sample space',
        'elapsed time','clock','time','money','coins','bills','length','mass','liquid volume','metric','customary',
        'commutative','associative','distributive','partial products','remainder','quotient','dividend','divisor','factor','factors','multiple','multiples'
      ];
      const low = src.toLowerCase();
      knownPhrases.forEach(ph => {{ if (low.includes(ph)) terms.add(ph); }});
      (src.toLowerCase().match(/[a-z][a-z-]{4,}/g) || []).forEach(w => {{
        if (!PS1_STOP.has(w)) terms.add(w);
      }});
    }}
  }}
  return Array.from(terms).sort((a, b) => b.length - a.length);
}}

function highlightPs1Trace(text, kid, mid, cid, extraDdRegexes) {{
  if (!text) return '';
  const spans = [];
  // 0. Exact explicit DD evidence patterns from Pre-Stage 3 (highest priority)
  (extraDdRegexes || []).forEach(rxSrc => {{
    if (!rxSrc) return;
    try {{
      const erx = new RegExp(rxSrc, 'gi');
      let em;
      while ((em = erx.exec(text)) !== null) {{
        if (!em[0].length) {{ erx.lastIndex++; continue; }}
        const s = em.index, e = em.index + em[0].length;
        const overlaps = spans.some(sp => !(e <= sp.start || s >= sp.end));
        if (!overlaps) {{
          spans.push({{ start: s, end: e, cls: 'hl-dd', tip: 'Explicit DD Bound / Evidence' }});
        }}
      }}
    }} catch (e) {{}}
  }});
  // 1. General DD bounds & numeric/domain scope spans
  PS1_DD_REGEX.lastIndex = 0;
  let m;
  while ((m = PS1_DD_REGEX.exec(text)) !== null) {{
    const s = m.index, e = m.index + m[0].length;
    const overlaps = spans.some(sp => !(e <= sp.start || s >= sp.end));
    if (!overlaps) {{
      spans.push({{ start: s, end: e, cls: 'hl-dd', tip: 'DD Bounds / Scope' }});
    }}
  }}
  // 2. Pure-math & CV terms for this kernel mode + combinator
  const mathTerms = _buildModeMathTerms(kid, mid, cid);
  if (mathTerms.length) {{
    const escRx = s => s.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&');
    const mathRx = new RegExp('\\\\b(?:' + mathTerms.map(escRx).join('|') + ')\\\\b', 'gi');
    while ((m = mathRx.exec(text)) !== null) {{
      const s = m.index, e = m.index + m[0].length;
      const overlaps = spans.some(sp => !(e <= sp.start || s >= sp.end));
      if (!overlaps) {{
        spans.push({{ start: s, end: e, cls: 'hl-math', tip: 'Pure Math · Kernel Mode & CV' }});
      }}
    }}
  }}
  spans.sort((a, b) => a.start - b.start);
  let out = '';
  let pos = 0;
  for (const sp of spans) {{
    if (sp.start < pos) continue;
    out += ps1Esc(text.slice(pos, sp.start));
    out += `<mark class="${{sp.cls}}" title="${{sp.tip}}">${{ps1Esc(text.slice(sp.start, sp.end))}}</mark>`;
    pos = sp.end;
  }}
  out += ps1Esc(text.slice(pos));
  return out;
}}

function _fmtPs3BoundDesc(d) {{
  if (!d) return '?';
  if (d.kind === 'int_range') {{
    const st = d.step && d.step !== 1 ? ` (step ${{d.step}})` : '';
    const ex = d.exclude && d.exclude.length ? ` \\ {{${{d.exclude.join(', ')}}}}` : '';
    return `[${{d.min}}, ${{d.max}}]${{st}}${{ex}}`;
  }}
  if (d.kind === 'rational_range') {{
    const dn = d.denominators ? ` dens∈{{${{d.denominators.join(',')}}}}` : (d.max_den ? ` max_den=${{d.max_den}}` : '');
    const ex = d.exclude && d.exclude.length ? ` \\ {{${{d.exclude.join(', ')}}}}` : '';
    return `[${{d.min}}, ${{d.max}}]${{dn}}${{ex}}`;
  }}
  if (d.kind === 'decimal_range') {{
    const dp = d.max_decimal_places !== undefined ? ` (${{d.max_decimal_places}}dp)` : '';
    const ex = d.exclude && d.exclude.length ? ` \\ {{${{d.exclude.join(', ')}}}}` : '';
    return `[${{d.min}}, ${{d.max}}]${{dp}}${{ex}}`;
  }}
  if (d.kind === 'finite_set') {{
    return `∈ {{${{(d.values || []).join(', ')}}}}`;
  }}
  if (d.kind === 'composite_struct') {{
    const inner = Object.entries(d.fields || {{}}).map(([fk, fd]) => `${{fk}}: ${{_fmtPs3BoundDesc(fd)}}`).join('; ');
    return `{{ ${{inner}} }}`;
  }}
  return JSON.stringify(d);
}}

function _fmtPs3BoundHtml(d) {{
  if (!d) return '<span>?</span>';
  if (d.kind === 'composite_struct') {{
    const rows = Object.entries(d.fields || {{}}).map(([fk, fd]) =>
      `<li><span class="ps3-sub-key">${{ps1Esc(fk)}}</span>: ${{ps1Esc(_fmtPs3BoundDesc(fd))}}</li>`
    ).join('');
    return `<ul class="ps3-sub-fields">${{rows}}</ul>`;
  }}
  return ps1Esc(_fmtPs3BoundDesc(d));
}}

function _fmtPs3Witness(w) {{
  if (!w || typeof w !== 'object') return '';
  return Object.entries(w).map(([k, v]) => {{
    if (v && typeof v === 'object') {{
      const inner = Object.entries(v).map(([fk, fv]) => `${{fk}}=${{fv}}`).join(', ');
      return `${{k}}=(${{inner}})`;
    }}
    return `${{k}}=${{v}}`;
  }}).join(' · ');
}}

function renderPs1StdModalAt(idx) {{
  const btn = PS1_MODAL_STATE.list[idx];
  if (!btn) return;
  const nid = btn.getAttribute('data-nid');
  const kid = btn.getAttribute('data-kid') || '';
  const mid = btn.getAttribute('data-mid') || '';
  const cid = btn.getAttribute('data-cid') || '';
  const data = PS1.std_all[nid];
  if (!data) return;
  PS1_MODAL_STATE.open = true;
  PS1_MODAL_STATE.kid = kid;
  PS1_MODAL_STATE.mid = mid;
  PS1_MODAL_STATE.cid = cid;
  PS1_MODAL_STATE.nid = nid;
  const mRevLbl = document.getElementById('ps1MRevLbl');
  const mRevChk = document.getElementById('ps1MRevChk');
  if (mRevLbl && mRevChk) {{
    if (kid) {{
      const isStdRev = !!PS1_REV[ps1StdRevKey(kid, mid, cid, nid)];
      mRevLbl.style.display = '';
      mRevChk.checked = isStdRev;
      mRevLbl.classList.toggle('is-checked', isStdRev);
    }} else {{
      mRevLbl.style.display = 'none';
    }}
  }}
  document.getElementById('ps1MCtx').textContent = `Stage A Inspector${{kid ? ' · ' + kid + (mid ? '.' + mid : '') : ''}}${{cid ? ' · combinator: ' + cid : ''}}`;
  document.getElementById('ps1MTitle').textContent = `${{nid}} (${{data.lcs.length}} active digital LCs · ${{data.binding_count}} LC bindings · grade: ${{data.grade}})`;
  let posText = PS1_MODAL_STATE.list.length > 1 ? `${{idx + 1}} / ${{PS1_MODAL_STATE.list.length}}` : '';
  if (cid && PS1_MODAL_STATE.list.length > 0) {{
    const sameCv = PS1_MODAL_STATE.list.filter(b =>
      (b.getAttribute('data-kid') || '') === kid &&
      (b.getAttribute('data-mid') || '') === mid &&
      (b.getAttribute('data-cid') || '') === cid
    );
    const cvIdx = sameCv.indexOf(btn);
    if (cvIdx >= 0) {{
      posText = `CV: ${{cvIdx + 1}} / ${{sameCv.length}}${{PS1_MODAL_STATE.list.length > sameCv.length ? ` · Kernel: ${{idx + 1}} / ${{PS1_MODAL_STATE.list.length}}` : ''}}`;
    }}
  }} else if (mid && PS1_MODAL_STATE.list.length > 0) {{
    const sameMode = PS1_MODAL_STATE.list.filter(b =>
      (b.getAttribute('data-kid') || '') === kid &&
      (b.getAttribute('data-mid') || '') === mid &&
      !(b.getAttribute('data-cid') || '')
    );
    const mIdx = sameMode.indexOf(btn);
    if (mIdx >= 0) {{
      posText = `Mode: ${{mIdx + 1}} / ${{sameMode.length}}${{PS1_MODAL_STATE.list.length > sameMode.length ? ` · Kernel: ${{idx + 1}} / ${{PS1_MODAL_STATE.list.length}}` : ''}}`;
    }}
  }}
  document.getElementById('ps1MPos').textContent = posText;
  document.getElementById('ps1MPrevBtn').disabled = idx <= 0;
  document.getElementById('ps1MNextBtn').disabled = idx >= PS1_MODAL_STATE.list.length - 1;

  const combLookup = Object.fromEntries(PS1.combinators.map(c => [c.combinator_id, c]));
  const ps3Cells = PS1.ps3_cells || {{}};
  const ps3Rollups = PS1.ps3_rollups || {{}};

  // Determine whether any relevant (matched) LC of this standard has inferred DDs for this mode & CV category
  const stdHasInferred = data.lcs.some(lc =>
    lc.task_shapes.some(ts =>
      (!cid || ts.combinator_id === cid) &&
      ts.kernel_refs.some(kr => {{
        if ((kid && kr.kernel !== kid) || (mid && kr.mode !== mid)) return false;
        const cell = ps3Cells[`${{nid}}::${{lc.lc_uuid}}::${{ts.id}}::${{kr.kernel}}.${{kr.mode}}`];
        return !!(cell && cell.dd_inferred);
      }})
    )
  );

  // Collect exact explicit DD evidence patterns for the standard and each matched LC
  const _escLit = s => String(s).replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&');
  const _collectCellDdPatterns = cell => {{
    const pats = [];
    if (!cell || cell.dd_inferred) return pats;
    const ev = cell.dd_derivation_evidence || {{}};
    if (ev.matched_evidence_regex) pats.push(ev.matched_evidence_regex);
    (ev.quoted_clauses || []).forEach(cl => {{
      if (cl && !cl.startsWith('explicit shape')) pats.push(_escLit(cl));
    }});
    return pats;
  }};

  const stdDdPatterns = [];
  data.lcs.forEach(lc => {{
    lc.task_shapes.forEach(ts => {{
      if (cid && ts.combinator_id !== cid) return;
      ts.kernel_refs.forEach(kr => {{
        if ((kid && kr.kernel !== kid) || (mid && kr.mode !== mid)) return;
        const cell = ps3Cells[`${{nid}}::${{lc.lc_uuid}}::${{ts.id}}::${{kr.kernel}}.${{kr.mode}}`];
        _collectCellDdPatterns(cell).forEach(p => {{ if (!stdDdPatterns.includes(p)) stdDdPatterns.push(p); }});
      }});
    }});
  }});

  let body = `<div class="ps1-hl-legend"><strong>Traceability highlights:</strong> <span><mark class="hl-dd">DD Bounds &amp; Scope</mark></span> <span><mark class="hl-math">Pure Math · Kernel Mode &amp; CV</mark></span> <span class="ps3-gold-pill" style="margin-left:0;">★ Gold = Inferred DDs</span> <span class="ps3-leg-pill" style="margin-left:0;">✓ Green = Explicit DDs</span></div>`;
  body += `<div class="std-box ${{stdHasInferred ? 'std-gold' : 'std-green'}}"><strong>Standard:</strong> ${{highlightPs1Trace(data.description, kid, mid, cid, stdDdPatterns)}}${{stdHasInferred ? ' <span class="ps3-gold-pill">★ Contains Inferred DDs</span>' : ' <span class="ps3-leg-pill">✓ All Relevant LCs Explicit</span>'}}</div>`;
  data.lcs.forEach(lc => {{
    const matched = (!kid && !cid) || lc.task_shapes.some(ts =>
      (!cid || ts.combinator_id === cid) &&
      (!kid || ts.kernel_refs.some(kr => kr.kernel === kid && (!mid || kr.mode === mid)))
    );
    const lcKey = `${{nid}}::${{lc.lc_uuid}}`;
    const noteVal = PS1_NOTES.lcNotes[lcKey] || '';
    if (!matched) {{
      const savedNoteHtml = noteVal.trim()
        ? `<div class="lc-note-row"><textarea class="lc-note-input has-note" autocomplete="off" rows="1" placeholder="Fix note for ${{ps1Esc(nid)}} :: ${{ps1Esc(lc.lc_uuid.slice(0, 8))}}..." oninput="savePs1LcNote('${{lcKey}}', this.value)">${{ps1Esc(noteVal)}}</textarea></div>`
        : '';
      body += `<div class="lc-card lc-dim">
        <div><span class="uid">${{ps1Esc(lc.lc_uuid.slice(0, 8))}}</span> ${{ps1Esc(lc.description)}}</div>
        ${{savedNoteHtml}}
      </div>`;
      return;
    }}
    const rBadges = (lc.rulings || []).map(r => `<span class="meta-chip" style="margin-top:0;">${{ps1Esc(r)}}</span>`).join(' ');
    const bCnt = lc.binding_count || 1;
    const bCntBadge = bCnt > 1
      ? `<span class="ps1-multi-pill">${{bCnt}} LC bindings</span>`
      : `<span class="meta-chip" style="margin-top:0;margin-left:4px;">1 LC binding</span>`;
    const mBadge = lc.multi_kind ? `<span class="ps1-multi-pill">${{ps1Esc(lc.multi_kind)}}</span>` : '';
    const medBadge = lc.medium ? `<span class="sb-pill">medium: ${{ps1Esc(lc.medium)}}</span>` : '';
    const paLookup = PS1.preapproved_cells || {{}};
    const modePa = (kid && mid) ? paLookup[`${{kid}}.${{mid}}::${{lcKey}}`] : null;
    const lcPaBadge = modePa
      ? `<span class="${{modePa.tier === 'solid' ? 'pa-solid' : 'pa-outlined'}}" title="Pre-approved from ${{ps1Esc(modePa.root)}}.${{ps1Esc(modePa.symbolic_form)}} (${{modePa.confidence_pct}}%) · symbol_map: ${{ps1Esc(Object.entries(modePa.symbol_map || {{}}).map(([s, d]) => s + '→' + d).join(', '))}}">✓ Pre-approved (${{modePa.tier === 'solid' ? 'Solid' : 'Outlined'}} · ${{modePa.confidence_pct}}%)</span>`
      : '';

    // Check if this LC has any inferred DD in the active mode & CV (or any mode if unfiltered)
    let lcHasInferred = false;
    const lcDdPatterns = [];
    lc.task_shapes.forEach(ts => {{
      if (cid && ts.combinator_id !== cid) return;
      ts.kernel_refs.forEach(kr => {{
        if ((!kid || kr.kernel === kid) && (!mid || kr.mode === mid)) {{
          const cObj = ps3Cells[`${{lcKey}}::${{ts.id}}::${{kr.kernel}}.${{kr.mode}}`];
          if (cObj && cObj.dd_inferred) lcHasInferred = true;
          _collectCellDdPatterns(cObj).forEach(p => {{ if (!lcDdPatterns.includes(p)) lcDdPatterns.push(p); }});
        }}
      }});
    }});
    const lcGoldBadge = lcHasInferred
      ? `<span class="ps3-gold-pill" title="DD bounds/slices inferred (from legacy inferred transfer or KG position)">★ Inferred DDs</span>`
      : `<span class="ps3-leg-pill" title="DD bounds/slices taken explicitly from written standard/LC">✓ Explicit DDs</span>`;

    const tsHtml = lc.task_shapes.map(ts => {{
      const kLinks = ts.kernel_refs.map(kr => {{
        const krPa = paLookup[`${{kr.kernel}}.${{kr.mode}}::${{lcKey}}`];
        const krBadge = krPa
          ? `<span class="${{krPa.tier === 'solid' ? 'pa-solid' : 'pa-outlined'}}" title="Pre-approved from ${{ps1Esc(krPa.root)}}.${{ps1Esc(krPa.symbolic_form)}} (${{krPa.confidence_pct}}%)">✓</span>`
          : '';
        return `<button type="button" class="ps1-xlink" onclick="jumpToPs1Kernel('${{kr.kernel}}')">${{ps1Esc(kr.kernel)}}[${{ps1Esc(kr.mode)}}]${{krBadge}}</button>`;
      }}).join(' ');
      const rMapStr = Object.entries(ts.role_map || {{}}).map(([s, t]) => `${{s}} → ${{Array.isArray(t) ? '[' + t.join(', ') + ']' : t}}`).join(' · ');
      const cMeta = combLookup[ts.combinator_id] || {{}};
      const pShape = cMeta.sample_prompt_shape || '';
      const engCls = cMeta.engine === 'sympy' ? 'ps1-sympy-pill' : 'ps1-exact-pill';
      const engLbl = cMeta.engine === 'sympy' ? 'SymPy' : 'Custom Exact';
      const dagBadge = ts.dag_mode ? `<span class="meta-chip" style="margin-top:0;margin-left:4px;">dag_mode: ${{ps1Esc(ts.dag_mode)}}</span>` : '';

      // Render consistent CV Inputs + DD Bounds + DD Slices for every kernel_ref on this task_shape
      const ddBlocksHtml = ts.kernel_refs.map(kr => {{
        const mk = `${{kr.kernel}}.${{kr.mode}}`;
        const cell = ps3Cells[`${{lcKey}}::${{ts.id}}::${{mk}}`];
        if (!cell) return '';
        const kObj = PS1.kernels.find(x => x.kernel_id === kr.kernel);
        const mObj = kObj ? (kObj.modes || []).find(x => x.mode_id === kr.mode) : null;
        let boundForm = null;
        if (mObj && mObj.forms && mObj.forms.length) {{
          if (ts.form_id) boundForm = mObj.forms.find(f => f.form_id === ts.form_id) || null;
          if (!boundForm && mObj.forms.length === 1) boundForm = mObj.forms[0];
        }}
        const formLineHtml = boundForm
          ? `<div class="sub-note" style="margin-top:4px;display:flex;align-items:center;gap:6px;flex-wrap:wrap;"><strong>Equation:</strong> <code class="math-form" style="font-size:11px;margin:0;padding:1px 6px;">${{ps1Esc(boundForm.expr)}}</code> <span class="sub-note" style="font-size:10.5px;">(${{ps1Esc(boundForm.form_id)}})</span></div>`
          : '';
        // Show derived symbols referenced in the bound equation so every equation symbol maps back to free_params
        let derivedBridgeHtml = '';
        if (mObj && mObj.symbols && mObj.symbols.derived_symbols && boundForm && boundForm.expr) {{
          const eqTokens = new Set((boundForm.expr.match(/[A-Za-z_][A-Za-z0-9_]*/g) || []));
          const refDerived = mObj.symbols.derived_symbols.filter(ds => eqTokens.has(ds.name));
          if (refDerived.length) {{
            const dItems = refDerived.map(ds =>
              `<li><code>${{ps1Esc(ds.name)}}</code> <span class="ps1-type-tag" style="margin-left:0;">${{ps1Esc(ds.math_type)}}</span> = <code>${{ps1Esc(ds.formula_or_rule)}}</code>${{ds.description ? ` <span class="sub-note">— ${{ps1Esc(ds.description)}}</span>` : ''}}</li>`
            ).join('');
            derivedBridgeHtml = `<div style="margin-top:5px;"><div class="ps1-schema-lbl" style="margin-bottom:2px;">Derived Symbols in Equation</div><ul class="ps3-slice-list">${{dItems}}</ul></div>`;
          }}
        }}
        const ddTableRowsHtml = (cell.cv_inputs || []).map(inp => {{
          const desc = (cell.dd_bounds || {{}})[inp.name];
          return `<tr><td><code>${{ps1Esc(inp.name)}}</code></td><td><span class="ps1-type-tag" style="margin-left:0;">${{ps1Esc(inp.math_type)}}</span></td><td>${{_fmtPs3BoundHtml(desc)}}</td></tr>`;
        }}).join('');
        const dcsHtml = (cell.domain_constraints && cell.domain_constraints.length)
          ? `<div class="sub-note" style="margin-top:5px;"><strong>Domain Constraints:</strong> <code>${{ps1Esc(cell.domain_constraints.join(' ; '))}}</code></div>`
          : '';
        const hasSlices = Boolean(cell.dd_slices && cell.dd_slices.length);
        const slicesHtml = hasSlices
          ? `<div style="margin-top:6px;"><div class="ps1-schema-lbl" style="margin-bottom:3px;">Authoritative DD Slices (${{cell.dd_slices.length}}) — sampled &amp; tested per slice</div><ul class="ps3-slice-list">`
            + cell.dd_slices.map(sl => {{
              const sbStr = Object.entries(sl.slice_bounds || {{}}).map(([sk, sd]) => `${{sk}}: ${{_fmtPs3BoundDesc(sd)}}`).join(' · ');
              const sfw = sl.feasibility_witness || {{}};
              const swMin = sfw.dd_min ? _fmtPs3Witness(sfw.dd_min) : '';
              const swMax = sfw.dd_max ? _fmtPs3Witness(sfw.dd_max) : '';
              const swHtml = (swMin || swMax)
                ? `<br><span class="sub-note"><strong>Slice witnesses:</strong> <code>min: ${{ps1Esc(swMin)}}</code> | <code>max: ${{ps1Esc(swMax)}}</code></span>`
                : '';
              return `<li><strong>${{ps1Esc(sl.label)}}</strong><br><code>${{ps1Esc(sbStr)}}</code>${{sl.source_clause ? ` <span class="sub-note">— ${{ps1Esc(sl.source_clause)}}</span>` : ''}}${{swHtml}}</li>`;
            }}).join('')
            + `</ul></div>`
          : '';
        const wMin = cell.feasibility_witness && cell.feasibility_witness.dd_min ? _fmtPs3Witness(cell.feasibility_witness.dd_min) : '';
        const wMax = cell.feasibility_witness && cell.feasibility_witness.dd_max ? _fmtPs3Witness(cell.feasibility_witness.dd_max) : '';
        const witHtml = (wMin || wMax)
          ? `<div class="sub-note" style="margin-top:5px;"><strong>Witnesses:</strong> <code>min: ${{ps1Esc(wMin)}}</code> &nbsp;|&nbsp; <code>max: ${{ps1Esc(wMax)}}</code></div>`
          : '';
        let derivPill = '';
        let derivNote = '';
        const ev = cell.dd_derivation_evidence || {{}};
        if (cell.dd_derivation === 'legacy_approved_inferred') {{
          derivPill = `<span class="ps3-gold-pill" style="margin-left:0;">★ Inferred (Transferred DNA)</span>`;
          derivNote = `<div class="sub-note" style="margin-top:4px;color:#fde68a;">${{ps1Esc(ev.inference_rationale || '')}}</div>`;
        }} else if (cell.dd_inferred) {{
          derivPill = `<span class="ps3-gold-pill" style="margin-left:0;">★ Inferred from KG</span>`;
          derivNote = `<div class="sub-note" style="margin-top:4px;color:#fde68a;">${{ps1Esc(ev.inference_rationale || '')}}</div>`;
        }} else if (cell.dd_derivation === 'explicit_standard_or_lc') {{
          derivPill = `<span class="ps3-leg-pill" style="margin-left:0;">✓ Explicit in CCSSM/LC</span>`;
          if (ev.quoted_clauses && ev.quoted_clauses.length) {{
            derivNote = `<div class="sub-note" style="margin-top:4px;"><strong>Quoted:</strong> ${{ps1Esc(ev.quoted_clauses.join(' · '))}}</div>`;
          }}
        }} else {{
          derivPill = `<span class="ps3-leg-pill" style="margin-left:0;">✓ Explicit (Transferred DNA)</span>`;
        }}
        const boundColTitle = hasSlices ? `Outer Envelope (union of ${{cell.dd_slices.length}} slices)` : 'Typed DD Bound';
        const headerSubtitle = hasSlices
          ? `Scoped CV Inputs &amp; Outer Envelope (${{cell.dd_slices.length}} Authoritative Slices Below)`
          : 'Scoped CV Inputs &amp; Typed DD Bounds';
        return `<div class="ps3-dd-box${{cell.dd_inferred ? ' ps3-dd-gold' : ''}}">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">
            <span><strong>${{ps1Esc(kr.mode)}}</strong> · ${{headerSubtitle}}</span>
            ${{derivPill}}
          </div>
          ${{formLineHtml}}
          <table class="ps3-dd-table">
            <thead><tr><th style="width:22%;">CV Input</th><th style="width:18%;">Type</th><th style="width:60%;">${{boundColTitle}}</th></tr></thead>
            <tbody>${{ddTableRowsHtml}}</tbody>
          </table>
          ${{derivedBridgeHtml}}
          ${{slicesHtml}}
          ${{dcsHtml}}
          ${{witHtml}}
          ${{derivNote}}
        </div>`;
      }}).join('');

      return `<div class="ps1-ts-box">
        <div><strong>${{ps1Esc(ts.id)}}</strong> · <span class="meta-chip" style="margin-top:0;">${{ps1Esc(ts.composition)}}</span> · ${{kLinks}}</div>
        <div style="margin-top:4px;"><span class="${{engCls}}" style="margin-right:4px;">${{engLbl}}</span><code class="var-code">${{ps1Esc(ts.combinator_id)}}</code>${{dagBadge}} <span class="feas-chip" style="margin-top:0;">${{ps1Esc(ts.answer_contract)}}</span> <span class="meta-chip" style="margin-top:0;">${{ps1Esc(ts.required_answer_form)}}</span></div>
        <div class="sub-note" style="margin-top:3px;">“${{ps1Esc(pShape)}}”</div>
        <div class="sub-note" style="margin-top:2px;"><strong>role_map:</strong> <code>${{ps1Esc(rMapStr)}}</code></div>
        ${{ddBlocksHtml}}
      </div>`;
    }}).join('');
    const lcDescHtml = highlightPs1Trace(lc.description, kid, mid, cid, lcDdPatterns);
    body += `<div class="lc-card lc-hit ${{lcHasInferred ? 'lc-gold' : 'lc-green'}}">
      <div><span class="uid">${{ps1Esc(lc.lc_uuid.slice(0, 8))}}</span> ${{lcDescHtml}} ${{lcPaBadge}} ${{lcGoldBadge}} ${{bCntBadge}} ${{mBadge}}</div>
      <div class="lc-meta-row">${{medBadge}} ${{rBadges}} ${{lc.tech_widget_id ? `<span class="feas-chip">widget: ${{ps1Esc(lc.tech_widget_id)}}</span>` : ''}}</div>
      ${{tsHtml}}
      <div class="lc-note-row"><textarea class="lc-note-input${{noteVal.trim() ? ' has-note' : ''}}" autocomplete="off" rows="1" placeholder="Fix note for ${{ps1Esc(nid)}} :: ${{ps1Esc(lc.lc_uuid.slice(0, 8))}}..." oninput="savePs1LcNote('${{lcKey}}', this.value)">${{ps1Esc(noteVal)}}</textarea></div>
    </div>`;
  }});
  document.getElementById('ps1MBody').innerHTML = body;
  document.getElementById('ps1MBody').scrollTop = 0;
  document.getElementById('ps1StdModal').classList.add('open');
}}

function copyPs1Review() {{
  const lines = [`Stage A Review (${{PS1_TAB === 'ps1_kernels' ? 'Kernel: ' + PS1_CURRENT_KID : PS1_TAB}})`];
  const gKey = PS1_TAB === 'ps1_kernels' ? 'k:' + PS1_CURRENT_KID : PS1_TAB;
  if ((PS1_NOTES.global[gKey] || '').trim()) lines.push(`General Note: ${{PS1_NOTES.global[gKey].trim()}}`);
  Object.entries(PS1_NOTES.items).forEach(([k, v]) => {{
    const note = (v || '').trim();
    if (note) lines.push(`- [NOTE] ${{k}}: ${{note}}`);
  }});
  Object.entries(PS1_NOTES.lcNotes).forEach(([k, v]) => {{
    if ((v || '').trim()) lines.push(`- [LC_FIX] ${{k}}: ${{v.trim()}}`);
  }});
  navigator.clipboard.writeText(lines.join('\\n')).then(() => {{
    const t = document.getElementById('ps1Toast');
    t.style.display = 'inline';
    setTimeout(() => t.style.display = 'none', 3000);
  }});
}}

document.addEventListener('keydown', e => {{
  if (!PS1_MODAL_STATE.open) return;
  const tag = (e.target && e.target.tagName) || '';
  if (e.key === 'Escape') {{ closePs1StdModal(); return; }}
  if (tag === 'INPUT' || tag === 'TEXTAREA') return;
  if (e.key === 'ArrowRight') {{ e.preventDefault(); stepPs1StdModal(1); }}
  else if (e.key === 'ArrowLeft') {{ e.preventDefault(); stepPs1StdModal(-1); }}
}});

window.addEventListener('hashchange', () => {{
  const h = decodeURIComponent((location.hash || '').replace(/^#/, '').trim());
  if (h && PS1.kernels.some(k => k.kernel_id === h) && h !== PS1_CURRENT_KID) {{
    PS1_CURRENT_KID = h;
    if (PS1_TAB === 'ps1_kernels') renderPs1Kernel(h);
  }}
}});

switchTopTab('ps1_kernels');
loadPs1LiveApprovals();
</script>
"""

    # Inject CSS before </style>
    html_doc = html_doc.replace("</style>", ps1_css + "\n</style>", 1)
    # Update <title>
    html_doc = html_doc.replace(
        "<title>US Math KG — Stage A Live Spec Visualizer (58 DNAs)</title>",
        "<title>US Math Specs — Stage A Review (45 MathKernels · 11 Pure-Math Functions)</title>",
        1,
    )
    # Wrap legacy .wrap and .dock so they hide when Pre-Stage 1 tab is active
    html_doc = html_doc.replace(
        "<body>\n<div class=\"wrap\">",
        "<body>\n" + ps1_topbar_and_views + "\n<div id=\"legacyWrap\" class=\"wrap ps1-hidden\">",
        1,
    )
    html_doc = html_doc.replace(
        "<div class=\"dock\">",
        "<div id=\"legacyDock\" class=\"dock ps1-hidden\">",
        1,
    )
    # Inject Pre-Stage 1 JS right before </body>
    html_doc = html_doc.replace("</body>", ps1_js + "\n</body>", 1)
    return html_doc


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
    """Pull latest per-DNA approval toggles from here.now Site Data into review_ledger.json."""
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

    is_v2 = plan.get("schema_version") == "us_specs_plan_v2"
    plan_units = (
        {k["kernel_id"] for k in plan["math_kernels"]}
        if is_v2
        else {r["root_name"] for r in plan["roots"]}
    )
    changes: List[str] = []
    stage_a = ledger.setdefault("stage_a", {})
    head_sha = _current_git_sha()
    for rname, rec in sorted(latest.items()):
        if rname not in plan_units:
            # Ignore legacy 58-DNA records from earlier Site Data collection after v2 cutover
            continue
        want_approved = bool(rec.get("approved"))
        entry = stage_a.setdefault(rname, {})
        cur_status = entry.get("status", "PENDING")
        if want_approved:
            new_digest = compute_kernel_digest(plan, rname) if is_v2 else None
            if cur_status != "APPROVED" or entry.get("approved_digest") != new_digest or "lock" in entry:
                entry["status"] = "APPROVED"
                if is_v2:
                    entry["approved_digest"] = new_digest
                    entry["approved_commit"] = head_sha
                entry.pop("lock", None)
                changes.append(f"APPROVED {rname}")
        else:
            if cur_status != "PENDING" or "lock" in entry:
                entry["status"] = "PENDING"
                if is_v2:
                    entry["approved_digest"] = None
                    entry["approved_commit"] = None
                entry.pop("lock", None)
                changes.append(f"PENDING {rname}")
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
    parser.add_argument("--approve", default="", help="Mark a root APPROVED in review_ledger.json")
    parser.add_argument("--set-pending", default="", help="Reset a root to PENDING in review_ledger.json")
    parser.add_argument("--reason", default="", help="Optional human-judgment reason recorded on --approve")
    parser.add_argument("--sync-approvals", action="store_true", help="Sync live Approved checkboxes from here.now Site Data into review_ledger.json")
    parser.add_argument("--slug", default=DEFAULT_HERENOW_SLUG, help="here.now slug for --sync-approvals")
    args = parser.parse_args()

    plan = _load_plan()
    is_v2 = plan.get("schema_version") == "us_specs_plan_v2"
    valid_units = (
        {k["kernel_id"] for k in plan["math_kernels"]}
        if is_v2
        else {r["root_name"] for r in plan["roots"]}
    )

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
        if args.approve not in valid_units:
            raise ValueError(f"Unknown kernel/root {args.approve!r}")
        ledger = _load_ledger()
        entry = ledger.setdefault("stage_a", {}).setdefault(args.approve, {})
        entry["status"] = "APPROVED"
        if is_v2:
            entry["approved_digest"] = compute_kernel_digest(plan, args.approve)
            entry["approved_commit"] = _current_git_sha()
            if args.reason:
                entry["reason"] = args.reason
        entry.pop("lock", None)
        _save_ledger(ledger)
        print(f"Marked Stage A '{args.approve}' as APPROVED in {LEDGER_PATH}")

    if args.set_pending:
        if args.set_pending not in valid_units:
            raise ValueError(f"Unknown kernel/root {args.set_pending!r}")
        ledger = _load_ledger()
        entry = ledger.setdefault("stage_a", {}).setdefault(args.set_pending, {})
        entry["status"] = "PENDING"
        if is_v2:
            entry["approved_digest"] = None
            entry["approved_commit"] = None
        entry.pop("lock", None)
        _save_ledger(ledger)
        print(f"Reset Stage A '{args.set_pending}' to PENDING in {LEDGER_PATH}")

    build_visualizer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
