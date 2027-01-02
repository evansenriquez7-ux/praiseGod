#!/usr/bin/env python3
"""Standalone Pre-Stage-4 / Stage-A Verification Suite for review/us_specs_plan.json (v2).

Reads ONLY:
  - review/us_specs_plan.json  (Single Source of Truth: 45 math_kernels, 103 modes, 10 cv_combinators, 1,893 lc_bindings, 2,083 inline mode_dd_specs)
  - review/review_ledger.json  (Non-blocking stale-aware per-kernel approval ledger, §3.1)
  - review/source/             (Frozen CCSSM text, KG, rulings, SHA256SUMS)

Zero dependency on review/scratch/, legacy 58-DNA roots[], git tags, or root MATATAG backend/.
"""
from __future__ import annotations

import argparse
import copy
import functools
import hashlib
import json
import re
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import sympy as sp

REVIEW_DIR = Path(__file__).resolve().parent
PLAN_PATH = REVIEW_DIR / "us_specs_plan.json"
LEDGER_PATH = REVIEW_DIR / "review_ledger.json"
SOURCE_DIR = REVIEW_DIR / "source"
SHA256SUMS_PATH = SOURCE_DIR / "SHA256SUMS"
KG_PATH = SOURCE_DIR / "knowledge_graph" / "us_math_kg_v1.json"

REGISTERED_COMBINATORS = {
    "sympy.solve_for",
    "sympy.solveset_domain",
    "sympy.factor",
    "sympy.simplify_or_convert",
    "sympy.equiv_model",
    "sympy.compose_eval",
    "sympy.compare_relation",
    "custom.order_or_generate_sequence",
    "custom.proof_or_construction_dag",
}

VALID_DAG_MODES = {
    "missing_step_or_reason",
    "order_steps",
    "diagnose_step_error",
    "compass_straightedge_protocol",
}

VALID_DD_KINDS = {"int_range", "rational_range", "decimal_range", "finite_set", "composite_struct"}

REQUIRED_SHARED_KEYS = (
    "kg_source",
    "stage_tier",
    "stage_order",
    "totals",
    "stage_b_delivery_rules",
    "prerequisites",
    "owner_decisions",
    "phase1_alignment",
    "answer_contracts",
    "engines",
    "formatters",
    "observational_lcs",
    "canonical_answer_forms",
    "vocab_homonym_guards",
    "canonical_bound_keys",
    "us_math_vocab_registry",
    "non_ccssm_banned_math_terms",
    "english_language_gates",
    "dag_gating",
    "lc_errata_overrides",
    "retired_lcs",
    "tech_assisted_lc_widgets",
    "component_proof_lc_registry",
    "measurement_unit_policy",
    "fluency_timed_standards",
    "glyph_normalization_rules",
    "canonical_decomp_modes",
)


def compute_kernel_digest(plan: dict[str, Any], kernel_id: str) -> str:
    """Canonical SHA-256 digest of a kernel's effective Stage A slice (kernel + its LC bindings)."""
    kernel_obj = next((k for k in plan.get("math_kernels", []) if k["kernel_id"] == kernel_id), None)
    if kernel_obj is None:
        raise KeyError(f"Unknown kernel_id for digest: {kernel_id!r}")
    related_bindings = [
        b for b in plan.get("lc_bindings", [])
        if any(
            kr["kernel"] == kernel_id
            for ts in b.get("task_shapes", [])
            for kr in ts.get("kernel_refs", [])
        )
    ]
    payload = {
        "kernel": kernel_obj,
        "lc_bindings": sorted(related_bindings, key=lambda x: x["binding"]),
    }
    canon = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canon).hexdigest()


def compute_kernel_approval_state(plan: dict[str, Any], ledger: dict[str, Any], kernel_id: str) -> dict[str, Any]:
    """Compute non-blocking stale-aware approval badge state (§3.1): PENDING | APPROVED | MODIFIED_SINCE_APPROVAL."""
    entry = ledger.get("stage_a", {}).get(kernel_id, {})
    status = entry.get("status", "PENDING")
    live_digest = compute_kernel_digest(plan, kernel_id)
    if status != "APPROVED":
        return {"state": "PENDING", "live_digest": live_digest, "approved_digest": entry.get("approved_digest"), "approved_commit": entry.get("approved_commit")}
    approved_digest = entry.get("approved_digest")
    if approved_digest == live_digest:
        return {"state": "APPROVED", "live_digest": live_digest, "approved_digest": approved_digest, "approved_commit": entry.get("approved_commit")}
    return {"state": "MODIFIED_SINCE_APPROVAL", "live_digest": live_digest, "approved_digest": approved_digest, "approved_commit": entry.get("approved_commit")}


def load_context() -> dict[str, Any]:
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    kg = json.loads(KG_PATH.read_text(encoding="utf-8"))
    sha_lines = SHA256SUMS_PATH.read_text(encoding="utf-8").splitlines()
    return {"plan": plan, "ledger": ledger, "kg": kg, "sha_lines": sha_lines}


