"""
fmt_number_bond.py — NumberBond visual formatter

NEW formatter — gap analysis addition (Part-Part-Whole visual).
Does NOT import from visual_skeletons.py.

Shows a number bond: whole circle at top, two part circles branching below.

    [  whole  ]
    /          \\
[part1]    [part2]

One circle is blank; student finds the missing value.

interaction_mode:
    "read" — number bond shown with one blank; student identifies the missing value
    "set"  — student fills in the blank circle

visual_params:
    {
        "whole":          int | None,
        "part1":          int | None,
        "part2":          int | None,
        "blank_position": "whole" | "part1" | "part2",
    }

Correct answer:
    blank "whole"  → part1 + part2
    blank "part1"  → whole - part2
    blank "part2"  → whole - part1

Grade bounds:
    G1 — whole ≤ 20
    G2 — whole ≤ 100
    G3 — whole ≤ 1000

Traps:
    wrong_op   — adds instead of subtracts (or vice versa)
    off_by_one — answer ± 1
    use_whole  — uses whole value as answer (when blank is a part)
"""

import random

from backend.app.practice_gen.dna.base import FormattedProblem, QuestionContext
from backend.app.practice_gen.formatters._distractor_fallback import augment_distractors
from backend.app.practice_gen.formatters._option_order import shuffle_options
from backend.app.practice_gen.slots import E, G, S, derived, fill
from backend.app.practice_gen.formatters._answer_slots import correct_option_key


# ─────────────────────────────────────────────────────────────────────────────
# Grade bounds
# ─────────────────────────────────────────────────────────────────────────────

_WHOLE_MAX = {1: 20, 2: 100, 3: 1000}


def _max_whole(grade: int) -> int:
    return _WHOLE_MAX.get(grade, _WHOLE_MAX[3])


# ─────────────────────────────────────────────────────────────────────────────
# Bond generator
# ─────────────────────────────────────────────────────────────────────────────

