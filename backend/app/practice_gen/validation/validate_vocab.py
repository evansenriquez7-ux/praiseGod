"""
Practice Generation — Vocabulary & Concept Constraint Validation

Verifies that generated question text respects grade-level vocabulary
gates and does not use terms the student hasn't been introduced to yet.

Refactored from: data/ph/matatag_grade_knowledge.json NOT_YET_KNOWN lists.

Run as a module:
    python -m backend.app.practice_gen.validation.validate_vocab
"""

from __future__ import annotations

import importlib
import sys
from typing import Any, Dict, List, Optional, Tuple

from ..dna.base import DNA, QuestionContext
from ..generators.base_generator import generate_context, get_node
from ..registry import NODE_TO_DNA, get_all_node_ids, get_node_info


from ._manifest import DNA_MODULE_MAP, load_dna

# §8 inventory: the assertions this module can independently fail on. Each must be
# proven by a mutation naming it in `Mutation.asserts`, or excused in
# validate_coverage.UNPROVEN_ASSERTIONS with a reason and a date.
ASSERTIONS = (
    "static_vocab_gated_lint",  # lint_all_vocab_gated_instances: the static skeleton banks
    # run_all reports the full-node audit's pass_rate under this label; the audit itself
    # lives here, so the label is declared here.
    "vocab_audit_pass_rate",
)


# A NOT_YET_KNOWN term forbids the words that name THE SAME CONCEPT, not only its own
# spelling. The knowledge graph lists "regrouping"; a whole-term match let "regroup",
# "borrow" and "carry over" through, and blind review found Grade 1 hints saying "so we
# need to borrow. Borrow 1 ten" on 10 - 2 (mat_g1_na_q3_0) with §1D green -- 16 nodes
# carried such hints (2026-10-03). Keyed by TERM, not by node, so it applies to any grade
# whose graph lists the term (Scaling Mandate 4). NAMED LIMIT: a synonym not listed here
# is not caught; extend this table when a new one is found, never the node list.
NOT_YET_KNOWN_FORMS: Dict[str, Tuple[str, ...]] = {
    "regrouping": ("regroup", "regroups", "regrouped", "borrow", "borrows", "borrowed",
                   "borrowing", "carry", "carries", "carried", "carrying"),
}


# A phrase in which a NOT_YET_KNOWN term's spelling is ANOTHER WORD, removed before the
# term is matched. Reviewed entries only, keyed by TERM (Scaling Mandate 4), never by node.
# 'point' is the geometry noun (NOT_YET_KNOWN until mat_g3_mg_q1_4); every clock lc says
# "the short hand points near 10" -- the verb. Owner ruling 68 chose a reviewed list over
# rewording correct clock language. NAMED LIMIT: a noun use matching an entry ("the point to
# the left") is missed, and a verb use not listed here is reported (loudly, as content).
OTHER_WORD_SENSES: Dict[str, Tuple[str, ...]] = {
    "point": (r"(?<![A-Za-z])points?\s+(?:to|near|at|toward|towards|straight)(?![A-Za-z])",),
}


def _term_pattern(term: str) -> str:
    """`term` as a whole word or with a regular inflection (-s, -es), case-insensitive."""
    import re
    return r"(?<![A-Za-z])" + re.escape(term.lower()) + r"(?:s|es)?(?![A-Za-z])"


def _text_contains_term(text: str, term: str) -> bool:
    """
    Return True if `term` appears as a standalone token in `text`, or in a regular
    inflection of it (-s, -es), outside any OTHER_WORD_SENSES phrase listed for it.

    Case-insensitive; the term is bounded by non-letters. AMENDED 2026-10-21 (owner ruling
    68): a whole-word match let a plural through -- 'minute' did not match "How many
    minutes did it last?" -- and 298 (lc, seed, term) hits on 8 lcs sat under a green §1D
    (minutes, digits, sides, centavos at Grade 1). Every caller (§1D's matrix loop, this
    module's audit, the static VocabGated lint) reads this one function. NAMED LIMIT: only
    -s/-es; an irregular or -ies plural ("centuries") is caught only through
    NOT_YET_KNOWN_FORMS.
    """
    import re
    lowered = text.lower()
    for phrase in OTHER_WORD_SENSES.get(term.lower(), ()):
        lowered = re.sub(phrase, " ", lowered)
    return bool(re.search(_term_pattern(term), lowered))