def _verify_desc_structure(path: str, desc: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if not isinstance(desc, dict) or desc.get("kind") not in VALID_DD_KINDS:
        return [f"{path}: invalid dd_bound kind {desc!r}"]
    k = desc["kind"]
    if k == "int_range":
        if not isinstance(desc.get("min"), int) or not isinstance(desc.get("max"), int) or desc["min"] > desc["max"]:
            errs.append(f"{path}: invalid int_range {desc}")
        if desc.get("step", 1) <= 0:
            errs.append(f"{path}: int_range step <= 0")
    elif k == "rational_range":
        try:
            lo, hi = Fraction(desc["min"]), Fraction(desc["max"])
            if lo > hi:
                errs.append(f"{path}: rational_range min > max")
        except Exception as exc:
            errs.append(f"{path}: invalid rational_range ({exc})")
        if "denominators" in desc:
            dens = desc["denominators"]
            if (
                not isinstance(dens, list)
                or len(dens) == 0
                or any(isinstance(d, bool) or not isinstance(d, int) or d < 1 for d in dens)
                or len(set(dens)) != len(dens)
            ):
                errs.append(f"{path}: rational_range denominators must be a non-empty list of unique positive ints, got {dens!r}")
    elif k == "decimal_range":
        try:
            lo, hi = Decimal(desc["min"]), Decimal(desc["max"])
            if lo > hi:
                errs.append(f"{path}: decimal_range min > max")
        except Exception as exc:
            errs.append(f"{path}: invalid decimal_range ({exc})")
    elif k == "finite_set":
        if not isinstance(desc.get("values"), list) or len(desc["values"]) == 0:
            errs.append(f"{path}: empty finite_set")
    elif k == "composite_struct":
        fields = desc.get("fields")
        if not isinstance(fields, dict) or not fields:
            errs.append(f"{path}: empty composite_struct.fields")
        else:
            for fk, fd in fields.items():
                errs.extend(_verify_desc_structure(f"{path}.{fk}", fd))
    return errs


def _verify_witness_value(path: str, val: Any, desc: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    k = desc["kind"]
    if k == "int_range":
        if not isinstance(val, int) or isinstance(val, bool):
            return [f"{path}: expected int, got {val!r}"]
        if not (desc["min"] <= val <= desc["max"]):
            errs.append(f"{path}: {val} not in [{desc['min']}, {desc['max']}]")
        if val in desc.get("exclude", []):
            errs.append(f"{path}: {val} in exclude list")
    elif k == "rational_range":
        try:
            fv = Fraction(str(val))
            lo, hi = Fraction(desc["min"]), Fraction(desc["max"])
            if not (lo <= fv <= hi):
                errs.append(f"{path}: {val} not in [{lo}, {hi}]")
            if str(val) in [str(x) for x in desc.get("exclude", [])]:
                errs.append(f"{path}: {val} in exclude list")
            dens = desc.get("denominators")
            if isinstance(dens, list) and dens and not any(d % fv.denominator == 0 for d in dens if isinstance(d, int) and d >= 1):
                errs.append(f"{path}: rational witness {val!r} (reduced denom {fv.denominator}) not representable over denominators {dens}")
        except Exception as exc:
            errs.append(f"{path}: invalid rational witness {val!r} ({exc})")
    elif k == "decimal_range":
        try:
            dv = Decimal(str(val))
            lo, hi = Decimal(desc["min"]), Decimal(desc["max"])
            if not (lo <= dv <= hi):
                errs.append(f"{path}: {val} not in [{lo}, {hi}]")
        except Exception as exc:
            errs.append(f"{path}: invalid decimal witness {val!r} ({exc})")
    elif k == "finite_set":
        if val not in desc["values"]:
            errs.append(f"{path}: {val!r} not in {desc['values']}")
    elif k == "composite_struct":
        if not isinstance(val, dict):
            return [f"{path}: expected dict for composite_struct, got {val!r}"]
        for fn, fd in desc["fields"].items():
            if fn not in val:
                errs.append(f"{path}.{fn}: missing")
            else:
                errs.extend(_verify_witness_value(f"{path}.{fn}", val[fn], fd))
    return errs


def _verify_slice_contained(path: str, sdesc: dict[str, Any], bdesc: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    kind = sdesc.get("kind")
    if kind == "int_range":
        if sdesc["min"] < bdesc["min"] or sdesc["max"] > bdesc["max"]:
            errs.append(f"{path}: slice [{sdesc['min']}, {sdesc['max']}] exceeds envelope [{bdesc['min']}, {bdesc['max']}]")
    elif kind == "rational_range":
        if Fraction(sdesc["min"]) < Fraction(bdesc["min"]) or Fraction(sdesc["max"]) > Fraction(bdesc["max"]):
            errs.append(f"{path}: slice [{sdesc['min']}, {sdesc['max']}] exceeds envelope [{bdesc['min']}, {bdesc['max']}]")
        if "denominators" in bdesc and "denominators" in sdesc:
            if not set(sdesc["denominators"]).issubset(set(bdesc["denominators"])):
                errs.append(f"{path}: slice denominators {sdesc['denominators']} not subset of envelope {bdesc['denominators']}")
    elif kind == "decimal_range":
        if Decimal(sdesc["min"]) < Decimal(bdesc["min"]) or Decimal(sdesc["max"]) > Decimal(bdesc["max"]):
            errs.append(f"{path}: slice [{sdesc['min']}, {sdesc['max']}] exceeds envelope [{bdesc['min']}, {bdesc['max']}]")
    elif kind == "finite_set":
        if not set(sdesc["values"]).issubset(set(bdesc["values"])):
            errs.append(f"{path}: slice values {sdesc['values']} not subset of envelope {bdesc['values']}")
    elif kind == "composite_struct":
        for fk, fsd in sdesc.get("fields", {}).items():
            fbd = bdesc.get("fields", {}).get(fk)
            if fbd is None:
                errs.append(f"{path}.{fk}: slice field not in envelope")
            elif fsd.get("kind") != fbd.get("kind"):
                errs.append(f"{path}.{fk}: slice kind '{fsd.get('kind')}' != envelope kind '{fbd.get('kind')}'")
            else:
                errs.extend(_verify_slice_contained(f"{path}.{fk}", fsd, fbd))
    return errs


def _merge_slice_bounds(ddb: dict[str, dict[str, Any]], sb: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    def _m(base: dict[str, Any], ov: dict[str, Any]) -> dict[str, Any]:
        if base.get("kind") == "composite_struct" and ov.get("kind") == "composite_struct":
            fields = dict(base.get("fields", {}))
            for fk, fv in ov.get("fields", {}).items():
                fields[fk] = _m(fields[fk], fv) if fk in fields else fv
            return {"kind": "composite_struct", "fields": fields}
        return ov
    return {k: (_m(ddb[k], sb[k]) if k in sb else ddb[k]) for k in ddb}


def _eval_constraint(expr_str: str, witness: dict[str, Any]) -> bool:
    env: dict[str, Any] = {}
    for k, v in witness.items():
        if isinstance(v, (int, bool)):
            env[k] = v
        elif isinstance(v, str):
            try:
                env[k] = Fraction(v)
            except Exception:
                env[k] = v
        elif isinstance(v, dict):
            class _NS:
                pass
            ns = _NS()
            for fk, fv in v.items():
                if isinstance(fv, str):
                    try:
                        setattr(ns, fk, Fraction(fv))
                    except Exception:
                        setattr(ns, fk, fv)
                else:
                    setattr(ns, fk, fv)
            env[k] = ns
        else:
            env[k] = v
    return bool(eval(expr_str, {"__builtins__": {"abs": abs, "min": min, "max": max}}, env))


def _witness_satisfies_slice(w: dict[str, Any], eff_bounds: dict[str, dict[str, Any]], sl_dcs: list[str]) -> bool:
    for pname, desc in eff_bounds.items():
        if pname not in w or _verify_witness_value(pname, w[pname], desc):
            return False
    for dc in sl_dcs:
        try:
            if not _eval_constraint(dc, w):
                return False
        except Exception:
            return False
    return True


def check_1_frozen_source_integrity(ctx: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    for line in ctx["sha_lines"]:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if len(parts) < 2:
            errs.append(f"Malformed SHA256SUMS line: {s!r}")
            continue
        expected_sha, rel_path = parts[0], parts[1].lstrip("./")
        fpath = SOURCE_DIR / rel_path
        if not fpath.exists():
            errs.append(f"Frozen source file missing: {fpath}")
            continue
        actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            errs.append(f"Frozen source SHA256 mismatch for {rel_path}: got {actual_sha[:12]} != expected {expected_sha[:12]}")
    return errs


def check_2_schema_and_shared_registries(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    errs: list[str] = []
    if plan.get("schema_version") != "us_specs_plan_v2":
        errs.append(f"Expected schema_version='us_specs_plan_v2', got {plan.get('schema_version')!r}")
    if "roots" in plan:
        errs.append("Legacy 58-DNA 'roots' key must not remain in us_specs_plan_v2")
    for k in REQUIRED_SHARED_KEYS:
        if k not in plan or not plan[k]:
            errs.append(f"Missing or empty shared registry key: {k!r}")
    return errs


def check_3_kernels_modes_and_sympy_forms(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    errs: list[str] = []
    kernels = plan.get("math_kernels", [])
    if not kernels:
        return ["math_kernels is empty"]
    seen_kids: set[str] = set()
    for k in kernels:
        kid = k["kernel_id"]
        if kid in seen_kids:
            errs.append(f"Duplicate kernel_id: {kid}")
        seen_kids.add(kid)
        modes = k.get("modes", [])
        if not modes:
            errs.append(f"{kid}: has no modes")
            continue
        seen_mids: set[str] = set()
        for m in modes:
            mid = m["mode_id"]
            if mid in seen_mids:
                errs.append(f"{kid}: duplicate mode_id {mid}")
            seen_mids.add(mid)
            syms = m.get("symbols", {})
            for grp in ("free_params", "derived_symbols"):
                for p in syms.get(grp, []):
                    if p.get("math_type") == "float":
                        errs.append(f"{kid}.{mid}.{grp}.{p.get('name')}: disallowed math_type 'float' (M12)")
            for fm in m.get("forms", []):
                fid = fm.get("form_id")
                kind = fm.get("form_kind")
                if kind == "sympy_expr":
                    expr_str = fm.get("expr", "")
                    if "|" in expr_str or "?" in expr_str:
                        errs.append(f"{kid}.{mid}.forms.{fid}: disallowed prose token ('|' or '?') in expr {expr_str!r}")
                    try:
                        sp.sympify(expr_str)
                    except Exception as exc:
                        errs.append(f"{kid}.{mid}.forms.{fid}: sympy.sympify failed on {expr_str!r}: {exc}")
                    if kid == "polynomial_algebra_and_functions" and mid == "poly_division_remainder_and_zeros" and fid == "poly_factored_zeros":
                        if "Product(" not in expr_str:
                            errs.append(f"{kid}.{mid}.forms.{fid}: must use degree-parametric Product(...) form (not hardcoded degree-3 factors), got {expr_str!r}")
                    if kid == "place_value_numeration" and mid == "compare_base10_quantities" and fid == "order_cmp":
                        if "Sum(" not in expr_str:
                            errs.append(f"{kid}.{mid}.forms.{fid}: must delineate lhs and rhs by base-10 place-value Sum(...), got {expr_str!r}")
                    if kid == "whole_add_sub" and mid == "multi_addend_chain" and fid == "as_chain":
                        if "Sum(" not in expr_str or "*" in expr_str:
                            errs.append(f"{kid}.{mid}.forms.{fid}: must use multiplication-free Sum(...) summation form (not sign-multiplier '*'), got {expr_str!r}")
                    if kid == "systems_of_equations_inequalities" and mid == "nonlinear_and_function_intersection_system" and fid == "lin_circle_sys":
                        if "(x - h)**2" not in expr_str or "(y - k)**2" not in expr_str:
                            errs.append(f"{kid}.{mid}.forms.{fid}: must support shifted circles (x - h)**2 + (y - k)**2 = r**2, got {expr_str!r}")
                elif kind == "typed_math_object":
                    if not isinstance(fm.get("fields"), dict) or not fm["fields"]:
                        errs.append(f"{kid}.{mid}.forms.{fid}: typed_math_object missing non-empty fields dict")
                else:
                    errs.append(f"{kid}.{mid}.forms.{fid}: unknown form_kind {kind!r}")
            if kid == "place_value_numeration" and mid == "compare_base10_quantities":
                fids = {fm.get("form_id") for fm in m.get("forms", [])}
                missing_pv_forms = {"lhs_base10_expansion", "rhs_base10_expansion"} - fids
                if missing_pv_forms:
                    errs.append(f"{kid}.{mid}: missing place-value expansion forms {sorted(missing_pv_forms)}")
                fp_names = {p.get("name") for p in m.get("symbols", {}).get("free_params", [])}
                if "repr_target" not in fp_names:
                    errs.append(f"{kid}.{mid}: missing 'repr_target' in free_params")
    return errs


def check_4_combinators_branch_free(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    errs: list[str] = []
    combs = plan.get("cv_combinators", [])
    kernel_ids = {k["kernel_id"] for k in plan.get("math_kernels", [])}
    seen: set[str] = set()
    for c in combs:
        cid = c.get("combinator_id", "")
        seen.add(cid)
        if cid not in REGISTERED_COMBINATORS:
            errs.append(f"Unregistered combinator_id: {cid!r}")
        if not isinstance(c.get("sample_prompt_shape"), str) or not c["sample_prompt_shape"].strip():
            errs.append(f"{cid}: missing non-empty sample_prompt_shape")
        blob = json.dumps(c)
        for kid in kernel_ids:
            if kid in blob:
                errs.append(f"{cid}: combinator definition references kernel_id {kid!r} (branch-free violation)")
    missing = REGISTERED_COMBINATORS - seen
    if missing:
        errs.append(f"Missing registered combinators: {sorted(missing)}")
    return errs


def check_5_complete_1893_lc_coverage(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    kg = ctx["kg"]
    errs: list[str] = []
    retired = set()
    for r in plan.get("retired_lcs", []):
        if isinstance(r, dict):
            std = r.get("standard") or r.get("node_id")
            if std and r.get("lc_uuid"):
                retired.add(f"{std}::{r['lc_uuid']}")
            elif r.get("binding"):
                retired.add(r["binding"])

    expected_digital: set[str] = set()
    expected_obs: set[str] = set()
    for nid, node in kg["nodes"].items():
        for lc in node.get("learning_components", []):
            bkey = f"{nid}::{lc['id']}"
            mode = lc.get("assessable_mode", "digital")
            if bkey in retired:
                continue
            if mode == "digital":
                expected_digital.add(bkey)
            elif mode == "classroom_observational":
                expected_obs.add(bkey)

    got_bindings = [b["binding"] for b in plan.get("lc_bindings", [])]
    if len(got_bindings) != len(set(got_bindings)):
        errs.append(f"Duplicate lc_bindings entries: total={len(got_bindings)}, unique={len(set(got_bindings))}")
    got_set = set(got_bindings)
    missing = sorted(expected_digital - got_set)
    extra = sorted(got_set - expected_digital)
    if missing:
        errs.append(f"Missing active digital LC bindings ({len(missing)}): {missing[:5]}")
    if extra:
        errs.append(f"Extra/retired/non-digital LC bindings ({len(extra)}): {extra[:5]}")
    obs_in_plan = len(plan.get("observational_lcs", []))
    if obs_in_plan != len(expected_obs):
        errs.append(f"observational_lcs count mismatch: plan={obs_in_plan} != kg={len(expected_obs)}")
    return errs


@functools.lru_cache(maxsize=2048)
def _is_sympy_tautology(expr_str: str) -> bool:
    """Return True if a sympy_expr Equality is identically true (LHS - RHS == 0)."""
    try:
        e = sp.sympify(expr_str)
    except Exception:
        return False
    if e is sp.S.true or e == True:  # noqa: E712
        return True
    if isinstance(e, sp.Equality):
        try:
            if sp.simplify(e.lhs - e.rhs) == 0:
                return True
        except Exception:
            return False
    return False


def check_6_task_shapes_role_maps_and_form_ids(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    errs: list[str] = []
    comb_idx = {c["combinator_id"]: c for c in plan.get("cv_combinators", [])}
    mode_idx: dict[tuple[str, str], dict[str, Any]] = {}
    valid_paths: set[str] = set()
    tautology_form_paths: dict[str, str] = {}
    sym_types: dict[str, str] = {}
    for k in plan.get("math_kernels", []):
        kid = k["kernel_id"]
        for m in k["modes"]:
            mid = m["mode_id"]
            mode_idx[(kid, mid)] = m
            for p in m["symbols"]["free_params"]:
                pp = f"{kid}.{mid}.symbols.free_params.{p['name']}"
                valid_paths.add(pp)
                sym_types[pp] = p.get("math_type", "")
            for p in m["symbols"]["derived_symbols"]:
                pp = f"{kid}.{mid}.symbols.derived_symbols.{p['name']}"
                valid_paths.add(pp)
                sym_types[pp] = p.get("math_type", "")
            for fm in m["forms"]:
                fpath = f"{kid}.{mid}.forms.{fm['form_id']}"
                valid_paths.add(fpath)
                if fm.get("form_kind") == "sympy_expr" and _is_sympy_tautology(fm.get("expr", "")):
                    tautology_form_paths[fpath] = fm.get("expr", "")
            for pr in m["properties"]:
                valid_paths.add(f"{kid}.{mid}.properties.{pr['name']}")
            for st in m["step_trace"]:
                valid_paths.add(f"{kid}.{mid}.step_trace.{st['step_id']}")
            for mc in m.get("misconceptions_contract", []):
                valid_paths.add(f"{kid}.{mid}.misconceptions.{mc['id']}")

    # US-OD-06 proof LCs explicitly migrated by owner to pure-math SymPy combinators
    pure_math_sympy_proof_lcs = {
        "G-GMD.A.1::e19d5ffa-5eb9-5a2b-bd02-313130cf64f5",
        "G-GMD.A.2::ef463c26-ba1a-57b8-bda8-b97b517a16e9",
        "A-REI.A.1::de269aab-89f6-5481-8797-95ddf47b9207",
        "A-REI.A.1::db1eb670-30ed-5d2a-8bac-90e702c98374",
        "A-REI.A.1::dec67faf-4ddd-5268-94b7-7462b854dce7",
        "A-REI.A.1::62944522-a118-54ed-9fa5-c7c14ec2e644",
        "A-REI.B.4a::ab37d378-5ce6-5257-87e0-0c433a48c1be",
        "N-RN.A.2::3a9714ff-2444-5e8a-8eef-21d87a18dc7c",
        "N-RN.A.2::8670f59b-88ae-5d4d-a39b-e3f8eda0de94",
        "G-GPE.B.5::6e0022cf-5bb7-5e45-82a3-16393b654a9a",
        "A-APR.C.4::a7ca0993-af5e-5c4f-94d2-c1d931f6a547",
        "G-GMD.A.1::87046098-2a74-5ba0-998c-6d34f6a54c4f",
        "G-CO.C.9::d64d2670-ca26-5a42-af62-cf9df6ab31d0",
        "G-CO.C.9::149725fd-e837-5920-bd76-e9a8c5848884",
        "G-CO.C.9::99c8963e-2819-5dc9-b514-e1571e42bc7e",
        "G-CO.C.9::e0527fe1-add0-5cda-9da9-fcdeeb27afa8",
        "G-CO.C.9::039c1af8-ca06-5489-b458-a82b62890e7c",
        "G-CO.C.9::dcfc3f7f-5956-5cce-847d-eb66270bd307",
        "G-CO.C.9::70c78d2a-f7f6-5610-b7ce-1f7bf08041e9",
        "G-CO.C.9::810a8c70-1d3e-561d-94cc-2906647e3011",
        "G-CO.C.9::6fae1902-c345-52eb-bd05-7e0d3b6769ce",
        "G-GPE.A.1::a5dc03f6-bf53-5daf-ac19-173d97218c17",
        "G-GPE.A.3::2b1c7d26-ed85-50cc-b920-04bf571667de",
        "G-GPE.A.3::f6847772-0c80-59e6-a0dd-70ebe73c9344",
        "G-GPE.B.4::5926d81a-f01e-5c8b-9ae9-e0c261fe5687",
        "G-GPE.B.4::ce8cd91e-7d66-5511-96fa-3e75b06b2eec",
        "G-GPE.B.4::9f361543-68e4-5b9e-9a76-1293998e9aa2",
        "G-GPE.B.4::845f6e99-0113-5571-85f5-51845b3b0775",
        "G-GPE.B.4::5e2639fe-c3ee-5436-ac24-99ae5793bb55",
        "A-REI.C.5::0c5dbe5b-eb42-5e3f-a345-2c1982961790",
        "A-REI.C.5::1eba2459-09b5-5633-b32b-db28212d846b",
        "8.G.B.6::54ee8a5e-cef6-5f6e-b5eb-0290648f1fe3",
        "8.G.B.6::9ca7bb46-66c1-5951-83b6-644359a0b555",
        "G-SRT.C.8::c50e0c6a-34bb-5f95-909e-2a158c9f2cdd",
        "G-SRT.C.8::c36dea07-04d9-51f0-919b-ed43ec345d6c",
        "G-SRT.D.10::307615c2-ff78-5c77-aa1c-d4f5c8891fd1",
        "G-SRT.D.10::d531c829-edce-5f6e-92a6-bb614255f9cb",
        "G-SRT.D.9::e63ee628-3eb1-5fba-a2a1-0de043bf101e",
        # trigonometric_functions_and_identities (US-OD-20: pure-math SymPy identity models)
        "F-TF.C.8::701f11cd-130e-58eb-8563-0799d0d46ef8",
        "F-TF.C.9::0b02e7de-4ba2-56d0-97c9-e8143edb3c7f",
    }
    proof_lcs = {
        f"{r['standard']}::{r['lc_uuid']}"
        for r in plan.get("component_proof_lc_registry", [])
        if "standard" in r and "lc_uuid" in r
    } - pure_math_sympy_proof_lcs

    for b in plan.get("lc_bindings", []):
        bkey = b["binding"]
        lc_low = b.get("lc_description", "").lower()
        tshapes = b.get("task_shapes", [])
        if not tshapes:
            errs.append(f"{bkey}: has no task_shapes")
            continue
        if b.get("grade") == "K" and b.get("k_stem_max_words") != 12:
            errs.append(f"{bkey}: Grade K binding missing k_stem_max_words=12 (US-OD-11)")
        if "Ö2" in b.get("lc_description", "") or "Ö2" in b.get("standard_description", ""):
            errs.append(f"{bkey}: corrupted glyph 'Ö2' leaked (US-OD-19)")

        dag_modes_seen: set[str] = set()
        for ts in tshapes:
            ts_id = ts["id"]
            krefs = ts.get("kernel_refs", [])
            if not krefs:
                errs.append(f"{bkey}.{ts_id}: empty kernel_refs")
                continue
            for kr in krefs:
                if (kr["kernel"], kr["mode"]) not in mode_idx:
                    errs.append(f"{bkey}.{ts_id}: dangling kernel_ref {kr}")
            cid = ts.get("combinator_id")
            cobj = comb_idx.get(cid)
            if cobj is None:
                errs.append(f"{bkey}.{ts_id}: unknown combinator_id {cid!r}")
                continue
            if ts.get("answer_contract") not in cobj["compatible_answer_contracts"]:
                errs.append(f"{bkey}.{ts_id}: answer_contract {ts.get('answer_contract')!r} incompatible with {cid!r}")
            if ts.get("required_answer_form") not in cobj["compatible_answer_forms"]:
                errs.append(f"{bkey}.{ts_id}: required_answer_form {ts.get('required_answer_form')!r} incompatible with {cid!r}")
            if ts.get("composition") == "compose" and cobj.get("arity") == "single_state":
                errs.append(f"{bkey}.{ts_id}: composition='compose' incompatible with single_state combinator {cid!r}")

            rmap = ts.get("role_map", {})
            for slot in cobj["input_interface"]:
                if slot not in rmap:
                    errs.append(f"{bkey}.{ts_id}: missing required role_map slot {slot!r}")
            if cid == "sympy.solve_for":
                tlist = rmap.get("target")
                if not isinstance(tlist, list) or not tlist:
                    errs.append(f"{bkey}.{ts_id}: sympy.solve_for role_map['target'] must be non-empty list")
                else:
                    for tp in tlist:
                        if tp not in valid_paths:
                            errs.append(f"{bkey}.{ts_id}: undeclared target path {tp!r}")
                expr_ref = rmap.get("expr")
                if isinstance(expr_ref, str) and expr_ref in tautology_form_paths:
                    errs.append(
                        f"{bkey}.{ts_id}: sympy.solve_for must not bind tautological identity form "
                        f"{expr_ref!r} ({tautology_form_paths[expr_ref]!r})"
                    )
            if "constraint_property" in rmap and str(rmap["constraint_property"]).endswith(".properties.fluency_target"):
                errs.append(f"{bkey}.{ts_id}: role_map['constraint_property'] must not bind fluency_target")
            if cid == "custom.proof_or_construction_dag":
                dm = ts.get("dag_mode")
                if dm not in VALID_DAG_MODES:
                    errs.append(f"{bkey}.{ts_id}: invalid dag_mode {dm!r}")
                else:
                    dag_modes_seen.add(dm)

            # Explicit form_id required on single-ref multi-form modes + form_id <-> role_map parity
            if len(krefs) == 1:
                mk0 = f"{krefs[0]['kernel']}.{krefs[0]['mode']}"
                m0 = mode_idx.get((krefs[0]["kernel"], krefs[0]["mode"]))
                if m0 and len(m0["forms"]) > 1:
                    fid = ts.get("form_id")
                    valid_fids = {fm["form_id"] for fm in m0["forms"]}
                    if fid not in valid_fids:
                        errs.append(f"{bkey}.{ts_id}: multi-form mode {mk0} requires explicit valid form_id, got {fid!r}")
                    else:
                        for slot, val in rmap.items():
                            if isinstance(val, str) and val.startswith(f"{mk0}.forms."):
                                rm_fid = val.split(f"{mk0}.forms.", 1)[1]
                                if rm_fid != fid:
                                    errs.append(f"{bkey}.{ts_id}: form_id={fid!r} disagrees with role_map[{slot!r}] form {rm_fid!r}")
                    # Form/operation parity on decimal_four_ops
                    if krefs[0]["kernel"] == "decimal_and_signed_rational_ops" and krefs[0]["mode"] == "decimal_four_ops":
                        if ("multipl" in lc_low or "divid" in lc_low) and not ("add" in lc_low or "subtract" in lc_low):
                            if fid not in ("dec_mul_div", "dec_div", "dec_pv_combine", "dec_dist"):
                                errs.append(f"{bkey}.{ts_id}: multiply/divide decimal LC bound to form_id={fid!r}, expected one of dec_mul_div/dec_div/dec_pv_combine/dec_dist")
                    # Form parity on quadratic_equations_inequalities_roots for explicit quadratic-formula LCs
                    if krefs[0]["kernel"] == "quadratic_equations_functions" and krefs[0]["mode"] == "quadratic_equations_inequalities_roots":
                        if "quadratic formula" in lc_low and fid != "quad_formula":
                            errs.append(f"{bkey}.{ts_id}: quadratic formula LC bound to form_id={fid!r}, expected 'quad_formula'")
                    # Form parity on rational_expr_ops_and_asymptote_graphs for A-APR.D.7 binary rational ops
                    if b.get("standard") == "A-APR.D.7" and krefs[0]["kernel"] == "rational_and_radical_equations_functions" and krefs[0]["mode"] == "rational_expr_ops_and_asymptote_graphs":
                        if "closed under" not in lc_low:
                            exp_rat_fid = (
                                "rat_add" if lc_low.startswith("add ")
                                else "rat_sub" if lc_low.startswith("subtract ")
                                else "rat_mul" if lc_low.startswith("multiply ")
                                else "rat_div" if lc_low.startswith("divide ")
                                else None
                            )
                            if exp_rat_fid and fid != exp_rat_fid:
                                errs.append(f"{bkey}.{ts_id}: A-APR.D.7 binary rational-op LC bound to form_id={fid!r}, expected {exp_rat_fid!r}")

            if bkey == "A-APR.D.7::c3f93ac2-90ea-5eaa-948f-31cf80a446a0":
                fids = {ts.get("form_id") for ts in tshapes}
                need_rat = {"rat_add", "rat_sub", "rat_mul", "rat_div"}
                if not need_rat.issubset(fids):
                    errs.append(f"{bkey}: A-APR.D.7 closure LC missing binary op forms {sorted(need_rat - fids)}")

            # Inverse variation / reciprocal / rational graphing & asymptote LCs on rational_expr_ops_and_asymptote_graphs
            if b.get("standard") == "F-IF.C.7d" and any(
                kr["kernel"] == "rational_and_radical_equations_functions" and kr["mode"] == "rational_expr_ops_and_asymptote_graphs"
                for kr in krefs
            ):
                mk_rat = "rational_and_radical_equations_functions.rational_expr_ops_and_asymptote_graphs"
                exp_fid = "inv_var_graph" if "inverse variation" in lc_low else ("recip_graph" if "reciprocal" in lc_low else "rat_form")
                if ts.get("form_id") != exp_fid:
                    errs.append(f"{bkey}.{ts_id}: F-IF.C.7d LC expected form_id={exp_fid!r}, got {ts.get('form_id')!r}")
                tgts = rmap.get("target", [])
                if f"{mk_rat}.symbols.derived_symbols.simplified" in tgts:
                    errs.append(f"{bkey}.{ts_id}: F-IF.C.7d graphing/asymptote LC must target asymptotes/zeros/end_behavior, not simplified")
                if "end behavior" in lc_low and f"{mk_rat}.symbols.derived_symbols.end_behavior" not in tgts:
                    errs.append(f"{bkey}.{ts_id}: F-IF.C.7d end-behavior LC must include derived_symbols.end_behavior in target")
                op_vals = ts.get("mode_dd_specs", {}).get(mk_rat, {}).get("dd_bounds", {}).get("operation", {}).get("values", [])
                if op_vals != ["analyze_graph"]:
                    errs.append(f"{bkey}.{ts_id}: F-IF.C.7d LC must scope operation=['analyze_graph'], got {op_vals}")

            # A-REI.A.2::50e80b33 extraneous solutions LC must cover both rat_eq & rad_eq (n=2) targeting extraneous_roots with extraneous_mode=['required']
            if bkey == "A-REI.A.2::50e80b33-1c0f-5235-a050-ad43976cf7bf":
                mk_rad = "rational_and_radical_equations_functions.rational_and_radical_eq_ineq_graphs"
                fids = {t.get("form_id") for t in tshapes}
                if fids != {"rat_eq", "rad_eq"}:
                    errs.append(f"{bkey}: A-REI.A.2 extraneous-solutions LC must bind both rat_eq and rad_eq, got {sorted(fids)}")
                if rmap.get("solution_space") != f"{mk_rad}.symbols.derived_symbols.extraneous_roots":
                    errs.append(f"{bkey}.{ts_id}: A-REI.A.2 extraneous-solutions LC must bind solution_space=extraneous_roots, got {rmap.get('solution_space')!r}")
                em_vals = ts.get("mode_dd_specs", {}).get(mk_rad, {}).get("dd_bounds", {}).get("extraneous_mode", {}).get("values", [])
                if em_vals != ["required"]:
                    errs.append(f"{bkey}.{ts_id}: A-REI.A.2 extraneous-solutions LC must scope extraneous_mode=['required'], got {em_vals}")

            # Non-real / complex quadratic LC contract hygiene (A-REI.B.4b, N-CN.C.7)
            if bkey == "A-REI.B.4b::b02f70c9-aede-5830-8b6a-dd773855a654":
                tgt = rmap.get("target", [])
                if ts.get("answer_contract") != "categorical" or "quadratic_equations_functions.quadratic_equations_inequalities_roots.properties.root_nature" not in tgt:
                    errs.append(f"{bkey}.{ts_id}: non-real recognition LC must target properties.root_nature with answer_contract='categorical'")
            if bkey in (
                "A-REI.B.4b::4de94e49-bb1a-5fad-b374-2a43ae5eaff7",
                "A-REI.B.4b::545af8f5-0112-5f48-bdef-c774ff0781ee",
                "A-REI.B.4b::a3676bf1-3bc9-51a7-9d6b-508c365b45a1",
                "N-CN.C.7::d822a3cc-0e07-5871-9344-0b1a3d830c43",
            ):
                if ts.get("answer_contract") != "complex_number" or ts.get("required_answer_form") != "standard_complex":
                    errs.append(f"{bkey}.{ts_id}: complex quadratic solving LC must use complex_number/standard_complex, got {ts.get('answer_contract')!r}/{ts.get('required_answer_form')!r}")
                qcell = ts.get("mode_dd_specs", {}).get("quadratic_equations_functions.quadratic_equations_inequalities_roots", {})
                has_neg_disc = any("b*b - 4*a*c < 0" in c for c in qcell.get("domain_constraints", [])) or any(
                    any("b*b - 4*a*c < 0" in c for c in sl.get("slice_constraints", []))
                    for sl in qcell.get("dd_slices", [])
                )
                if not has_neg_disc:
                    errs.append(f"{bkey}.{ts_id}: complex quadratic LC missing explicit 'b*b - 4*a*c < 0' constraint/slice")

            # Pure-math FTA contracts (US-OD-20: proof terms deferred to Stage B; FTA in pure math)
            if bkey == "N-CN.C.9::b4c01042-df5d-57ca-b398-fdc29b74abbc":
                if ts.get("form_id") != "poly_fta" or cid == "custom.proof_or_construction_dag":
                    errs.append(f"{bkey}.{ts_id}: N-CN.C.9 general FTA LC must bind pure-math form_id='poly_fta', got form_id={ts.get('form_id')!r}, comb={cid!r}")
            if bkey == "N-CN.C.9::b27ddfeb-10f2-55a0-b836-be1a23a07659":
                if ts.get("form_id") != "quad_fta_factor" or cid == "custom.proof_or_construction_dag":
                    errs.append(f"{bkey}.{ts_id}: N-CN.C.9 quadratic FTA LC must bind pure-math form_id='quad_fta_factor' (US-OD-20), got form_id={ts.get('form_id')!r}, comb={cid!r}")
            if bkey == "A-REI.B.4a::ab37d378-5ce6-5257-87e0-0c433a48c1be":
                if cid != "sympy.simplify_or_convert" or ts.get("form_id") != "quad_formula":
                    errs.append(f"{bkey}.{ts_id}: A-REI.B.4a quadratic formula derivation LC must use sympy.simplify_or_convert on quad_formula (US-OD-20), got comb={cid!r}, form_id={ts.get('form_id')!r}")
            if bkey == "N-RN.A.2::3a9714ff-2444-5e8a-8eef-21d87a18dc7c":
                if cid != "sympy.simplify_or_convert" or ts.get("form_id") != "exp_power_of_quotient":
                    errs.append(f"{bkey}.{ts_id}: N-RN.A.2 power-of-quotient LC must use sympy.simplify_or_convert on exp_power_of_quotient (no proof DAG), got comb={cid!r}, form_id={ts.get('form_id')!r}")
            if bkey == "N-RN.A.2::8670f59b-88ae-5d4d-a39b-e3f8eda0de94":
                if cid != "sympy.simplify_or_convert" or ts.get("form_id") != "exp_quotient_of_powers":
                    errs.append(f"{bkey}.{ts_id}: N-RN.A.2 quotient-of-powers LC must use sympy.simplify_or_convert on exp_quotient_of_powers (no proof DAG), got comb={cid!r}, form_id={ts.get('form_id')!r}")
            if bkey == "8.NS.A.1::7608d2f3-4578-504c-921c-93bb703fc9a1":
                if ts.get("form_id") != "repeating_decimal_to_rational":
                    errs.append(f"{bkey}.{ts_id}: 8.NS.A.1 repeating-decimal conversion LC must bind repeating_decimal_to_rational, got {ts.get('form_id')!r}")
            if bkey in (
                "8.NS.A.1::796584cf-96ab-559a-8e86-322d95757ea3",
                "8.NS.A.1::1de87160-702a-506b-b403-fd5f890b0782",
                "8.NS.A.1::ab61aaed-db50-5b2d-8030-4f7ded710083",
            ):
                if ts.get("form_id") != "rational_ratio_decimal":
                    errs.append(f"{bkey}.{ts_id}: 8.NS.A.1 rational/decimal LC must bind rational_ratio_decimal (not root_irrational), got {ts.get('form_id')!r}")
            if bkey == "8.EE.A.2::5c1fe43a-aaa6-5077-95f6-48ebc1f9d623":
                if ts.get("form_id") != "root_classify":
                    errs.append(f"{bkey}.{ts_id}: 8.EE.A.2 sqrt(2) irrational LC must bind root_classify (not root_irrational), got {ts.get('form_id')!r}")
            if bkey in (
                "8.NS.A.2::bac2efb6-afa7-518d-be33-714f3a956905",
                "8.NS.A.2::e96d5914-1b25-5d07-80e5-ce0d9fdf863f",
            ):
                if ts.get("form_id") != "rational_bracket_bounds":
                    errs.append(f"{bkey}.{ts_id}: 8.NS.A.2 rational bracketing LC must bind rational_bracket_bounds (not root_irrational), got {ts.get('form_id')!r}")

            # coordinate_geometry_and_conics Stage A pure-math contracts (US-OD-20 + owner review)
            if any(kr["kernel"] == "coordinate_geometry_and_conics" for kr in krefs):
                if cid == "custom.proof_or_construction_dag":
                    errs.append(f"{bkey}.{ts_id}: coordinate_geometry_and_conics must not use custom.proof_or_construction_dag (US-OD-20)")
            if bkey == "6.G.A.3::9dbe375b-d5bf-56e9-9980-9d21682bf1da":
                mk_c = "coordinate_geometry_and_conics.cartesian_points_axes_and_orthogonal_polygons"
                plen = ts.get("mode_dd_specs", {}).get(mk_c, {}).get("dd_bounds", {}).get("pts", {}).get("fields", {}).get("length", {})
                if ts.get("form_id") != "polygon_vertices" or plen.get("min") != 3 or plen.get("max") != 4:
                    errs.append(f"{bkey}.{ts_id}: 6.G.A.3 polygon plotting LC must bind polygon_vertices with pts.length in [3, 4], got form_id={ts.get('form_id')!r}, length={plen!r}")
            if bkey in (
                "6.G.A.3::fcb8e3dc-5656-5f3d-ab79-32a8a67c913f",
                "6.G.A.3::418d3f5e-b571-5056-a7bf-88f3acecc18f",
                "6.G.A.3::d07119b2-8552-57f9-9bfb-cd9a685d930f",
                "6.NS.C.8::1ba53b4c-32e9-5cd5-8ee2-6b595e72aa46",
            ):
                mk_d = "coordinate_geometry_and_conics.distance_partition_area_and_coord_proofs"
                dcs_g6 = ts.get("mode_dd_specs", {}).get(mk_d, {}).get("domain_constraints", [])
                if ts.get("form_id") != "dist_2d" or "(p1.x == p2.x) != (p1.y == p2.y)" not in dcs_g6:
                    errs.append(f"{bkey}.{ts_id}: G6 axis-aligned distance LC must bind dist_2d with '(p1.x == p2.x) != (p1.y == p2.y)'")
            if bkey == "6.NS.C.6b::ef1f09b2-f01e-5045-8446-28d6c9f74463":
                if ts.get("form_id") != "point_sign_quadrant" or ts.get("answer_contract") != "categorical":
                    errs.append(f"{bkey}.{ts_id}: 6.NS.C.6b quadrant LC must bind point_sign_quadrant with answer_contract='categorical'")
            if b.get("standard") == "G-GPE.B.4":
                if cid != "sympy.compare_relation" or not any(kr["mode"] == "coord_geometric_relationships" for kr in krefs):
                    errs.append(f"{bkey}.{ts_id}: G-GPE.B.4 LC must use sympy.compare_relation on coord_geometric_relationships, got comb={cid!r}")
            if b.get("standard") == "G-GPE.B.7":
                if cid != "sympy.compose_eval" or ts.get("composition") != "compose":
                    errs.append(f"{bkey}.{ts_id}: G-GPE.B.7 LC must use multi-step sympy.compose_eval (dist_2d -> area_perimeter_2d), got comb={cid!r}")

            # answer_contract <-> target symbol math-type hygiene (prevents narrow/mismatched combinator traps)
            if cid == "custom.order_or_generate_sequence":
                st = rmap.get("sequence_target", "")
                if isinstance(st, str) and sym_types.get(st) in ("int", "Fraction", "Decimal", "bool", "str_enum"):
                    errs.append(f"{bkey}.{ts_id}: custom.order_or_generate_sequence targets scalar symbol {st!r} ({sym_types[st]})")
            elif cid == "sympy.factor":
                tf = rmap.get("target_form", "")
                if isinstance(tf, str) and sym_types.get(tf) in ("int", "Fraction", "Decimal"):
                    errs.append(f"{bkey}.{ts_id}: sympy.factor targets numeric scalar {tf!r} ({sym_types[tf]})")

        if bkey in proof_lcs:
            need = {"missing_step_or_reason", "order_steps", "diagnose_step_error"}
            if not need.issubset(dag_modes_seen):
                errs.append(f"{bkey}: US-OD-06 proof LC missing dag_modes {sorted(need - dag_modes_seen)}")

        if bkey == "8.EE.A.4::2687e8fb-2c68-509e-8ca5-56ca08ba3999":
            fids = {ts.get("form_id") for ts in tshapes}
            need_sci = {"sci_add", "sci_sub", "sci_mul", "sci_div"}
            if not need_sci.issubset(fids):
                errs.append(f"{bkey}: 8.EE.A.4 four-ops LC missing scientific-notation operation forms {sorted(need_sci - fids)}")
        if bkey == "N-RN.B.3::abd58ddd-8456-51c4-ad20-f0f7b2e2046b":
            fids = {ts.get("form_id") for ts in tshapes}
            need_cl = {"closure_rat_rat", "closure_rat_rat_mul"}
            if not need_cl.issubset(fids):
                errs.append(f"{bkey}: N-RN.B.3 rational closure LC missing addition/multiplication forms {sorted(need_cl - fids)}")
            for ts in tshapes:
                if ts.get("answer_contract") != "categorical":
                    errs.append(f"{bkey}.{ts['id']}: N-RN.B.3 rational closure LC must use categorical answer_contract, got {ts.get('answer_contract')!r}")
        if bkey == "8.EE.A.1::95a6521a-e945-576b-9934-ce4039978c77":
            fids = {ts.get("form_id") for ts in tshapes}
            need_exp = {
                "exp_product_of_powers",
                "exp_quotient_of_powers",
                "exp_power_of_power",
                "exp_power_of_product",
                "exp_power_of_quotient",
                "exp_zero_negative",
            }
            if not need_exp.issubset(fids):
                errs.append(f"{bkey}: 8.EE.A.1 integer exponent properties LC missing forms {sorted(need_exp - fids)}")
        if bkey == "N-RN.A.2::6da65e4a-adb6-5c09-8c4a-da0116b4fe3c":
            fids = {ts.get("form_id") for ts in tshapes}
            need_exp = {
                "exp_product_of_powers",
                "exp_quotient_of_powers",
                "exp_power_of_power",
                "exp_power_of_product",
                "exp_power_of_quotient",
            }
            if not need_exp.issubset(fids):
                errs.append(f"{bkey}: N-RN.A.2 algebraic exponent properties LC missing forms {sorted(need_exp - fids)}")
        if bkey == "8.EE.A.3::97d917b6-9905-55d0-982c-0be3b3ed40d5":
            has_cmp = any(ts.get("combinator_id") == "sympy.compare_relation" and ts.get("form_id") == "sci_compare" for ts in tshapes)
            has_ratio = any(ts.get("combinator_id") == "sympy.solve_for" and ts.get("form_id") == "sci_mul_div" for ts in tshapes)
            if not (has_cmp and has_ratio):
                errs.append(f"{bkey}: 8.EE.A.3 relative-size comparison LC must bind both sympy.compare_relation(sci_compare) and sympy.solve_for(sci_mul_div)")
        if bkey == "8.NS.A.1::a622aa0e-33a5-58ab-bb11-cf04a00dce0c":
            fids = {ts.get("form_id") for ts in tshapes}
            need_cls = {"root_classify", "rational_ratio_decimal", "pi_multiple_classify"}
            if not need_cls.issubset(fids):
                errs.append(f"{bkey}: 8.NS.A.1 irrational-identification LC missing concrete classification forms {sorted(need_cls - fids)}")

        if any(kr["kernel"] == "whole_mult_div" for ts in tshapes for kr in ts.get("kernel_refs", [])):
            if "relationship between multiplication and division" in lc_low:
                if not any(ts.get("combinator_id") == "sympy.equiv_model" for ts in tshapes):
                    errs.append(f"{bkey}: whole_mult_div LC referencing relationship between multiplication and division must include a sympy.equiv_model task_shape")
            if "place value" in lc_low:
                has_pv = any(
                    ts.get("form_id") in ("pv_tens_mult", "pv_partial_quotient_exact", "pv_partial_quotient")
                    or "place_value_decompose" in ts.get("mode_dd_specs", {}).get("whole_mult_div.mult_div_exact", {}).get("dd_bounds", {}).get("property_focus", {}).get("values", [])
                    for ts in tshapes
                )
                if not has_pv:
                    errs.append(f"{bkey}: whole_mult_div LC referencing place value must include a place-value task_shape")
            if "properties of operations" in lc_low:
                fids = {ts.get("form_id") for ts in tshapes}
                is_div = ("divide" in lc_low or "quotient" in lc_low) and "multiply" not in lc_low
                if is_div:
                    if not (fids & {"dist_div_exact", "dist_div"}):
                        errs.append(f"{bkey}: whole_mult_div division LC referencing properties of operations must include dist_div_exact or dist_div")
                else:
                    need_fids = {"dist_partial", "comm_mult", "assoc_mult"}
                    if not need_fids.issubset(fids):
                        errs.append(f"{bkey}: whole_mult_div multiplication LC referencing properties of operations missing forms {sorted(need_fids - fids)}")

        # Multi-clause coverage on 5.NBT.B.7 decimals and 6.EE.A.3-4 linear expressions
        if b.get("standard") == "5.NBT.B.7":
            fids = {ts.get("form_id") for ts in tshapes}
            if "relationship between addition and subtraction" in lc_low:
                if not any(ts.get("combinator_id") == "sympy.equiv_model" for ts in tshapes):
                    errs.append(f"{bkey}: 5.NBT.B.7 LC referencing relationship between addition and subtraction must include sympy.equiv_model")
            if "place value" in lc_low and "dec_pv_combine" not in fids:
                errs.append(f"{bkey}: 5.NBT.B.7 LC referencing place value must include form_id='dec_pv_combine'")
            if "properties of operations" in lc_low and not (fids & {"dec_comm_assoc", "dec_dist"}):
                errs.append(f"{bkey}: 5.NBT.B.7 LC referencing properties of operations must include dec_comm_assoc or dec_dist")
        if b.get("standard") in ("6.EE.A.3", "6.EE.A.4"):
            fids = {ts.get("form_id") for ts in tshapes}
            if "associative property" in lc_low and "lin_assoc" not in fids:
                errs.append(f"{bkey}: {b.get('standard')} associative LC must include form_id='lin_assoc'")
            if "commutative property" in lc_low and "lin_comm" not in fids:
                errs.append(f"{bkey}: {b.get('standard')} commutative LC must include form_id='lin_comm'")
            if "properties of operations" in lc_low and not {"lin_comm", "lin_assoc", "lin_equiv"}.issubset(fids):
                errs.append(f"{bkey}: {b.get('standard')} properties-of-operations LC missing forms {sorted({'lin_comm', 'lin_assoc', 'lin_equiv'} - fids)}")

        # US-OD-20: 5.NF.A.2 benchmark-fraction LCs use exact benchmark set + inequality evaluation (sympy.compare_relation), never custom.resample_or_estimate
        if b.get("standard") == "5.NF.A.2" and "benchmark fractions" in lc_low:
            for ts in tshapes:
                if ts.get("combinator_id") != "sympy.compare_relation" or ts.get("form_id") != "frac_benchmark_ineq":
                    errs.append(f"{bkey}.{ts['id']}: US-OD-20 benchmark-fraction LC must use combinator_id='sympy.compare_relation' and form_id='frac_benchmark_ineq'")
                bcell = ts.get("mode_dd_specs", {}).get("fraction_arithmetic.fraction_decompose_add_sub", {})
                bvals = set(bcell.get("dd_bounds", {}).get("benchmark", {}).get("values", []))
                expected_benchmarks = {"1/2", "1/3", "1/4", "3/4", "2/3"}
                if bvals != expected_benchmarks:
                    errs.append(f"{bkey}.{ts['id']}: US-OD-20 benchmark values {sorted(bvals)} != {sorted(expected_benchmarks)}")

        # 4.NF.B.3 / 4.NF.B.4a unit-fraction-sum LCs must use fraction_unit_decomposition with unit_sum_eq + all_terms_unit_fraction
        if "sum of fraction 1/b" in lc_low or "sum of fractions 1/b" in lc_low:
            has_unit_sum_equiv = any(
                ts.get("combinator_id") == "sympy.equiv_model"
                and ts.get("form_id") == "unit_sum_eq"
                and any(kr["mode"] == "fraction_unit_decomposition" for kr in ts.get("kernel_refs", []))
                and str(ts.get("role_map", {}).get("constraint_property", "")).endswith(".properties.all_terms_unit_fraction")
                for ts in tshapes
            )
            if not has_unit_sum_equiv:
                errs.append(f"{bkey}: unit-fraction-sum LC must include a sympy.equiv_model task_shape on fraction_unit_decomposition (form_id='unit_sum_eq', constraint_property='...all_terms_unit_fraction')")
            if b.get("standard") == "4.NF.B.3":
                has_unit_sum_compose = any(
                    ts.get("combinator_id") == "sympy.solve_for"
                    and ts.get("form_id") == "unit_sum_eq"
                    and any(kr["mode"] == "fraction_unit_decomposition" for kr in ts.get("kernel_refs", []))
                    and "fraction_arithmetic.fraction_unit_decomposition.symbols.derived_symbols.composed_frac" in ts.get("role_map", {}).get("target", [])
                    for ts in tshapes
                )
                if not has_unit_sum_compose:
                    errs.append(f"{bkey}: 4.NF.B.3 unit-fraction-sum LC must also include a sympy.solve_for task_shape composing 1/b + ... + 1/b -> composed_frac")

        # relations_and_function_concepts target/contract alignment: 8.F.A.1 function tests & F-IF.A.2 Evaluate LCs
        if b.get("standard") == "8.F.A.1":
            for ts in tshapes:
                tgts = ts.get("role_map", {}).get("target", [])
                if ts.get("answer_contract") != "categorical" or not any(
                    t.endswith(".is_function") or t.endswith(".relation_class") for t in tgts
                ):
                    errs.append(f"{bkey}.{ts['id']}: 8.F.A.1 function-identification LC must target is_function/relation_class with answer_contract='categorical'")
        if b.get("standard") == "F-IF.A.2" and lc_low.startswith("evaluate "):
            for ts in tshapes:
                tgts = ts.get("role_map", {}).get("target", [])
                if not any(t.endswith(".output_y") for t in tgts):
                    errs.append(f"{bkey}.{ts['id']}: F-IF.A.2 Evaluate LC must target output_y, got {tgts}")

        # F-BF.A.1 / F-BF.A.1a component routing hygiene: recursive-process LCs use sequences_and_series recursive forms;
        # single-function F-BF.A.1 / F-BF.A.1a modeling LCs must not be forced into two-function combine_compose_and_model_functions
        if b.get("standard") in ("F-BF.A.1", "F-BF.A.1a"):
            for ts in tshapes:
                if any(kr["mode"] == "combine_compose_and_model_functions" for kr in ts.get("kernel_refs", [])):
                    errs.append(f"{bkey}.{ts['id']}: single-function {b.get('standard')} LC must not bind two-function combine_compose_and_model_functions")
            if "recursive process" in lc_low:
                fids = {ts.get("form_id") for ts in tshapes}
                uses_seq = all(
                    all(kr["kernel"] == "sequences_and_series" and kr["mode"] == "arithmetic_geometric_recursive_explicit" for kr in ts.get("kernel_refs", []))
                    for ts in tshapes
                )
                if not uses_seq:
                    errs.append(f"{bkey}: F-BF.A.1a recursive-process LC must bind sequences_and_series.arithmetic_geometric_recursive_explicit")
                if "quadratic" in lc_low:
                    if "seq_quad_rec" not in fids:
                        errs.append(f"{bkey}: quadratic recursive-process LC must include form_id='seq_quad_rec'")
                elif "linear or exponential" in lc_low:
                    if not {"seq_arith_rec", "seq_geom_rec"}.issubset(fids):
                        errs.append(f"{bkey}: linear/exponential recursive-process LC must include seq_arith_rec and seq_geom_rec")
                else:
                    if not {"seq_arith_rec", "seq_geom_rec", "seq_quad_rec"}.issubset(fids):
                        errs.append(f"{bkey}: general recursive-process LC must include seq_arith_rec, seq_geom_rec, and seq_quad_rec")

        # F-BF.B.3 pure-math transformation & parity routing hygiene
        if b.get("standard") == "F-BF.B.3":
            mk_t = "function_building_transformations_inverses.function_transformations_and_parity"
            fids = {ts.get("form_id") for ts in tshapes}
            if "even and odd" in lc_low:
                if not {"func_parity_even", "func_parity_odd"}.issubset(fids):
                    errs.append(f"{bkey}: F-BF.B.3 parity LC must include both func_parity_even and func_parity_odd, got {sorted(fids)}")
                for ts in tshapes:
                    if ts.get("answer_contract") != "categorical" or ts.get("role_map", {}).get("target") != [f"{mk_t}.symbols.derived_symbols.parity"]:
                        errs.append(f"{bkey}.{ts['id']}: F-BF.B.3 parity LC must target parity with answer_contract='categorical'")
                    tk_vals = ts.get("mode_dd_specs", {}).get(mk_t, {}).get("dd_bounds", {}).get("trans_kind", {}).get("values", [])
                    if tk_vals != ["even_odd"]:
                        errs.append(f"{bkey}.{ts['id']}: F-BF.B.3 parity LC must scope trans_kind=['even_odd'], got {tk_vals}")
            elif "determine the value of (k)" in lc_low:
                need_fids = {"func_v_shift", "func_h_shift", "func_v_scale", "func_h_scale"}
                if not need_fids.issubset(fids):
                    errs.append(f"{bkey}: F-BF.B.3 find-k LC missing single-transformation forms {sorted(need_fids - fids)}")
                for ts in tshapes:
                    if ts.get("answer_contract") != "fraction_or_mixed" or ts.get("role_map", {}).get("target") != [f"{mk_t}.symbols.free_params.param_k"]:
                        errs.append(f"{bkey}.{ts['id']}: F-BF.B.3 find-k LC must target param_k with answer_contract='fraction_or_mixed'")
            else:
                if "combination of multiple transformations" in lc_low:
                    exp_fid = "func_trans_combo"
                elif "f(x) + k" in lc_low:
                    exp_fid = "func_v_shift"
                elif "f(x + k)" in lc_low:
                    exp_fid = "func_h_shift"
                elif "kf(x)" in lc_low:
                    exp_fid = "func_v_scale"
                elif "f(kx)" in lc_low:
                    exp_fid = "func_h_scale"
                else:
                    exp_fid = None
                for ts in tshapes:
                    if exp_fid and ts.get("form_id") != exp_fid:
                        errs.append(f"{bkey}.{ts['id']}: F-BF.B.3 effect LC expected form_id={exp_fid!r}, got {ts.get('form_id')!r}")
                    if ts.get("answer_contract") != "categorical" or ts.get("role_map", {}).get("target") != [f"{mk_t}.symbols.derived_symbols.effect_descriptor"]:
                        errs.append(f"{bkey}.{ts['id']}: F-BF.B.3 effect LC must target effect_descriptor with answer_contract='categorical'")

        # A-REI.A.1 equation step justification: represent via pure-math sympy.equiv_model (answer_contract='equation'),
        # not custom.proof_or_construction_dag (owner ruling: algebraic step equivalence has no branching proof DAG)
        if b.get("standard") == "A-REI.A.1":
            for ts in tshapes:
                if ts.get("combinator_id") != "sympy.equiv_model":
                    errs.append(
                        f"{bkey}.{ts['id']}: A-REI.A.1 LC must use pure-math sympy.equiv_model, got {ts.get('combinator_id')!r}"
                    )
                if ts.get("answer_contract") != "equation":
                    errs.append(
                        f"{bkey}.{ts['id']}: A-REI.A.1 LC must use answer_contract='equation', got {ts.get('answer_contract')!r}"
                    )
                if any(
                    kr["kernel"] == "linear_equations_inequalities_1d"
                    and kr["mode"] == "multistep_and_abs_linear_1d"
                    for kr in ts.get("kernel_refs", [])
                ):
                    exp_mf = "linear_equations_inequalities_1d.multistep_and_abs_linear_1d.forms.lin_1d_multi"
                    if ts.get("role_map", {}).get("model_form") != exp_mf:
                        errs.append(
                            f"{bkey}.{ts['id']}: A-REI.A.1 linear alternative must bind model_form={exp_mf!r} (no Abs), got {ts.get('role_map', {}).get('model_form')!r}"
                        )
                    if str(ts.get("role_map", {}).get("constraint_property", "")).endswith(".properties.has_abs_value"):
                        errs.append(
                            f"{bkey}.{ts['id']}: A-REI.A.1 linear alternative must not bind has_abs_value"
                        )

        # 6.EE.B.5 substitution LCs in linear_equations_inequalities_1d:
        # Must bind both single-number (sympy.compare_relation -> is_member_sample, boolean)
        # and specified-set (sympy.solveset_domain -> matching_candidates, ordered_pair_or_set) with candidate_set DD,
        # never sympy.solve_for; inequality LCs must exclude '=' from rel; one-step LCs must use lin_1d_add + lin_1d_mul.
        if b.get("standard") == "6.EE.B.5":
            mk_lin1 = "linear_equations_inequalities_1d.one_and_two_step_linear_eq_ineq"
            has_single = any(
                ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("answer_contract") == "boolean"
                and ts.get("role_map", {}).get("relation_target") == f"{mk_lin1}.symbols.derived_symbols.is_member_sample"
                and "candidate_set" in ts.get("mode_dd_specs", {}).get(mk_lin1, {}).get("dd_bounds", {})
                for ts in tshapes
            )
            has_set = any(
                ts.get("combinator_id") == "sympy.solveset_domain"
                and ts.get("answer_contract") == "ordered_pair_or_set"
                and ts.get("role_map", {}).get("solution_space") == f"{mk_lin1}.symbols.derived_symbols.matching_candidates"
                and "candidate_set" in ts.get("mode_dd_specs", {}).get(mk_lin1, {}).get("dd_bounds", {})
                for ts in tshapes
            )
            if not has_single or not has_set:
                errs.append(
                    f"{bkey}: 6.EE.B.5 substitution LC must bind both sympy.compare_relation (is_member_sample/boolean) and sympy.solveset_domain (matching_candidates/ordered_pair_or_set) with candidate_set DD"
                )
            for ts in tshapes:
                if ts.get("combinator_id") == "sympy.solve_for":
                    errs.append(f"{bkey}.{ts['id']}: 6.EE.B.5 substitution LC must not bind sympy.solve_for")
                rels = set(ts.get("mode_dd_specs", {}).get(mk_lin1, {}).get("dd_bounds", {}).get("rel", {}).get("values", []))
                if bkey in (
                    "6.EE.B.5::8fec2d18-79bd-53a4-8ef9-c4b7ee7a15d5",
                    "6.EE.B.5::a9e1847a-b8cc-5abb-9476-18e1ddb542ea",
                ) and "=" in rels:
                    errs.append(f"{bkey}.{ts['id']}: 6.EE.B.5 inequality substitution LC must not include '=' in rel={sorted(rels)}")
            if bkey in (
                "6.EE.B.5::25259f33-13ce-5339-a53a-11e0a2ffd95f",
                "6.EE.B.5::8fec2d18-79bd-53a4-8ef9-c4b7ee7a15d5",
            ):
                fids = {ts.get("form_id") for ts in tshapes}
                if fids != {"lin_1d_add", "lin_1d_mul"}:
                    errs.append(f"{bkey}: 6.EE.B.5 one-step LC must use forms ['lin_1d_add', 'lin_1d_mul'], got {sorted(fids)}")

        # 7.EE.B.4a::8077db75-c753-5756-9692-d80f67ed63d7: compare algebraic vs arithmetic solution & sequence of operations
        if bkey == "7.EE.B.4a::8077db75-c753-5756-9692-d80f67ed63d7":
            mk_lin1 = "linear_equations_inequalities_1d.one_and_two_step_linear_eq_ineq"
            seq_fids = {
                ts.get("form_id")
                for ts in tshapes
                if ts.get("combinator_id") == "custom.order_or_generate_sequence"
                and ts.get("answer_contract") == "ordered_sequence"
                and ts.get("role_map", {}).get("sequence_target") == f"{mk_lin1}.symbols.derived_symbols.op_sequence"
            }
            eq_fids = {
                ts.get("form_id")
                for ts in tshapes
                if ts.get("combinator_id") == "sympy.equiv_model"
                and ts.get("answer_contract") == "equation"
                and ts.get("role_map", {}).get("constraint_property") == f"{mk_lin1}.properties.same_op_sequence"
            }
            if seq_fids != {"lin_1d_basic", "lin_1d_grouped"}:
                errs.append(f"{bkey}: 7.EE.B.4a sequence-of-operations LC must bind custom.order_or_generate_sequence (op_sequence) on lin_1d_basic & lin_1d_grouped, got {sorted(seq_fids)}")
            if eq_fids != {"lin_1d_basic", "lin_1d_grouped"}:
                errs.append(f"{bkey}: 7.EE.B.4a arithmetic-vs-algebraic LC must bind sympy.equiv_model (same_op_sequence) on lin_1d_basic & lin_1d_grouped, got {sorted(eq_fids)}")
            for ts in tshapes:
                if ts.get("combinator_id") == "custom.proof_or_construction_dag":
                    errs.append(f"{bkey}.{ts['id']}: 7.EE.B.4a LC must not use custom.proof_or_construction_dag")
                rels = ts.get("mode_dd_specs", {}).get(mk_lin1, {}).get("dd_bounds", {}).get("rel", {}).get("values", [])
                if rels != ["="]:
                    errs.append(f"{bkey}.{ts['id']}: 7.EE.B.4a equation LC must restrict rel=['='], got {rels}")

        # 6.EE.A.4 substitution LCs in algebraic_expressions_linear
        if bkey in (
            "6.EE.A.4::5ccfcd23-a3c0-5104-90a1-74f37f2c2e56",
            "6.EE.A.4::67cfaafc-d884-51af-b809-d3beb5308379",
        ):
            mk_alg1 = "algebraic_expressions_linear.linear_equivalence_expand_factor"
            for ts in tshapes:
                if ts.get("combinator_id") != "sympy.compare_relation" or ts.get("answer_contract") != "boolean":
                    errs.append(
                        f"{bkey}.{ts['id']}: 6.EE.A.4 substitution LC must bind sympy.compare_relation (boolean), got {ts.get('combinator_id')!r}/{ts.get('answer_contract')!r}"
                    )
                if ts.get("role_map", {}).get("relation_target") != f"{mk_alg1}.symbols.derived_symbols.is_equiv":
                    errs.append(f"{bkey}.{ts['id']}: 6.EE.A.4 substitution LC must target is_equiv")
                if "test_value" not in ts.get("mode_dd_specs", {}).get(mk_alg1, {}).get("dd_bounds", {}):
                    errs.append(f"{bkey}.{ts['id']}: 6.EE.A.4 substitution LC must declare test_value DD")

        # 7.EE.A.1 add/subtract two separate linear expressions in algebraic_expressions_linear
        if bkey in (
            "7.EE.A.1::6b8e01c1-3828-5323-bb86-45a2477dee47",
            "7.EE.A.1::c2fa886c-95f6-5cab-90a3-830f2717f585",
        ):
            mk_alg1 = "algebraic_expressions_linear.linear_equivalence_expand_factor"
            is_add = bkey.endswith("6b8e01c1-3828-5323-bb86-45a2477dee47")
            expected_fid = "lin_add" if is_add else "lin_sub"
            expected_op = ["add"] if is_add else ["subtract"]
            for ts in tshapes:
                if ts.get("form_id") != expected_fid:
                    errs.append(
                        f"{bkey}.{ts['id']}: 7.EE.A.1 binary linear-expression LC must bind form_id={expected_fid!r}, got {ts.get('form_id')!r}"
                    )
                ddb_alg = ts.get("mode_dd_specs", {}).get(mk_alg1, {}).get("dd_bounds", {})
                if "expr" not in ddb_alg or "expr_2" not in ddb_alg:
                    errs.append(
                        f"{bkey}.{ts['id']}: 7.EE.A.1 binary linear-expression LC must declare both 'expr' and 'expr_2' in dd_bounds, got {sorted(ddb_alg.keys())}"
                    )
                op_vals = ddb_alg.get("operation", {}).get("values", [])
                if op_vals != expected_op:
                    errs.append(
                        f"{bkey}.{ts['id']}: 7.EE.A.1 binary linear-expression LC must restrict operation={expected_op}, got {op_vals!r}"
                    )
                tf_vals = ddb_alg.get("target_form", {}).get("values", [])
                if tf_vals != ["simplified"]:
                    errs.append(
                        f"{bkey}.{ts['id']}: 7.EE.A.1 binary linear-expression LC must restrict target_form=['simplified'], got {tf_vals!r}"
                    )

        # G-GMD.A.1 / G-GMD.A.2 in volume_surface_area_cross_sections_3d: represent Cavalieri's principle & dissection
        # via pure-math SymPy combinators (sympy.equiv_model / sympy.compare_relation / sympy.solve_for), not custom.proof_or_construction_dag
        if b.get("standard") in ("G-GMD.A.1", "G-GMD.A.2") and any(
            kr["kernel"] == "volume_surface_area_cross_sections_3d"
            for ts in tshapes
            for kr in ts.get("kernel_refs", [])
        ):
            for ts in tshapes:
                if ts.get("combinator_id") == "custom.proof_or_construction_dag":
                    errs.append(
                        f"{bkey}.{ts['id']}: {b.get('standard')} volume Cavalieri/dissection LC must use pure-math SymPy combinators, not custom.proof_or_construction_dag"
                    )
            fids = {ts.get("form_id") for ts in tshapes}
            if b.get("standard") == "G-GMD.A.1":
                need_fids = {"cyl_vol", "dissection_prism_pyramids", "cavalieri_cross_section_taper", "cone_vol"}
                if not need_fids.issubset(fids):
                    errs.append(f"{bkey}: G-GMD.A.1 3D Cavalieri/dissection LC missing forms {sorted(need_fids - fids)}")
            elif b.get("standard") == "G-GMD.A.2":
                need_fids = {"cavalieri_hemisphere_annulus", "sph_vol", "cavalieri_cross_section_taper"}
                if not need_fids.issubset(fids):
                    errs.append(f"{bkey}: G-GMD.A.2 Cavalieri sphere/solids LC missing forms {sorted(need_fids - fids)}")

        # 6.G.A.4 nets surface area: must use net_sa_sum (combining 2D rectangle/triangle face areas via addition)
        # and scope solid_type accurately to the polyhedron class(es) named by the LC
        if b.get("standard") == "6.G.A.4":
            mk_net = "volume_surface_area_cross_sections_3d.prism_packing_volume_and_nets_sa"
            for ts in tshapes:
                if ts.get("form_id") != "net_sa_sum":
                    errs.append(
                        f"{bkey}.{ts['id']}: 6.G.A.4 net surface-area LC must use form_id='net_sa_sum' (additive 2D face areas), got {ts.get('form_id')!r}"
                    )
                solids = set(ts.get("mode_dd_specs", {}).get(mk_net, {}).get("dd_bounds", {}).get("solid_type", {}).get("values", []))
                if "rectangular prisms" in lc_low:
                    exp_solids = {"rect_prism"}
                elif "rectangular pyramids" in lc_low:
                    exp_solids = {"rect_pyramid"}
                elif "triangular prisms" in lc_low:
                    exp_solids = {"tri_prism"}
                elif "triangular pyramids" in lc_low:
                    exp_solids = {"tri_pyramid"}
                else:
                    exp_solids = {"rect_prism", "tri_prism", "rect_pyramid", "tri_pyramid"}
                if solids != exp_solids:
                    errs.append(
                        f"{bkey}.{ts['id']}: 6.G.A.4 net LC solid_type={sorted(solids)} != expected {sorted(exp_solids)}"
                    )

        # 5.MD.C.3b/4/5/5a/5c & 7.G.B.6 additive/unit-cube volume: prism_vol_composed = Sum(V_i, (i, 1, k)) with num_parts DD
        mk_vsa = "volume_surface_area_cross_sections_3d.prism_packing_volume_and_nets_sa"
        if b.get("standard") == "5.MD.C.5":
            fids = {ts.get("form_id") for ts in tshapes}
            if not {"prism_vol", "prism_vol_composed"}.issubset(fids):
                errs.append(f"{bkey}: 5.MD.C.5 multiplication-and-addition LC must include both prism_vol and prism_vol_composed, got {sorted(fids)}")
            for ts in tshapes:
                if ts.get("form_id") == "prism_vol_composed" and "num_parts" not in ts.get("mode_dd_specs", {}).get(mk_vsa, {}).get("dd_bounds", {}):
                    errs.append(f"{bkey}.{ts['id']}: prism_vol_composed must declare num_parts DD")
        elif b.get("standard") in ("5.MD.C.3b", "5.MD.C.4", "5.MD.C.5c") or (
            b.get("standard") == "5.MD.C.5a" and "by packing it with unit cubes" in lc_low
        ) or (
            b.get("standard") == "7.G.B.6" and "composed of cubes and right prisms" in lc_low
        ):
            for ts in tshapes:
                if ts.get("form_id") != "prism_vol_composed":
                    errs.append(f"{bkey}.{ts['id']}: additive/unit-cube volume LC must use form_id='prism_vol_composed', got {ts.get('form_id')!r}")
                np_desc = ts.get("mode_dd_specs", {}).get(mk_vsa, {}).get("dd_bounds", {}).get("num_parts")
                if not isinstance(np_desc, dict):
                    errs.append(f"{bkey}.{ts['id']}: prism_vol_composed must declare num_parts int_range DD")
                elif b.get("standard") == "5.MD.C.5c" and "two non-overlapping" in lc_low:
                    if np_desc.get("min") != 2 or np_desc.get("max") != 2:
                        errs.append(f"{bkey}.{ts['id']}: two-prism 5.MD.C.5c LC must scope num_parts=[2, 2], got {np_desc}")

        # 6.G.A.2 fractional-edge right rectangular prisms & unit-fraction cube packing
        if b.get("standard") == "6.G.A.2":
            for ts in tshapes:
                cell = ts.get("mode_dd_specs", {}).get(mk_vsa, {})
                ddb = cell.get("dd_bounds", {})
                solids = set(ddb.get("solid_type", {}).get("values", []))
                if solids != {"rect_prism"}:
                    errs.append(f"{bkey}.{ts['id']}: 6.G.A.2 LC must scope solid_type=['rect_prism'], got {sorted(solids)}")
                dlen = ddb.get("dims", {}).get("fields", {}).get("length", {})
                if dlen.get("min") != 3 or dlen.get("max") != 3:
                    errs.append(f"{bkey}.{ts['id']}: 6.G.A.2 LC must scope dims.length=[3, 3], got {dlen}")
                vr = ddb.get("dims", {}).get("fields", {}).get("value_range", {})
                if vr.get("denominators") != [2, 3, 4]:
                    errs.append(f"{bkey}.{ts['id']}: 6.G.A.2 LC must declare dims.value_range.denominators=[2, 3, 4], got {vr.get('denominators')!r}")
                if "dims.value_range.denominator >= 2" not in cell.get("domain_constraints", []):
                    errs.append(f"{bkey}.{ts['id']}: 6.G.A.2 LC must declare 'dims.value_range.denominator >= 2' in domain_constraints")
                if "packing it with unit cubes" in lc_low:
                    if ts.get("form_id") != "prism_vol_unit_cube_pack":
                        errs.append(f"{bkey}.{ts['id']}: 6.G.A.2 unit-cube packing LC must use form_id='prism_vol_unit_cube_pack', got {ts.get('form_id')!r}")
                    if "same volume as multiplying" in lc_low and ts.get("combinator_id") != "sympy.equiv_model":
                        errs.append(f"{bkey}.{ts['id']}: 6.G.A.2 packing-equals-multiplying LC must use combinator_id='sympy.equiv_model', got {ts.get('combinator_id')!r}")

        # Grade 5 5.MD.C.* prism volume is whole-number edges only (max_den == 1)
        if str(b.get("standard", "")).startswith("5.MD.C."):
            for ts in tshapes:
                cell = ts.get("mode_dd_specs", {}).get(mk_vsa)
                if cell:
                    vr = cell.get("dd_bounds", {}).get("dims", {}).get("fields", {}).get("value_range", {})
                    if vr.get("max_den") != 1:
                        errs.append(f"{bkey}.{ts['id']}: Grade 5 5.MD.C.* LC must use whole-number edges (max_den=1), got {vr.get('max_den')!r}")

        # G-GPE.B.5 parallel/perpendicular line-equation LCs must extract m1 from a given linear equation and build the target line
        if bkey in (
            "G-GPE.B.5::e5472637-6bec-5ecf-8c4a-93e93076b13b",
            "G-GPE.B.5::e79c3906-3c62-5f71-99f7-267772f2206e",
        ):
            exp_pp_fid = "par_line_through_pt" if bkey.endswith("e5472637-6bec-5ecf-8c4a-93e93076b13b") else "perp_line_through_pt"
            for ts in tshapes:
                if ts.get("form_id") != exp_pp_fid:
                    errs.append(f"{bkey}.{ts['id']}: G-GPE.B.5 line-equation LC must bind {exp_pp_fid!r} (extracting m1 from given line), got {ts.get('form_id')!r}")
                pp_cell = ts.get("mode_dd_specs", {}).get("linear_functions_and_lines_2d.parallel_perpendicular_line_equations", {})
                pp_ddb = pp_cell.get("dd_bounds", {})
                if "b1" not in pp_ddb or "given_line_form" not in pp_ddb:
                    errs.append(f"{bkey}.{ts['id']}: G-GPE.B.5 line-equation LC must declare b1 and given_line_form in dd_bounds")

        # 8.EE.B.6 similar-triangles slope-consistency LC must compose triangle similarity (tri_aa_sim) with slope_similar_triangles
        if bkey == "8.EE.B.6::650c0c11-6bac-5dfd-b42b-93aef8079aef":
            has_tri_compose = any(
                ts.get("composition") == "compose"
                and ts.get("combinator_id") == "sympy.compose_eval"
                and any(kr["kernel"] == "triangles_polygons_theorems_and_constructions" for kr in ts.get("kernel_refs", []))
                and any(kr["kernel"] == "linear_functions_and_lines_2d" for kr in ts.get("kernel_refs", []))
                and ts.get("role_map", {}).get("primary_expr") == "triangles_polygons_theorems_and_constructions.geometric_uniqueness_congruence_similarity.forms.tri_aa_sim"
                and ts.get("role_map", {}).get("secondary_expr") == "linear_functions_and_lines_2d.slope_intercept_and_linear_modeling.forms.slope_similar_triangles"
                for ts in tshapes
            )
            if not has_tri_compose:
                errs.append(f"{bkey}: 8.EE.B.6 similar-triangles slope LC must compose triangles_polygons_theorems_and_constructions.tri_aa_sim with linear_functions_and_lines_2d.slope_similar_triangles")

        # 1.NBT.B.3, 2.NBT.A.4, 4.NBT.A.2 (comparison), 4.NF.C.7, 5.NBT.A.3b base-10 place-value/decimal comparison LCs must bind place_value_numeration.compare_base10_quantities
        if bkey in (
            "1.NBT.B.3::b2b4888f-f150-584d-8717-31de7864989d",
            "2.NBT.A.4::24cff8cf-a4e1-5427-8d3b-dc20d19489ed",
        ):
            has_pv_cmp = any(
                ts.get("composition") == "single"
                and ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("kernel_refs") == [{"kernel": "place_value_numeration", "mode": "compare_base10_quantities"}]
                and ts.get("role_map", {}).get("relation_expr") == "place_value_numeration.compare_base10_quantities.forms.order_cmp"
                and ts.get("role_map", {}).get("relation_target") == "place_value_numeration.compare_base10_quantities.symbols.derived_symbols.relation"
                for ts in tshapes
            )
            if not has_pv_cmp:
                errs.append(f"{bkey}: place-value digit-comparison LC must bind place_value_numeration.compare_base10_quantities (order_cmp -> relation)")

        # 6.NS.C.5/6/6c/7 signed number-line & ordering LCs must not solve signed_abs (Eq(abs_p, Abs(p))) for free_params.p (sign-ambiguous); use signed_point or signed_cmp
        for ts in tshapes:
            rmap = ts.get("role_map", {})
            if (
                rmap.get("expr") == "number_comparison_ordering.signed_rational_line_and_abs.forms.signed_abs"
                and "number_comparison_ordering.signed_rational_line_and_abs.symbols.free_params.p" in (rmap.get("target") or [])
            ):
                errs.append(
                    f"{bkey}.{ts['id']}: signed_abs (Eq(abs_p, Abs(p))) must not target free_params.p (sign-ambiguous); use signed_point for signed number-line positions or signed_cmp for ordering"
                )

        # Univariate data Stage A review guards:
        # (a) 3.MD.B.4 / 4.MD.B.4 / 5.MD.B.2 fractional line-plot construction LCs must target frequency_table (not n_obs), use ordered_pair_or_set, and bound value_range.max <= 10 with exact denominators
        lp_expected_dens = {
            "3.MD.B.4::029e11a6-43ba-50cb-8aab-0a205bd02e36": [1, 2, 4],
            "4.MD.B.4::701d2a97-144b-585f-9cdc-8f78d172d948": [2, 4, 8],
            "5.MD.B.2::613323d4-dfba-5474-b7cb-c5f104ac37dc": [2, 4, 8],
        }
        if bkey in lp_expected_dens:
            mk_u1 = "univariate_data_and_normal_distributions.line_dot_hist_box_and_summary_stats"
            for ts in tshapes:
                tgts = ts.get("role_map", {}).get("target", [])
                if tgts != [f"{mk_u1}.symbols.derived_symbols.frequency_table"] or ts.get("answer_contract") != "ordered_pair_or_set":
                    errs.append(f"{bkey}.{ts['id']}: fractional line-plot construction LC must target frequency_table with answer_contract='ordered_pair_or_set', got target={tgts!r}, ac={ts.get('answer_contract')!r}")
                vr = ts.get("mode_dd_specs", {}).get(mk_u1, {}).get("dd_bounds", {}).get("dataset", {}).get("fields", {}).get("value_range", {})
                if vr.get("denominators") != lp_expected_dens[bkey] or Fraction(str(vr.get("max", "999"))) > Fraction(10):
                    errs.append(f"{bkey}.{ts['id']}: fractional line-plot construction LC must declare denominators={lp_expected_dens[bkey]} and value_range.max <= 10, got {vr!r}")

        # (b) S-ID.A.2::1782cf9a outlier identification & effect LC must bind outlier_analysis (outliers + outlier_effect), not mad_sep
        if bkey == "S-ID.A.2::1782cf9a-359b-5120-aa10-06b5107ec8d0":
            mk_u2 = "univariate_data_and_normal_distributions.comparative_distributions_and_normal_model"
            if any(ts.get("form_id") == "mad_sep" for ts in tshapes):
                errs.append(f"{bkey}: S-ID.A.2 outlier LC must not bind forms.mad_sep")
            seen_targets = {t for ts in tshapes if ts.get("form_id") == "outlier_analysis" for t in (ts.get("role_map", {}).get("target") or [])}
            need_targets = {f"{mk_u2}.symbols.derived_symbols.outliers", f"{mk_u2}.symbols.derived_symbols.outlier_effect"}
            if not need_targets.issubset(seen_targets):
                errs.append(f"{bkey}: S-ID.A.2 outlier LC must bind outlier_analysis targeting outliers and outlier_effect, got {sorted(seen_targets)}")

        # US-OD-20: G-GMD.A.1 circle dissection & informal limit LC uses pure-math SymPy forms (no proof DAG in Stage A)
        if bkey == "G-GMD.A.1::87046098-2a74-5ba0-998c-6d34f6a54c4f":
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 G-GMD.A.1 circle LC must not use custom.proof_or_construction_dag in Stage A")
            fids = {ts.get("form_id") for ts in tshapes}
            need_circle = {"circle_sector_dissection", "inscribed_ngon_perim", "inscribed_ngon_area"}
            if not need_circle.issubset(fids):
                errs.append(f"{bkey}: US-OD-20 G-GMD.A.1 circle LC missing pure-math forms {sorted(need_circle - fids)}")

        # area_perimeter_2d Stage A review guards (3.MD.C.7c distributive, 3.MD.D.8 same-area/perim compare, 7.G.B.6 composite 2D)
        if bkey in (
            "3.MD.C.7c::8525ce00-0930-5499-87fc-8256d9ea5550",
            "3.MD.C.7c::a5b2425c-e21a-52d3-8ab9-eeef36e8c9e5",
        ):
            if not any(
                ts.get("combinator_id") == "sympy.equiv_model"
                and ts.get("form_id") == "area_rect_distributive"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 3.MD.C.7c distributive area-model LC must bind sympy.equiv_model on area_rect_distributive")
        if bkey == "3.MD.D.8::1a101be5-1e3d-5e8f-bfdc-9c855ef02361":
            if not any(
                ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("form_id") == "rect_pair_same_area_cmp_perim"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 3.MD.D.8 same-area different-perimeter LC must bind sympy.compare_relation on rect_pair_same_area_cmp_perim")
        if bkey == "3.MD.D.8::bce565cf-f073-5e79-9fd9-408ab180d0d1":
            if not any(
                ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("form_id") == "rect_pair_same_perim_cmp_area"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 3.MD.D.8 same-perimeter different-area LC must bind sympy.compare_relation on rect_pair_same_perim_cmp_area")
        if bkey in (
            "7.G.B.6::370f42c5-303d-5239-acb6-262fef986998",
            "7.G.B.6::3bc46cc4-1dd7-546f-9ffd-138b27d535d1",
        ):
            if not any(ts.get("form_id") == "area_comp" for ts in tshapes):
                errs.append(f"{bkey}: 7.G.B.6 composite 2D polygon area LC must bind form_id='area_comp' (not area_rect)")

        # multistep_arithmetic_order_of_ops Stage A review guards (3.MD.B.3, 3.MD.C.7d, 4.OA.A.3 remainder, 5.OA.A.2, 7.EE.B.3)
        if bkey == "3.MD.B.3::db9fc2c4-fbae-5ba0-8e50-5fb1716013a9":
            if not any(
                ts.get("composition") == "single"
                and ts.get("combinator_id") == "sympy.solve_for"
                and len(ts.get("kernel_refs", [])) == 1
                and ts["kernel_refs"][0]["kernel"] == "categorical_and_two_way_data"
                and "categorical_and_two_way_data.categorical_counts_and_scaled_graphs.symbols.derived_symbols.two_step_cat_expr" in ts.get("role_map", {}).get("target", [])
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 3.MD.B.3 two-step scaled bar-graph LC must bind single categorical_and_two_way_data targeting two_step_cat_expr")
        if b.get("standard") == "3.MD.C.7d":
            if not any(
                ts.get("composition") == "single"
                and ts.get("combinator_id") == "sympy.solve_for"
                and len(ts.get("kernel_refs", [])) == 1
                and ts["kernel_refs"][0]["kernel"] == "area_perimeter_2d"
                and ts.get("form_id") == "area_rect_equal_decomp"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 3.MD.C.7d rectilinear area LC must bind single area_perimeter_2d with form_id='area_rect_equal_decomp'")
        if bkey in (
            "4.OA.A.3::e1589f99-6dd3-56a0-b387-32ceadb75cc3",
            "4.OA.A.3::ec3925a3-b5bc-5c83-8d3e-36eb617c2aa0",
            "4.OA.A.3::165bed09-31f6-5e0f-be23-146fd2513912",
            "4.OA.A.3::4eaabd84-4ab1-522b-bd2f-38f9f001af0f",
            "4.OA.A.3::b17b134d-49ab-5fd3-8687-1391da262bb5",
        ):
            if not any(
                ts.get("composition") == "single"
                and ts.get("combinator_id") == "sympy.solve_for"
                and ts.get("form_id") == "multistep_remainder_eq"
                and len(ts.get("kernel_refs", [])) == 1
                and ts["kernel_refs"][0]["kernel"] == "multistep_arithmetic_order_of_ops"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 4.OA.A.3 remainder LC must bind single multistep_arithmetic_order_of_ops.two_or_more_step_word_ast with form_id='multistep_remainder_eq'")
        if b.get("standard") == "5.OA.A.2":
            if not any(
                ts.get("combinator_id") == "sympy.equiv_model"
                and ts.get("answer_contract") == "symbolic_expr"
                and ts.get("required_answer_form") == "canonical_structural"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 5.OA.A.2 numerical expression LC must bind sympy.equiv_model (symbolic_expr/canonical_structural), not sympy.solve_for")
        if b.get("standard") == "7.EE.B.3":
            for ts in tshapes:
                cell_7ee = ts.get("mode_dd_specs", {}).get("multistep_arithmetic_order_of_ops.two_or_more_step_word_ast", {})
                ddb_7ee = cell_7ee.get("dd_bounds", {})
                fields_7ee = ddb_7ee.get("expr_ast", {}).get("fields", {})
                nforms = set(fields_7ee.get("number_forms", {}).get("values", []))
                if not {"whole", "fraction", "decimal"}.issubset(nforms) or "max_den" not in fields_7ee or "decimal_places" not in fields_7ee:
                    errs.append(f"{bkey}.{ts['id']}: 7.EE.B.3 LC must declare number_forms (whole/fraction/decimal), max_den, and decimal_places")
                rpol = ddb_7ee.get("remainder_policy", {}).get("values", [])
                if rpol != ["none"]:
                    errs.append(f"{bkey}.{ts['id']}: 7.EE.B.3 rational LC must scope remainder_policy=['none'], got {rpol!r}")
                if bkey == "7.EE.B.3::35c2f57a-096a-5414-a8b4-809085eb822e":
                    if ts.get("form_id") not in {"multistep_comm_assoc", "multistep_distributive", "multistep_form_convert"} or "property_focus" not in fields_7ee or "mixed_number_forms" not in fields_7ee:
                        errs.append(f"{bkey}.{ts['id']}: 7.EE.B.3 properties/conversion LC must bind one of multistep_comm_assoc/multistep_distributive/multistep_form_convert with property_focus and mixed_number_forms DD")
            if bkey == "7.EE.B.3::35c2f57a-096a-5414-a8b4-809085eb822e":
                fids_7ee_props = {ts.get("form_id") for ts in tshapes}
                if not {"multistep_comm_assoc", "multistep_distributive", "multistep_form_convert"}.issubset(fids_7ee_props):
                    errs.append(f"{bkey}: 7.EE.B.3 properties/conversion LC must cover multistep_comm_assoc, multistep_distributive, and multistep_form_convert, got {sorted(fids_7ee_props)}")
                if not any(
                    ts.get("combinator_id") == "sympy.equiv_model"
                    and ts.get("answer_contract") == "symbolic_expr"
                    and ts.get("required_answer_form") == "canonical_structural"
                    for ts in tshapes
                ):
                    errs.append(f"{bkey}: 7.EE.B.3 properties/conversion LC must include a sympy.equiv_model (symbolic_expr/canonical_structural) task shape")
        if b.get("standard") in ("1.OA.A.2", "2.NBT.B.6"):
            if not all(
                len(ts.get("kernel_refs", [])) == 1
                and ts["kernel_refs"][0]["kernel"] == "whole_add_sub"
                and ts["kernel_refs"][0]["mode"] == "multi_addend_chain"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: G1-G2 multi-addend LC must bind whole_add_sub.multi_addend_chain (not multistep_arithmetic_order_of_ops)")
            if bkey == "2.NBT.B.6::ff414985-eb52-5ea5-9f99-14b918e5d1de":
                fids_2nbt6 = {ts.get("form_id") for ts in tshapes}
                if not {"as_chain_pv_combine", "as_chain_comm_assoc"}.issubset(fids_2nbt6):
                    errs.append(f"{bkey}: 2.NBT.B.6 LC must bind both as_chain_pv_combine and as_chain_comm_assoc, got {sorted(fids_2nbt6)}")

        # US-OD-20: G-GPE.B.5 slope-criteria proof LC uses pure-math sympy.compare_relation on par_slope & perp_slope (no proof DAG in Stage A)
        if bkey == "G-GPE.B.5::6e0022cf-5bb7-5e45-82a3-16393b654a9a":
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 G-GPE.B.5 slope-criteria LC must not use custom.proof_or_construction_dag in Stage A")
            cmp_fids = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.compare_relation"}
            if not {"par_slope", "perp_slope"}.issubset(cmp_fids):
                errs.append(f"{bkey}: US-OD-20 G-GPE.B.5 slope-criteria LC must bind sympy.compare_relation on par_slope & perp_slope, got {sorted(cmp_fids)}")

        # US-OD-20: A-APR.C.4 polynomial-identities proof LC uses pure-math sympy.simplify_or_convert on explicit identity forms (no proof DAG in Stage A)
        if bkey == "A-APR.C.4::a7ca0993-af5e-5c4f-94d2-c1d931f6a547":
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 A-APR.C.4 polynomial-identities LC must not use custom.proof_or_construction_dag in Stage A")
            id_fids = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.simplify_or_convert"}
            need_ids = {"poly_diff_squares", "poly_perf_square", "poly_sum_diff_cubes", "poly_pythag_triple"}
            if not need_ids.issubset(id_fids):
                errs.append(f"{bkey}: US-OD-20 A-APR.C.4 polynomial-identities LC missing explicit identity forms {sorted(need_ids - id_fids)}")

        # Stage A angles_and_line_angle_theorems review guards
        if b.get("standard") == "G-CO.C.9":
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: G-CO.C.9 line/angle theorem LC must use pure-math SymPy combinators, not custom.proof_or_construction_dag")
        if bkey in (
            "4.MD.C.5a::a16906ce-281d-5fa6-8572-d81631ebe14e",
            "4.MD.C.5a::6e1f6305-6f9b-5e6b-acf7-03226fb50238",
            "4.MD.C.5b::471f63ab-db68-5f3d-ba18-8add02ec2b2a",
            "4.MD.C.6::522dfbfa-6e48-50e2-b8eb-dd95b5302e6b",
            "4.MD.C.6::a25d6fc5-7af0-5d75-a2d2-b87306bd0fd3",
        ):
            if any(ts.get("form_id") != "angle_circle_turn" for ts in tshapes):
                errs.append(f"{bkey}: Grade-4 circular-turn/protractor LC must bind form_id='angle_circle_turn'")
        if bkey == "7.G.B.5::779be2f1-070a-5d68-9928-0025fa62985f":
            if not any(ts.get("combinator_id") == "sympy.equiv_model" and ts.get("form_id") == "angle_multistep_eq" for ts in tshapes):
                errs.append(f"{bkey}: 7.G.B.5 multi-step write-equations LC must bind sympy.equiv_model on angle_multistep_eq")
        if bkey == "8.G.A.5::b9325562-e86e-53f0-beb1-4505a42683e4":
            fids_8ga5 = {ts.get("form_id") for ts in tshapes}
            kernels_8ga5 = {kr["kernel"] for ts in tshapes for kr in ts.get("kernel_refs", [])}
            if kernels_8ga5 != {"triangles_polygons_theorems_and_constructions"} or not {"tri_poly_thm", "tri_ext_angle"}.issubset(fids_8ga5):
                errs.append(
                    f"{bkey}: 8.G.A.5 triangle angle-sum/exterior-angle LC must live in triangles_polygons_theorems_and_constructions with tri_poly_thm & tri_ext_angle"
                )
        if bkey == "4.MD.C.5::398840e5-3a2d-5e01-b9e7-d07a2d8041c3":
            if not any(ts.get("combinator_id") == "sympy.compare_relation" and ts.get("form_id") == "angle_two_rays_vertex" for ts in tshapes):
                errs.append(f"{bkey}: 4.MD.C.5 two-rays-share-endpoint LC must bind sympy.compare_relation on angle_two_rays_vertex")
        if bkey in (
            "7.G.B.5::ee27fa56-5acd-5985-b947-2d5d3d678859",
            "7.G.B.5::ae769179-88f5-5a32-b956-af2c05184ad9",
            "7.G.B.5::82575afc-11d9-5184-afb7-76e36fb4384b",
        ):
            fids_7gb5 = {ts.get("form_id") for ts in tshapes}
            need_7gb5 = {"angle_comp", "angle_supp", "angle_vert", "angle_add"}
            if not need_7gb5.issubset(fids_7gb5):
                errs.append(f"{bkey}: 7.G.B.5 combination LC missing explicit angle-pair forms {sorted(need_7gb5 - fids_7gb5)}")
        if bkey in (
            "8.G.A.5::2b003d7c-2e77-5d81-b2f4-bd618c0c54be",
            "8.G.A.5::b4b423c9-4b91-5f68-90e7-01b5546ef5ef",
            "G-CO.C.9::61ed5929-4cd5-549a-968f-2a569d145942",
            "G-CO.C.9::ae498f8b-b653-52e9-a674-5dab065df182",
            "G-CO.C.9::149725fd-e837-5920-bd76-e9a8c5848884",
        ):
            fids_trv = {ts.get("form_id") for ts in tshapes}
            if "transversal_interior_360" not in fids_trv:
                errs.append(f"{bkey}: general transversal LC must include form_id='transversal_interior_360'")

        # Polynomial Stage A review guards (A-APR.A.1 closure/degree, N-CN.C.8 complex identity, A-APR.B.2/B.3 & A-CED.A.1 form separation)
        if bkey in ("A-APR.A.1::dddcd2b9-8e42-51cf-b7c0-c8ae51c04800", "A-APR.A.1::e51a934b-c507-5a1f-a496-b980c7d73d45"):
            for ts in tshapes:
                ops = set(ts.get("mode_dd_specs", {}).get("polynomial_algebra_and_functions.poly_operations_identities_binomial", {}).get("dd_bounds", {}).get("operation", {}).get("values", []))
                if not {"add", "subtract", "multiply", "divide"}.issubset(ops):
                    errs.append(f"{bkey}.{ts['id']}: polynomial closure LC must include all 4 basic ops (+,-,*,/), got {sorted(ops)}")
                if ts.get("answer_contract") != "categorical":
                    errs.append(f"{bkey}.{ts['id']}: polynomial closure LC must use answer_contract='categorical', got {ts.get('answer_contract')!r}")
        if bkey == "A-APR.A.1::c7ae6ee3-54e8-5174-9c45-7d9594eafb1c":
            for ts in tshapes:
                ddb_p = ts.get("mode_dd_specs", {}).get("polynomial_algebra_and_functions.poly_operations_identities_binomial", {}).get("dd_bounds", {})
                for pname in ("p_expr", "q_expr"):
                    dmax = ddb_p.get(pname, {}).get("fields", {}).get("max_degree", {}).get("max")
                    if dmax is None or dmax > 2:
                        errs.append(f"{bkey}.{ts['id']}: degree-one-and-two multiply LC {pname}.max_degree.max must be <= 2, got {dmax}")
        if bkey == "N-CN.C.8::53b50672-0805-53cf-9a3c-de578d4749e1":
            if not any(ts.get("combinator_id") == "sympy.factor" and ts.get("form_id") == "poly_complex_sum_squares" and ts.get("required_answer_form") == "factored" for ts in tshapes):
                errs.append(f"{bkey}: N-CN.C.8 complex polynomial identity LC must bind sympy.factor on poly_complex_sum_squares (factored)")
        if bkey in (
            "A-APR.B.3::c49490d5-692d-51f6-a8ae-8a3acaa4f1ff",
            "A-APR.B.3::10e73fad-6eca-5878-8ce6-bcfb43c8aea4",
            "A-APR.B.3::58f43fbb-40ce-5b02-b1d9-246a95c05eed",
            "F-IF.C.7c::144e6781-5e84-586c-ae44-55677e9e6b84",
        ):
            if not any(ts.get("form_id") == "poly_factored_zeros" for ts in tshapes):
                errs.append(f"{bkey}: polynomial zeros LC must bind form_id='poly_factored_zeros' (not poly_div)")
        if bkey == "A-CED.A.1::7e4d374c-7a24-5d0e-bf5d-df8c371e0e99":
            if not any(ts.get("combinator_id") == "sympy.equiv_model" and ts.get("form_id") == "poly_eq_ineq" for ts in tshapes):
                errs.append(f"{bkey}: create polynomial inequality LC must bind sympy.equiv_model on poly_eq_ineq")
            for ts in tshapes:
                rvals = set(ts.get("mode_dd_specs", {}).get("polynomial_algebra_and_functions.poly_division_remainder_and_zeros", {}).get("dd_bounds", {}).get("rel", {}).get("values", []))
                if "=" in rvals or not rvals:
                    errs.append(f"{bkey}.{ts['id']}: polynomial inequality LC rel must exclude '=' and be non-empty, got {sorted(rvals)}")
        if bkey == "A-CED.A.1::3abd1adb-d141-5fb7-a631-b846ae574ade":
            if not any(ts.get("combinator_id") == "sympy.solveset_domain" and ts.get("form_id") == "poly_eq_ineq" and ts.get("answer_contract") == "interval_1d" for ts in tshapes):
                errs.append(f"{bkey}: solve polynomial inequality LC must bind sympy.solveset_domain on poly_eq_ineq (interval_1d)")
            for ts in tshapes:
                rvals = set(ts.get("mode_dd_specs", {}).get("polynomial_algebra_and_functions.poly_division_remainder_and_zeros", {}).get("dd_bounds", {}).get("rel", {}).get("values", []))
                if "=" in rvals or not rvals:
                    errs.append(f"{bkey}.{ts['id']}: polynomial inequality LC rel must exclude '=' and be non-empty, got {sorted(rvals)}")
        if bkey == "A-CED.A.2::0c67925f-3f8b-562f-a99f-a30c97978443":
            if not any(
                ts.get("combinator_id") == "sympy.equiv_model"
                and ts.get("form_id") == "poly_func_graph"
                and ts.get("answer_contract") == "equation"
                and ts.get("required_answer_form") == "canonical_structural"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: A-CED.A.2 two-variable polynomial equation LC must bind pure-math sympy.equiv_model on poly_func_graph (equation/canonical_structural)")

        # F-BF.A.1a multi-family modeling LCs must use explicit single-kernel canonical forms (no ambiguous alternatives)
        if bkey in (
            "F-BF.A.1a::7791ef37-26f9-5ee3-849a-c88dac98164b",
            "F-BF.A.1a::c9b5b55f-645b-5283-9d0d-3ccc6ef83223",
            "F-BF.A.1a::34eff55f-1c33-5fcb-81c9-49db8a41f1b5",
            "F-BF.A.1a::78de416b-0375-5c6b-8da9-adf7fe840268",
        ):
            if any(ts.get("composition") != "single" for ts in tshapes):
                errs.append(f"{bkey}: F-BF.A.1a LC must use explicit single-kernel canonical-form shapes, not alternatives")
            need_fids = {"line_2d", "exp_growth_decay"}
            if bkey in ("F-BF.A.1a::7791ef37-26f9-5ee3-849a-c88dac98164b", "F-BF.A.1a::34eff55f-1c33-5fcb-81c9-49db8a41f1b5"):
                need_fids.add("quad_standard")
            got_fids = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.equiv_model"}
            if not need_fids.issubset(got_fids):
                errs.append(f"{bkey}: F-BF.A.1a LC missing canonical forms {sorted(need_fids - got_fids)}")

        # Fraction equivalence LCs (3.NF.A.3 / 3.NF.A.3a / 3.NF.A.3b / 4.NF.A.1):
        # Identify/Recognize/Explain equivalence -> sympy.compare_relation (is_equiv, boolean/canonical_structural);
        # Generate equivalent fractions -> sympy.simplify_or_convert (fraction_or_mixed/unreduced_or_equiv_fraction).
        if bkey in (
            "3.NF.A.3::f577262f-e994-558d-9643-47ad8a8f80ca",
            "3.NF.A.3a::433011a1-134c-5841-a49b-b33e87282103",
            "3.NF.A.3a::a04aae38-9db3-5a88-bbea-ee0920c415c7",
            "3.NF.A.3b::d20a384e-e8cc-5c06-acd5-9c829e5c9042",
            "3.NF.A.3b::3194d5b0-9440-51c5-b560-d5d761da38de",
            "4.NF.A.1::74de8dae-331b-5d0a-8f64-a1e8c7c5c3be",
            "4.NF.A.1::5f61cb2a-1c2e-5a6f-9f57-47629badf7c0",
            "4.NF.A.1::df5f3fb2-9b5d-5e23-838e-dc991a80a444",
        ):
            for ts in tshapes:
                if (
                    ts.get("combinator_id") != "sympy.compare_relation"
                    or ts.get("form_id") != "equiv_frac"
                    or ts.get("answer_contract") != "boolean"
                    or ts.get("required_answer_form") != "canonical_structural"
                    or ts.get("role_map", {}).get("relation_target")
                    != "fraction_concepts_equivalence.fraction_equivalence.symbols.derived_symbols.is_equiv"
                ):
                    errs.append(
                        f"{bkey}.{ts['id']}: fraction equivalence recognition/explanation LC must bind "
                        f"sympy.compare_relation on equiv_frac -> is_equiv (boolean/canonical_structural), "
                        f"got {ts.get('combinator_id')!r}/{ts.get('answer_contract')!r}/{ts.get('required_answer_form')!r}"
                    )
        if bkey in (
            "3.NF.A.3b::463e4334-f8c9-5996-961f-8e1fc3ffdf03",
            "4.NF.A.1::c3b684c1-9c44-51cd-8a52-d7812ec62951",
            "4.NF.A.1::13498e57-1a95-5b05-a073-f99ab6e932ff",
        ):
            for ts in tshapes:
                if (
                    ts.get("combinator_id") != "sympy.simplify_or_convert"
                    or ts.get("form_id") != "equiv_frac"
                    or ts.get("answer_contract") != "fraction_or_mixed"
                    or ts.get("required_answer_form") != "unreduced_or_equiv_fraction"
                ):
                    errs.append(
                        f"{bkey}.{ts['id']}: generate-equivalent-fractions LC must bind "
                        f"sympy.simplify_or_convert on equiv_frac (fraction_or_mixed/unreduced_or_equiv_fraction), "
                        f"got {ts.get('combinator_id')!r}/{ts.get('answer_contract')!r}/{ts.get('required_answer_form')!r}"
                    )
        # systems_of_equations_inequalities Stage A contracts (US-OD-20 + owner review)
        if bkey == "A-REI.C.5::0c5dbe5b-eb42-5e3f-a345-2c1982961790":
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 A-REI.C.5 elimination LC must not use custom.proof_or_construction_dag in Stage A")
            if not any(ts.get("combinator_id") == "sympy.equiv_model" and ts.get("form_id") == "lin_sys_elim_equiv" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 A-REI.C.5 elimination LC must bind sympy.equiv_model on lin_sys_elim_equiv")
        if bkey == "A-REI.C.5::1eba2459-09b5-5633-b32b-db28212d846b":
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 A-REI.C.5 substitution LC must not use custom.proof_or_construction_dag in Stage A")
            if not any(ts.get("combinator_id") == "sympy.equiv_model" and ts.get("form_id") == "lin_sys_subst_equiv" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 A-REI.C.5 substitution LC must bind sympy.equiv_model on lin_sys_subst_equiv")
        if bkey == "A-REI.D.12::1c46a8a2-131c-5d15-96a4-6c65e6545627":
            fids = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.solveset_domain"}
            need_ineq = {"lin_ineq_sys", "lin_ineq_sys_strict"}
            if not need_ineq.issubset(fids):
                errs.append(f"{bkey}: A-REI.D.12 inequality-system LC must bind sympy.solveset_domain on {sorted(need_ineq)}, got {sorted(f for f in fids if f)}")
            for ts in tshapes:
                if ts.get("role_map", {}).get("solution_space") != "systems_of_equations_inequalities.linear_system_2d.symbols.derived_symbols.solution_region":
                    errs.append(f"{bkey}.{ts['id']}: A-REI.D.12 inequality-system LC must target solution_region")
        if bkey in (
            "A-CED.A.3::603077ab-79b7-516d-90bc-39f38a632766",
            "A-CED.A.3::770f050d-edfb-5dc5-9336-6eb15ddab741",
            "A-CED.A.3::857eb82c-ce9c-5568-98da-5696a18d463a",
        ):
            for ts in tshapes:
                if ts.get("combinator_id") != "sympy.equiv_model" or ts.get("form_id") != "lin_ineq_sys":
                    errs.append(f"{bkey}.{ts['id']}: A-CED.A.3 inequality-system LC must bind sympy.equiv_model on lin_ineq_sys, got {ts.get('combinator_id')!r}/{ts.get('form_id')!r}")
        if bkey in (
            "A-REI.C.7::159c608f-11ad-5e9c-bfa2-9e22be34e775",
            "A-REI.C.7::111c4cec-26d3-52fe-81a3-14b5e360d739",
        ):
            fids = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.solveset_domain"}
            need_c7 = {"lin_quad_sys", "lin_circle_sys"}
            if not need_c7.issubset(fids):
                errs.append(f"{bkey}: A-REI.C.7 circle/parabola LC must bind sympy.solveset_domain on {sorted(need_c7)}, got {sorted(f for f in fids if f)}")
        if bkey in (
            "A-REI.C.7::02ba3c2d-6a89-531d-85cb-0827ff101cac",
            "A-REI.C.7::9b6eff77-4575-5e5b-968f-63a50d7a06c0",
        ):
            for ts in tshapes:
                if ts.get("combinator_id") != "sympy.solveset_domain" or ts.get("form_id") != "lin_quad_sys":
                    errs.append(f"{bkey}.{ts['id']}: A-REI.C.7 parabola LC must bind sympy.solveset_domain on lin_quad_sys, got {ts.get('combinator_id')!r}/{ts.get('form_id')!r}")
        if bkey == "A-REI.C.9::22840705-06a9-5eba-8e65-1634375f5c8f":
            for ts in tshapes:
                rm = ts.get("role_map", {})
                if rm.get("secondary_expr") != "systems_of_equations_inequalities.linear_system_2d.forms.lin_sys_matrix_nd" or rm.get("target") != "systems_of_equations_inequalities.linear_system_2d.symbols.derived_symbols.sol_vec":
                    errs.append(f"{bkey}.{ts['id']}: A-REI.C.9 matrix-inverse LC must bind lin_sys_matrix_nd -> sol_vec for 2x2 and 3x3+ systems")
        if bkey in (
            "8.EE.C.8c::d77eb62e-a5e9-560d-ae7b-69ca2f731bce",
            "8.EE.C.8c::237c924f-ff62-5a7b-924c-9015299c518b",
        ):
            for ts in tshapes:
                if ts.get("form_id") != "lin_sys_slope_intercept":
                    errs.append(f"{bkey}.{ts['id']}: 8.EE.C.8c slope-intercept LC must bind form_id='lin_sys_slope_intercept', got {ts.get('form_id')!r}")
        if bkey == "8.EE.C.8b::9cdd3a07-87e5-5b0a-8aec-bb3ef30ed3f1":
            has_cls = any(
                "systems_of_equations_inequalities.linear_system_2d.symbols.derived_symbols.sol_class" in (ts.get("role_map", {}).get("target") or [])
                and ts.get("answer_contract") == "categorical"
                for ts in tshapes
            )
            if not has_cls:
                errs.append(f"{bkey}: 8.EE.C.8b inspection LC must include a sol_class (categorical) shape for unique/none/infinite classification")
        if b.get("standard") == "A-REI.D.11":
            x_sol = "systems_of_equations_inequalities.nonlinear_and_function_intersection_system.symbols.derived_symbols.x_solutions"
            nl_mk = "systems_of_equations_inequalities.nonlinear_and_function_intersection_system"
            exp_fams = (
                {"linear", "exponential"}
                if bkey in ("A-REI.D.11::11ab91b2-6be8-53d9-b0f5-f069b0a55c86", "A-REI.D.11::33c8c36e-587d-5c50-a7b4-3dc1d8e88d94")
                else {"linear", "polynomial", "rational", "absolute_value", "exponential", "logarithmic"}
            )
            for ts in tshapes:
                rm = ts.get("role_map", {})
                tgt_ok = (rm.get("solution_space") == x_sol) or (rm.get("target") == [x_sol])
                if not tgt_ok:
                    errs.append(f"{bkey}.{ts['id']}: A-REI.D.11 LC must target x_solutions, got role_map={rm}")
                spec = ts.get("mode_dd_specs", {}).get(nl_mk, {})
                for sym in ("f_expr", "g_expr"):
                    ff = set(spec.get("dd_bounds", {}).get(sym, {}).get("fields", {}).get("function_family", {}).get("values", []))
                    if ff != exp_fams:
                        errs.append(f"{bkey}.{ts['id']}.{sym}: A-REI.D.11 function_family {sorted(ff)} != expected {sorted(exp_fams)}")

        # categorical_and_two_way_data Stage A review guards (2.MD.D.10 take-apart, 3.MD.B.3 one-step, 8.SP.A.4 / S-CP.A.4 / S-ID.B.5)
        mk_cat1 = "categorical_and_two_way_data.categorical_counts_and_scaled_graphs"
        mk_cat2 = "categorical_and_two_way_data.two_way_frequency_tables"
        if bkey == "2.MD.D.10::51ebaa2d-8bd9-5614-9ed2-2cef16cd341e":
            if not any(
                ts.get("role_map", {}).get("target") == [f"{mk_cat1}.symbols.derived_symbols.take_apart_count"]
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 2.MD.D.10 one-step take-apart LC must target derived_symbols.take_apart_count (not category_diff)")
        if bkey == "3.MD.B.3::33be216e-2109-54ec-aa3e-6c0bd1006c01":
            need_3md = {
                f"{mk_cat1}.symbols.derived_symbols.category_diff",
                f"{mk_cat1}.symbols.derived_symbols.category_sum",
                f"{mk_cat1}.symbols.derived_symbols.take_apart_count",
            }
            if not any(need_3md.issubset(set(ts.get("role_map", {}).get("target", []))) for ts in tshapes):
                errs.append(f"{bkey}: 3.MD.B.3 one-step scaled bar-graph LC must target category_diff, category_sum, and take_apart_count")
        if bkey == "S-CP.A.4::02a71000-c42d-5026-90a7-46e8d0b50fb3":
            if not any(
                ts.get("role_map", {}).get("target") == [f"{mk_cat2}.symbols.derived_symbols.rel_freq_table"]
                and ts.get("answer_contract") == "fraction_or_mixed"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: S-CP.A.4 probability-from-table LC must target rel_freq_table with fraction_or_mixed")
        if bkey in (
            "8.SP.A.4::49eb9d6a-a869-5dea-9f38-8577e21e8b91",
            "S-CP.A.4::42c82996-32ce-57e0-aae7-220894b64286",
            "S-ID.B.5::da7cba64-33be-5c95-82e3-f5471634562d",
        ):
            if not any(
                ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("role_map", {}).get("relation_target") == f"{mk_cat2}.symbols.derived_symbols.is_indep_approx"
                and ts.get("answer_contract") == "boolean"
                and ts.get("required_answer_form") == "canonical_structural"
                for ts in tshapes
            ):
                errs.append(f"{bkey}: two-way association/independence LC must bind sympy.compare_relation on is_indep_approx with boolean/canonical_structural")
        freq_kind_scopes = {
            "S-ID.B.5::7819f30a-b3f1-5161-ad46-3621ec80a560": {"conditional", "conditional_row", "conditional_col"},
            "S-ID.B.5::2a082506-95a0-5dd2-af52-8933eb92479e": {"joint"},
            "S-ID.B.5::f480b087-8be3-58dd-b764-706d8da84d52": {"marginal"},
        }
        if bkey in freq_kind_scopes:
            allowed_fk = freq_kind_scopes[bkey]
            for ts in tshapes:
                fk_vals = set(ts.get("mode_dd_specs", {}).get(mk_cat2, {}).get("dd_bounds", {}).get("freq_kind", {}).get("values", []))
                if not fk_vals or not fk_vals.issubset(allowed_fk):
                    errs.append(f"{bkey}.{ts['id']}: freq_kind values {sorted(fk_vals)} must be a non-empty subset of {sorted(allowed_fk)}")

        # bivariate_data_and_regression Stage A review guards (S-ID.B.6a exponential & quadratic LCs -> reg_exp/reg_quad; S-ID.C.8 -> reg_corr)
        biv_form_expected = {
            "S-ID.B.6a::c8f06609-5e9b-53f2-a23c-577ccffef3aa": "reg_exp",
            "S-ID.B.6a::6a7b6066-843d-5b94-b1d4-6cabf39c8a27": "reg_exp",
            "S-ID.B.6a::c1f8fc7f-1435-5155-9dc4-56334b5f40de": "reg_quad",
            "S-ID.B.6a::0e19bb1d-1e7c-51af-8a86-99a606168194": "reg_quad",
            "S-ID.C.8::b40a23af-76bf-5a22-b2b9-f7b1d27ea17b": "reg_corr",
            "S-ID.C.8::2a983386-31d7-5cba-b407-e899138a48f2": "reg_corr",
        }
        if bkey in biv_form_expected:
            exp_biv_form = biv_form_expected[bkey]
            for ts in tshapes:
                if ts.get("form_id") != exp_biv_form:
                    errs.append(f"{bkey}.{ts['id']}: bivariate_data_and_regression LC must bind form_id={exp_biv_form!r}, got {ts.get('form_id')!r}")

        # pythagorean_and_triangle_trigonometry Stage A contracts (US-OD-20: move proof/derivation LCs out of custom.proof_or_construction_dag)
        pythag_od20_expected = {
            "8.G.B.6::54ee8a5e-cef6-5f6e-b5eb-0290648f1fe3": ("sympy.compare_relation", "pythag_eq"),
            "8.G.B.6::9ca7bb46-66c1-5951-83b6-644359a0b555": ("sympy.equiv_model", "pythag_eq"),
            "G-SRT.C.8::c50e0c6a-34bb-5f95-909e-2a158c9f2cdd": ("sympy.equiv_model", "right_trig_sin"),
            "G-SRT.C.8::c36dea07-04d9-51f0-919b-ed43ec345d6c": ("sympy.equiv_model", "right_trig_sin"),
            "G-SRT.D.10::307615c2-ff78-5c77-aa1c-d4f5c8891fd1": ("sympy.equiv_model", "law_of_sines"),
            "G-SRT.D.10::d531c829-edce-5f6e-92a6-bb614255f9cb": ("sympy.equiv_model", "law_of_cosines"),
            "G-SRT.D.9::e63ee628-3eb1-5fba-a2a1-0de043bf101e": ("sympy.equiv_model", "oblique_area"),
        }
        if bkey in pythag_od20_expected:
            exp_comb, exp_form = pythag_od20_expected[bkey]
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 pythagorean/triangle-trig proof LC must not use custom.proof_or_construction_dag in Stage A")
            if not any(ts.get("combinator_id") == exp_comb and ts.get("form_id") == exp_form for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 pythagorean/triangle-trig LC must bind {exp_comb} on {exp_form}")

        # pythagorean_and_triangle_trigonometry Stage A review contracts (special triangles, converse, G-SRT.D.10/11, A-CED.A.1)
        if bkey in {
            "G-SRT.C.8::c50e0c6a-34bb-5f95-909e-2a158c9f2cdd",
            "G-SRT.C.8::c36dea07-04d9-51f0-919b-ed43ec345d6c",
            "G-SRT.C.8::d2f19b96-c836-5324-a295-b57961774fb6",
            "G-SRT.C.8::70d8b442-56a9-56ca-be39-0a08234adbb9",
        }:
            fids = {ts.get("form_id") for ts in tshapes}
            if not {"right_trig_sin", "right_trig_cos", "right_trig_tan"}.issubset(fids):
                errs.append(f"{bkey}: special-right-triangle LC must bind sin, cos, and tan forms, got {sorted(fids)}")
            if bkey in {
                "G-SRT.C.8::c50e0c6a-34bb-5f95-909e-2a158c9f2cdd",
                "G-SRT.C.8::d2f19b96-c836-5324-a295-b57961774fb6",
            }:
                for ts in tshapes:
                    cell = ts.get("mode_dd_specs", {}).get("pythagorean_and_triangle_trigonometry.pythagorean_and_right_triangle_trig", {})
                    if any(p.get("name") == "b" for p in cell.get("cv_inputs", [])):
                        errs.append(f"{bkey}.{ts['id']}: 30-60-90 LC must not bind independent rational free_param 'b' (long leg is a*sqrt(3))")
        if bkey == "8.G.B.6::09bd90d2-6eb9-5993-96d8-f40026381866":
            if not any(
                ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("form_id") == "pythag_eq"
                and any(
                    p.get("name") == "c_test"
                    for p in ts.get("mode_dd_specs", {}).get("pythagorean_and_triangle_trigonometry.pythagorean_and_right_triangle_trig", {}).get("cv_inputs", [])
                )
                for ts in tshapes
            ):
                errs.append(f"{bkey}: Pythagorean converse classification LC must bind sympy.compare_relation on pythag_eq with c_test")
        if bkey in {
            "G-SRT.D.11::5f9c8934-287c-5151-9711-7decedc08e92",
            "G-SRT.D.11::bbdb5e67-8558-550c-943d-4f533774a3d9",
        }:
            fids = {ts.get("form_id") for ts in tshapes}
            if not {"law_of_sines", "law_of_cosines"}.issubset(fids):
                errs.append(f"{bkey}: G-SRT.D.11 LC must bind both law_of_sines and law_of_cosines, got {sorted(fids)}")
            for ts in tshapes:
                if ts.get("form_id") == "law_of_sines" and any("side_c" in t for t in ts.get("role_map", {}).get("target", [])):
                    errs.append(f"{bkey}.{ts['id']}: law_of_sines shape must not target absent symbol side_c")
        if bkey == "A-CED.A.1::4ebd838a-59cf-5551-a413-213d019ae817":
            if not all(ts.get("combinator_id") == "sympy.solve_for" for ts in tshapes):
                errs.append(f"{bkey}: right-trig equation LC must bind sympy.solve_for")
        if bkey == "A-CED.A.1::6e118b02-6bd2-59a5-b213-94813576f59e":
            if not all(ts.get("combinator_id") == "sympy.solveset_domain" for ts in tshapes):
                errs.append(f"{bkey}: right-trig inequality LC must bind sympy.solveset_domain")
            fids = {ts.get("form_id") for ts in tshapes}
            if not {"right_trig_sin_ineq", "right_trig_cos_ineq", "right_trig_tan_ineq"}.issubset(fids):
                errs.append(f"{bkey}: right-trig inequality LC must bind sin/cos/tan inequality forms, got {sorted(fids)}")
        if bkey == "A-CED.A.1::381baa6d-e842-5f7e-a80e-4d7da491937b":
            if not all(ts.get("combinator_id") == "sympy.equiv_model" for ts in tshapes):
                errs.append(f"{bkey}: create right-trig inequality LC must bind sympy.equiv_model")
            fids = {ts.get("form_id") for ts in tshapes}
            if not {"right_trig_sin_ineq", "right_trig_cos_ineq", "right_trig_tan_ineq"}.issubset(fids):
                errs.append(f"{bkey}: create right-trig inequality LC must bind sin/cos/tan inequality forms, got {sorted(fids)}")
        if bkey in {
            "G-SRT.C.8::d2f19b96-c836-5324-a295-b57961774fb6",
            "G-SRT.C.8::70d8b442-56a9-56ca-be39-0a08234adbb9",
        }:
            for ts in tshapes:
                if ts.get("form_id") == "right_trig_tan" and any(t.endswith(".c") for t in ts.get("role_map", {}).get("target", [])):
                    errs.append(f"{bkey}.{ts['id']}: right_trig_tan shape must not target absent symbol c")
        if bkey in {
            "G-SRT.C.6::19124e02-e18e-5967-822e-c97d936f9f8c",
            "G-SRT.C.6::165b6006-2a0c-573c-8e7b-4253658b3c25",
            "G-SRT.C.6::f2f4bc7b-f00f-5a76-85a7-b57e4dd7909c",
        }:
            fids = {ts.get("form_id") for ts in tshapes}
            if not {"right_trig_sin", "right_trig_cos", "right_trig_tan"}.issubset(fids):
                errs.append(f"{bkey}: G-SRT.C.6 acute-angle trig-ratio LC must bind sin, cos, and tan forms, got {sorted(fids)}")
            if bkey in {
                "G-SRT.C.6::19124e02-e18e-5967-822e-c97d936f9f8c",
                "G-SRT.C.6::f2f4bc7b-f00f-5a76-85a7-b57e4dd7909c",
            } and not all(ts.get("combinator_id") == "sympy.equiv_model" for ts in tshapes):
                errs.append(f"{bkey}: G-SRT.C.6 similarity/definition LC must bind sympy.equiv_model")

        # trigonometric_functions_and_identities Stage A contracts (US-OD-20 + canonical forms + F-TF.A.1 rad/deg compare)
        trig_od20_expected = {
            "F-TF.C.8::701f11cd-130e-58eb-8563-0799d0d46ef8": ("sympy.equiv_model", {"trig_pythag"}),
            "F-TF.C.9::0b02e7de-4ba2-56d0-97c9-e8143edb3c7f": (
                "sympy.equiv_model",
                {"trig_angle_sum", "trig_sin_diff", "trig_cos_sum", "trig_cos_diff", "trig_tan_sum", "trig_tan_diff"},
            ),
        }
        if bkey in trig_od20_expected:
            exp_comb, exp_forms = trig_od20_expected[bkey]
            if any(ts.get("combinator_id") == "custom.proof_or_construction_dag" for ts in tshapes):
                errs.append(f"{bkey}: US-OD-20 trigonometric identity proof LC must not use custom.proof_or_construction_dag in Stage A")
            bound_forms = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == exp_comb}
            missing_forms = exp_forms - bound_forms
            if missing_forms:
                errs.append(f"{bkey}: US-OD-20 trigonometric identity LC must bind {exp_comb} on {sorted(exp_forms)}, missing {sorted(missing_forms)}")
        if bkey == "F-TF.A.1::88d0db5d-fc37-5cba-9f72-f504b83063ca":
            if not any(ts.get("combinator_id") == "sympy.solve_for" and ts.get("form_id") == "unit_circle_rad" for ts in tshapes):
                errs.append(f"{bkey}: F-TF.A.1 LC must bind sympy.solve_for on unit_circle_rad")
            if not any(ts.get("combinator_id") == "sympy.compare_relation" and ts.get("form_id") == "rad_deg_compare" for ts in tshapes):
                errs.append(f"{bkey}: F-TF.A.1 LC must bind sympy.compare_relation on rad_deg_compare for radian-vs-degree comparison")
        if bkey == "F-TF.B.6::5f269067-422f-5eee-bea2-70ebeceb7191":
            if not any(ts.get("combinator_id") == "sympy.equiv_model" and ts.get("form_id") == "restricted_inv_domain" for ts in tshapes):
                errs.append(f"{bkey}: F-TF.B.6 LC must bind sympy.equiv_model on restricted_inv_domain")
        if bkey in (
            "F-TF.B.7::11214591-615b-5929-b649-c2660de7ccaf",
            "F-TF.B.7::b5ef9e72-28b4-55d8-9288-440d870067cd",
            "F-TF.B.7::b92848e4-8e14-5d60-af6c-41767d64e8f9",
        ):
            inv_forms = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.solve_for"}
            need_inv = {"inv_trig_eq", "inv_cos_eq", "inv_tan_eq"}
            if not need_inv.issubset(inv_forms):
                errs.append(f"{bkey}: F-TF.B.7 LC must bind sympy.solve_for on {sorted(need_inv)}, missing {sorted(need_inv - inv_forms)}")
        if bkey == "F-TF.C.9::ed001415-3de2-5554-80f3-9ab31b11f352":
            eval_forms = {ts.get("form_id") for ts in tshapes if ts.get("combinator_id") == "sympy.solve_for"}
            need_eval = {
                "trig_angle_sum_eval", "trig_sin_diff_eval",
                "trig_cos_sum_eval", "trig_cos_diff_eval",
                "trig_tan_sum_eval", "trig_tan_diff_eval",
            }
            if not need_eval.issubset(eval_forms):
                errs.append(f"{bkey}: F-TF.C.9 eval LC must bind all 6 sum/diff eval forms, missing {sorted(need_eval - eval_forms)}")
        if bkey == "S-IC.B.5::d636632c-8847-58fc-a6b1-ccb240339af2":
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("form_id") == "treatment_diff_eq"
                and ts.get("role_map", {}).get("target") == [f"{mk_sic}.symbols.derived_symbols.diff_est"]
                and {"treatment_1_stats", "treatment_2_stats"}.issubset(
                    set(ts.get("mode_dd_specs", {}).get(mk_sic, {}).get("dd_bounds", {}).keys())
                )
                for ts in tshapes
            ):
                errs.append(f"{bkey}: S-IC.B.5 two-treatment simulation LC must bind treatment_diff_eq targeting diff_est with both treatment_1_stats and treatment_2_stats in dd_bounds")
        if bkey == "S-IC.B.5::c1e5babb-4a2b-5244-9afd-6c4f621c8f39":
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("combinator_id") == "sympy.compare_relation"
                and ts.get("form_id") == "treatment_diff_eq"
                and ts.get("role_map", {}).get("relation_target") == f"{mk_sic}.symbols.derived_symbols.is_significant"
                and {"treatment_1_stats", "treatment_2_stats"}.issubset(
                    set(ts.get("mode_dd_specs", {}).get(mk_sic, {}).get("dd_bounds", {}).keys())
                )
                for ts in tshapes
            ):
                errs.append(f"{bkey}: S-IC.B.5 two-treatment significance LC must bind sympy.compare_relation on treatment_diff_eq targeting is_significant with both treatment_1_stats and treatment_2_stats in dd_bounds")
        if bkey in (
            "7.SP.A.2::c5ae0dd5-c795-5993-995f-88b284782c0b",
            "S-IC.B.4::feff0e2e-1723-5c71-a070-73329607fe26",
        ):
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("form_id") == "pop_prop_est"
                and ts.get("role_map", {}).get("target") == [f"{mk_sic}.symbols.derived_symbols.scaled_pop_est"]
                for ts in tshapes
            ):
                errs.append(f"{bkey}: population estimation LC must bind pop_prop_est targeting scaled_pop_est")
        if bkey == "S-IC.B.4::e33be58c-4221-5a87-a305-3399dbb0da7d":
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("form_id") == "margin_of_error_eq"
                and ts.get("role_map", {}).get("target") == [f"{mk_sic}.symbols.derived_symbols.margin_of_error"]
                for ts in tshapes
            ):
                errs.append(f"{bkey}: S-IC.B.4 margin-of-error LC must bind margin_of_error_eq targeting margin_of_error")
        if bkey in (
            "7.SP.A.2::8cf753cf-796f-5ceb-8509-3ee295c348d5",
            "7.SP.A.2::67bdbbc4-3be3-522f-bbb6-83d2e5853a39",
            "7.SP.A.2::6f445725-a872-5116-9de7-881d78cb4966",
        ):
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("form_id") == "sample_variation_eq"
                and ts.get("role_map", {}).get("target") == [f"{mk_sic}.symbols.derived_symbols.est_spread"]
                for ts in tshapes
            ):
                errs.append(f"{bkey}: 7.SP.A.2 sample-variation LC must bind sample_variation_eq targeting est_spread")
        if bkey == "S-IC.A.2::37f6f18a-31a6-5f8f-8955-f886a465bd76":
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("form_id") == "sim_model_diff_eq"
                and ts.get("role_map", {}).get("target") == [f"{mk_sic}.symbols.derived_symbols.sim_prop_diff"]
                and "model_prop" in ts.get("mode_dd_specs", {}).get(mk_sic, {}).get("dd_bounds", {})
                for ts in tshapes
            ):
                errs.append(f"{bkey}: S-IC.A.2 simulation LC must bind sim_model_diff_eq targeting sim_prop_diff with model_prop in dd_bounds")
        if bkey == "S-IC.A.1::627bb7cb-2ab9-5511-ad64-2b9c46e23791":
            mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
            if not any(
                ts.get("role_map", {}).get("target") == [f"{mk_sic}.properties.parameter_vs_statistic"]
                for ts in tshapes
            ):
                errs.append(f"{bkey}: S-IC.A.1 parameter-vs-statistic LC must target properties.parameter_vs_statistic")
        if bkey == "F-BF.A.2::647a607c-1c33-59f7-8fb7-7dd212bf884e":
            mk_seq = "sequences_and_series.arithmetic_geometric_recursive_explicit"
            need = {
                ("seq_arith", "recursive_expr", "arithmetic"),
                ("seq_arith_rec", "explicit_expr", "arithmetic"),
                ("seq_geom", "recursive_expr", "geometric"),
                ("seq_geom_rec", "explicit_expr", "geometric"),
            }
            have = set()
            for ts in tshapes:
                rm = ts.get("role_map", {})
                kv = ts.get("mode_dd_specs", {}).get(mk_seq, {}).get("dd_bounds", {}).get("seq_kind", {}).get("values")
                if ts.get("combinator_id") == "sympy.simplify_or_convert" and kv in (["arithmetic"], ["geometric"]):
                    have.add((ts.get("form_id"), str(rm.get("target_form", "")).rsplit(".", 1)[-1], kv[0]))
            if have != need:
                errs.append(f"{bkey}: F-BF.A.2 recursive<->explicit LC must bind both directions for arithmetic and geometric with seq_kind pinned; missing {sorted(need - have)}, extra {sorted(have - need)}")
        if bkey == "F-BF.A.2::610110ea-77f4-5944-8b31-6d1f340f5722":
            mk_seq = "sequences_and_series.arithmetic_geometric_recursive_explicit"
            if not any(
                ts.get("combinator_id") == "sympy.simplify_or_convert"
                and ts.get("form_id") == "seq_geom"
                and ts.get("role_map", {}).get("expr") == f"{mk_seq}.forms.seq_geom"
                and ts.get("role_map", {}).get("target_form") == f"{mk_seq}.symbols.derived_symbols.recursive_expr"
                for ts in tshapes
            ):
                errs.append(
                    f"{bkey}: F-BF.A.2 geometric-from-exponential recursive LC must bind sympy.simplify_or_convert "
                    f"from forms.seq_geom to derived_symbols.recursive_expr"
                )
        if bkey == "G-C.A.2::b0669eef-f6e8-5fec-9b0d-a4104550c92e":
            mk_seg = "circle_theorems_arcs_sectors.circle_segments_and_power"
            required_seg_pairs = {
                ("radius_chord_perp", "chord_len"),
                ("radius_tangent_right_tri", "ext_dist"),
                ("two_tangents_equal", "tan_len_2"),
                ("intersecting_chords_power", "seg_d"),
                ("secant_secant_power", "int_2"),
                ("secant_tangent_power", "tan_sec_len"),
            }
            found_seg_pairs = {
                (ts.get("form_id"), (ts.get("role_map", {}).get("target") or [""])[0].split(".")[-1])
                for ts in tshapes
                if ts.get("combinator_id") == "sympy.solve_for"
                and ts.get("role_map", {}).get("expr") == f"{mk_seg}.forms.{ts.get('form_id')}"
                and ts.get("role_map", {}).get("target") == [f"{mk_seg}.symbols.derived_symbols.{(ts.get('role_map', {}).get('target') or [''])[0].split('.')[-1]}"]
            }
            missing_seg = sorted(required_seg_pairs - found_seg_pairs)
            if missing_seg:
                errs.append(
                    f"{bkey}: G-C.A.2 radii/chords/tangents/secants LC missing circle_segments_and_power "
                    f"(form, target) pairs {missing_seg}"
                )
        if bkey == "G-C.A.2::9646cd38-fc5d-59a7-9728-df655c9afa69":
            mk_seg = "circle_theorems_arcs_sectors.circle_segments_and_power"
            if not any(
                ts.get("combinator_id") == "sympy.solve_for"
                and ts.get("form_id") == "radius_tangent_right_tri"
                and ts.get("role_map", {}).get("expr") == f"{mk_seg}.forms.radius_tangent_right_tri"
                and ts.get("role_map", {}).get("target") == [f"{mk_seg}.symbols.derived_symbols.ext_dist"]
                for ts in tshapes
            ):
                errs.append(
                    f"{bkey}: G-C.A.2 radius-tangent perpendicularity LC must bind circle_segments_and_power "
                    f"forms.radius_tangent_right_tri targeting derived_symbols.ext_dist"
                )
    return errs


_DENOM_LIST_RE = re.compile(
    r"\bdenominators?\s+(?:limited\s+to\s+|of\s+|are\s+|only\s+|in\s+)?([0-9,\s]+(?:and\s+\d+)?)",
    re.IGNORECASE,
)


def _extract_stated_denominators(lc_desc: str, std_desc: str) -> set[int] | None:
    """Extract effective CCSSM/LC denominator set; CCSSM standard ceiling caps wider KG LC lists, narrower LC lists refine."""
    def _parse(text: str, prefer_limited: bool = False) -> set[int] | None:
        if not text:
            return None
        if prefer_limited:
            m_lim = re.search(
                r"limited\s+to\s+(?:fractions\s+with\s+)?denominators?\s+(?:of\s+)?([0-9,\s]+(?:and\s+\d+)?)",
                text,
                re.IGNORECASE,
            )
            if m_lim:
                nums = {int(x) for x in re.findall(r"\d+", m_lim.group(1))}
                if nums:
                    return nums
        nums: set[int] = set()
        for m in _DENOM_LIST_RE.finditer(text):
            nums.update(int(x) for x in re.findall(r"\d+", m.group(1)))
        return nums or None

    std_set = _parse(std_desc, prefer_limited=True)
    lc_set = _parse(lc_desc, prefer_limited=False)
    if std_set and lc_set:
        inter = std_set & lc_set
        return inter if inter else std_set
    return lc_set or std_set


def check_7_typed_dd_bounds_slices_and_witnesses(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    errs: list[str] = []
    mode_free = {
        f"{k['kernel_id']}.{m['mode_id']}": {p["name"] for p in m["symbols"]["free_params"]}
        for k in plan.get("math_kernels", [])
        for m in k["modes"]
    }
    for b in plan.get("lc_bindings", []):
        bkey = b["binding"]
        for ts in b.get("task_shapes", []):
            ts_id = ts["id"]
            mdd = ts.get("mode_dd_specs")
            if not isinstance(mdd, dict):
                errs.append(f"{bkey}.{ts_id}: missing inline mode_dd_specs dict")
                continue
            expected_mks = {f"{kr['kernel']}.{kr['mode']}" for kr in ts["kernel_refs"]}
            if set(mdd.keys()) != expected_mks:
                errs.append(f"{bkey}.{ts_id}: mode_dd_specs keys {sorted(mdd.keys())} != kernel_refs {sorted(expected_mks)}")
                continue
            for mk, cell in mdd.items():
                declared = mode_free.get(mk, set())
                cv_inputs = cell.get("cv_inputs", [])
                req = {p["name"] for p in cv_inputs}
                if not req or not req.issubset(declared):
                    errs.append(f"{bkey}.{ts_id} ({mk}): invalid cv_inputs {sorted(req)}")
                    continue
                ddb = cell.get("dd_bounds", {})
                if set(ddb.keys()) != req:
                    errs.append(f"{bkey}.{ts_id} ({mk}): dd_bounds keys {sorted(ddb.keys())} != cv_inputs {sorted(req)}")
                    continue
                for pname, desc in ddb.items():
                    errs.extend(_verify_desc_structure(f"{bkey}.{mk}.{pname}", desc))

                dcs = cell.get("domain_constraints", [])
                # Cross-check rational_range denominators (and explicit denominator param b on fraction_unit_decomposition) against CCSSM/LC limits
                stated_dens = _extract_stated_denominators(b.get("lc_description", ""), b.get("standard_description", ""))
                if stated_dens is not None:
                    if mk == "fraction_arithmetic.fraction_unit_decomposition" and "b" in ddb and ddb["b"].get("kind") == "finite_set":
                        bvals = set(ddb["b"].get("values", []))
                        if bvals != stated_dens:
                            errs.append(f"{bkey}.{mk}.b: denominator set {sorted(bvals)} != LC/standard allowed set {sorted(stated_dens)}")
                    rr_params = [(p, d) for p, d in ddb.items() if isinstance(d, dict) and d.get("kind") == "rational_range"]
                    if rr_params:
                        lc_low = b.get("lc_description", "").lower()
                        allow_whole = "whole number" in lc_low
                        is_respective = "respective" in lc_low
                        allowed = stated_dens | ({1} if allow_whole else set())
                        union_dens: set[int] = set()
                        for pname, desc in rr_params:
                            dens = desc.get("denominators")
                            if not isinstance(dens, list) or not dens:
                                errs.append(f"{bkey}.{mk}.{pname}: LC/standard states denominators {sorted(stated_dens)} but rational_range omits denominators")
                                continue
                            dset = set(dens)
                            union_dens |= dset
                            extra_d = sorted(dset - allowed)
                            if extra_d:
                                errs.append(f"{bkey}.{mk}.{pname}: denominators {extra_d} exceed LC/standard allowed set {sorted(allowed)}")
                            if not is_respective:
                                missing_d = sorted(stated_dens - dset)
                                if missing_d:
                                    errs.append(f"{bkey}.{mk}.{pname}: denominators {sorted(dset)} missing LC/standard denominator(s) {missing_d}")
                        if is_respective:
                            missing_u = sorted(stated_dens - union_dens)
                            if missing_u:
                                errs.append(f"{bkey}.{mk}: union of denominators {sorted(union_dens)} missing respective LC/standard denominator(s) {missing_u}")
                            if stated_dens == {10, 100} and "f1" in ddb and "f2" in ddb:
                                if not ("f1.denominator == 10" in dcs and "f2.denominator == 100" in dcs):
                                    errs.append(f"{bkey}.{mk}: respective denominators 10 and 100 LC must declare domain_constraints 'f1.denominator == 10' and 'f2.denominator == 100'")
                        if ("like denominator" in lc_low or "same denominator" in lc_low) and "f1" in ddb and "f2" in ddb:
                            if not any("==" in dc and "denominator" in dc for dc in dcs):
                                errs.append(f"{bkey}.{mk}: like/same denominator LC must declare 'f1.denominator == f2.denominator' in domain_constraints")

                dcs = cell.get("domain_constraints", [])
                lc_low_dd = b.get("lc_description", "").lower()
                # A-APR.D.7 degree-two & linear-denominator DD adherence
                if b.get("standard") == "A-APR.D.7" and mk == "rational_and_radical_equations_functions.rational_expr_ops_and_asymptote_graphs":
                    if "up to degree two" in lc_low_dd:
                        for rp in ("r1", "r2"):
                            deg_max = ddb.get(rp, {}).get("fields", {}).get("max_degree", {}).get("max")
                            if deg_max is None or deg_max > 2:
                                errs.append(f"{bkey}.{mk}.{rp}.max_degree: degree-two LC has max_degree={deg_max!r} > 2")
                    if "denominators of both" in lc_low_dd and "linear" in lc_low_dd:
                        for rp in ("r1", "r2"):
                            ddeg = ddb.get(rp, {}).get("fields", {}).get("denom_max_degree", {})
                            if ddeg.get("min") != 1 or ddeg.get("max") != 1:
                                errs.append(f"{bkey}.{mk}.{rp}.denom_max_degree: linear-denominator LC requires [1, 1], got {ddeg!r}")
                # Radical LCs on rational_and_radical_eq_ineq_graphs must bind LC-faithful root_index
                if mk == "rational_and_radical_equations_functions.rational_and_radical_eq_ineq_graphs" and ts.get("form_id") in ("rad_eq", "rad_graph"):
                    ri = ddb.get("root_index", {})
                    ri_vals = ri.get("values") if ri.get("kind") == "finite_set" else None
                    em_vals = ddb.get("extraneous_mode", {}).get("values", [])
                    if em_vals == ["required"]:
                        if ri_vals != [2]:
                            errs.append(f"{bkey}.{mk}.root_index: extraneous-required radical LC requires even root_index=[2], got {ri_vals!r}")
                    elif "cube root" in lc_low_dd and "square root" not in lc_low_dd:
                        if ri_vals != [3]:
                            errs.append(f"{bkey}.{mk}.root_index: cube-root LC requires root_index=[3], got {ri_vals!r}")
                    elif "square root" in lc_low_dd and "cube root" not in lc_low_dd:
                        if ri_vals != [2]:
                            errs.append(f"{bkey}.{mk}.root_index: square-root LC requires root_index=[2], got {ri_vals!r}")
                    else:
                        if not isinstance(ri_vals, list) or set(ri_vals) != {2, 3}:
                            errs.append(f"{bkey}.{mk}.root_index: general radical LC requires root_index in {{2, 3}}, got {ri_vals!r}")
                slices = cell.get("dd_slices", [])
                for sl in slices:
                    sb = sl.get("slice_bounds", {})
                    for pname, sdesc in sb.items():
                        if pname not in ddb:
                            errs.append(f"{bkey}.{mk}.slice[{sl.get('slice_id')}]: unknown key {pname!r}")
                            continue
                        errs.extend(_verify_desc_structure(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{pname}", sdesc))
                        if sdesc.get("kind") != ddb[pname].get("kind"):
                            errs.append(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{pname}: kind mismatch")
                        else:
                            errs.extend(_verify_slice_contained(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{pname}", sdesc, ddb[pname]))

                fw = cell.get("feasibility_witness", {})
                for wkey in ("dd_min", "dd_max"):
                    w = fw.get(wkey)
                    if not isinstance(w, dict):
                        errs.append(f"{bkey}.{mk}: missing {wkey} witness")
                        continue
                    for pname, desc in ddb.items():
                        if pname not in w:
                            errs.append(f"{bkey}.{mk}.{wkey}: missing '{pname}'")
                        else:
                            errs.extend(_verify_witness_value(f"{bkey}.{mk}.{wkey}.{pname}", w[pname], desc))
                    for dc in dcs:
                        try:
                            ok = _eval_constraint(dc, w)
                        except Exception as exc:
                            errs.append(f"{bkey}.{mk}.{wkey}: constraint '{dc}' raised {exc}")
                            continue
                        if not ok:
                            errs.append(f"{bkey}.{mk}.{wkey}: violated domain_constraint '{dc}'")
                    if slices and not any(
                        _witness_satisfies_slice(w, _merge_slice_bounds(ddb, sl.get("slice_bounds", {})), list(dcs) + list(sl.get("slice_constraints", [])))
                        for sl in slices
                    ):
                        errs.append(f"{bkey}.{mk}.{wkey}: witness {w} falls in dead space outside all dd_slices")

                for sl in slices:
                    sfw = sl.get("feasibility_witness", {})
                    eff = _merge_slice_bounds(ddb, sl.get("slice_bounds", {}))
                    sl_dcs = list(dcs) + list(sl.get("slice_constraints", []))
                    for wkey in ("dd_min", "dd_max"):
                        sw = sfw.get(wkey)
                        if not isinstance(sw, dict):
                            errs.append(f"{bkey}.{mk}.slice[{sl.get('slice_id')}]: missing {wkey}")
                            continue
                        for pname, desc in eff.items():
                            if pname not in sw:
                                errs.append(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{wkey}: missing '{pname}'")
                            else:
                                errs.extend(_verify_witness_value(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{wkey}.{pname}", sw[pname], desc))
                        for dc in sl_dcs:
                            try:
                                if not _eval_constraint(dc, sw):
                                    errs.append(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{wkey}: violated '{dc}'")
                            except Exception as exc:
                                errs.append(f"{bkey}.{mk}.slice[{sl.get('slice_id')}].{wkey}: '{dc}' raised {exc}")
    return errs


def check_8_enum_and_domain_hygiene(ctx: dict[str, Any]) -> list[str]:
    """Verify enum hygiene, exponential base positivity, step consistency, paired <=/>=, and str_enum containment.

    NAMED LIMIT (read-only approved digest): legacy remainder_policy aliases ('exact_remainder',
    'drop_remainder', 'round_up') are allow-listed only on already-approved whole_mult_div.quotient_with_remainder
    and the 5 read-only 4.OA.A.3 multi-kernel bindings that share whole_mult_div's approved digest. All other
    44 kernels / 101 modes are strictly enforced.
    """
    plan = ctx["plan"]
    errs: list[str] = []
    declared_enums: dict[tuple[str, str], set[str]] = {}
    for k in plan.get("math_kernels", []):
        kid = k["kernel_id"]
        for m in k["modes"]:
            mk = f"{kid}.{m['mode_id']}"
            for p in m["symbols"]["free_params"]:
                if p.get("math_type") == "str_enum" and p.get("domain_values"):
                    declared_enums[(mk, p["name"])] = set(p["domain_values"])

    _APPROVED_ENUM_ALIASES = {
        ("whole_mult_div.quotient_with_remainder", "remainder_policy"): {"exact_remainder", "drop_remainder", "round_up"},
    }
    _APPROVED_MULTI_BINDINGS: set[str] = set()

    for b in plan.get("lc_bindings", []):
        bkey = b["binding"]
        grade = b["grade"]
        for ts in b.get("task_shapes", []):
            fid = ts.get("form_id")
            for mk, cell in ts.get("mode_dd_specs", {}).items():
                ddb = cell.get("dd_bounds", {})
                dcs = cell.get("domain_constraints", [])
                lc_low_dd = b.get("lc_description", "").lower()
                # A-APR.D.7 degree-two & linear-denominator DD adherence
                if b.get("standard") == "A-APR.D.7" and mk == "rational_and_radical_equations_functions.rational_expr_ops_and_asymptote_graphs":
                    if "up to degree two" in lc_low_dd:
                        for rp in ("r1", "r2"):
                            deg_max = ddb.get(rp, {}).get("fields", {}).get("max_degree", {}).get("max")
                            if deg_max is None or deg_max > 2:
                                errs.append(f"{bkey}.{mk}.{rp}.max_degree: degree-two LC has max_degree={deg_max!r} > 2")
                    if "denominators of both" in lc_low_dd and "linear" in lc_low_dd:
                        for rp in ("r1", "r2"):
                            ddeg = ddb.get(rp, {}).get("fields", {}).get("denom_max_degree", {})
                            if ddeg.get("min") != 1 or ddeg.get("max") != 1:
                                errs.append(f"{bkey}.{mk}.{rp}.denom_max_degree: linear-denominator LC requires [1, 1], got {ddeg!r}")
                # Radical LCs on rational_and_radical_eq_ineq_graphs must bind LC-faithful root_index
                if mk == "rational_and_radical_equations_functions.rational_and_radical_eq_ineq_graphs" and ts.get("form_id") in ("rad_eq", "rad_graph"):
                    ri = ddb.get("root_index", {})
                    ri_vals = ri.get("values") if ri.get("kind") == "finite_set" else None
                    em_vals = ddb.get("extraneous_mode", {}).get("values", [])
                    if em_vals == ["required"]:
                        if ri_vals != [2]:
                            errs.append(f"{bkey}.{mk}.root_index: extraneous-required radical LC requires even root_index=[2], got {ri_vals!r}")
                    elif "cube root" in lc_low_dd and "square root" not in lc_low_dd:
                        if ri_vals != [3]:
                            errs.append(f"{bkey}.{mk}.root_index: cube-root LC requires root_index=[3], got {ri_vals!r}")
                    elif "square root" in lc_low_dd and "cube root" not in lc_low_dd:
                        if ri_vals != [2]:
                            errs.append(f"{bkey}.{mk}.root_index: square-root LC requires root_index=[2], got {ri_vals!r}")
                    else:
                        if not isinstance(ri_vals, list) or set(ri_vals) != {2, 3}:
                            errs.append(f"{bkey}.{mk}.root_index: general radical LC requires root_index in {{2, 3}}, got {ri_vals!r}")
                slices = cell.get("dd_slices", [])

                for pname, desc in ddb.items():
                    if desc.get("kind") == "finite_set":
                        vals = desc.get("values", [])
                        if (mk, pname) in declared_enums:
                            use_alias = (
                                mk == "whole_mult_div.quotient_with_remainder"
                                or bkey in _APPROVED_MULTI_BINDINGS
                            )
                            allowed = declared_enums[(mk, pname)] | (_APPROVED_ENUM_ALIASES.get((mk, pname), set()) if use_alias else set())
                            extra_vals = sorted(set(vals) - allowed)
                            if extra_vals:
                                errs.append(f"{bkey} ({mk}): {pname} values {extra_vals} not in declared domain_values {sorted(declared_enums[(mk, pname)])}")
                        if vals == ["standard"]:
                            errs.append(f"{bkey} ({mk}): {pname} has forbidden silent placeholder ['standard']")
                        if pname == "plot_type" and grade in ("K", "1", "2", "3", "4", "5"):
                            bad = [v for v in vals if v in ("histogram", "box_plot")]
                            if bad:
                                errs.append(f"{bkey} (G{grade}, {mk}): plot_type leaks Grade 6+ plots {bad}")
                    if mk == "exponential_and_logarithmic_functions.exp_modeling_rewriting_and_comparison" and pname == "b":
                        if Fraction(str(desc.get("min", "0"))) <= 0 or "b > 0" not in dcs:
                            errs.append(f"{bkey} ({mk}): exponential base b must be strictly positive")
                    if len(slices) >= 2 and desc.get("kind") == "int_range" and desc.get("step", 1) > 1:
                        for sl in slices:
                            sb = sl.get("slice_bounds", {}).get(pname)
                            if sb and sb.get("kind") == "int_range" and sb.get("step", 1) < desc.get("step", 1):
                                errs.append(f"{bkey} ({mk}): envelope {pname}.step={desc['step']} contradicts slice {sl.get('slice_id')} (step={sb.get('step', 1)})")

                # Paired <= and >= on identical LHS/RHS must be canonicalized to ==
                for scope_label, c_list in [("domain_constraints", dcs)] + [
                    (f"slice[{sl.get('slice_id')}].slice_constraints", sl.get("slice_constraints", []))
                    for sl in slices
                ]:
                    le_pairs: set[tuple[str, str]] = set()
                    ge_pairs: set[tuple[str, str]] = set()
                    for dc in c_list:
                        m_le = re.fullmatch(r"\s*(.+?)\s*<=\s*(.+?)\s*", dc)
                        if m_le:
                            le_pairs.add((m_le.group(1), m_le.group(2)))
                        m_ge = re.fullmatch(r"\s*(.+?)\s*>=\s*(.+?)\s*", dc)
                        if m_ge:
                            ge_pairs.add((m_ge.group(1), m_ge.group(2)))
                    for lhs, rhs in sorted(le_pairs & ge_pairs):
                        errs.append(f"{bkey} ({mk}): {scope_label} has paired '{lhs} <= {rhs}' and '{lhs} >= {rhs}'; must be canonicalized to '{lhs} == {rhs}'")

                if len(slices) >= 2:
                    for dc in dcs:
                        if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*\s*%\s*(?:10|100)\s*==\s*0", dc):
                            in_slices = [dc in sl.get("slice_constraints", []) for sl in slices]
                            if any(in_slices) and not all(in_slices):
                                errs.append(f"{bkey} ({mk}): branch-only modular constraint '{dc}' leaked to global domain_constraints")

                if mk == "whole_add_sub.add_sub_properties" and "operation" in ddb and "strategy_property" in ddb:
                    ops = set(ddb["operation"].get("values", []))
                    props = set(ddb["strategy_property"].get("values", []))
                    if ops == {"subtract"} and (props & {"commutative", "associative_make_ten"}):
                        errs.append(f"{bkey} ({mk}): subtract-only cell has invalid strategy_property {sorted(props)}")
                    if fid == "assoc_make_ten":
                        if ops != {"add"} or "commutative" in props:
                            errs.append(f"{bkey} ({mk}): form_id=assoc_make_ten invalid op={sorted(ops)} sp={sorted(props)}")
                    elif fid == "comm_eq":
                        if ops != {"add"} or props != {"commutative"}:
                            errs.append(f"{bkey} ({mk}): form_id=comm_eq must scope op=['add'] sp=['commutative']")
                    elif fid == "pv_combine":
                        if props != {"place_value_decompose"}:
                            errs.append(f"{bkey} ({mk}): form_id=pv_combine must scope strategy_property=['place_value_decompose'], got {sorted(props)}")
                    elif fid == "decomp_sub":
                        if ops != {"subtract"}:
                            errs.append(f"{bkey} ({mk}): form_id=decomp_sub must scope op=['subtract']")

                if mk == "whole_mult_div.mult_div_exact":
                    if "operation" in ddb:
                        ops = set(ddb["operation"].get("values", []))
                        if fid in ("md_div", "pv_partial_quotient_exact", "dist_div_exact"):
                            if ops != {"divide"}:
                                errs.append(f"{bkey} ({mk}): form_id={fid} must scope operation=['divide'], got {sorted(ops)}")
                            if ddb.get("a", {}).get("kind") == "int_range" and ddb["a"].get("min", 0) < 1:
                                errs.append(f"{bkey} ({mk}): form_id={fid} requires divisor a.min >= 1")
                        elif fid == "equal_addends_sum":
                            if ops != {"multiply"}:
                                errs.append(f"{bkey} ({mk}): form_id=equal_addends_sum must scope operation=['multiply'], got {sorted(ops)}")
                    if "property_focus" in ddb:
                        props = set(ddb["property_focus"].get("values", []))
                        if fid == "comm_mult" and props != {"commutative"}:
                            errs.append(f"{bkey} ({mk}): form_id=comm_mult must scope property_focus=['commutative'], got {sorted(props)}")
                        elif fid == "assoc_mult" and props != {"associative"}:
                            errs.append(f"{bkey} ({mk}): form_id=assoc_mult must scope property_focus=['associative'], got {sorted(props)}")
                        elif fid == "pv_tens_mult" and "b % 10 == 0" not in dcs:
                            errs.append(f"{bkey} ({mk}): form_id=pv_tens_mult requires 'b % 10 == 0' in domain_constraints")
                        elif fid == "dist_partial" and props and props <= {"commutative", "associative"}:
                            errs.append(f"{bkey} ({mk}): form_id=dist_partial must not bind commutative/associative-only property_focus={sorted(props)}")
                        elif fid == "dist_div_exact" and props != {"distributive"}:
                            errs.append(f"{bkey} ({mk}): form_id=dist_div_exact must scope property_focus=['distributive'], got {sorted(props)}")
                        elif fid == "pv_partial_quotient_exact" and props != {"place_value_decompose"}:
                            errs.append(f"{bkey} ({mk}): form_id=pv_partial_quotient_exact must scope property_focus=['place_value_decompose'], got {sorted(props)}")

                if mk.startswith("shapes_attributes_classification_symmetry."):
                    lc_low = b.get("lc_description", "").lower()
                    spec_key = "shape_spec" if "shape_spec" in ddb else ("poly_spec" if "poly_spec" in ddb else None)
                    if spec_key and ddb[spec_key].get("kind") == "composite_struct":
                        sfields = ddb[spec_key].get("fields", {})
                        if "coord_range" in sfields:
                            errs.append(f"{bkey} ({mk}): {spec_key} must not contain unused 1-axis 'coord_range'")
                        sp_vals = sfields.get("shape_pool", {}).get("values", [])
                        bad_prose = [v for v in sp_vals if any(ch in str(v) for ch in ("<", ";", "/"))]
                        if bad_prose:
                            errs.append(f"{bkey} ({mk}): shape_pool contains non-atomic prose hierarchy token(s) {bad_prose}")
                        if ("three-dimensional" in lc_low or "cube" in lc_low or "solid" in lc_low):
                            solids = {"cube", "cone", "cylinder", "sphere", "rectangular_prism"}
                            if not (set(sp_vals) & solids):
                                errs.append(f"{bkey} ({mk}): 3D/cube LC shape_pool {sp_vals} contains no 3D solids")

                if mk in (
                    "relations_and_function_concepts.function_definition_notation_eval",
                    "relations_and_function_concepts.key_features_piecewise_and_avg_rate",
                ):
                    lc_low = b.get("lc_description", "").lower()
                    spec_key = "relation_spec" if "relation_spec" in ddb else "f_expr"
                    sfields = ddb.get(spec_key, {}).get("fields", {})
                    fams = sfields.get("func_family", {}).get("values", [])
                    if not fams:
                        errs.append(f"{bkey} ({mk}): {spec_key} must declare explicit func_family values")
                    if "polynomial" in fams and "poly_degree" not in sfields:
                        errs.append(f"{bkey} ({mk}): polynomial-capable {spec_key} must declare explicit poly_degree int_range DD")
                    if "piecewise" in lc_low:
                        if fid not in ("func_piecewise_eval", "func_piecewise_def"):
                            errs.append(f"{bkey} ({mk}): piecewise LC must bind form_id in ('func_piecewise_eval', 'func_piecewise_def'), got {fid!r}")
                        if "num_pieces" not in sfields or "piece_family" not in sfields:
                            errs.append(f"{bkey} ({mk}): piecewise LC {spec_key} must declare num_pieces and piece_family")
                    elif "linear function" in lc_low and not any(w in lc_low for w in ("nonlinear", "quadratic", "exponential", "piecewise")):
                        pd = sfields.get("poly_degree", {})
                        if pd.get("min") != 1 or pd.get("max") != 1:
                            errs.append(f"{bkey} ({mk}): explicit linear LC must bind poly_degree=[1, 1], got {pd}")
                    elif "quadratic function" in lc_low and not any(w in lc_low for w in ("linear", "exponential", "piecewise")):
                        pd = sfields.get("poly_degree", {})
                        if pd.get("min") != 2 or pd.get("max") != 2:
                            errs.append(f"{bkey} ({mk}): explicit quadratic LC must bind poly_degree=[2, 2], got {pd}")
                    elif "exponential function" in lc_low and not any(w in lc_low for w in ("linear", "quadratic", "piecewise")):
                        if "exponential" not in fams or "polynomial" in fams:
                            errs.append(f"{bkey} ({mk}): explicit exponential LC must scope func_family to exponential (no polynomial), got {fams}")

                if mk == "relations_and_function_concepts.two_function_feature_comparison":
                    for fn in ("feat_f", "feat_g"):
                        ffields = ddb.get(fn, {}).get("fields", {})
                        fvals = ffields.get("family", {}).get("values", [])
                        if any(v in ("linear", "quadratic") for v in fvals):
                            errs.append(f"{bkey} ({mk}): {fn}.family must use hybrid 'polynomial' + poly_degree instead of {fvals}")
                        if "polynomial" in fvals and "poly_degree" not in ffields:
                            errs.append(f"{bkey} ({mk}): {fn} with 'polynomial' family must declare explicit poly_degree int_range DD")

                if mk == "function_building_transformations_inverses.function_transformations_and_parity":
                    lc_low = b.get("lc_description", "").lower()
                    bf_fields = ddb.get("base_f", {}).get("fields", {})
                    fams = bf_fields.get("func_family", {}).get("values", [])
                    if not fams:
                        errs.append(f"{bkey} ({mk}): base_f must declare explicit func_family values")
                    if "polynomial" in fams and "poly_degree" not in bf_fields:
                        errs.append(f"{bkey} ({mk}): polynomial-capable base_f must declare explicit poly_degree int_range DD")
                    family_checks = [
                        ("linear function", ["polynomial"], (1, 1)),
                        ("quadratic function", ["polynomial"], (2, 2)),
                        ("cubic function", ["polynomial"], (3, 3)),
                        ("absolute value function", ["abs_value"], None),
                        ("exponential function", ["exponential"], None),
                        ("logarithmic function", ["logarithmic"], None),
                        ("square root function", ["radical"], None),
                        ("simple rational function", ["rational"], None),
                        ("inverse variation function", ["inverse_variation"], None),
                    ]
                    for phrase, exp_fams, exp_deg in family_checks:
                        if phrase in lc_low:
                            if fams != exp_fams:
                                errs.append(f"{bkey} ({mk}): '{phrase}' LC must scope base_f.func_family={exp_fams}, got {fams}")
                            if exp_deg is not None:
                                pd = bf_fields.get("poly_degree", {})
                                if (pd.get("min"), pd.get("max")) != exp_deg:
                                    errs.append(f"{bkey} ({mk}): '{phrase}' LC must bind poly_degree={list(exp_deg)}, got {pd}")
                            break

                # linear_equations_inequalities_1d: strictly linear degree (max_degree == [1, 1]) on lhs/rhs
                if mk.startswith("linear_equations_inequalities_1d."):
                    for side in ("lhs", "rhs"):
                        md = ddb.get(side, {}).get("fields", {}).get("max_degree")
                        if md and (md.get("min"), md.get("max")) != (1, 1):
                            errs.append(
                                f"{bkey} ({mk}): linear_equations_inequalities_1d {side}.max_degree must be [1, 1], got {md}"
                            )
    return errs


def check_9_cv_examples_sympy_verified(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    errs: list[str] = []
    binding_idx = {b["binding"]: b for b in plan.get("lc_bindings", [])}
    needed_pairs: set[tuple[str, str]] = set()
    for b in plan.get("lc_bindings", []):
        for ts in b.get("task_shapes", []):
            cid = ts["combinator_id"]
            for kr in ts["kernel_refs"]:
                needed_pairs.add((kr["kernel"], cid))

    examples = plan.get("cv_examples", [])
    got_pairs: set[tuple[str, str]] = set()
    for ex in examples:
        ex_id = ex.get("example_id", "?")
        kid = ex.get("kernel") or ex.get("kernel_id")
        cid = ex.get("combinator_id")
        got_pairs.add((kid, cid))
        b = binding_idx.get(ex.get("binding", ""))
        if b is None:
            errs.append(f"{ex_id}: dangling binding {ex.get('binding')!r}")
            continue
        ts = next((t for t in b["task_shapes"] if t["id"] == ex.get("task_shape_id")), None)
        if ts is None or ts["combinator_id"] != cid:
            errs.append(f"{ex_id}: binding {ex.get('binding')} has no matching task_shape for {cid!r}")
            continue
        if ex.get("role_map") != ts.get("role_map"):
            errs.append(f"{ex_id}: role_map drift from real task_shape")
    missing = sorted(needed_pairs - got_pairs)
    if missing:
        errs.append(f"Missing worked examples for {len(missing)} (kernel, combinator_id) pair(s): {missing[:5]}")
    return errs


def check_10_stale_approval_ledger_integrity(ctx: dict[str, Any]) -> list[str]:
    plan = ctx["plan"]
    ledger = ctx["ledger"]
    errs: list[str] = []
    if ledger.get("schema_version") != "review_ledger_v2":
        errs.append(f"Expected review_ledger_v2, got {ledger.get('schema_version')!r}")
    kernel_ids = {k["kernel_id"] for k in plan.get("math_kernels", [])}
    stage_a = ledger.get("stage_a", {})
    missing = sorted(kernel_ids - set(stage_a.keys()))
    extra = sorted(set(stage_a.keys()) - kernel_ids)
    if missing:
        errs.append(f"review_ledger.json missing {len(missing)} kernel_ids: {missing[:5]}")
    if extra:
        errs.append(f"review_ledger.json has unknown kernel_ids: {extra[:5]}")
    for kid, entry in stage_a.items():
        if entry.get("status") not in ("PENDING", "APPROVED"):
            errs.append(f"review_ledger.json[{kid}]: invalid status {entry.get('status')!r}")
        if kid in kernel_ids:
            # Non-blocking: APPROVED with mismatched digest yields MODIFIED_SINCE_APPROVAL, never a verify_plan failure
            st = compute_kernel_approval_state(plan, ledger, kid)
            if st["state"] not in ("PENDING", "APPROVED", "MODIFIED_SINCE_APPROVAL"):
                errs.append(f"review_ledger.json[{kid}]: invalid computed badge state {st['state']!r}")
    return errs


ALL_CHECKS = [
    ("check_1_frozen_source_integrity", check_1_frozen_source_integrity),
    ("check_2_schema_and_shared_registries", check_2_schema_and_shared_registries),
    ("check_3_kernels_modes_and_sympy_forms", check_3_kernels_modes_and_sympy_forms),
    ("check_4_combinators_branch_free", check_4_combinators_branch_free),
    ("check_5_complete_1893_lc_coverage", check_5_complete_1893_lc_coverage),
    ("check_6_task_shapes_role_maps_and_form_ids", check_6_task_shapes_role_maps_and_form_ids),
    ("check_7_typed_dd_bounds_slices_and_witnesses", check_7_typed_dd_bounds_slices_and_witnesses),
    ("check_8_enum_and_domain_hygiene", check_8_enum_and_domain_hygiene),
    ("check_9_cv_examples_sympy_verified", check_9_cv_examples_sympy_verified),
    ("check_10_stale_approval_ledger_integrity", check_10_stale_approval_ledger_integrity),
]


def run_all_checks(ctx: dict[str, Any]) -> dict[str, list[str]]:
    return {name: fn(ctx) for name, fn in ALL_CHECKS}


def run_self_test(ctx: dict[str, Any]) -> int:
    def _clone() -> dict[str, Any]:
        return copy.deepcopy(ctx)

    plants: list[tuple[str, str, Any]] = []

    def p1(c):
        c["sha_lines"][0] = "0" * 64 + "  " + c["sha_lines"][0].split()[-1]
    plants.append(("corrupted_source_sha256", "check_1_frozen_source_integrity", p1))

    def p2(c):
        c["plan"]["roots"] = []
    plants.append(("legacy_roots_reintroduced", "check_2_schema_and_shared_registries", p2))

    def p3(c):
        c["plan"]["math_kernels"][0]["modes"][0]["symbols"]["free_params"][0]["math_type"] = "float"
    plants.append(("float_symbol_type", "check_3_kernels_modes_and_sympy_forms", p3))

    def p4(c):
        c["plan"]["math_kernels"][0]["modes"][0]["forms"][0]["expr"] = "Eq(a + , c)"
        c["plan"]["math_kernels"][0]["modes"][0]["forms"][0]["form_kind"] = "sympy_expr"
    plants.append(("unparseable_sympy_form", "check_3_kernels_modes_and_sympy_forms", p4))

    def p5(c):
        c["plan"]["cv_combinators"][0]["learning_and_testability_rationale"] += " whole_add_sub"
    plants.append(("kernel_branch_in_combinator", "check_4_combinators_branch_free", p5))

    def p6(c):
        c["plan"]["cv_combinators"].append({"combinator_id": "stage_b.render_widget", "sample_prompt_shape": "x"})
    plants.append(("stage_b_combinator_leak", "check_4_combinators_branch_free", p6))

    def p7(c):
        c["plan"]["lc_bindings"].pop(0)
    plants.append(("missing_lc_binding", "check_5_complete_1893_lc_coverage", p7))

    def p8(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.NBT.B.7::486045b7-a4dd-591f-a78e-3669cc0a8352":
                b["task_shapes"][0]["form_id"] = "dec_add_sub"
                return
    plants.append(("decimal_mul_bound_to_add_sub_form", "check_6_task_shapes_role_maps_and_form_ids", p8))

    def p9(c):
        for b in c["plan"]["lc_bindings"]:
            if b["grade"] == "K":
                b["k_stem_max_words"] = 25
                return
    plants.append(("k_stem_word_limit_violated", "check_6_task_shapes_role_maps_and_form_ids", p9))

    def p10(c):
        for b in c["plan"]["lc_bindings"]:
            for ts in b["task_shapes"]:
                for mk, cell in ts["mode_dd_specs"].items():
                    if "a + b == 10" in cell["domain_constraints"]:
                        cell["feasibility_witness"]["dd_min"]["a"] = 2
                        cell["feasibility_witness"]["dd_min"]["b"] = 2
                        return
    plants.append(("witness_violates_domain_constraint", "check_7_typed_dd_bounds_slices_and_witnesses", p10))

    def p11(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "1.NBT.C.5::a58c4ac4-d0be-5352-9454-9604b4adbf82":
                cell = next(iter(b["task_shapes"][0]["mode_dd_specs"].values()))
                cell["feasibility_witness"]["dd_min"] = {"a": 10, "b": 0, "operation": "add"}
                return
    plants.append(("witness_outside_all_dd_slices", "check_7_typed_dd_bounds_slices_and_witnesses", p11))

    def p12(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "K.OA.A.3::5d4318eb-784b-59ac-b857-2056aab9fd3c":
                cell = next(iter(b["task_shapes"][0]["mode_dd_specs"].values()))
                cell["domain_constraints"] = ["a + b <= 10", "a + b >= 10"]
                return
    plants.append(("paired_le_ge_not_canonicalized_to_eq", "check_8_enum_and_domain_hygiene", p12))

    def p13(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "1.NBT.C.4::cf6b4ff1-6825-5c79-9026-97bee6bc25ce":
                cell = next(iter(b["task_shapes"][0]["mode_dd_specs"].values()))
                cell["dd_bounds"]["strategy_property"]["values"] = ["associative_make_ten", "place_value_decompose"]
                return
    plants.append(("invalid_strategy_property_in_pv_combine", "check_8_enum_and_domain_hygiene", p13))

    def p14(c):
        c["plan"]["cv_examples"].pop(0)
    plants.append(("missing_cv_example_pair", "check_9_cv_examples_sympy_verified", p14))

    def p15(c):
        c["ledger"]["stage_a"].pop("whole_add_sub")
    plants.append(("ledger_missing_kernel", "check_10_stale_approval_ledger_integrity", p15))

    def p16(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.OA.B.5::a285646c-5412-5c47-b1d8-6aebbb276f5f":
                b["task_shapes"][0]["form_id"] = "dist_partial"
                return
    plants.append(("mult_property_form_mismatch", "check_8_enum_and_domain_hygiene", p16))

    def p17(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.NBT.B.6::05283aa2-d294-5f59-93ee-ac361e3a10f7":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("combinator_id") != "sympy.equiv_model"]
                return
    plants.append(("mult_div_relationship_missing_equiv_model", "check_6_task_shapes_role_maps_and_form_ids", p17))

    def p18(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.NBT.B.5::17023c31-620e-5c4c-829c-8433e33f79b0":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") == "dist_partial"][:1]
                return
    plants.append(("mult_place_value_or_props_missing_shapes", "check_6_task_shapes_role_maps_and_form_ids", p18))

    def p19(c):
        for b in c["plan"]["lc_bindings"]:
            for ts in b["task_shapes"]:
                if len(ts["kernel_refs"]) == 1 and ts.get("form_id") == "dec_sub":
                    ts["role_map"]["expr"] = "decimal_and_signed_rational_ops.decimal_four_ops.forms.dec_add_sub"
                    return
    plants.append(("form_id_role_map_mismatch", "check_6_task_shapes_role_maps_and_form_ids", p19))

    def p20(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "K.CC.B.5::d8004194-a0e8-5a32-b36b-6173fc61194a":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.order_or_generate_sequence"
                ts["role_map"] = {"sequence_target": "counting_cardinality.object_set_cardinality.symbols.derived_symbols.numeral"}
                ts["answer_contract"] = "ordered_sequence"
                return
    plants.append(("ordered_sequence_scalar_target_mismatch", "check_6_task_shapes_role_maps_and_form_ids", p20))

    def p21(c):
        for b in c["plan"]["lc_bindings"]:
            for ts in b["task_shapes"]:
                cell = ts.get("mode_dd_specs", {}).get("counting_cardinality.object_set_cardinality")
                if cell and "arrangement" in cell["dd_bounds"]:
                    cell["dd_bounds"]["arrangement"]["values"] = ["rectangular_array"]
                    return
    plants.append(("unapproved_str_enum_outside_domain_values", "check_8_enum_and_domain_hygiene", p21))

    def p22(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.NBT.B.7::425dce77-599d-5912-9e92-0802ec13cb68":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("combinator_id") != "sympy.equiv_model"]
                return
    plants.append(("decimal_add_sub_relationship_missing_equiv_model", "check_6_task_shapes_role_maps_and_form_ids", p22))

    def p23(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.NF.A.2::1f6b0f81-22fb-5021-975c-b3a00269a1e9":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "frac_add_sub"
                ts["role_map"] = {
                    "expr": "fraction_arithmetic.fraction_decompose_add_sub.forms.frac_add_sub",
                    "target": ["fraction_arithmetic.fraction_decompose_add_sub.symbols.derived_symbols.result"],
                }
                ts["answer_contract"] = "fraction_or_mixed"
                ts["required_answer_form"] = "exact_numeric"
                return
    plants.append(("fraction_benchmark_lc_reverts_from_compare_relation", "check_6_task_shapes_role_maps_and_form_ids", p23))

    def p24(c):
        c["plan"]["cv_combinators"].append({"combinator_id": "custom.resample_or_estimate", "sample_prompt_shape": "x"})
    plants.append(("retired_resample_or_estimate_reintroduced", "check_4_combinators_branch_free", p24))

    def p25(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.NF.B.3d::123700d1-59f1-5e78-84fc-e9988a590cfb":
                cell = b["task_shapes"][0]["mode_dd_specs"]["fraction_arithmetic.fraction_decompose_add_sub"]
                cell["feasibility_witness"]["dd_min"]["f1"] = "1/7"
                cell["feasibility_witness"]["dd_min"]["f2"] = "1/7"
                return
    plants.append(("rational_witness_violates_denominators", "check_7_typed_dd_bounds_slices_and_witnesses", p25))

    def p26(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.NF.B.3d::123700d1-59f1-5e78-84fc-e9988a590cfb":
                cell = b["task_shapes"][0]["mode_dd_specs"]["fraction_arithmetic.fraction_decompose_add_sub"]
                cell["dd_bounds"]["f2"]["denominators"] = [2, 3, 4, 5, 6, 8, 10, 12]
                return
    plants.append(("lc_denominator_constraint_violated_in_dd_bounds", "check_7_typed_dd_bounds_slices_and_witnesses", p26))

    def p27(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.NF.B.3::28d45152-c961-5c22-ac93-78a39ed1aa1a":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("combinator_id") != "sympy.equiv_model"]
                return
    plants.append(("unit_fraction_sum_lc_missing_unit_sum_eq_equiv_model", "check_6_task_shapes_role_maps_and_form_ids", p27))

    def p28(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.NF.C.5::91c2912b-10ea-5d55-9cdd-f34ad00536d0":
                cell = b["task_shapes"][0]["mode_dd_specs"]["fraction_arithmetic.fraction_decompose_add_sub"]
                cell["domain_constraints"] = []
                return
    plants.append(("respective_10_100_missing_domain_constraints", "check_7_typed_dd_bounds_slices_and_witnesses", p28))

    def p29(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.G.B.4::72357b7d-e910-5df1-9bfe-2d391ade12d8":
                cell = b["task_shapes"][0]["mode_dd_specs"]["shapes_attributes_classification_symmetry.primitives_attributes_and_hierarchy"]
                cell["dd_bounds"]["shape_spec"]["fields"]["shape_pool"]["values"] = ["square < rectangle/rhombus < parallelogram < quadrilateral"]
                return
    plants.append(("shapes_prose_hierarchy_in_shape_pool", "check_8_enum_and_domain_hygiene", p29))

    def p30(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "K.G.A.3::9eae2bea-292b-57dc-a83b-4f1ca93fdcc8":
                cell = b["task_shapes"][0]["mode_dd_specs"]["shapes_attributes_classification_symmetry.primitives_attributes_and_hierarchy"]
                cell["dd_bounds"]["shape_spec"]["fields"]["shape_pool"]["values"] = ["triangle", "square"]
                return
    plants.append(("shapes_3d_lc_missing_3d_solids", "check_8_enum_and_domain_hygiene", p30))

    def p31(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-IF.A.2::5e8521af-1033-53f2-992a-9e08287bbc9b":
                b["task_shapes"][0]["role_map"]["target"] = [
                    "relations_and_function_concepts.function_definition_notation_eval.symbols.derived_symbols.practical_domain"
                ]
                return
    plants.append(("f_if_a2_evaluate_targets_practical_domain", "check_6_task_shapes_role_maps_and_form_ids", p31))

    def p32(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.F.A.1::f50b9fed-bce3-5365-a39c-188686c9b2c1":
                cell = b["task_shapes"][0]["mode_dd_specs"]["relations_and_function_concepts.function_definition_notation_eval"]
                cell["dd_bounds"]["relation_spec"]["fields"].pop("poly_degree", None)
                return
    plants.append(("relations_polynomial_missing_poly_degree", "check_8_enum_and_domain_hygiene", p32))

    def p33(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-IF.A.2::5e8521af-1033-53f2-992a-9e08287bbc9b":
                cell = b["task_shapes"][0]["mode_dd_specs"]["relations_and_function_concepts.function_definition_notation_eval"]
                cell["dd_bounds"]["relation_spec"]["fields"].pop("num_pieces", None)
                return
    plants.append(("relations_piecewise_missing_num_pieces", "check_8_enum_and_domain_hygiene", p33))

    def p34(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-IF.A.1::bed24950-5df8-548b-b329-4c013205ed14":
                cell = b["task_shapes"][0]["mode_dd_specs"]["relations_and_function_concepts.function_definition_notation_eval"]
                cell["dd_bounds"]["relation_spec"]["fields"]["poly_degree"]["max"] = 2
                return
    plants.append(("relations_explicit_linear_degree_not_bound_to_1", "check_8_enum_and_domain_hygiene", p34))

    def p35(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.F.A.2::74b65cd2-9ddc-5362-a276-2d6dfa20b0bd":
                cell = b["task_shapes"][0]["mode_dd_specs"]["relations_and_function_concepts.two_function_feature_comparison"]
                cell["dd_bounds"]["feat_f"]["fields"]["family"]["values"] = ["linear"]
                return
    plants.append(("relations_mode3_legacy_linear_family_not_hybrid", "check_8_enum_and_domain_hygiene", p35))

    def p36(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-BF.A.1a::219b4039-114b-5d57-a041-2df24a1b0707":
                b["task_shapes"][0]["form_id"] = "seq_arith_rec"
                b["task_shapes"][0]["role_map"]["model_form"] = (
                    "sequences_and_series.arithmetic_geometric_recursive_explicit.forms.seq_arith_rec"
                )
                return
    plants.append(("f_bf_a1a_quadratic_recursive_missing_seq_quad_rec", "check_6_task_shapes_role_maps_and_form_ids", p36))

    def p37(c):
        for b in c["plan"]["lc_bindings"]:
            if b["standard"] == "F-BF.B.3" and "even and odd" in b["lc_description"].lower():
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "func_parity_odd"]
                return
    plants.append(("f_bf_b3_parity_lc_missing_func_parity_odd", "check_6_task_shapes_role_maps_and_form_ids", p37))

    def p38(c):
        for b in c["plan"]["lc_bindings"]:
            if b["standard"] == "F-BF.B.3" and "determine the value of (k)" in b["lc_description"].lower():
                b["task_shapes"][0]["role_map"]["target"] = [
                    "function_building_transformations_inverses.function_transformations_and_parity.symbols.derived_symbols.transformed_f"
                ]
                return
    plants.append(("f_bf_b3_find_k_lc_targets_transformed_f", "check_6_task_shapes_role_maps_and_form_ids", p38))

    def p39(c):
        for b in c["plan"]["lc_bindings"]:
            if b["standard"] == "F-BF.B.3" and "exponential function" in b["lc_description"].lower():
                cell = b["task_shapes"][0]["mode_dd_specs"][
                    "function_building_transformations_inverses.function_transformations_and_parity"
                ]
                cell["dd_bounds"]["base_f"]["fields"]["func_family"]["values"] = ["polynomial"]
                return
    plants.append(("f_bf_b3_exponential_lc_uses_polynomial_base_f", "check_8_enum_and_domain_hygiene", p39))

    def p40(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-GMD.A.1::e19d5ffa-5eb9-5a2b-bd02-313130cf64f5":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "volume_surface_area_cross_sections_3d.cylinders_cones_pyramids_spheres_and_design.step_trace.cavalieri_proof",
                    "dag_target": "volume_surface_area_cross_sections_3d.cylinders_cones_pyramids_spheres_and_design.forms.cyl_vol",
                }
                return
    plants.append(("g_gmd_3d_uses_proof_dag_combinator", "check_6_task_shapes_role_maps_and_form_ids", p40))

    def p41(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "6.G.A.4::ff4ee7ca-c71f-53c1-b629-74b9a0d961ce":
                ts = b["task_shapes"][0]
                ts["form_id"] = "prism_sa"
                ts["role_map"]["expr"] = (
                    "volume_surface_area_cross_sections_3d.prism_packing_volume_and_nets_sa.forms.prism_sa"
                )
                return
    plants.append(("g6_net_lc_uses_prism_sa_instead_of_net_sa_sum", "check_6_task_shapes_role_maps_and_form_ids", p41))

    def p42(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.MD.C.5::96b4f4dc-dcd9-5aba-9cb0-97c1d5b77cab":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "prism_vol_composed"]
                return
    plants.append(("g5_additive_vol_lc_missing_prism_vol_composed", "check_6_task_shapes_role_maps_and_form_ids", p42))

    def p43(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "6.G.A.2::f3bed57a-ac3f-5e4a-b50f-8395a58ba3b4":
                cell = b["task_shapes"][0]["mode_dd_specs"][
                    "volume_surface_area_cross_sections_3d.prism_packing_volume_and_nets_sa"
                ]
                cell["domain_constraints"] = []
                return
    plants.append(("g6_fractional_prism_lc_missing_denom_guard", "check_6_task_shapes_role_maps_and_form_ids", p43))

    def p44(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.MD.C.5b::81d8e832-081f-5083-8a12-c7e33e68f46b":
                cell = b["task_shapes"][0]["mode_dd_specs"][
                    "volume_surface_area_cross_sections_3d.prism_packing_volume_and_nets_sa"
                ]
                cell["dd_bounds"]["dims"]["fields"]["value_range"]["max_den"] = 4
                return
    plants.append(("g5_volume_lc_allows_fractional_max_den", "check_6_task_shapes_role_maps_and_form_ids", p44))

    def p45(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.A.1::de269aab-89f6-5481-8797-95ddf47b9207":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "linear_equations_inequalities_1d.multistep_and_abs_linear_1d.step_trace.transform_equiv",
                    "dag_target": "linear_equations_inequalities_1d.multistep_and_abs_linear_1d.forms.lin_1d_multi",
                }
                return
    plants.append(("a_rei_a1_uses_proof_dag_combinator", "check_6_task_shapes_role_maps_and_form_ids", p45))

    def p46(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-SRT.B.4::d01f5435-9374-5fc1-bdb2-daecf33aa4d5":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("dag_mode") != "order_steps"]
                return
    plants.append(("us_od_06_proof_lc_missing_dag_mode", "check_6_task_shapes_role_maps_and_form_ids", p46))

    def p47(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.A.1::de269aab-89f6-5481-8797-95ddf47b9207":
                cell = b["task_shapes"][0]["mode_dd_specs"]["linear_equations_inequalities_1d.multistep_and_abs_linear_1d"]
                cell["dd_bounds"]["lhs"]["fields"]["max_degree"]["max"] = 3
                return
    plants.append(("linear_1d_cell_allows_degree_gt_1", "check_8_enum_and_domain_hygiene", p47))

    def p48(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.A.1::de269aab-89f6-5481-8797-95ddf47b9207":
                ts = b["task_shapes"][0]
                ts["role_map"]["constraint_property"] = (
                    "linear_equations_inequalities_1d.multistep_and_abs_linear_1d.properties.has_abs_value"
                )
                return
    plants.append(("a_rei_a1_linear_binds_abs_prop", "check_6_task_shapes_role_maps_and_form_ids", p48))

    def p49(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "6.EE.B.5::8fec2d18-79bd-53a4-8ef9-c4b7ee7a15d5":
                mk = "linear_equations_inequalities_1d.one_and_two_step_linear_eq_ineq"
                b["task_shapes"][0]["mode_dd_specs"][mk]["dd_bounds"]["rel"]["values"].append("=")
                return
    plants.append(("g6_6eeb5_ineq_includes_eq", "check_6_task_shapes_role_maps_and_form_ids", p49))

    def p50(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.EE.B.4a::8077db75-c753-5756-9692-d80f67ed63d7":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts["combinator_id"] != "custom.order_or_generate_sequence"]
                return
    plants.append(("g7_7eeb4a_op_seq_missing_order_sequence", "check_6_task_shapes_role_maps_and_form_ids", p50))

    def p51(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "6.EE.A.4::67cfaafc-d884-51af-b809-d3beb5308379":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["answer_contract"] = "symbolic_expr"
                ts["role_map"] = {
                    "expr": "algebraic_expressions_linear.linear_equivalence_expand_factor.forms.lin_equiv",
                    "target": ["algebraic_expressions_linear.linear_equivalence_expand_factor.symbols.derived_symbols.canonical_out"],
                }
                return
    plants.append(("g6_6eea4_subs_reverts_to_solve_for", "check_6_task_shapes_role_maps_and_form_ids", p51))

    def p52(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.B.4b::ce439b19-3dfa-5900-8524-0d33021bd40a":
                ts = b["task_shapes"][0]
                ts["form_id"] = "quad_solve"
                ts["role_map"]["relation"] = (
                    "quadratic_equations_functions.quadratic_equations_inequalities_roots.forms.quad_solve"
                )
                return
    plants.append(("quadratic_formula_lc_binds_quad_solve", "check_6_task_shapes_role_maps_and_form_ids", p52))

    def p53(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.B.4b::b02f70c9-aede-5830-8b6a-dd773855a654":
                ts = b["task_shapes"][0]
                ts["answer_contract"] = "symbolic_expr"
                ts["role_map"]["target"] = [
                    "quadratic_equations_functions.quadratic_equations_inequalities_roots.symbols.derived_symbols.discriminant"
                ]
                return
    plants.append(("nonreal_quad_lc_reverts_to_discriminant", "check_6_task_shapes_role_maps_and_form_ids", p53))

    def p54(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "N-CN.C.9::b27ddfeb-10f2-55a0-b836-be1a23a07659":
                ts = b["task_shapes"][0]
                ts["form_id"] = "quad_solve"
                ts["role_map"]["expr"] = (
                    "quadratic_equations_functions.quadratic_equations_inequalities_roots.forms.quad_solve"
                )
                return
    plants.append(("fta_quad_lc_drops_quad_fta_factor", "check_6_task_shapes_role_maps_and_form_ids", p54))

    def p55(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.B.4a::ab37d378-5ce6-5257-87e0-0c433a48c1be":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["answer_contract"] = "categorical"
                ts["required_answer_form"] = "canonical_structural"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["role_map"] = {
                    "step_trace": "quadratic_equations_functions.quadratic_equations_inequalities_roots.step_trace.quad_formula_derivation",
                    "dag_target": "quadratic_equations_functions.quadratic_equations_inequalities_roots.forms.quad_formula",
                }
                return
    plants.append(("quad_formula_derivation_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p55))

    def p55(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-APR.D.7::6b7a6d90-d7af-53be-880d-001748a32a50":
                ts = b["task_shapes"][0]
                ts["form_id"] = "rat_form"
                ts["role_map"]["expr"] = (
                    "rational_and_radical_equations_functions.rational_expr_ops_and_asymptote_graphs.forms.rat_form"
                )
                return
    plants.append(("rat_add_lc_binds_single_rat_form", "check_6_task_shapes_role_maps_and_form_ids", p55))

    def p56(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-APR.D.7::72396681-c850-582f-8275-de4b62b9df92":
                cell = b["task_shapes"][0]["mode_dd_specs"][
                    "rational_and_radical_equations_functions.rational_expr_ops_and_asymptote_graphs"
                ]
                cell["dd_bounds"]["r1"]["fields"]["max_degree"]["max"] = 3
                return
    plants.append(("rat_deg2_lc_exceeds_degree_two", "check_7_typed_dd_bounds_slices_and_witnesses", p56))

    def p57(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-IF.C.7b::4ecd0ffc-4c37-5cf9-a84f-0b724dc11b59":
                cell = b["task_shapes"][0]["mode_dd_specs"][
                    "rational_and_radical_equations_functions.rational_and_radical_eq_ineq_graphs"
                ]
                cell["dd_bounds"]["root_index"]["values"] = [2, 3]
                return
    plants.append(("cube_root_graph_lc_allows_square_root_index", "check_7_typed_dd_bounds_slices_and_witnesses", p57))

    def p58(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-IF.C.7d::4f9cf03e-5458-55bc-95ba-c858a8ef1d8b":
                ts = b["task_shapes"][0]
                ts["form_id"] = "rat_form"
                ts["role_map"]["expr"] = (
                    "rational_and_radical_equations_functions.rational_expr_ops_and_asymptote_graphs.forms.rat_form"
                )
                return
    plants.append(("inv_var_graph_lc_reverts_to_rat_form", "check_6_task_shapes_role_maps_and_form_ids", p58))

    def p59(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.A.2::50e80b33-1c0f-5235-a050-ad43976cf7bf":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "rad_eq"]
                return
    plants.append(("extraneous_lc_drops_rad_eq_shape", "check_6_task_shapes_role_maps_and_form_ids", p59))

    def p60(c):
        for k in c["plan"]["math_kernels"]:
            if k["kernel_id"] == "decimal_and_signed_rational_ops":
                for m in k["modes"]:
                    if m["mode_id"] == "decimal_four_ops":
                        for fm in m["forms"]:
                            if fm["form_id"] == "dec_dist":
                                fm["expr"] = "Eq(a * (b_1 + b_2), a*b_1 + a*b_2)"
                                return
    plants.append(("tautology_form_bound_to_solve_for", "check_6_task_shapes_role_maps_and_form_ids", p60))

    def p61(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "N-RN.A.2::3a9714ff-2444-5e8a-8eef-21d87a18dc7c":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["answer_contract"] = "categorical"
                ts["required_answer_form"] = "canonical_structural"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["role_map"] = {
                    "step_trace": "exponents_radicals_scientific_irrationals.integer_and_rational_exponent_laws.step_trace.quotient_rule_derivation",
                    "dag_target": "exponents_radicals_scientific_irrationals.integer_and_rational_exponent_laws.forms.exp_law",
                }
                return
    plants.append(("nrn_quotient_rule_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p61))

    def p62(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.NS.A.1::7608d2f3-4578-504c-921c-93bb703fc9a1":
                ts = b["task_shapes"][0]
                ts["form_id"] = "root_irrational"
                ts["role_map"]["expr"] = "exponents_radicals_scientific_irrationals.roots_and_real_number_classification.forms.root_irrational"
                return
    plants.append(("ns8_repeating_decimal_reverts_to_root_irrational", "check_6_task_shapes_role_maps_and_form_ids", p62))

    def p63(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.EE.A.4::2687e8fb-2c68-509e-8ca5-56ca08ba3999":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "sci_div"]
                return
    plants.append(("ee8_sci_four_ops_drops_sci_div", "check_6_task_shapes_role_maps_and_form_ids", p63))

    def p64(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "N-RN.B.3::abd58ddd-8456-51c4-ad20-f0f7b2e2046b":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "closure_rat_rat_mul"]
                return
    plants.append(("nrn_b3_closure_drops_multiplication", "check_6_task_shapes_role_maps_and_form_ids", p64))

    def p65(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.EE.A.1::95a6521a-e945-576b-9934-ce4039978c77":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "exp_product_of_powers"]
                return
    plants.append(("ee8_exponent_props_drops_product_of_powers", "check_6_task_shapes_role_maps_and_form_ids", p65))

    def p66(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.EE.A.3::97d917b6-9905-55d0-982c-0be3b3ed40d5":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("combinator_id") != "sympy.compare_relation"]
                return
    plants.append(("ee8_sci_compare_drops_compare_relation", "check_6_task_shapes_role_maps_and_form_ids", p66))

    def p67(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.NS.A.1::a622aa0e-33a5-58ab-bb11-cf04a00dce0c":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "pi_multiple_classify"]
                return
    plants.append(("ns8_classify_irrational_drops_pi_form", "check_6_task_shapes_role_maps_and_form_ids", p67))

    def p67(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-GPE.B.5::e5472637-6bec-5ecf-8c4a-93e93076b13b":
                b["task_shapes"][0]["form_id"] = "par_slope"
                b["task_shapes"][0]["role_map"]["model_form"] = "linear_functions_and_lines_2d.parallel_perpendicular_line_equations.forms.par_slope"
                return
    plants.append(("ggpe_b5_line_eq_reverts_to_slope_only", "check_6_task_shapes_role_maps_and_form_ids", p67))

    def p68(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.EE.B.6::650c0c11-6bac-5dfd-b42b-93aef8079aef":
                ts = b["task_shapes"][0]
                ts["composition"] = "single"
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "line_2d"
                ts["kernel_refs"] = [{"kernel": "linear_functions_and_lines_2d", "mode": "slope_intercept_and_linear_modeling"}]
                ts["role_map"] = {
                    "expr": "linear_functions_and_lines_2d.slope_intercept_and_linear_modeling.forms.line_2d",
                    "target": ["linear_functions_and_lines_2d.slope_intercept_and_linear_modeling.symbols.free_params.m"],
                }
                return
    plants.append(("ee8_b6_similar_tri_drops_triangle_kernel", "check_6_task_shapes_role_maps_and_form_ids", p68))

    def p69(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-GPE.B.5::6e0022cf-5bb7-5e45-82a3-16393b654a9a":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "linear_functions_and_lines_2d.parallel_perpendicular_line_equations.step_trace.rotation_slope_proof",
                    "dag_target": "linear_functions_and_lines_2d.parallel_perpendicular_line_equations.forms.par_slope",
                }
                return
    plants.append(("ggpe_b5_proof_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p69))

    def p70(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-BF.A.1a::7791ef37-26f9-5ee3-849a-c88dac98164b":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "quad_standard"]
                return
    plants.append(("fbf_a1a_drops_quad_canonical_form", "check_6_task_shapes_role_maps_and_form_ids", p70))

    def p71(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.NF.A.3::f577262f-e994-558d-9643-47ad8a8f80ca":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["answer_contract"] = "fraction_or_mixed"
                ts["required_answer_form"] = "exact_numeric"
                ts["role_map"] = {
                    "expr": "fraction_concepts_equivalence.fraction_equivalence.forms.equiv_frac",
                    "target": ["fraction_concepts_equivalence.fraction_equivalence.symbols.derived_symbols.scaled_num"],
                }
                return
    plants.append(("fraction_equiv_explain_reverts_to_solve_for", "check_6_task_shapes_role_maps_and_form_ids", p71))

    def p72(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.NF.A.3b::463e4334-f8c9-5996-961f-8e1fc3ffdf03":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["required_answer_form"] = "exact_numeric"
                ts["role_map"] = {
                    "expr": "fraction_concepts_equivalence.fraction_equivalence.forms.equiv_frac",
                    "target": ["fraction_concepts_equivalence.fraction_equivalence.symbols.derived_symbols.scaled_num"],
                }
                return
    plants.append(("fraction_equiv_generate_reverts_to_solve_for", "check_6_task_shapes_role_maps_and_form_ids", p72))

    def p73(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-APR.C.4::a7ca0993-af5e-5c4f-94d2-c1d931f6a547":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["required_answer_form"] = "canonical_structural"
                ts["role_map"] = {
                    "step_trace": "polynomial_algebra_and_functions.poly_operations_identities_binomial.step_trace.poly_identity_proof",
                    "dag_target": "polynomial_algebra_and_functions.poly_operations_identities_binomial.forms.poly_id",
                }
                return
    plants.append(("aapr_c4_proof_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p73))

    def p74(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-APR.A.1::c7ae6ee3-54e8-5174-9c45-7d9594eafb1c":
                b["task_shapes"][0]["mode_dd_specs"]["polynomial_algebra_and_functions.poly_operations_identities_binomial"]["dd_bounds"]["p_expr"]["fields"]["max_degree"]["max"] = 3
                return
    plants.append(("poly_degree_one_two_exceeds_deg_2", "check_6_task_shapes_role_maps_and_form_ids", p74))

    def p75(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "N-CN.C.8::53b50672-0805-53cf-9a3c-de578d4749e1":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "poly_id"
                return
    plants.append(("ncn_c8_reverts_from_complex_identity", "check_6_task_shapes_role_maps_and_form_ids", p75))

    def p76(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-APR.B.3::58f43fbb-40ce-5b02-b1d9-246a95c05eed":
                b["task_shapes"][0]["form_id"] = "poly_div"
                return
    plants.append(("poly_zeros_reverts_to_poly_div", "check_6_task_shapes_role_maps_and_form_ids", p76))

    def p77(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-CED.A.1::3abd1adb-d141-5fb7-a631-b846ae574ade":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "poly_div"
                ts["answer_contract"] = "symbolic_expr"
                return
    plants.append(("poly_ineq_reverts_to_solve_for_poly_div", "check_6_task_shapes_role_maps_and_form_ids", p77))

    def p78(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-CED.A.2::0c67925f-3f8b-562f-a99f-a30c97978443":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["answer_contract"] = "ordered_pair_or_set"
                ts["role_map"] = {
                    "expr": "polynomial_algebra_and_functions.poly_division_remainder_and_zeros.forms.poly_func_graph",
                    "target": ["polynomial_algebra_and_functions.poly_division_remainder_and_zeros.symbols.derived_symbols.zeros_list"],
                }
                return
    plants.append(("poly_2var_eq_reverts_to_solve_for_zeros", "check_6_task_shapes_role_maps_and_form_ids", p78))

    def p79(c):
        for k in c["plan"]["math_kernels"]:
            if k["kernel_id"] == "polynomial_algebra_and_functions":
                for m in k["modes"]:
                    if m["mode_id"] == "poly_division_remainder_and_zeros":
                        for fm in m["forms"]:
                            if fm["form_id"] == "poly_factored_zeros":
                                fm["expr"] = "Eq(dividend, a_lead * (x - r1) * (x - r2) * (x - r3))"
                                return
    plants.append(("poly_factored_zeros_hardcoded_cubic", "check_3_kernels_modes_and_sympy_forms", p79))

    def p80(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "1.NBT.B.3::b2b4888f-f150-584d-8717-31de7864989d":
                ts = b["task_shapes"][0]
                ts["kernel_refs"] = [{"kernel": "number_comparison_ordering", "mode": "compare_counts"}]
                ts["role_map"] = {
                    "relation_expr": "number_comparison_ordering.compare_counts.forms.order_cmp",
                    "relation_target": "number_comparison_ordering.compare_counts.symbols.derived_symbols.relation",
                }
                spec = ts["mode_dd_specs"].pop("place_value_numeration.compare_base10_quantities")
                ts["mode_dd_specs"]["number_comparison_ordering.compare_counts"] = spec
                return
    plants.append(("nbt_place_value_compare_leaves_pv_kernel", "check_6_task_shapes_role_maps_and_form_ids", p80))

    def p81(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "6.NS.C.6::54110dcc-df25-5da3-95e7-b95407c0aff3":
                ts = b["task_shapes"][0]
                ts["form_id"] = "signed_abs"
                ts["role_map"]["expr"] = "number_comparison_ordering.signed_rational_line_and_abs.forms.signed_abs"
                return
    plants.append(("signed_number_line_point_reverts_to_abs", "check_6_task_shapes_role_maps_and_form_ids", p81))

    def p82(c):
        for k in c["plan"]["math_kernels"]:
            if k["kernel_id"] == "place_value_numeration":
                for m in k["modes"]:
                    if m["mode_id"] == "compare_base10_quantities":
                        for fm in m["forms"]:
                            if fm["form_id"] == "order_cmp":
                                fm["expr"] = "Eq(signed_diff, lhs - rhs)"
                                return
    plants.append(("compare_base10_drops_pv_expansion", "check_3_kernels_modes_and_sympy_forms", p82))

    def p83(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.MD.B.4::701d2a97-144b-585f-9cdc-8f78d172d948":
                ts = b["task_shapes"][0]
                ts["role_map"]["target"] = [
                    "univariate_data_and_normal_distributions.line_dot_hist_box_and_summary_stats.symbols.derived_symbols.n_obs"
                ]
                ts["answer_contract"] = "fraction_or_mixed"
                return
    plants.append(("g4_line_plot_reverts_to_n_obs", "check_6_task_shapes_role_maps_and_form_ids", p83))

    def p84(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-ID.A.2::1782cf9a-359b-5120-aa10-06b5107ec8d0":
                ts = b["task_shapes"][0]
                ts["form_id"] = "mad_sep"
                ts["role_map"]["expr"] = "univariate_data_and_normal_distributions.comparative_distributions_and_normal_model.forms.mad_sep"
                ts["role_map"]["target"] = [
                    "univariate_data_and_normal_distributions.comparative_distributions_and_normal_model.symbols.derived_symbols.center_diff_mad_ratio"
                ]
                return
    plants.append(("sid_a2_outliers_reverts_to_mad_sep", "check_6_task_shapes_role_maps_and_form_ids", p84))

    def p85(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-GMD.A.1::87046098-2a74-5ba0-998c-6d34f6a54c4f":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "area_perimeter_2d.circle_circumference_and_area.step_trace.circle_dissection_proof",
                    "dag_target": "area_perimeter_2d.circle_circumference_and_area.forms.circle_area",
                }
                return
    plants.append(("g_gmd_circle_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p85))

    def p86(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.MD.D.8::1a101be5-1e3d-5e8f-bfdc-9c855ef02361":
                b["task_shapes"] = [b["task_shapes"][0]]
                return
    plants.append(("g3_same_area_diff_perim_drops_compare_relation", "check_6_task_shapes_role_maps_and_form_ids", p86))

    def p87(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.MD.C.7c::8525ce00-0930-5499-87fc-8256d9ea5550":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "area_rect"
                ts["role_map"] = {
                    "expr": "area_perimeter_2d.rect_and_polygon_area_perimeter.forms.area_rect",
                    "target": ["area_perimeter_2d.rect_and_polygon_area_perimeter.symbols.derived_symbols.area"],
                }
                return
    plants.append(("g3_distributive_area_reverts_to_area_rect", "check_6_task_shapes_role_maps_and_form_ids", p87))

    def p88(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.G.B.6::370f42c5-303d-5239-acb6-262fef986998":
                ts = b["task_shapes"][0]
                ts["form_id"] = "area_rect"
                ts["role_map"]["expr"] = "area_perimeter_2d.rect_and_polygon_area_perimeter.forms.area_rect"
                return
    plants.append(("g7_composite_2d_area_reverts_to_area_rect", "check_6_task_shapes_role_maps_and_form_ids", p88))

    def p89(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.MD.B.3::db9fc2c4-fbae-5ba0-8e50-5fb1716013a9":
                ts = b["task_shapes"][0]
                ts["composition"] = "compose"
                ts["combinator_id"] = "sympy.compose_eval"
                return
    plants.append(("g3_bar_graph_two_step_reverts_to_compose", "check_6_task_shapes_role_maps_and_form_ids", p89))

    def p90(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "3.MD.C.7d::29c42ed3-da20-5288-a4b1-c72989c97fe4":
                ts = b["task_shapes"][0]
                ts["form_id"] = "area_rect"
                ts["role_map"]["expr"] = "area_perimeter_2d.rect_and_polygon_area_perimeter.forms.area_rect"
                return
    plants.append(("g3_rectilinear_area_reverts_from_area_comp", "check_6_task_shapes_role_maps_and_form_ids", p90))

    def p91(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.OA.A.3::e1589f99-6dd3-56a0-b387-32ceadb75cc3":
                ts = b["task_shapes"][0]
                ts["form_id"] = "multistep_eq"
                ts["role_map"]["expr"] = "multistep_arithmetic_order_of_ops.two_or_more_step_word_ast.forms.multistep_eq"
                return
    plants.append(("g4_remainder_lc_reverts_from_multistep_remainder_eq", "check_6_task_shapes_role_maps_and_form_ids", p91))

    def p92(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "5.OA.A.2::fe00d7de-e6dc-58e5-b9ea-66e330a42eaa":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["answer_contract"] = "fraction_or_mixed"
                return
    plants.append(("g5_num_expr_interpret_reverts_to_solve_for", "check_6_task_shapes_role_maps_and_form_ids", p92))

    def p93(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.EE.B.3::35c2f57a-096a-5414-a8b4-809085eb822e":
                ts = b["task_shapes"][0]
                ts["mode_dd_specs"]["multistep_arithmetic_order_of_ops.two_or_more_step_word_ast"]["dd_bounds"]["expr_ast"]["fields"].pop("number_forms", None)
                return
    plants.append(("g7_ee_b3_drops_rational_number_forms", "check_6_task_shapes_role_maps_and_form_ids", p93))

    def p94(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "2.NBT.B.6::ff414985-eb52-5ea5-9f99-14b918e5d1de":
                b["task_shapes"] = [b["task_shapes"][0]]
                return
    plants.append(("g2_nbt_b6_drops_comm_assoc_form", "check_6_task_shapes_role_maps_and_form_ids", p94))

    def p95(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.EE.B.3::35c2f57a-096a-5414-a8b4-809085eb822e":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("combinator_id") != "sympy.equiv_model"]
                return
    plants.append(("g7_ee_b3_drops_equiv_model_shape", "check_6_task_shapes_role_maps_and_form_ids", p95))

    def p95(c):
        for k in c["plan"]["math_kernels"]:
            if k["kernel_id"] == "whole_add_sub":
                for m in k["modes"]:
                    if m["mode_id"] == "multi_addend_chain":
                        for fm in m["forms"]:
                            if fm["form_id"] == "as_chain":
                                fm["expr"] = "Eq(total, t_0 + s_1*t_1 + s_2*t_2 + s_3*t_3)"
                                return
    plants.append(("multi_addend_chain_reintroduces_sign_multiplication", "check_3_kernels_modes_and_sympy_forms", p95))

    def p96(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-CO.C.9::039c1af8-ca06-5489-b458-a82b62890e7c":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "angles_and_line_angle_theorems.transversal_and_line_angle_theorems.step_trace.line_angle_proof",
                    "dag_target": "angles_and_line_angle_theorems.transversal_and_line_angle_theorems.forms.transversal_cong",
                }
                return
    plants.append(("g_co_c9_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p96))

    def p97(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.MD.C.5a::a16906ce-281d-5fa6-8572-d81631ebe14e":
                ts = b["task_shapes"][0]
                ts["form_id"] = "angle_add"
                ts["role_map"] = {
                    "expr": "angles_and_line_angle_theorems.angle_measure_and_additive_equations.forms.angle_add",
                    "target": ["angles_and_line_angle_theorems.angle_measure_and_additive_equations.symbols.derived_symbols.whole_deg"],
                }
                return
    plants.append(("g4_circle_turn_reverts_to_angle_add", "check_6_task_shapes_role_maps_and_form_ids", p97))

    def p98(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.G.B.5::779be2f1-070a-5d68-9928-0025fa62985f":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "angle_add"
                ts["answer_contract"] = "fraction_or_mixed"
                ts["required_answer_form"] = "exact_numeric"
                ts["role_map"] = {
                    "expr": "angles_and_line_angle_theorems.angle_measure_and_additive_equations.forms.angle_add",
                    "target": ["angles_and_line_angle_theorems.angle_measure_and_additive_equations.symbols.derived_symbols.missing_deg"],
                }
                return
    plants.append(("g7_multistep_angle_reverts_to_solve_for", "check_6_task_shapes_role_maps_and_form_ids", p98))

    def p99(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.G.A.5::b9325562-e86e-53f0-beb1-4505a42683e4":
                b["task_shapes"] = [b["task_shapes"][0]]
                return
    plants.append(("g8_tri_angle_sum_drops_ext_angle_form", "check_6_task_shapes_role_maps_and_form_ids", p99))

    def p100(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "4.MD.C.5::398840e5-3a2d-5e01-b9e7-d07a2d8041c3":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.solve_for"
                ts["form_id"] = "angle_add"
                ts["answer_contract"] = "integer"
                ts["required_answer_form"] = "exact_numeric"
                ts["role_map"] = {
                    "expr": "angles_and_line_angle_theorems.angle_measure_and_additive_equations.forms.angle_add",
                    "target": ["angles_and_line_angle_theorems.angle_measure_and_additive_equations.symbols.derived_symbols.whole_deg"],
                }
                return
    plants.append(("g4_two_rays_reverts_to_angle_add", "check_6_task_shapes_role_maps_and_form_ids", p100))

    def p101(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.G.B.5::ee27fa56-5acd-5985-b947-2d5d3d678859":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "angle_vert"]
                return
    plants.append(("g7_combo_angles_drops_angle_vert", "check_6_task_shapes_role_maps_and_form_ids", p101))

    def p102(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.G.A.5::2b003d7c-2e77-5d81-b2f4-bd618c0c54be":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "transversal_interior_360"]
                return
    plants.append(("g8_transversal_drops_interior_360_form", "check_6_task_shapes_role_maps_and_form_ids", p102))

    def p103(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "6.G.A.3::fcb8e3dc-5656-5f3d-ab79-32a8a67c913f":
                mk_d = "coordinate_geometry_and_conics.distance_partition_area_and_coord_proofs"
                b["task_shapes"][0]["mode_dd_specs"][mk_d]["domain_constraints"] = []
                return
    plants.append(("g6_axis_dist_drops_same_coord_constraint", "check_6_task_shapes_role_maps_and_form_ids", p103))

    def p104(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-GPE.B.4::dcfc16b6-8c7e-554a-a2a6-6cd6f685f090":
                b["task_shapes"][0]["combinator_id"] = "sympy.solve_for"
                return
    plants.append(("g_gpe_b4_reverts_from_compare_relation", "check_6_task_shapes_role_maps_and_form_ids", p104))

    def p105(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-GPE.B.7::d216f096-5667-5021-aa76-67ba7f7a54a9":
                b["task_shapes"][0]["combinator_id"] = "sympy.solve_for"
                b["task_shapes"][0]["composition"] = "single"
                return
    plants.append(("g_gpe_b7_reverts_from_compose_eval", "check_6_task_shapes_role_maps_and_form_ids", p105))

    def p106(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.EE.A.1::6b8e01c1-3828-5323-bb86-45a2477dee47":
                mk_a = "algebraic_expressions_linear.linear_equivalence_expand_factor"
                ts = b["task_shapes"][0]
                ts["form_id"] = "lin_equiv"
                ts["role_map"]["expr"] = f"{mk_a}.forms.lin_equiv"
                ts["mode_dd_specs"][mk_a]["dd_bounds"].pop("expr_2", None)
                return
    plants.append(("g7_ee_a1_add_reverts_to_single_expr", "check_6_task_shapes_role_maps_and_form_ids", p106))

    def p107(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "7.EE.A.1::c2fa886c-95f6-5cab-90a3-830f2717f585":
                mk_a = "algebraic_expressions_linear.linear_equivalence_expand_factor"
                ts = b["task_shapes"][0]
                ts["form_id"] = "lin_equiv"
                ts["role_map"]["expr"] = f"{mk_a}.forms.lin_equiv"
                ts["mode_dd_specs"][mk_a]["dd_bounds"].pop("expr_2", None)
                return
    plants.append(("g7_ee_a1_sub_reverts_to_single_expr", "check_6_task_shapes_role_maps_and_form_ids", p107))

    def p108(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.C.5::0c5dbe5b-eb42-5e3f-a345-2c1982961790":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "systems_of_equations_inequalities.linear_system_2d.step_trace.elim_equiv_proof",
                    "dag_target": "systems_of_equations_inequalities.linear_system_2d.forms.lin_sys",
                }
                ts["form_id"] = "lin_sys"
                break

    plants.append(("a_rei_c5_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p108))

    def p109(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.D.12::1c46a8a2-131c-5d15-96a4-6c65e6545627":
                ts = b["task_shapes"][0]
                ts["form_id"] = "lin_sys"
                ts["role_map"]["relation"] = "systems_of_equations_inequalities.linear_system_2d.forms.lin_sys"
                b["task_shapes"] = [ts]
                break

    plants.append(("a_rei_d12_sys_ineq_reverts_to_lin_sys", "check_6_task_shapes_role_maps_and_form_ids", p109))

    def p110(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.C.7::159c608f-11ad-5e9c-bfa2-9e22be34e775":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "lin_circle_sys"]
                break

    plants.append(("a_rei_c7_circle_parabola_drops_lin_circle_sys", "check_6_task_shapes_role_maps_and_form_ids", p110))

    def p111(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "2.MD.D.10::51ebaa2d-8bd9-5614-9ed2-2cef16cd341e":
                b["task_shapes"][0]["role_map"]["target"] = [
                    "categorical_and_two_way_data.categorical_counts_and_scaled_graphs.symbols.derived_symbols.category_diff"
                ]
                break

    plants.append(("2_md_d10_take_apart_reverts_to_category_diff", "check_6_task_shapes_role_maps_and_form_ids", p111))

    def p112(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-CP.A.4::42c82996-32ce-57e0-aae7-220894b64286":
                b["task_shapes"][0]["combinator_id"] = "sympy.solve_for"
                b["task_shapes"][0]["role_map"] = {
                    "expr": "categorical_and_two_way_data.two_way_frequency_tables.forms.two_way",
                    "target": [
                        "categorical_and_two_way_data.two_way_frequency_tables.symbols.derived_symbols.grand_total"
                    ],
                }
                b["task_shapes"][0]["answer_contract"] = "fraction_or_mixed"
                b["task_shapes"][0]["required_answer_form"] = "exact_numeric"
                break

    plants.append(("s_cp_a4_independence_reverts_to_grand_total", "check_6_task_shapes_role_maps_and_form_ids", p112))

    def p113(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-ID.B.5::2a082506-95a0-5dd2-af52-8933eb92479e":
                b["task_shapes"][0]["mode_dd_specs"]["categorical_and_two_way_data.two_way_frequency_tables"]["dd_bounds"]["freq_kind"]["values"] = [
                    "joint",
                    "conditional",
                ]
                break

    plants.append(("s_id_b5_joint_rel_freq_leaks_conditional", "check_6_task_shapes_role_maps_and_form_ids", p113))

    def p114(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.C.9::22840705-06a9-5eba-8e65-1634375f5c8f":
                b["task_shapes"][0]["role_map"]["secondary_expr"] = "systems_of_equations_inequalities.linear_system_2d.forms.lin_sys"
                b["task_shapes"][0]["role_map"]["target"] = "systems_of_equations_inequalities.linear_system_2d.symbols.derived_symbols.sol_point"
                break

    plants.append(("a_rei_c9_reverts_to_2d_lin_sys", "check_6_task_shapes_role_maps_and_form_ids", p114))

    def p115(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.EE.C.8c::d77eb62e-a5e9-560d-ae7b-69ca2f731bce":
                ts = b["task_shapes"][0]
                ts["form_id"] = "lin_sys"
                ts["role_map"]["expr"] = "systems_of_equations_inequalities.linear_system_2d.forms.lin_sys"
                break

    plants.append(("g8_ee_c8c_slope_intercept_reverts_to_lin_sys", "check_6_task_shapes_role_maps_and_form_ids", p115))

    def p116(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.EE.C.8b::9cdd3a07-87e5-5b0a-8aec-bb3ef30ed3f1":
                b["task_shapes"] = [b["task_shapes"][0]]
                break

    plants.append(("g8_ee_c8b_inspection_drops_sol_class", "check_6_task_shapes_role_maps_and_form_ids", p116))

    def p117(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-REI.D.11::def58a0b-7e17-57c5-b8d5-c6d25b35f7ae":
                b["task_shapes"][0]["role_map"]["solution_space"] = (
                    "systems_of_equations_inequalities.nonlinear_and_function_intersection_system.symbols.derived_symbols.intersections"
                )
                break

    plants.append(("a_rei_d11_reverts_to_intersections_instead_of_x_solutions", "check_6_task_shapes_role_maps_and_form_ids", p117))

    def p118(c):
        for k_obj in c["plan"]["math_kernels"]:
            if k_obj["kernel_id"] == "systems_of_equations_inequalities":
                for m_obj in k_obj["modes"]:
                    if m_obj["mode_id"] == "nonlinear_and_function_intersection_system":
                        for f_obj in m_obj["forms"]:
                            if f_obj["form_id"] == "lin_circle_sys":
                                f_obj["expr"] = "Tuple(Eq(y, m*x + b), Eq(x**2 + y**2, r**2))"
                                break

    plants.append(("a_rei_c7_lin_circle_reverts_to_origin_only", "check_3_kernels_modes_and_sympy_forms", p118))

    def p119(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "8.G.B.6::54ee8a5e-cef6-5f6e-b5eb-0290648f1fe3":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "pythagorean_and_triangle_trigonometry.pythagorean_and_right_triangle_trig.step_trace.pythag_proof_step",
                    "dag_target": "pythagorean_and_triangle_trigonometry.pythagorean_and_right_triangle_trig.forms.pythag_eq",
                }
                break

    plants.append(("pythagorean_proof_lc_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p119))

    def p120(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-TF.C.8::701f11cd-130e-58eb-8563-0799d0d46ef8":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "custom.proof_or_construction_dag"
                ts["dag_mode"] = "missing_step_or_reason"
                ts["answer_contract"] = "categorical"
                ts["role_map"] = {
                    "step_trace": "trigonometric_functions_and_identities.pythagorean_and_angle_sum_identities.step_trace.identity_proof",
                    "dag_target": "trigonometric_functions_and_identities.pythagorean_and_angle_sum_identities.forms.trig_pythag",
                }
                break

    plants.append(("trig_identity_proof_lc_reverts_to_proof_dag", "check_6_task_shapes_role_maps_and_form_ids", p120))

    def p121(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-TF.A.1::88d0db5d-fc37-5cba-9f72-f504b83063ca":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "rad_deg_compare"]
                break

    plants.append(("f_tf_a1_drops_rad_deg_compare", "check_6_task_shapes_role_maps_and_form_ids", p121))

    def p122(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-TF.C.9::0b02e7de-4ba2-56d0-97c9-e8143edb3c7f":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "trig_sin_diff"]
                break

    plants.append(("f_tf_c9_drops_sin_diff_identity", "check_6_task_shapes_role_maps_and_form_ids", p122))

    def p121(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-SRT.C.8::c50e0c6a-34bb-5f95-909e-2a158c9f2cdd":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") == "right_trig_sin"]
                break

    plants.append(("special_tri_30_60_90_drops_cos_tan", "check_6_task_shapes_role_maps_and_form_ids", p121))

    def p122(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-SRT.D.11::5f9c8934-287c-5151-9711-7decedc08e92":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") == "law_of_sines"]
                break

    plants.append(("g_srt_d11_drops_law_of_cosines", "check_6_task_shapes_role_maps_and_form_ids", p122))

    def p123(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-ID.B.6a::c8f06609-5e9b-53f2-a23c-577ccffef3aa":
                ts = b["task_shapes"][0]
                ts["form_id"] = "reg_line"
                ts["role_map"]["expr"] = "bivariate_data_and_regression.scatterplot_regression_residuals_correlation.forms.reg_line"
                break

    plants.append(("s_id_b6a_exp_reverts_to_reg_line", "check_6_task_shapes_role_maps_and_form_ids", p123))

    def p124(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-ID.B.6a::c1f8fc7f-1435-5155-9dc4-56334b5f40de":
                ts = b["task_shapes"][0]
                ts["form_id"] = "reg_line"
                ts["role_map"]["expr"] = "bivariate_data_and_regression.scatterplot_regression_residuals_correlation.forms.reg_line"
                break

    plants.append(("s_id_b6a_quad_reverts_to_reg_line", "check_6_task_shapes_role_maps_and_form_ids", p124))

    def p125(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-ID.C.8::b40a23af-76bf-5a22-b2b9-f7b1d27ea17b":
                ts = b["task_shapes"][0]
                ts["form_id"] = "reg_line"
                ts["role_map"]["expr"] = "bivariate_data_and_regression.scatterplot_regression_residuals_correlation.forms.reg_line"
                break

    plants.append(("s_id_c8_corr_reverts_to_reg_line", "check_6_task_shapes_role_maps_and_form_ids", p125))

    def p123(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-SRT.C.6::f2f4bc7b-f00f-5a76-85a7-b57e4dd7909c":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") == "right_trig_sin"]
                break

    plants.append(("g_srt_c6_drops_cos_tan", "check_6_task_shapes_role_maps_and_form_ids", p123))

    def p124(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "A-CED.A.1::6e118b02-6bd2-59a5-b213-94813576f59e":
                ts = b["task_shapes"][0]
                ts["form_id"] = "right_trig_sin"
                ts["role_map"]["relation"] = "pythagorean_and_triangle_trigonometry.pythagorean_and_right_triangle_trig.forms.right_trig_sin"
                break

    plants.append(("a_ced_a1_trig_ineq_reverts_to_eq_form", "check_6_task_shapes_role_maps_and_form_ids", p124))

    def p125(c):
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-SRT.C.8::d2f19b96-c836-5324-a295-b57961774fb6":
                for ts in b["task_shapes"]:
                    if ts.get("form_id") == "right_trig_tan":
                        ts["role_map"]["target"] = [
                            "pythagorean_and_triangle_trigonometry.pythagorean_and_right_triangle_trig.symbols.derived_symbols.c"
                        ]
                        break
                break

    plants.append(("special_tri_tan_targets_absent_hypotenuse_c", "check_6_task_shapes_role_maps_and_form_ids", p125))

    def p126(c: dict[str, Any]) -> None:
        mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-IC.B.5::d636632c-8847-58fc-a6b1-ccb240339af2":
                ts = b["task_shapes"][0]
                ts["form_id"] = "inf_est"
                ts["role_map"]["expr"] = f"{mk_sic}.forms.inf_est"
                ts["role_map"]["target"] = [f"{mk_sic}.symbols.derived_symbols.point_est"]
                break

    plants.append(("sic_b5_two_treatment_reverts_to_single_sample_inf_est", "check_6_task_shapes_role_maps_and_form_ids", p126))

    def p127(c: dict[str, Any]) -> None:
        mk_sic = "sampling_inference_and_study_design.random_sampling_studies_and_simulation_inference"
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "S-IC.B.4::e33be58c-4221-5a87-a305-3399dbb0da7d":
                ts = b["task_shapes"][0]
                ts["form_id"] = "inf_est"
                ts["role_map"]["expr"] = f"{mk_sic}.forms.inf_est"
                break

    plants.append(("sic_b4_moe_reverts_to_inf_est", "check_6_task_shapes_role_maps_and_form_ids", p127))

    def p128(c: dict[str, Any]) -> None:
        mk_seq = "sequences_and_series.arithmetic_geometric_recursive_explicit"
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-BF.A.2::610110ea-77f4-5944-8b31-6d1f340f5722":
                ts = b["task_shapes"][0]
                ts["combinator_id"] = "sympy.equiv_model"
                ts["form_id"] = "seq_geom_rec"
                ts["role_map"] = {
                    "model_form": f"{mk_seq}.forms.seq_geom_rec",
                    "constraint_property": f"{mk_seq}.properties.domain_integers_only",
                }
                break

    plants.append(("f_bf_a2_exp_to_rec_drops_seq_geom_exponential", "check_6_task_shapes_role_maps_and_form_ids", p128))

    def p129(c: dict[str, Any]) -> None:
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "F-BF.A.2::647a607c-1c33-59f7-8fb7-7dd212bf884e":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "seq_geom_rec"]
                break

    plants.append(("f_bf_a2_translate_drops_geom_recursive_to_explicit", "check_6_task_shapes_role_maps_and_form_ids", p129))

    def p129(c: dict[str, Any]) -> None:
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-C.A.2::b0669eef-f6e8-5fec-9b0d-a4104550c92e":
                b["task_shapes"] = [ts for ts in b["task_shapes"] if ts.get("form_id") != "secant_secant_power"]
                break

    plants.append(("g_c_a2_segments_lc_drops_secant_secant_power", "check_6_task_shapes_role_maps_and_form_ids", p129))

    def p130(c: dict[str, Any]) -> None:
        mk_ang = "circle_theorems_arcs_sectors.circle_similarity_angles_chords_tangents"
        for b in c["plan"]["lc_bindings"]:
            if b["binding"] == "G-C.A.2::9646cd38-fc5d-59a7-9728-df655c9afa69":
                ts = b["task_shapes"][0]
                ts["role_map"]["target"] = [f"{mk_ang}.symbols.derived_symbols.inscribed_deg"]
                break

    plants.append(("g_c_a2_radius_tangent_targets_inscribed_deg", "check_6_task_shapes_role_maps_and_form_ids", p130))

    survived = 0
    for pname, expected_check, mutator in plants:
        c = _clone()
        mutator(c)
        res = run_all_checks(c)
        if res[expected_check]:
            print(f"  CAUGHT  [{pname}] by {expected_check}: {res[expected_check][0]}")
        else:
            print(f"  SURVIVED [{pname}] — {expected_check} returned 0 errors!")
            survived += 1

    # §3.1 Stale-approval non-blocking self-test: mutating an APPROVED kernel must flip badge to MODIFIED_SINCE_APPROVAL while verify_plan still passes
    c_stale = _clone()
    orig_digest = compute_kernel_digest(c_stale["plan"], "whole_add_sub")
    c_stale["ledger"]["stage_a"]["whole_add_sub"] = {
        "status": "APPROVED",
        "approved_digest": orig_digest,
        "approved_commit": "deadbeef",
        "reason": "Self-test approval",
    }
    st_before = compute_kernel_approval_state(c_stale["plan"], c_stale["ledger"], "whole_add_sub")
    for k in c_stale["plan"]["math_kernels"]:
        if k["kernel_id"] == "whole_add_sub":
            k["title"] = str(k.get("title", "")) + " (edited)"
            break
    st_after = compute_kernel_approval_state(c_stale["plan"], c_stale["ledger"], "whole_add_sub")
    res_stale = run_all_checks(c_stale)
    stale_errs = sum(len(v) for v in res_stale.values())
    if st_before["state"] == "APPROVED" and st_after["state"] == "MODIFIED_SINCE_APPROVAL" and stale_errs == 0:
        print("  CAUGHT  [modified_approved_kernel_flips_to_stale_badge_nonblocking] by compute_kernel_approval_state: APPROVED -> MODIFIED_SINCE_APPROVAL with 0 verify errors")
    else:
        print(f"  SURVIVED [modified_approved_kernel_flips_to_stale_badge_nonblocking]: before={st_before['state']}, after={st_after['state']}, errs={stale_errs}")
        survived += 1

    total_tests = len(plants) + 1
    if survived:
        print(f"\nSELF-TEST FAILED: {survived}/{total_tests} planted defects survived.")
        return 1
    print(f"\nSELF-TEST PASSED: {total_tests}/{total_tests} planted defects caught by name.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    ctx = load_context()
    if args.self_test:
        return run_self_test(ctx)

    res = run_all_checks(ctx)
    total_errs = 0
    for name, errs in res.items():
        if errs:
            total_errs += len(errs)
            print(f"FAIL {name}: {len(errs)} error(s)")
            for e in errs[:5]:
                print(f"  - {e}")
        else:
            print(f"PASS {name}")

    if total_errs:
        print(f"\nFAILED with {total_errs} error(s).")
        return 1
    print(f"\nPASS: All {len(ALL_CHECKS)} checks passed cleanly over {PLAN_PATH.name} (us_specs_plan_v2).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
