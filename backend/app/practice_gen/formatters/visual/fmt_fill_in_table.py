import random
from typing import Any, Dict

from backend.app.practice_gen.dna.base import FormattedProblem, QuestionContext
from backend.app.practice_gen.formatters._option_order import shuffle_options
from backend.app.practice_gen.slots import E, G, S, derived, fill, join
from backend.app.practice_gen.formatters._answer_slots import correct_option_key

def format_fill_in_table(
    ctx: QuestionContext,
    rng: random.Random,
    interaction_mode: str = "set",
    answer_collection: str = "fill_in_blank",
) -> FormattedProblem:
    """
    interaction_mode "set"  — every count is blanked; the student fills the table in.
    interaction_mode "read" — the table is shown WITH its counts and the student reads
                              one back out of it.

    The read mode exists because "Interpret data in tabular form and in a pictograph"
    (mat_g2_dp_q3_1) names the table as something to be *read*, and this formatter --
    the only one in the pipeline that renders a data table at all -- could previously
    only blank it out. Filling a table in and interpreting a filled one are different
    skills, and only the first of them was buildable.
    """
    vp = ctx.visual_params or {}
    categories = vp.get("categories", ctx.values.get("categories", []))
    values = vp.get("values", ctx.values.get("values", []))

    if not categories or not values:
        categories = ["A", "B", "C"]
        values = [1, 2, 3]

    table_known = "table" in ctx.cumulative_vocab
    scale_known = "scale" in ctx.cumulative_vocab
    table_word = "table" if table_known else "chart"

    if interaction_mode == "read":
        return _format_read(
            ctx, rng, categories, values, table_word, answer_collection
        )

    # Create rows, leaving some values blank
    rows = []
    correct_answers = []

    # Hide all values for organize_table task
    for cat, val in zip(categories, values):
        rows.append([cat, None])
        correct_answers.append(val)

    visual_params = {
        "columns": ["Category", "Count"],
        "rows": rows,
    }

    # Carry the SOURCE display through. The stem below tells the pupil to count the
    # pictures in each row of the pictograph, and until now nothing drew that
    # pictograph -- the counts were in `vp` (symbol, counts/values, scale, title) and
    # were dropped here, so every sample on mat_g1_dp_q3_3 asked the pupil to read a
    # display that did not exist and keyed an answer derivable from nothing on the
    # page. Measured before this change: 60 of 60 seeds.
    #
    # `scale` is carried because the competency is specifically "a pictograph WITHOUT
    # a scale": one picture must mean one item, and a renderer that silently assumed
    # otherwise would change the answer.
    _symbol = vp.get("symbol")
    if _symbol and categories and values:
        visual_params["source_pictograph"] = {
            "symbol": _symbol,
            "scale": vp.get("scale", 1),
            "title": vp.get("title"),
            "rows": [{"category": cat, "count": int(val)}
                     for cat, val in zip(categories, values)],
        }

    # "Organize data in a pictograph without a scale INTO A TABLE" (mat_g1_dp_q3_3)
    # is a transfer between two displays, and the single stem this formatter used to
    # emit -- "Fill in the {table_word} with the correct counts." -- named neither of
    # them. A blind reviewer: "All eight samples carry the byte-identical stem ...
    # with no visible variation whatsoever; only the hidden numbers behind them
    # differ ... effectively one item presented eight times", and separately that the
    # instruction "never says the counts are to be taken from a picture graph, never
    # names the categories being tabulated". Name the source display and the rows
    # being tabulated, and vary the phrasing per seed.
    pg_word = fill("pictograph") if "pictograph" in ctx.cumulative_vocab else fill("picture graph")
    cat_list = _join_categories(categories)
    question_text = rng.choice([
        fill("Look at the {pg_word}. Write the correct count for each row in the {table_word}: {cat_list}.", pg_word=S(pg_word, "fill"), table_word=S(table_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table")), cat_list=S(cat_list, "fill")),
        fill("The {pg_word} shows {cat_list}. Fill in the {table_word} with the correct counts.", pg_word=S(pg_word, "fill"), cat_list=S(cat_list, "fill"), table_word=S(table_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table"))),
        fill("Count the pictures in each row of the {pg_word}, then write the counts for {cat_list} in the {table_word}.", pg_word=S(pg_word, "fill"), cat_list=S(cat_list, "fill"), table_word=S(table_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table"))),
    ])
    if "scale" in vp and vp["scale"] > 1:
        # The previous wording, "Note: Each symbol meant N items.", was past tense.
        if scale_known:
            note = fill(" The scale is {scale}: each symbol stands for {scale} items.", scale=S(vp['scale'], "value:scale"))
        else:
            note = fill(" Each symbol stands for {scale} items.", scale=S(vp['scale'], "value:scale"))
        question_text = fill("{stem}{note}", stem=S(question_text, "fill"), note=S(note, "fill"))
    if (ctx.values or {}).get("task_type") == "organize_table":
        # The stem IS the "data in tabular form" task (mat_g2_dp_q3_0): recorded as derived
        # from it, the text unchanged (§15).
        question_text = fill("{stem}", _src=('task_type',), stem=S(question_text, "fill"))

    return FormattedProblem(
        problem_id=f"{ctx.node_id}_{ctx.seed}_table",
        node_id=ctx.node_id,
        competency_text=ctx.competency_text,
        grade=ctx.grade,
        seed=ctx.seed,
        question_text=question_text,
        correct_answer=correct_answers,
        distractors=[],
        hints=ctx.hints,
        format=f"{interaction_mode}_{answer_collection}",
        format_data={"visual_params": visual_params},
        is_visual=True,
        visual_type="FillInTable",
        visual_params=visual_params,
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


def _format_read(
    ctx: QuestionContext,
    rng: random.Random,
    categories: list,
    values: list,
    table_word: str,
    answer_collection: str,
) -> FormattedProblem:
    """Show the completed table; ask the student to read one count out of it."""
    ask_cat = ctx.values.get("question_category")
    if ask_cat not in categories:
        ask_cat = categories[rng.randint(0, len(categories) - 1)]
    ask_idx = categories.index(ask_cat)
    correct = values[ask_idx]

    visual_params = {
        "columns": ["Category", "Count"],
        "rows": [[cat, val] for cat, val in zip(categories, values)],
        "ask_category": ask_cat,
        "is_read_mode": True,
    }
    stem_tpl = ctx.values.get("stem_template") if ctx.values else None
    if stem_tpl:
        sub_q = fill(stem_tpl, cat=S(ask_cat, E(tuple(categories), "the table's categories")))
        question_text = fill("Look at the {table_word}. {sub_q}", table_word=S(table_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table")), sub_q=S(sub_q, "fill", src=('stem_template',)))
    else:
        question_text = fill("Look at the {table_word}. How many are in {ask_cat}?", table_word=S(table_word, G(("table", "chart"), "'table' gated by cumulative_vocab", "table")), ask_cat=S(ask_cat, E(tuple(categories), "the table's categories")))

    correct_answer: Any = correct
    if answer_collection == "mcq":
        seen = {correct}
        distractors = []
        # Misreading the table means reading the wrong ROW, so every other
        # count in this same table is a genuine distractor.
        for i, v in enumerate(values):
            if len(distractors) >= 3:
                break
            if i != ask_idx and v not in seen:
                seen.add(v)
                distractors.append(v)
        for off in (1, 2, -1, 3, -2, 5, 10):
            if len(distractors) >= 3:
                break
            cand = correct + off
            if cand >= 0 and cand not in seen:
                seen.add(cand)
                distractors.append(cand)
        if len(distractors) < 3:
            raise ValueError(
                f"Formatter 'table_read' requires 3 unique distractors, got "
                f"{len(distractors)} for correct={correct} values={values} "
                f"(node={ctx.node_id}, seed={ctx.seed})"
            )
        all_opts = [correct] + distractors[:3]
        shuffle_options(all_opts, ctx.node_id, ctx.seed)
        mcq_options = [
            {"key": chr(ord("A") + i), "value": v, "is_correct": v == correct}
            for i, v in enumerate(all_opts)
        ]
        correct_answer = correct_option_key(mcq_options)

    format_data: dict = {"visual_params": visual_params}
    if mcq_options is not None:
        format_data["mcq_options"] = mcq_options

    return FormattedProblem(
        problem_id=f"{ctx.node_id}_{ctx.seed}_table_read",
        node_id=ctx.node_id,
        competency_text=ctx.competency_text,
        grade=ctx.grade,
        seed=ctx.seed,
        question_text=question_text,
        correct_answer=correct_answer,
        distractors=[],
        hints=ctx.hints,
        format=f"read_{answer_collection}",
        format_data=format_data,
        is_visual=True,
        visual_type="FillInTable",
        visual_params=visual_params,
        interaction_mode="read",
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


def _join_categories(categories: list) -> str:
    """'apples, bananas and mangoes' — so a stem can name the rows it tabulates."""
    # Recorded as slots (batch H4-0, ruling 42): each label is one of the table's own
    # categories, and the list is a `slots.join` -- identical to the string it replaced.
    labels = [S(c, E(tuple(categories), "the table's categories")) for c in categories]
    if len(labels) == 1:
        return join("", labels)
    return fill("{join} and {v}", join=S(join(", ", labels[:-1]), "fill"), v=labels[-1])