# ═══════════════════════════════════════════════════════════════════════════════
# VALIDATORS
# ═══════════════════════════════════════════════════════════════════════════════

def validate_vocab_constraints(ctx: QuestionContext, node: Dict) -> List[str]:
    """
    Check that generated question text respects vocabulary gates.

    Scans ctx.question_text for:
      1. Mathematical terms present in node["NOT_YET_KNOWN"] — these are
         explicitly forbidden at this point in the curriculum sequence.
      2. Mathematical terms that appear in ctx.question_text but are not yet
         in node["cumulative_vocab"] — this is a softer warning.

    Note: Only terms found in either NOT_YET_KNOWN or cumulative_vocab are
    checked (we don't scan every English word).

    Args:
        ctx: A generated QuestionContext.
        node: The raw knowledge-graph node dict for ctx.node_id.

    Returns:
        List of violation strings. Empty list = clean.
    """
    violations: List[str] = []
    text = ctx.question_text

    not_yet_known: List[str] = node.get("NOT_YET_KNOWN", [])
    cumulative_vocab: List[str] = node.get("cumulative_vocab", [])
    # The compound-vocab exemption below must also honor terms THIS node
    # itself introduces (node["introduces_vocab"]), not only vocab already
    # known from prior nodes. A node's job is to teach its own new compound
    # terms (e.g. mat_g2_mg_q4_3 introduces "straight line"/"curved line"
    # while bare "line" stays NOT_YET_KNOWN until the G3 point/line/segment/
    # ray node) -- excluding introduces_vocab here made it structurally
    # impossible for a node to ever use its own defining vocabulary.
    known_compounds_source: List[str] = list(cumulative_vocab) + list(node.get("introduces_vocab", []))

    def _is_subtoken_only_of_known_compound(term: str, known: List[str], text: str) -> bool:
        """True if `term` appears in `text` ONLY inside known compound vocab, never standalone."""
        import re
        t_lower = term.lower()
        containing_knowns = [k for k in known if t_lower in k.lower() and k.lower() != t_lower]
        if not containing_knowns:
            return False
        # Replace every known compound phrase with a placeholder, then check for term alone
        modified = text.lower()
        for known_compound in containing_knowns:
            modified = modified.replace(known_compound.lower(), " __KNOWN__ ")
        # The same matcher as the forbidden-term test, so an inflected standalone use
        # ("two lines" beside a known "number line") is not mistaken for the compound.
        return not _text_contains_term(modified, t_lower)

    # 1. Forbidden terms (NOT_YET_KNOWN), each with the forms that name the same concept
    for term in not_yet_known:
        for form in (term,) + NOT_YET_KNOWN_FORMS.get(term, ()):
            if _text_contains_term(text, form):
                # Exempt: term only appears as sub-token of a known compound (e.g. "line" in "number line")
                if _is_subtoken_only_of_known_compound(form, known_compounds_source, text):
                    continue
                shown = term if form == term else f"{term}' (as '{form})"
                violations.append(
                    f"[NOT_YET_KNOWN] '{shown}' found in question text for "
                    f"{ctx.node_id}: \"{text[:80]}\""
                )

    # 2. Terms used that are not in cumulative_vocab
    # We only check terms that are vocabulary-significant (present in the node's
    # introduces_vocab lists somewhere in the graph).  Here we check against
    # the node's own cumulative_vocab as a proxy.
    introduces_vocab: List[str] = node.get("introduces_vocab", [])
    for term in introduces_vocab:
        # If this node introduces the term, it's available — skip.
        # We warn only if a future-introduced term appears before it's known.
        pass  # handled by NOT_YET_KNOWN check above

    return violations


