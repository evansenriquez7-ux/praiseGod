"""
fmt_fraction_model.py — FractionModel visual formatter

NEW formatter — no existing analog in visual_skeletons.py.

Shows a fraction as one of three model types:
    area     — rectangle divided into equal parts, some shaded
    set      — circle groups (objects in groups, some highlighted)
    number_line — fraction marked on a 0–1 or 0–2 number line

interaction_mode:
    "read" — model is shown; student identifies the fraction
    "set"  — student shades the correct number of parts (answer_collection="click")

visual_params:
    {
        "model_type":    "area" | "set" | "number_line",
        "numerator":     int,
        "denominator":   int,
        "total_parts":   int,   # == denominator for area/set
        "shaded_parts":  int,   # == numerator
        "fraction_str":  str,   # e.g. "3/4"
    }

Grade limits:
    G1 — only 1/2 and 1/4 (unit fractions of halves/fourths)
    G2 — unit fractions, denominators 2–8
    G3+ — any proper fraction with denominators 2–10

Traps: swap numerator/denominator, count total parts, count unshaded parts.
"""

import random

from backend.app.practice_gen.dna.base import FormattedProblem, QuestionContext
from backend.app.practice_gen.formatters._distractor_fallback import augment_distractors
from backend.app.practice_gen.formatters._option_order import shuffle_options
from backend.app.practice_gen.slots import E, R, S, derived, fill
from backend.app.practice_gen.formatters._answer_slots import (answer_text, correct_option_key, member_text)


# ─────────────────────────────────────────────────────────────────────────────
# Grade-gated fraction pools
# ─────────────────────────────────────────────────────────────────────────────

# The denominators _pick_fraction draws from, by grade (named so a slot can declare them).
_PICK_DENOMS = {1: [2, 4], 2: [2, 3, 4, 5, 6, 8], 3: [2, 3, 4, 5, 6, 8, 10]}


def _pick_fraction(grade: int, rng: random.Random) -> tuple:
    """
    Return (numerator, denominator) appropriate for the grade.

    G1: unit fractions of halves and fourths (1/2, 1/4) only.
    G2: unit fractions with denominator 2–8.
    G3+: any proper fraction, denominator 2–10.
    """
    if grade <= 1:
        denom = rng.choice(_PICK_DENOMS[1])
        return 1, denom

    if grade == 2:
        denom = rng.choice(_PICK_DENOMS[2])
        return 1, denom

    denom = rng.choice(_PICK_DENOMS[3])
    numer = rng.randint(1, denom - 1)
    return numer, denom


def _pick_model_type(grade: int, rng: random.Random) -> str:
    if grade <= 1:
        return "area"
    return rng.choice(["area", "set", "number_line"])


# ─────────────────────────────────────────────────────────────────────────────
# Traps
# ─────────────────────────────────────────────────────────────────────────────

def _build_traps(numer: int, denom: int, src: tuple) -> list:
    """
    Return up to 3 pedagogically meaningful wrong answers (fraction strings).

    Traps:
        swap_nd        — denominator/numerator (swap)
        count_total    — total parts = denominator (ignores shading)
        count_unshaded — unshaded parts / denominator
        off_by_one_num — (numer ± 1) / denom

    `src` names the values keys numer and denom are read from (batch H4-0-R2): every trap
    numeral is computed from them.
    """
    traps = []
    correct = fill("{numer}/{denom}", numer=derived(numer, src=src, why="arithmetic"), denom=derived(denom, src=src, why="arithmetic"))
    seen = {correct}

    # Swap numerator and denominator
    swap = fill("{denom}/{numer}", denom=derived(denom, src=src, why="arithmetic"), numer=derived(numer, src=src, why="arithmetic")) if numer > 0 else None
    if swap not in seen and numer != denom:
        traps.append(swap)
        seen.add(swap)

    # Count all parts (use denom as "answer")
    total_trap = fill("{denom}/{denom}", denom=derived(denom, src=src, why="arithmetic"))
    if total_trap not in seen:
        traps.append(total_trap)
        seen.add(total_trap)

    # Count unshaded parts -- only meaningful for a proper fraction (a
    # single shape with some parts shaded, some not). For an improper
    # fraction (numer > denom, e.g. 11/3 -- "greater than one" models
    # spanning multiple shapes), every part across every shape IS shaded,
    # so "unshaded" is negative and meaningless as a trap (blind review of
    # mat_g3_na_q4_6: "-8/3" offered as an MCQ option, unreadable/
    # nonsensical for a Grade 3 student who hasn't met negative numbers).
    unshaded = denom - numer
    if unshaded > 0:
        unshaded_str = fill("{unshaded}/{denom}", unshaded=derived(unshaded, src=src, why="arithmetic"), denom=derived(denom, src=src, why="arithmetic"))
        if unshaded_str not in seen and unshaded != numer:
            traps.append(unshaded_str)
            seen.add(unshaded_str)

    # Off by one in numerator
    if numer > 1:
        ob1 = fill("{v}/{denom}", v=derived(numer - 1, src=src, why="arithmetic"), denom=derived(denom, src=src, why="arithmetic"))
        if ob1 not in seen:
            traps.append(ob1)
            seen.add(ob1)

    offset_mult = 1
    while len(traps) < 3:
        for sign in [1, -1]:
            cand_num = numer + (offset_mult * sign)
            if cand_num > 0:
                cand = fill("{cand_num}/{denom}", cand_num=derived(cand_num, src=src, why="arithmetic"), denom=derived(denom, src=src, why="arithmetic"))
                if cand not in seen:
                    traps.append(cand)
                    seen.add(cand)
                    if len(traps) >= 3:
                        break
        offset_mult += 1
        
    return traps[:3]