def _build_bond(grade: int, diff_level: int, rng: random.Random, blank_position: str) -> dict:
    """
    Generate a number bond for the given grade and blank position.
    """
    max_w = _max_whole(grade)
    # Keep numbers small enough at low difficulty
    if diff_level == 1:
        max_w = max(10, max_w // 4)
    elif diff_level == 2:
        max_w = max(20, max_w // 2)

    whole = rng.randint(2, max_w)
    part1 = rng.randint(1, whole - 1)
    part2 = whole - part1

    if blank_position == "whole":
        return {"whole": None, "part1": part1, "part2": part2, "blank_position": "whole",
                "_whole": whole, "_part1": part1, "_part2": part2}
    if blank_position == "part1":
        return {"whole": whole, "part1": None, "part2": part2, "blank_position": "part1",
                "_whole": whole, "_part1": part1, "_part2": part2}
    return {"whole": whole, "part1": part1, "part2": None, "blank_position": "part2",
            "_whole": whole, "_part1": part1, "_part2": part2}


def _answer_from_bond(bond: dict) -> int:
    bp = bond["blank_position"]
    w, p1, p2 = bond["_whole"], bond["_part1"], bond["_part2"]
    if bp == "whole":
        return w
    if bp == "part1":
        return p1
    return p2


# ─────────────────────────────────────────────────────────────────────────────
# Traps
# ─────────────────────────────────────────────────────────────────────────────

def _build_traps(bond: dict, answer: int, rng: random.Random) -> list:
    """
    Return up to 3 distractor values.

    Traps:
        wrong_op   — student adds both known values regardless of position
        off_by_one — answer ± 1
        use_whole  — uses whole as answer when blank is a part
    """
    traps = []
    seen = {answer}
    w = bond["_whole"]
    p1 = bond["_part1"]
    p2 = bond["_part2"]
    bp = bond["blank_position"]

    # Wrong operation: adds both known values
    if bp in ("part1", "part2"):
        # Student adds instead of subtracts
        known_part = p2 if bp == "part1" else p1
        wrong_op = w + known_part
        if wrong_op not in seen and wrong_op > 0:
            traps.append(wrong_op)
            seen.add(wrong_op)
    else:
        # blank is whole; student subtracts instead of adds
        wrong_op = abs(p1 - p2)
        if wrong_op not in seen and wrong_op > 0:
            traps.append(wrong_op)
            seen.add(wrong_op)

    # Off by one
    for delta in (1, -1):
        candidate = answer + delta
        if candidate > 0 and candidate not in seen:
            traps.append(candidate)
            seen.add(candidate)
        if len(traps) >= 3:
            break

    # Use whole as answer (when blank is a part)
    if bp != "whole" and w not in seen:
        traps.append(w)

    rng.shuffle(traps)
    return traps[:3]


# ─────────────────────────────────────────────────────────────────────────────
# Question text
# ─────────────────────────────────────────────────────────────────────────────

def _stem(bond: dict, interaction_mode: str, cumulative_vocab) -> str:
    # Structured slots (H3-R1, owner ruling 28). A bond built from the DNA's values names
    # the `values` key each position repeats (`_keys`), so the slot is checked against the
    # generated value; a bond from visual_params or `_build_bond` is checked by type only.
    keys = bond.get("_keys", {})

    def num(pos):
        return S(bond[pos], f"value:{keys[pos]}") if pos in keys else S(bond[pos], "num.derived")

    bp = bond["blank_position"]
    if interaction_mode == "set":
        return fill("Fill in the blank in the number bond.")
    if bp == "whole":
        sum_word = "sum" if "sum" in cumulative_vocab else "total"
        return fill("The two parts are {p1} and {p2}. What is the {word}?", p1=num("part1"),
                    p2=num("part2"), word=S(sum_word, G(("sum", "total"), "vocab gate 'sum'", "sum")))
    known_pos = "part2" if bp == "part1" else "part1"
    return fill("The total is {whole} and one part is {part}. What is the other part?",
                whole=num("whole"), part=num(known_pos))


# ─────────────────────────────────────────────────────────────────────────────
# Main formatter
# ─────────────────────────────────────────────────────────────────────────────

def format_number_bond(
    ctx: QuestionContext,
    rng: random.Random,
    interaction_mode: str = "read",
    answer_collection: str = "mcq",
) -> FormattedProblem:
    """
    Build a NumberBond FormattedProblem from a QuestionContext.

    interaction_mode "read":
        Number bond shown with one blank; student identifies the missing value.
    interaction_mode "set":
        Student fills in the blank circle.

    Pulls from ctx.values (addition / missing_number DNAs) when available.
    Keys used: a, b, result, blank_target ("a" | "b" | "result").
    """
    diff_level = 2
    if ctx.difficulty_profile:
        diff_level = min(len(ctx.difficulty_profile) + 1, 4)

    # ── 1. Resolve bond ───────────────────────────────────────────────────────
    if ctx.visual_params and "blank_position" in ctx.visual_params:
        vp_in = ctx.visual_params
        bond = {
            "whole": vp_in.get("whole"),
            "part1": vp_in.get("part1"),
            "part2": vp_in.get("part2"),
            "blank_position": vp_in["blank_position"],
        }
        # Reconstruct private fields for trap generation
        bond["_whole"] = bond["whole"] or (
            (bond["part1"] or 0) + (bond["part2"] or 0)
        )
        bond["_part1"] = bond["part1"] or (bond["_whole"] - (bond["part2"] or 0))
        bond["_part2"] = bond["part2"] or (bond["_whole"] - (bond["part1"] or 0))
    elif ctx.values and "a" in ctx.values:
        a = ctx.values["a"]
        b = ctx.values["b"]
        result = ctx.values.get("result", a + b)
        blank_target = ctx.values.get("blank_target", "result")
        
        # Check if it's subtraction (a - b = result implies a is the whole)
        # We can safely assume if result < a, it's subtraction, but better to check exactly
        is_subtraction = (result == a - b) and (result != a + b or (b == 0 and ctx.spine_id and "sub" in ctx.spine_id))
        if not is_subtraction and ctx.spine_id and "sub" in ctx.spine_id:
             is_subtraction = True
             
        if is_subtraction:
            # For subtraction: a is whole, b is part1, result is part2
            pos_map = {"a": "whole", "b": "part1", "result": "part2"}
            blank_position = pos_map.get(blank_target, "part2")
            bond = {
                "whole": None if blank_position == "whole" else a,
                "part1": None if blank_position == "part1" else b,
                "part2": None if blank_position == "part2" else result,
                "blank_position": blank_position,
                "_whole": a, "_part1": b, "_part2": result,
                # The `values` key each position repeats, for the stem's slots (H3-R1).
                "_keys": {pos: key for pos, key in (("whole", "a"), ("part1", "b"), ("part2", "result"))
                          if key in ctx.values},
            }
        else:
            # For addition: result is whole, a is part1, b is part2
            pos_map = {"result": "whole", "a": "part1", "b": "part2"}
            blank_position = pos_map.get(blank_target, "whole")
            bond = {
                "whole": None if blank_position == "whole" else result,
                "part1": None if blank_position == "part1" else a,
                "part2": None if blank_position == "part2" else b,
                "blank_position": blank_position,
                "_whole": result, "_part1": a, "_part2": b,
                # The `values` key each position repeats, for the stem's slots (H3-R1).
                "_keys": {pos: key for pos, key in (("whole", "result"), ("part1", "a"), ("part2", "b"))
                          if key in ctx.values},
            }
    else:
        blank_position = rng.choice(["whole", "part1", "part2"])
        bond = _build_bond(ctx.grade, diff_level, rng, blank_position)

    answer = _answer_from_bond(bond)

    # ── 2. Build visual_params (no private _keys) ─────────────────────────────
    vp = {
        "whole": bond["whole"],
        "part1": bond["part1"],
        "part2": bond["part2"],
        "blank_position": bond["blank_position"],
    }

    # ── 3. Traps ──────────────────────────────────────────────────────────────
    traps = _build_traps(bond, answer, rng)

    # ── 4. MCQ options ────────────────────────────────────────────────────────
    mcq_options = None
    if answer_collection == "mcq":
        if len(traps) < 3:
            traps = augment_distractors(traps, answer, target=3, max_delta=5)
            if len(traps) < 3:
                raise ValueError(f"Formatter 'number_bond' requires at least 3 unique distractors, but got {len(traps)}")
        all_opts = [answer] + traps[:3]
        shuffle_options(all_opts, ctx.node_id, ctx.seed)
        mcq_options = [
            {"key": chr(ord("A") + i), "value": v, "is_correct": v == answer}
            for i, v in enumerate(all_opts)
        ]
        final_answer = correct_option_key(mcq_options)
    else:
        final_answer = answer

    question_text = _stem(bond, interaction_mode, ctx.cumulative_vocab)
    # "putting_together" joins counting_up (§15, mat_g1_na_q1_7 seed 5): its own "One group
    # has 4 items and another group has 10 items. If you put them together..." is the
    # part-whole story this bond draws, and the generic stem dropped it.
    if ctx.values and ctx.values.get("task_type") in ("counting_up", "putting_together") and ctx.values.get("question"):
        # Same "generic stem drops the task_type's own narration" defect
        # as expanded_form's identical fix just below -- "counting_up"'s
        # "Start at X. Count up Y more..." framing (the ONE strategy
        # mat_g2_na_q1_7's competency names) was silently replaced by this
        # formatter's generic "the two parts are X and Y" stem (blind
        # review: 2/17 samples dropped counting-up framing entirely).
        question_text = ctx.values["question"]
    elif ctx.values and ctx.values.get("task_type") == "expanded_form" and "a_tens" in ctx.values:
        # A number-bond's "whole = part1 + part2" shape already matches
        # expanded_form's a + b = result (part1=a, part2=b) for addition,
        # or a - b = result as whole=a/part1=b/part2=result for
        # subtraction, but the generic stems drop the tens-and-ones
        # decomposition this task_type exists to demonstrate -- same root
        # cause as the identical fix in fmt_true_false.py/fmt_cloze.py/
        # fmt_error_detect.py (see those files' comments).
        from backend.app.practice_gen.dna.na.addition import decompose_to_places
        prefix = fill("{decompose_to_places} {decompose_to_places2} ", _src=('task_type',), decompose_to_places=S(decompose_to_places(ctx.values['a'], "value:a"), "fill"), decompose_to_places2=S(decompose_to_places(ctx.values['b'], "value:b"), "fill"))
        if ctx.dna_concept == "subtraction":
            # Structured slots (H3-R1, owner ruling 28): the same text, built as a fill.
            question_text = fill(
                "{da} {db} Subtract the place values, then find what's left: {stem}", _src=('task_type',),
                da=S(decompose_to_places(ctx.values["a"], "value:a"), "fill"),
                db=S(decompose_to_places(ctx.values["b"], "value:b"), "fill"),
                stem=S(question_text, "fill"))
        elif bond.get("blank_position") == "whole":
            question_text = fill("{prefix}Add the place values, then find the total: {question_text}", _src=('task_type',), prefix=S(prefix, "fill"), question_text=derived(question_text))

    format_data: dict = {"visual_params": vp}
    if mcq_options:
        format_data["mcq_options"] = mcq_options

    return FormattedProblem(
        problem_id=f"{ctx.node_id}_{ctx.seed}_numberbond",
        node_id=ctx.node_id,
        competency_text=ctx.competency_text,
        grade=ctx.grade,
        seed=ctx.seed,
        question_text=question_text,
        correct_answer=final_answer,
        distractors=traps,
        hints=ctx.hints,
        format=f"{interaction_mode}_{answer_collection}",
        format_data=format_data,
        is_visual=True,
        visual_type="NumberBond",
        visual_params=vp,
        interaction_mode=interaction_mode,
        answer_collection=answer_collection,
        difficulty_profile=ctx.difficulty_profile or {},
        difficulty_axes_served=ctx.difficulty_axes_served,
        experience="standard",
        experience_config=None,
        interest_theme=ctx.interest_theme,
        spine_id=ctx.spine_id,
        given_values={k: v for k, v in ctx.values.items() if k != ctx.blank_target} if ctx.values else None,
        blank_target=ctx.blank_target,
    )
