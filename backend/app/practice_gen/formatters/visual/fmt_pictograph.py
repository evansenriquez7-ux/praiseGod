"""
fmt_pictograph.py — Pictograph (picture graph) visual formatter

Produces a FormattedProblem with pictograph visual_params.
Adapted from the BarChart generator in visual_skeletons.py (pictograph mode);
does NOT import from that module.

Grade progression (MATATAG):
    G1: scale=1 (each symbol = 1 item; no scale legend needed)
    G2: scale=2, 5, or 10 (each symbol = N items)

interaction_mode:
    "read" — pictograph shown; student counts/interprets values
    "set"  — student fills in the number of symbols for each category

answer_collection:
    "mcq"            — 4 count choices
    "fill_in_blank"  — student types the count
"""

import random
from typing import List, Optional

from backend.app.practice_gen.dna.base import FormattedProblem, QuestionContext
from backend.app.practice_gen.formatters._distractor_fallback import augment_distractors
from backend.app.practice_gen.formatters._option_order import shuffle_options
from backend.app.practice_gen.slots import E, S, derived, fill, join
from backend.app.practice_gen.formatters._answer_slots import (correct_option_key, distractors_field, member_text)


# ─────────────────────────────────────────────────────────────────────────────
# Symbol and category banks
# ─────────────────────────────────────────────────────────────────────────────

# Each entry: (symbol, title_hint, categories)
_PICTOGRAPH_THEMES = [
    ("🍎", "Paboritong Prutas", ["Mansanas", "Saging", "Mangga", "Ubas"]),
    ("⭐", "Mga Bituin sa Laro", ["Lunes", "Martes", "Miyerkules", "Huwebes", "Biyernes"]),
    ("🐟", "Mga Isdang Nahuli", ["Buwaya", "Isda", "Hipon", "Pusit"]),
    ("📚", "Mga Librong Nabasa", ["Grade 1", "Grade 2", "Grade 3"]),
    ("🌧️", "Mga Ulan sa Buwan", ["Enero", "Pebrero", "Marso", "Abril"]),
    ("🏀", "Mga Puntong Nakuha", ["Lunes", "Martes", "Miyerkules"]),
    ("🌸", "Mga Buklaklak sa Hardin", ["Pula", "Dilaw", "Asul", "Rosas"]),
]


# ─────────────────────────────────────────────────────────────────────────────
# Visual-params builder
# ─────────────────────────────────────────────────────────────────────────────

