"""
validate_matrix.py

Executes the full behavioral matrix for every node in the MATATAG knowledge graph.
Checks:
  1A. Scalar boundary exactness
  1B. Window containment sweep (monotonicity and window containment)
  1C. Variant x Formatter execution matrix
  1D. Vocabulary/Concept lint on final formatted output
  1E. Answer-key integrity & interest invariance

CLI:
  python -m backend.app.practice_gen.validation.validate_matrix [--node NODE_ID] [--fail-fast]
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Set up backend imports
REPO_ROOT = Path(__file__).resolve().parents[4]
from backend.app.practice_gen.pipeline import run
from backend.app.practice_gen.registry import (
    get_node_competency_bounds,
    get_node_dnas,
    get_node_info,
    get_all_node_ids,
)
from backend.app.practice_gen.axes_catalog import get_axes_for_concept
from backend.app.practice_gen.compatibility import (
    VARIANTS_BY_DNA,
    get_supported_variants,
    get_variants_for_dna,
    get_formatters_for_dna,
    FORMATTER_VARIANT_SUPPORT,
    is_variant_available_at,
)
from backend.app.practice_gen.validation._manifest import DNA_MODULE_MAP, load_dna
from backend.app.practice_gen.validation.validate_vocab import NOT_YET_KNOWN_FORMS, _text_contains_term
from backend.app.practice_gen.validation.validate_dna import _are_values_equal
from backend.app.services.scoring import validate_math_answer
from backend.app.practice_gen.schemas.visuals import VisualSchemaViolation

# §8 inventory: the assertions this module can independently fail on. Each must be
# proven by a mutation naming it in `Mutation.asserts`, or excused in
# validate_coverage.UNPROVEN_ASSERTIONS with a reason and a date.
# The ~38 per-sample labels are DISCOVERED from the `{"check": ...}` sites themselves
# (validate_coverage.matrix_assertion_labels), so only the two tree-wide assertions this
# module owns and run_all prints need declaring.
ASSERTIONS = (
    "per_node_applicability_1H",  # applicability_failures: every check ran on every node it applies to
    "coverage_regression_1H",     # coverage_regressions: §1E/§4/§1I coverage vs the last recorded run
)


def get_variant_combinations(supported_variants: Dict[str, List[Any]]) -> List[Dict[str, Any]]:
    """Generate all possible variant assignment combinations from supported variants dict."""
    if not supported_variants:
        return [{}]
    import itertools
    keys = list(supported_variants.keys())
    value_lists = [supported_variants[k] for k in keys]
    combinations = []
    for values in itertools.product(*value_lists):
        combinations.append(dict(zip(keys, values)))
    return combinations


def get_expected_mapped_value(axis: dict, val: float, min_val: float, max_val: float) -> float:
    """Compute the expected mapped value ceiling based on scalar and divisions (t_hi)."""
    scale_type = axis.get("scale", "linear")
    if axis["name"] != "number_difficulty":
        divisions = axis.get("divisions", 5)
        w = 1.0 / divisions
        t_val = val * (1.0 - w) + w
    else:
        t_val = val

    if scale_type == "logarithmic":
        # Calls the mapper the orchestrator calls. This used to be a second copy of the
        # arithmetic, and when the orchestrator's float truncation was fixed the two
        # disagreed: §1A/§1B failed 9 nodes reporting "observed 10000 != ceiling 9999",
        # the validator asserting a ceiling one below the competency's own.
        from ..axes_catalog import log_scale_value
        return log_scale_value(min_val, max_val, t_val)
    else:
        if isinstance(min_val, float) or isinstance(max_val, float) or (max_val - min_val <= 2):
            return round(min_val + t_val * (max_val - min_val), 2)
        else:
            return int(min_val + t_val * (max_val - min_val))


# Continuous axes that express a *magnitude ceiling* on the numbers a problem may
# contain (as opposed to a count of categories, or a 0-1 difficulty scalar). Only
# these support the generated-value containment assertion in 1A/1B.
# How close to the competency maximum the largest sample at scalar 1.0 has to get
# for the range to count as "exercised" (§1A's "reaches the maximum region").
# Deliberately not 100%: sampling is random and some DNAs round to a friendly
# value, so demanding the exact ceiling would flag correct generators. At 60% a
# generator serving sums of 46 against a stated ceiling of 1000 fails, which is
# the class of gap this exists to catch.
_REACH_FRACTION = 0.6

MAGNITUDE_CAP_AXES: Set[str] = {
    "max_sum",
    "max_product",
    "max_total",
    "max_value",
    "value_max",
    "ordinal_range",
    "range",
}


@lru_cache(maxsize=1)
def _profile_echo_keys() -> frozenset:
    """
    Every `given_values` key that is an echo of the request rather than generated
    content: difficulty-axis names and variant keys. Derived from the registries so
    a newly added axis or variant is covered without editing this function.
    """
    from backend.app.practice_gen.axes_catalog import CONCEPT_AXES_CATALOG
    from backend.app.practice_gen.compatibility import VARIANTS_BY_DNA

    keys = set()
    for axes in CONCEPT_AXES_CATALOG.values():
        for axis in axes:
            name = axis.get("name") if isinstance(axis, dict) else getattr(axis, "name", None)
            if name:
                keys.add(name)
    for variants in VARIANTS_BY_DNA.values():
        keys.update(variants.keys())
    return frozenset(keys)


def _numeric_payload_values(problem: Dict[str, Any]) -> List[Tuple[str, float]]:
    """
    Every plain number a generated problem exposes to the student, labelled for
    the failure message. Booleans are excluded (True == 1 in Python and a
    true/false answer carries no magnitude); non-numeric answers and nested
    structures are skipped rather than coerced.
    """
    out: List[Tuple[str, float]] = []

    def _add(label: str, v: Any) -> None:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return
        out.append((label, float(v)))

    # `given_values` mixes real generated operands (a, b, ...) with an echo of the
    # request's own difficulty profile and variant selections (max_sum, context,
    # structure, ...). Scanning the echo makes a reach check measure its own input:
    # a "sums up to 20" node echoes `max_sum: 20`, so §1A-reach saw a peak of 20 and
    # reported 100% of the ceiling reached while no generated value ever exceeded 19.
    # That is a false green of exactly the kind the 2026-07-26 audit fixed in §1A/§1B
    # ("only ever compared the echoed difficulty_profile value, never the numbers the
    # DNA actually generated") -- the same bug had survived in this sibling helper.
    #
    # The excluded set is derived, never hand-listed, so a new axis or variant cannot
    # reintroduce the echo by being forgotten here.
    echoed = _profile_echo_keys()
    for k, v in (problem.get("given_values") or {}).items():
        if k in echoed:
            continue
        if isinstance(v, (list, tuple)):
            for i, item in enumerate(v):
                _add(f"given_values.{k}[{i}]", item)
        else:
            _add(f"given_values.{k}", v)

    answer = problem.get("correct_answer")
    if isinstance(answer, (list, tuple)):
        for i, item in enumerate(answer):
            _add(f"correct_answer[{i}]", item)
    else:
        _add("correct_answer", answer)

    return out


def _normalize_stem(text: str) -> str:
    """Lowercase the stem and render LaTeX fractions as 'a/b' so an option like
    '1/8' can be matched against a stem that displays \\(\\frac{1}{8}\\)."""
    t = str(text or "").lower()
    t = re.sub(r"\\d?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", t)
    return t


def _option_in_stem(value: Any, stem: str) -> bool:
    """
    Whether an option value appears in the stem as a *whole* token.

    Substring matching is wrong here: '1' occurs inside '10', and '11' inside
    '0:11', which would make almost every arithmetic item look like a leak.
    """
    s = str(value).strip().lower()
    if not s:
        return False
    # Trailing ':' or '.' only blocks a match when a digit follows it, so "11:00."
    # at the end of a sentence matches while "11" inside "0:11" does not, and "1"
    # inside "1.5" does not.
    return re.search(
        rf"(?<![\w/:.]){re.escape(s)}(?![\w/])(?![:.]\d)", stem
    ) is not None



def _visual_payload_defects(p: dict) -> List[str]:
    """
    §1G — arithmetic and structural sanity of the rendered visual payload.

    Every other check in this harness reads TEXT. §1D reads vocabulary, §1F reads the
    stem for answer leakage, §5 re-renders stems, §6 reads the provider table. A
    `visual_params` payload could therefore contain anything at all and no stage would
    look -- across the 71 of 151 nodes that render one.

    That is not hypothetical. Two defects shipped through it:

      * `fmt_peso_money` split denominations by magnitude, so any value >= 20 became a
        banknote and the pipeline drew P25, P475, P2594, P3654 and P8103 notes. The stem
        said only "make exactly P350", so no text check could see it.
      * `GridArea` rendered rows=0 / cols=0 grids -- "Shade all the squares inside the
        shape. How many squares did you shade in all?" with nothing to shade and the
        answer keyed 0.

    Each invariant below was verified read-only against the whole tree BEFORE being
    asserted, because a wrong invariant manufactures false failures. One candidate was
    dropped that way: `GridArea.correct_count == rows * cols` looked obvious and is
    false -- `correct_count` is the KEYED ANSWER, so "50 squares in 10 equal rows, how
    many per row?" correctly carries rows=10, cols=5, correct_count=5. The surviving
    form asks only that the answer be derivable from the grid.
    """
    vt = p.get("visual_type")
    v = p.get("visual_params")
    if not vt or not isinstance(v, dict):
        return []
    out: List[str] = []

    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    if vt == "PesoMoney":
        bill_faces = set(v.get("bill_faces") or [])
        coin_faces = set(v.get("coin_faces") or [])
        total_shown = 0
        any_pieces = False
        for group, faces, label in (("bills", bill_faces, "bill"), ("coins", coin_faces, "coin")):
            for entry in v.get(group) or []:
                if not isinstance(entry, dict):
                    continue
                any_pieces = True
                d, c = entry.get("denomination"), entry.get("count", 0)
                if faces and d not in faces:
                    out.append(
                        f"PesoMoney draws a {label} of {d}, which is not among this node's "
                        f"own {label}_faces {sorted(faces)} -- currency that does not exist"
                    )
                if num(d) and num(c):
                    total_shown += d * c
        if any_pieces and num(v.get("total")) and total_shown != v["total"]:
            out.append(
                f"PesoMoney pile sums to {total_shown} but the payload states total="
                f"{v['total']}; the picture and the answer disagree"
            )

    elif vt == "GridArea":
        r, c = v.get("rows"), v.get("cols")
        if num(r) and r < 1:
            out.append(f"GridArea has rows={r}: an array with no rows renders nothing")
        if num(c) and c < 1:
            out.append(f"GridArea has cols={c}: an array with no columns renders nothing")
        cc = v.get("correct_count")
        if num(r) and num(c) and r >= 1 and c >= 1 and isinstance(cc, int):
            if cc not in (r * c, r, c):
                out.append(
                    f"GridArea correct_count={cc} is not derivable from a {r}x{c} grid "
                    f"(expected one of {r*c}, {r}, {c}) -- the picture cannot produce the key"
                )
        gs = v.get("grid_size")
        if isinstance(gs, list) and len(gs) == 2 and num(r) and num(c):
            if gs[0] < r or gs[1] < c:
                out.append(f"GridArea grid_size={gs} is smaller than its own {r}x{c} content")

    elif vt == "NumberLine":
        st, en = v.get("start"), v.get("end")
        if num(st) and num(en):
            if st >= en:
                out.append(f"NumberLine start={st} is not below end={en}")
            else:
                for k in ("value", "dot_value", "correct_position", "target"):
                    x = v.get(k)
                    if num(x) and not (st <= x <= en):
                        out.append(f"NumberLine {k}={x} falls outside its own axis [{st}, {en}]")
        # Equal jumps (mat_g2_na_q3_1's "equal jumps on a number line"): a payload that
        # declares a run of them is claiming the picture shows that run, so the run must
        # be drawable and must END on the value the item keys. Nothing else in the
        # harness can see this: the component reads the jump keys inside a branch, so
        # the derived frontend contract classes them CONDITIONAL and §9 enforces
        # unconditional keys only. Stated over the payload's own fields, so any grade's
        # number line that declares jumps inherits it.
        js, jc, jf = v.get("jump_size"), v.get("jump_count"), v.get("jump_from")
        if js is not None or jc is not None:
            if not (num(js) and num(jc)) or js < 1 or jc < 1:
                out.append(
                    f"NumberLine declares jump_size={js!r} x jump_count={jc!r}: a jump of "
                    f"nothing, or no jumps at all, draws an empty picture under a stem "
                    f"that promises arrows"
                )
            elif num(jf) and num(v.get("value")) and jf + js * jc != v["value"]:
                out.append(
                    f"NumberLine draws {jc} jumps of {js} from {jf}, landing on "
                    f"{jf + js * jc}, but the item is keyed to {v['value']} -- the picture "
                    f"shows a different sum than the one the pupil is graded on"
                )

    elif vt == "PlaceValueBlocks":
        calc = (v.get("thousands", 0) or 0) * 1000 + (v.get("hundreds", 0) or 0) * 100 \
             + (v.get("tens", 0) or 0) * 10 + (v.get("ones", 0) or 0)
        if num(v.get("total_value")) and calc != v["total_value"]:
            out.append(
                f"PlaceValueBlocks shows blocks worth {calc} but states total_value="
                f"{v['total_value']}"
            )

    elif vt == "NumberBond":
        p1, p2, w = v.get("part1"), v.get("part2"), v.get("whole")
        if num(p1) and num(p2) and num(w) and p1 + p2 != w:
            out.append(f"NumberBond parts {p1} + {p2} do not make the stated whole {w}")

    elif vt in ("FractionModel", "FractionShade"):
        sp, tp = v.get("shaded_parts"), v.get("total_parts")
        if isinstance(sp, int) and isinstance(tp, int) and tp > 0 and sp > tp:
            out.append(f"{vt} shades {sp} of {tp} parts")
        if isinstance(tp, int) and tp == 0:
            out.append(f"{vt} has total_parts=0")

    elif vt == "RulerMeasure":
        os_, oe = v.get("object_start"), v.get("object_end")
        rs, re_ = v.get("ruler_start"), v.get("ruler_end")
        if num(os_) and num(oe):
            if os_ > oe:
                out.append(f"RulerMeasure object runs backwards: {os_} to {oe}")
            if num(v.get("length")) and v["length"] != oe - os_:
                out.append(
                    f"RulerMeasure states length={v['length']} but the object spans "
                    f"{oe - os_} ({os_} to {oe})"
                )
        if num(os_) and num(oe) and num(rs) and num(re_) and not (rs <= os_ and oe <= re_):
            out.append(
                f"RulerMeasure object {os_}..{oe} extends past its own ruler {rs}..{re_}"
            )

    elif vt == "PatternSequence":
        seq = v.get("sequence") or []
        for i in v.get("missing_indices") or []:
            if isinstance(i, int) and not (0 <= i < len(seq)):
                out.append(
                    f"PatternSequence missing_indices contains {i}, outside a sequence "
                    f"of length {len(seq)}"
                )

    elif vt == "ClockSet":
        target_time = str(v.get("target_time") or "")
        period_match = re.search(r"\b([ap]\.m\.)$", target_time, re.I)
        if period_match and v.get("period") != period_match.group(1).lower():
            out.append(
                f"ClockSet target_time={target_time!r} requires period="
                f"{period_match.group(1).lower()!r}, but the payload carries "
                f"period={v.get('period')!r}; the clock display labels a different half of day"
            )

    elif vt == "Calendar":
        month_names = (
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        )
        stem = str(p.get("question_text") or "")
        named = re.search(r"\b(" + "|".join(month_names) + r")\b", stem, re.I)
        if named and isinstance(v.get("month"), int):
            expected_month = next(
                i for i, name in enumerate(month_names, 1)
                if name.lower() == named.group(1).lower()
            )
            if v["month"] != expected_month:
                out.append(
                    f"Calendar stem first names {named.group(1)} but the payload draws "
                    f"month={v['month']} ({month_names[v['month'] - 1] if 1 <= v['month'] <= 12 else 'invalid'}); "
                    "the picture and the problem describe different months"
                )

    return out


# Stems that SHOW the answer as a worked example are teaching, not leaking:
# "Write 45 as tens and ones, for example 45 = 40 + 5." A first version of the predicate
# below flagged exactly that one item across the whole tree, which is why the rule is that
# a candidate must be proved SILENT before it is asserted.
_EXEMPLAR_PHRASE = re.compile(r"\b(for example|e\.g\.|such as|like this)\b", re.I)

# Phrasings that STATE the answer rather than asking for it.
_ANSWER_DECLARATIONS = (
    r"\bit\s+is\s+{a}\b",
    r"\bthe\s+answer\s+is\s+{a}\b",
    r"\bthat\s+is\s+{a}\b",
)


def _stem_declares_the_answer(stem: str, answer: Any) -> Optional[str]:
    """
    §1F's second, independent path: the stem says the answer in words.

    The original test fires only when the answer is the stem's SOLE numeric datum, which
    is deliberate -- the wider form conflated leaks with degenerate-operand items and fired
    on 3,702 well-formed identity facts. But that narrowness left a real hole: a planted
    stem reading "What number comes next when counting: 66, 67, 68, 69, ___? It is 70."
    keyed 70 passed untouched, because it carried five numbers.

    This closes that hole without reopening the old one, by asking a different question --
    not "is the answer present?" but "is the answer DECLARED?". Verified silent across 906
    renders of the current tree before being asserted; the one hit the first version
    produced was a worked example, now exempted above.
    """
    if answer is None or isinstance(answer, (list, dict, bool)):
        return None
    if _EXEMPLAR_PHRASE.search(stem):
        return None
    escaped = re.escape(str(answer).strip())
    for pattern in _ANSWER_DECLARATIONS:
        if re.search(pattern.replace("{a}", escaped), stem, re.I):
            return (
                f"the stem states the answer outright ({str(answer)!r}); the pupil reads it "
                f"rather than working it out"
            )
    return None


def _answer_leaks_into_stem(problem: Dict[str, Any]) -> Optional[str]:
    """
    Return a description of the leak, or None.

    A stem that contains its own answer is only a defect when the answer is
    thereby *uniquely* identifiable. Two families of item legitimately restate
    their answer and are deliberately not flagged:

      * comparison and ordering items, which name every candidate they ask about
        ("Which shape has more sides — a triangle or a rectangle?") — caught by
        requiring that exactly one option appear in the stem;
      * items whose task *is* to restate a value under an operation, where the
        answer coincides with an operand ("2 + 1 = 1 + ___" for commutativity,
        "2 + 0 = ___", "4 x 1 = ___") — caught by requiring that the answer be
        the *only* datum in the stem. An item with a second number is asking the
        student to combine them, however trivially; whether such degenerate
        operands are good pedagogy is a separate question from answer leakage,
        and conflating the two made this check fire on 3,702 samples, nearly all
        of them well-formed identity facts.

    What remains is the genuine defect: the stem presents exactly one value, that
    value is the answer, and the student need only copy it — "Jose has lunch at
    1:30. What time is that?", or "What fraction does 2/5 equal parts represent?".

    CLOSED 2026-08-28. The blind spot below was real: because the final test requires the
    answer to be the stem's ONLY numeric datum, a leak in a stem carrying any other number
    went uncaught. `_stem_declares_the_answer` is now a second, INDEPENDENT path that asks
    whether the stem states the answer rather than merely contains it, so the narrowness
    here can stay exactly as it is. Original note follows.

    KNOWN BLIND SPOT, verified 2026-08-26 by instrumenting the rendered path: because
    the final test requires the answer to be the stem's ONLY numeric datum, a leak in a
    stem that carries any other number is not caught. A planted stem reading
    "What number comes next when counting: 66, 67, 68, 69, ___? It is 70." with the
    answer keyed 70 passes this function untouched. That is the deliberate cost of not
    firing on 3,702 identity facts, but it is a hole, it is not covered by any other
    check, and closing it needs a discriminator between "the answer also appears as an
    operand" and "the answer is stated as the answer" — not a loosening of this test.
    The mutation `answer_leak_in_stem` pins only the narrow form this function claims.
    """
    answer = problem.get("correct_answer")
    if isinstance(answer, (list, tuple, dict, bool)) or answer is None:
        return None  # ordering/true-false/structured answers: nothing to give away

    # Path 2, independent of everything below: the stem DECLARES the answer. This does not
    # need the option analysis, because a stem that says "It is 70." gives the answer away
    # whether or not the options make it uniquely identifiable.
    declared = _stem_declares_the_answer(_normalize_stem(problem.get("question_text", "")), answer)
    if declared is not None:
        return declared

    fmt_data = problem.get("format_data") or {}
    options = fmt_data.get("mcq_options") or fmt_data.get("options")
    if not isinstance(options, list) or len(options) < 2:
        return None  # no distractors to compare against

    stem = _normalize_stem(problem.get("question_text", ""))
    if not stem:
        return None

    present = []
    correct_present = False
    for opt in options:
        if not isinstance(opt, dict):
            return None
        value = opt.get("value")
        if value is None:
            continue
        if _option_in_stem(value, stem):
            present.append(value)
            if opt.get("is_correct"):
                correct_present = True

    if not (correct_present and len(present) == 1):
        return None

    # Mirroring tasks are the one family where answer == given is the *correct*
    # mathematics rather than a leak: a symmetric figure's second half has, by
    # definition, the same number of squares as its first. Copying the value is
    # the skill being assessed, so these are exempt.
    if re.search(r"\bsymmetr(?:y|ic|ical)\b|\bline of symmetry\b|\bmirror\b", stem):
        return None

    # The answer is the stem's only datum → nothing to compute, just copy it.
    stem_values = set(re.findall(r"\d+(?::\d+|/\d+|\.\d+)?", stem))
    if stem_values and stem_values == {str(answer).strip().lower()}:
        return (
            f"the answer {answer!r} is the only value in the stem, so it can be copied "
            f"rather than derived"
        )
    return None


def score_problem_operands(problem: Dict[str, Any], axis_name: str) -> List[float]:
    """Score the complexity of whole numbers/fractions in problem.given_values."""
    from backend.app.practice_gen.generators.number_difficulty import score_candidate
    given = problem.get("given_values", {})
    correct = problem.get("correct_answer")
    scores = []
    
    # Identify maximum bound for whole numbers
    max_val = problem.get("difficulty_profile", {}).get(axis_name, 100)
    if not isinstance(max_val, (int, float)):
        max_val = 100

    # Collect numeric candidates
    candidates = []
    for k, v in given.items():
        if k in ("a", "b", "result", "numerator", "denominator", "value_g", "value_kg", "value_ml", "value_l"):
            if isinstance(v, (int, float)):
                candidates.append((v, "integer"))
            elif isinstance(v, tuple) and len(v) == 2:
                candidates.append((v, "fraction"))
    
    if isinstance(correct, bool):
        pass  # true_false formatter: boolean correct_answer is not a numeric operand
    elif isinstance(correct, (int, float)):
        candidates.append((correct, "integer"))
    elif isinstance(correct, tuple) and len(correct) == 2:
        candidates.append((correct, "fraction"))

    for val, t in candidates:
        try:
            scores.append(score_candidate(val, max_val, t))
        except Exception:
            # DISPOSITION: limitation -- an unscoreable candidate contributes no score,
            # so the monotonicity comparison runs on fewer points rather than on a wrong
            # one. Narrow, but it means a value NOTHING can score is invisible instead of
            # reported. Would close by recording the unscoreable candidate as a finding.
            pass
            
    return scores


def count_addition_carries(a: int, b: int) -> int:
    carries = 0
    carry = 0
    while a > 0 or b > 0:
        da = a % 10
        db = b % 10
        if da + db + carry >= 10:
            carries += 1
            carry = 1
        else:
            carry = 0
        a //= 10
        b //= 10
    return carries


def count_subtraction_borrows(a: int, b: int) -> int:
    borrows = 0
    borrow = 0
    while a > 0:
        da = a % 10
        db = b % 10 + borrow
        if da < db:
            borrows += 1
            borrow = 1
        else:
            borrow = 0
        a //= 10
        b //= 10
    return borrows


def verify_discrete_dimension(problem: Dict[str, Any], axis_name: str, option_val: Any, dna_name: str) -> bool:
    """Assert that the generated problem actually reflects the selected discrete option."""
    given = problem.get("given_values", {})
    if axis_name == "regrouping":
        a = given.get("a", 0)
        b = given.get("b", 0)
        # Not every DNA emits an "operation" key (e.g. subtraction.py doesn't) —
        # the DNA being tested is the ground truth for which arithmetic applies,
        # not a guessed default (defaulting to "add" silently ran addition-carry
        # logic against subtraction values and always failed).
        operation = given.get("operation") or ("subtract" if dna_name == "subtraction" else "add")
        if operation == "add":
            carries = count_addition_carries(a, b)
            if option_val == "none":
                return carries == 0
            elif option_val == "one_place":
                return carries == 1
            elif option_val == "two_places":
                return carries == 2
        elif operation == "subtract":
            borrows = count_subtraction_borrows(a, b)
            if option_val == "none":
                return borrows == 0
            elif option_val == "one_place":
                return borrows == 1
            elif option_val == "two_places":
                return borrows == 2
    elif axis_name in ("skip_interval", "step"):
        # Consecutive terms in sequence must match step/interval
        terms = given.get("sequence", [])
        if len(terms) >= 2:
            step = int(option_val)
            for i in range(len(terms) - 1):
                if abs(terms[i+1] - terms[i]) != step:
                    return False
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Executed-check instrumentation (doc_rem.md §3.5 drift tripwire).
#
# run_all.py cross-checks docs/pgen_contract.md's rule table against the set of
# checks that actually ran. For that comparison to mean anything, the executed
# set has to be *observed*, not asserted by the caller: an earlier version had
# run_all add "§1A".."§1E" to the executed set simply because the matrix exited
# 0, which made the comparison tautological — it could never detect a check
# whose loop body stopped running (an axis filter that matches nothing, a
# formatter list that comes back empty, a section commented out). Each check
# site below records its own id when it actually evaluates an assertion, so a
# silently-dead check now shows up as contract drift and fails the run.
#
# LAST_EXECUTED_CHECKS is populated by run_matrix_validation(); it is a module
# global because multiprocessing workers return their sets for the parent to
# union rather than sharing state.
LAST_EXECUTED_CHECKS: Set[str] = set()

# Every failure the last run_matrix_validation() observed, each its finding dict plus
# `node_id`. run_all classifies the matrix stage from these (owner ruling 27, H2): the
# `check` field is the assertion label, read as data rather than parsed back out of the
# printed `[dna / formatter] check (seed N)` line. Rebound, never mutated in place, at the
# start of every run.
LAST_FAILURES: List[Dict[str, Any]] = []

# The owed build for each CONTENT check family the matrix emits (owner ruling 52): every
# matrix finding is printed as lc + seed + owed build by `named_finding`, and run_all holds
# it to `validate_naming`'s rule. Keyed by FAMILY (`window_containment`, not
# `window_containment_0.5_range`), resolved through `_manifest.finding_key(family=True)`.
# `tests/unit/test_validate_naming.py` holds this table equal to the matrix's content
# families in both directions, so a new check family cannot ship without one.
OWED_BY_CHECK: Dict[str, str] = {
    "NODE_TO_DNA_presence": "map the lc to its DNA in NODE_TO_DNA",
    "import_dna": "make the DNA module import",
    "generate_scalar": "make the DNA generate at this difficulty scalar",
    "scalar_exactness_0.0": "map scalar 0.0 exactly to the competency's lower bound",
    "scalar_exactness_1.0": "map scalar 1.0 exactly to the competency's upper bound",
    "scalar_exactness_1.0_exceed": "keep scalar 1.0 inside the competency's upper bound",
    "window_containment": "keep every value at this scalar inside its window",
    "monotonicity": "make difficulty rise monotonically with the scalar",
    "value_containment": "keep generated values inside the competency's bounds",
    "value_reaches_max": "make scalar 1.0 reach the competency's stated range",
    "reach_generation": "make the DNA generate at scalar 1.0",
    "discrete_gen": "make every supported variant x formatter generate",
    "discrete_integrity": "give every supported variant x formatter a valid answer",
    "reverse_compatibility_check": "make an unsupported variant x formatter raise, never substitute",
    "reverse_compatibility_check_crash": "make an unsupported variant x formatter raise its named error",
    "reverse_curriculum_gate_check": "refuse a variant outside the lc's curriculum gate",
    "reverse_curriculum_gate_check_crash": "make the curriculum gate refuse with its named error",
    "pipeline_run": "make the pipeline run this lc and seed",
    "formatter_match": "serve the formatter that was requested",
    "question_text_presence": "give the item a question",
    "correct_answer_presence": "give the item a correct answer",
    "answer_key_integrity": "keep the answer key intact through formatting",
    "answer_key_recomputation": "make the keyed answer equal the recomputed answer",
    "degenerate_answer_key": "vary the keyed answer across the item family",
    "answer_leak_in_stem": "stop the stem giving away its own answer",
    "mcq_option_count": "offer the declared number of options",
    "mcq_option_uniqueness": "make every option distinct",
    "mcq_option_validity": "make every option a valid value of the answer's type",
    "mcq_correct_presence": "include the correct answer among the options",
    "mcq_correct_value_mismatch": "make the keyed option's value equal the answer",
    "visual_payload": "make the visual payload valid and agree with the answer",
    "visual_schema_integrity": "make the visual payload match its schema",
    "vocabulary_gating": "remove the NOT_YET_KNOWN vocabulary from the rendered text (Content Rule 1)",
    "concept_gating": "remove the concept past the lc's gate (Content Rule 1)",
    "interest_invariance_formatted": "keep the answer key invariant under the interest theme",
    "interest_theme_generation": "make the lc generate under this interest theme",
    "empty_execution_matrix": "give the lc at least one executable variant x formatter",
}


def named_finding(f: Dict[str, Any]) -> str:
    """One matrix finding as lc + seed + owed build (owner ruling 52)."""
    from backend.app.practice_gen.validation._manifest import finding_key

    family = finding_key(str(f.get("check")), family=True)
    owed = OWED_BY_CHECK.get(family or "", None)
    return (f"{f.get('node_id')}: [{f.get('dna')} / {f.get('formatter')}] {f.get('check')} "
            f"(seed {f.get('seed')}): {str(f.get('error'))[:300]}"
            + (f". Owed: {owed}." if owed else ""))


# node_id -> sorted list of §-refs that node actually exercised (written to the
# JSON report alongside the failures).
_EXECUTED_BY_NODE: Dict[str, List[str]] = {}



def reverse_excluded_values(dna_name: str, var_name: str, full_vals: Any, allowed_vals: Any,
                            node_id: str) -> Set[Any]:
    """
    The values of `var_name` §1C-reverse requests from one formatter as must-raise.

    A value the formatter's caps omit, EXCEPT a composite scope sentinel any of whose
    members the formatter shows (owner ruling 73): the orchestrator asks about a sentinel
    as its members and serves it narrowed to the supported ones (ruling 67), so requesting
    task_type='models_strategies' with cloze (caps: counting_up, putting_together) is a
    serve, not a substitution -- read literally it produced 32 false findings on 7
    addition lcs. A sentinel NONE of whose members the formatter shows is still excluded.
    ONE copy, read by the execution loop and by `expected_checks_for_node`'s prediction.
    """
    from backend.app.practice_gen.compatibility import node_grade_quarter
    grade, _ = node_grade_quarter(node_id)
    dna = load_dna(dna_name)
    allowed = {str(a) for a in allowed_vals}
    out: Set[Any] = set()
    for value in set(full_vals) - set(allowed_vals):
        members = dna.expand_scope(var_name, value, grade)
        if members is not None and {str(m) for m in members} & allowed:
            continue
        out.add(value)
    return out


def formatter_refused_at_node(dna_name: str, comp_bounds: dict, fmt: str, node_id: str) -> bool:
    """
    Does this node's competency bind a variant to values this formatter cannot render?

    AMENDED 2026-10-21 (owner ruling 70), with the orchestrator change that earns it
    (ruling 67). Two questions the orchestrator now asks, asked the same way here:
      * a composite SENTINEL bound ('models_strategies', 'days_and_months') is asked as
        the set of its members, read from the DNA's own `scope_members` table -- the one
        its resolution and the orchestrator read, so there is no second copy here. Compared
        literally it matched no formatter's caps, and this predicate called 26 routes
        refused that the orchestrator serves and advertises;
      * a formatter whose caps restrict an axis the competency leaves UNDECIDED, to values
        the curriculum has not reached at this node, is refused (mat_g1_mg_q4_4:
        time_reading's cloze/mcq draw only task_type='elapsed_time', gated to G2 Q4).
    `node_id` supplies the grade/quarter both need. NAMED LIMIT: caller-supplied (Lab)
    values are not modelled -- this reads the competency bounds only, as before.

    ANY, not ALL, since 2026-09-19 -- a formatter is refused only when it can render
    NONE of the values the bound names. The orchestrator narrows a list-valued bound to
    the formatter-supported subset before the DNA resolves it, so partial support is real
    support: the DNA cannot land on a value the formatter would have to draw and cannot.
    See the comment at the comparison for what that replaced and why, and note that a
    SCALAR bound behaves identically under both readings.

    The list branch was missing until 2026-08-26 -- the guard read
    `not isinstance(bound_val, list)` and so skipped every list-valued bound. 78 such
    bounds exist. mat_g3_na_q3_1 binds task_type to
    ['commutative','associative','distributive','zero_identity'] and array_grid_read
    supports none of them, so the orchestrator refuses the pair and it sits in
    _generated_formatter_exclusions.py -- yet §1C-coverage forward-tested it as "should
    succeed" and reported `empty_execution_matrix` against a formatter the node never
    offers. That false positive was carried as the tree's only live §1 defect.

    Module-level, and used by BOTH the execution path and `expected_checks_for_node`,
    because the first version was a closure duplicated by the applicability predictor --
    and §1H immediately caught the two disagreeing about §1C-reverse on this very node.
    Pairs refused here are covered by the reverse check ("must raise"), not the matrix.
    """
    restrictions = FORMATTER_VARIANT_SUPPORT.get(dna_name, {}).get(fmt)
    if not isinstance(restrictions, dict):
        return False
    from backend.app.practice_gen.compatibility import node_grade_quarter
    grade, quarter = node_grade_quarter(node_id)
    dna = load_dna(dna_name)
    for var_name, bound_val in (comp_bounds or {}).items():
        if var_name not in restrictions:
            continue
        allowed = {str(v) for v in restrictions[var_name]}
        members = dna.expand_scope(var_name, bound_val, grade)
        if members is not None:
            bound_val = members
        wanted = ({str(b) for b in bound_val}
                  if isinstance(bound_val, list) else {str(bound_val)})
        # AMENDED 2026-09-19, owner-approved, WITH the pipeline change that earns it.
        #
        # This read `if not wanted <= allowed` -- ALL, not ANY -- on the stated premise
        # that "the DNA picks one member per seed, so a formatter is eligible only if it
        # can render EVERY value the node might land on". That premise was TRUE when it
        # was written and is no longer: the orchestrator now narrows a list-valued bound
        # to the subset the chosen formatter supports before the DNA resolves it, and
        # `generate_context` preserves a narrowed subset instead of re-injecting the whole
        # bound over it. So the DNA can no longer land on a value this formatter cannot
        # render, and the set the formatter must cover is the INTERSECTION, not the bound.
        #
        # What this deliberately does NOT relax: a formatter that can render NONE of the
        # named values is still refused, which is the defect the ALL rule was built to
        # catch (mat_g3_na_q3_1 binds task_type to four properties `array_grid_read`
        # supports none of). A SCALAR bound is unchanged in every case -- a one-element
        # `wanted` is either inside `allowed` or disjoint from it, so the two readings
        # agree. Only a multi-value bound with partial support moves, and only to where
        # the pipeline already is.
        #
        # Measured on mat_g1_na_q1_0, whose LC names "counting up or down": under the old
        # reading, binding direction=['forward','backward'] refused emoji_pictorial and
        # took the obligation product 4269 -> 4267, deleting a route production serves
        # correctly. Under this reading the node keeps emoji (forward only) AND gains the
        # backward half its competency names.
        if not (wanted & allowed):
            return True
    for var_name, allowed_vals in restrictions.items():
        if var_name in (comp_bounds or {}):
            continue
        if (isinstance(allowed_vals, list) and allowed_vals
                and not any(is_variant_available_at(dna_name, var_name, str(v), grade, quarter)
                            for v in allowed_vals)):
            return True
    return False


def run_matrix_for_node(node_id: str, fail_fast: bool) -> Tuple[List[Dict[str, Any]], Set[str]]:
    failures = []
    executed: Set[str] = set()

    # Get mapped DNAs
    dna_names = get_node_dnas(node_id)
    if not dna_names:
        failures.append({
            "dna": "unknown",
            "formatter": "unknown",
            "check": "NODE_TO_DNA_presence",
            "seed": 0,
            "error": f"Node '{node_id}' has no entry in NODE_TO_DNA."
        })
        return failures, executed

    node_info = get_node_info(node_id)
    grade = node_info.get("grade", 1)
    quarter = node_info.get("quarter", 1)
    
    # ─── Load knowledge graph node for vocab gating
    from backend.app.practice_gen.registry import _KG_NODES
    node_kg = _KG_NODES.get(node_id, {})
    not_yet_known = node_kg.get("NOT_YET_KNOWN", [])
    # Merge introduces_vocab the same way cumulative_concepts merges
    # introduces_concepts below: a node's own newly-introduced compound
    # vocab (e.g. mat_g2_mg_q4_3's "straight line"/"curved line") must be
    # allowed to exempt its NOT_YET_KNOWN substring (bare "line", reserved
    # for the later G3 point/line/segment/ray node) -- otherwise no node
    # could ever use the exact vocabulary it exists to introduce.
    cumulative_vocab_list = node_kg.get("cumulative_vocab", []) + node_kg.get("introduces_vocab", [])
    cumulative_concepts = set(node_kg.get("cumulative_concepts", [])) | set(node_kg.get("introduces_concepts", []))

    for dna_name in dna_names:
        try:
            dna = load_dna(dna_name)
        except Exception as e:
            failures.append({
                "dna": dna_name,
                "formatter": "unknown",
                "check": "import_dna",
                "seed": 0,
                "error": f"Could not import DNA module for concept '{dna_name}': {e}"
            })
            if fail_fast:
                return failures, executed
            continue

        # A node's own DNA concept is available to itself the moment it's introduced —
        # mirrors validate_vocab.validate_concept_constraints's cumulative_concepts.add(ctx.dna_concept).
        dna_cumulative_concepts = cumulative_concepts | {dna_name}

        # Get continuous & discrete axes
        axes = get_axes_for_concept(dna_name)
        continuous_axes = [a for a in axes if a.get("dim_type") == "continuous"]
        discrete_axes = [a for a in axes if a.get("dim_type") == "discrete"]

        # ─── 1A & 1B: Scalar Boundaries & containment sweep
        for axis in continuous_axes:
            axis_name = axis["name"]
            
            # Resolve bounds
            comp_bounds = get_node_competency_bounds(node_id, dna_name)
            bounds = comp_bounds.get(axis_name)
            if bounds:
                min_val, max_val = bounds
            else:
                min_val = axis.get("default_min", 0.0 if axis_name == "number_difficulty" else 1)
                max_val = axis.get("default_max", 1.0 if axis_name == "number_difficulty" else 100)

            # Generate problems at {0.0, 0.25, 0.5, 0.75, 1.0}
            generations: Dict[float, List[Dict[str, Any]]] = {s: [] for s in [0.0, 0.25, 0.5, 0.75, 1.0]}
            
            # Generate 30 seeds for 0.0 and 1.0 (to satisfy 1A), and 20 seeds for 0.25, 0.5, 0.75
            for scalar in [0.0, 0.25, 0.5, 0.75, 1.0]:
                count = 30 if scalar in (0.0, 1.0) else 20
                for idx in range(count):
                    seed = int(100 + val_to_seed_offset(scalar) * 1000 + idx)
                    try:
                        p = run(node_id=node_id, difficulty_profile={axis_name: scalar}, seed=seed, forced_dna=dna_name)
                        generations[scalar].append(p)
                    except Exception as e:
                        if not _refused_by_schema(failures, dna_name, "unknown", seed, e):
                          failures.append({
                            "dna": dna_name,
                            "formatter": "unknown",
                            "check": f"generate_scalar_{scalar}",
                            "seed": seed,
                            "error": f"Failed to generate problem for axis '{axis_name}' at scalar {scalar}: {e}"
                        })
                        if fail_fast:
                            return failures, executed

            # --- 1A. Scalar boundary exactness ---
            expected_0_0 = get_expected_mapped_value(axis, 0.0, min_val, max_val)
            expected_1_0 = get_expected_mapped_value(axis, 1.0, min_val, max_val)

            # 1A - 0.0 ceiling assertion
            if axis_name != "number_difficulty":
                executed.add("§1A")
                observed_vals_0_0 = [g.get("difficulty_profile", {}).get(axis_name) for g in generations[0.0]]
                max_obs_0_0 = max(observed_vals_0_0) if observed_vals_0_0 else None
                if max_obs_0_0 != expected_0_0:
                    failures.append({
                        "dna": dna_name,
                        "formatter": "unknown",
                        "check": f"scalar_exactness_0.0_{axis_name}",
                        "seed": 100,
                        "error": f"At 0.0, governed parameter maximum observed value ({max_obs_0_0}) != minimum window ceiling ({expected_0_0})."
                    })
                    if fail_fast:
                        return failures, executed

                # 1A - 1.0 boundary assertion (no sample exceeds max_val)
                observed_vals_1_0 = [g.get("difficulty_profile", {}).get(axis_name) for g in generations[1.0]]
                max_obs_1_0 = max(observed_vals_1_0) if observed_vals_1_0 else None
                if max_obs_1_0 > max_val:
                    failures.append({
                        "dna": dna_name,
                        "formatter": "unknown",
                        "check": f"scalar_exactness_1.0_exceed_{axis_name}",
                        "seed": 200,
                        "error": f"At 1.0, sample maximum observed value ({max_obs_1_0}) exceeds competency maximum ({max_val}). Leaky window!"
                    })
                    if fail_fast:
                        return failures, executed

                if max_obs_1_0 != expected_1_0:
                    failures.append({
                        "dna": dna_name,
                        "formatter": "unknown",
                        "check": f"scalar_exactness_1.0_{axis_name}",
                        "seed": 200,
                        "error": f"At 1.0, governed parameter maximum observed value ({max_obs_1_0}) != maximum window ceiling ({expected_1_0})."
                    })
                    if fail_fast:
                        return failures, executed

            # --- 1B. Window containment sweep (containment & monotonicity) ---
            ceilings = []
            for scalar in [0.0, 0.25, 0.5, 0.75, 1.0]:
                expected_ceil = get_expected_mapped_value(axis, scalar, min_val, max_val)
                ceilings.append(expected_ceil)
                
                if axis_name != "number_difficulty":
                    executed.add("§1B")
                    for p in generations[scalar]:
                        val = p.get("difficulty_profile", {}).get(axis_name)
                        if val is not None and val > expected_ceil:
                            failures.append({
                                "dna": dna_name,
                                "formatter": "unknown",
                                "check": f"window_containment_{scalar}_{axis_name}",
                                "seed": p["seed"],
                                "error": f"Generated parameter {val} exceeds ceiling {expected_ceil} defined by scalar {scalar}."
                            })
                            if fail_fast:
                                return failures, executed

            # Monotonicity check
            for i in range(len(ceilings) - 1):
                if ceilings[i+1] < ceilings[i]:
                    failures.append({
                        "dna": dna_name,
                        "formatter": "unknown",
                        "check": f"monotonicity_{axis_name}",
                        "seed": 0,
                        "error": f"Monotonicity violation for axis '{axis_name}': ceiling at index {i+1} ({ceilings[i+1]}) < index {i} ({ceilings[i]})."
                    })
                    if fail_fast:
                        return failures, executed

            # --- 1A/1B. Generated-value containment (the actual leaky-window check) ---
            #
            # Everything above verifies the scalar -> parameter *mapping*: that the
            # difficulty_profile echoed back carries the right ceiling. It never
            # looked at the numbers the DNA actually produced, so a generator that
            # was handed max_sum=20 and then sampled sums up to 30 passed cleanly.
            # That is precisely the "classic leaky window" Phase 1 §1A names ("no
            # sample exceeds the competency maximum") and Phase 4's first planted
            # mutation targets — and it survived until this check existed.
            #
            # Scoped to scalar 1.0, matching §1A's wording exactly ("no sample
            # exceeds the competency maximum"). It deliberately does NOT assert
            # containment at lower scalars: a window ceiling below a task's
            # structural minimum is routine and legitimate (ordering three distinct
            # numbers needs values above a scalar-0.0 ceiling of 1), so asserting
            # there would flag correct generators rather than leaky ones.
            if axis_name in MAGNITUDE_CAP_AXES:
                # Containment runs FIRST, and unconditionally. It used to sit
                # below the `axis_name not in comp_bounds` guard that narrows
                # *reach*, so that one `continue` also switched off this check —
                # the §1B "no leaky windows" row — for every magnitude axis a
                # competency does not explicitly bind: 14 (node, dna, axis)
                # triples across 13 nodes, 11 of which then had no magnitude
                # containment coverage at all. Verified by inflating every
                # generated integer by 10 000: mat_g1_mg_q2_2 (bound) raised 110
                # value_containment failures, mat_g1_na_q1_5 and mat_g1_dp_q3_0
                # (unbound) raised none. Narrowing reach to competency-bound
                # axes is sound and is preserved below; narrowing containment
                # was never intended — "the DNA exceeded the ceiling it was
                # handed" is a defect whether that ceiling came from the
                # competency or from the axis catalog's default.
                for p in generations[1.0]:
                    cap = p.get("difficulty_profile", {}).get(axis_name)
                    if not isinstance(cap, (int, float)) or isinstance(cap, bool):
                        continue
                    for label, value in _numeric_payload_values(p):
                        if value > cap:
                            failures.append({
                                "dna": dna_name,
                                "formatter": p.get("format", "unknown"),
                                "check": f"value_containment_{axis_name}",
                                "seed": p.get("seed", 0),
                                "error": (
                                    f"Leaky window on axis '{axis_name}' at scalar 1.0: "
                                    f"{label}={value} exceeds the competency maximum {cap} the "
                                    f"DNA was given. Reproduce: node={node_id} dna={dna_name} "
                                    f"seed={p.get('seed')} profile={{'{axis_name}': 1.0}}."
                                ),
                            })
                            if fail_fast:
                                return failures, executed

                # §1A's other half: "at 1.0, at least one sample *reaches* the
                # competency maximum region". Without it a generator can sit far
                # below its own ceiling forever and still pass — e.g. a "sums up
                # to 1000" competency serving nothing above 46. That was the
                # single largest cluster of FAIL verdicts in the judgment
                # reviews (25 of 44 nodes), i.e. a machine-checkable rule that
                # had been left to human opinion.
                # Only assert reach where the node's *competency* states the
                # ceiling. With no bound the ceiling comes from the axis catalog's
                # default, which is a UI range rather than a curriculum claim:
                # mat_g1_na_q1_5 reads "ordinal numbers 1st ... up to 10th" but
                # binds no ordinal_range, so the default 100 would be asserted
                # against a competency that stops at 10. Asserting against a
                # default is the same mistake as sweeping one axis while another
                # sits at 0.5, and it produces failures no generator change can
                # honestly fix.
                if axis_name not in comp_bounds:
                    continue

                # A magnitude-cap axis sets the *ceiling*; `number_difficulty` is
                # the separate axis that decides where inside that ceiling values
                # are drawn. Sweeping only the cap axis therefore measures the
                # co-axis's 0.5 default — multiplication looked stuck at 30/100
                # until number_difficulty was raised too, at which point it
                # reached 90. Drive both to 1.0 so this asserts the generator's
                # true reach rather than a default's.
                reach_profile: Dict[str, Any] = {axis_name: 1.0, "number_difficulty": 1.0}
                reach_samples = []
                for idx in range(10):
                    seed = int(900 + idx)
                    try:
                        reach_samples.append(
                            run(node_id=node_id, difficulty_profile=reach_profile,
                                seed=seed, forced_dna=dna_name)
                        )
                    except Exception as exc:
                        if not _refused_by_schema(failures, dna_name, "unknown", seed, exc):
                          failures.append({
                            "dna": dna_name,
                            "formatter": "unknown",
                            "check": f"reach_generation_{axis_name}",
                            "seed": seed,
                            "error": f"Failed to generate at {reach_profile}: {exc}",
                        })
                        if fail_fast:
                            return failures, executed
                        break

                reach_floor = cap_reach_floor = None
                observed_peak = None
                for p in reach_samples:
                    cap = p.get("difficulty_profile", {}).get(axis_name)
                    if not isinstance(cap, (int, float)) or isinstance(cap, bool):
                        continue
                    executed.add("§1A-reach")
                    cap_reach_floor = cap * _REACH_FRACTION
                    reach_floor = cap
                    for _, value in _numeric_payload_values(p):
                        if observed_peak is None or value > observed_peak:
                            observed_peak = value
                if (
                    cap_reach_floor is not None
                    and observed_peak is not None
                    and observed_peak < cap_reach_floor
                ):
                    failures.append({
                        "dna": dna_name,
                        "formatter": "unknown",
                        "check": f"value_reaches_max_{axis_name}",
                        "seed": 200,
                        "error": (
                            f"Ceiling never approached on axis '{axis_name}': at scalar 1.0 the "
                            f"largest value generated across {len(reach_samples)} samples was "
                            f"{observed_peak}, below {_REACH_FRACTION:.0%} of the competency "
                            f"maximum {reach_floor}. The competency's stated range is not being "
                            f"exercised. Reproduce: node={node_id} dna={dna_name} "
                            f"profile={{'{axis_name}': 1.0}}."
                        ),
                    })
                    if fail_fast:
                        return failures, executed

        # ─── 1B Discrete dimensions check
        comp_bounds = get_node_competency_bounds(node_id, dna_name)
        for axis in discrete_axes:
            axis_name = axis["name"]
            raw_options = [opt["value"] for opt in axis.get("options", [])]
            options = []
            for opt_val in raw_options:
                if axis_name in comp_bounds:
                    bound_val = comp_bounds[axis_name]
                    if axis_name == "regrouping":
                        if bound_val is False and opt_val not in ("none", False):
                            continue
                        if bound_val is True and opt_val not in ("ones", True, "one_place"):
                            continue
                    else:
                        if isinstance(bound_val, list):
                            if opt_val not in bound_val:
                                continue
                        else:
                            if opt_val != bound_val:
                                continue
                options.append(opt_val)

            for opt_val in options:
                # Generate problems enforcing this option value
                for idx in range(10):
                    seed = int(300 + idx)
                    try:
                        p = run(node_id=node_id, difficulty_profile={axis_name: opt_val}, seed=seed, forced_dna=dna_name)
                        if not verify_discrete_dimension(p, axis_name, opt_val, dna_name):
                            failures.append({
                                "dna": dna_name,
                                "formatter": p["format"],
                                "check": f"discrete_integrity_{axis_name}_{opt_val}",
                                "seed": seed,
                                "error": f"Generated problem does not reflect discrete option '{opt_val}' (values: {p.get('given_values')})."
                            })
                            if fail_fast:
                                return failures, executed
                    except RuntimeError as e:
                        # Infeasible combination (e.g. regrouping=two_places but max_sum=20) —
                        # this is expected for constrained nodes, not a harness failure.
                        # DISPOSITION: limitation -- infeasibility is inferred from the
                        # EXCEPTION TYPE, so a RuntimeError raised for any other reason is
                        # read as 'legitimately infeasible' and the discrete value goes
                        # unchecked. `discrete_integrity` and `discrete_gen` are both in
                        # UNPROVEN_ASSERTIONS, which is the same gap from the other side.
                        # Would close by having the generator raise a distinguishable
                        # Infeasible error rather than a bare RuntimeError.
                        pass
                    except Exception as e:
                        if not _refused_by_schema(failures, dna_name, "unknown", seed, e):
                          failures.append({
                            "dna": dna_name,
                            "formatter": "unknown",
                            "check": f"discrete_gen_{axis_name}_{opt_val}",
                            "seed": seed,
                            "error": f"Failed to generate discrete problem for '{axis_name}' = '{opt_val}': {e}"
                        })
                        if fail_fast:
                            return failures, executed

        # ─── 1C. Variant × formatter execution matrix
        # Use COMPATIBILITY[dna_name] — the same set the orchestrator and serving path use.
        # dna.compatible_formatters can be a broader/stale list.
        from backend.app.practice_gen.compatibility import COMPATIBILITY, FORMATTER_NUMERIC_LIMITS
        formatters = COMPATIBILITY.get(dna_name, [])
        # Filter formatters by the node's maximum value vs. formatter limits (matching orchestrator logic).
        # comp_bounds can be empty for nodes relying purely on axis-scalar defaults — that must not
        # silently disable the filter (default=0 lets an incompatible >100 emoji_pictorial through).
        # Fall back to this DNA's own param_bounds ceiling for the grade, mirroring orchestrator.py.
        node_max_value = max(
            (b[1] for b in comp_bounds.values() if isinstance(b, tuple) and len(b) == 2),
            default=0,
        )
        if node_max_value <= 0:
            grade_bounds = dna.param_bounds.get(f"g{grade}", {})
            node_max_value = max(
                (b[1] for b in grade_bounds.values() if isinstance(b, tuple) and len(b) == 2),
                default=0,
            )
        formatters = [
            fmt for fmt in formatters
            if FORMATTER_NUMERIC_LIMITS.get(fmt, {}).get("max_val", float("inf")) >= node_max_value
        ]

        # A formatter that explicitly restricts a variant this node's competency
        # binds to an unsupported value is not available for this node — the
        # serving path rejects that DNA/formatter pair (see orchestrator's
        # explicitly_restricted check), so forward-testing it as "should succeed"
        # asserts the opposite of the contract. Example: patterns bound to
        # ask_type="identify_valid" cannot route to the pattern_sequence visual,
        # which restricts ask_type to next/missing. Such pairs are covered by the
        # reverse check ("must raise"), not by the execution matrix.
        available_formatters = [
            f for f in formatters
            if not formatter_refused_at_node(dna_name, comp_bounds, f, node_id)
        ]
        formatters = available_formatters
        for formatter in formatters:
            supported_variants = get_supported_variants(dna_name, formatter)
            combinations = get_variant_combinations(supported_variants)

            # Curriculum-gated (var_name, opt_val) pairs excluded at this node's
            # grade/quarter (e.g. missing_number operation=multiplication before G3).
            # These are the Lab UI's real availability rules (is_variant_available_at)
            # — combos it filters out. They must not be forward-tested as "should
            # succeed"; they belong in the reverse check ("must raise").
            curriculum_excluded: Set[Tuple[str, Any]] = set()
            for var_name, opt_vals in supported_variants.items():
                for opt_val in opt_vals:
                    if not is_variant_available_at(dna_name, var_name, opt_val, grade, quarter):
                        curriculum_excluded.add((var_name, opt_val))

            # Two situations legitimately leave a variant axis with nothing for the
            # caller to select, and both must remove that axis from the combination
            # space rather than annihilating every combination:
            #
            #  1. The competency binds a *synthesized scope* that is not a
            #     Lab-selectable option — patterns' pattern_type="increasing_or_decreasing",
            #     counting's skip_interval="by_1". The registry applies these
            #     internally; the serving path never passes them in a difficulty
            #     profile, so neither may the harness (doing so makes the
            #     orchestrator reject the DNA outright).
            #  2. Every option of the variant is curriculum-gated out at this
            #     node's grade/quarter, so the Lab offers the axis no values at all.
            #
            # Intersecting either case against the option list matched nothing and
            # silently emptied the whole execution matrix for 22 of 151 nodes — all
            # of which still reported PASS, because "no failures" was being read as
            # "verified" (Phase 1: "Any skipped combination is a failure").
            # Competency bounds and the compatibility table disagree on scalar type
            # for some axes — registry.py binds missing_number's `tables` as ints
            # [2,3,4,5,10] while VARIANTS_BY_DNA declares them as strings
            # ['2','3','4','5','10']. Comparing those directly makes every option
            # look out-of-bounds and emptied the matrix for 2 nodes. Matching on the
            # string form restores the check's intent ("is this Lab option inside the
            # competency's allowed set?") without loosening it; the underlying type
            # drift is flagged in IMPLEMENTATION_STATUS.md.
            def _matches(opt_val: Any, bound_val: Any) -> bool:
                if isinstance(bound_val, list):
                    return str(opt_val) in {str(b) for b in bound_val}
                return str(opt_val) == str(bound_val)

            omitted_axes: Dict[str, str] = {}
            for var_name, opt_vals in supported_variants.items():
                if all((var_name, v) in curriculum_excluded for v in opt_vals):
                    omitted_axes[var_name] = "every option curriculum-gated at this grade/quarter"
            for var_name, bound_val in comp_bounds.items():
                if var_name not in supported_variants or var_name == "regrouping":
                    continue
                if isinstance(bound_val, list):
                    continue
                if not any(_matches(v, bound_val) for v in supported_variants[var_name]):
                    omitted_axes[var_name] = f"competency binds synthesized scope {bound_val!r}"

            # Filter combinations by competency bounds and curriculum grade/quarter gates
            filtered_combinations = []
            for assignment in combinations:
                allowed = True
                for var_name, opt_val in assignment.items():
                    if var_name in omitted_axes:
                        continue  # dropped below; the registry governs this axis
                    if (var_name, opt_val) in curriculum_excluded:
                        allowed = False
                        break
                    if var_name in comp_bounds:
                        bound_val = comp_bounds[var_name]
                        if var_name == "regrouping":
                            if bound_val is False and opt_val not in ("none", False):
                                allowed = False
                                break
                            if bound_val is True and opt_val not in ("ones", True, "one_place"):
                                allowed = False
                                break
                        elif not _matches(opt_val, bound_val):
                            allowed = False
                            break
                if allowed:
                    filtered_combinations.append(
                        {k: v for k, v in assignment.items() if k not in omitted_axes}
                    )

            # Dropping an axis collapses several assignments onto the same reduced
            # one, so dedupe rather than re-running an identical assignment N times.
            combinations = []
            for a in filtered_combinations:
                if a not in combinations:
                    combinations.append(a)

            executed.add("§1C-coverage")
            if not combinations:
                failures.append({
                    "dna": dna_name,
                    "formatter": formatter,
                    "check": "empty_execution_matrix",
                    "seed": 0,
                    "error": (
                        f"No variant combination survives filtering for node '{node_id}', DNA "
                        f"'{dna_name}', formatter '{formatter}' — the execution matrix would be "
                        f"skipped entirely and the node would report PASS without generating a "
                        f"single problem. comp_bounds={comp_bounds}, "
                        f"supported_variants={supported_variants}, "
                        f"curriculum_excluded={sorted(curriculum_excluded)}, "
                        f"omitted_axes={omitted_axes}."
                    ),
                })
                if fail_fast:
                    return failures, executed

            # §1I accumulates across every variant combination for this (dna, formatter)
            # pair rather than judging one combination's 5 seeds. Five samples all landing
            # the same way happens 6.25% of the time on a fair coin -- across 151 nodes
            # that is a false-failure generator. Pooling the combinations makes the
            # evidence strong enough to act on.
            fmt_bool_answers: List[Any] = []
            for assignment in combinations:
                generations_1c = []
                # 1C - Run pipeline over 5 seeds
                for seed in [42, 43, 44, 45, 46]:
                    try:
                        p = run(node_id=node_id, formatter=formatter, difficulty_profile=assignment, seed=seed, forced_dna=dna_name)
                        generations_1c.append(p)
                        executed.add("§1C")

                        # Assertions on FormattedProblem
                        # Correct formatter used. For visual formatters the `format` field encodes
                        # "{interaction_mode}_{answer_collection}" — e.g. "read_mcq" for emoji_pictorial.
                        # Verify via FORMATTER_ROUTES, not by comparing with formatter name directly.
                        from backend.app.practice_gen.adapter import FORMATTER_ROUTES
                        route_kwargs = FORMATTER_ROUTES.get(formatter, (None, None, {}))[2]
                        if "interaction_mode" in route_kwargs or "answer_collection" in route_kwargs:
                            expected_fmt = f"{route_kwargs.get('interaction_mode', '')}_{route_kwargs.get('answer_collection', '')}"
                        else:
                            expected_fmt = route_kwargs.get("format_name", formatter)
                        if p["format"] != expected_fmt:
                            failures.append({
                                "dna": dna_name,
                                "formatter": formatter,
                                "check": "formatter_match",
                                "seed": seed,
                                "error": f"Silent rerouting detected: expected format '{expected_fmt}' but got '{p['format']}'"
                            })
                            
                        # question_text non-empty
                        if not p.get("question_text"):
                            failures.append({
                                "dna": dna_name,
                                "formatter": formatter,
                                "check": "question_text_presence",
                                "seed": seed,
                                "error": "Question text is empty."
                            })
                            
                        # correct_answer non-null
                        if p.get("correct_answer") is None:
                            failures.append({
                                "dna": dna_name,
                                "formatter": formatter,
                                "check": "correct_answer_presence",
                                "seed": seed,
                                "error": "Correct answer is missing/null."
                            })
                            
                        # MCQ assertions — visual formatters store options under mcq_options
                        if p["format"] == "mcq" or p.get("answer_collection") == "mcq":
                            fmt_data = p.get("format_data", {})
                            options = fmt_data.get("options", []) or fmt_data.get("mcq_options", [])
                            # Expected option count (normally 4)
                            if len(options) != 4:
                                failures.append({
                                    "dna": dna_name,
                                    "formatter": formatter,
                                    "check": "mcq_option_count",
                                    "seed": seed,
                                    "error": f"MCQ option count = {len(options)} (expected 4)."
                                })
                            # Correct answer present
                            correct_present = any(opt.get("is_correct") for opt in options)
                            if not correct_present:
                                failures.append({
                                    "dna": dna_name,
                                    "formatter": formatter,
                                    "check": "mcq_correct_presence",
                                    "seed": seed,
                                    "error": "Correct answer not flagged/present among options."
                                })
                            # The option flagged is_correct must actually carry the served
                            # correct_answer's value — not just *some* flagged option (a
                            # formatter can corrupt which value is marked correct while
                            # leaving correct_answer/is_correct-presence untouched).
                            elif not isinstance(p.get("correct_answer"), bool):
                                flagged_value = next(opt.get("value") for opt in options if opt.get("is_correct"))
                                served = p.get("correct_answer")
                                if isinstance(served, str) and len(served) == 1 and served.isalpha():
                                    matched = [o for o in options if o.get("key") == served]
                                    served_value = matched[0].get("value") if matched else served
                                else:
                                    served_value = served
                                if str(flagged_value) != str(served_value):
                                    failures.append({
                                        "dna": dna_name,
                                        "formatter": formatter,
                                        "check": "mcq_correct_value_mismatch",
                                        "seed": seed,
                                        "error": f"Option flagged is_correct has value {flagged_value!r}, but served correct_answer resolves to {served_value!r}."
                                    })
                            # Options mutually distinct
                            option_vals = [str(opt.get("value")) for opt in options]
                            if len(set(option_vals)) != len(option_vals):
                                failures.append({
                                    "dna": dna_name,
                                    "formatter": formatter,
                                    "check": "mcq_option_uniqueness",
                                    "seed": seed,
                                    "error": f"MCQ options contain duplicate values: {option_vals}."
                                })
                            # No option is empty/null/undefined
                            for opt in options:
                                if opt.get("value") in (None, "", "None", "null", "undefined"):
                                    failures.append({
                                        "dna": dna_name,
                                        "formatter": formatter,
                                        "check": "mcq_option_validity",
                                        "seed": seed,
                                        "error": f"MCQ option value is invalid: {opt.get('value')}."
                                    })
                                    
                        # Visual validation.
                        #
                        # NOTE: §4 is registered as "response schema validation" but is
                        # recorded only here, under `is_visual` — so it covers the visual
                        # payload on the 67 of 151 nodes that render one, and nothing
                        # else. The non-visual response shape is held by the Pydantic
                        # model at runtime, not by this stage. Named because a check
                        # described as broader than it is stops the next agent looking.
                        #
                        # §4 IS THE ADAPTER'S RUNTIME GATE (owner ruling 65, 2026-10-21).
                        # `adapter.apply_formatter` validates every served visual payload with
                        # VisualSchemaRegistry.validate, which raises the named
                        # VisualSchemaViolation; `_refused_by_schema` reports that refusal as
                        # `visual_schema_integrity` at every generation site of this matrix.
                        # The second layer that re-validated `p` here is RETIRED: measured over
                        # all 7,285 validate_slots.paths() renders, every served problem passes
                        # the gate exactly once and 0 of 2,428 visual payloads change after it,
                        # so a re-check of `p` could never fire. A visual problem that reached
                        # here passed the gate, which is what executing §4 means.
                        # NAMED LIMIT: the intro surface's payloads (891 at seeds 7/21/42, 29
                        # visual types) are never schema-validated; App.jsx draws them with its
                        # own inline renderer (H-08, owner ruling 64).
                        if p.get("is_visual"):
                            executed.add("§4")

                        # --- 1E. Answer-key integrity (formula checks) ---
                        if dna.dna_type == "formula" and dna.answer_formula:
                            executed.add("§1E")
                            served = p["correct_answer"]
                            if isinstance(served, list):
                                # "ordering"-family formatters answer a different question
                                # ("sort these numbers") than the DNA's answer_formula ("compute
                                # the next number") — the two are not comparable. Instead verify
                                # the served list is the correctly-sorted permutation of what was shown.
                                fmt_data = p.get("format_data", {})
                                items = fmt_data.get("items")
                                direction = fmt_data.get("direction", "ascending")
                                if items is not None:
                                    expected_order = sorted(items, reverse=(direction == "descending"))
                                    if sorted(served, key=str) != sorted(items, key=str):
                                        failures.append({
                                            "dna": dna_name,
                                            "formatter": formatter,
                                            "check": "answer_key_integrity",
                                            "seed": seed,
                                            "error": f"Ordering answer-key corruption: served {served} is not a permutation of shown items {items}."
                                        })
                                    elif served != expected_order:
                                        failures.append({
                                            "dna": dna_name,
                                            "formatter": formatter,
                                            "check": "answer_key_integrity",
                                            "seed": seed,
                                            "error": f"Ordering answer-key corruption: served {served} != correctly-sorted {expected_order} (direction={direction})."
                                        })
                                continue

                            # Recompute the answer from given_values + answer_formula
                            from backend.app.practice_gen.validation.validate_dna import _eval_formula
                            try:
                                import sympy as sp
                                try:
                                    expr = sp.sympify(dna.answer_formula)
                                    formula_vars = {str(s) for s in expr.free_symbols}
                                except Exception:
                                    import re
                                    formula_vars = set(re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', dna.answer_formula or ""))
                                
                                # First, unpack the served correct_answer so that it is always numeric/flat
                                fmt_data = p.get("format_data", {})
                                unpacked_served = served
                                if isinstance(unpacked_served, str) and len(unpacked_served) == 1 and unpacked_served.isalpha():
                                    # MCQ key — find the actual numeric value from options/mcq_options
                                    opts = fmt_data.get("options", []) or fmt_data.get("mcq_options", [])
                                    matched = [o for o in opts if o.get("key") == unpacked_served]
                                    if matched:
                                        unpacked_served = matched[0]["value"]
                                elif isinstance(unpacked_served, dict):
                                    # error_detect / complex answer format — compare correct_value if present
                                    unpacked_served = unpacked_served.get("correct_value", None)
                                
                                missing_vars = [v for v in formula_vars if v not in p.get("given_values", {})]
                                # WHY THIS BRANCH IS NARROW (fixed 2026-09-16)
                                # ---------------------------------------------
                                # It used to be `if missing_vars: recomputed = unpacked_served`
                                # — i.e. when an input the formula needs was absent, the check
                                # TRUSTED the served key. That is a no-op in precisely this
                                # gate's motivating case, and it was measured, not reasoned:
                                # `answer_recomputation_input_missing` plants exactly this
                                # (pops operand `a` out of a served mcq) and SURVIVED the full
                                # corpus on 2026-09-16 — the validator exited 0 with the bug
                                # planted, so `answer_key_recomputation` was unproven while
                                # reading as covered.
                                #
                                # An absent input is legitimate in exactly two shapes:
                                #   * the item BLANKED it on purpose — a fill-in-the-blank whose
                                #     missing variable is the one the DNA declares as
                                #     `blank_target`; and
                                #   * a boolean `true_false` item, which serves a verdict rather
                                #     than a value and is already exempted from numeric
                                #     integrity a few lines below.
                                # Anything else means the served answer cannot be independently
                                # recomputed from what the student was actually given, which is
                                # a finding, not a reason to skip.
                                #
                                # Measured cost of the narrowing over all 151 nodes before
                                # landing it (Mandate 5 — prove a gate at a clean baseline):
                                # the skip fired 818 times across 8 nodes; 808 were a missing
                                # var identical to the declared `blank_target`, and the other 10
                                # were one node/DNA/formatter (mat_g2_na_q3_8 / division /
                                # true_false, 5 seeds x 2 assignments) already covered by the
                                # boolean exemption. So this costs ZERO new findings today and
                                # the gate stops being blind.
                                _gv = p.get("given_values", {})
                                _blanked_on_purpose = (
                                    len(missing_vars) == 1
                                    and missing_vars[0] == _gv.get("blank_target")
                                )
                                _boolean_verdict = isinstance(p.get("correct_answer"), bool)
                                if missing_vars and (_blanked_on_purpose or _boolean_verdict):
                                    recomputed = unpacked_served
                                elif missing_vars:
                                    failures.append({
                                        "dna": dna_name,
                                        "formatter": formatter,
                                        "check": "answer_key_recomputation",
                                        "seed": seed,
                                        "error": (
                                            f"Could not recompute answer using formula "
                                            f"'{dna.answer_formula}': given_values omits "
                                            f"{missing_vars}, and the item does not declare "
                                            f"{'/'.join(missing_vars)} as its blank_target "
                                            f"(blank_target={_gv.get('blank_target')!r}). The "
                                            f"served key cannot be independently recomputed from "
                                            f"what the student was given."
                                        ),
                                    })
                                    continue
                                else:
                                    recomputed = _eval_formula(dna.answer_formula, p.get("given_values", {}))

                                # fractions' add/subtract/add_subtract operations store operand A
                                # alone under given_values["numerator"]/["denominator"] (fractions.py
                                # generate_params: "numerator": num, i.e. a_num, not the combined
                                # result) -- the DNA's single shared answer_formula
                                # ("numerator / denominator") can only ever express operand A for
                                # these operations, never the sum/difference actually served.
                                # Recompute the real result independently from a_num/b_num instead
                                # of trusting a formula that structurally cannot apply here.
                                gv = p.get("given_values", {})
                                if dna_name == "fractions" and gv.get("operation") in ("add", "subtract", "add_subtract"):
                                    a_num, a_den, b_num = gv.get("a_num"), gv.get("a_den"), gv.get("b_num")
                                    if a_num is not None and a_den is not None and b_num is not None:
                                        result_num = (a_num - b_num) if gv["operation"] == "subtract" else (a_num + b_num)
                                        recomputed = f"{result_num}/{a_den}"
                                elif dna_name == "fractions" and gv.get("operation") == "compare":
                                    # "compare" serves a symbol (">"/"<"/"=") as correct_answer,
                                    # not the raw numerator/denominator value the shared
                                    # answer_formula computes -- independently recompute the
                                    # comparison itself from a_num/a_den vs b_num/b_den.
                                    a_num, a_den = gv.get("a_num"), gv.get("a_den")
                                    b_num, b_den = gv.get("b_num"), gv.get("b_den")
                                    if None not in (a_num, a_den, b_num, b_den):
                                        av, bv = a_num / a_den, b_num / b_den
                                        recomputed = "=" if av == bv else (">" if av > bv else "<")

                                served = unpacked_served
                                if isinstance(p.get("correct_answer"), bool):
                                    # true_false — skip numeric integrity check
                                    recomputed = served
                                # Some formatters query a different property than the DNA's raw answer_formula:
                                # 1. "ordering" family formatters sort list items.
                                # 2. "array_grid" family when used on division asks for the total grid area (dividend), not the quotient.
                                # 3. "number_line" family when used on rounding asks for the point position, not the rounded value.
                                is_semantic_bypass = (
                                    "ordering" in formatter or
                                    ("array_grid" in formatter and dna_name == "division") or
                                    ("number_line" in formatter and dna_name == "rounding") or
                                    ("fraction" in formatter and dna_name == "fractions")
                                )
                                if is_semantic_bypass:
                                    continue

                                # _eval_formula (validate_dna.py) evaluates "numerator /
                                # denominator" with Python's native `/`, a true-division float --
                                # exact for a power-of-2 denominator (1/8 == 0.125) but not for
                                # any other (1/3 == 0.3333333333333333, off from the exact
                                # rational by ~1e-17). validate_math_answer then parses that
                                # imprecise float as a sympy Float and the served "1/3" as an
                                # exact Rational, so their difference never simplifies to exactly
                                # 0 -- a false answer-key failure on a genuinely correct served
                                # answer (mat_g2_na_q4_0/_1/_2, seed 42). Ground Rule 3 forbids
                                # skipping the check for this; instead, fall back to
                                # validate_dna._are_values_equal, which already exists to compare
                                # a numeric/fraction-string value against another with tolerance
                                # (the identical fix already applied once for "0.5" vs "1/2" --
                                # HARDENING_EVIDENCE.md Ground Rule 2, item 3). A genuine
                                # answer-key corruption (wrong numerator, wrong operation) is
                                # still caught: the two values are not numerically close.
                                if not validate_math_answer(recomputed, served) and not _are_values_equal(recomputed, served):
                                    failures.append({
                                        "dna": dna_name,
                                        "formatter": formatter,
                                        "check": "answer_key_integrity",
                                        "seed": seed,
                                        "error": f"Answer-key corruption: recomputed '{recomputed}' != served '{served}'."
                                    })
                            except Exception as exc:
                                failures.append({
                                    "dna": dna_name,
                                    "formatter": formatter,
                                    "check": "answer_key_recomputation",
                                    "seed": seed,
                                    "error": f"Could not recompute answer using formula '{dna.answer_formula}': {exc}"
                                })

                    except Exception as e:
                        if not _refused_by_schema(failures, dna_name, formatter, seed, e):
                          failures.append({
                            "dna": dna_name,
                            "formatter": formatter,
                            "check": "pipeline_run",
                            "seed": seed,
                            "error": f"Pipeline run crashed for variants {assignment}: {e}"
                        })
                        if fail_fast:
                            return failures, executed

                # --- 1E. Interest-theme invariance (formatted output) ---
                if generations_1c and dna.dna_type in ("formula", "algorithmic") and dna.requires_context:
                    executed.add("§1E")
                    # Take the first clean generation
                    ref_p = generations_1c[0]
                    ref_ans = ref_p["correct_answer"]
                    # Generate with other interest themes
                    for theme in ("animals", "sports", "food"):
                        try:
                            theme_p = run(node_id=node_id, formatter=formatter, difficulty_profile=assignment, seed=ref_p["seed"], student_interest=theme, forced_dna=dna_name)
                            if not validate_math_answer(ref_ans, theme_p["correct_answer"]):
                                failures.append({
                                    "dna": dna_name,
                                    "formatter": formatter,
                                    "check": "interest_invariance_formatted",
                                    "seed": ref_p["seed"],
                                    "error": f"Interest invariance violation: correct answer changed from '{ref_ans}' to '{theme_p['correct_answer']}' under theme '{theme}'."
                                })
                        except Exception as e:
                            if not _refused_by_schema(failures, dna_name, formatter, ref_p["seed"], e):
                              failures.append({
                                "dna": dna_name,
                                "formatter": formatter,
                                "check": "interest_theme_generation",
                                "seed": ref_p["seed"],
                                "error": f"Failed to generate problem with theme '{theme}': {e}"
                            })

                fmt_bool_answers.extend(
                    p.get("correct_answer") for p in generations_1c
                    if isinstance(p.get("correct_answer"), bool)
                )

                # --- 1F. Answer-leak lint (the stem may not give away its own answer) ---
                #
                # Blind reviewers kept flagging self-answering items by eye —
                # "Maria wakes up at 11:00. What time is that?" with 11:00 among
                # the options, or "What fraction does 1/8 equal parts represent?"
                # answered 1/8. A student scores those without doing the skill,
                # so the item measures nothing. This is mechanical, so it belongs
                # in the harness rather than in a reviewer's judgment.
                for p in generations_1c:
                    executed.add("§1F")
                    leak = _answer_leaks_into_stem(p)
                    if leak is not None:
                        failures.append({
                            "dna": dna_name,
                            "formatter": formatter,
                            "check": "answer_leak_in_stem",
                            "seed": p["seed"],
                            "error": (
                                f"Question stem gives away its own answer: {leak}. A student can "
                                f"answer without exercising the competency. question_text="
                                f"{p.get('question_text','')!r}, correct_answer="
                                f"{p.get('correct_answer')!r}."
                            ),
                        })
                        if fail_fast:
                            return failures, executed

                # --- 1G. Visual payload sanity (the picture must be real and consistent) ---
                #
                # See _visual_payload_defects: every other stage reads text, so a
                # visual_params payload was unchecked entirely. Invalid banknotes and
                # zero-row grids both shipped through that gap.
                for p in generations_1c:
                    executed.add("§1G")
                    for defect in _visual_payload_defects(p):
                        failures.append({
                            "dna": dna_name,
                            "formatter": formatter,
                            "check": "visual_payload",
                            "seed": p["seed"],
                            "error": (
                                f"{defect}. question_text={p.get('question_text','')!r}, "
                                f"correct_answer={p.get('correct_answer')!r}, "
                                f"visual_type={p.get('visual_type')!r}."
                            ),
                        })
                        if fail_fast:
                            return failures, executed

                # --- 1D. Vocabulary & Concept Gating on FORMATTED output ---
                for p in generations_1c:
                    executed.add("§1D")
                    # Formatted text block
                    text_blocks = [p["question_text"]] + p.get("hints", [])
                    # MCQ options
                    if p["format"] == "mcq" or p.get("answer_collection") == "mcq":
                        for opt in p.get("format_data", {}).get("options", []):
                            text_blocks.append(str(opt.get("value", "")))
                    combined_text = " ".join(text_blocks)

                    # Check forbidden terms, each with the forms that name the same concept.
                    # The SAME table validate_vocab reads -- a second copy of the forms
                    # would be a rule that drifts (memory: duplicated rule copies disagree).
                    for term in (f for t in not_yet_known
                                 for f in (t,) + NOT_YET_KNOWN_FORMS.get(t, ())):
                        if _text_contains_term(combined_text, term):
                            # Exempt: term only appears as sub-token of a known compound
                            # (e.g. "line" in "number line" when "number line" is cumulative_vocab)
                            t_lower = term.lower()
                            containing_knowns = [
                                k for k in cumulative_vocab_list
                                if t_lower in k.lower() and k.lower() != t_lower
                            ]
                            if containing_knowns:
                                modified = combined_text.lower()
                                import re as _re
                                for kc in containing_knowns:
                                    modified = modified.replace(kc.lower(), " __KNOWN__ ")
                                # Same matcher as the test above (owner ruling 68), so an
                                # inflected standalone use is not taken for the compound.
                                if not _text_contains_term(modified, t_lower):
                                    continue  # only appeared inside known compound
                            failures.append({
                                "dna": dna_name,
                                "formatter": formatter,
                                "check": "vocabulary_gating",
                                "seed": p["seed"],
                                "error": f"[NOT_YET_KNOWN] Forbidden term '{term}' found in formatted problem output: \"{combined_text[:120]}...\""
                            })

                    # Check concept constraints
                    forbidden_labels = {
                        ep.label for ep in dna.error_patterns
                        if ep.required_concept not in dna_cumulative_concepts
                    }
                    if forbidden_labels:
                        dist_prov = p.get("distractors_provenance", {}) or {}
                        for d, source in dist_prov.items():
                            if source in forbidden_labels:
                                failures.append({
                                    "dna": dna_name,
                                    "formatter": formatter,
                                    "check": "concept_gating",
                                    "seed": p["seed"],
                                    "error": f"[CONCEPT_GATE] Distractor value {d} from ErrorPattern '{source}' leaked into output."
                                })

            # --- 1I. Degenerate answer key (a true/false family may not be all one way) ---
            #
            # Measured 2026-08-26 on mat_g3_na_q3_1: every one of 180 sampled items across
            # the commutative, associative and distributive task types was keyed True. A
            # pupil answering "yes" to everything scored 100% without applying any
            # property, so the items assessed nothing — and no check in this harness
            # looked. §1E verifies the key SURVIVES formatting; nothing asked whether the
            # key was worth having.
            #
            # Scoped deliberately to boolean answers. A numeric family whose answers
            # coincide across a sample is not evidence of anything, but a true/false family
            # with one distinct answer is broken with no exceptions: the option the pupil
            # chooses between is never exercised. Widening this to all answer types would
            # manufacture false failures on nodes with genuinely narrow answer spaces,
            # which is how a check stops being trusted.
            if len(fmt_bool_answers) >= 10:
                executed.add("§1I")
                if len(set(fmt_bool_answers)) == 1:
                    only = fmt_bool_answers[0]
                    failures.append({
                        "dna": dna_name,
                        "formatter": formatter,
                        "check": "degenerate_answer_key",
                        "seed": 42,
                        "error": (
                            f"All {len(fmt_bool_answers)} sampled true/false items are keyed "
                            f"{only!r}. A pupil answering {only!r} every time scores 100% "
                            f"without exercising the skill, so the item measures nothing. "
                            f"Generate both outcomes — for a property statement that means "
                            f"producing statements that VIOLATE the property, which is what "
                            f"'apply the property' requires the pupil to detect."
                        )
                    })
                    if fail_fast:
                        return failures, executed

            # ─── 1C (Reverse): requesting excluded variants must raise ValueError
            # Find an excluded option/variant if any exist
            all_dna_variants = VARIANTS_BY_DNA.get(dna_name, {})
            for var_name, allowed_vals in supported_variants.items():
                full_vals = all_dna_variants.get(var_name, [])
                excluded_vals = reverse_excluded_values(dna_name, var_name, full_vals,
                                                        allowed_vals, node_id)
                if excluded_vals:
                    executed.add("§1C-reverse")
                # EVERY excluded value, in sorted order (2026-10-17, P2-A). This requested
                # `list(excluded_vals)[0]` -- one value, chosen by iterating a set of strings,
                # so WHICH excluded variant was tested followed PYTHONHASHSEED (Protocol 6)
                # and the others were never requested at all.
                for excluded_val in sorted(excluded_vals, key=str):
                    # Request this excluded option
                    bad_profile = {var_name: excluded_val}
                    try:
                        run(node_id=node_id, formatter=formatter, difficulty_profile=bad_profile, seed=42, forced_dna=dna_name)
                        failures.append({
                            "dna": dna_name,
                            "formatter": formatter,
                            "check": "reverse_compatibility_check",
                            "seed": 42,
                            "error": f"Boundary violation: requesting excluded variant {var_name}='{excluded_val}' did not raise an error."
                        })
                    except VisualSchemaViolation as exc:
                        # NOT a correct rejection (owner ruling 65): the variant generated and
                        # the adapter's §4 gate refused its payload. Until 2026-10-21 this was a
                        # pydantic ValidationError, a ValueError, and counted as a pass below.
                        _refused_by_schema(failures, dna_name, formatter, 42, exc)
                    except ValueError:
                        # Success: correctly rejected the incompatible variant
                        # DISPOSITION: named-failure -- this IS the §1C-reverse contract
                        # passing. Reaching the append above instead (no raise) is the
                        # finding; a non-ValueError crash is caught below and reported.
                        pass
                    except Exception as exc:
                        failures.append({
                            "dna": dna_name,
                            "formatter": formatter,
                            "check": "reverse_compatibility_check_crash",
                            "seed": 42,
                            "error": f"Requesting excluded variant {var_name}='{excluded_val}' raised wrong exception: {exc}"
                        })

            # ─── 1C (Reverse): curriculum-gated variants (is_variant_available_at)
            # must also raise ValueError when requested at a grade/quarter that
            # doesn't support them yet (e.g. missing_number operation=multiplication
            # before G3) — mirrors what the Lab UI hides from teachers.
            for var_name, excluded_val in sorted(curriculum_excluded, key=str):  # deterministic order
                bad_profile = {var_name: excluded_val}
                try:
                    run(node_id=node_id, formatter=formatter, difficulty_profile=bad_profile, seed=42, forced_dna=dna_name)
                    failures.append({
                        "dna": dna_name,
                        "formatter": formatter,
                        "check": "reverse_curriculum_gate_check",
                        "seed": 42,
                        "error": f"Curriculum-gate violation: requesting {var_name}='{excluded_val}' (not yet available at grade={grade}, quarter={quarter}) did not raise an error."
                    })
                except VisualSchemaViolation as exc:
                    # NOT the curriculum gate refusing: the adapter's §4 gate refused a payload
                    # (owner ruling 65); see the reverse-compatibility check above.
                    _refused_by_schema(failures, dna_name, formatter, 42, exc)
                except ValueError:
                    # DISPOSITION: named-failure -- the curriculum gate refusing an
                    # unavailable variant is the pass condition; not raising is the
                    # finding recorded above, and any other exception is reported below.
                    pass
                except Exception as exc:
                    failures.append({
                        "dna": dna_name,
                        "formatter": formatter,
                        "check": "reverse_curriculum_gate_check_crash",
                        "seed": 42,
                        "error": f"Requesting curriculum-gated variant {var_name}='{excluded_val}' raised wrong exception: {exc}"
                    })

    return failures, executed


def val_to_seed_offset(val: float) -> int:
    if val == 0.0:
        return 0
    if val == 0.25:
        return 1
    if val == 0.5:
        return 2
    if val == 0.75:
        return 3
    if val == 1.0:
        return 4
    return 5


# How long §5 may go with NO node returning any result before it is declared stalled.
#
# `multiprocessing.Pool.imap_unordered` blocks forever if a worker dies: the task that
# worker was executing is simply lost, and the parent waits for a result that can never
# arrive. Pool even replaces the dead worker, so the pool looks healthy while making no
# progress. Observed 2026-08-20: a worker was killed mid-node at [150/151] and `run_all`
# sat indefinitely with no error, no timeout and no exit code — a silent unbounded wait
# in the gate that is supposed to be the last thing between a broken pipeline change and
# production.
#
# The bound has to clear the slowest single node, because while that node runs no other
# result arrives. `mat_g3_na_q2_4` ("Subtract numbers ... less than 10 000, with and
# without regrouping") dominated a full run at roughly 27 minutes, so 45 gives headroom
# without letting a genuine hang run overnight.
_NO_RESULT_TIMEOUT_S = int(os.environ.get("PGEN_MATRIX_NO_RESULT_TIMEOUT", 2700))


def _worker(node_id: str) -> tuple:
    """Top-level worker so multiprocessing can pickle it."""
    try:
        failures, executed = run_matrix_for_node(node_id, fail_fast=False)
        return node_id, failures, executed
    except Exception as exc:
        return node_id, [{"dna": "unknown", "formatter": "unknown", "check": "worker_crash",
                          "seed": 0, "error": str(exc)}], set()


# ---------------------------------------------------------------------------------
# §1H — per-node applicability.
#
# Until 2026-08-26 the only coverage assertion in the suite was a UNION: run_all took
# `LAST_EXECUTED_CHECKS |= node_executed` across all 151 nodes and compared that against
# the contract registry. One node exercising §1A therefore satisfied it, and the other
# 150 could skip the check in silence. `_EXECUTED_BY_NODE` recorded the per-node truth
# and nothing read it.
#
# Measured at the time: §1A/§1B ran on 61 of 151 nodes and every one of the 61 was a node
# that HAD a checkable axis -- correct, but correct by construction rather than by
# assertion. A routing change, a new grade's axis catalog, or a DNA edit that removed a
# node's continuous axis would have dropped it out of §1A silently, and the suite-level
# union would still have passed. That is the drift the Scaling Mandate says is inherited
# by every grade that follows, so the applicability is now derived and asserted per node.
# ---------------------------------------------------------------------------------

# Checks that must run on every node, no matter what it is made of. Each is recorded at
# a site the matrix reaches for all 151 nodes today.
_ALWAYS_APPLICABLE = {"§1C", "§1C-coverage", "§1D", "§1F", "§1G"}


def expected_checks_for_node(node_id: str) -> Set[str]:
    """
    Which contract checks this node's own composition makes applicable.

    Deliberately derived from the node -- its DNAs, their axes, their formatters --
    rather than from what the last run happened to execute. A list built from observed
    behaviour cannot detect a check that stopped running; that is the whole defect this
    exists to close.

    Known limitations, stated so the next agent keeps looking:

      * It cannot predict §1E, §4 or §1I. Those need a particular seed to produce an
        interest-themed problem, a visual payload, or at least ten boolean answers
        respectively -- runtime facts, not structural ones. They are reported as observed
        rather than asserted, so a node that silently stops exercising them is NOT caught.
      * §1C-reverse is under-predicted: measured 2026-08-26, this returns it for 75 nodes
        while the matrix executes it on 79. Under-prediction is the safe direction — it
        cannot manufacture a false failure — but those 4 nodes are unguarded for that
        check. Closing the gap means finding what makes the extra 4 reach the reverse
        loop; do NOT close it by asserting §1C-reverse everywhere, which would fire on
        the 76 nodes that legitimately have nothing to reverse.

    The counts this returns are a claim about applicability, not about correctness: a
    check being applicable and having run says nothing about whether it found anything.
    """
    expected = set(_ALWAYS_APPLICABLE)

    dna_names = get_node_dnas(node_id) or []
    for dna_name in dna_names:
        try:
            axes = get_axes_for_concept(dna_name)
        except Exception:
            # DISPOSITION: limitation -- this is §1H's APPLICABILITY PREDICTOR, not a
            # check. A DNA whose axes cannot be read predicts no obligations, so §1H
            # expects nothing of it and cannot notice that its checks stopped running --
            # the predictor going quiet looks exactly like a node with nothing to check.
            # Would close by failing the predictor, which §3 already does for the DNA
            # itself (dna_structure), so the DNA cannot break without SOME gate firing.
            continue
        try:
            comp_bounds = get_node_competency_bounds(node_id, dna_name) or {}
        except Exception:
            comp_bounds = {}
        continuous = [a for a in axes if a.get("dim_type") == "continuous"]
        # §1A/§1B assert on a scalar's mapped value. `number_difficulty` is exempt at the
        # check site: its mapped value IS the scalar, so the assertion is vacuous. 82 of
        # 151 nodes carry it as their ONLY continuous axis and therefore correctly have
        # no §1A -- which is exactly why this must be derived, not assumed.
        sweepable = [a for a in continuous if a["name"] != "number_difficulty"]
        if sweepable:
            expected |= {"§1A", "§1B"}
        # §1A-reach carries one FURTHER condition, and mirroring it matters: the check
        # skips any axis the competency does not bind (`if axis_name not in comp_bounds:
        # continue`), because with no bound the ceiling comes from the axis catalog's UI
        # default rather than a curriculum claim, and asserting against a default
        # "produces failures no generator change can honestly fix". Predicting §1A-reach
        # from the axis alone over-fired on 6 nodes (mat_g1_dp_q3_0-3, mat_g2_dp_q3_0-1)
        # whose pictograph axes are real and numeric but simply unbound.
        if any(a["name"] in comp_bounds for a in sweepable):
            expected.add("§1A-reach")

        try:
            formatters = get_formatters_for_dna(dna_name)
        except Exception:
            formatters = []
        # §1C-reverse needs a formatter that is ACTUALLY available at this node and
        # still restricts a variant. Predicting from the raw DNA union instead was wrong
        # and §1H caught it on mat_g3_na_q3_1: array_grid restricts task_type, but the
        # node's competency bounds refuse array_grid outright, so it never reaches the
        # reverse loop. The prediction must apply the same filter the execution does.
        # §1C-reverse fires per (dna, formatter) only when some variant's VALUES were
        # narrowed -- `set(full_vals) - set(allowed_vals)` non-empty at the check site.
        # Comparing the two dicts wholesale (the first version here) also fired on key
        # differences that exclude nothing, over-predicting on 4 nodes.
        all_dna_variants = VARIANTS_BY_DNA.get(dna_name, {})
        for fmt in formatters:
            if formatter_refused_at_node(dna_name, comp_bounds, fmt, node_id):
                continue
            try:
                supported = get_supported_variants(dna_name, fmt)
            except Exception:
                # DISPOSITION: limitation -- same predictor, same shape as above: an
                # unreadable FORMATTER_VARIANT_SUPPORT entry predicts no §1C-reverse
                # obligation rather than reporting that it could not tell.
                continue
            if any(reverse_excluded_values(dna_name, var, all_dna_variants.get(var, []),
                                           allowed, node_id)
                   for var, allowed in supported.items()):
                expected.add("§1C-reverse")
                break
    return expected


def applicability_failures(report_executed: Dict[str, List[str]]) -> List[str]:
    """Every node whose structure demands a check that did not run on it."""
    out: List[str] = []
    for node_id, executed in sorted(report_executed.items()):
        want = expected_checks_for_node(node_id)
        missing = want - set(executed)
        if missing:
            out.append(
                f"{node_id}: §1H applicability — the node's own composition makes "
                f"{sorted(missing)} applicable, but the matrix did not execute "
                f"{'it' if len(missing) == 1 else 'them'} on this node. Either the check "
                f"stopped reaching this node (a routing or axis change) or the "
                f"applicability rule in expected_checks_for_node is wrong. Do not widen "
                f"the rule to make this pass without first proving the check still runs."
            )
    return out



_COVERAGE_BASELINE = REPO_ROOT / "validation_reports" / "check_coverage_baseline.json"


def coverage_regressions(executed_by_node: Dict[str, List[str]]) -> List[str]:
    """
    §1H-regression — a node that STOPS exercising a check it used to exercise.

    `expected_checks_for_node` predicts from a node's structure, which cannot cover §1E,
    §4 or §1I: those need a particular seed to produce an interest-themed problem, a visual
    payload, or ten boolean answers. They are runtime facts. So a node that quietly stops
    exercising one of them is invisible to applicability -- the check simply is not in its
    list any more, and nothing notices the difference.

    This closes that by comparison against the last recorded run rather than by prediction.
    It cannot say a check SHOULD apply; it can say this node used to run it and now does
    not, which is the drift that matters. New nodes are recorded, never flagged.

    Deliberately not a hard gate on first sight: the baseline is written when absent, so a
    fresh clone records rather than fails.
    """
    import json

    if not _COVERAGE_BASELINE.exists():
        _COVERAGE_BASELINE.parent.mkdir(parents=True, exist_ok=True)
        _COVERAGE_BASELINE.write_text(
            json.dumps({k: sorted(v) for k, v in executed_by_node.items()}, indent=2),
            encoding="utf-8")
        return []

    try:
        previous = json.loads(_COVERAGE_BASELINE.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        return [f"§1H-regression: coverage baseline unreadable ({exc}); delete it to re-record."]

    errors: List[str] = []
    for node_id, was in previous.items():
        now = set(executed_by_node.get(node_id, ()))
        if node_id not in executed_by_node:
            continue  # the node is gone; §7's census owns that
        lost = sorted(set(was) - now)
        if lost:
            errors.append(
                f"{node_id}: stopped exercising {lost} — it ran on the previous recorded "
                f"run and does not now. §1H cannot predict §1E/§4/§1I from structure, so a "
                f"silent drop is only visible by comparison. If the change is intended, "
                f"delete {_COVERAGE_BASELINE.name} to re-record."
            )
    return errors


def run_matrix_validation(node: Optional[str] = None, fail_fast: bool = False, workers: int = 0) -> int:
    # Derive the matrix population from the knowledge graph, independently of
    # NODE_TO_DNA. Using get_all_node_ids() here used the mapping under test as the
    # enumerator, so deleting a mapping deleted the node from the sweep and made
    # NODE_TO_DNA_presence unreachable on the public CLI path.
    from backend.app.practice_gen.registry import _KG_NODES
    all_node_ids = sorted(_KG_NODES)
    
    if node:
        if node not in all_node_ids:
            print(f"Error: Node ID '{node}' is not registered.")
            return 1
        node_ids = [node]
    else:
        node_ids = all_node_ids

    print("======================================================================")
    print(f"STARTING BEHAVIORAL MATRIX VALIDATION OVER {len(node_ids)} NODES")
    print("======================================================================\n")

    global LAST_EXECUTED_CHECKS, LAST_FAILURES
    LAST_EXECUTED_CHECKS = set()
    LAST_FAILURES = []
    _EXECUTED_BY_NODE.clear()

    report: Dict[str, list] = {}
    total_failures_count = 0
    passed_count = 0
    # A `--node X` run must NOT write the tree-wide report. It used to, and the report
    # is the only §1 evidence anything downstream reads: one single-node run reduced a
    # 151-node report to one node, and `hardening_supervisor.matrix_evidence()` correctly
    # but unhelpfully went PARTIAL/untrusted until a full 30-minute run rebuilt it. The
    # mutation harness runs single-node validations constantly, so this fired on its own
    # tooling. Subset runs get their own file; the tree-wide report stays a full-run
    # artifact, which is what makes "PARTIAL" mean "a full run was interrupted".
    if node:
        report_path = Path(f"validation_reports/matrix_node_reports/{node}.json")
    else:
        report_path = Path("validation_reports/matrix_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)

    def _flush_report():
        with report_path.open("w", encoding="utf-8") as fh:
            json.dump({**report, "_executed_checks": _EXECUTED_BY_NODE},
                      fh, indent=2, ensure_ascii=False)

    if len(node_ids) == 1 or workers == 1:
        # Single-node or forced-sequential mode
        for idx, node_id in enumerate(node_ids, 1):
            print(f"[{idx}/{len(node_ids)}] Checking {node_id} ...", end="", flush=True)
            node_failures, node_executed = run_matrix_for_node(node_id, fail_fast)
            LAST_EXECUTED_CHECKS |= node_executed
            LAST_FAILURES.extend({**f, "node_id": node_id} for f in node_failures)
            _record(report, node_id, node_failures, node_executed)
            if node_failures:
                print("  FAIL")
                total_failures_count += len(node_failures)
                for f in node_failures:
                    print(f"    - {named_finding({**f, 'node_id': node_id})}")
                if fail_fast:
                    print("\nAborting validation due to --fail-fast.")
                    break
            else:
                print("  PASS")
                passed_count += 1
            _flush_report()
    else:
        # Parallel mode — multiprocessing across nodes
        n_workers = workers if workers > 0 else max(1, multiprocessing.cpu_count() - 1)
        print(f"Using {n_workers} parallel workers.\n")
        completed = 0
        pending = set(node_ids)
        with multiprocessing.Pool(processes=n_workers) as pool:
            # Worker PIDs at start. `Pool` silently REPLACES a worker that dies, so
            # "are all workers alive?" is always yes and tells you nothing; a changed
            # PID set is what reveals a death.
            initial_pids = {w.pid for w in getattr(pool, "_pool", [])}
            results = pool.imap_unordered(_worker, node_ids)
            while True:
                try:
                    node_id, node_failures, node_executed = results.next(
                        timeout=_NO_RESULT_TIMEOUT_S
                    )
                except StopIteration:
                    break
                except multiprocessing.TimeoutError:
                    current_pids = {w.pid for w in getattr(pool, "_pool", [])}
                    died = initial_pids - current_pids
                    pool.terminate()
                    detail = (
                        f"worker process(es) {sorted(died)} died and were replaced; the "
                        f"node each was executing will never return a result"
                        if died else
                        "all workers are still alive, so a single node is exceeding the "
                        "timeout rather than crashing"
                    )
                    raise RuntimeError(
                        f"§5 matrix validation stalled: no node returned a result for "
                        f"{_NO_RESULT_TIMEOUT_S}s. {detail}. "
                        f"{len(pending)} node(s) never completed: {sorted(pending)[:10]}"
                        f"{' ...' if len(pending) > 10 else ''}. "
                        f"Re-run the incomplete node(s) directly with "
                        f"`validate_matrix --node <id>` to see the failure, or "
                        f"`--workers 1` to bypass the pool entirely."
                    )
                pending.discard(node_id)
                completed += 1
                LAST_EXECUTED_CHECKS |= node_executed
                LAST_FAILURES.extend({**f, "node_id": node_id} for f in node_failures)
                _record(report, node_id, node_failures, node_executed)
                if node_failures:
                    print(f"[{completed}/{len(node_ids)}] {node_id}  FAIL ({len(node_failures)} failures)")
                    for f in node_failures:  # every finding, by name (rulings 23, 52)
                        print(f"    - {named_finding({**f, 'node_id': node_id})}")
                    total_failures_count += len(node_failures)
                else:
                    print(f"[{completed}/{len(node_ids)}] {node_id}  PASS")
                    passed_count += 1
                _flush_report()  # incremental write after each node

    print("\n======================================================================")
    print("MATRIX VALIDATION SUMMARY")
    print("======================================================================")
    print(f"Nodes Checked: {len(node_ids)}")
    print(f"Nodes Passed:  {passed_count}")
    print(f"Nodes Failed:  {len(report) - passed_count}")
    print(f"Total Failures Observed: {total_failures_count}")
    print(f"Contract checks actually executed: {sorted(LAST_EXECUTED_CHECKS)}")
    print(f"Detailed report saved to: {report_path}")
    print("======================================================================")

    return 1 if total_failures_count > 0 else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Practice Problem Generator Matrix Validation Harness")
    parser.add_argument("--node", help="Verify only this specific node ID (e.g. mat_g1_na_q1_7)")
    parser.add_argument("--fail-fast", action="store_true", help="Abort validation immediately on first failure")
    parser.add_argument("--workers", type=int, default=0,
                        help="Parallel worker count (0 = auto = cpu_count). Ignored with --node.")
    args = parser.parse_args()
    code = run_matrix_validation(node=args.node, fail_fast=args.fail_fast, workers=args.workers)

    # §1H is reported here as well as from run_all so it can be proved on one node in
    # seconds. A check that can only be exercised inside a 30-minute suite is a check
    # nobody exercises.
    applicability = applicability_failures(_EXECUTED_BY_NODE)
    if applicability:
        print(f"\n§1H applicability: {len(applicability)} node(s) skipped an applicable check")
        for e in applicability:
            print(f"  - {e}")
        code = 1
    else:
        print(f"\n§1H applicability: PASS ({len(_EXECUTED_BY_NODE)} node(s))")
    # The regression half too (2026-10-17, H-02), so it can be proved on one node.
    regressions = coverage_regressions(_EXECUTED_BY_NODE)
    if regressions:
        print(f"\n§1H coverage regression: {len(regressions)} node(s) stopped exercising a check")
        for e in regressions:
            print(f"  - {e}")
        code = 1
    else:
        print(f"\n§1H coverage regression: PASS ({len(_EXECUTED_BY_NODE)} node(s))")
    return code


def _refused_by_schema(failures: list, dna_name: str, formatter: Any, seed: Any,
                       exc: BaseException) -> bool:
    """
    Record a generation the adapter's §4 gate refused as `visual_schema_integrity`, by the
    TYPE of what it raised (owner ruling 65). Every generation site calls this before its own
    crash label, so a schema refusal is named the same way wherever it surfaces -- and in the
    §1C-reverse checks it is no longer read as a correct `ValueError` rejection. False for
    any other exception, which the caller reports under its own label.
    """
    if not isinstance(exc, VisualSchemaViolation):
        return False
    failures.append({
        "dna": dna_name,
        "formatter": formatter,
        "check": "visual_schema_integrity",
        "seed": seed,
        "error": f"The adapter's §4 gate refused a {exc.visual_type!r} payload: {exc}",
    })
    return True


def _record(report: dict, node_id: str, failures: list, executed: Optional[Set[str]] = None):
    # `report` stays a pure node -> failure-list map (node counts are derived from
    # its length). Per-node executed-check coverage rides in a parallel dict that
    # is merged in only at flush time, so a reviewer can see not just which nodes
    # failed but which contract checks each node actually exercised — an empty
    # coverage set is a node the matrix walked past without asserting anything.
    report[node_id] = failures
    _EXECUTED_BY_NODE[node_id] = sorted(executed or ())


if __name__ == "__main__":
    sys.exit(main())
