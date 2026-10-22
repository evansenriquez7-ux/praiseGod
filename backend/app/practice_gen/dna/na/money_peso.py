"""
DNA: Money / Philippine Peso (Number & Algebra)

Covers MATATAG grades 1–3 money competencies:
  G1 — coins only up to ₱100, no centavos (₱1, ₱5, ₱10, ₱20, ₱50, ₱100)
  G2 — coins + bills up to ₱1000, centavos allowed
  G3 — all Philippine currency up to ₱10000
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Set

from backend.app.practice_gen.dna.base import (
    DNA,
    ErrorPattern,
    VocabGated,
)
from backend.app.practice_gen.slots import E, R, S, derived, derives, fill, join, transform


# ─── Philippine currency denominations ────────────────────────────────────────
# G1: coins only, no centavos
_DENOMS_G1 = [1, 5, 10, 20, 50, 100]

# G2: coins + small bills, centavos allowed (stored as centavos integer: 25 = ₱0.25)
_DENOMS_G2_PESOS    = [1, 5, 10, 20, 50, 100, 200, 500, 1000]
_DENOMS_G2_CENTAVOS = [25, 50]  # ₱0.25, ₱0.50 in centavo units

# G3: all (same as G2 but up to ₱1000 bills)
_DENOMS_G3_PESOS    = [1, 5, 10, 20, 50, 100, 200, 500, 1000]


# ─── param bounds ─────────────────────────────────────────────────────────────
_PARAM_BOUNDS: Dict[str, Dict[str, Any]] = {
    "g1": {"max_total": 100,   "max_items": 4, "allow_centavos": False},
    "g2": {"max_total": 1000,  "max_items": 5, "allow_centavos": True},
    "g3": {"max_total": 10000, "max_items": 6, "allow_centavos": True},
}


# ─── error patterns ───────────────────────────────────────────────────────────
_ERROR_PATTERNS: List[ErrorPattern] = [
    ErrorPattern(
        formula="total - amounts[0]",
        required_concept="money_peso",
        label="ar_wrong_op",
        description="Subtracted first amount instead of adding all amounts.",
    ),
    ErrorPattern(
        formula="total + 1",
        required_concept="money_peso",
        label="ar_off_one",
        description="Off by one peso in the total.",
    ),
    ErrorPattern(
        formula="total - 10",
        required_concept="money_peso",
        label="ar_no_regroup",
        description="Forgot to carry when summing amounts crossing a ten.",
    ),
    ErrorPattern(
        formula="total * 10",
        required_concept="money_peso",
        label="ms_conv_dir",
        description="Confused denomination units (e.g., treated centavos as pesos).",
    ),
]


# ─── difficulty axes ──────────────────────────────────────────────────────────
# ─── difficulty axes ──────────────────────────────────────────────────────────
_DIFFICULTY_AXES: Dict[str, Any] = {
    "number_difficulty": "continuous",
}


# ─── vocab-gated terms ────────────────────────────────────────────────────────
VOCAB_CENTAVO      = VocabGated(requires_vocab="centavo",      preferred="centavo",      fallback="small coin")
VOCAB_DENOMINATION = VocabGated(requires_vocab="denomination", preferred="denomination", fallback="type of coin or bill")
VOCAB_CHANGE       = VocabGated(requires_vocab="change",       preferred="change",       fallback="money back")


# ─── number-to-words helper ───────────────────────────────────────────────────
_ONES = [
    "", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = [
    "", "", "twenty", "thirty", "forty", "fifty",
    "sixty", "seventy", "eighty", "ninety",
]

def num_to_words(n: int) -> str:
    # Every return is a recorded fill (batch H4-0-R2), so a caller's slot can be "fill".
    # Outside 1..10000 this prints the digits; that slot declares the function's own range,
    # so a number it cannot spell escapes by name instead of passing as words.
    if n <= 0 or n > 10000:
        return fill("{n}", n=S(n, R(1, 10000, "num_to_words spells 1 to 10000")))
    if n == 10000:
        return fill("ten thousand")
    parts = []
    thousands = n // 1000
    remainder = n % 1000
    if thousands:
        parts.append(fill("{v} thousand", v=S(_ONES[thousands], "enum:backend.app.practice_gen.dna.na.money_peso._ONES")))
    hundreds = remainder // 100
    remainder = remainder % 100
    if hundreds:
        parts.append(fill("{v} hundred", v=S(_ONES[hundreds], "enum:backend.app.practice_gen.dna.na.money_peso._ONES")))
    if remainder > 0:
        if remainder < 20:
            parts.append(S(_ONES[remainder], "enum:backend.app.practice_gen.dna.na.money_peso._ONES"))
        else:
            tens = remainder // 10
            ones = remainder % 10
            chunk = S(_TENS[tens], "enum:backend.app.practice_gen.dna.na.money_peso._TENS")
            if ones:
                chunk = fill("{chunk}-{v}", chunk=chunk, v=S(_ONES[ones], "enum:backend.app.practice_gen.dna.na.money_peso._ONES"))
            parts.append(chunk)
    return join(" ", parts)


# ─── helpers ──────────────────────────────────────────────────────────────────

def _pick_amounts(
    rng: random.Random,
    denominations: List[int],
    max_total: int,
    max_items: int,
) -> List[int]:
    """Pick a list of denomination values that sum within max_total."""
    for _ in range(200):
        n = rng.randint(2, max_items)
        chosen = [rng.choice(denominations) for _ in range(n)]
        if sum(chosen) <= max_total:
            return chosen
    # Fallback: two smallest denoms
    return [denominations[0], denominations[0]]


# ─── parameter generator ──────────────────────────────────────────────────────

def generate_params(
    grade: int,
    difficulty_profile: Optional[Dict[str, Any]],
    seed: int,
) -> Dict[str, Any]:
    """
    Generate a money problem for the given grade.
    """
    rng = random.Random(seed)
    profile = difficulty_profile or {}

    g_key = f"g{max(1, min(grade, 3))}"
    bounds = _PARAM_BOUNDS[g_key]
    max_items      = bounds["max_items"]
    allow_centavos = bounds["allow_centavos"]

    context = profile.get("context", "pure")
    spine = profile.get("spine", None)

    max_total_prof = profile.get("max_total")
    if max_total_prof is None:
        from backend.app.practice_gen.dna.base import log_interpolate
        diff_scalar = float(profile.get("difficulty_scalar", profile.get("number_difficulty", 0.5)))
        max_total = int(log_interpolate(10, bounds["max_total"], diff_scalar))
    elif isinstance(max_total_prof, float) and 0.0 <= max_total_prof <= 1.0:
        from backend.app.practice_gen.dna.base import log_interpolate
        max_total = int(log_interpolate(10, bounds["max_total"], max_total_prof))
    elif isinstance(max_total_prof, (int, float)):
        max_total = int(max_total_prof)
    elif isinstance(max_total_prof, str):
        legacy_map = {"up_to_100": 100, "up_to_1000": 1000, "up_to_10000": 10000}
        max_total = legacy_map.get(max_total_prof, bounds["max_total"])
    else:
        max_total = bounds["max_total"]

    max_total = max(20, min(max_total, bounds["max_total"]))

    operation_profile = profile.get("operation", "add_amounts")
    if operation_profile == "add":
        operation = "add_amounts"
    elif operation_profile == "subtract":
        operation = "find_change"
    elif operation_profile == "add_or_subtract":
        # Composite scope value (registry.py binds this for competencies
        # that explicitly name BOTH -- e.g. mat_g1_na_q4_6: "addition of
        # money ... or subtraction of money") -- resolved here via the
        # generation seed, same pattern as missing_number.py resolving its
        # own "addition_subtraction" composite scope value.
        operation = "add_amounts" if rng.random() < 0.5 else "find_change"
    else:
        operation = operation_profile
    denom_type = profile.get("denomination_type", "mixed")
    if denom_type == "peso_sub_cases":
        # The registry binds this sentinel for a competency that enumerates the
        # denomination sub-cases it wants: "(centavo coins only, peso coins
        # only, peso bills only, combined peso coins and peso bills)". Pinning
        # one value would leave the others untested, so rotate them by seed and
        # let a node's sample set cover each.
        if allow_centavos and grade > 1:
            denom_type = rng.choice(["centavos_only", "coins_only", "bills_only", "mixed"])
        else:
            denom_type = rng.choice(["coins_only", "bills_only", "mixed"])
        # A formatter that draws only peso faces (compatibility: `denomination_unit:
        # ["peso"]`) has its unit pinned into the profile by the orchestrator when it is
        # requested by name. The pin has to reach the pile, or the request is served a
        # centavo pile it cannot draw (the cap is read from the profile first).
        if profile.get("denomination_unit") == "peso" and denom_type == "centavos_only":
            denom_type = rng.choice(["coins_only", "bills_only", "mixed"])
    elif profile.get("denomination_unit") == "peso" and denom_type == "centavos_only":
        raise ValueError(
            f"money_peso: denomination_type='centavos_only' was requested with "
            f"denomination_unit='peso' pinned (seed {seed}); a centavo pile has no peso face."
        )

    # A centavo pile is denominated in centavos, not pesos. Mixing the two
    # integer scales in one pile is what kept this sub-case out of the DNA:
    # _DENOMS_G2_CENTAVOS stores 25 and 50 meaning P0.25 and P0.50, so dropping
    # them into a peso pool totals them as pesos and labels them "P25". Keeping
    # a centavo pile *homogeneous* avoids that entirely -- every denomination,
    # the total, and every label are centavos -- so the only thing the renderers
    # need is to know which unit they are printing. That is `denomination_unit`.
    denomination_unit = "centavo" if denom_type == "centavos_only" else "peso"
    if denomination_unit == "centavo":
        # max_total arrives in PESOS (the competency ceiling, after difficulty
        # interpolation). It has to be re-expressed in centavos before it can
        # cap a centavo pile: interpolation can hand down a peso ceiling below
        # 50, and the smallest possible centavo pile is two 25c coins = 50, so
        # a raw peso cap left `candidates` empty and every centavo item fell to
        # the "two of the smallest denomination" fallback -- five sampled seeds
        # all rendered the identical "2 25c coins". Convert, then cap for
        # countability so a P1000 ceiling does not authorise forty coins.
        max_total = max(50, min(max_total * 100, 500))
    num_diff_scalar = float(profile.get("number_difficulty", 0.5))

    if grade == 1 or not allow_centavos:
        denom_pool = _DENOMS_G1
    else:
        denom_pool = _DENOMS_G3_PESOS

    if denom_type == "centavos_only":
        denom_pool = list(_DENOMS_G2_CENTAVOS)
    elif denom_type == "coins_only":
        # The coin/bill boundary is defined twice and the two disagreed: the
        # render label is `is_bill = denom >= 20` (here and in
        # base_generator), so P20 is written as "1 P20 bill" -- while this
        # filter admitted `d <= 20`, putting P20 in the coins-only pool. A
        # "coins only" pile therefore still showed a bill, and blind review
        # counted zero peso-coins-only samples on mat_g2_na_q2_0 even after
        # the sub-case rotation was bound. Use the same boundary the label
        # uses.
        denom_pool = [d for d in denom_pool if d < 20]
        if not denom_pool:
            denom_pool = [1, 5, 10]
    elif denom_type == "bills_only":
        denom_pool = [d for d in denom_pool if d >= 20]
        if not denom_pool:
            denom_pool = [20, 50, 100]

    # The competency's stated ceiling has to be reachable. With ₱1000 as the
    # largest note and a 6-item cap, no pile could exceed ₱6000 against
    # "money ... up to ₱10 000" (mat_g3_na_q2_0), so the top of the range was
    # never exercised (validate_matrix §1A-reach). Allow just enough notes to
    # reach the ceiling, bounded so the pile stays countable.
    if denom_pool:
        notes_needed = -(-max_total // max(denom_pool))  # ceil division
        max_items = max(max_items, min(notes_needed, 12))

    candidates = []
    for _ in range(500):
        # Item count must NOT depend on `context`: the old
        # `if context == "word_problem": n = 2` override both (a) desynced the
        # RNG stream (the discarded randint draw shifted every later
        # rng.choice, so pure and word_problem drew different denominations
        # from the same seed) and (b) altered the core math across a variant,
        # violating pgen_contract.md (variant sensitivity). Draw `n`
        # identically for every context so the operands match.
        n = rng.randint(2, max_items)
        chosen = [rng.choice(denom_pool) for _ in range(n)]
        t = sum(chosen)
        if t <= max_total:
            # All-₱1 picks (e.g. "3 ₱1 coins" → total 3) are LEGITIMATE
            # counting problems and are kept. Whether the total coincides with
            # a count stated in the prompt is a render-time semantic-leak
            # concern (handled via given_values/blank_target + the auditor's
            # explainable-count check), not a reason to drop the combination.
            candidates.append((t, chosen))

    # Uniform denomination draws cluster far below the ceiling — ten picks from
    # ₱1–₱1000 average about ₱2000 — so the top of the range was never even
    # offered to the window picker and scalar 1.0 could not select it. Build a
    # few deliberate near-ceiling piles greedily from the largest note down.
    if denom_pool:
        for target_frac in (1.0, 0.9, 0.8):
            target = int(max_total * target_frac)
            pile: List[int] = []
            remaining = target
            for d in sorted(denom_pool, reverse=True):
                while remaining >= d and len(pile) < 12:
                    pile.append(d)
                    remaining -= d
            if len(pile) >= 2 and sum(pile) <= max_total:
                candidates.append((sum(pile), pile))

    if context == "word_problem" and grade == 1:
        for _ in range(150):
            a_val = rng.choice([2, 5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80])
            b_val = rng.choice([1, 2, 5, 10, 15, 20, 25, 30, 40, 50])
            if a_val + b_val <= max_total:
                candidates.append((a_val + b_val, [a_val, b_val]))

    # A formatter that draws one hop (the number line: `amount_count: [2]`) has the pile
    # size pinned into the profile when it is requested by name; the pile honours it.
    _pinned_count = profile.get("amount_count")
    if isinstance(_pinned_count, int) and not isinstance(_pinned_count, bool):
        candidates = [c for c in candidates if len(c[1]) == _pinned_count]

    if not candidates:
        # Fallback: two of the smallest available denomination.
        fallback_denom = denom_pool[0]
        t = fallback_denom * 2
        candidates.append((t, [fallback_denom, fallback_denom]))

    candidate_pairs = [(c[0], 0) for c in candidates]
    from backend.app.practice_gen.generators.number_difficulty import generate_pair_by_window
    selected_pair = generate_pair_by_window(candidate_pairs, num_diff_scalar, d=5, rng=rng)
    
    matching = [c for c in candidates if c[0] == selected_pair[0]]
    selected_c = rng.choice(matching)
    amounts = selected_c[1]
    total = selected_c[0]

    if operation == "compare":
        if grade == 1:
            denom_choices = [1, 5, 10, 20, 50, 100]
            d1, d2 = rng.sample(denom_choices, 2)
            amounts1 = [d1]
            amounts2 = [d2]
            t1, t2 = d1, d2
            remaining_denoms = [d for d in denom_choices if d not in (d1, d2)]
            amounts3 = [rng.choice(remaining_denoms)]
        else:
            t1, amounts1 = total, amounts
            other_candidates = [c for c in candidates if c[0] != t1]
            if not other_candidates:
                other_candidates = [(t1 + 10, [10])]
            selected_other = rng.choice(other_candidates)
            t2, amounts2 = selected_other[0], selected_other[1]

            third_candidates = [c for c in candidates if c[0] != t1 and c[0] != t2]
            if not third_candidates:
                third_candidates = [(t1 + t2 + 10, [10, 10])]
            selected_third = rng.choice(third_candidates)
            amounts3 = selected_third[1]

        def get_desc(amts):
            from collections import Counter
            counts = Counter(amts)
            parts = []
            for denom in sorted(counts.keys(), reverse=True):
                count = counts[denom]
                # Same unit rule as base_generator's copy of this description:
                # a centavo piece is always a coin and is written "50¢", so the
                # P20 bill/coin threshold must not be applied to it.
                if denomination_unit == "centavo":
                    unit, face = "coin", fill("{denom}¢", denom=S(denom, E(tuple(amts), "the pile get_desc describes")))
                else:
                    unit = "bill" if denom >= 20 else "coin"
                    face = fill("₱{denom}", denom=S(denom, E(tuple(amts), "the pile get_desc describes")))
                if count > 1:
                    unit += "s"
                parts.append(fill("{count} {face} {unit}", count=S(count, R(1, len(amts), "how many of one denomination the pile holds")), face=S(face, "fill"), unit=S(unit, E(("coin", "bill", "coins", "bills"), "coin/bill, singular or plural"))))
            if len(parts) == 1:
                return parts[0]
            elif len(parts) == 2:
                return fill("{v} and {v2}", v=S(parts[0], "fill"), v2=S(parts[1], "fill"))
            else:
                return fill("{join}, and {v}", join=S(join(", ", parts[:-1]), "fill"), v=S(parts[-1], "fill"))

        desc1 = get_desc(amounts1)
        desc2 = get_desc(amounts2)
        desc3 = get_desc(amounts3)

        ask_greater = rng.choice([True, False])
        if ask_greater:
            question = fill("Which has a greater value: {desc1} or {desc2}?", _src=('operation',), desc1=S(desc1, "fill"), desc2=S(desc2, "fill"))
            if t1 > t2:
                correct_ans = desc1
                distractors = [desc2, fill("They are equal", _src=('operation',)), desc3]
            else:
                correct_ans = desc2
                distractors = [desc1, fill("They are equal", _src=('operation',)), desc3]
        else:
            question = fill("Which has a smaller value: {desc1} or {desc2}?", _src=('operation',), desc1=S(desc1, "fill"), desc2=S(desc2, "fill"))
            if t1 < t2:
                correct_ans = desc1
                distractors = [desc2, fill("They are equal", _src=('operation',)), desc3]
            else:
                correct_ans = desc2
                distractors = [desc1, fill("They are equal", _src=('operation',)), desc3]

        return {
            "blank_target": "answer",
            "amounts": amounts1,
            "total": t1,
            "operation": "compare",
            "context": context,
            "question": question,
            "answer": correct_ans,
            "distractors": distractors
        }

    elif operation == "read_write":
        if grade == 1:
            task = rng.choice(["recognize_coin", "recognize_bill", "words_to_numeral", "numeral_to_words", "symbols"])
            total_rw = rng.choice([5, 10, 20, 50, 100])
        elif grade == 2:
            task = rng.choice(["words_to_numeral", "numeral_to_words", "symbols"])
            total_rw = rng.choice([20, 50, 100, 200, 500, 1000])
        else:
            task = rng.choice(["words_to_numeral", "numeral_to_words", "symbols"])
            total_rw = rng.randint(20, 9999)

        if task == "recognize_coin":
            coins = [1, 5, 10, 20]
            denom = rng.choice(coins)
            question = fill("A coin marked with the number {denom} is shown. What coin is it?", _src=('operation',), denom=S(denom, E(tuple(coins), "the coins bank")))
            correct_ans = fill("₱{denom} coin", _src=('operation',), denom=S(denom, E(tuple(coins), "the coins bank")))
            wrong_denoms = [d for d in coins if d != denom]
            distractors = [fill("₱{d} coin", _src=('operation',), d=S(d, E(tuple(coins), "the coins bank"))) for d in wrong_denoms[:3]]
        elif task == "recognize_bill":
            bills = [20, 50, 100]
            denom = rng.choice(bills)
            question = fill("A bill marked with the number {denom} is shown. What bill is it?", _src=('operation',), denom=S(denom, E(tuple(bills), "the bills bank")))
            correct_ans = fill("₱{denom} bill", _src=('operation',), denom=S(denom, E(tuple(bills), "the bills bank")))
            wrong_denoms = [d for d in bills if d != denom] + [10]
            distractors = [fill("₱{d} bill", _src=('operation',), d=S(d, E(tuple(bills), "the bills bank"))) if d >= 20 else fill("₱{d} coin", _src=('operation',), d=S(d, E((10,), "the ₱10 coin added as a distractor"))) for d in wrong_denoms[:3]]
        elif task == "numeral_to_words":
            words = num_to_words(total_rw)
            question = fill("How is ₱{total_rw} written in words?", _src=('operation',), total_rw=S(total_rw, "value:total"))
            correct_ans = fill("{words} pesos", _src=('operation',), words=S(words, "fill"))
            wrong_total1 = total_rw + rng.choice([10, 5, 20, 100])
            wrong_total2 = total_rw - rng.choice([10, 5, 2, 50])
            if wrong_total2 <= 0:
                wrong_total2 = total_rw + 50
            # The centavos trap only where centavos are taught: Grade 1 "Recognize coins
            # (excluding centavo coins)" lists 'centavo' NOT_YET_KNOWN (§1D, owner ruling
            # 68), so it gets an off-by-one peso amount instead.
            third = (fill("{words} centavos", _src=('operation',), words=S(words, "fill"))
                     if allow_centavos else
                     fill("{num_to_words} pesos", _src=('operation',), num_to_words=S(num_to_words(total_rw + 1), "fill")))
            distractors = [
                fill("{num_to_words} pesos", _src=('operation',), num_to_words=S(num_to_words(wrong_total1), "fill")),
                fill("{num_to_words} pesos", _src=('operation',), num_to_words=S(num_to_words(wrong_total2), "fill")),
                third,
            ]
        elif task == "words_to_numeral":
            words = num_to_words(total_rw)
            question = fill("How is '{words} pesos' written using the peso symbol?", _src=('operation',), words=S(words, "fill"))
            correct_ans = fill("₱{total_rw}", _src=('operation',), total_rw=S(total_rw, "value:total"))
            distractors = [
                fill("₱{v}", _src=('operation',), v=derived(total_rw * 10, src=('total',), why="arithmetic")),
                fill("₱{v}", _src=('operation',), v=derived(total_rw - 5 if total_rw > 5 else total_rw + 5, src=('total',), why="arithmetic")),
                fill("{total_rw}¢", _src=('operation',), total_rw=S(total_rw, "value:total"))
            ]
        else: # symbols
            g3_sub = rng.choice(["peso_decimal", "centavo_sign", "php_code"]) if grade == 3 else "php_code"
            if g3_sub == "peso_decimal":
                cents = [25, 50]
                cent_choice = rng.choice(cents)
                question = fill("How is {cent_choice} centavos written as a decimal of a peso using the ₱ symbol?", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank")))
                correct_ans = fill("₱0.{cent_choice}", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank")))
                distractors = [
                    fill("₱{cent_choice}", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank"))),
                    fill("₱0.0{cent_choice}", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank"))),
                    fill("{cent_choice}¢", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank")))
                ]
            elif g3_sub == "centavo_sign":
                cents = [25, 50]
                cent_choice = rng.choice(cents)
                question = fill("How is ₱0.{cent_choice} written using the centavo sign?", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank")))
                correct_ans = fill("{cent_choice}¢", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank")))
                distractors = [
                    fill("₱{cent_choice}", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank"))),
                    fill("{cent_choice} pesos", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank"))),
                    fill("₱0.0{cent_choice}", _src=('operation',), cent_choice=S(cent_choice, E(tuple(cents), "the cents bank"))),
                ]
            else:
                question = fill("How is ₱{total_rw} written using the currency code PhP?", _src=('operation',), total_rw=S(total_rw, "value:total"))
                correct_ans = fill("PhP {total_rw}", _src=('operation',), total_rw=S(total_rw, "value:total"))
                distractors = [
                    fill("₱{total_rw}", _src=('operation',), total_rw=S(total_rw, "value:total")),
                    fill("PhP{total_rw}c", _src=('operation',), total_rw=S(total_rw, "value:total")),
                    fill("{total_rw} PhP", _src=('operation',), total_rw=S(total_rw, "value:total"))
                ]
        return {
            "blank_target": "answer",
            "amounts": [total_rw],
            "total": total_rw,
            "operation": "read_write",
            "context": context,
            "question": question,
            "answer": correct_ans,
            "distractors": distractors
        }

    # Owner ruling 41: every amount is denominated in the chosen unit.
    derives("amounts", src=("denomination_unit",))
    result_dict = {
        "blank_target": "result",
        "amounts":            amounts,
        "denominations_used": amounts,
        "total":              total,
        "operation":          operation,
        "context":            context,
        # Which unit every amount in this item is denominated in. The renderers
        # print "P50 bill" / "P5 coin" for pesos and "50c coin" for centavos;
        # without this they would label a 50-centavo coin "P50".
        "denomination_unit":  denomination_unit,
    }

    if operation == "find_change":
        # For find_change: the two amounts represent paid & cost;
        # the answer is the change = paid - cost.
        paid = max(amounts[0], amounts[1]) if len(amounts) >= 2 else amounts[0]
        cost = min(amounts[0], amounts[1]) if len(amounts) >= 2 else 0
        change = paid - cost
        if change <= 0:
            # Ensure paid > cost by forcing it
            cost = paid - rng.randint(1, max(1, paid - 1))
            change = paid - cost
        result_dict["a"] = paid
        result_dict["b"] = cost
        result_dict["result"] = change
        result_dict["amounts"] = [paid, cost]  # override amounts so hints are correct
    else:
        # add_amounts / identify_value: correct answer is the sum (total)
        result_dict["result"] = total
        result_dict["a"] = amounts[0] if amounts else 0
        result_dict["b"] = amounts[1] if len(amounts) > 1 else amounts[0] if amounts else 0

    # How many amounts the item combines. `a` and `b` are the first two, so only a
    # two-amount item is the hop a + b; compatibility.FORMATTER_VARIANT_SUPPORT keeps the
    # number line to those (2026-10-22: "The dot is at ₱5 and it moves forward ₱5. Which
    # amount will the dot land on?" was keyed ₱30, the total of a five-coin pile -- 77 of
    # 160 money number-line renders across five lcs).
    result_dict["amount_count"] = len(result_dict["amounts"])

    return result_dict


# ─── hint generator ───────────────────────────────────────────────────────────

def generate_hints(
    values: Dict[str, Any],
    cumulative_vocab: Set[str],
) -> List[str]:
    """Return 2–4 step-by-step hints for the given money problem."""
    amounts   = values["amounts"]
    total     = values["total"]
    operation = values["operation"]

    # An amount is written with the peso sign, "₱40". This was VOCAB_PESO -- the WORD "peso"
    # wherever the node knew it, the sign otherwise -- glued to the number, so every lc that
    # knew the word printed "Add peso40 -> running total = peso40": mat_g1_na_q4_4, q4_6,
    # mat_g2_na_q2_0 (40 of 40 student seeds each) and mat_g2_na_q2_2 (16). The sign is the
    # notation taught at mat_g1_na_q4_3 ("Recognize coins ... and their notations"), before
    # every lc these hints serve.
    peso_label   = fill("₱")
    change_label = VOCAB_CHANGE.resolve(cumulative_vocab)

    hints: List[str] = []
    
    if operation == "compare":
        hints.append(fill("Find the total value of the first group of money.", _src=('operation',)))
        hints.append(fill("Find the total value of the second group of money.", _src=('operation',)))
        hints.append(fill("Compare the two values to see which one is greater.", _src=('operation',)))
        return hints

    if operation == "read_write":
        hints.append(fill("Read the number or words given in the question carefully.", _src=('operation',)))
        hints.append(fill("Think about the spelling of number words or the position of the currency symbol.", _src=('operation',)))
        # Centavos only once the node knows the word: mat_g1_na_q4_3 "Recognize coins
        # (excluding centavo coins)" lists 'centavo' NOT_YET_KNOWN (§1D, owner ruling 68).
        if "centavo" in cumulative_vocab:
            hints.append(fill("Remember that pesos use ₱ or PhP, and centavos can be written as a decimal.", _src=('operation',)))
        else:
            hints.append(fill("Remember that pesos use ₱ or PhP.", _src=('operation',)))
        return hints

    # A centavo pile is denominated in centavos (generate_params keeps it homogeneous), and
    # its amounts are written "25¢" -- the stem's own notation ("8 50¢ coins and 2 25¢
    # coins ... in centavos"). These hints wrote every amount with the peso sign, so a
    # 25-centavo coin read "₱25" and the pile summed to "₱450" (mat_g2_na_q2_0, §15 seeds
    # 6, 14, 19; "peso25" before 3090055a).
    centavos = values.get("denomination_unit") == "centavo"

    def _amount(v, slot):
        return fill("{v}¢", _src=('denomination_unit',), v=slot) if centavos else fill("₱{v}", v=slot)

    # Joined as prose, not interpolated as a list: the pupil saw "['peso40', 'peso20']" (§14).
    hints.append(fill("You have these amounts: {v}.", v=S(join(", ", [_amount(a, S(a, E(tuple(amounts), "values['amounts']"), src=("amounts",))) for a in amounts]), "fill")))

    if operation == "add_amounts":
        running = 0
        for i, amt in enumerate(amounts):
            running += amt
            hints.append(fill("Step {v}: Add {amt} → running total = {running}.", _src=('operation',), v=S(i + 1, R(1, len(amounts), "the step number, one per amount")), amt=S(_amount(amt, S(amt, E(tuple(amounts), "values['amounts']"), src=("amounts",))), "fill"), running=S(_amount(running, derived(running, src=("amounts",), why="arithmetic")), "fill")))
        hints.append(fill("The total is {total}.", _src=('operation',), total=S(_amount(total, S(total, "value:total")), "fill")))
    elif operation == "find_change":
        paid = amounts[0]
        cost = amounts[1] if len(amounts) > 1 else total
        chg  = paid - cost
        hints.append(fill("You paid {peso_label}{paid} for an item that costs {peso_label}{cost}.", _src=('operation',), peso_label=S(peso_label, "fill"), paid=S(paid, "value:a", src=('amounts',)), cost=S(cost, "value:b", src=('total', 'amounts',))))
        hints.append(fill("{capitalize} = {peso_label}{paid} − {peso_label}{cost} = {peso_label}{chg}.", _src=('operation',), capitalize=S(transform("capitalize", change_label), "fill"), peso_label=S(peso_label, "fill"), paid=S(paid, "value:a", src=('amounts',)), cost=S(cost, "value:b", src=('total', 'amounts',)), chg=S(chg, "value:result", src=('amounts', 'total',))))
    else:  # identify_value
        hints.append(fill("Look at each {resolve} shown.", resolve=S(VOCAB_DENOMINATION.resolve(cumulative_vocab), "fill")))
        hints.append(fill("Count the total: {join} = {total}.", join=S(join(" + ", [S(a, E(tuple(amounts), "values['amounts']")) for a in amounts]), "fill", src=('amounts',)), total=S(total, "value:total")))

    return hints


# ─── DNA instance ─────────────────────────────────────────────────────────────

MONEY_PESO_DNA = DNA(
    concept="money_peso",
    dna_type="algorithmic",
    answer_formula="sum(amounts)",
    param_bounds=_PARAM_BOUNDS,
    error_patterns=_ERROR_PATTERNS,
    compatible_formatters=[
        "mcq",
        "cloze",
        "peso_money_read",
        "peso_money_build",
    ],
    requires_context=True,
    visual_home="PesoMoney",
    difficulty_axes=_DIFFICULTY_AXES,
)
