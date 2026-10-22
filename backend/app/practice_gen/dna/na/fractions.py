"""
DNA: Fractions (Number & Algebra)

Refactored from:
  - matatag_skeletons.py  (fractions generator + fr_* traps)
  - matatag_dimensions.py (FRACTIONS_DIMENSIONS)

Covers MATATAG grades 1–3 fractions competencies:
  G1 — halves and fourths only; area model identification
  G2 — unit fractions and similar proper fractions (denominators 2–8)
  G3 — fractions ≥ 1 (improper / mixed numbers); add/subtract similar fractions
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.app.practice_gen.dna.base import (
    DNA,
    ErrorPattern,
    VocabGated,
)
from backend.app.practice_gen.slots import E, R, S, derived, derives, fill, join


# ─── grade-gated denominator pools ───────────────────────────────────────────
_DENOM_POOLS: Dict[str, List[int]] = {
    "g1": [2, 4],
    "g2": [2, 3, 4, 5, 6, 8],
    "g3": [2, 3, 4, 5, 6, 8, 10],
}


# ─── param bounds ─────────────────────────────────────────────────────────────
_PARAM_BOUNDS: Dict[str, Dict[str, Any]] = {
    "g1": {"denom_pool": [2, 4],          "max_numerator": 1,  "allow_mixed": False, "allow_ops": False},
    "g2": {"denom_pool": [2, 3, 4, 5, 6, 8], "max_numerator": 7, "allow_mixed": False, "allow_ops": False},
    "g3": {"denom_pool": [2, 3, 4, 5, 6, 8, 10], "max_numerator": 9, "allow_mixed": True,  "allow_ops": True},
}


_ERROR_PATTERNS: List[ErrorPattern] = [
    ErrorPattern(
        formula="f'{denominator}/{numerator}'",
        required_concept="fractions",
        label="fr_swap_nd",
        description="Swapped numerator and denominator.",
    ),
    ErrorPattern(
        formula="f'{a_num + b_num}/{a_den + b_den}'",
        required_concept="fractions",
        label="fr_add_both",
        description="Added numerators AND denominators separately.",
    ),
    ErrorPattern(
        formula="f'{(a_num if a_num > b_num else b_num)}/{a_den}'",
        required_concept="fractions",
        label="fr_big_num",
        description="Compared only numerators; chose the larger numerator as the bigger fraction.",
    ),
    ErrorPattern(
        formula="f'1/{(a_den if a_den < b_den else b_den)}'",
        required_concept="fractions",
        label="fr_big_den",
        description="Assumed a larger denominator means a larger fraction.",
    ),
    ErrorPattern(
        formula="f'{a_num + b_num}/{a_den + 1}'",
        required_concept="fractions",
        label="fr_not_simp",
        description="Added numerators correctly but used wrong denominator (off by one).",
    ),
    ErrorPattern(
        formula="f'{numerator + denominator}/{denominator}'",
        required_concept="fractions",
        label="fr_unit_rev",
        description="Confused unit fraction ordering; added numerator and denominator instead of computing correctly.",
    ),
    ErrorPattern(
        formula="f'{numerator - 1}/{denominator}'",
        required_concept="mixed_number",
        label="fr_imp_mix",
        description="Wrong improper-to-mixed conversion; subtracted 1 from numerator.",
    ),
]


# ─── difficulty axes ──────────────────────────────────────────────────────────
_DIFFICULTY_AXES: Dict[str, Any] = {    "number_difficulty": "continuous",
}


# ─── vocab-gated terms ────────────────────────────────────────────────────────
VOCAB_NUMERATOR   = VocabGated(requires_vocab="numerator",        preferred="numerator",        fallback="top number")
VOCAB_DENOMINATOR = VocabGated(requires_vocab="denominator",      preferred="denominator",      fallback="bottom number")
VOCAB_FRACTION    = VocabGated(requires_vocab="fraction",         preferred="fraction",         fallback="part of a whole")
VOCAB_UNIT_FRAC   = VocabGated(requires_vocab="unit fraction",    preferred="unit fraction",    fallback="fraction with 1 on top")
VOCAB_MIXED       = VocabGated(requires_vocab="mixed number",     preferred="mixed number",     fallback="whole number and a fraction part")
VOCAB_IMPROPER    = VocabGated(requires_vocab="improper fraction",preferred="improper fraction",fallback="fraction where the top number is bigger than the bottom")


# ─── helpers ──────────────────────────────────────────────────────────────────

def _fraction_str(num: int, den: int, num_dom: Any, den_dom: Any) -> str:
    """'num/den'; each caller names the domains its numerator and denominator come from."""
    return fill("{num}/{den}", num=S(num, num_dom), den=S(den, den_dom))


_ORDINAL_WORDS = {
    2: "half", 3: "third", 4: "fourth", 5: "fifth",
    6: "sixth", 7: "seventh", 8: "eighth", 10: "tenth",
}
_CARDINAL_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven"}


def _fraction_words(num: int, den: int, num_dom: Any, den_dom: Any) -> str:
    """Spell out a fraction in words, e.g. (3, 4) -> 'three fourths'."""
    ordinal = _ORDINAL_WORDS[den] if den in _ORDINAL_WORDS else fill("{den}th", den=S(den, den_dom))
    if num != 1:
        ordinal += "s"
    # A numerator past _CARDINAL_WORDS is printed as its digits (the generator's own rule).
    get = (S(_CARDINAL_WORDS[num], E(tuple(_CARDINAL_WORDS.values()), "_CARDINAL_WORDS"))
           if num in _CARDINAL_WORDS else S(num, num_dom))
    return fill("{get} {ordinal}", get=get, ordinal=S(ordinal, E(tuple(w + s for w in _ORDINAL_WORDS.values() for s in ("", "s")), "_ORDINAL_WORDS, singular or with s")))


# ─── parameter generator ──────────────────────────────────────────────────────

def generate_params(
    grade: int,
    difficulty_profile: Optional[Dict[str, Any]],
    seed: int,
) -> Dict[str, Any]:
    """
    Rejection-sample a fraction (or pair of fractions) matching difficulty_profile.

    Returns:
        numerator   : int
        denominator : int
        fraction_str: str          e.g. "3/4"
        model_type  : str          "area_model" | "set_model" | "number_line"
        # For add/subtract operations, also:
        a_num, a_den, b_num, b_den, result_num, result_den: int
        operation   : str
    """
    # Owner ruling 41: every keyed fraction (and its display string) is built from the
    # item's own numerator and denominator.
    derives("answer", src=("numerator", "denominator"))
    derives("fraction_str", src=("numerator", "denominator"))
    rng = random.Random(seed)
    profile = difficulty_profile or {}

    g_key      = f"g{max(1, min(grade, 3))}"
    bounds     = _PARAM_BOUNDS[g_key]
    denom_pool = bounds["denom_pool"]
    allow_mixed = bounds["allow_mixed"]
    allow_ops   = bounds["allow_ops"]

    frac_type  = profile.get("fraction_type",  "unit_fraction")
    model_type = profile.get("fraction_model", "area_model")
    # A competency naming several representations binds `fraction_model` to the
    # list of models it names (registry._parse_competency_bounds); resolve it
    # here against this DNA's own seeded rng, as counting.py does for
    # `direction`. Left unresolved, the list would flow into model_type and
    # every `model_type == "..."` test below would be False.
    if isinstance(model_type, (list, tuple)):
        if not model_type:
            raise ValueError(
                f"fractions: `fraction_model` bound is empty at seed {seed}. Fix the "
                f"competency binding in registry._parse_competency_bounds; this DNA "
                f"will not silently pick a representation the LC does not name."
            )
        model_type = rng.choice(sorted(str(m) for m in model_type))
    operation  = profile.get("operation",      "identify_name")
    num_diff_scalar = float(profile.get("number_difficulty", 0.5))

    # Grade guard: demote unsupported axes
    if not allow_mixed and frac_type in ("mixed", "improper", "mixed_number"):
        frac_type = "proper"
    if not allow_ops and operation in ("add", "subtract", "add_subtract"):
        operation = "compare"

    if operation == "add_subtract":
        # registry.py binds the combined sentinel "add_subtract" for "Add
        # AND subtract similar fractions" (mat_g3_na_q4_7), but every
        # branch below only ever checks `operation == "subtract"` --
        # "add_subtract" never equals that, so it always fell through to
        # the addition branch and "subtract" never appeared in this DNA's
        # output at all (blind review: "every sample that names an
        # operation uses '+' ... 'subtract' is never enacted"). Resolve to
        # one concrete operation per call, same pattern as multiplication.py/
        # probability_language.py's identical list-resolution fix.
        operation = rng.choice(["add", "subtract"])

    if operation == "order":
        n_items = 4
        if frac_type in ("unit_fraction", "unit"):
            # Unit fractions: numerator always 1, distinct denominators.
            chosen_dens = rng.sample(denom_pool, min(n_items, len(denom_pool)))
            pairs = [(1, d) for d in chosen_dens]
        else:
            # Similar (same-denominator) fractions: distinct numerators at
            # one denominator. A denominator needs at least 3 valid
            # numerators (1..den-1) to make a meaningful ordering set --
            # small denominators like 2 (only numerator 1) can't.
            viable_dens = [d for d in denom_pool if d - 1 >= 3] or [max(denom_pool)]
            den = rng.choice(viable_dens)
            max_num = den - 1
            n_items = min(n_items, max_num)
            nums = rng.sample(range(1, den), n_items)
            pairs = [(n, den) for n in nums]

        direction = rng.choice(["ascending", "descending"])
        display_pairs = list(pairs)
        rng.shuffle(display_pairs)
        sorted_pairs = sorted(pairs, key=lambda p: p[0] / p[1], reverse=(direction == "descending"))
        if display_pairs == sorted_pairs:
            display_pairs.reverse()

        nd = E(tuple(n for n, _d in pairs), "the order set's numerators")
        dd = E(tuple(d for _n, d in pairs), "the order set's denominators")
        display_str = join(", ", [_fraction_str(n, d, nd, dd) for n, d in display_pairs])
        correct_answer = ", ".join(_fraction_str(n, d, nd, dd) for n, d in sorted_pairs)

        distractors = []
        rev_answer = ", ".join(_fraction_str(n, d, nd, dd) for n, d in reversed(sorted_pairs))
        if rev_answer != correct_answer:
            distractors.append(rev_answer)
        if frac_type in ("unit_fraction", "unit"):
            den_sorted = sorted(pairs, key=lambda p: p[1], reverse=(direction == "descending"))
            cand = ", ".join(_fraction_str(n, d, nd, dd) for n, d in den_sorted)
            if cand != correct_answer and cand not in distractors:
                distractors.append(cand)
        attempts = 0
        while len(distractors) < 3 and attempts < 20:
            attempts += 1
            shuffled = list(pairs)
            rng.shuffle(shuffled)
            cand = ", ".join(_fraction_str(n, d, nd, dd) for n, d in shuffled)
            if cand != correct_answer and cand not in distractors:
                distractors.append(cand)

        if direction == "ascending":
            q_template = rng.choice([
                fill("Which list shows these fractions ordered from smallest to largest: {display_str}?", _src=('direction', 'operation',), display_str=S(display_str, "fill")),
                fill("Arrange these fractions from least to greatest: {display_str}.", _src=('direction', 'operation',), display_str=S(display_str, "fill")),
                fill("Order these fractions from smallest to largest: {display_str}.", _src=('direction', 'operation',), display_str=S(display_str, "fill")),
            ])
        else:
            q_template = rng.choice([
                fill("Which list shows these fractions ordered from largest to smallest: {display_str}?", _src=('operation', 'direction',), display_str=S(display_str, "fill")),
                fill("Arrange these fractions from greatest to least: {display_str}.", _src=('operation', 'direction',), display_str=S(display_str, "fill")),
                fill("Order these fractions from largest to smallest: {display_str}.", _src=('operation', 'direction',), display_str=S(display_str, "fill")),
            ])

        return {
            "numerator":    pairs[0][0],
            "denominator":  pairs[0][1],
            "fraction_str": correct_answer,
            "model_type":   model_type,
            # The resolved model under the axis name it was requested by (§2L reads it there).
            "fraction_model": model_type,
            "operation":    "order",
            "sequence":     [_fraction_str(n, d, nd, dd) for n, d in display_pairs],
            "direction":    direction,
            "question":     q_template,
            "answer":       correct_answer,
            "result":       correct_answer,
            "distractors":  distractors[:3],
            "blank_target": "result",
        }

    if operation == "count_sequence":
        # "Count halves and quarters" (mat_g1_na_q4_2) has no operation
        # for this at all -- identify_name/compare/add_subtract/order all
        # produce a single fraction or fraction PAIR, never a counting
        # SEQUENCE, so the co-mapped `counting` DNA (a bare whole-number
        # skip-counting skill with no fraction concept whatsoever) filled
        # the gap with off-topic whole-number sequences instead (blind
        # review: "10/17 samples (59%) are plain whole-number counting
        # with zero fraction content... this is active off-topic
        # substitution"). Counts by a fixed unit fraction (1/2 or 1/4,
        # chosen per the node's own denom_pool) the same way counting.py
        # counts by a fixed whole-number skip interval -- 4 visible terms,
        # asking for the 5th. Terms stay as raw "N/D" (e.g. "4/4") rather
        # than simplifying to a whole number, since the point is
        # continuing the counting PATTERN, not fraction simplification (a
        # later competency).
        # Two independent blind reviews confirmed a genuine G1 scope
        # violation here: the original fixed 5-term window (start_n in
        # 1..3, always +4 past it) made the ANSWER exceed the whole
        # (numerator > denominator) on every single seed, e.g. "1/2, 2/2,
        # 3/2, 4/2, ___? -> 5/2" -- improper fractions are explicitly a
        # later grade in this DNA's own docstring ("G3 -- fractions >= 1
        # (improper / mixed numbers)"), and a G1 "count halves/quarters"
        # competency has no basis for exceeding one whole at all. A
        # denominator of 2 or 4 only HAS 2 or 4 valid terms total (1/2..
        # 2/2, or 1/4..4/4), too few to fit the old 5-term window inside
        # one whole regardless of start point -- so the window itself has
        # to shrink to match the denominator: count from 1 up to exactly
        # the whole, with the whole itself (N/N) always the final/asked-
        # for term.
        count_denom = rng.choice([d for d in denom_pool if d in (2, 4)] or [2])
        if count_denom == 2:
            seq_strs = ["1/2"]
            answer_str = "2/2"
            next_frac = (2, 2)
            distractors = ["1/2", "3/2", "2/4"]
            q_template = fill(rng.choice([
                "What comes next when counting by halves: 1/2, ___?",
                "Count by halves: 1/2, ___. What fraction comes next?",
                "What is the next fraction in the pattern: 1/2, ___?",
            ]), _src=('operation', 'denominator'))
        else:
            # Support multiple counting sequence variations:
            # 1) full sequence: "1/4, 2/4, 3/4, ___" -> "4/4"
            # 2) mid-start sequence: "2/4, 3/4, ___" -> "4/4"
            # 3) missing middle: "1/4, 2/4, ___, 4/4" -> "3/4" or "1/4, ___, 3/4, 4/4" -> "2/4"
            seq_mode = rng.choice(["full", "mid", "missing_middle"])
            if seq_mode == "mid":
                seq_strs = ["2/4", "3/4"]
                answer_str = "4/4"
                next_frac = (4, 4)
                distractors = ["3/4", "5/4", "4/2"]
                q_template = fill(rng.choice([
                    "What comes next when counting by quarters: 2/4, 3/4, ___?",
                    "Count by quarters: 2/4, 3/4, ___. What fraction comes next?",
                ]), _src=('operation', 'denominator'))
            elif seq_mode == "missing_middle":
                missing_nums = [2, 3]
                missing_num = rng.choice(missing_nums)
                answer_str = fill("{missing_num}/4", _src=('operation', 'denominator'), missing_num=S(missing_num, E(tuple(missing_nums), "the missing_nums choices")))
                next_frac = (missing_num, 4)
                display = [("___" if n == missing_num else fill("{n}/4", _src=('operation', 'denominator'), n=S(n, R(1, 4, "the quarters 1/4 to 4/4")))) for n in range(1, 5)]
                distractors = [fill("{n}/4", _src=('operation', 'denominator'), n=S(n, R(1, 4, "the quarters 1/4 to 4/4"))) for n in range(1, 5) if n != missing_num] + ["1/2"]
                distractors = [d for d in distractors if d != answer_str][:3]
                seq_strs = display
                q_template = fill("What fraction is missing when counting by quarters: {join}?", _src=('operation', 'denominator'), join=S(join(", ", [S(d, E(("___",), "the missing term's blank")) if d == "___" else d for d in display]), "fill"))
            else:
                seq_strs = ["1/4", "2/4", "3/4"]
                answer_str = "4/4"
                next_frac = (4, 4)
                distractors = ["3/4", "5/4", "4/2"]
                q_template = fill(rng.choice([
                    "What comes next when counting by quarters: 1/4, 2/4, 3/4, ___?",
                    "Count by quarters: 1/4, 2/4, 3/4, ___. What fraction comes next?",
                    "What is the next fraction in the pattern: 1/4, 2/4, 3/4, ___?",
                ]), _src=('operation', 'denominator'))

        return {
            "numerator":    next_frac[0],
            "denominator":  next_frac[1],
            "fraction_str": "1/2" if count_denom == 2 else "1/4",
            "model_type":   model_type,
            # The resolved model under the axis name it was requested by (§2L reads it there).
            "fraction_model": model_type,
            "operation":    "count_sequence",
            "sequence":     seq_strs,
            "answer":       answer_str,
            "result":       answer_str,
            "distractors":  distractors,
            "blank_target": "answer",
            "question":     q_template,
        }

    candidate_params = []

    for den in denom_pool:
        # Gather possibilities for num
        if frac_type in ("unit_fraction", "unit"):
            num_choices = [1]
        elif frac_type in ("similar_proper", "proper"):
            num_choices = list(range(1, den))
        else:  # mixed or improper
            num_choices = []
            for whole in range(1, 4):  # keeping max whole 3
                if den > 1:
                    # part starting at 0 (not 1) includes the num == den
                    # case at whole=1 (e.g. 4/4), i.e. a fraction "equal to
                    # one" -- mat_g3_na_q4_6 names this as one of its two
                    # required sub-cases ("equal to one AND greater than
                    # one"), and the previous part range (1, den) could
                    # only ever produce num > den (strictly greater than
                    # one), never num == den.
                    for part in range(0, den):
                        num_choices.append(whole * den + part)
                else:
                    num_choices.append(whole * den)
        
        for num in num_choices:
            if num == 0:
                continue

            frac_s = _fraction_str(num, den, E(tuple(num_choices), "the candidate numerators at this denominator"), E(tuple(denom_pool), "the grade's denom_pool"))

            if operation not in ("add", "subtract", "add_subtract"):
                b_num = min(den - 1, num + 1) if den > 1 else num + 1
                b_den = den
                if operation == "compare" and b_num == num:
                    if num > 1:
                        # num already sits at the top of its proper-
                        # fraction range (e.g. 3/4: den-1 == num+1 == num),
                        # so the +1-neighbor construction above degenerates
                        # to comparing a fraction to itself -- always "=",
                        # never a genuine size comparison (blind review of
                        # mat_g1_na_q4_1: "1/2 vs 1/4" never differed).
                        b_num = num - 1
                    else:
                        # num == 1 (a unit fraction, e.g. 1/2): no smaller
                        # valid numerator exists at this denominator at
                        # all, so compare against a different denominator
                        # instead. Must come from this grade's own
                        # denom_pool, not an arbitrary den+1 -- G1's pool is
                        # exactly [2, 4] (mat_g1_na_q4_1: "Compare 1/2 and
                        # 1/4"), and den+1 previously produced denominator
                        # 3, outside G1's curriculum scope entirely.
                        larger_denoms = [d for d in denom_pool if d > den]
                        b_den = min(larger_denoms) if larger_denoms else max(denom_pool)
                cmp_distractors = None
                cmp_question = None
                if operation == "compare":
                    if grade == 1:
                        # Grade 1 MATATAG: "Compare 1/2 and 1/4 using models."
                        # Strictly compare 1/2 and 1/4 (or 1/4 and 1/2) using visual models.
                        g1_pairs = [(1, 2, 1, 4), (1, 4, 1, 2)]
                        order_pair = rng.choice(g1_pairs)
                        num, den, b_num, b_den = order_pair
                        ans = ">" if (num / den) > (b_num / b_den) else "<"
                        cmp_distractors = [s for s in (">", "<", "=") if s != ans] + ["+"]
                        q_template = rng.choice([
                            fill("Look at the fraction models. Compare \\(\\frac{{{num}}}{{{den}}}\\) and \\(\\frac{{{b_num}}}{{{b_den}}}\\). Which sign makes the statement true: \\(\\frac{{{num}}}{{{den}}}\\) ___ \\(\\frac{{{b_num}}}{{{b_den}}}\\)?", _src=('operation',), num=S(num, E(tuple(q[0] for q in g1_pairs), "the g1_pairs numerators")), den=S(den, E(tuple(q[1] for q in g1_pairs), "the g1_pairs denominators")), b_num=S(b_num, E(tuple(q[2] for q in g1_pairs), "the g1_pairs numerators")), b_den=S(b_den, E(tuple(q[3] for q in g1_pairs), "the g1_pairs denominators"))),
                            fill("Look at the shaded models. Which sign correctly compares the shaded parts: \\(\\frac{{{num}}}{{{den}}}\\) ___ \\(\\frac{{{b_num}}}{{{b_den}}}\\)?", _src=('operation',), num=S(num, E(tuple(q[0] for q in g1_pairs), "the g1_pairs numerators")), den=S(den, E(tuple(q[1] for q in g1_pairs), "the g1_pairs denominators")), b_num=S(b_num, E(tuple(q[2] for q in g1_pairs), "the g1_pairs numerators")), b_den=S(b_den, E(tuple(q[3] for q in g1_pairs), "the g1_pairs denominators"))),
                            fill("Look at the fraction models for \\(\\frac{{{num}}}{{{den}}}\\) and \\(\\frac{{{b_num}}}{{{b_den}}}\\). Which comparison sign is correct: \\(\\frac{{{num}}}{{{den}}}\\) ___ \\(\\frac{{{b_num}}}{{{b_den}}}\\)?", _src=('operation',), num=S(num, E(tuple(q[0] for q in g1_pairs), "the g1_pairs numerators")), den=S(den, E(tuple(q[1] for q in g1_pairs), "the g1_pairs denominators")), b_num=S(b_num, E(tuple(q[2] for q in g1_pairs), "the g1_pairs numerators")), b_den=S(b_den, E(tuple(q[3] for q in g1_pairs), "the g1_pairs denominators"))),
                        ])
                        cmp_question = q_template
                    else:
                        ans = "=" if (num, den) == (b_num, b_den) else (">" if num / den > b_num / b_den else "<")
                        cmp_distractors = [s for s in (">", "<", "=") if s != ans] + ["+"]
                        cmp_question = fill("Compare the fractions: \\(\\frac{{{num}}}{{{den}}}\\) ___ \\(\\frac{{{b_num}}}{{{b_den}}}\\). Which sign is correct: >, <, or =?", _src=('operation',), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator")), den=S(den, E(tuple(denom_pool), "the grade's denom_pool")), b_num=S(b_num, R(1, den - 1, "a numerator below the denominator")), b_den=S(b_den, E(tuple(denom_pool), "the grade's denom_pool")))
                else:
                    ans = frac_s

                notation_question = None
                if operation == "identify_name" and profile.get("fraction_task_mode") == "notation":
                    task_dir = rng.choice(["write", "read"])
                    if task_dir == "write":
                        notation_question = fill("Write {fraction_words} in fraction notation.", _src=('operation',), fraction_words=S(_fraction_words(num, den, E(tuple(num_choices), "the candidate numerators at this denominator"), E(tuple(denom_pool), "the grade's denom_pool")), "fill"))
                        ans = frac_s
                        nd_dist = []
                        if num != den:
                            nd_dist.append(fill("{den}/{num}", _src=('operation',), den=S(den, E(tuple(denom_pool), "the grade's denom_pool")), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator"))))
                        if num + 1 < den:
                            nd_dist.append(fill("{v}/{den}", _src=('operation',), v=S(num + 1, R(2, den - 1, "a numerator one more, still below the denominator")), den=S(den, E(tuple(denom_pool), "the grade's denom_pool"))))
                        if num > 1:
                            nd_dist.append(fill("{v}/{den}", _src=('operation',), v=S(num - 1, R(1, max(num_choices) - 1, "a candidate numerator less one")), den=S(den, E(tuple(denom_pool), "the grade's denom_pool"))))
                        for other_d in denom_pool:
                            if other_d != den and fill("{num}/{other_d}", _src=('operation',), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator")), other_d=S(other_d, E(tuple(denom_pool), "the grade's denom_pool"))) not in nd_dist:
                                nd_dist.append(fill("{num}/{other_d}", _src=('operation',), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator")), other_d=S(other_d, E(tuple(denom_pool), "the grade's denom_pool"))))
                        cmp_distractors = nd_dist[:3]
                    else:
                        notation_question = rng.choice([
                            fill("How is \\(\\frac{{{num}}}{{{den}}}\\) read in words?", _src=('operation',), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator")), den=S(den, E(tuple(denom_pool), "the grade's denom_pool"))),
                            fill("Which word name represents \\(\\frac{{{num}}}{{{den}}}\\)?", _src=('operation',), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator")), den=S(den, E(tuple(denom_pool), "the grade's denom_pool"))),
                            fill("Read the fraction \\(\\frac{{{num}}}{{{den}}}\\). Which is the correct word name?", _src=('operation',), num=S(num, E(tuple(num_choices), "the candidate numerators at this denominator")), den=S(den, E(tuple(denom_pool), "the grade's denom_pool"))),
                        ])
                        ans = _fraction_words(num, den, E(tuple(num_choices), "the candidate numerators at this denominator"), E(tuple(denom_pool), "the grade's denom_pool"))
                        word_dist = []
                        if num != den and den <= 10:
                            word_dist.append(_fraction_words(den, num, E(tuple(denom_pool), "the grade's denom_pool"), E(tuple(num_choices), "the candidate numerators at this denominator")) if num <= 10 and _ORDINAL_WORDS.get(num) else fill("{den} {get}ths", _src=('operation',), den=S(den, E(tuple(denom_pool), "the grade's denom_pool")), get=(S(_CARDINAL_WORDS[num], E(tuple(_CARDINAL_WORDS.values()), "_CARDINAL_WORDS")) if num in _CARDINAL_WORDS else S(num, E(tuple(num_choices), "the candidate numerators at this denominator")))))
                        if num + 1 < den:
                            word_dist.append(_fraction_words(num + 1, den, R(2, den - 1, "a numerator one more, still below the denominator"), E(tuple(denom_pool), "the grade's denom_pool")))
                        if num > 1:
                            word_dist.append(_fraction_words(num - 1, den, R(1, max(num_choices) - 1, "a candidate numerator less one"), E(tuple(denom_pool), "the grade's denom_pool")))
                        for other_d in denom_pool:
                            if other_d != den:
                                w = _fraction_words(num, other_d, E(tuple(num_choices), "the candidate numerators at this denominator"), E(tuple(denom_pool), "the grade's denom_pool"))
                                if w not in word_dist and w != ans:
                                    word_dist.append(w)
                        cmp_distractors = [w for w in word_dist if w != ans][:3]

                candidate_params.append({
                    "numerator":    num,
                    "denominator":  den,
                    "fraction_str": frac_s,
                    "model_type":   model_type,
                    # The resolved model under the axis name it was requested by (§2L reads it there).
                    "fraction_model": model_type,
                    "operation":    operation,
                    "a_num":        num,
                    "a_den":        den,
                    "b_num":        b_num,
                    "b_den":        b_den,
                    "result":       ans,
                    "answer":       ans,
                    **({"distractors": cmp_distractors} if cmp_distractors is not None else {}),
                    **({"question": notation_question or cmp_question} if (notation_question or cmp_question) else {}),
                    # Must be echoed back into the returned dict (which
                    # becomes ctx.values), not just read from `profile` --
                    # the orchestrator's FORMATTER_VARIANT_SUPPORT filter
                    # checks ctx.values.get("fraction_task_mode"), and a
                    # value that exists only in the input profile is
                    # invisible to it (the filter never sees it, so the
                    # "exclude fraction_shade/fraction_model_read from
                    # notation nodes" restriction was silently a no-op --
                    # confirmed live: those two formatters kept getting
                    # picked for mat_g2_na_q4_1/_4 and ignored the
                    # "question" override above entirely, rendering their
                    # own generic "Shade X of the shape" stem instead).
                    **({"fraction_task_mode": profile.get("fraction_task_mode")} if profile.get("fraction_task_mode") else {}),
                })
            else:
                for b_num in range(1, den):
                    if b_num == 0:
                        continue
                    
                    if operation == "subtract":
                        # For subtract, a_num must be larger than b_num to avoid negative fractions in early grades
                        if num <= b_num:
                            continue
                        result_num_raw = num - b_num
                    else:
                        result_num_raw = num + b_num

                    # Adding/subtracting SIMILAR (like-denominator) fractions
                    # keeps the common denominator: 1/6 + 3/6 = 4/6, NOT 2/3.
                    # Reducing to lowest terms is a later competency (G4) and
                    # would (a) change the denominator the student works in and
                    # (b) redraw the visual model in a different number of
                    # parts than the operation shows. Leave the result over the
                    # common denominator.
                    r_num, r_den = result_num_raw, den

                    candidate_params.append({
                        "numerator":    num,
                        "denominator":  den,
                        "fraction_str": frac_s,
                        "model_type":   model_type,
                        # The resolved model under the axis name it was requested by (§2L reads it there).
                        "fraction_model": model_type,
                        "operation":    operation,
                        "a_num":        num,
                        "a_den":        den,
                        "b_num":        b_num,
                        "b_den":        den,
                        "result_num":   r_num,
                        "result_den":   r_den,
                        "result":       fill("{r_num}/{r_den}", r_num=S(r_num, R(1, max(num_choices) + den - 1, "a candidate numerator plus or minus one below the denominator")), r_den=S(r_den, E(tuple(denom_pool), "the grade's denom_pool"))) if r_den != 1 else str(r_num),
                        "answer":       fill("{r_num}/{r_den}", r_num=S(r_num, R(1, max(num_choices) + den - 1, "a candidate numerator plus or minus one below the denominator")), r_den=S(r_den, E(tuple(denom_pool), "the grade's denom_pool"))) if r_den != 1 else str(r_num),
                    })

    if not candidate_params:
        raise RuntimeError(
            f"generate_params (fractions): no valid fraction found for grade={grade}, "
            f"profile={difficulty_profile}."
        )

    # Convert candidate_params to formats for window sampling
    from backend.app.practice_gen.generators.number_difficulty import generate_number_by_window, generate_pair_by_window
    
    if operation != "add_subtract":
        candidates = [(cp["numerator"], cp["denominator"]) for cp in candidate_params]
        max_den = max(denom_pool)
        # "Represent fractions that are equal to one and greater than one"
        # (mat_g3_na_q4_6, fraction_type="improper"): the candidate pool's
        # numeric VALUE spans from exactly 1.0 (num==den, "equal to one")
        # up to ~3.9 (whole=3 + near-max part) -- d=5's narrower window
        # (width 0.2) never reaches all the way down to the pool's own
        # minimum at the default scalar, so "equal to one" essentially
        # never appeared even though it's a real, valid candidate (blind
        # review: "not a single one represents a fraction exactly equal
        # to one"; verified live: 0/200 seeds at default scalar reach
        # num==den, vs. 27/100 once the scalar is pushed to 0.0). Same
        # fix and same magnitude as the earlier missing_number.py/
        # multiplication.py table-window narrowness fixes this session.
        d = 3 if frac_type in ("improper", "mixed", "mixed_number") else 5
        # d=3 alone still left "equal to one" reachable only at the
        # scalar's extremes, not the default -- verified live, still 0
        # hits across 100 seeds at the default scalar after the d=3
        # widening alone (blind review, twice: "not a single one
        # represents a fraction exactly equal to one"). Force it directly
        # a third of the time, the same probability-boost pattern already
        # used elsewhere in this DNA/session (patterns.py's use_letters,
        # this file's own count_sequence denominator choice) for a named
        # sub-case the general windowing algorithm under-samples.
        equal_to_one_candidates = [c for c in candidates if c[0] == c[1]]
        if equal_to_one_candidates and rng.random() < 0.33:
            selected_frac = rng.choice(equal_to_one_candidates)
        else:
            selected_frac = generate_number_by_window(candidates, num_diff_scalar, d=d, rng=rng, num_type="fraction", max_den=max_den)
        for cp in candidate_params:
            if (cp["numerator"], cp["denominator"]) == selected_frac:
                return cp
    else:
        candidate_pairs = [((cp["a_num"], cp["a_den"]), (cp["b_num"], cp["b_den"])) for cp in candidate_params]
        max_den = max(denom_pool)
        selected_pair = generate_pair_by_window(candidate_pairs, num_diff_scalar, d=5, rng=rng, num_type="fraction", max_den=max_den)
        for cp in candidate_params:
            if ((cp["a_num"], cp["a_den"]), (cp["b_num"], cp["b_den"])) == selected_pair:
                return cp

    return candidate_params[0]


# ─── hint generator ───────────────────────────────────────────────────────────

def generate_hints(
    values: Dict[str, Any],
    cumulative_vocab: Set[str],
) -> List[str]:
    """Return 2–4 step-by-step hint strings for the given fractions problem."""
    num       = values["numerator"]
    den       = values["denominator"]
    operation = values.get("operation", "identify_name")
    model     = values.get("model_type", "area_model")

    frac_lbl  = VOCAB_FRACTION.resolve(cumulative_vocab)
    num_lbl   = VOCAB_NUMERATOR.resolve(cumulative_vocab)
    den_lbl   = VOCAB_DENOMINATOR.resolve(cumulative_vocab)

    if operation == "identify_name":
        return [
            fill("A {frac_lbl} shows how many equal parts are shaded out of the total.", _src=('operation',), frac_lbl=S(frac_lbl, "fill")),
            fill("The {den_lbl} (bottom number) tells the total equal parts: {den}.", _src=('operation',), den_lbl=S(den_lbl, "fill"), den=S(den, "value:denominator")),
            fill("The {num_lbl} (top number) tells how many parts are taken: {num}.", _src=('operation',), num_lbl=S(num_lbl, "fill"), num=S(num, "value:numerator")),
            fill("So the {frac_lbl} is {num}/{den}.", _src=('operation',), frac_lbl=S(frac_lbl, "fill"), num=S(num, "value:numerator"), den=S(den, "value:denominator")),
        ]

    if operation == "count_sequence":
        # Counting by a unit fraction (mat_g1_na_q4_2, "Count halves and quarters"). These
        # items fell through to the add/subtract chain below and told Grade 1 "When adding
        # fractions with the same bottom number ... Add only the top numbers: 2 + 0 = 2" --
        # an operation the grade has not met, beside an item that adds nothing (§14
        # slot_domain_escape_14: no result_num to repeat; Content Rule 1).
        unit_words, unit = ("halves", "half") if den == 2 else ("quarters", "quarter")
        return [
            fill("Count by {unit_words}: each step adds one more {unit}.", _src=('operation',), unit_words=S(unit_words, E(("halves", "quarters"), "the two counting units, by the denominator"), src=('denominator',)), unit=S(unit, E(("half", "quarter"), "the counting unit, singular"), src=('denominator',))),
            fill("The top number goes up by 1 each time. The bottom number stays {den}.", _src=('operation',), den=S(den, "value:denominator")),
            fill("So the missing fraction is {num}/{den}.", _src=('operation',), num=S(num, "value:numerator"), den=S(den, "value:denominator")),
        ]

    if operation == "compare":
        other_num = values.get("b_num", num - 1 if num > 1 else num + 1)
        other_den = values.get("b_den", den)
        return [
            fill("To compare {num}/{den} and {other_num}/{other_den}, check if the {den_lbl}s are equal.", _src=('operation',), num=S(num, "value:numerator"), den=S(den, "value:denominator"), other_num=S(other_num, "value:b_num", src=('b_num', 'numerator',)), other_den=S(other_den, "value:b_den", src=('b_den', 'denominator',)), den_lbl=S(den_lbl, "fill")),
            fill("When {den_lbl}s are the same, the {frac_lbl} with the bigger {num_lbl} is larger.", _src=('operation',), den_lbl=S(den_lbl, "fill"), frac_lbl=S(frac_lbl, "fill"), num_lbl=S(num_lbl, "fill")),
            fill("{num} vs {other_num}: the larger top number gives the larger {frac_lbl}.", _src=('operation',), num=S(num, "value:numerator"), other_num=S(other_num, "value:b_num", src=('b_num', 'numerator',)), frac_lbl=S(frac_lbl, "fill")),
        ]

    if operation == "order":
        sequence = values.get("sequence") or []
        direction = values.get("direction")
        if direction not in ("ascending", "descending"):
            raise ValueError(
                "fractions.generate_hints: an order item must declare ascending or "
                f"descending, got {direction!r}; values={values!r}"
            )
        direction_words = (
            "smallest to largest" if direction == "ascending" else "largest to smallest"
        )
        comparison = (
            fill("For equal bottom numbers, compare the {num_lbl}s.", _src=('operation',), num_lbl=S(num_lbl, "fill"))
            if len({str(item).split("/", 1)[1] for item in sequence if "/" in str(item)}) <= 1
            else fill("For fractions with 1 on top, a larger bottom number means a smaller part.", _src=('operation',))
        )
        return [
            fill("Read the requested order: {direction_words}.", _src=('operation',), direction_words=S(direction_words, E(("smallest to largest", "largest to smallest"), "the two order directions"), src=('direction',))),
            comparison,
            fill("Place all the {frac_lbl}s from {direction_words}: {answer}.", _src=('operation',), frac_lbl=S(frac_lbl, "fill"), direction_words=S(direction_words, E(("smallest to largest", "largest to smallest"), "the two order directions"), src=('direction',)), answer=S(values.get('answer', '?'), "fill")),
        ]

    # add_subtract -- ONE branch served BOTH operations until 2026-09-23 and
    # hardcoded addition, so every SUBTRACTION item was walked through
    # "Add only the numerators: a + b" to an intermediate the final line then
    # contradicted. Measured on mat_g3_na_q4_7 seed 44: the hints compute 3/6
    # and then assert 1/6. A pupil who follows the working gets the wrong
    # answer and is told a different one.
    #
    # It is the second half of a two-site rule that was only half fixed. The
    # `add_subtract` sentinel above now resolves to a concrete operation per
    # call (added after a blind reviewer reported "subtract is never enacted"),
    # but THIS function was never taught the difference, so the moment
    # subtraction started being served its guidance was wrong.
    #
    # The operation is derived from the ARITHMETIC the generator already
    # computed rather than re-read from a label, because `result_num` IS the
    # served answer and cannot drift from it. Anything that matches neither
    # sum nor difference is a loud failure, never a guessed hint (Protocol 3).
    a_num = values.get("a_num", num)
    b_num = values.get("b_num", 0)
    r_num = values.get("result_num", a_num + b_num)
    r_den = values.get("result_den", den)

    if r_num == a_num + b_num:
        verb, sign, step = "adding", "+", a_num + b_num
    elif r_num == a_num - b_num:
        verb, sign, step = "subtracting", "-", a_num - b_num
    else:
        raise ValueError(
            f"fractions.generate_hints: result_num={r_num} is neither "
            f"{a_num}+{b_num} nor {a_num}-{b_num}, so the operation cannot be "
            f"named and any step-by-step hint would be a guess. values={values!r}"
        )

    return [
        fill("When {verb} {frac_lbl}s with the same {den_lbl}, keep the {den_lbl} the same.", verb=S(verb, E(("adding", "subtracting"), "the two operation verbs")), frac_lbl=S(frac_lbl, "fill"), den_lbl=S(den_lbl, "fill")),
        fill("{replace} only the {num_lbl}s: {a_num} {sign} {b_num} = {step}.", replace=S(verb.capitalize().replace('ing', ''), E(("Add", "Subtract"), "the two operation verbs, imperative")), num_lbl=S(num_lbl, "fill"), a_num=S(a_num, "value:numerator", src=('a_num', 'numerator',)), sign=S(sign, E(("+", "-"), "the two operation signs")), b_num=S(b_num, "value:b_num", src=('b_num',)), step=S(step, "value:result_num")),
        # "Put", not "Write": the same chain serves shade-the-shape items, where the
        # pupil shades rather than writes (hint contract, `response`, 2026-09-25).
        fill("Put the result over the same {den_lbl}: {step}/{den}.", den_lbl=S(den_lbl, "fill"), step=S(step, "value:result_num"), den=S(den, "value:denominator")),
        fill("The answer is {r_num}/{r_den}.", r_num=S(r_num, "value:result_num", src=('result_num', 'a_num', 'numerator', 'b_num',)), r_den=S(r_den, "value:denominator", src=('result_den', 'denominator',))),
    ]


# ─── DNA instance ─────────────────────────────────────────────────────────────

FRACTIONS_DNA = DNA(
    concept="fractions",
    dna_type="formula",
    answer_formula="answer",
    param_bounds=_PARAM_BOUNDS,
    error_patterns=_ERROR_PATTERNS,
    compatible_formatters=[
        "mcq",
        "cloze",
        "fraction_model_read",
        "fraction_shade",
        # "ordering" is NOT listed here even though fractions.py has a
        # working "order" operation and registry.py's binding for it
        # (guarded off with `False and`) -- see that guard's comment.
        # validate_matrix's §1C exhaustive sweep tries every DNA-declared
        # compatible formatter against every node regardless of what
        # operation that node actually binds, so merely disabling the
        # operation binding wasn't enough to stop §1E's naive (non-
        # fraction-aware) sort check from firing against ordinary
        # identify_name renders too, once "ordering" became a declared
        # compatible formatter at all.
    ],
    requires_context=False,
    visual_home="FractionModel",
    difficulty_axes=_DIFFICULTY_AXES,
)
