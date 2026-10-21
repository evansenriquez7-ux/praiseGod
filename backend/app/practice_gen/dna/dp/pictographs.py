"""
DNA: Pictographs (Data & Probability)

Covers MATATAG grades 1–2 pictograph competencies.
  G1: pictograph WITHOUT scale (each picture = 1 item)
  G2: pictograph WITH scale (each picture = N items)
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Set

from backend.app.practice_gen.dna.base import (
    DNA,
    ErrorPattern,
    VocabGated,
)
from backend.app.practice_gen.slots import E, G, S, bank_fields, derived, fill


# ─── composite scope sentinels (owner ruling 67; see DNA.scope_members) ──────
_SCOPE_MEMBERS: Dict[str, Dict[str, Any]] = {
    "scale_type": {"with_or_without_scale": ["no_scale", "scale_2", "scale_5", "scale_10"]},
    "task_type": {
        "present_or_organize": ["present_data", "organize_table"],
        "tabular_and_pictograph": ["read_table", "read_value", "compare_two", "find_total", "find_difference"],
        "read_or_compare": ["read_value", "compare_two", "find_total", "find_difference"],
    },
}

# ─── param bounds ─────────────────────────────────────────────────────────────
_PARAM_BOUNDS: Dict[str, Dict[str, Any]] = {
    "g1": {
        "num_categories_min": 3,
        "num_categories_max": 5,
        "value_min": 1,
        "value_max": 10,
        "scale": 1,
    },
    "g2": {
        "num_categories_min": 3,
        "num_categories_max": 6,
        "value_min": 2,
        "value_max": 50,
        "scale_choices": [2, 5, 10],
    },
}

# Thematic category sets with matched symbol, title, subject noun, and stem template
_THEMES = [
    {
        "categories": ["apples", "bananas", "mangoes", "grapes", "oranges", "strawberries"],
        "symbol": "🍎",
        "title": "Favorite Fruits",
        "subject": "fruits",
        "question_stem": "How many {cat} were counted?",
    },
    {
        "categories": ["cats", "dogs", "birds", "fish", "rabbits", "turtles"],
        "symbol": "🐾",
        "title": "Favorite Pets",
        "subject": "pets",
        "question_stem": "How many pupils chose {cat}?",
    },
    {
        "categories": ["red", "blue", "green", "yellow", "purple", "orange"],
        "symbol": "🎨",
        "title": "Favorite Colors",
        "subject": "colors",
        "question_stem": "How many pupils chose {cat}?",
    },
    {
        "categories": ["Math", "Science", "English", "Art", "PE", "Music"],
        "symbol": "📚",
        "title": "Favorite Subjects",
        "subject": "subjects",
        "question_stem": "How many pupils voted for {cat}?",
    },
    {
        "categories": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
        "symbol": "📖",
        "title": "Books Read",
        "subject": "books read",
        "question_stem": "How many books were read on {cat}?",
    },
    {
        "categories": ["basketball", "volleyball", "swimming", "running", "soccer", "tennis"],
        "symbol": "⚽",
        "title": "Favorite Sports",
        "subject": "sports",
        "question_stem": "How many pupils play {cat}?",
    },
    {
        "categories": ["roses", "sunflowers", "tulips", "daisies", "orchids", "lilies"],
        "symbol": "🌸",
        "title": "Flowers in the Garden",
        "subject": "flowers",
        "question_stem": "How many {cat} are in the garden?",
    },
    {
        "categories": ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5", "Grade 6"],
        "symbol": "⭐",
        "title": "Stars Earned",
        "subject": "stars earned",
        "question_stem": "How many stars were earned by {cat}?",
    },
]
_CATEGORY_SETS = [t["categories"] for t in _THEMES]


# ─── error patterns ───────────────────────────────────────────────────────────
_ERROR_PATTERNS: List[ErrorPattern] = [
    ErrorPattern(
        formula="None",
        required_concept="pictographs",
        label="dp_sum_avg",
        description="Gave the total of all values instead of reading the single requested category.",
    ),
    ErrorPattern(
        formula="None",
        required_concept="pictographs",
        label="dp_mean_median",
        description="Computed the mean (average) instead of reading the actual value from the graph.",
    ),
]


# ─── difficulty axes ──────────────────────────────────────────────────────────
_DIFFICULTY_AXES = [
    {
        "name": "num_categories",
        "label": "Number of Categories",
        "dim_type": "continuous",
        "default_min": 3,
        "default_max": 6,
        "divisions": 4,
    },
    {
        "name": "value_max",
        "label": "Maximum Value per Category",
        "dim_type": "continuous",
        "default_min": 5,
        "default_max": 50,
        "divisions": 5,
    },
]


# ─── vocab-gated terms ────────────────────────────────────────────────────────
VOCAB_PICTOGRAPH = VocabGated(
    requires_vocab="pictograph",
    preferred="pictograph",
    fallback="picture graph",
)
VOCAB_SCALE = VocabGated(
    requires_vocab="scale",
    preferred="scale",
    fallback="what each picture stands for",
)
VOCAB_KEY = VocabGated(
    requires_vocab="key",
    preferred="key",
    fallback="the legend that shows what each picture means",
)
VOCAB_TALLY = VocabGated(
    requires_vocab="tally",
    preferred="tally",
    fallback="count marks",
)

# ─── Simple interview pool (Grade 1 Data Collection: mat_g1_dp_q3_0) ───────────
_INTERVIEW_POOL = [
    # 1. Interview Question Selection
    {
        "question": "Maya wants to collect information about her classmates' favorite fruits. What question should Maya ask in her simple interview?",
        "answer": "What is your favorite fruit?",
        "distractors": ["How old are you?", "What time is it?", "How many shoes do you have?"],
    },
    {
        "question": "Carlo wants to collect data on his friends' favorite colors. What question should Carlo ask in his interview?",
        "answer": "What is your favorite color?",
        "distractors": ["Where is your pencil?", "What day is today?", "How many doors are in the room?"],
    },
    {
        "question": "Sam wants to find out what pets his classmates have at home. What question should Sam ask in his interview?",
        "answer": "What pet do you have at home?",
        "distractors": ["What is your favorite food?", "What time do you wake up?", "How tall is the tree?"],
    },
    {
        "question": "Liza wants to collect data about her classmates' favorite games. What question should Liza ask in her interview?",
        "answer": "What is your favorite game?",
        "distractors": ["What color is your ball?", "How many pencils do you own?", "What time is lunch?"],
    },
    # 2. Topic / Variable Identification (child-friendly wording)
    {
        "question": "Ben asks each classmate: 'What is your favorite color?' What topic is Ben collecting data about in this interview?",
        "answer": "favorite color",
        "distractors": ["favorite food", "how old classmates are", "favorite pet"],
    },
    {
        "question": "Ella asks each friend: 'What pet do you have at home?' What is Ella collecting data about?",
        "answer": "pets at home",
        "distractors": ["favorite toy", "favorite drink", "bedtime"],
    },
    {
        "question": "Dan asks each pupil: 'What is your favorite snack?' What information is Dan collecting in this interview?",
        "answer": "favorite snack",
        "distractors": ["number of bags", "favorite game", "favorite color"],
    },
    # 3. Recording Interview Responses (Tallying and listing)
    {
        "question": "During an interview, 3 classmates answered 'dog'. How should you record 3 tally marks for 'dog'?",
        "answer": "|||",
        "distractors": ["||", "||||", "|"],
    },
    {
        "question": "During an interview, 4 classmates answered 'red'. How should you record 4 tally marks for 'red'?",
        "answer": "||||",
        "distractors": ["|||", "||", "|||||"],
    },
    {
        "question": "In an interview, you ask 4 friends for their favorite fruit: Kim says Apple, Ben says Mango, Dan says Apple, Joy says Apple. How many votes did Apple get?",
        "answer": "3",
        "distractors": ["1", "4", "2"],
    },
    {
        "question": "Rico conducts an interview with 4 classmates: Ana chose blue, Leo chose red, Sam chose blue, Mia chose blue. How many times was 'blue' collected in the interview?",
        "answer": "3",
        "distractors": ["1", "4", "2"],
    },
    {
        "question": "Tina asks 5 friends their favorite pet: 2 say Cat, 3 say Dog. How should Tina record the data in her interview list?",
        "answer": "Cat: 2, Dog: 3",
        "distractors": ["Cat: 3, Dog: 2", "Cat: 5, Dog: 0", "Cat: 1, Dog: 4"],
    },
    # 4. Conducting Interview Procedures
    {
        "question": "To collect data from 5 classmates about their favorite sport, what is the best way to do a simple interview?",
        "answer": "Ask each classmate one by one and record their answers.",
        "distractors": [
            "Guess what each classmate likes without asking.",
            "Count the number of balls in the gym.",
            "Measure the height of the classroom door.",
        ],
    },
    {
        "question": "Liza is conducting a simple interview. She asks: 'What is your favorite fruit?' What should Liza do right after a friend answers 'mango'?",
        "answer": "Record 'mango' on her interview data sheet.",
        "distractors": [
            "Erase all previous answers.",
            "Stop asking and leave the room.",
            "Change her friend's answer to apple.",
        ],
    },
    {
        "question": "If you want to collect data about what shoes your classmates wear to school, whom should you interview?",
        "answer": "your classmates",
        "distractors": ["the birds outside", "the classroom walls", "the desks"],
    },
    {
        "question": "Paul asks 4 pupils for their favorite fruit. Which of these is a response collected from this interview?",
        "answer": "banana",
        "distractors": ["20 pesos", "7 o'clock", "triangle"],
    },
]


# ─── parameter generator ──────────────────────────────────────────────────────

def generate_params(
    grade: int,
    difficulty_profile: Optional[Dict[str, Any]],
    seed: int,
) -> Dict[str, Any]:
    """
    Returns visual_params for the BarChart (pictograph) formatter.
    {"categories": list, "values": list, "scale": int,
     "question_category": str, "answer": int, "task_type": str}
    """
    rng = random.Random(seed)
    profile = difficulty_profile or {}
    g_key = f"g{max(1, min(grade, 2))}"
    bounds = _PARAM_BOUNDS[g_key]
    from backend.app.practice_gen.dna.base import extract_discrete_level, extract_continuous_scalar
    
    _scale_default = "no_scale" if grade == 1 else random.Random(seed).choice(["scale_2", "scale_5", "scale_10"])
    scale_type = extract_discrete_level(profile, "scale_type", ["no_scale", "scale_2", "scale_5", "scale_10"], _scale_default)
    if isinstance(profile.get("scale_type"), list):
        scale_type = rng.choice(profile["scale_type"])
    if scale_type == "with_or_without_scale":
        scale_type = rng.choice(_SCOPE_MEMBERS["scale_type"]["with_or_without_scale"])

    # A list is resolved here, NOT handed to extract_discrete_level, which returns its
    # default for any non-string, non-numeric value. The Lab narrows a sentinel to the
    # members its formatter can show (owner ruling 67).
    if isinstance(profile.get("task_type"), list):
        task_type = rng.choice(profile["task_type"])
    else:
        task_type = extract_discrete_level(profile, "task_type", ["read_single", "compare_two", "find_total", "find_difference", "organize_table", "present_data", "collect_interview"], "read_value")
    if task_type == "present_or_organize":
        task_type = rng.choice(_SCOPE_MEMBERS["task_type"]["present_or_organize"])
    if task_type == "tabular_and_pictograph":
        task_type = rng.choice(_SCOPE_MEMBERS["task_type"]["tabular_and_pictograph"])
    if task_type == "read_or_compare":
        task_type = rng.choice(_SCOPE_MEMBERS["task_type"]["read_or_compare"])

    if task_type == "collect_interview":
        # Structured slots (H3-R2): the bank's own text, recorded with the bank as its domain.
        item = bank_fields(_INTERVIEW_POOL[seed % len(_INTERVIEW_POOL)], "backend.app.practice_gen.dna.dp.pictographs._INTERVIEW_POOL")
        return {
            "blank_target": "answer",
            "question": item["question"],
            "answer": item["answer"],
            "distractors": list(item["distractors"]),
            "task_type": "collect_interview",
            "scale_type": "no_scale",
            "scale": 1,
        }

    # Determine scale
    if scale_type == "no_scale" or grade == 1:
        scale = 1
    elif scale_type == "scale_2":
        scale = 2
    elif scale_type == "scale_5":
        scale = 5
    elif scale_type == "scale_10":
        scale = 10
    else:
        scale = 1

    # Number of categories: Grade 1 uses 3-4 categories; Grade 2 uses 4-6 categories
    if grade == 1:
        num_cats = 4 if profile.get("num_categories", 0) > 3 else 4
    else:
        num_cats = int(profile.get("num_categories", extract_continuous_scalar(profile, "difficulty_scalar", 0.5) * (bounds["num_categories_max"] - bounds["num_categories_min"]) + bounds["num_categories_min"]))
        num_cats = max(4, min(num_cats, 6))

    # Pick thematic set
    theme = rng.choice(_THEMES)
    cat_set = theme["categories"]
    categories = cat_set[:num_cats] if len(cat_set) >= num_cats else (cat_set * 2)[:num_cats]
    symbol = theme["symbol"]
    title = theme["title"]
    subject = theme["subject"]
    stem_template = theme["question_stem"]

    # Generate values (multiples of scale so pictograph pictures are whole numbers)
    val_lo = bounds["value_min"]
    val_hi_bound = bounds["value_max"]

    val_hi = int(profile.get("value_max", extract_continuous_scalar(profile, "difficulty_scalar", 0.5) * (val_hi_bound - val_lo) + val_lo))
    val_hi = max(val_lo, min(val_hi, val_hi_bound))

    # Cap unscaled pictograph values: Grade 1 max 5 per row; Grade 2 unscaled max 8 per row
    if grade == 1:
        val_hi = min(5, val_hi)
    elif scale == 1:
        val_hi = min(8, val_hi)

    import math
    min_mult = math.ceil(val_lo / scale) if scale > 0 else val_lo
    max_mult = val_hi // scale if scale > 0 else val_hi
    if max_mult < min_mult:
        max_mult = min_mult

    if max_mult <= min_mult:
        hard_ceiling = (5 if grade == 1 else (8 if scale == 1 else val_hi_bound // scale)) if scale > 0 else val_hi_bound
        if hard_ceiling > min_mult:
            max_mult = min(min_mult + 2, hard_ceiling)

    values = [rng.randint(min_mult, max_mult) * scale for _ in categories]

    # For Grade 1 finding total, ensure total sum is within Grade 1 addition range (<= 15)
    if grade == 1 and task_type == "find_total":
        while sum(values) > 15:
            max_i = values.index(max(values))
            if values[max_i] > 1:
                values[max_i] -= 1
            else:
                break

    # If all values are identical, vary one
    if len(set(values)) == 1:
        bumped = values[0] + scale
        if bumped > val_hi:
            bumped = max(val_lo, values[0] - scale)
        if bumped != values[0]:
            values[rng.randrange(len(values))] = bumped

    # If task_type is compare / compare_two, make sure there is a strictly unique maximum
    if task_type in ("compare", "compare_two"):
        max_v = max(values)
        if values.count(max_v) > 1:
            max_indices = [i for i, v in enumerate(values) if v == max_v]
            chosen_idx = rng.choice(max_indices)
            values[chosen_idx] += scale

    vp = {
        "categories": categories,
        "counts": values,
        "values": values,
        "scale": scale,
        "symbol": symbol,
        "title": title,
        "subject": subject,
        "stem_template": stem_template,
    }

    # Choose question target
    if task_type in ("read_value", "read_single"):
        q_idx = rng.randint(0, len(categories) - 1)
        answer = values[q_idx]
        question_category = categories[q_idx]
        vp["ask_category"] = question_category
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "scale": scale,
            "question_category": question_category,
            "answer": answer,
            "stem_template": stem_template,
            "task_type": task_type,
        }

    if task_type in ("compare", "compare_two"):
        max_idx = values.index(max(values))
        answer_cat = categories[max_idx]
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "scale": scale,
            "question_category": answer_cat,
            "answer": answer_cat,
            "stem_template": stem_template,
            "task_type": task_type,
        }

    if task_type == "find_total":
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "scale": scale,
            "question_category": "total",
            "answer": sum(values),
            "stem_template": stem_template,
            "task_type": task_type,
        }

    if task_type == "find_difference":
        distinct = [
            (i, j)
            for i in range(len(values))
            for j in range(len(values))
            if i < j and values[i] != values[j]
        ]
        if not distinct:
            distinct = [(0, 1)]
            values[1] = values[0] + scale
        idx_a, idx_b = rng.choice(distinct)
        diff = abs(values[idx_a] - values[idx_b])
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "categories": categories,
            "values": values,
            "scale": scale,
            "question_category": fill("{v} and {v2}", _src=('task_type',), v=S(categories[idx_a], "value:compare_a"), v2=S(categories[idx_b], "value:compare_b")),
            "compare_a": categories[idx_a],
            "compare_b": categories[idx_b],
            "answer": diff,
            "stem_template": stem_template,
            "task_type": task_type,
        }

    if task_type == "present_data":
        # Present raw data into pictograph: the student draws symbols, so the keyed answer is the row symbol counts
        row_symbols = [v // scale for v in values]
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "categories": categories,
            "values": values,
            "counts": values,
            "scale": scale,
            "question_category": "all",
            "answer": row_symbols,
            "stem_template": stem_template,
            "task_type": task_type,
        }

    if task_type == "read_table":
        # The data is displayed as a completed TABLE, not a pictograph, and the
        # student reads one category's count back out of it.
        q_idx = rng.randint(0, len(categories) - 1)
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "categories": categories,
            "values": values,
            "scale": scale,
            "question_category": categories[q_idx],
            "answer": values[q_idx],
            "stem_template": stem_template,
            "task_type": task_type,
        }

    if task_type == "organize_table":
        # Given a pictograph, student fills in the table with counts
        return {
            "blank_target": "answer",
            "visual_params": vp,
            "categories": categories,
            "values": values,
            "scale": scale,
            "question_category": "all",
            "answer": values,
            "stem_template": stem_template,
            "task_type": task_type,
        }

    # fallback
    return {
        "blank_target": "answer",
        "visual_params": vp,
        "categories": categories,
        "values": values,
        "scale": scale,
        "question_category": categories[0],
        "answer": values[0],
        "stem_template": stem_template,
        "task_type": task_type,
    }


# ─── hint generator ───────────────────────────────────────────────────────────

def generate_hints(
    values: Dict[str, Any],
    cumulative_vocab: Set[str],
) -> List[str]:
    pg_label    = VOCAB_PICTOGRAPH.resolve(cumulative_vocab)
    scale_label = VOCAB_SCALE.resolve(cumulative_vocab)
    key_label   = VOCAB_KEY.resolve(cumulative_vocab)
    scale       = values.get("scale", 1)
    task_type   = values.get("task_type", "read_value")

    if task_type == "collect_interview":
        return [
            fill("Read the interview question or results carefully.", _src=('task_type',)),
            fill("Find the votes or answers counted for each choice.", _src=('task_type',)),
            fill("Answer what the interview shows.", _src=('task_type',)),
        ]

    if task_type == "read_table":
        chart_word = "table" if "table" in cumulative_vocab else "chart"
        cat = values.get("question_category", "the category")
        return [
            fill("Look at the {chart_word} carefully.", _src=('task_type',), chart_word=S(chart_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table"))),
            fill("Find the row labelled '{cat}'.", _src=('task_type',), cat=S(cat, "value:question_category")),
            fill("Read the number written next to it in the Count column.", _src=('task_type',)),
        ]

    hints = [fill("Look at the {pg_label} carefully.", pg_label=S(pg_label, "fill"))]

    if scale > 1:
        if "key" in cumulative_vocab and "scale" in cumulative_vocab:
            hints.append(
                fill("Each picture in the {key_label} stands for {scale} items ({scale_label} = {scale}).", _src=('scale',), key_label=S(key_label, "fill"), scale=S(scale, "value:scale", src=('scale',)), scale_label=S(scale_label, "fill"))
            )
        else:
            hints.append(fill("Each picture stands for {scale} items.", _src=('scale',), scale=S(scale, "value:scale", src=('scale',))))
    else:
        hints.append(fill("Each picture stands for 1 item."))

    if task_type in ("read_value", "read_single"):
        cat = values.get("question_category", "the category")
        count = values["answer"]
        pics = count // scale if scale > 0 else count
        if scale > 1:
            hints.append(
                fill("Count the pictures for '{cat}': there are {pics} picture(s) × {scale} = {count}.", _src=('scale', 'task_type',), cat=S(cat, "value:question_category"), pics=derived(pics, src=('answer', 'scale',), why="arithmetic"), scale=S(scale, "value:scale", src=('scale',)), count=S(count, "value:answer"))
            )
        else:
            hints.append(
                fill("Count the pictures for '{cat}': there are {count} picture(s).", _src=('task_type',), cat=S(cat, "value:question_category"), count=S(count, "value:answer"))
            )
    elif task_type == "present_data":
        if scale > 1:
            hints.append(
                fill("For each category, divide the number of items by {scale} to find how many pictures to draw.", _src=('scale', 'task_type',), scale=S(scale, "value:scale", src=('scale',)))
            )
        else:
            hints.append(fill("Draw 1 picture for each item in each category.", _src=('task_type',)))
    elif task_type == "find_total":
        hints.append(fill("Add up the values for ALL categories to find the total.", _src=('task_type',)))
    elif task_type == "find_difference":
        hints.append(fill("Read each category's value, then subtract the smaller from the larger.", _src=('task_type',)))
    elif task_type in ("compare", "compare_two"):
        hints.append(fill("Compare the number of pictures in each row. The row with the most pictures has the greatest count.", _src=('task_type',)))
    elif task_type == "organize_table":
        chart_word = "table" if "table" in cumulative_vocab else "chart"
        if scale > 1:
            hints.append(fill("Count the pictures in each row and multiply by {scale} to record each count in the {chart_word}.", _src=('scale', 'task_type',), scale=S(scale, "value:scale", src=('scale',)), chart_word=S(chart_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table"))))
        else:
            hints.append(fill("Count the items for each category and record them in the {chart_word}.", _src=('task_type',), chart_word=S(chart_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table"))))

    return hints



# ─── DNA instance ─────────────────────────────────────────────────────────────

PICTOGRAPHS_DNA = DNA(
    concept="pictographs",
    dna_type="visual_read",
    answer_formula=None,
    param_bounds=_PARAM_BOUNDS,
    error_patterns=_ERROR_PATTERNS,
    compatible_formatters=["bar_chart_read", "pictograph_read", "pictograph_set", "fill_in_table", "table_read", "mcq"],
    requires_context=False,
    visual_home="BarChart",
    difficulty_axes=_DIFFICULTY_AXES,
    scope_members=_SCOPE_MEMBERS,
)