# ─────────────────────────────────────────────────────────────────────────────
# Question text
# ─────────────────────────────────────────────────────────────────────────────

def _stem(model_type: str, fraction_str: str, interaction_mode: str, operation: str = None) -> str:
    if interaction_mode == "set":
        return fill("Shade the model to show {fraction_str}.", fraction_str=S(fraction_str, "fill"))
    if operation in ("add", "subtract", "add_subtract"):
        # The sum or difference itself, in the stem (2026-10-22, §15): "What is the result
        # of the fraction operation shown?" named neither the fractions nor whether they
        # are added or subtracted -- only the hints did (mat_g3_na_q4_7 seeds 1, 7).
        # `fraction_str` is the payload's own "1/10 + 1/10", a fill from `operation`.
        return fill("What is {expr}? Use the model.", _src=('operation',), expr=S(fraction_str, "fill"))
    if operation == "compare":
        return fill("Look at the fraction models. Compare the fractions: which sign is correct: >, <, or =?")
    if operation == "count_sequence":
        return fill("Look at the fraction sequence. What comes next when counting?")
    model_names = {"area": "shaded picture", "set": "set model", "number_line": "number line"}
    name = model_names.get(model_type, "model")
    return fill("What fraction does the {name} show?", name=S(name, E(tuple(model_names.values()) + ("model",), "model_names, or 'model' for any other model_type"), src=("model_type",)))


# ─────────────────────────────────────────────────────────────────────────────
# Main formatter
# ─────────────────────────────────────────────────────────────────────────────

