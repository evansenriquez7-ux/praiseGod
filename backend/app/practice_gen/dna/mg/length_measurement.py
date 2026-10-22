"""
DNA: Length Measurement (Measurement & Geometry)

Covers MATATAG grades 1–2 length measurement competencies.
  G1: non-standard units only (paperclips, hands, steps)
  G2: meters and centimeters, simple conversion, comparisons
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.app.practice_gen.dna.base import (
    DNA,
    ErrorPattern,
    VocabGated,
    count_noun,
    linear_interpolate,
    log_interpolate,
)
from backend.app.practice_gen.slots import E, R, S, derived, fill


# ─── composite scope sentinels (owner ruling 67; see DNA.scope_members) ──────
_SCOPE_MEMBERS: Dict[str, Dict[str, Any]] = {
    "task_type": {
        "length_or_distance": ["read_measurement", "distance_between"],
        "measure_compare_or_distance": ["read_measurement", "compare", "distance_between"],
        "compare_length_or_distance": ["compare", "compare_distance"],
    },
}

# ─── param bounds ─────────────────────────────────────────────────────────────
_PARAM_BOUNDS: Dict[str, Dict[str, Any]] = {
    "g1": {
        "length_min": 1,
        "length_max": 12,
        "units": ["paperclips", "hands", "steps", "blocks"],
    },
    "g2": {
        "cm_min": 1,
        # 100, not 500. A 500 cm ceiling let the compare branch render
        # "Which is longer: 409 cm or 237 cm?" -- four metres stated in
        # centimetres, which a blind reviewer flagged twice. A metre stick is the
        # largest tool this grade measures with, so a centimetre reading past 100
        # is a metre reading wearing the wrong unit; the m bounds below cover
        # everything larger.
        "cm_max": 100,
        "m_min": 1,
        "m_max": 100,
    },
}

# Non-standard unit objects used at G1
_NON_STANDARD_UNITS = ["paperclips", "hands", "steps", "blocks", "crayons"]

# Roughly how big each non-standard unit and each measured object is, in cm. Nothing
# renders these numbers -- they exist so a COUNT can be derived rather than drawn.
# Objects and units used to be picked independently, which produced "A shoe is 10
# steps long." and "A book is 60 crayons long.", and in one sample "A crayon is 90
# blocks long. A shoe is 33 blocks long." -- a crayon three shoes long. The count of
# units spanning an object is not free: it is the object divided by the unit.
_NON_STANDARD_UNIT_CM = {
    "paperclips": 3,
    "blocks": 5,
    "crayons": 9,
    "hands": 15,
    "steps": 60,
}
_G1_OBJECT_CM = {
    "a crayon": 9,
    "a pencil": 17,
    "a book": 24,
    "a notebook": 26,
    "a shoe": 26,
}


def _units_spanning(obj: str, unit: str) -> int:
    """How many of `unit` lie along `obj`, never fewer than one."""
    return max(1, round(_G1_OBJECT_CM[obj] / _NON_STANDARD_UNIT_CM[unit]))

# Plausible centimetre ranges for the objects the word problems name. A measured
# length is only believable if it matches the thing being measured, and the numbers
# a child meets here are the size benchmarks they carry forward.
_OBJECT_CM_BANDS = {
    "a crayon":   (6, 12),
    "a pencil":   (10, 20),
    "a spoon":    (12, 20),
    "a ruler":    (15, 30),
    "a book":     (18, 30),
    "a notebook": (20, 30),
    "a shoe":     (20, 30),
}

# Metre-scale objects, kept in their own pool rather than measured in centimetres.
# "a garden path" used to sit in the centimetre table at (30, 100), which is how a
# blind reviewer found "A garden path is 30 cm long." next to a 6 cm crayon: the band
# made the number defensible while the unit stayed wrong. A path is metres.
_OBJECT_M_BANDS = {
    "a rope":         (2, 10),
    "a garden path":  (3, 20),
    "a hallway":      (5, 30),
    "a school fence": (10, 40),
}


def _object_pool(unit_mode: str) -> Dict[str, tuple]:
    """The objects worth measuring in this unit. A pencil is not metres long and a
    hallway is not centimetres long, so the noun follows the unit rather than being
    drawn from one pool and clamped afterwards."""
    return _OBJECT_CM_BANDS if unit_mode == "cm" else _OBJECT_M_BANDS


# ─── error patterns ───────────────────────────────────────────────────────────
_ERROR_PATTERNS: List[ErrorPattern] = [
    ErrorPattern(
        formula="None",
        required_concept="length_measurement",
        label="ms_conv_dir",
        description="Confused conversion direction: multiplied instead of divided (or vice versa) between m and cm.",
    ),
    ErrorPattern(
        formula="None",
        required_concept="length_measurement",
        label="ms_wrong_factor",
        description="Used wrong conversion factor (e.g., 10 instead of 100 between m and cm).",
    ),
    ErrorPattern(
        formula="None",
        required_concept="length_measurement",
        label="ms_perim_area",
        description="Confused measurement of length with area.",
    ),
]


# ─── difficulty axes ──────────────────────────────────────────────────────────
_DIFFICULTY_AXES: Dict[str, Any] = {
    "number_difficulty": "continuous",
}


# ─── vocab-gated terms ────────────────────────────────────────────────────────
VOCAB_CENTIMETER = VocabGated(
    requires_vocab="centimeter",
    preferred="centimeter (cm)",
    fallback="small unit of length",
)
VOCAB_METER = VocabGated(
    requires_vocab="meter",
    preferred="meter (m)",
    fallback="larger unit of length",
)
# The counted forms of the two labels above (count_noun takes the PLURAL and singularises
# it after 1). Counting with the singular label printed "14 meter (m)" (§1J).
VOCAB_CENTIMETERS = VocabGated(
    requires_vocab="centimeter",
    preferred="centimeters (cm)",
    fallback="small units of length",
)
VOCAB_METERS = VocabGated(
    requires_vocab="meter",
    preferred="meters (m)",
    fallback="larger units of length",
)
VOCAB_ESTIMATE = VocabGated(
    requires_vocab="estimate",
    preferred="estimate",
    fallback="make a good guess",
)
VOCAB_LENGTH = VocabGated(
    requires_vocab="length",
    preferred="length",
    fallback="how long",
)


# ─── parameter generator ──────────────────────────────────────────────────────

def _standard_unit_bounds(bounds: Dict[str, Any], unit: str, scalar: float) -> Tuple[int, int]:
    lo_key, hi_key = ("cm_min", "cm_max") if unit == "cm" else ("m_min", "m_max")
    lo, hi = bounds.get(lo_key, 1), bounds.get(hi_key, 100)
    hi = max(lo, int(log_interpolate(lo, hi, scalar)))
    return lo, hi


def generate_params(
    grade: int,
    difficulty_profile: Optional[Dict[str, Any]],
    seed: int,
) -> Dict[str, Any]:
    """
    Returns numeric params used by the ruler_measure formatter or word-problem spine.
    For G1 (non-standard), returns a unit name and integer count.
    For G2, returns cm or m values with optional conversion.
    """
    rng = random.Random(seed)
    profile = difficulty_profile or {}
    g_key = f"g{max(1, min(grade, 2))}"
    bounds = _PARAM_BOUNDS[g_key]

    # unit_type variant values are "cm" / "m" (see VARIANTS_BY_DNA) — standard
    # units are a G2+ competency; requesting them at G1 must fail loudly rather
    # than silently falling through to a mismatched branch (the previous bug:
    # "centimeters"/"meters" never matched "cm"/"m" and fell through to
    # convert_between regardless of what was requested).
    requested_unit_type = profile.get("unit_type")
    if requested_unit_type is not None and requested_unit_type not in ("cm", "m"):
        raise ValueError(
            f"generate_params (length_measurement): unknown unit_type '{requested_unit_type}'."
        )
    if requested_unit_type is not None and grade < 2:
        raise ValueError(
            f"generate_params (length_measurement): unit_type='{requested_unit_type}' (standard units) "
            f"is not available for grade={grade} (G1 uses non-standard units only)."
        )

    task_type = profile.get("task_type", "read_measurement")
    # The Lab narrows a sentinel to the members its formatter can show (owner ruling 67).
    if isinstance(task_type, list):
        task_type = random.Random(seed).choice(task_type)
    if task_type not in (
        "read_measurement", "compare", "convert", "estimate", "choose_unit",
        "distance_between", "equal_length", "length_or_distance",
        "compare_distance", "compare_length_or_distance",
        "measure_compare_or_distance", "solve_problems_non_standard", "solve_word_problem",
    ):
        raise ValueError(
            f"generate_params (length_measurement): unknown task_type '{task_type}'."
        )
    if task_type == "length_or_distance":
        # registry.py sentinel for "measure the length of an object AND
        # the distance between two objects" (mat_g1_mg_q2_0): the
        # competency names two sub-tasks, so alternate between them per
        # seed rather than locking to one.
        task_type = random.Random(seed).choice(_SCOPE_MEMBERS["task_type"]["length_or_distance"])
    if task_type == "measure_compare_or_distance":
        # registry.py sentinel for "Measure AND compare lengths ... and distance in
        # meters" (mat_g2_mg_q2_0): three named sub-tasks, so rotate across all
        # three per seed rather than locking to the read_measurement default.
        task_type = random.Random(seed).choice(
            _SCOPE_MEMBERS["task_type"]["measure_compare_or_distance"]
        )
    if task_type == "compare_length_or_distance":
        # registry.py sentinel for "Compare lengths AND distances"
        # (mat_g1_mg_q2_1): alternate between the two framings per seed.
        task_type = random.Random(seed).choice(_SCOPE_MEMBERS["task_type"]["compare_length_or_distance"])
    # MOVED UP from below the compare_distance branch, where it could never take
    # effect: the redirect ran *after* the branch that handles compare_distance, so a
    # redirected distance_between fell past every handler to the read_measurement
    # return at the bottom. mat_g2_mg_q2_0 rendered "Measure the object. Its length
    # is ___ cm." for 125 of 200 seeds and never once mentioned a distance, though
    # its competency names "distance in meters". Resolving it here, alongside the
    # other sentinels, is the whole fix.
    #
    # Why redirect at all: the distance_between branch below is hardcoded to
    # non-standard units ("hands", "paperclips"), a G1-only framing per MATATAG.
    # compare_distance is the standard-units G2+ version of the same
    # "distance between two objects" skill. Raising instead would fail
    # validate_matrix's §1C sweep, which requires every declared task_type to render
    # for every node mapped to this DNA regardless of grade.
    if task_type == "distance_between" and grade >= 2:
        task_type = "compare_distance"

    if task_type == "convert" and grade < 2:
        raise ValueError(
            f"generate_params (length_measurement): task_type='convert' is not available for grade={grade}."
        )
    if task_type == "choose_unit" and grade < 2:
        raise ValueError(
            f"generate_params (length_measurement): task_type='choose_unit' (m vs cm) is not available for grade={grade}."
        )

    scalar = float(profile.get("difficulty_scalar", profile.get("number_difficulty", 0.5)))
    unit_mode = "non_standard" if grade < 2 else (requested_unit_type or "cm")

    if task_type == "compare":
        # Comparing two lengths needs at least two distinct values to draw from.
        if unit_mode == "non_standard":
            unit = rng.choice(_NON_STANDARD_UNITS)
            l_min, l_max = 2, 9
            val_a = rng.randint(l_min, l_max)
            val_b = rng.randint(l_min, l_max)
            while val_b == val_a:
                val_b = rng.randint(l_min, l_max)
            ask_shorter = rng.random() < 0.5
            answer = min(val_a, val_b) if ask_shorter else max(val_a, val_b)
            other = max(val_a, val_b) if ask_shorter else min(val_a, val_b)
            unit_a = unit[:-1] if val_a == 1 and unit.endswith("s") else unit
            unit_b = unit[:-1] if val_b == 1 and unit.endswith("s") else unit
            dists = [other, answer + 1, max(1, answer - 1)]
            dists = [d for d in dists if d != answer][:3]
            comp_word = "shorter" if ask_shorter else "longer"
            return {
                "blank_target": "answer",
                "value_a": val_a,
                "value_b": val_b,
                "unit": unit,
                "unit_type": unit_mode,
                "task_type": "compare",
                # Declared so the hints conclude in the direction ASKED (hint contract).
                "comparison": comp_word,
                "answer": answer,
                "distractors": dists,
                "question": fill("Which is {comp_word}: {val_a} {unit_a} or {val_b} {unit_b}?", _src=('task_type',), comp_word=S(comp_word, "value:comparison"), val_a=S(val_a, "value:value_a"), unit_a=S(unit_a, "value:unit"), val_b=S(val_b, "value:value_b"), unit_b=S(unit_b, "value:unit")),
            }
        else:
            unit = unit_mode
            lo, hi = _standard_unit_bounds(bounds, unit_mode, scalar)
            hi = max(hi, lo + 1)
            obj_a, obj_b = rng.sample(sorted(_object_pool(unit_mode)), 2)
            def _plausible_val(v: int, obj: str) -> int:
                lo_b, hi_b = _object_pool(unit_mode).get(obj, (5, 50))
                return min(max(v, lo_b), hi_b)
            val_a = _plausible_val(rng.randint(lo, hi), obj_a)
            val_b = _plausible_val(rng.randint(lo, hi), obj_b)
            if val_a == val_b:
                b_lo, b_hi = _object_pool(unit_mode).get(obj_b, (5, 50))
                val_b = val_b + 1 if val_b < b_hi else val_b - 1
                val_b = min(max(val_b, b_lo), b_hi)
            ask_shorter = rng.random() < 0.5
            ans_val = min(val_a, val_b) if ask_shorter else max(val_a, val_b)
            other_val = max(val_a, val_b) if ask_shorter else min(val_a, val_b)
            comp_word = "shorter" if ask_shorter else "longer"
            dists = [other_val, ans_val + 5, max(1, ans_val - 5)]
            dists = [d for d in dists if d != ans_val][:3]
            return {
                "blank_target": "answer",
                "value_a": val_a,
                "value_b": val_b,
                "unit": unit,
                "unit_type": unit_mode,
                "task_type": "compare",
                # Declared so the hints conclude in the direction ASKED (hint contract).
                "comparison": comp_word,
                "answer": ans_val,
                "distractors": dists,
                "question": (
                    fill("{upper}{v} is {val_a} {unit} long. {upper2}{v2} is {val_b} {unit} long. Which length is {comp_word} in {unit}?", _src=('task_type',), upper=S(obj_a[0].upper(), E(tuple(o[0].upper() for o in _object_pool(unit_mode)), "the object pool's initials, upper-cased")), v=S(obj_a[1:], E(tuple(o[1:] for o in _object_pool(unit_mode)), "the object pool, after its initial")), val_a=S(val_a, "value:value_a"), unit=S(unit, "value:unit"), upper2=S(obj_b[0].upper(), E(tuple(o[0].upper() for o in _object_pool(unit_mode)), "the object pool's initials, upper-cased")), v2=S(obj_b[1:], E(tuple(o[1:] for o in _object_pool(unit_mode)), "the object pool, after its initial")), val_b=S(val_b, "value:value_b"), comp_word=S(comp_word, "value:comparison"))
                ),
            }

    if task_type == "compare_distance":
        # "Compare lengths AND distances" (mat_g1_mg_q2_1)
        if unit_mode == "non_standard":
            unit = rng.choice(["steps", "blocks", "hands"])
            l_min, l_max = 2, 9
            val_a = rng.randint(l_min, l_max)
            val_b = rng.randint(l_min, l_max)
            while val_b == val_a:
                val_b = rng.randint(l_min, l_max)
            ask_shorter = rng.random() < 0.5
            answer = min(val_a, val_b) if ask_shorter else max(val_a, val_b)
            other = max(val_a, val_b) if ask_shorter else min(val_a, val_b)
            unit_a = unit[:-1] if val_a == 1 and unit.endswith("s") and unit not in ("cm", "m") else unit
            unit_b = unit[:-1] if val_b == 1 and unit.endswith("s") and unit not in ("cm", "m") else unit
            dists = [other, answer + 1, max(1, answer - 1)]
            dists = [d for d in dists if d != answer][:3]
            comp_word = "shorter" if ask_shorter else "longer"
            return {
                "blank_target": "answer",
                "value_a": val_a,
                "value_b": val_b,
                "unit": unit,
                "unit_type": unit_mode,
                "task_type": "compare_distance",
                # Declared so the hints conclude in the direction ASKED (hint contract).
                "comparison": comp_word,
                "answer": answer,
                "distractors": dists,
                "question": (
                    fill("The distance from the bench to the tree is {val_a} {unit_a}. The distance from the gate to the tree is {val_b} {unit_b}. Which distance is {comp_word}?", _src=('task_type',), val_a=S(val_a, "value:value_a"), unit_a=S(unit_a, "value:unit"), val_b=S(val_b, "value:value_b"), unit_b=S(unit_b, "value:unit"), comp_word=S(comp_word, "value:comparison"))
                ),
            }
        else:
            unit = "m"
            lo, hi = _standard_unit_bounds(bounds, "m", scalar)
            hi = max(hi, lo + 1)
            val_a = rng.randint(lo, hi)
            val_b = rng.randint(lo, hi)
            while val_b == val_a:
                val_b = rng.randint(lo, hi)
            ask_shorter = rng.random() < 0.5
            ans_val = min(val_a, val_b) if ask_shorter else max(val_a, val_b)
            other_val = max(val_a, val_b) if ask_shorter else min(val_a, val_b)
            comp_word = "shorter" if ask_shorter else "longer"
            dists = [other_val, ans_val + 5, max(1, ans_val - 5)]
            dists = [d for d in dists if d != ans_val][:3]
            return {
                "blank_target": "answer",
                "value_a": val_a,
                "value_b": val_b,
                "unit": unit,
                "unit_type": unit_mode,
                "task_type": "compare_distance",
                # Declared so the hints conclude in the direction ASKED (hint contract).
                "comparison": comp_word,
                "answer": ans_val,
                "distractors": dists,
                "question": (
                    fill("The distance from the bench to the tree is {val_a} m. The distance from the gate to the tree is {val_b} m. Which distance is {comp_word} in meters?", _src=('task_type',), val_a=S(val_a, "value:value_a"), val_b=S(val_b, "value:value_b"), comp_word=S(comp_word, "value:comparison"))
                ),
            }

    if task_type == "choose_unit":
        # "Identify and use the appropriate unit (m or cm)" (mat_g2_mg_q2_1)
        cm_scale_items = [
            ("a pencil", 15), ("a crayon", 8), ("a book", 25),
            ("a shoe", 22), ("a spoon", 16), ("an eraser", 5),
            ("a notebook", 24), ("a pencil case", 20)
        ]
        m_scale_items = [
            ("a classroom", 8), ("a hallway", 20), ("a garden", 15),
            ("a basketball court", 28), ("a road", 50), ("a school fence", 30),
            ("a swimming pool", 25), ("a flagpole", 10)
        ]
        distance_pairs = [
            ("the school and the market", 200),
            ("your house and the church", 150),
            ("the classroom and the canteen", 40),
            ("the barangay hall and the plaza", 100),
            ("the gate and the library", 50),
            ("the bench and the playground", 30),
        ]
        
        mode = rng.choice(["item_unit", "distance_unit", "reasonableness_item", "reasonableness_dist"])
        if mode == "distance_unit":
            pair, dist_val = rng.choice(distance_pairs)
            return {
                "blank_target": "answer",
                "item": pair,
                "unit_type": "non_standard",
                "task_type": "choose_unit",
                "answer": "m",
                "distractors": ["cm", "either works", "neither works"],
                "question": fill("Which unit is best to measure the distance between {pair}: centimeters (cm) or meters (m)?", _src=('task_type',), pair=S(pair, "value:item")),
            }
        elif mode == "reasonableness_dist":
            pair, dist_val = rng.choice(distance_pairs)
            return {
                "blank_target": "answer",
                "item": pair,
                "unit_type": "non_standard",
                "task_type": "choose_unit",
                "answer": "m",
                "distractors": ["cm", "either works", "neither works"],
                "question": fill("The distance between {pair} is about {dist_val} ___. Which unit makes the measurement reasonable: cm or m?", _src=('task_type',), pair=S(pair, "value:item"), dist_val=S(dist_val, E(tuple(d for _p, d in distance_pairs), "the distance_pairs bank"))),
            }
        elif mode == "reasonableness_item":
            use_cm = rng.random() < 0.5
            item, item_len = rng.choice(cm_scale_items if use_cm else m_scale_items)
            ans_u = "cm" if use_cm else "m"
            wrong_u = "m" if use_cm else "cm"
            return {
                "blank_target": "answer",
                "item": item,
                "unit_type": "non_standard",
                "task_type": "choose_unit",
                "answer": ans_u,
                "distractors": [wrong_u, "either works", "neither works"],
                "question": fill("{capitalize} has a length of about {item_len} ___. Which unit is correct: cm or m?", _src=('task_type',), capitalize=S(item.capitalize(), E(tuple(i.capitalize() for i, _n in (cm_scale_items if use_cm else m_scale_items)), "the chosen scale-item bank, capitalized")), item_len=S(item_len, E(tuple(n for _i, n in (cm_scale_items if use_cm else m_scale_items)), "the chosen scale-item bank"))),
            }
        else: # item_unit
            use_cm = rng.random() < 0.5
            item, _ = rng.choice(cm_scale_items if use_cm else m_scale_items)
            ans_u = "cm" if use_cm else "m"
            wrong_u = "m" if use_cm else "cm"
            q_frame = rng.choice([
                fill("Which unit would you use to measure the length of {item}: centimeters (cm) or meters (m)?", _src=('task_type',), item=S(item, "value:item")),
                fill("Would you measure the length of {item} in centimeters (cm) or meters (m)?", _src=('task_type',), item=S(item, "value:item")),
                fill("What is the appropriate unit to measure the length of {item}: cm or m?", _src=('task_type',), item=S(item, "value:item"))
            ])
            return {
                "blank_target": "answer",
                "item": item,
                "unit_type": "non_standard",
                "task_type": "choose_unit",
                "answer": ans_u,
                "distractors": [wrong_u, "either works", "neither works"],
                "question": q_frame,
            }

    if task_type == "convert":
        m_to_cm = rng.random() < 0.5
        lo, hi = 1, max(2, int(log_interpolate(1, 20, scalar)))
        if m_to_cm:
            val = rng.randint(lo, hi)
            from_u, to_u, answer = "m", "cm", val * 100
        else:
            val_m = rng.randint(lo, hi)
            val, from_u, to_u, answer = val_m * 100, "cm", "m", val_m
        return {
            "blank_target": "answer",
            "value": val,
            "from_unit": from_u,
            "to_unit": to_u,
            "unit_type": from_u,
            "task_type": "convert",
            "answer": answer,
            "question": fill("Convert {val} {from_u} to {to_u}.", _src=('task_type',), val=S(val, "value:value"), from_u=S(from_u, "value:from_unit"), to_u=S(to_u, "value:to_unit")),
        }

    if task_type == "estimate":
        # "Estimate length using meters or centimeters, and distance using meters" (mat_g2_mg_q2_2)
        estimate_distance = grade >= 2 and rng.random() < 0.5
        if estimate_distance:
            unit_mode = "m"
            unit_label = "m"
            estimate_pairs = [
                "the gate to the flagpole", "the classroom to the canteen",
                "the bench to the mango tree", "the front door to the school fence",
                "the library to the garden"
            ]
            pair = rng.choice(estimate_pairs)
            lo, hi = 10, max(20, int(log_interpolate(10, 60, scalar)))
            length = rng.randint(lo, hi)
            round_unit = 10 if length >= 20 else 5
            if length % round_unit == 0:
                length += 1
            import math
            rounded = math.floor(length / round_unit + 0.5) * round_unit
            dists = [rounded + round_unit, max(round_unit, rounded - round_unit), rounded + 2 * round_unit]
            dists = [d for d in dists if d != rounded][:3]
            return {
                "blank_target": "answer",
                "length": length,
                "unit": unit_label,
                "unit_type": unit_mode,
                "task_type": "estimate",
                "round_to": round_unit,
                "answer": rounded,
                "distractors": dists,
                "question": fill("The distance from {pair} is {length} m. About how many meters is that, rounded to the nearest {round_unit} m?", _src=('task_type',), pair=S(pair, E(tuple(estimate_pairs), "the estimate_pairs bank")), length=S(length, "value:length"), round_unit=S(round_unit, "value:round_to")),
            }
        else:
            use_cm = (requested_unit_type == "cm") or (requested_unit_type is None and rng.random() < 0.6)
            unit_mode = "cm" if use_cm else "m"
            unit_label = unit_mode
            if use_cm:
                obj_specs = [
                    ("a piece of ribbon", 15, 30),
                    ("a notebook", 18, 26),
                    ("a wooden ruler", 15, 30),
                    ("a pencil case", 16, 22),
                    ("a storybook", 20, 28)
                ]
                obj_spec = rng.choice(obj_specs)
                obj, o_lo, o_hi = obj_spec
                length = rng.randint(o_lo, o_hi)
                round_unit = 10 if length >= 20 else 5
                if length % round_unit == 0:
                    length += 1
                import math
                rounded = math.floor(length / round_unit + 0.5) * round_unit
                dists = [rounded + round_unit, max(round_unit, rounded - round_unit), rounded + 2 * round_unit]
                dists = [d for d in dists if d != rounded][:3]
                return {
                    "blank_target": "answer",
                    "length": length,
                    "unit": unit_label,
                    "unit_type": unit_mode,
                    "task_type": "estimate",
                    "round_to": round_unit,
                    "answer": rounded,
                    "distractors": dists,
                    "question": fill("{upper}{v} measures {length} cm. About how many centimeters is that, rounded to the nearest {round_unit} cm?", _src=('task_type',), upper=S(obj[0].upper(), E(tuple(o[0].upper() for o, _lo, _hi in obj_specs), "the obj_specs bank's initials, upper-cased")), v=S(obj[1:], E(tuple(o[1:] for o, _lo, _hi in obj_specs), "the obj_specs bank, after its initial")), length=S(length, "value:length"), round_unit=S(round_unit, "value:round_to")),
                }
            else:
                obj_specs = [
                    ("a garden hose", 10, 25),
                    ("a school fence", 15, 35),
                    ("a garden path", 8, 22),
                    ("a classroom hallway", 12, 30)
                ]
                obj_spec = rng.choice(obj_specs)
                obj, o_lo, o_hi = obj_spec
                length = rng.randint(o_lo, o_hi)
                round_unit = 10 if length >= 20 else 5
                if length % round_unit == 0:
                    length += 1
                import math
                rounded = math.floor(length / round_unit + 0.5) * round_unit
                dists = [rounded + round_unit, max(round_unit, rounded - round_unit), rounded + 2 * round_unit]
                dists = [d for d in dists if d != rounded][:3]
                return {
                    "blank_target": "answer",
                    "length": length,
                    "unit": unit_label,
                    "unit_type": unit_mode,
                    "task_type": "estimate",
                    "round_to": round_unit,
                    "answer": rounded,
                    "distractors": dists,
                    "question": fill("{upper}{v} measures {length} m. About how many meters is that, rounded to the nearest {round_unit} m?", _src=('task_type',), upper=S(obj[0].upper(), E(tuple(o[0].upper() for o, _lo, _hi in obj_specs), "the obj_specs bank's initials, upper-cased")), v=S(obj[1:], E(tuple(o[1:] for o, _lo, _hi in obj_specs), "the obj_specs bank, after its initial")), length=S(length, "value:length"), round_unit=S(round_unit, "value:round_to")),
                }

    if task_type == "distance_between":
        # "the distance between two objects" (mat_g1_mg_q2_0's second named sub-task)
        unit = rng.choice(["steps", "blocks", "hands", "paperclips"])
        max_u = {"steps": 8, "hands": 8, "blocks": 10, "paperclips": 12, "crayons": 6}.get(unit, 8)
        length = rng.randint(2, max_u)
        objs = ["a ball", "a box", "a chair", "a bag", "a desk", "a shelf"]
        obj_a, obj_b = rng.sample(objs, 2)
        unit_word = unit[:-1] if length == 1 and unit.endswith("s") else unit
        dists = [d for d in [length + 1, max(1, length - 1), length + 2, length + 3] if d != length][:3]
        return {
            "blank_target": "answer",
            "length": length,
            "unit": unit,
            "unit_type": "non_standard",
            "task_type": "distance_between",
            "answer": length,
            "distractors": dists,
            "question": (
                fill("{obj_a} and {obj_b} are placed apart. The distance between them is ___ {unit_word}.", _src=('task_type',), obj_a=S(obj_a[0].upper() + obj_a[1:], E(tuple(o[0].upper() + o[1:] for o in objs), "the six objects, sentence-initial")), obj_b=S(obj_b, E(tuple(objs), "the six objects")), unit_word=S(unit_word, "value:unit"))
            ),
        }

    if task_type in ("solve_problems_non_standard", "solve_word_problem") and grade < 2:
        # "Solve problems involving lengths and distances using non-standard units" (mat_g1_mg_q2_2)
        problem_mode = rng.choice(["length_diff", "length_sum", "dist_diff", "dist_sum"])
        if problem_mode == "length_diff":
            obj_pairs = [
                ("a notebook", "a pencil"), ("a book", "a crayon"),
                ("a shoe", "an eraser"), ("a long ribbon", "a short ribbon"),
                ("a stick", "a spoon")
            ]
            obj_a, obj_b = rng.choice(obj_pairs)
            unit = rng.choice(["paperclips", "blocks", "hands"])
            a_lo, a_hi = 4, 9
            len_a = rng.randint(a_lo, a_hi)
            len_b = rng.randint(1, len_a - 1)
            unit_b = unit[:-1] if len_b == 1 and unit.endswith("s") else unit
            ans = len_a - len_b
            word_operands, word_operation, word_measure = (len_a, len_b), "subtract", "length"
            q = fill("{capitalize} is {len_a} {unit} long. {capitalize2} is {len_b} {unit_b} long. How many {unit} longer is {obj_a} than {obj_b}?", _src=('task_type', 'word_measure',), capitalize=S(obj_a.capitalize(), E(tuple(a.capitalize() for a, _b in obj_pairs), "the obj_pairs bank's first objects, capitalized")), len_a=S(len_a, R(a_lo, a_hi, "the longer length's draw bounds")), unit=S(unit, "value:unit"), capitalize2=S(obj_b.capitalize(), E(tuple(b.capitalize() for _a, b in obj_pairs), "the obj_pairs bank's second objects, capitalized")), len_b=S(len_b, R(1, len_a - 1, "the shorter length's draw bounds")), unit_b=S(unit_b, E((count_noun(1, unit), unit), "the unit or its singular (dna.base.count_noun)")), obj_a=S(obj_a, E(tuple(a for a, _b in obj_pairs), "the obj_pairs bank's first objects")), obj_b=S(obj_b, E(tuple(b for _a, b in obj_pairs), "the obj_pairs bank's second objects")))
        elif problem_mode == "length_sum":
            obj_pairs = [
                ("a pencil", "an eraser"), ("a red ribbon", "a blue ribbon"),
                ("a stick", "a marker"), ("a spoon", "a fork")
            ]
            obj_a, obj_b = rng.choice(obj_pairs)
            unit = rng.choice(["paperclips", "blocks"])
            l_lo, l_hi = 2, 5
            len_a = rng.randint(l_lo, l_hi)
            len_b = rng.randint(l_lo, l_hi)
            ans = len_a + len_b
            word_operands, word_operation, word_measure = (len_a, len_b), "add", "length"
            q = fill("{capitalize} is {len_a} {unit} long and {obj_b} is {len_b} {unit} long. If they are placed end to end, what is their total length in {unit}?", _src=('task_type', 'word_measure',), capitalize=S(obj_a.capitalize(), E(tuple(a.capitalize() for a, _b in obj_pairs), "the obj_pairs bank's first objects, capitalized")), len_a=S(len_a, R(l_lo, l_hi, "the lengths' draw bounds")), unit=S(unit, "value:unit"), obj_b=S(obj_b, E(tuple(b for _a, b in obj_pairs), "the obj_pairs bank's second objects")), len_b=S(len_b, R(l_lo, l_hi, "the lengths' draw bounds")))
        elif problem_mode == "dist_diff":
            loc_pairs = [
                ("the door", "the window"), ("the chair", "the bookshelf"),
                ("the reading corner", "the chalkboard"), ("the gate", "the bench")
            ]
            loc_a, loc_b = rng.choice(loc_pairs)
            unit = "steps"
            a_lo, a_hi = 5, 9
            len_a = rng.randint(a_lo, a_hi)
            len_b = rng.randint(1, len_a - 1)
            unit_b = "step" if len_b == 1 else "steps"
            ans = len_a - len_b
            word_operands, word_operation, word_measure = (len_a, len_b), "subtract", "distance"
            q = fill("From the teacher's desk, it is {len_a} steps to {loc_a} and {len_b} {unit_b} to {loc_b}. How many steps farther is {loc_a} than {loc_b}?", _src=('task_type', 'word_measure',), len_a=S(len_a, R(a_lo, a_hi, "the farther distance's draw bounds")), loc_a=S(loc_a, E(tuple(a for a, _b in loc_pairs), "the loc_pairs bank's first places")), len_b=S(len_b, R(1, len_a - 1, "the nearer distance's draw bounds")), unit_b=S(unit_b, E(("step", "steps"), "step or steps, by the count")), loc_b=S(loc_b, E(tuple(b for _a, b in loc_pairs), "the loc_pairs bank's second places")))
        else:  # dist_sum
            loc_pairs = [
                ("the desk to the door", "the door to the window"),
                ("the chair to the desk", "the desk to the shelf"),
                ("the gate to the tree", "the tree to the bench")
            ]
            loc_a, loc_b = rng.choice(loc_pairs)
            unit = "steps"
            l_lo, l_hi = 2, 5
            len_a = rng.randint(l_lo, l_hi)
            len_b = rng.randint(l_lo, l_hi)
            ans = len_a + len_b
            word_operands, word_operation, word_measure = (len_a, len_b), "add", "distance"
            names = ["Ana", "Ben", "Carlo", "Dan", "Elena", "Mia", "Leo"]
            name = rng.choice(names)
            q = fill("{name} walked {len_a} steps from {loc_a}, and then {len_b} steps from {loc_b}. How many steps did {name} walk in all?", _src=('task_type', 'word_measure',), name=S(name, E(tuple(names), "the names bank")), len_a=S(len_a, R(l_lo, l_hi, "the distances' draw bounds")), loc_a=S(loc_a, E(tuple(a for a, _b in loc_pairs), "the loc_pairs bank's first routes")), len_b=S(len_b, R(l_lo, l_hi, "the distances' draw bounds")), loc_b=S(loc_b, E(tuple(b for _a, b in loc_pairs), "the loc_pairs bank's second routes")))

        dists = [d for d in [ans + 1, max(1, ans - 1), ans + 2, ans + 3] if d != ans][:3]
        return {
            "blank_target": "answer",
            "length": ans,
            "unit": unit,
            "unit_type": "non_standard",
            "task_type": task_type,
            # The arithmetic the item asks for, declared so the hints explain
            # THIS problem rather than a ruler reading (hint contract).
            "word_operands": list(word_operands),
            "word_operation": word_operation,
            "word_measure": word_measure,
            "answer": ans,
            "distractors": dists,
            "question": q,
        }

    if task_type == "equal_length":
        # "Identify and draw line segments of equal length using a ruler" (mat_g3_mg_q1_6)
        # Constrain to classroom ruler scale: 2 cm to 12 cm, strictly in cm.
        unit = "cm"
        sub_type = rng.choice(["ruler_read_equality", "draw_from_zero", "draw_from_offset", "identify_matching_segment"])
        len_a = rng.randint(2, 9)
        start_lo, start_hi = 1, 5
        start_b = rng.randint(start_lo, start_hi)

        if sub_type == "ruler_read_equality":
            is_equal = rng.random() < 0.5
            len_b = len_a if is_equal else (len_a + rng.choice([-2, -1, 1, 2]))
            if len_b < 1:
                len_b = len_a + 1
            is_equal = (len_a == len_b)
            end_b = start_b + len_b
            answer = "Yes" if is_equal else "No"
            return {
                "blank_target": "answer",
                "length": len_a,
                "value_a": len_a,
                "value_b": len_b,
                "unit": unit,
                "unit_type": "cm",
                "task_type": "equal_length",
                "sub_task": "ruler_read_equality",
                "answer": answer,
                "distractors": [
                    "No" if answer == "Yes" else "Yes",
                    "Only if both segments start at 0 cm",
                    "Cannot be determined without a set square",
                ],
                "question": (
                    fill("On a ruler, Segment A starts at 0 cm and ends at {len_a} cm. Segment B starts at {start_b} cm and ends at {end_b} cm. Are Segment A and Segment B equal in length?", _src=('task_type',), len_a=S(len_a, "value:value_a"), start_b=S(start_b, R(start_lo, start_hi, "Segment B's start-mark draw bounds")), end_b=S(end_b, R(start_lo + len_b, start_hi + len_b, "Segment B's start-mark draw bounds plus its length")))
                ),
            }

        if sub_type == "draw_from_zero":
            answer = len_a
            dists = [d for d in [len_a + 1, max(1, len_a - 1), len_a + 2, len_a + 3] if d != answer][:3]
            return {
                "blank_target": "answer",
                "length": len_a,
                "unit": unit,
                "unit_type": "cm",
                "task_type": "equal_length",
                "sub_task": "draw_from_zero",
                "answer": answer,
                "distractors": dists,
                "question": (
                    fill("Segment A has a length of {len_a} cm. To draw Segment B equal in length using a ruler starting at the 0 cm mark, at which centimeter mark must Segment B end?", _src=('task_type',), len_a=S(len_a, "value:length"))
                ),
            }

        if sub_type == "draw_from_offset":
            end_b = start_b + len_a
            answer = end_b
            dists = [d for d in [len_a, start_b, end_b + 1, end_b - 1] if d != answer][:3]
            return {
                "blank_target": "answer",
                "length": len_a,
                "unit": unit,
                "unit_type": "cm",
                "task_type": "equal_length",
                "sub_task": "draw_from_offset",
                "answer": answer,
                "distractors": dists,
                "question": (
                    fill("Segment A is {len_a} cm long. If you use a ruler to draw Segment B equal in length starting at the {start_b} cm mark, at which centimeter mark on the ruler must Segment B end?", _src=('task_type',), len_a=S(len_a, "value:length"), start_b=S(start_b, R(start_lo, start_hi, "Segment B's start-mark draw bounds")))
                ),
            }

        # identify_matching_segment
        end_match = start_b + len_a
        start_dom = R(start_lo, start_hi, "the start-mark draw bounds")
        answer = fill("A segment starting at {start_b} cm and ending at {end_match} cm", _src=('task_type',), start_b=S(start_b, start_dom), end_match=S(end_match, R(start_lo + len_a, start_hi + len_a, "the start-mark draw bounds plus Segment A's length")))
        distractors = [
            fill("A segment starting at {start_b} cm and ending at {v} cm", _src=('task_type',), start_b=S(start_b, start_dom), v=S(end_match + 2, R(start_lo + len_a + 2, start_hi + len_a + 2, "the matching end mark plus 2"))),
            fill("A segment starting at {start_b} cm and ending at {max} cm", _src=('task_type',), start_b=S(start_b, start_dom), max=S(max(start_b + 1, end_match - 2), R(start_lo + 1, start_hi + len_a - 1, "a mark after the start and before the matching end"))),
            fill("A segment starting at {v} cm and ending at {v2} cm", _src=('task_type',), v=S(start_b + 1, R(start_lo + 1, start_hi + 1, "the start-mark draw bounds plus 1")), v2=S(end_match + 2, R(start_lo + len_a + 2, start_hi + len_a + 2, "the matching end mark plus 2"))),
        ]
        return {
            "blank_target": "answer",
            "length": len_a,
            "unit": unit,
            "unit_type": "cm",
            "task_type": "equal_length",
            "sub_task": "identify_matching_segment",
            "answer": answer,
            "distractors": distractors,
            "question": (
                fill("Segment A measures {len_a} cm on a ruler. Which of the following describes a line segment that is equal in length to Segment A?", _src=('task_type',), len_a=S(len_a, "value:length"))
            ),
        }

    if unit_mode == "non_standard":
        obj = rng.choice(["a pencil", "a spoon", "a notebook", "a ribbon", "a shoe", "a paintbrush"])
        unit = rng.choice(["paperclips", "blocks", "hands", "crayons"])
        max_u = {"paperclips": 10, "blocks": 8, "crayons": 5, "hands": 4}[unit]
        length = rng.randint(2, max_u)
        dists = [d for d in [length + 1, max(1, length - 1), length + 2, length + 3] if d != length][:3]
        question = fill("How long is {obj}? Give your answer in {unit}.", obj=S(obj, "value:item"), unit=S(unit, "value:unit"))
        if task_type == "read_measurement":
            # "Measure the length of an object" (mat_g1_mg_q2_0) is this question; recorded
            # as derived from the task, the text unchanged (§15, seed 1).
            question = fill("{q}", _src=('task_type',), q=S(question, "fill"))
        return {
            "blank_target": "answer",
            "length": length,
            "unit": unit,
            "item": obj,
            "unit_type": "non_standard",
            "task_type": task_type,
            "answer": length,
            "distractors": dists,
            "question": question,
        }

    if task_type != "convert":
        lo, hi = _standard_unit_bounds(bounds, unit_mode, scalar)
        if unit_mode == "cm":
            lo = max(5, lo)
            hi = min(30, max(15, hi))
        length = rng.randint(lo, hi)
        result = {
            "blank_target": "answer",
            "length": length,
            "unit": unit_mode,
            "unit_type": unit_mode,
            "task_type": task_type,
            "answer": length,
        }
        if profile.get("context") == "word_problem" or task_type == "solve_word_problem":
            # "Solve problems involving length and distance" (mat_g2_mg_q2_3)
            # Alternate across 4 modes: length_sum, length_diff, dist_sum, dist_diff
            mode = rng.choice(["length_sum", "length_diff", "dist_sum", "dist_diff"])
            if mode in ("dist_sum", "dist_diff"):
                places = [
                    "the classroom", "the library", "the canteen",
                    "the playground", "the school gate", "the gym"
                ]
                loc_a, loc_b, loc_c = rng.sample(places, 3)
                names = ["Carlo", "Mia", "Ben", "Liza", "Dan", "Elena", "Renz"]
                name = rng.choice(names)
                d_lo, d_hi = 10, 45
                dist_a = rng.randint(d_lo, d_hi)
                dist_b = rng.randint(d_lo, d_hi)
                if mode == "dist_sum":
                    loc_a, loc_b, loc_c = rng.sample(places, 3)
                    ans = dist_a + dist_b
                    word_operands, word_operation = (dist_a, dist_b), "add"
                    q = (
                        fill("{name} walked {dist_a} m from {loc_a} to {loc_b}, and then walked {dist_b} m from {loc_b} to {loc_c}. What is the total distance {name} walked in meters?", _src=('task_type', 'word_measure',), name=S(name, E(tuple(names), "the names bank")), dist_a=S(dist_a, R(d_lo, d_hi, "the distances' draw bounds")), loc_a=S(loc_a, E(tuple(places), "the places bank")), loc_b=S(loc_b, E(tuple(places), "the places bank")), dist_b=S(dist_b, R(d_lo, d_hi, "the distances' draw bounds")), loc_c=S(loc_c, E(tuple(places), "the places bank")))
                    )
                else:
                    dests = [
                        "the classroom", "the library", "the canteen",
                        "the playground", "the gym", "the science lab", "the garden"
                    ]
                    dest_a, dest_b = rng.sample(dests, 2)
                    longer_val = max(dist_a, dist_b)
                    shorter_val = min(dist_a, dist_b)
                    if longer_val == shorter_val:
                        longer_val += 5
                    ans = longer_val - shorter_val
                    word_operands, word_operation = (longer_val, shorter_val), "subtract"
                    q = (
                        fill("The distance from the school gate to {dest_a} is {longer_val} m. The distance from the school gate to {dest_b} is {shorter_val} m. How many meters farther is {dest_a} than {dest_b}?", _src=('task_type', 'word_measure',), dest_a=S(dest_a, E(tuple(dests), "the dests bank")), longer_val=S(longer_val, R(d_lo, d_hi + 5, "the distances' draw bounds, +5 when the two are equal")), dest_b=S(dest_b, E(tuple(dests), "the dests bank")), shorter_val=S(shorter_val, R(d_lo, d_hi, "the distances' draw bounds")))
                    )
                dists = [ans + 5, max(1, ans - 5), ans + 10]
                dists = [d for d in dists if d != ans][:3]
                result.update({
                    "blank_target": "answer",
                    "length": ans,
                    "unit": "m",
                    "unit_type": "m",
                    "task_type": "solve_word_problem",
                    "word_operands": list(word_operands),
                    "word_operation": word_operation,
                    "word_measure": "distance",
                    "answer": ans,
                    "distractors": dists,
                    "question": q,
                })
            else:
                obj_a, obj_b = rng.sample(sorted(_object_pool(unit_mode)), 2)
                def _plausible(v: int, obj: str) -> int:
                    lo_b, hi_b = _object_pool(unit_mode).get(obj, (5, 50))
                    return min(max(v, lo_b), hi_b)

                val_a = _plausible(length, obj_a)
                val_b = _plausible(rng.randint(lo, hi), obj_b)
                if val_a == val_b:
                    b_lo, b_hi = _object_pool(unit_mode).get(obj_b, (5, 50))
                    val_b = val_b + 1 if val_b < b_hi else val_b - 1
                    val_b = min(max(val_b, b_lo), b_hi)
                result["length"] = val_a
                result["length_b"] = val_b
                if mode == "length_sum":
                    ans = val_a + val_b
                    word_operands, word_operation = (val_a, val_b), "add"
                    q = (
                        fill("{upper}{v} is {val_a} {unit_mode} long. {upper2}{v2} is {val_b} {unit_mode} long. If they are placed end to end, what is their combined length in {unit_mode}?", _src=('task_type', 'word_measure',), upper=S(obj_a[0].upper(), E(tuple(o[0].upper() for o in _object_pool(unit_mode)), "the object pool's initials, upper-cased")), v=S(obj_a[1:], E(tuple(o[1:] for o in _object_pool(unit_mode)), "the object pool, after its initial")), val_a=S(val_a, "value:length"), unit_mode=S(unit_mode, "value:unit_type"), upper2=S(obj_b[0].upper(), E(tuple(o[0].upper() for o in _object_pool(unit_mode)), "the object pool's initials, upper-cased")), v2=S(obj_b[1:], E(tuple(o[1:] for o in _object_pool(unit_mode)), "the object pool, after its initial")), val_b=S(val_b, "value:length_b"))
                    )
                else:
                    longer_obj, longer_val, shorter_obj, shorter_val = (
                        (obj_a, val_a, obj_b, val_b) if val_a > val_b else (obj_b, val_b, obj_a, val_a)
                    )
                    ans = longer_val - shorter_val
                    word_operands, word_operation = (longer_val, shorter_val), "subtract"
                    q = (
                        fill("{upper}{v} is {longer_val} {unit_mode} long. {upper2}{v2} is {shorter_val} {unit_mode} long. How many {unit_mode} longer is {longer_obj} than {shorter_obj}?", _src=('task_type', 'word_measure',), upper=S(longer_obj[0].upper(), E(tuple(o[0].upper() for o in _object_pool(unit_mode)), "the object pool's initials, upper-cased")), v=S(longer_obj[1:], E(tuple(o[1:] for o in _object_pool(unit_mode)), "the object pool, after its initial")), longer_val=S(longer_val, E((val_a, val_b), "the two lengths, length and length_b")), unit_mode=S(unit_mode, "value:unit_type"), upper2=S(shorter_obj[0].upper(), E(tuple(o[0].upper() for o in _object_pool(unit_mode)), "the object pool's initials, upper-cased")), v2=S(shorter_obj[1:], E(tuple(o[1:] for o in _object_pool(unit_mode)), "the object pool, after its initial")), shorter_val=S(shorter_val, E((val_a, val_b), "the two lengths, length and length_b")), longer_obj=S(longer_obj, E(tuple(_object_pool(unit_mode)), "the object pool")), shorter_obj=S(shorter_obj, E(tuple(_object_pool(unit_mode)), "the object pool")))
                    )
                dists = [ans + 5, max(1, ans - 5), ans + 10]
                dists = [d for d in dists if d != ans][:3]
                result.update({
                    "blank_target": "answer",
                    "word_operands": list(word_operands),
                    "word_operation": word_operation,
                    "word_measure": "length",
                    "answer": ans,
                    "distractors": dists,
                    "question": q,
                })
        return result

    # convert_between: give meters, ask for centimeters (or vice versa)
    lo, hi = bounds.get("m_min", 1), min(bounds.get("m_max", 100), 20)
    hi = max(lo, int(linear_interpolate(lo, hi, scalar)))
    length_m = rng.randint(lo, hi)
    direction = rng.choice(["m_to_cm", "cm_to_m"])
    if direction == "m_to_cm":
        return {
        "blank_target": "answer",
            "length": length_m,
            "unit": "m",
            "target_unit": "cm",
            "unit_type": "convert_between",
            "task_type": task_type,
            "answer": length_m * 100,
            "conversion_factor": 100,
            "direction": "m_to_cm",
        }
    else:
        length_cm = length_m * 100
        return {
        "blank_target": "answer",
            "length": length_cm,
            "unit": "cm",
            "target_unit": "m",
            "unit_type": "convert_between",
            "task_type": task_type,
            "answer": length_m,
            "conversion_factor": 100,
            "direction": "cm_to_m",
        }


# ─── hint generator ───────────────────────────────────────────────────────────

def generate_hints(
    values: Dict[str, Any],
    cumulative_vocab: Set[str],
) -> List[str]:
    unit_type = values.get("unit_type", "non_standard")
    task_type = values.get("task_type")
    cm_label = VOCAB_CENTIMETER.resolve(cumulative_vocab)
    m_label  = VOCAB_METER.resolve(cumulative_vocab)
    unit_label = {"cm": cm_label, "m": m_label}
    unit_plural = {"cm": VOCAB_CENTIMETERS.resolve(cumulative_vocab),
                   "m": VOCAB_METERS.resolve(cumulative_vocab)}

    # A local `_sing(unit, count)` used to live here: `unit[:-1]` when the count was 1,
    # with a hand-rolled exception for "cm"/"m". That is the shared inflection rule written
    # a SECOND time, and a second copy is free to disagree with the one §1J imports -- it
    # would have mangled any unit ending in -us/-is/-ss the way `1 hibiscus` -> `1 hibiscu`
    # was mangled in 2026-09-12. Removed 2026-09-21 in favour of `dna.base.count_noun`,
    # which needs no cm/m exception because neither ends in "s". Note the ARGUMENT ORDER is
    # the opposite way round: `count_noun(count, plural)`.
    #
    # Every branch below reads the parameters `generate_params` DECLARED for this item
    # (hint contract, 2026-09-25). Before that, compare items always concluded "the
    # longer ... is <answer>" even when the item asked for the shorter one; the unit
    # label was keyed on `unit_type`, so a metre item was explained in centimetres; and
    # every task this function did not name -- estimation, conversion, word problems --
    # fell through to "Read the measurement on the ruler carefully." on items that
    # show no ruler (blind review of mat_g2_mg_q2_0 / q2_2 / q2_3).

    def _unit_word(unit: str) -> str:
        return unit_label.get(unit, unit)

    def _unit_words(unit: str) -> str:
        """The counted (plural) form; a non-standard unit ("hands") is already plural."""
        return unit_plural.get(unit, unit)

    if task_type in ("compare", "compare_distance"):
        val_a, val_b, answer = values["value_a"], values["value_b"], values["answer"]
        comparison = values["comparison"]
        want = min(val_a, val_b) if comparison == "shorter" else max(val_a, val_b)
        if answer != want:
            raise ValueError(
                f"length_measurement.generate_hints: a '{comparison}' item comparing "
                f"{val_a} and {val_b} serves {answer!r}"
            )
        unit_word = _unit_word(values["unit"])
        unit_words = _unit_words(values["unit"])
        measure = "distance" if task_type == "compare_distance" else "length"
        return [
            fill("Compare {val_a} {count_noun} and {val_b} {count_noun2}.", _src=('task_type',), val_a=S(val_a, "value:value_a"), count_noun=S(count_noun(val_a, unit_words), E((count_noun(1, unit_words), unit_words), "the unit word or its singular (dna.base.count_noun)"), src=('unit',)), val_b=S(val_b, "value:value_b"), count_noun2=S(count_noun(val_b, unit_words), E((count_noun(1, unit_words), unit_words), "the unit word or its singular (dna.base.count_noun)"), src=('unit',))),
            fill("{max} is more than {min}.", _src=('task_type',), max=S(max(val_a, val_b), E((val_a, val_b), "the two compared values")), min=S(min(val_a, val_b), E((val_a, val_b), "the two compared values"))),
            fill("The {comparison} {measure} is {answer} {count_noun}.", _src=('task_type',), comparison=S(comparison, "value:comparison"), measure=S(measure, E(("distance", "length"), "the two compare measures"), src=('task_type',)), answer=S(answer, "value:answer"), count_noun=S(count_noun(answer, unit_words), E((count_noun(1, unit_words), unit_words), "the unit word or its singular (dna.base.count_noun)"), src=('unit',))),
        ]

    if task_type == "equal_length":
        sub_task = values["sub_task"]
        unit_word = _unit_word(values["unit"])
        unit_words = _unit_words(values["unit"])
        length, answer = values["length"], values["answer"]
        if sub_task == "ruler_read_equality":
            val_a, val_b = values["value_a"], values["value_b"]
            return [
                fill("Find how long each segment is: count the units from where it starts to where it ends.", _src=('sub_task', 'task_type',)),
                fill("Segment A is {val_a} {count_noun} long. Segment B is {val_b} {count_noun2} long.", _src=('sub_task', 'task_type',), val_a=S(val_a, "value:value_a"), count_noun=S(count_noun(val_a, unit_words), "fill"), val_b=S(val_b, "value:value_b"), count_noun2=S(count_noun(val_b, unit_words), "fill")),
                fill("Equal length means the same number of units, not the same start and end marks.", _src=('sub_task', 'task_type',)),
                fill("{val_a} and {val_b} are {v}, so the answer is {answer}.", _src=('sub_task', 'task_type',), val_a=S(val_a, "value:value_a"), val_b=S(val_b, "value:value_b"), v=S('the same' if val_a == val_b else 'not the same', E(("the same", "not the same"), "the two equality verdicts")), answer=S(answer, "value:answer")),
            ]
        if sub_task == "draw_from_zero":
            return [
                fill("Segment B must be {length} {count_noun} long, like Segment A.", _src=('sub_task', 'task_type',), length=S(length, "value:length"), count_noun=S(count_noun(length, unit_words), "fill")),
                fill("Starting at the 0 mark, count {length} {count_noun}: Segment B ends at the {answer} mark.", _src=('sub_task', 'task_type',), length=S(length, "value:length"), count_noun=S(count_noun(length, unit_words), "fill"), answer=S(answer, "value:answer")),
            ]
        if sub_task == "draw_from_offset":
            start = answer - length
            return [
                fill("Segment B must be {length} {count_noun} long, like Segment A.", _src=('sub_task', 'task_type',), length=S(length, "value:length"), count_noun=S(count_noun(length, unit_words), "fill")),
                fill("Start at the {start} mark and count on {length}: {start} + {length} = {answer}.", _src=('sub_task', 'task_type',), start=derived(start, src=('answer', 'length'), why="arithmetic"), length=S(length, "value:length"), answer=S(answer, "value:answer")),
            ]
        if sub_task == "identify_matching_segment":
            return [
                fill("The matching segment must be {length} {count_noun} long, like Segment A.", _src=('sub_task', 'task_type',), length=S(length, "value:length"), count_noun=S(count_noun(length, unit_words), "fill")),
                fill("For each choice, count the units from where the segment starts to where it ends.", _src=('sub_task', 'task_type',)),
                fill("Choose the one that is exactly {length} {count_noun} long.", _src=('sub_task', 'task_type',), length=S(length, "value:length"), count_noun=S(count_noun(length, unit_words), "fill")),
            ]
        raise ValueError(f"length_measurement.generate_hints: unknown equal_length sub_task {sub_task!r}")

    if task_type == "distance_between":
        unit = values.get("unit", "units")
        return [
            fill("Count how many {unit} fit in the gap between the two objects.", _src=('task_type',), unit=S(unit, "value:unit")),
            fill("Make sure no gaps or overlaps between the units.", _src=('task_type',)),
            fill("The distance between them is {answer} {count_noun}.", _src=('task_type',), answer=S(values['answer'], "value:answer"), count_noun=S(count_noun(values['answer'], unit), "value:unit")),
        ]

    if task_type in ("solve_problems_non_standard", "solve_word_problem"):
        a, b = values["word_operands"]
        answer = values["answer"]
        unit_word = _unit_word(values["unit"])
        unit_words = _unit_words(values["unit"])
        measure = values["word_measure"]
        if values["word_operation"] == "add":
            return [
                fill("The two {measure}s join together, so add them.", _src=('word_operation', 'task_type',), measure=S(measure, "value:word_measure")),
                fill("{a} + {b} = {answer}.", _src=('word_operation', 'task_type',), a=S(a, E(tuple(values["word_operands"]), "the declared word_operands")), b=S(b, E(tuple(values["word_operands"]), "the declared word_operands")), answer=S(answer, "value:answer")),
                fill("The total {measure} is {answer} {count_noun}.", _src=('word_operation', 'task_type',), measure=S(measure, "value:word_measure"), answer=S(answer, "value:answer"), count_noun=S(count_noun(answer, unit_words), E((count_noun(1, unit_words), unit_words), "the noun or its singular (dna.base.count_noun)"), src=('answer', 'unit',))),
            ]
        return [
            fill("To find how much {v} one is, take the smaller {measure} away from the bigger one.", _src=('task_type',), v=S('farther' if measure == 'distance' else 'longer', E(("farther", "longer"), "the comparative for a distance or a length"), src=('word_measure',)), measure=S(measure, "value:word_measure")),
            fill("{a} - {b} = {answer}.", _src=('task_type',), a=S(a, E(tuple(values["word_operands"]), "the declared word_operands")), b=S(b, E(tuple(values["word_operands"]), "the declared word_operands")), answer=S(answer, "value:answer")),
            # Not "difference": that word is NOT_YET_KNOWN at Grade 1 (§1D).
            fill("So one is {answer} {count_noun} {v} than the other.", _src=('task_type',), answer=S(answer, "value:answer"), count_noun=S(count_noun(answer, unit_words), E((count_noun(1, unit_words), unit_words), "the noun or its singular (dna.base.count_noun)"), src=('answer', 'unit',)), v=S('farther' if measure == 'distance' else 'longer', E(("farther", "longer"), "the comparative for a distance or a length"), src=('word_measure',))),
        ]

    if task_type == "estimate":
        length, step, answer = values["length"], values["round_to"], values["answer"]
        unit_word = _unit_word(values["unit"])
        unit_words = _unit_words(values["unit"])
        low = (length // step) * step
        high = low + step
        if answer not in (low, high):
            raise ValueError(
                f"length_measurement.generate_hints: {length} rounded to the nearest "
                f"{step} lies between {low} and {high}, not at {answer!r}"
            )
        closer = (
            fill("{length} is exactly halfway, so it rounds up to {high}.", _src=('task_type',), length=S(length, "value:length"), high=derived(high, src=('length', 'round_to'), why="arithmetic"))
            if length - low == high - length
            else fill("{length} is closer to {answer}.", _src=('task_type',), length=S(length, "value:length"), answer=S(answer, "value:answer"))
        )
        return [
            fill("Count by {step}s: {length} is between {low} and {high}.", _src=('task_type',), step=S(step, "value:round_to"), length=S(length, "value:length"), low=derived(low, src=('length', 'round_to'), why="arithmetic"), high=derived(high, src=('length', 'round_to'), why="arithmetic")),
            closer,
            fill("So {length} {count_noun} is about {answer} {count_noun2}.", _src=('task_type',), length=S(length, "value:length"), count_noun=S(count_noun(length, unit_words), "fill"), answer=S(answer, "value:answer"), count_noun2=S(count_noun(answer, unit_words), "fill")),
        ]

    if task_type == "choose_unit":
        return [
            fill("Short things, like a pencil or an eraser, are measured in {cm_label}.", _src=('task_type',), cm_label=S(cm_label, "fill")),
            fill("Long lengths and distances, like a room or a road, are measured in {m_label}.", _src=('task_type',), m_label=S(m_label, "fill")),
            fill("So the better unit here is {unit_word}.", _src=('task_type',), unit_word=S(_unit_word(values['answer']), "fill")),
        ]

    if task_type == "convert":
        value, answer = values["value"], values["answer"]
        from_word, to_word = _unit_word(values["from_unit"]), _unit_word(values["to_unit"])
        if values["from_unit"] == "m":
            return [
                fill("1 {m_label} is the same length as 100 {cm_label}.", _src=('from_unit', 'task_type',), m_label=S(m_label, "fill"), cm_label=S(cm_label, "fill")),
                fill("Each {m_label} is 100 {cm_label}, so {value} {count_noun} is {answer} {count_noun2}.", _src=('from_unit', 'task_type',), m_label=S(m_label, "fill"), cm_label=S(cm_label, "fill"), value=S(value, "value:value"), count_noun=S(count_noun(value, from_word), E((count_noun(1, from_word), from_word), "the noun or its singular (dna.base.count_noun)")), answer=S(answer, "value:answer"), count_noun2=S(count_noun(answer, to_word), E((count_noun(1, to_word), to_word), "the noun or its singular (dna.base.count_noun)"))),
            ]
        return [
            fill("100 {cm_label} make 1 {m_label}.", _src=('task_type',), cm_label=S(cm_label, "fill"), m_label=S(m_label, "fill")),
            fill("Count the hundreds in {value}: {value} {count_noun} is {answer} {count_noun2}.", _src=('task_type',), value=S(value, "value:value"), count_noun=S(count_noun(value, from_word), E((count_noun(1, from_word), from_word), "the noun or its singular (dna.base.count_noun)")), answer=S(answer, "value:answer"), count_noun2=S(count_noun(answer, to_word), E((count_noun(1, to_word), to_word), "the noun or its singular (dna.base.count_noun)"))),
        ]

    if unit_type == "non_standard":
        unit = values.get("unit", "units")
        return [
            fill("Count how many {unit} fit along the object from end to end.", _src=('unit_type',), unit=S(unit, "value:unit")),
            fill("Make sure no gaps or overlaps between the units.", _src=('unit_type',)),
            fill("The length is {answer} {count_noun}.", _src=('unit_type',), answer=S(values['answer'], "value:answer"), count_noun=S(count_noun(values['answer'], unit), "value:unit")),
        ]

    if unit_type == "convert_between":
        direction = values.get("direction", "m_to_cm")
        if direction == "m_to_cm":
            return [
                fill("1 {m_label} = 100 {cm_label}.", _src=('direction', 'unit_type',), m_label=S(m_label, "fill"), cm_label=S(cm_label, "fill")),
                fill("Multiply {length} × 100 to convert {m_label} to {cm_label}.", _src=('direction', 'unit_type',), length=S(values['length'], "value:length"), m_label=S(m_label, "fill"), cm_label=S(cm_label, "fill")),
                fill("Answer: {answer} {cm_label}.", _src=('direction', 'unit_type',), answer=S(values['answer'], "value:answer"), cm_label=S(cm_label, "fill")),
            ]
        else:
            return [
                fill("100 {cm_label} = 1 {m_label}.", _src=('unit_type',), cm_label=S(cm_label, "fill"), m_label=S(m_label, "fill")),
                fill("Divide {length} ÷ 100 to convert {cm_label} to {m_label}.", _src=('unit_type',), length=S(values['length'], "value:length"), cm_label=S(cm_label, "fill"), m_label=S(m_label, "fill")),
                fill("Answer: {answer} {m_label}.", _src=('unit_type',), answer=S(values['answer'], "value:answer"), m_label=S(m_label, "fill")),
            ]

    if task_type != "read_measurement":
        raise ValueError(
            f"length_measurement.generate_hints: no hint chain for task_type {task_type!r}; "
            f"the ruler-reading chain may only explain a ruler reading"
        )
    return [
        fill("Read the measurement on the ruler carefully."),
        fill("The length is {answer} {count_noun}.", answer=S(values['answer'], "value:answer"), count_noun=S(count_noun(values['answer'], values.get('unit', 'units')), E((count_noun(1, values.get('unit', 'units')), values.get('unit', 'units')), "the noun or its singular (dna.base.count_noun)"), src=('answer', 'unit',))),
    ]


# ─── DNA instance ─────────────────────────────────────────────────────────────

LENGTH_MEASUREMENT_DNA = DNA(
    concept="length_measurement",
    dna_type="algorithmic",
    answer_formula="answer",
    param_bounds=_PARAM_BOUNDS,
    error_patterns=_ERROR_PATTERNS,
    compatible_formatters=["mcq", "cloze", "ruler_measure"],
    requires_context=True,
    visual_home="RulerMeasure",
    difficulty_axes=_DIFFICULTY_AXES,
    scope_members=_SCOPE_MEMBERS,
)
