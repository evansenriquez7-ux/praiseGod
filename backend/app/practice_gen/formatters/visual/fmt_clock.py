"""
fmt_clock.py — ClockSet visual formatter

Produces a FormattedProblem with clock visual_params.
Carves all generation logic from visual_skeletons.py _gen_clock_set /
_traps_clock_set; does NOT import from that module.

interaction_mode:
    "read" — clock is pre-set; student identifies the time
    "set"  — student drags hands to show a given time

answer_collection:
    "mcq"            — 4 time-string options (correct + 3 trap times)
    "fill_in_blank"  — student types "H:MM" or "HH:MM"
"""

import random
from typing import Optional

from backend.app.practice_gen.dna.base import FormattedProblem, QuestionContext
from backend.app.practice_gen.formatters._distractor_fallback import augment_distractors
from backend.app.practice_gen.formatters._option_order import shuffle_options
from backend.app.practice_gen.slots import E, R, S, derived, fill
from backend.app.practice_gen.formatters._answer_slots import (correct_option_key, distractors_field)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _time_str(hours: int, minutes: int, use_24: bool, period: Optional[str] = None) -> str:
    if use_24:
        return fill("{hours:02d}:{minutes:02d}", hours=S(hours, R(0, 23, "an hour of the day")), minutes=S(minutes, R(0, 59, "a minute of the hour")))
    base = fill("{hours}:{minutes:02d}", hours=S(hours, R(0, 23, "an hour of the day")), minutes=S(minutes, R(0, 59, "a minute of the hour")))
    return fill("{base} {period}", base=S(base, "fill"), period=S(period, "value:period")) if period and not use_24 else base


def _build_traps(hours: int, minutes: int, use_24: bool, rng: random.Random) -> dict:
    """
    Return trap dict mirroring visual_skeletons._traps_clock_set logic.

    Keys: hour_minute_swap, off_by_one_hour_up, off_by_one_hour_down,
          off_by_five_minutes_down, off_by_five_minutes_up, hour_hand_rounded
    """
    traps = {}
    display_hours = hours % 12 or 12  # 1-12 face value

    # Hour-minute swap (only when minutes is itself a plausible clock hour,
    # 1-12). "minutes <= 12" let minutes=0 through too -- an analog/12-hour
    # clock face never shows an hour of 0, so swapping a 0-minute reading
    # (e.g. "7:00") produced a nonsensical "0:07" trap option (blind review
    # of mat_g2_mg_q4_1: "0:01"/"0:05 p.m."/"0:07 a.m." -- an hour a student
    # could never actually read off a clock face).
    if 1 <= minutes <= 12:
        traps["hour_minute_swap"] = (minutes, hours)

    # Off by one hour on the clock face
    hour_up_face = (display_hours % 12) + 1      # 12 → 1, 1..11 → 2..12
    hour_down_face = display_hours - 1 if display_hours > 1 else 12

    if use_24:
        is_pm = hours >= 12
        def _to_24(face_h):
            if face_h == 12:
                return 12 if is_pm else 0
            return face_h + 12 if is_pm else face_h

        traps["off_by_one_hour_up"] = (_to_24(hour_up_face), minutes)
        traps["off_by_one_hour_down"] = (_to_24(hour_down_face), minutes)
    else:
        traps["off_by_one_hour_up"] = (hour_up_face, minutes)
        traps["off_by_one_hour_down"] = (hour_down_face, minutes)

    # Off by 5 minutes
    if minutes >= 5:
        traps["off_by_five_minutes_down"] = (hours, minutes - 5)
    if minutes <= 54:
        traps["off_by_five_minutes_up"] = (hours, minutes + 5)

    # Hour hand rounded to nearest hour mark (only meaningful when minutes != 0)
    if minutes != 0:
        nearest_face = display_hours if minutes < 30 else (display_hours % 12) + 1
        if nearest_face == 0:
            nearest_face = 12
        if use_24:
            is_pm = hours >= 12
            trap_h = _to_24(nearest_face)
        else:
            trap_h = nearest_face
        if trap_h != hours:
            traps["hour_hand_rounded"] = (trap_h, minutes)

    return traps


def _trap_time_strings(
    traps: dict, use_24: bool, correct_tuple: tuple, rng: random.Random,
    period: Optional[str] = None,
) -> list:
    """
    Extract up to 3 distinct trap time-strings (excluding the correct answer).
    """
    seen = {_time_str(*correct_tuple, use_24, period)}
    options = []
    for h, m in traps.values():
        if not (0 <= m <= 59):
            continue
        s = _time_str(h, m, use_24, period)
        if s not in seen:
            seen.add(s)
            options.append(s)
        if len(options) == 3:
            break
    if len(options) < 3:
        options = augment_distractors(options, _time_str(*correct_tuple, use_24, period), target=3, max_delta=5)
        if len(options) < 3:
            raise ValueError(f"Formatter 'clock' requires at least 3 unique distractors, but got {len(options)}")
    return options