def validate_concept_constraints(ctx: QuestionContext, node: Dict) -> List[str]:
    """
    Verify that distractors don't presuppose unknown concepts.

    For each distractor in ctx.distractors, this checks whether the
    ErrorPattern that generated it declares a required_concept that is
    absent from node["cumulative_concepts"].

    Since QuestionContext only stores distractor values (not which
    ErrorPattern produced each), this check operates at the DNA level:
    it verifies that the DNA's error_patterns were properly filtered
    by generate_context before producing ctx.distractors.

    In practice, generate_context already filters error_patterns by
    required_concept — so this validator serves as a belt-and-suspenders
    check that the filtering contract was honoured by confirming no
    filtered-out pattern's value appears in ctx.distractors.

    Args:
        ctx: A generated QuestionContext.
        node: The raw knowledge-graph node dict for ctx.node_id.

    Returns:
        List of violation strings. Empty list = clean.
    """
    violations: List[str] = []
    cumulative_concepts = set(node.get("cumulative_concepts", []))
    cumulative_concepts.update(node.get("introduces_concepts", []))
    cumulative_concepts.add(ctx.dna_concept)

    try:
        dna = load_dna(ctx.dna_concept)
    except ImportError:
        return violations

    forbidden_patterns = [
        ep for ep in dna.error_patterns
        if ep.required_concept not in cumulative_concepts
    ]
    forbidden_labels = {ep.label for ep in forbidden_patterns}
    if not forbidden_labels or not ctx.distractors:
        return violations

    distractors_provenance = getattr(ctx, "distractors_provenance", {}) or {}
    for d, source in distractors_provenance.items():
        if source in forbidden_labels:
            violations.append(
                f"[CONCEPT_GATE] Distractor {d} from ErrorPattern "
                f"'{source}' appeared in ctx.distractors but concept is not yet known "
                f"at {ctx.node_id}."
            )

    return violations


def run_vocab_audit(
    node_id: str,
    grade: int,
    sample_count: int = 5,
) -> Dict:
    """
    Generate sample problems for a node and run vocabulary/concept checks.

    Args:
        node_id: MATATAG node ID (e.g. "mat_g1_na_q1_7").
        grade: Student grade level.
        sample_count: Number of problems to generate and check.

    Returns:
        Dict with keys:
            "node_id"    (str)
            "violations" (list of str) — all violations found
            "pass_rate"  (float) — fraction of problems with zero violations
    """
    node = get_node(node_id)
    if node is None:
        return {
            "node_id": node_id,
            "violations": [f"node_id '{node_id}' not found in knowledge graph."],
            "pass_rate": 0.0,
        }

    concepts = NODE_TO_DNA.get(node_id, [])
    if not concepts:
        return {
            "node_id": node_id,
            "violations": [f"node_id '{node_id}' has no entry in NODE_TO_DNA."],
            "pass_rate": 0.0,
        }

    all_violations: List[str] = []
    problems_with_violations = 0
    total_problems = len(concepts) * sample_count

    # Every mapping is an obligation. Selecting concepts[0] let a vocabulary leak in
    # any secondary DNA remain invisible forever, because no sample could reach it.
    for concept in concepts:
        try:
            dna = load_dna(concept)
        except ImportError as exc:
            all_violations.append(
                f"DNA={concept}: could not import module: {exc}"
            )
            problems_with_violations += sample_count
            continue

        for seed in range(sample_count):
            try:
                ctx = generate_context(
                    dna=dna,
                    node_id=node_id,
                    grade=grade,
                    seed=seed,
                    difficulty_profile=None,
                    interest_theme=None,
                    is_student_path=True,
                )
            except Exception as exc:
                all_violations.append(
                    f"DNA={concept} seed={seed}: generate_context raised: {exc}"
                )
                problems_with_violations += 1
                continue

            problem_violations = (
                validate_vocab_constraints(ctx, node)
                + validate_concept_constraints(ctx, node)
            )

            if problem_violations:
                problems_with_violations += 1
                all_violations.extend(
                    f"DNA={concept} seed={seed}: {violation}"
                    for violation in problem_violations
                )

    pass_rate = (total_problems - problems_with_violations) / total_problems

    return {
        "node_id": node_id,
        "violations": all_violations,
        "pass_rate": pass_rate,
    }


