"""Canonical effective-closure lock hashing & verification for Stage A DNA specs.

Shared single source of truth used by both `review/verify_plan.py` and
`review/build_visualizer.py`.

When a DNA is marked APPROVED in `review/review_ledger.json`, we lock its full
effective closure across six named buckets:
  1. `dd`                — difficulty_axes, stage_param_bounds, number_difficulty_policy,
                           accepted_bound_keys, bound_key_contracts
  2. `cv`                — variants, variant_gates, variant_applicability,
                           variant_exhibit_contract, formatter_variant_support,
                           scope_members
  3. `forms_and_slices`  — symbolic_forms, operand_roles, slices (including lc_slices)
  4. `dna_other`         — remaining fields of roots[i] (excluding derived `rank`)
  5. `referenced_shared` — ONLY the shared top-level registry entries referenced by this DNA
                           (its formatters, backing engines, answer contracts, canonical
                           answer forms, canonical bound keys, stage/term vocab & language
                           gates, and LC-scoped errata/widget/proof/fluency entries)
  6. `global_policy`     — schema-wide invariants (stage_order, stage_tier,
                           stage_b_delivery_rules, dag_gating, non_ccssm_banned_math_terms,
                           glyph_normalization_rules, measurement_unit_policy, schema_version)

Adding brand-new shared entries for an unapproved DNA does NOT alter an approved DNA's
`referenced_shared` hash; modifying or removing an entry that an approved DNA depends on
DOES trip the lock and fails `verify_plan.py` loudly until the owner reviews and re-locks.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

LOCK_BUCKETS = (
    "dd",
    "cv",
    "forms_and_slices",
    "dna_other",
    "referenced_shared",
    "global_policy",
)

DD_ROOT_KEYS = (
    "difficulty_axes",
    "stage_param_bounds",
    "number_difficulty_policy",
    "accepted_bound_keys",
    "bound_key_contracts",
)

CV_ROOT_KEYS = (
    "variants",
    "variant_gates",
    "variant_applicability",
    "variant_exhibit_contract",
    "formatter_variant_support",
    "scope_members",
)

FORMS_AND_SLICES_KEYS = (
    "symbolic_forms",
    "operand_roles",
    "slices",
)

GLOBAL_POLICY_KEYS = (
    "schema_version",
    "stage_order",
    "stage_tier",
    "stage_b_delivery_rules",
    "dag_gating",
    "non_ccssm_banned_math_terms",
    "glyph_normalization_rules",
    "measurement_unit_policy",
)

_CATEGORIZED_ROOT_KEYS: Set[str] = (
    set(DD_ROOT_KEYS) | set(CV_ROOT_KEYS) | set(FORMS_AND_SLICES_KEYS) | {"rank"}
)


def _canonical_sha256(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _extract_referenced_shared(plan: dict, root: dict) -> dict:
    """Extract only the shared top-level definitions referenced by `root`."""
    root_name = root["root_name"]
    stages: Set[str] = set(root.get("stages", []))
    node_ids: Set[str] = {sl["node_id"] for sl in root.get("slices", [])}
    lc_uuids: Set[str] = {
        u for sl in root.get("slices", []) for u in sl.get("lc_uuids", [])
    }

    # 1. Referenced formatters & their backing engines
    fmt_names: Set[str] = set(root.get("compatible_formatters", []))
    for sl in root.get("slices", []):
        for key in (
            "allowed_textual_routes",
            "allowed_visual_routes",
            "required_visual_families",
            "optional_visual_families",
        ):
            for val in sl.get(key, []) or []:
                if isinstance(val, str):
                    fmt_names.add(val)

    formatters = sorted(
        (f for f in plan.get("formatters", []) if f.get("name") in fmt_names),
        key=lambda f: f["name"],
    )
    engine_names: Set[str] = {f["engine"] for f in formatters if f.get("engine")}
    engines = sorted(
        (e for e in plan.get("engines", []) if e.get("name") in engine_names),
        key=lambda e: e["name"],
    )

    # 2. Referenced answer contracts & canonical answer forms
    ac_ids: Set[str] = set(root.get("answer_contracts", []))
    answer_contracts = sorted(
        (ac for ac in plan.get("answer_contracts", []) if ac.get("id") in ac_ids),
        key=lambda ac: ac["id"],
    )
    caf_ids: Set[str] = set()
    for sf in root.get("symbolic_forms", []):
        for v in sf.get("variants", []):
            for raf in v.get("required_answer_form", []) or []:
                caf_ids.add(raf)
    all_caf = plan.get("canonical_answer_forms", {})
    canonical_answer_forms = {k: all_caf[k] for k in sorted(caf_ids) if k in all_caf}

    # 3. Referenced canonical bound keys
    bk_names: Set[str] = set(root.get("accepted_bound_keys", []))
    all_cbk = plan.get("canonical_bound_keys", {})
    for sl in root.get("slices", []):
        nb = sl.get("numeric_and_scope_bounds") or {}
        for k in nb:
            if k in all_cbk:
                bk_names.add(k)
        for lcs in sl.get("lc_slices", []) or []:
            for case in lcs.get("cases", []) or []:
                for k in case:
                    if k in all_cbk:
                        bk_names.add(k)
    canonical_bound_keys = {k: all_cbk[k] for k in sorted(bk_names) if k in all_cbk}

    # 4. Vocab & English language gates relevant to this root's terms and stages
    vocab_terms: Set[str] = set()
    raw_terms: Set[str] = set()
    for item in root.get("vocab_gated_terms", []):
        if isinstance(item, (list, tuple)) and item:
            t = str(item[0])
            raw_terms.add(t)
            vocab_terms.add(t.lower().strip())
        elif isinstance(item, str):
            raw_terms.add(item)
            vocab_terms.add(item.lower().strip())
    vocab_reg = plan.get("us_math_vocab_registry", {})
    referenced_vocab = {t: vocab_reg[t] for t in sorted(vocab_terms) if t in vocab_reg}
    homonyms = plan.get("vocab_homonym_guards", {})
    referenced_homonyms = {
        t: homonyms[t] for t in sorted(raw_terms | vocab_terms) if t in homonyms
    }

    elg = plan.get("english_language_gates", {})
    relevant_bands = [
        b for b in elg.get("bands", []) if set(b.get("stages", [])) & stages
    ]
    english_language_gates = {
        "bands": relevant_bands,
        "token_whitelist_rule": elg.get("token_whitelist_rule"),
        "not_yet_known_rule": elg.get("not_yet_known_rule"),
        "global_tts_policy": elg.get("global_tts_policy"),
    }

    # 5. LC / standard-scoped registries affecting this root
    lc_errata = [
        o for o in plan.get("lc_errata_overrides", [])
        if o.get("standard") in node_ids or o.get("lc_uuid") in lc_uuids
    ]
    retired_lcs = [
        r for r in plan.get("retired_lcs", [])
        if r.get("standard") in node_ids or r.get("lc_uuid") in lc_uuids
    ]
    tech_widgets = [
        w for w in plan.get("tech_assisted_lc_widgets", [])
        if w.get("root_name") == root_name
        or w.get("standard") in node_ids
        or w.get("lc_uuid") in lc_uuids
    ]
    proof_registry = [
        pr for pr in plan.get("component_proof_lc_registry", [])
        if pr.get("root_name") == root_name
        or pr.get("standard") in node_ids
        or pr.get("lc_uuid") in lc_uuids
    ]
    fluency_standards = sorted(
        s for s in plan.get("fluency_timed_standards", []) if s in node_ids
    )

    return {
        "formatters": formatters,
        "engines": engines,
        "answer_contracts": answer_contracts,
        "canonical_answer_forms": canonical_answer_forms,
        "canonical_bound_keys": canonical_bound_keys,
        "us_math_vocab_registry": referenced_vocab,
        "vocab_homonym_guards": referenced_homonyms,
        "english_language_gates": english_language_gates,
        "lc_errata_overrides": lc_errata,
        "retired_lcs": retired_lcs,
        "tech_assisted_lc_widgets": tech_widgets,
        "component_proof_lc_registry": proof_registry,
        "fluency_timed_standards": fluency_standards,
    }


def extract_dna_closure(plan: dict, root_name: str) -> Dict[str, Any]:
    """Return the 6-bucket effective closure dict for `root_name`."""
    matches = [r for r in plan.get("roots", []) if r.get("root_name") == root_name]
    if len(matches) != 1:
        raise KeyError(
            f"Expected exactly 1 root named {root_name!r} in plan, found {len(matches)}"
        )
    root = matches[0]
    return {
        "dd": {k: root[k] for k in DD_ROOT_KEYS if k in root},
        "cv": {k: root[k] for k in CV_ROOT_KEYS if k in root},
        "forms_and_slices": {k: root[k] for k in FORMS_AND_SLICES_KEYS if k in root},
        "dna_other": {
            k: v for k, v in root.items() if k not in _CATEGORIZED_ROOT_KEYS
        },
        "referenced_shared": _extract_referenced_shared(plan, root),
        "global_policy": {k: plan[k] for k in GLOBAL_POLICY_KEYS if k in plan},
    }


def compute_dna_lock(plan: dict, root_name: str) -> Dict[str, Any]:
    """Compute canonical SHA-256 hashes for all 6 buckets and the composite closure."""
    closure = extract_dna_closure(plan, root_name)
    buckets = {b: _canonical_sha256(closure[b]) for b in LOCK_BUCKETS}
    return {
        "closure_sha256": _canonical_sha256(buckets),
        "buckets": buckets,
    }


def get_git_head_sha(repo_root: Path) -> str:
    """Return the current Git HEAD commit SHA, failing loudly if unavailable."""
    res = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError(
            f"Failed to read git HEAD in {repo_root}: {res.stderr.strip()}"
        )
    return res.stdout.strip()


def build_lock_record(
    plan: dict,
    root_name: str,
    repo_root: Path,
    *,
    reason: str = "",
    source: str = "cli",
) -> Dict[str, Any]:
    """Build the `lock` sub-object stored on an APPROVED DNA in review_ledger.json."""
    lock = compute_dna_lock(plan, root_name)
    return {
        "closure_sha256": lock["closure_sha256"],
        "buckets": lock["buckets"],
        "approved_commit": get_git_head_sha(repo_root),
        "locked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "reason": reason,
    }


def verify_ledger_locks(plan: dict, ledger: dict) -> List[str]:
    """Verify every APPROVED DNA in `ledger['stage_a']` matches its locked closure hashes."""
    errs: List[str] = []
    stage_a = ledger.get("stage_a", {})
    if not isinstance(stage_a, dict):
        return ["review_ledger.json: 'stage_a' must be a JSON object"]

    plan_root_names = {r["root_name"] for r in plan.get("roots", [])}
    for root_name, entry in sorted(stage_a.items()):
        if not isinstance(entry, dict):
            errs.append(f"review_ledger.json: stage_a.{root_name} must be an object")
            continue
        status = entry.get("status", "PENDING")
        if status not in ("PENDING", "APPROVED"):
            errs.append(
                f"review_ledger.json: stage_a.{root_name} has invalid status {status!r}"
            )
            continue
        if status != "APPROVED":
            continue
        if root_name not in plan_root_names:
            errs.append(
                f"LOCK VIOLATION [{root_name}]: APPROVED root missing from us_specs_plan.json"
            )
            continue

        lock = entry.get("lock")
        if not isinstance(lock, dict):
            errs.append(
                f"LOCK VIOLATION [{root_name}]: status is APPROVED but 'lock' metadata is missing "
                f"(re-approve via build_visualizer.py --approve {root_name})"
            )
            continue
        rec_closure = lock.get("closure_sha256")
        rec_buckets = lock.get("buckets")
        if not isinstance(rec_closure, str) or not isinstance(rec_buckets, dict):
            errs.append(
                f"LOCK VIOLATION [{root_name}]: malformed lock record (missing closure_sha256 or buckets)"
            )
            continue
        missing_buckets = [b for b in LOCK_BUCKETS if b not in rec_buckets]
        if missing_buckets:
            errs.append(
                f"LOCK VIOLATION [{root_name}]: lock record missing bucket(s) {missing_buckets}"
            )
            continue

        cur = compute_dna_lock(plan, root_name)
        changed = [b for b in LOCK_BUCKETS if cur["buckets"][b] != rec_buckets[b]]
        if changed or cur["closure_sha256"] != rec_closure:
            commit = lock.get("approved_commit", "unknown")
            errs.append(
                f"LOCK VIOLATION [{root_name}]: approved spec was modified in bucket(s) "
                f"{changed or ['closure_sha256']} (approved_commit={commit[:12]}). "
                f"Human judgment required: inspect diff and either revert or run "
                f"`build_visualizer.py --relock {root_name} --reason \"...\"`."
            )
    return errs