# ─────────────────────────────────────────────────────────────────────────────
# Visual-params builder (pure, no QuestionContext dependency)
# ─────────────────────────────────────────────────────────────────────────────

def _build_visual_params(
    grade: int, diff_level: int, rng: random.Random
) -> dict:
    """
    Generate clock visual_params deterministically from (grade, diff_level, rng).

    Returns a dict with keys:
        hours, minutes, display_hours, minute_angle, hour_angle,
        target_time, use_24_hour, minute_snap_interval
    """
    use_24 = grade >= 5

    if diff_level == 1:
        hours = rng.randint(0, 23) if use_24 else rng.randint(1, 12)
        minutes = rng.choice([0, 30])
    elif diff_level == 2:
        hours = rng.randint(0, 23) if use_24 else rng.randint(1, 12)
        minutes = rng.choice([0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55])
    else:
        hours = rng.randint(0, 23) if use_24 else rng.randint(1, 12)
        minutes = rng.randint(0, 59)

    display_hours = hours % 12 or 12

    minute_angle = (minutes / 60) * 360
    hour_angle = ((display_hours % 12) / 12) * 360 + (minutes / 60) * 30

    return {
        "hours": hours,
        "minutes": minutes,
        "display_hours": display_hours,
        "target_time": _time_str(hours, minutes, use_24),
        "use_24_hour": use_24,
        "minute_angle": minute_angle,
        "hour_angle": hour_angle,
        "minute_snap_interval": 5,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Main formatter
# ─────────────────────────────────────────────────────────────────────────────

def format_clock(
    ctx: QuestionContext,
    rng: random.Random,
    interaction_mode: str = "read",
    answer_collection: str = "mcq",
) -> FormattedProblem:
    """
    Build a ClockSet FormattedProblem from a QuestionContext.

    interaction_mode "read":
        Clock is shown in a pre-set position; student identifies the time.
    interaction_mode "set":
        Student is given a time string and must drag clock hands to match.

    answer_collection "mcq":
        Four time-string choices (1 correct + 3 trap-derived distractors).
    answer_collection "fill_in_blank":
        Student types the time in H:MM or HH:MM format.
    """
    # ── 1. Resolve time values ────────────────────────────────────────────────
    # Prefer values already in ctx (pre-generated by context generator), else
    # synthesise from ctx.seed and ctx.grade.
    if ctx.visual_params and "hours" in ctx.visual_params:
        vp = ctx.visual_params.copy()
        hours = vp["hours"]
        minutes = vp["minutes"]
        use_24 = vp.get("use_24_hour", ctx.grade >= 5)
    elif ctx.values and "hour" in ctx.values:
        hours = ctx.values["hour"]
        minutes = ctx.values.get("minute", 0)
        use_24 = False
        vp = {
            "hours": hours,
            "minutes": minutes,
            "display_hours": hours,
            "target_time": fill("{hours}:{minutes:02d}", hours=S(hours, "value:hour"), minutes=S(minutes, "value:minute", src=('minute',))),
            "use_24_hour": use_24,
            "minute_angle": (minutes / 60) * 360,
            "hour_angle": ((hours % 12) / 12) * 360 + (minutes / 60) * 30,
            "minute_snap_interval": 5,
        }
    else:
        # Derive difficulty level from ctx (1–4 int scale)
        _difficulty_map = {1: 1, 2: 2, 3: 3, 4: 4}
        diff_profile = ctx.difficulty_profile or {}
        # Use seed-seeded RNG to produce a stable visual for this ctx
        _local_rng = random.Random(ctx.seed)
        diff_level = _difficulty_map.get(
            len(diff_profile), 2
        )
        vp = _build_visual_params(ctx.grade, diff_level, _local_rng)
        hours = vp["hours"]
        minutes = vp["minutes"]
        use_24 = vp["use_24_hour"]

    # time_reading.py's own generate_params already computes "period"
    # ("a.m."/"p.m.") when include_ampm resolves true, but this formatter
    # built time_str purely from hours/minutes and never read it -- so
    # "Read and write time... with a.m. and p.m." (mat_g2_mg_q4_1) never
    # showed a.m./p.m. anywhere regardless of what the DNA generated
    # (blind review: comprehensive_coverage FAIL, "none labels a time as
    # a.m. or p.m.").
    period = (ctx.values or {}).get("period")
    correct_tuple = (hours, minutes)
    time_str = _time_str(hours, minutes, use_24, period)
    traps = _build_traps(hours, minutes, use_24, rng)

    # ── 2. Build question text ────────────────────────────────────────────────
    mcq_options = None
    dna_question = (ctx.values or {}).get("question")
    if dna_question:
        question_text = dna_question
        raw_ans = (ctx.values or {}).get("answer", time_str)
        if answer_collection == "mcq":
            dists = (ctx.values or {}).get("distractors") or []
            if len(dists) >= 3:
                target_correct = raw_ans
                all_options = [target_correct] + [d for d in dists if d != target_correct][:3]
            else:
                target_correct = time_str
                distractor_strings = _trap_time_strings(traps, use_24, correct_tuple, rng, period)
                all_options = [target_correct] + [d for d in distractor_strings if d != target_correct][:3]
            shuffle_options(all_options, ctx.node_id, ctx.seed)
            mcq_options = [
                {"key": chr(ord("A") + i), "value": opt, "is_correct": opt == target_correct}
                for i, opt in enumerate(all_options)
            ]
            correct_answer = correct_option_key(mcq_options)
        else:
            correct_answer = fill("{answer}", _src=('question',), answer=S(raw_ans, "value:answer")
                                  if "answer" in (ctx.values or {}) else derived(raw_ans))
    elif interaction_mode == "read":
        if use_24:
            question_text = fill("What time does the clock show? Give the time in 24-hour format.", _src=('interaction_mode',))
        else:
            question_text = fill("What time does the clock show?", _src=('interaction_mode',))
        if answer_collection == "mcq":
            distractor_strings = _trap_time_strings(traps, use_24, correct_tuple, rng, period)
            all_options = [time_str] + distractor_strings[:3]
            shuffle_options(all_options, ctx.node_id, ctx.seed)
            mcq_options = [
                {"key": chr(ord("A") + i), "value": opt, "is_correct": opt == time_str}
                for i, opt in enumerate(all_options)
            ]
            correct_answer = correct_option_key(mcq_options)
        else:
            correct_answer = time_str
    else:  # "set"
        trailing = "" if time_str.endswith(".") else "."
        if use_24:
            question_text = fill("Set the clock to show {time_str} (24-hour time).", time_str=derived(time_str, src=('period',)))
        else:
            question_text = fill("Set the clock to show {time_str}{trailing}", time_str=S(time_str, "value:time_str"), trailing=S(trailing, E((".", ""), "a closing period unless the time already ends with one"), src=('period',)))
        correct_answer = time_str

    # ── 3. What the face shows ────────────────────────────────────────────────
    # A problem that GIVES a start time and asks for the end ("Study time starts at 7:00
    # and lasts for 2 hours. What time does it end?") shows the start on a read clock.
    # It used to show `hours`:`minutes`, which for these problems IS the end time -- the
    # answer, drawn beside the question that asks for it (mat_g1_mg_q4_4 seeds 1, 3, 33).
    # A set clock starts at 12:00 in the component and is graded on `correct_time`, the
    # end time, so only the read face changes.
    _values = ctx.values or {}
    if dna_question and interaction_mode == "read" and "start_hour" in _values:
        face_h, face_m = _values["start_hour"], _values.get("start_minute", 0)
        face = {
            "display_hours": face_h % 12 or 12,
            "target_time": _time_str(face_h, face_m, use_24, period),
            "minute_angle": (face_m / 60) * 360,
            "hour_angle": ((face_h % 12) / 12) * 360 + (face_m / 60) * 30,
        }
    else:
        face_h, face_m = hours, minutes
        face = {
            "display_hours": vp.get("display_hours", hours % 12 or 12),
            "target_time": time_str,
            "minute_angle": vp.get("minute_angle", (minutes / 60) * 360),
            "hour_angle": vp.get("hour_angle", ((hours % 12) / 12) * 360 + (minutes / 60) * 30),
        }

    # ── 4. Assemble visual_params ─────────────────────────────────────────────
    visual_params = {
        "hours": face_h,
        "minutes": face_m,
        "correct_time": {"hour": hours, "minute": minutes},
        "display_hours": face["display_hours"],
        "target_time": face["target_time"],
        "use_24_hour": use_24,
        "minute_angle": face["minute_angle"],
        "hour_angle": face["hour_angle"],
        "minute_snap_interval": 5,
        "interaction_mode": interaction_mode,
        "is_read_only": interaction_mode == "read",
        "show_labels": True,
        "precision": "5min" if face_m % 5 == 0 else "1min",
    }
    if period is not None:
        visual_params["period"] = period

    # ── 5. format_data ────────────────────────────────────────────────────────
    format_data: dict = {
        "visual_params": visual_params,
        "time_str": time_str,
    }
    if mcq_options is not None:
        format_data["mcq_options"] = mcq_options

    fmt = f"{interaction_mode}_{answer_collection}"

    return FormattedProblem(
        problem_id=f"{ctx.node_id}_{ctx.seed}_clockset",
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
        visual_type="ClockSet",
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