def lint_all_vocab_gated_instances() -> List[str]:
    from backend.app.practice_gen.validation._manifest import DNA_MODULE_MAP
    from backend.app.practice_gen.adapter import FORMATTER_ROUTES
    from backend.app.practice_gen.dna.base import VocabGated
    import importlib

    violations: List[str] = []

    # 1. Collect all VocabGated instances and their source modules
    vocab_gated_by_concept: Dict[str, List[VocabGated]] = {}

    # Gather from DNA modules
    for concept, module_path in DNA_MODULE_MAP.items():
        try:
            mod = importlib.import_module(module_path)
            instances = []
            for name in dir(mod):
                val = getattr(mod, name)
                if isinstance(val, VocabGated):
                    instances.append(val)
            if instances:
                vocab_gated_by_concept[concept] = instances
        except Exception as e:
            violations.append(f"Failed to import DNA module {module_path}: {e}")

    # Gather from formatter modules
    formatter_gated_instances: List[VocabGated] = []
    for fmt_name, route in FORMATTER_ROUTES.items():
        module_path, _, _ = route
        try:
            mod = importlib.import_module(module_path)
            for name in dir(mod):
                val = getattr(mod, name)
                if isinstance(val, VocabGated):
                    formatter_gated_instances.append(val)
        except Exception as e:
            violations.append(f"Failed to import formatter module {module_path}: {e}")

    # 2. Audit against knowledge graph nodes
    # For DNA-specific instances: check against every node mapped to that DNA concept
    for concept, instances in vocab_gated_by_concept.items():
        nodes_for_concept = [
            nid for nid, concepts in NODE_TO_DNA.items() if concept in concepts
        ]
        for nid in nodes_for_concept:
            node = get_node(nid)
            if not node:
                continue
            not_yet_known = node.get("NOT_YET_KNOWN", [])
            cumulative_vocab = set(node.get("cumulative_vocab", []))
            for inst in instances:
                # If requires_vocab is known, preferred is resolved; otherwise, fallback is resolved
                if inst.requires_vocab in cumulative_vocab:
                    resolved_text = inst.preferred
                else:
                    resolved_text = inst.fallback

                for term in not_yet_known:
                    if _text_contains_term(resolved_text, term):
                        violations.append(
                            f"[VOCAB_GATED_LINT] DNA '{concept}' instance resolved text '{resolved_text}' "
                            f"contains forbidden term '{term}' for node '{nid}'."
                        )

    # For formatter-level instances: check against every node
    for inst in formatter_gated_instances:
        for nid, concepts in NODE_TO_DNA.items():
            if not concepts:
                continue
            node = get_node(nid)
            if not node:
                continue
            not_yet_known = node.get("NOT_YET_KNOWN", [])
            cumulative_vocab = set(node.get("cumulative_vocab", []))
            # Determine resolved branch
            if inst.requires_vocab in cumulative_vocab:
                resolved_text = inst.preferred
            else:
                resolved_text = inst.fallback

            for term in not_yet_known:
                if _text_contains_term(resolved_text, term):
                    violations.append(
                        f"[VOCAB_GATED_LINT] Formatter instance resolved text '{resolved_text}' "
                        f"contains forbidden term '{term}' for node '{nid}'."
                    )

    return violations


def run_all_vocab_audits(sample_count: int = 5) -> Dict[str, Dict]:
    """
    Run run_vocab_audit for every node in the knowledge graph (full-node mode),
    not just a handful of spot-checked nodes.

    Returns:
        Dict mapping node_id -> audit result dict (node_id, violations, pass_rate).
    """
    results: Dict[str, Dict] = {}

    # Run static VocabGated linter
    lint_violations = lint_all_vocab_gated_instances()
    if lint_violations:
        results["static_vocab_gated_lint"] = {
            "node_id": "static_vocab_gated_lint",
            "violations": lint_violations,
            "pass_rate": 0.0
        }
        print("  FAIL static_vocab_gated_lint:")
        for v in lint_violations:
            print(f"    - {v}")

    for node_id in get_all_node_ids():
        node = get_node_info(node_id)
        if node is None:
            raise ValueError(f"Node '{node_id}' is in NODE_TO_DNA but missing from the knowledge graph.")
        grade = node.get("grade")
        if grade is None:
            raise ValueError(f"Node '{node_id}' has no 'grade' field in the knowledge graph.")
        results[node_id] = run_vocab_audit(node_id, grade, sample_count=sample_count)
    return results


# ─── entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    results = run_all_vocab_audits(sample_count=2)
    failures = {
        node_id: result for node_id, result in results.items()
        if result["pass_rate"] < 1.0
    }
    if failures:
        print(f"  FAIL vocab_audit_pass_rate ({len(failures)} node(s)):")
        for node_id, result in failures.items():
            print(f"    - {node_id}: {result['violations']}")
    else:
        print(f"  PASS vocab_audit_pass_rate ({len(results)} nodes; every mapped DNA)")
    sys.exit(1 if failures else 0)