def _build_visual_params(
    grade: int, diff_level: int, rng: random.Random
) -> dict:
    """
    Build pictograph visual_params.

    visual_params keys:
        categories   — list[str]
        counts       — list[int]  (actual item counts; divide by scale for # symbols)
        scale        — int (items per symbol)
        symbol       — str (emoji or ASCII char)
        title        — str
        ask_category — str | None  (which category is queried in read mode)
        has_scale    — bool
    """
    # Scale selection
    if grade <= 1:
        scale = 1
    elif grade == 2:
        scale = rng.choice([2, 5, 10]) if diff_level >= 2 else rng.choice([2, 5])
    else:
        scale = rng.choice([2, 5, 10])

    # Number of categories
    num_cats = 2 if diff_level == 1 else 3 if diff_level == 2 else 4

    # Theme selection
    theme = rng.choice(_PICTOGRAPH_THEMES)
    symbol, title, cat_pool = theme
    cats = cat_pool[:num_cats]

    # Generate counts that are multiples of scale (so whole symbols)
    max_symbols = 5 if grade <= 2 else 8
    counts = [rng.randint(1, max_symbols) * scale for _ in cats]

    return {
        "categories": cats,
        "counts": counts,
        "scale": scale,
        "symbol": symbol,
        "title": title,
        "ask_category": None,
        "has_scale": scale > 1,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Trap builder
# ─────────────────────────────────────────────────────────────────────────────

def _build_traps(params: dict, rng: random.Random) -> dict:
    traps: dict = {}
    counts: List[int] = params["counts"]
    scale: int = params["scale"]

    if len(counts) >= 2:
        swapped = counts[:]
        idx = rng.randint(0, len(counts) - 2)
        swapped[idx], swapped[idx + 1] = swapped[idx + 1], swapped[idx]
        traps["swapped_adjacent"] = {"values": swapped, "description": "Two adjacent bars swapped"}

    # Forgot scale: student counts symbols instead of items
    if scale > 1:
        raw_symbols = [c // scale for c in counts]
        traps["forgot_scale"] = {
            "values": raw_symbols,
            "description": "Counted symbols, forgot to multiply by scale",
        }

    # Off by one scale step
    off = [max(scale, c - scale) for c in counts]
    traps["off_by_one_symbol"] = {"values": off, "description": "Undercounted by one symbol"}

    return traps


# ─────────────────────────────────────────────────────────────────────────────
# Main formatter
# ─────────────────────────────────────────────────────────────────────────────

def format_pictograph(
    ctx: QuestionContext,
    rng: random.Random,
    interaction_mode: str = "read",
    answer_collection: str = "mcq",
) -> FormattedProblem:
    """
    Build a Pictograph FormattedProblem from a QuestionContext.

    interaction_mode "read":
        Pictograph is shown; student reads the count for a specific category.
    interaction_mode "set":
        Student is given data and must draw the correct number of symbols.

    answer_collection "mcq":
        Four count choices.
    answer_collection "fill_in_blank":
        Student types the item count.
    """
    # ── 1. Resolve visual_params ───────────────────────────────────────────────
    # Where the symbol and scale came from, for the slots that print them (batch H4-0-R2):
    # the DNA's own theme bank and values, or this module's themes when it built the graph.
    if ctx.visual_params and "counts" in ctx.visual_params:
        vp = ctx.visual_params.copy()
        if "symbol" not in vp:
            vp["symbol"] = "🍎"
            vp["title"] = "Pictograph"
            vp["has_scale"] = vp.get("scale", 1) > 1
        symbol_dom = "bank:backend.app.practice_gen.dna.dp.pictographs._THEMES:symbol"
        scale_dom = "value:scale"
    else:
        diff_profile = ctx.difficulty_profile or {}
        diff_level = min(len(diff_profile) + 1, 4) if diff_profile else 2
        vp = _build_visual_params(ctx.grade, diff_level, random.Random(ctx.seed))
        symbol_dom = E(tuple(t[0] for t in _PICTOGRAPH_THEMES), "_PICTOGRAPH_THEMES' symbols")
        scale_dom = E((1, 2, 5, 10), "_build_visual_params' scale choices")

    categories: List[str] = vp["categories"]
    counts: List[int] = vp["counts"]
    scale: int = vp["scale"]

    task_type = vp.get("task_type", ctx.values.get("task_type", "read_value") if ctx.values else "read_value")
    traps = _build_traps(vp, rng)
    ask_idx = 0
    
    if interaction_mode == "read":
        vp["is_read_mode"] = True
        if task_type in ("compare_two", "compare"):
            # Batch H4-0 (ruling 42): the list is recorded as one slot per category.
            cat_slots = [S(c, E(tuple(categories), "the graph's categories")) for c in categories]
            cats_str = (fill("{join} or {v}", join=S(join(", ", cat_slots[:-1]), "fill"), v=cat_slots[-1])
                        if len(categories) > 1 else join("", cat_slots))
            subj = vp.get("subject", "items")
            correct_count = ctx.correct_answer if ctx.correct_answer is not None else (ctx.values.get("answer") if ctx.values else categories[counts.index(max(counts))])
            question_text = fill("Look at the picture graph. Which has the most {subj}: {cats_str}?", subj=S(subj, "bank:backend.app.practice_gen.dna.dp.pictographs._THEMES:subject"), cats_str=S(cats_str, "fill"))
        elif task_type == "find_total":
            correct_count = ctx.correct_answer if ctx.correct_answer is not None else sum(counts)
            subj = vp.get("subject", "items")
            question_text = fill("Look at the picture graph. What is the total number of {subj} shown?", subj=S(subj, "bank:backend.app.practice_gen.dna.dp.pictographs._THEMES:subject"))
        elif task_type == "find_difference":
            comp_a = ctx.values.get("compare_a", categories[0]) if ctx.values else categories[0]
            comp_b = ctx.values.get("compare_b", categories[1]) if ctx.values else categories[1]
            correct_count = ctx.correct_answer if ctx.correct_answer is not None else abs(counts[categories.index(comp_a)] - counts[categories.index(comp_b)])
            question_text = fill("Look at the picture graph. What is the difference between {comp_a} and {comp_b}?", comp_a=S(comp_a, "value:compare_a"), comp_b=S(comp_b, "value:compare_b"))
        else: # read_value
            ask_cat = ctx.values.get("question_category") if ctx.values else None
            if ask_cat in categories:
                ask_idx = categories.index(ask_cat)
            else:
                ask_idx = rng.randint(0, len(categories) - 1)
                ask_cat = categories[ask_idx]
            correct_count = counts[ask_idx]
            vp["ask_category"] = ask_cat
            stem_tpl = vp.get("stem_template") or (ctx.values.get("stem_template") if ctx.values else None)
            ask_slot = S(ask_cat, E(tuple(categories), "the graph's categories"))
            sub_q = fill(stem_tpl, cat=ask_slot) if stem_tpl else fill("How many are in {ask_cat}?", ask_cat=ask_slot)
            if scale > 1:
                question_text = fill("Look at the picture graph. Each {symbol} = {scale}. {sub_q}", symbol=S(vp['symbol'], symbol_dom), scale=S(scale, scale_dom), sub_q=S(sub_q, "fill", src=('stem_template',)))
            else:
                question_text = fill("Look at the picture graph. {sub_q}", sub_q=S(sub_q, "fill", src=('stem_template',)))
    else:
        vp["is_read_mode"] = False
        data_str = join(", ", [fill("{v}: {v2}", v=S(categories[i], E(tuple(categories), "the graph's categories")), v2=S(counts[i], E(tuple(counts), "the graph's counts"))) for i in range(len(categories))])
        if scale > 1:
            frames = [
                fill("Make a picture graph to show: {data_str}. Each {symbol} equals {scale}.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom), scale=S(scale, scale_dom)),
                fill("Look at the data: {data_str}. Draw a picture graph where each {symbol} stands for {scale} items.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom), scale=S(scale, scale_dom)),
                fill("The table shows: {data_str}. Create a picture graph where each {symbol} equals {scale}.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom), scale=S(scale, scale_dom)),
                fill("Complete the picture graph to show: {data_str}. Each {symbol} represents {scale} items.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom), scale=S(scale, scale_dom)),
            ]
            question_text = frames[rng.randint(0, len(frames) - 1)]
        else:
            frames = [
                fill("Make a picture graph to show: {data_str}. Draw one {symbol} for each item.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom)),
                fill("Look at the data: {data_str}. Draw one {symbol} for each item in the picture graph.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom)),
                fill("The survey shows: {data_str}. Make a picture graph by drawing one {symbol} for each item.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom)),
                fill("Complete the picture graph for {data_str}. Draw one {symbol} for each item.", data_str=S(data_str, "fill"), symbol=S(vp['symbol'], symbol_dom)),
            ]
            question_text = frames[rng.randint(0, len(frames) - 1)]
        if (ctx.values or {}).get("task_type") == "present_data":
            # These frames ARE the "present raw data ... in a pictograph" task
            # (mat_g2_dp_q3_0); recorded as derived from it, the text unchanged (§15).
            question_text = fill("{stem}", _src=('task_type',), stem=S(question_text, "fill"))

    # ── 4. Answer collection ──────────────────────────────────────────────────
    mcq_options = None
    if answer_collection == "mcq" and interaction_mode == "read":
        seen = {correct_count}
        distractor_vals = []
        
        if isinstance(correct_count, str):
            # The answer is a category name: use other categories from this graph
            for cat in categories:
                if cat != correct_count and len(distractor_vals) < 3:
                    distractor_vals.append(cat)
                    seen.add(cat)
            
            if len(distractor_vals) < 3:
                flat_bank = []
                for _, _, theme_cats in _PICTOGRAPH_THEMES:
                    flat_bank.extend(theme_cats)
                flat_bank.extend([
                    "apples", "bananas", "mangoes", "grapes", "oranges", "strawberries",
                    "cats", "dogs", "birds", "fish", "rabbits", "turtles",
                    "red", "blue", "green", "yellow", "purple", "orange",
                    "Math", "Science", "English", "Art", "PE", "Music",
                    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
                    "basketball", "volleyball", "swimming", "running", "soccer", "tennis",
                    "roses", "sunflowers", "tulips", "daisies", "orchids", "lilies",
                    "Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5", "Grade 6"
                ])
                clean_bank = []
                for item in flat_bank:
                    if item not in clean_bank:
                        clean_bank.append(item)
                shuffled_bank = clean_bank[:]
                rng.shuffle(shuffled_bank)
                for item in shuffled_bank:
                    if len(distractor_vals) >= 3:
                        break
                    if item not in seen and item.lower() != correct_count.lower():
                        distractor_vals.append(item)
                        seen.add(item)

            if len(distractor_vals) < 3:
                raise ValueError(
                    f"Formatter 'pictograph' requires at least 3 unique distractors, but got {len(distractor_vals)} for correct_count={correct_count}"
                )
        else:
            # The answer is a number
            for t in traps.values():
                tv = t.get("values")
                if isinstance(tv, list) and len(tv) > ask_idx:
                    d = tv[ask_idx]
                    if task_type == "find_total":
                        d = sum(tv)
                    elif task_type == "find_difference":
                        comp_a = ctx.values.get("compare_a", categories[0]) if ctx.values else categories[0]
                        comp_b = ctx.values.get("compare_b", categories[1]) if ctx.values else categories[1]
                        d = abs(tv[categories.index(comp_a)] - tv[categories.index(comp_b)])
                    
                    if d not in seen and d >= 0:
                        seen.add(d)
                        distractor_vals.append(d)
                if len(distractor_vals) == 3:
                    break
            # Pad
            for off in [scale, scale * 2, -scale, scale * 3]:
                if len(distractor_vals) >= 3:
                    break
                candidate = correct_count + off
                if candidate >= 0 and candidate not in seen:
                    seen.add(candidate)
                    distractor_vals.append(candidate)

        all_opts = [correct_count] + distractor_vals[:3]
        # Structured slots (H3-R2): a category option is one of the chart's displayed categories.
        all_opts = [member_text(v, categories, "the chart's displayed categories") for v in all_opts]
        shuffle_options(all_opts, ctx.node_id, ctx.seed)
        mcq_options = [
            {"key": chr(ord("A") + i), "value": v, "is_correct": v == correct_count}
            for i, v in enumerate(all_opts)
        ]
        correct_answer = correct_option_key(mcq_options)
    else:
        if interaction_mode == "read":
            correct_answer = correct_count
        else:
            correct_answer = [c // scale for c in counts] if scale > 0 else counts


    vp["is_pictograph"] = True
    
    # Calculate max_y for BarChartInteractive
    if vp.get("counts"):
        vp["max_y"] = max(vp["counts"]) + (vp.get("scale", 1) * 2)
    elif vp.get("values"):
        vp["max_y"] = max(vp["values"]) + (vp.get("scale", 1) * 2)
    else:
        vp["max_y"] = 10

    format_data: dict = {"visual_params": vp}
    if mcq_options is not None:
        format_data["mcq_options"] = mcq_options

    fmt = f"{interaction_mode}_{answer_collection}"

    return FormattedProblem(
        problem_id=f"{ctx.node_id}_{ctx.seed}_pictograph",
        node_id=ctx.node_id,
        competency_text=ctx.competency_text,
        grade=ctx.grade,
        seed=ctx.seed,
        question_text=question_text,
        correct_answer=correct_answer,
        distractors=distractors_field(ctx),
        hints=ctx.hints,
        format=fmt,
        format_data=format_data,
        is_visual=True,
        visual_type="BarChart",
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
