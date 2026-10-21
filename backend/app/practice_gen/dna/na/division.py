"""
DNA: Division (Number & Algebra)

Refactored from:
  - matatag_skeletons.py  (arithmetic generator + ar_* traps)
  - matatag_dimensions.py (ARITHMETIC_DIMENSIONS)

Covers MATATAG grades 2–3 division competencies.
  g2: tables 2, 3, 4, 5, 10 (integer division only)
  g3: tables 2–9, 2–3 digit dividend by 1-digit divisor (with/without remainder)

answer_formula: "a // b"  (integer quotient)
For remainder variant, the remainder is available as "a % b".
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Set

from backend.app.practice_gen.slots import E, R, S, computes, derived, fill, transform
from backend.app.practice_gen.dna.base import (
    DIFFICULTY_LEVEL_MAP,
    DNA,
    DimensionSpec,
    ErrorPattern,
    VocabGated,
)


# ─── composite scope sentinels (owner ruling 67; see DNA.scope_members) ──────
_SCOPE_MEMBERS: Dict[str, Dict[str, Any]] = {
    "structure": {"divisor_or_dividend_unknown": ["divisor_unknown", "dividend_unknown"]},
}

# ─── param bounds ─────────────────────────────────────────────────────────────
# a = dividend, b = divisor (always 1-digit, from allowed tables)
_PARAM_BOUNDS: Dict[str, Dict[str, Any]] = {
    "g2": {
        "tables":  [2, 3, 4, 5, 10],
        "b":       (2, 10),           # divisor drawn from allowed tables
        "q_max":   10,                # max quotient (keeps product in table range)
    },
    "g3": {
        "tables":  [2, 3, 4, 5, 6, 7, 8, 9, 10],
        "b":       (2, 9),
        "q_max":   99,                # allows 2–3 digit dividends
    },
}


# ─── error patterns ───────────────────────────────────────────────────────────
_ERROR_PATTERNS: List[ErrorPattern] = [
    ErrorPattern(
        formula="a - b",
        required_concept="subtraction",
        label="ar_div_sub",
        description="Subtracted instead of divided.",
    ),
    ErrorPattern(
        formula="a // b",
        required_concept="division",
        label="ar_rem_drop",
        description="Gave the quotient but forgot to include the remainder.",
    ),
    ErrorPattern(
        formula="a % b + b",
        required_concept="division",
        label="ar_rem_swap",
        description="Reported remainder plus divisor instead of the quotient.",
    ),
    # "Multiplied instead of divided" (formula "a * b") was removed on 2026-09-10.
    # It is a real misconception, but as a DIVISION option it cannot discriminate: for
    # any divisor >= 1 the product is at least the dividend, while a quotient can never
    # exceed it. So the option is always the largest number on the page and always
    # impossible, and a pupil eliminates it by size without dividing at all. Blind
    # review of mat_g2_na_q3_4 (2026-09-10) measured the effect: "400 sits against 40
    # divided by 10, 900 against 90 divided by 10, and 75 against 15 divided by 5.
    # Those are products, and they let a child eliminate by size alone."
    #
    # The two patterns below take its place and ask the same question -- did you
    # actually divide? -- at a magnitude a quotient could plausibly have, so the pupil
    # has to compute rather than eyeball. Losing the fourth pattern would otherwise
    # leave exact divisions with too few usable traps, because `ar_rem_drop` collapses
    # onto the correct answer whenever the division comes out even.
    ErrorPattern(
        formula="a // b + 1",
        required_concept="division",
        label="ar_quot_over",
        description="Counted one group too many when sharing out.",
    ),
    ErrorPattern(
        formula="a // b - 1",
        required_concept="division",
        label="ar_quot_under",
        description="Counted one group too few when sharing out.",
    ),
]


# ─── difficulty axes ──────────────────────────────────────────────────────────
_DIFFICULTY_AXES: Dict[str, Any] = {    "number_difficulty": "continuous",
}

_TABLE_SETS: Dict[str, List[int]] = {
    "2_3_4_5_10": [2, 3, 4, 5, 10],
    "6_7_8_9":    [6, 7, 8, 9],
    # "...by A 1-DIGIT number..." (mat_g3_na_q4_5): the bare default
    # [2,3,4,5,10] includes 10, a 2-digit divisor, directly outside this
    # competency's own stated scope.
    "one_digit_2_9": [2, 3, 4, 5, 6, 7, 8, 9],
}


# ─── vocab-gated terms ────────────────────────────────────────────────────────
# The two category words an even/odd item is keyed and distracted with. Named so a slot
# domain can reference the generator's own list (H3, owner ruling 28) instead of a copy.
EVEN_ODD_LABELS = ("even", "odd")

VOCAB_QUOTIENT   = VocabGated(requires_vocab="quotient",   preferred="the quotient",   fallback="the answer")
VOCAB_DIVISOR    = VocabGated(requires_vocab="divisor",    preferred="the divisor",    fallback="the number we divide by")
VOCAB_DIVIDEND   = VocabGated(requires_vocab="dividend",   preferred="the dividend",   fallback="the number being divided")
VOCAB_REMAINDER  = VocabGated(requires_vocab="remainder",  preferred="the remainder",  fallback="what is left over")


# ─── constraint predicates ────────────────────────────────────────────────────

def _table_for_level(level: str, grade: int) -> List[int]:
    if grade <= 2:
        return [2, 3, 4, 5, 10]
    return _TABLE_SETS.get(level, [2, 3, 4, 5, 10])


def _satisfies_remainder(a: int, b: int, level: str) -> bool:
    has_remainder = (a % b) != 0
    if level == "none":
        return not has_remainder
    if level == "with_remainder":
        return has_remainder
    return True


# ─── parameter generator ──────────────────────────────────────────────────────

def generate_params(
    grade: int,
    difficulty_profile: Optional[Dict[str, Any]],
    seed: int,
) -> Dict[str, Any]:
    """
    Rejection-sample (a, b) that satisfy the difficulty_profile constraints.

    For remainder=="none":  a is constructed as b * q (exact division).
    For remainder=="with_remainder": a = b * q + r, r in [1, b-1].

    Returns {
        "a": int,           # dividend
        "b": int,           # divisor
        "result": int,      # quotient  (a // b)
        "remainder": int,   # a % b
        "blank_target": str,
    }.
    Raises RuntimeError if no valid pair found in 100 attempts.
    """
    # Owner ruling 41: on every path the remainder is a FUNCTION of the dividend and divisor.
    computes("remainder", src=("a", "b"))
    rng = random.Random(seed)
    profile = difficulty_profile or {}

    g_key        = f"g{max(2, min(grade, 3))}"
    bounds       = _PARAM_BOUNDS[g_key]

    from backend.app.practice_gen.dna.base import extract_discrete_level, extract_continuous_scalar

    # Quotient bound: the per-grade `_PARAM_BOUNDS[grade]["q_max"]`
    # already aligns with the LCs' operand-bound language (g2: 50,
    # g3: 100, bounded by table-level). The `max_quotient` axis was
    # removed from the catalog on 2026-07-01 because no MATATAG K-3
    # LC specifies a result ceiling for division — see
    # axes_catalog.py header.
    q_max = bounds["q_max"]
    q_min = 0

    # "Divide numbers using the 6, 7, 8, and 9 multiplication tables" (and the
    # equivalent grade-2 2/3/4/5/10-table competencies) is a table-facts
    # competency: the quotient must itself be a single-digit table number, the
    # same restriction multiplication.py already applies to its multiplier
    # when `table` is bound (`number_type="single_digit"`, 1-9). Without this,
    # q_max stayed at the grade default (g3: 99) even when a table was
    # requested, so mat_g3_na_q4_1 served quotients like 15, 30, 80 that are
    # not table facts, with dividends (b * q, up to 9*99) that had nothing to
    # do with the named tables. `profile.get("table")` is None for nodes that
    # never bind a table (the general 2-to-3-digit-by-1-digit competencies),
    # so this narrows only the table-restricted nodes.
    if profile.get("table") in ("2_3_4_5_10", "6_7_8_9"):
        q_max = min(q_max, 9)
        q_min = 1
    elif profile.get("table") == "one_digit_2_9":
        # "2- to 3-digit numbers by a 1-digit number" (mat_g3_na_q4_5):
        # 1-digit divisor (2-9) into a 2- to 3-digit dividend (10-999).
        q_min = 2
        q_max = 111

    rem_level    = extract_discrete_level(profile, "remainder", ["none", "with_remainder"], "none")
    table_level  = extract_discrete_level(profile, "table", ["2_3_4_5_10", "6_7_8_9", "one_digit_2_9"], "2_3_4_5_10")
    structure    = profile.get("structure")
    # The Lab narrows a sentinel to the members its formatter can show (owner ruling 67).
    # A list must be resolved here: extract_discrete_level below returns its default for one.
    if isinstance(structure, list):
        structure = rng.choice(structure)
    if structure == "divisor_or_dividend_unknown":
        # "Find the missing number in a ... sentence" (mat_g3_na_q4_2/
        # mat_g2_na_q3_7): the missing number can be in ANY position --
        # alternate between divisor_unknown and dividend_unknown.
        structure = rng.choice(_SCOPE_MEMBERS["structure"]["divisor_or_dividend_unknown"])
    elif structure not in ("result_unknown", "divisor_unknown", "dividend_unknown"):
        structure = extract_discrete_level(profile, "structure", ["result_unknown", "divisor_unknown", "dividend_unknown"], "result_unknown")
    context      = extract_discrete_level(profile, "context", ["pure", "word_problem"], "pure")
    num_diff_scalar = extract_continuous_scalar(profile, "number_difficulty", extract_continuous_scalar(profile, "difficulty_scalar", 0.5))
    task_type    = profile.get("task_type")
    if isinstance(task_type, list):
        task_type = rng.choice(task_type)
    if task_type == "repeated_subtraction_or_default":
        # registry.py sentinel for mat_g2_na_q3_5's "...equal sharing or
        # formation of equal groups of objects, and repeated subtraction"
        # -- repeated subtraction is one of three named models, not the
        # only one, so mix it with the DNA's normal rendering rather than
        # replacing it outright.
        task_type = rng.choice(["repeated_subtraction", None, None])

    if task_type == "number_line_jumps":
        # "Illustrate division through equal jumps on the number line" (mat_g3_na_q4_0)
        b = rng.randint(2, 9)
        q = rng.randint(2, 9)
        a = b * q
        return {
            "a": a,
            "b": b,
            "result": q,
            "remainder": 0,
            "task_type": "number_line_jumps",
            "blank_target": "result",
            "context": "pure",
            "structure": "result_unknown",
            "question": fill("Start at {a} on a number line and take equal jumps back of {b} to reach 0. How many jumps did you make? {a} ÷ {b} = ___", _src=('task_type',), a=S(a, "value:a"), b=S(b, "value:b")),
        }

    if task_type == "inverse_of_multiplication":
        # "...and as inverse of multiplication" (mat_g3_na_q4_0)
        b = rng.randint(2, 9)
        q = rng.randint(2, 9)
        a = b * q
        return {
            "a": a,
            "b": b,
            "result": q,
            "remainder": 0,
            "task_type": "inverse_of_multiplication",
            "blank_target": "result",
            "context": "pure",
            "structure": "result_unknown",
            "question": fill("Since {b} × {q} = {a}, what is {a} ÷ {b}?", _src=('task_type',), b=S(b, "value:b"), q=S(q, "value:result"), a=S(a, "value:a")),
        }

    if task_type == "estimate":
        # "Estimate the quotient of 2- to 3-digit numbers divided by 1- to
        # 2-digit numbers, using multiples of 10 or 100 as appropriate"
        # (mat_g3_na_q4_4): round the DIVIDEND to the nearest 10 (if it is
        # 2-digit) or nearest 100 (if 3-digit) -- "as appropriate" maps
        # directly to the dividend's own magnitude, matching
        # addition/subtraction's front-end-rounding convention. The
        # divisor (1- to 2-digit) is left unrounded: rounding a small
        # divisor to the nearest 10 can hit 0 (divide-by-zero) and real
        # elementary quotient-estimation technique rounds the larger
        # number, not the small one. The co-mapped `rounding` DNA rounds
        # ONE number in isolation with no division step attached at all,
        # so it cannot express this competency regardless of which node
        # maps to it (see registry.py's "estimate" text match). The DNA's
        # own answer_formula "a // b" (floor division, remainder dropped)
        # governs the served answer, exactly as it does for the exact
        # (non-estimate) path -- an estimate is not expected to divide
        # evenly.
        candidates = []
        # 1. 3-digit by 2-digit:
        for q in [2, 3, 4, 5, 6, 7, 8, 9, 10, 20]:
            for rb in range(10, 95, 10):
                ra = rb * q
                if 100 <= ra <= 900 and (ra % 100 == 0 or ra % 10 == 0):
                    for da in [-18, -12, -7, -3, 3, 7, 12, 18]:
                        for db in [-3, -2, -1, 1, 2, 3]:
                            real_a = ra + da
                            real_b = rb + db
                            if 100 <= real_a <= 999 and 10 <= real_b <= 99:
                                if real_a % 10 != 0 or real_b % 10 != 0:
                                    candidates.append((real_a, real_b, ra, rb, q))
        # 2. 3-digit by 1-digit:
        for q in [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]:
            for rb in range(2, 10):
                ra = rb * q
                if 100 <= ra <= 900:
                    for da in [-18, -12, -7, -3, 3, 7, 12, 18]:
                        real_a = ra + da
                        if 100 <= real_a <= 999 and real_a % 10 != 0:
                            candidates.append((real_a, rb, ra, rb, q))
        # 3. 2-digit by 2-digit:
        for q in [2, 3, 4, 5]:
            for rb in range(10, 50, 10):
                ra = rb * q
                if 20 <= ra <= 90:
                    for da in [-4, -3, -2, -1, 1, 2, 3, 4]:
                        for db in [-2, -1, 1, 2]:
                            real_a = ra + da
                            real_b = rb + db
                            if 10 <= real_a <= 99 and 10 <= real_b <= 99 and real_a >= real_b * 2:
                                if real_a % 10 != 0 or real_b % 10 != 0:
                                    candidates.append((real_a, real_b, ra, rb, q))
        # 4. 2-digit by 1-digit:
        for q in [5, 10, 15, 20, 30, 40]:
            for rb in range(2, 10):
                ra = rb * q
                if 20 <= ra <= 90:
                    for da in [-4, -3, -2, -1, 1, 2, 3, 4]:
                        real_a = ra + da
                        if 10 <= real_a <= 99 and real_a >= rb * 2 and real_a % 10 != 0:
                            candidates.append((real_a, rb, ra, rb, q))

        if not candidates:
            raise RuntimeError(
                f"generate_params (division): no valid estimate pair for "
                f"grade={grade}, profile={difficulty_profile}."
            )

        # Draw a balanced candidate
        candidate_item = rng.choice(candidates)
        real_a, real_b, rounded_a, rounded_b, est_q = candidate_item

        # Plausible estimation distractors (scale errors, place-value errors, off-by-one)
        d1 = est_q * 10 if est_q < 50 else max(1, est_q // 10)
        d2 = max(1, est_q + (2 if est_q <= 10 else 5))
        d3 = max(1, est_q - (1 if est_q <= 10 else 5))
        d4 = max(1, est_q * 2) if est_q <= 20 else max(1, est_q // 2)
        distractor_pool = [d for d in [d1, d2, d3, d4] if d != est_q]
        if len(distractor_pool) < 3:
            distractor_pool.extend([est_q + 3, max(1, est_q - 2), est_q + 10])
        distractors = list(dict.fromkeys(distractor_pool))[:3]

        return {
            "a": rounded_a,
            "b": rounded_b,
            "result": est_q,
            "remainder": 0,
            "real_a": real_a,
            "real_b": real_b,
            "distractors": distractors,
            "task_type": "estimate",
            "blank_target": "result",
            "context": "pure",
            "structure": "result_unknown",
        }

    if task_type == "even_odd":
        # "Distinguish even and odd numbers using division by 2"
        # (mat_g2_na_q3_8) is a classification skill, not a quotient-finding
        # one -- nothing in this DNA produced it before (blind review: 0 of
        # 19 samples ever classified a number as even/odd; content was
        # generic ÷2/÷3/÷10 facts and unrelated whole-number comparisons
        # from a co-mapped comparing_ordering DNA).
        n_max = max(20, q_max * bounds["b"][1])
        n = rng.randint(1, n_max)
        n_slot = S(n, R(1, n_max, "division even_odd: n = randint(1, max(20, q_max * b_max))"))
        is_even = (n % 2 == 0)
        label = fill("{label}", _src=('task_type',), label=S(EVEN_ODD_LABELS[0] if is_even else EVEN_ODD_LABELS[1],
                                        "enum:backend.app.practice_gen.dna.na.division.EVEN_ODD_LABELS"))
        other = fill("{label}", _src=('task_type',), label=S(EVEN_ODD_LABELS[1] if is_even else EVEN_ODD_LABELS[0],
                                        "enum:backend.app.practice_gen.dna.na.division.EVEN_ODD_LABELS"))
        return {
            # Deliberately NOT "a"/"b"/"result" -- those are the exact
            # variable names step (h) of generate_context's shared
            # error-pattern distractor computation evals this DNA's
            # formulas against ("a - b", "a // b", "a % b + b", "a * b").
            # A first attempt using "a"/"b" here let those numeric
            # formulas evaluate successfully and get appended to
            # ctx.distractors alongside "odd"/"even", so true_false could
            # render a fill_value like "80" instead of the category label
            # ("82 is an 80 number"). "dividend" isn't a formula variable
            # name, so _eval_error_formula raises (safely caught) instead.
            "dividend": n, "divisor": 2,
            "task_type": "even_odd",
            "blank_target": "answer",
            "context": "pure",
            "answer": label,
            "distractors": [other],
            "question": fill("Divide {n} by 2. Is {n} an even or an odd number?", _src=('task_type',), n=n_slot),
        }

    if table_level == "one_digit_mixed_or_power_of_ten":
        # "2- to 3-digit numbers by 1-digit number WITHOUT remainder,
        # 2-digit numbers by 1-digit number WITH remainder, and 2- to
        # 4-digit numbers by 10, 100, and 1000" (mat_g3_na_q4_3):
        # All explicit sub-clauses are represented and balanced:
        # - 2d by 1d without remainder (e.g. 48 ÷ 6 = 8, 84 ÷ 4 = 21)
        # - 3d by 1d without remainder (e.g. 330 ÷ 6 = 55)
        # - 2d by 1d with remainder (e.g. 53 ÷ 2 = 26 R 1)
        # - 2d to 4d by 10 (e.g. 90 ÷ 10, 480 ÷ 10, 5010 ÷ 10)
        # - 3d to 4d by 100 (e.g. 500 ÷ 100, 5200 ÷ 100)
        # - 4d by 1000 (e.g. 7000 ÷ 1000)
        subcase = rng.choice([
            "2d_by_1d_exact",
            "3d_by_1d_exact",
            "2d_by_1d_remainder",
            "pow_10",
            "pow_100",
            "pow_1000",
        ])
        if subcase == "pow_1000":
            b = 1000
            q = rng.randint(1, 9)
            a = b * q
            rem = 0
        elif subcase == "pow_100":
            b = 100
            # Uniformly choose between 3-digit and 4-digit dividend
            num_digits = rng.choice([3, 4])
            if num_digits == 3:
                q = rng.randint(1, 9)
            else:
                q = rng.randint(10, 99)
            a = b * q
            rem = 0
        elif subcase == "pow_10":
            b = 10
            # Uniformly choose between 2-digit, 3-digit, and 4-digit dividend
            num_digits = rng.choice([2, 3, 4])
            if num_digits == 2:
                q = rng.randint(2, 9)
            elif num_digits == 3:
                q = rng.randint(10, 99)
            else:
                q = rng.randint(100, 999)
            a = b * q
            rem = 0
        elif subcase == "2d_by_1d_remainder":
            b = rng.randint(2, 9)
            q_min_rem = max(1, 10 // b)
            q_max_rem = min(49, 99 // b)
            q = int(q_min_rem + (q_max_rem - q_min_rem) * num_diff_scalar)
            q = max(q_min_rem, min(q_max_rem, q + rng.randint(-1, 1)))
            r = rng.randint(1, b - 1)
            a = b * q + r
            if a > 99:
                a = 99 - (99 % b) + r
                if a > 99:
                    a -= b
            rem = a % b
            structure = "result_unknown"
        elif subcase == "2d_by_1d_exact":
            b = rng.randint(2, 9)
            q_min_2d = max(2, 10 // b + 1)
            q_max_2d = 99 // b
            q = rng.randint(q_min_2d, q_max_2d)
            a = b * q
            rem = 0
        else: # "3d_by_1d_exact"
            b = rng.randint(2, 9)
            q_min_3d = max(12, 100 // b + 1)
            q_max_3d = min(111, 999 // b)
            q = int(q_min_3d + (q_max_3d - q_min_3d) * num_diff_scalar)
            q = max(q_min_3d, min(q_max_3d, q + rng.randint(-2, 2)))
            a = b * q
            rem = 0

        blank_target = {
            "result_unknown":   "result",
            "divisor_unknown":  "b",
            "dividend_unknown": "a",
        }.get(structure, "result")

        if rem > 0 and blank_target == "result":
            q_val = a // b
            res_str = fill("{q_val} R {rem}", _src=('blank_target',), q_val=derived(q_val, src=("a", "b"), why="arithmetic"), rem=S(rem, "value:remainder"))
            alt_r = max(1, rem - 1) if rem > 1 else rem + 1
            if alt_r >= b:
                alt_r = max(1, rem - 1)
            return {
                "a":           a,
                "b":           b,
                "result":      res_str,
                "remainder":   rem,
                "distractors": [
                    fill("{q_val}", _src=('blank_target',), q_val=derived(q_val, src=("a", "b"), why="arithmetic")),
                    fill("{q_val} R {alt_r}", _src=('blank_target',), q_val=derived(q_val, src=("a", "b"), why="arithmetic"), alt_r=derived(alt_r, src=("remainder", "b"), why="arithmetic")),
                    fill("{v} R {rem}", _src=('blank_target',), v=derived(q_val + 1, src=("a", "b"), why="arithmetic"), rem=S(rem, "value:remainder")),
                ],
                "blank_target": blank_target,
                "context":     context,
                "structure":   structure,
            }

        return {
            "a":           a,
            "b":           b,
            "result":      a // b,
            "remainder":   rem,
            "blank_target": blank_target,
            "context":     context,
            "structure":   structure,
        }

    allowed_divisors = _table_for_level(table_level, grade)

    candidate_pairs = []
    for b in allowed_divisors:
        for q in range(q_min, q_max + 1):
            if rem_level == "none":
                a = b * q
                if table_level == "one_digit_2_9" and not (10 <= a <= 999):
                    continue
                if _satisfies_remainder(a, b, rem_level):
                    candidate_pairs.append((a, b))
            else:
                for r in range(0 if q == 0 else 1, b):
                    a = b * q + r
                    if table_level == "one_digit_2_9" and not (10 <= a <= 999):
                        continue
                    if _satisfies_remainder(a, b, rem_level):
                        candidate_pairs.append((a, b))

    if not candidate_pairs:
        raise RuntimeError(
            f"generate_params (division): no valid pair found for grade={grade}, "
            f"profile={difficulty_profile}."
        )

    from backend.app.practice_gen.generators.number_difficulty import generate_pair_by_window
    a, b = generate_pair_by_window(candidate_pairs, num_diff_scalar, d=5, rng=rng)

    rem = a % b
    blank_target = {
        "result_unknown":   "result",
        "divisor_unknown":  "b",
        "dividend_unknown": "a",
    }.get(structure, "result")

    if rem > 0 and blank_target == "result":
        q_val = a // b
        res_str = fill("{q_val} R {rem}", _src=('blank_target',), q_val=derived(q_val, src=("a", "b"), why="arithmetic"), rem=S(rem, "value:remainder"))
        alt_r = max(1, rem - 1) if rem > 1 else rem + 1
        if alt_r >= b:
            alt_r = max(1, rem - 1)
        result_dict = {
            "a":           a,
            "b":           b,
            "result":      res_str,
            "remainder":   rem,
            "distractors": [
                fill("{q_val}", _src=('blank_target',), q_val=derived(q_val, src=("a", "b"), why="arithmetic")),
                fill("{q_val} R {alt_r}", _src=('blank_target',), q_val=derived(q_val, src=("a", "b"), why="arithmetic"), alt_r=derived(alt_r, src=("remainder", "b"), why="arithmetic")),
                fill("{v} R {rem}", _src=('blank_target',), v=derived(q_val + 1, src=("a", "b"), why="arithmetic"), rem=S(rem, "value:remainder")),
            ],
            "blank_target": blank_target,
            "context":     context,
            "structure":   structure,
        }
    else:
        result_dict = {
            "a":           a,
            "b":           b,
            "result":      a // b,
            "remainder":   rem,
            "blank_target": blank_target,
            "context":     context,
            "structure":   structure,
            "task_type":   task_type or "find_quotient",
        }

    if task_type == "repeated_subtraction" and structure == "result_unknown" and a % b == 0:
        # "...modelling division as equal sharing or formation of equal
        # groups of objects, AND REPEATED SUBTRACTION" (mat_g2_na_q3_5):
        # one of three explicitly named models, but nothing in this DNA
        # ever produced it -- every sample rendered a bare "a / b" fact,
        # an array, or a sharing word problem (blind review: "repeated
        # subtraction... is modeled in zero of 18 samples"). Only applies
        # when the pair divides evenly (a % b == 0): repeated subtraction
        # as taught at this grade counts subtractions down to exactly 0,
        # not to a leftover remainder.
        result_dict["question"] = (
            fill("Start with {a}. How many times can you subtract {b} in a row before reaching 0?", _src=('task_type', 'structure', 'a', 'b',), a=S(a, "value:a"), b=S(b, "value:b"))
        )
        # Must be present for the formatters' own task_type checks (fmt_
        # true_false.py etc.) to detect this case at all -- it was
        # previously omitted here (unlike the even_odd/estimate/
        # zero_identity early-return branches above, which always include
        # it in their own dicts), so those checks silently never matched
        # even though "question" itself was set correctly. This also
        # naturally routes rendering through true_false only, mirroring
        # even_odd's identical, deliberate mcq/cloze exclusion (see
        # compatibility.py's FORMATTER_VARIANT_SUPPORT["division"] comment):
        # mcq/cloze/error_detect/array_grid are all scoped to task_type=
        # ["find_quotient"], so a present-but-mismatching "repeated_
        # subtraction" value correctly excludes them instead of exposing
        # this new task_type to validate_matrix's exhaustive per-node
        # sweep the way adding it to their allow-lists would.
        result_dict["task_type"] = "repeated_subtraction"

    return result_dict


# ─── hint generator ───────────────────────────────────────────────────────────

def generate_hints(
    values: Dict[str, Any],
    cumulative_vocab: Set[str],
) -> List[str]:
    """Return 2–4 step-by-step hint strings for the given division problem."""
    quotient_label  = VOCAB_QUOTIENT.resolve(cumulative_vocab)
    dividend_label  = VOCAB_DIVIDEND.resolve(cumulative_vocab)
    divisor_label   = VOCAB_DIVISOR.resolve(cumulative_vocab)
    rem_label       = VOCAB_REMAINDER.resolve(cumulative_vocab)

    if values.get("task_type") == "even_odd":
        # An even/odd item declares `dividend`/`divisor` and no `result` (see
        # generate_params). This function used to read `values.get("result", 0)`, so
        # every one of them was walked through "2 × 0 = 0 ... The quotient of
        # 82 ÷ 2 = 0" (blind review of mat_g2_na_q3_8, 22 of 22; hint contract,
        # `arithmetic`). The halving is done here from the declared dividend.
        n = values["dividend"]
        half, left = divmod(n, 2)
        n_slot = S(n, "value:dividend")
        return [
            fill("Divide {n} by 2: how many 2s fit into {n}?", _src=('task_type',), n=n_slot),
            fill("2 × {half} = {twice}, and {n} − {twice} = {left}.", _src=('task_type',),
                 half=derived(half, src=("dividend",), why="arithmetic"),
                 twice=derived(2 * half, src=("dividend",), why="arithmetic"),
                 n=n_slot, left=S(left, E((0, 1), "the remainder of the dividend divided by 2"))),
            (fill("Nothing is left over, so {n} is an even number.", _src=('task_type',), n=n_slot) if left == 0
             else fill("1 is left over, so {n} is an odd number.", _src=('task_type',), n=n_slot)),
        ]

    # Strict reads: a missing key is a named error, never a silent 0 that prints a
    # false equation.
    a         = values["a"]
    b         = values["b"]
    result    = values["result"]
    remainder = values.get("remainder", a % b)
    # A remainder item stores its ANSWER in `result` as the string "q R r"
    # (generate_params). The hint arithmetic below needs the integer quotient:
    # until 2026-10-01 it multiplied that string, so `b * result` repeated it
    # (mat_g3_na_q4_3 seed 45: "8 × 6 R 3 = 6 R 36 R 36 R …"). The quotient is
    # read from the operands, and a stored answer that disagrees with them is a
    # named failure, never silently re-derived.
    if isinstance(result, str):
        q_int, r_int = divmod(a, b)
        if result != f"{q_int} R {r_int}" or remainder != r_int:
            raise ValueError(
                f"division.generate_hints: stored answer {result!r} (remainder "
                f"{remainder!r}) disagrees with {a} ÷ {b} = {q_int} R {r_int}; "
                f"values={values!r}"
            )
        result = q_int

    hints: List[str] = []

    # Step 1: restate the problem
    hints.append(
        fill("We need to divide {a} by {b}. {capitalize} is {a}; {divisor_label} is {b}.", a=S(a, "value:a"), b=S(b, "value:b"), capitalize=S(transform("capitalize", dividend_label), "fill"), divisor_label=S(divisor_label, "fill"))
    )

    # Step 2: think in terms of multiplication
    hints.append(
        fill("Ask: how many times does {b} fit into {a}? {b} × {result} = {v}.", b=S(b, "value:b"), a=S(a, "value:a"), result=derived(result, src=("a", "b"), why="arithmetic"), v=derived(b * result, src=("a", "b"), why="arithmetic"))
    )

    # Step 3: remainder (if any)
    if remainder > 0:
        hints.append(
            fill("{a} − {v} = {remainder}. {capitalize} is {remainder}.", _src=('remainder',), a=S(a, "value:a"), v=derived(b * result, src=("a", "b"), why="arithmetic"), remainder=S(remainder, "value:remainder", src=('remainder', 'a', 'b',)), capitalize=S(transform("capitalize", rem_label), "fill"))
        )

    # Step 4: final answer
    if remainder > 0:
        if "remainder" in cumulative_vocab:
            hints.append(
                fill("{capitalize} is {result} remainder {remainder} (written as {result} R {remainder}).", _src=('remainder',), capitalize=S(transform("capitalize", quotient_label), "fill"), result=derived(result, src=("a", "b"), why="arithmetic"), remainder=S(remainder, "value:remainder", src=('remainder', 'a', 'b',)))
            )
        else:
            hints.append(
                fill("{capitalize} is {result} with {remainder} left over.", _src=('remainder',), capitalize=S(transform("capitalize", quotient_label), "fill"), result=derived(result, src=("a", "b"), why="arithmetic"), remainder=S(remainder, "value:remainder", src=('remainder', 'a', 'b',)))
            )
    else:
        hints.append(fill("{capitalize} of {a} ÷ {b} = {result}.", capitalize=S(transform("capitalize", quotient_label), "fill"), a=S(a, "value:a"), b=S(b, "value:b"), result=S(result, "value:result")))

    return hints


# ─── DNA instance ─────────────────────────────────────────────────────────────

DIVISION_DNA = DNA(
    concept="division",
    dna_type="formula",
    answer_formula="a // b",
    param_bounds=_PARAM_BOUNDS,
    error_patterns=_ERROR_PATTERNS,
    compatible_formatters=[
        "mcq",
        "cloze",
        "ordering",
        "true_false",
        "error_detect",
        "array_grid_read",
        "array_grid_set",
    ],
    requires_context=True,
    visual_home="ArrayGrid",
    difficulty_axes=_DIFFICULTY_AXES,
    scope_members=_SCOPE_MEMBERS,
)