def format_fraction_model(
    ctx: QuestionContext,
    rng: random.Random,
    interaction_mode: str = "read",
    answer_collection: str = "mcq",
) -> FormattedProblem:
    """
    Build a FractionModel FormattedProblem from a QuestionContext.

    interaction_mode "read":
        Model pre-drawn; student identifies the fraction shown.
    interaction_mode "set":
        Student shades parts of the model to match a given fraction.
        answer_collection is overridden to "click".

    Pulls numerator / denominator from ctx.values when available.
    """
    diff_level = 2
    if ctx.difficulty_profile:
        diff_level = min(len(ctx.difficulty_profile) + 1, 4)

    # ── 1. Resolve fraction ───────────────────────────────────────────────────
    if ctx.visual_params and "numerator" in ctx.visual_params:
        numer = ctx.visual_params["numerator"]
        denom = ctx.visual_params["denominator"]
        model_type = ctx.visual_params.get("model_type", "area")
        numer_dom, denom_dom = "value:numerator", "value:denominator"
    elif ctx.values and "numerator" in ctx.values:
        numer = ctx.values["numerator"]
        denom = ctx.values["denominator"]
        model_type = ctx.values.get("model_type") or _pick_model_type(ctx.grade, rng)
        numer_dom, denom_dom = "value:numerator", "value:denominator"
    else:
        numer, denom = _pick_fraction(ctx.grade, rng)
        model_type = _pick_model_type(ctx.grade, rng)
        numer_dom = R(1, max(1, denom - 1), "_pick_fraction's numerator draw")
        denom_dom = E(tuple(_PICK_DENOMS[1 if ctx.grade <= 1 else 2 if ctx.grade == 2 else 3]), "_PICK_DENOMS for the grade")

    # Enforce grade limits
    if ctx.grade <= 1:
        denom = min(denom, 4) if denom in (2, 4) else 4
        numer = 1
        model_type = "area"

    # The displayed fraction repeats the generated one (batch H4-0-R2): value: domains on the
    # values and visual_params paths, so a fraction the grade clamp above changed escapes.
    fraction_str = fill("{numer}/{denom}", numer=S(numer, numer_dom), denom=S(denom, denom_dom))

    if interaction_mode == "set":
        answer_collection = "click"

    vp = {
        "model_type": model_type,
        "numerator": numer,
        "denominator": denom,
        "total_parts": denom,
        "shaded_parts": numer,
        "fraction_str": fraction_str,
    }
    
    correct_answer = fraction_str

    if ctx.values and ctx.values.get("operation") in ("add", "subtract", "add_subtract"):
        op = ctx.values["operation"]
        if op == "add_subtract":
            op = "add" # fallback if not explicitly chosen
        vp["operation"] = op
        vp["a_numerator"] = ctx.values.get("a_num", numer)
        vp["a_denominator"] = ctx.values.get("a_den", denom)
        vp["b_numerator"] = ctx.values.get("b_num", numer)
        vp["b_denominator"] = ctx.values.get("b_den", denom)
        if "result_num" in ctx.values and "result_den" in ctx.values:
            numer = ctx.values["result_num"]
            denom = ctx.values["result_den"]
        correct_answer = ctx.values.get("result", fraction_str)
        vp["fraction_str"] = fill("{a_numerator}/{a_denominator} {v} {b_numerator}/{b_denominator}", _src=('operation',), a_numerator=S(vp['a_numerator'], "value:a_num"), a_denominator=S(vp['a_denominator'], "value:a_den"), v=S('+' if op == 'add' else '-', E(("+", "-"), "the add and subtract signs")), b_numerator=S(vp['b_numerator'], "value:b_num"), b_denominator=S(vp['b_denominator'], "value:b_den"))
        vp["numerator"] = numer
        vp["denominator"] = denom
        vp["shaded_parts"] = numer
        vp["total_parts"] = denom

    # Mode-signal propagation: the React component reads from `params`
    # (visual_params), so interaction_mode must be shipped inside vp. Without
    # this, components like FractionModelInteractive cannot detect read mode
    # and render an empty/non-shaded visual (frontend audit gap G2).
    vp["interaction_mode"] = interaction_mode
    vp["is_read_only"] = interaction_mode == "read"
    # total_wholes lets the React component pre-render enough bars/circles
    # for improper fractions (e.g. 33/10 -> 4 wholes) without leaking the
    # answer: it is a count of SHAPES, not of shaded parts.
    #
    # The comment above used to end mid-sentence, with no assignment under it --
    # the line had been lost, so every FractionModel payload shipped without
    # total_wholes and the component collapsed wholeUnits to 1 (§9, 7 findings
    # across 3 nodes, "Bug #57"). fmt_fraction_shade.py carries the identical
    # line; this file simply lost it.
    import math as _math
    vp["total_wholes"] = max(1, _math.ceil(numer / denom)) if denom else 1

    dna_question = (ctx.values or {}).get("question")
    dna_ans = (ctx.values or {}).get("answer") or (ctx.values or {}).get("result")
    dna_distractors = (ctx.values or {}).get("distractors")

    if dna_ans is not None:
        correct_answer = answer_text(dna_ans, ctx)   # recorded (H3-R2); same value

    ca_num, ca_den = numer, denom
    # The values keys the trap numerals are computed from (batch H4-0-R2).
    ca_src = ("result_num", "result_den") if "operation" in vp and "result_num" in ctx.values else ("numerator", "denominator")
    if isinstance(correct_answer, str) and "/" in correct_answer:
        try:
            parts = correct_answer.split("/")
            ca_num, ca_den = int(parts[0]), int(parts[1])
            if dna_ans is not None:
                ca_src = ("answer",) if (ctx.values or {}).get("answer") else ("result",)
        except Exception:
            pass

    if dna_distractors:
        traps = [member_text(d, dna_distractors, "values['distractors'] (the DNA's own)")
                 for d in dna_distractors if d != correct_answer]
    else:
        traps = _build_traps(ca_num, ca_den, ca_src)

    seen = {str(correct_answer)}
    unique_traps = []
    for t in traps:
        if str(t) not in seen:
            unique_traps.append(t)
            seen.add(str(t))
    traps = unique_traps

    # ── 4. MCQ options ────────────────────────────────────────────────────────
    mcq_options = None
    if answer_collection == "mcq":
        if len(traps) < 3:
            traps = augment_distractors(traps, correct_answer, target=3, max_delta=5)
            # Re-filter in case augment returned duplicates
            unique_traps = []
            for t in traps:
                if str(t) not in seen:
                    unique_traps.append(t)
                    seen.add(str(t))
            traps = unique_traps
            if len(traps) < 3:
                raise ValueError(f"Formatter 'fraction_model' requires at least 3 unique distractors, but got {len(traps)}")
        all_opts = [correct_answer] + traps[:3]
        shuffle_options(all_opts, ctx.node_id, ctx.seed)
        mcq_options = [
            {"key": chr(ord("A") + i), "value": v, "is_correct": str(v) == str(correct_answer)}
            for i, v in enumerate(all_opts)
        ]
        final_answer = correct_option_key(mcq_options)
    else:
        final_answer = correct_answer

    if dna_question:
        question_text = dna_question
    else:
        question_text = _stem(model_type, vp.get("fraction_str", fraction_str), interaction_mode, vp.get("operation"))

    format_data: dict = {"visual_params": vp}
    if mcq_options:
        format_data["mcq_options"] = mcq_options

    return FormattedProblem(
        problem_id=f"{ctx.node_id}_{ctx.seed}_fractionmodel",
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
        visual_type="FractionModel",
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
