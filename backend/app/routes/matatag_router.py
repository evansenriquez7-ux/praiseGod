import datetime
import os
import json
import re
import random as _random
import itertools
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, status, BackgroundTasks, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Optional, Dict, Any
import concurrent.futures
import sympy as sp
from sympy.parsing.sympy_parser import parse_expr



from backend.app.database import get_db, engine, Base
from backend.app import models, schemas, subagents
from backend.app.services import placement
from backend.app.practice_gen import pipeline
from backend.app.practice_gen.dna.base import FormattedProblem

from backend.app.practice_gen import registry as _pg_registry

from backend.app.services.scoring import validate_math_answer, answers_match, bool_answers_match, normalize_option_key
from backend.app.practice_gen.axes_catalog import (
    get_axes_for_concept as _get_axes_for_concept,
    compute_difficulty_scalar as _compute_difficulty_scalar,
)

# Initialize FastAPI app


# Enable CORS for tablet local LAN sync and external tunnels

from backend.app.services.cache import get_cache, set_cache, delete_cache

class RedisDict:
    def __init__(self, prefix: str):
        self.prefix = prefix
    
    def _k(self, key): return f"{self.prefix}:{key}"
    
    def __getitem__(self, key):
        val = get_cache(self._k(key))
        if val is None: raise KeyError(key)
        return val
        
    def __setitem__(self, key, value):
        set_cache(self._k(key), value)
        
    def __contains__(self, key):
        return get_cache(self._k(key)) is not None
        
    def get(self, key, default=None):
        val = get_cache(self._k(key))
        return val if val is not None else default
        
    def setdefault(self, key, default=None):
        val = get_cache(self._k(key))
        if val is None:
            set_cache(self._k(key), default)
            return default
        return val
        
    def extend(self, key, values):
        val = self.get(key, [])
        val.extend(values)
        set_cache(self._k(key), val)

# Global cache for LLM-generated ELA skeletons
ELA_SKELETON_CACHE = RedisDict("ela")

# Global cache for pre-generated questions to eliminate latency
QUESTION_CACHE = RedisDict("question")

# Global cache for MATATAG skeleton problems
MATATAG_SKELETON_CACHE = RedisDict("matatag")

# Global cache for practice_gen v2 pipeline problems
PRACTICE_GEN_CACHE = RedisDict("practice_gen_v2")

# Path to the shared dedup scratch file (same file testy CLI uses)
_SCRATCH_FILE = Path(__file__).parent.parent.parent / "scratch" / "gen_problems.jsonl"

def _combined_interests(student, fallback: str = "general") -> str:
    """
    Merge parent-set interest_tags and student-set student_interest_tags into a
    single comma-separated string for AI prompts.  Parent tags come first so the
    parent's preferences anchor the theme; student additions extend it.
    """
    parent = (student.interest_tags or "").strip()
    child  = (student.student_interest_tags or "").strip()
    combined = ", ".join(filter(None, [parent, child]))
    return combined or fallback

from backend.app.services.telemetry import load_previous_questions as _load_previous_questions, save_practice_question as _save_practice_question, clear_student_history as _clear_student_history

def replenish_question_cache(student_id: int, subject: str, subdomain: Optional[str], count: int):
    """
    Background task to pre-generate questions into the cache.
    Uses parallel execution for high-speed generation.
    """
    cache_key = f"{student_id}_{subject}_{subdomain}"
    
    def generate_one():
        from backend.app.database import SessionLocal
        inner_db = SessionLocal()
        try:
            return get_practice_question(student_id, subject, subdomain, inner_db)
        finally:
            inner_db.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(generate_one) for _ in range(count)]
        new_questions = []
        for future in concurrent.futures.as_completed(futures):
            try:
                new_questions.append(future.result())
            except Exception as e:
                print(f"Background generation error: {e}")
        
        QUESTION_CACHE.extend(cache_key, new_questions)
        print(f"Replenished cache for {cache_key} with {len(new_questions)} items")

from backend.app.services.curriculum import get_clean_node_title

from backend.app.services.curriculum import check_and_advance_subject_frontier

# --- Elo Rating Helper ---
from backend.app.services.scoring import update_elo


def _get_max_regrouping_places(max_operand: int) -> int:
    """Max regrouping/borrowing places feasible for a given number range.

    Thin wrapper over the DNA's `max_regrouping_places` (single source of truth,
    verified exhaustively against `_satisfies_regrouping`). The previous local
    table was off by one at the 100 and 1000 boundaries (e.g. it returned 1 for
    max_operand=100 where 2 carries are actually achievable, and 2 for 1000 where
    3 are), which let infeasible (range, regrouping) combinations reach the
    generator and spin its rejection loop.
    """
    from backend.app.practice_gen.dna.na.addition import max_regrouping_places
    return max_regrouping_places(max_operand)

# --- ROUTERS ---
from backend.app.routes import parent


# --- PARENT ENDPOINTS ---

from fastapi import APIRouter
router = APIRouter(tags=['matatag'])

@router.get("/api/matatag/competencies")
def get_matatag_competencies(
    grade: Optional[int] = Query(None, description="Filter by grade (1-10)"),
    strand: Optional[str] = Query(None, description="Filter by strand"),
    quarter: Optional[str] = Query(None, description="Filter by quarter"),
):
    """
    Return MATATAG competencies for dropdown selection in Problem Lab.
    
    Response structure:
    {
      "grades": [1, 2, ..., 10],
      "strands": ["Number and Algebra", "Measurement and Geometry", ...],
      "quarters": ["Quarter 1", "Quarter 2", ...],
      "competencies": [
        {
          "grade": 4,
          "strand": "Number and Algebra",
          "quarter": "Quarter 2",
          "text": "Plot fractions on the number line...",
          "visual_type": "NumberLine",
          "question_mode": "number_line"
        },
        ...
      ]
    }
    """
    result = {
        "grades": [],
        "strands": set(),
        "quarters": set(),
        "competencies": []
    }
    
    for grade_key, grade_data in _MATATAG_DATA.items():
        grade_num = int(grade_key.split()[1]) if "Grade" in grade_key else 0
        if grade_num == 0:
            continue
            
        result["grades"].append(grade_num)
        
        for strand_name, strand_data in grade_data.items():
            result["strands"].add(strand_name)
            
            for quarter_name, competencies in strand_data.items():
                result["quarters"].add(quarter_name)
                
                # Apply filters
                if grade and grade_num != grade:
                    continue
                if strand and strand_name != strand:
                    continue
                if quarter and quarter_name != quarter:
                    continue
                
                for comp_text in competencies:
                    # Check if this competency matches a visual type
                    mapping = _match_competency_to_visual_type(comp_text, grade_num)
                    if mapping:
                        result["competencies"].append({
                            "grade": grade_num,
                            "strand": strand_name,
                            "quarter": quarter_name,
                            "text": comp_text,
                            "visual_type": mapping["visual_type"],
                            "question_mode": mapping["question_mode"]
                        })
    
    # Convert sets to sorted lists
    result["grades"] = sorted(set(result["grades"]))
    result["strands"] = sorted(result["strands"])
    result["quarters"] = sorted(result["quarters"])
    
    return result


def _get_available_formats(node_id: str) -> list:
    """Return which formats are available for a node: ['mcq'], ['visual'], or ['mcq','visual']."""
    from backend.app.practice_gen.registry import get_node_dnas
    from backend.app.practice_gen.compatibility import get_formatters_for_dna
    
    dnas = get_node_dnas(node_id)
    if not dnas:
        return ["mcq"]
        
    fmts = get_formatters_for_dna(dnas[0])
    has_visual = any(f not in ["mcq", "numeric_input", "cloze"] for f in fmts)
    has_mcq = "mcq" in fmts or "numeric_input" in fmts
    
    res = []
    if has_mcq: res.append("mcq")
    if has_visual: res.append("visual")
    return res if res else ["mcq"]



@router.get("/api/matatag/nodes")
def get_matatag_nodes(
    grade: Optional[int] = Query(None, description="Filter by grade (1–3)"),
    branch: Optional[str] = Query(None, description="Filter by branch: na, mg, dp"),
):
    try:
        node_ids = _pg_registry.get_all_node_ids(grade=grade, branch=branch)
        nodes = []
        for nid in node_ids:
            info = _pg_registry.get_node_info(nid)
            if not info:
                continue
            dnas = _pg_registry.get_node_dnas(nid)
            primary_concept = dnas[0] if dnas else ""
            parts = nid.split("_")
            # mat_g{grade}_{branch}_q{quarter}_{index}
            n_grade  = int(parts[1][1:])
            n_branch = parts[2].upper()
            n_quarter = int(parts[3][1:])
            n_index   = int(parts[4])
            comp = info.get("competency", "")
            # Build a short label: first 90 chars of competency with context prefix
            short = comp[:90] + ("…" if len(comp) > 90 else "")
            label = f"G{n_grade} {n_branch} Q{n_quarter} · {primary_concept} — {short}"
            nodes.append({
                "node_id": nid,
                "grade": n_grade,
                "branch": parts[2],
                "quarter": n_quarter,
                "index": n_index,
                "competency": comp,
                "primary_concept": primary_concept,
                "label": label,
                "available_formats": _get_available_formats(nid),
            })
        return {"nodes": nodes}
    except Exception as e:
        print(f"CRITICAL ERROR in get_matatag_nodes: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to load nodes: {str(e)}")



@router.get("/api/matatag/difficulty-axes/{node_id}")
def get_matatag_difficulty_axes(node_id: str):
    """
    Return the difficulty axes for a specific MATATAG node.

    Axes are specific to the primary DNA concept of the node.
    Each axis has ordered options (easy → hard) with human-readable labels.

    Response:
    {
      "node_id": "mat_g1_na_q1_8",
      "primary_concept": "addition",
      "axes": [
        {
          "name": "regrouping",
          "label": "Regrouping (Carrying)",
          "options": [
            {"value": "none",   "label": "No Regrouping"},
            {"value": "ones",   "label": "Regroup Ones"},
            ...
          ],
          "default": "none"
        },
        ...
      ]
    }
    """
    dnas = _pg_registry.get_node_dnas(node_id)
    if not dnas:
        raise HTTPException(
            status_code=404,
            detail=f"Node '{node_id}' not found in G1–3 registry."
        )
    primary_concept = dnas[0]
    axes = _get_axes_for_concept(primary_concept)

    resolved_axes = []
    for axis in axes:
        axis_name = axis["name"]
        dim_type = axis.get("dim_type", "discrete")
        
        if dim_type == "continuous":
            # For lab manual testing, use full default bounds of the axis
            min_val = axis.get("default_min", 1)
            max_val = axis.get("default_max", 100)
            
            divisions = axis.get("divisions", 5)
            options = []
            for i in range(divisions):
                scalar = i / (divisions - 1) if divisions > 1 else 0.0
                if isinstance(min_val, float) or isinstance(max_val, float) or (max_val - min_val <= 2):
                    value = round(min_val + scalar * (max_val - min_val), 2)
                else:
                    value = int(min_val + scalar * (max_val - min_val))
                options.append({
                    "value": value,
                    "label": f"Up to {value} (scalar={scalar:.2f})",
                })
            # Add advanced (bridge zone) scalar from DIFFICULTY_LEVEL_MAP for all continuous dimensions
            from backend.app.practice_gen.dna.base import DIFFICULTY_LEVEL_MAP
            bridge_scalar = DIFFICULTY_LEVEL_MAP[4]
            scale_type = axis.get("scale", "linear")
            if scale_type == "logarithmic":
                from backend.app.practice_gen.axes_catalog import log_scale_value
                bridge_value = log_scale_value(min_val, max_val, bridge_scalar)
            else:
                if isinstance(min_val, float) or isinstance(max_val, float) or (max_val - min_val <= 2):
                    bridge_value = round(min_val + bridge_scalar * (max_val - min_val), 2)
                else:
                    bridge_value = int(min_val + bridge_scalar * (max_val - min_val))
                    
            options.append({
                "value": bridge_value,
                "label": f"Up to {bridge_value} (scalar={bridge_scalar:.2f}) [Advanced]",
            })
            
            resolved_axes.append({
                "name": axis_name,
                "label": axis["label"],
                "options": options,
                "default": axis.get("default", 0.5),
            })
        else:
            options = axis.get("options", [])
            # For lab manual testing, do not filter skip_interval options by skip_pool
            resolved_axes.append({
                "name": axis_name,
                "label": axis["label"],
                "options": options,
                "default": axis.get("default", "none"),
            })

    return {
        "node_id": node_id,
        "primary_concept": primary_concept,
        "axes": resolved_axes,
    }



@router.get("/api/matatag/lab/config/{node_id}")
def get_matatag_lab_config(node_id: str):
    """
    Return full lab configuration for a MATATAG node.

    Includes:
    - difficulty_dimensions: Each has d options showing scalar and output range
    - contextual_variants: Random selection options (not difficulty)
    - formatters: Compatible problem types with variant restrictions

    Response example for "addition":
    {
      "node_id": "mat_g1_na_q1_8",
      "primary_concept": "addition",
      "grade": 1,
      "difficulty_dimensions": [
        {
          "name": "regrouping",
          "label": "Regrouping (Carrying)",
          "dim_type": "discrete",
          "options": [
            {"scalar": 0.0, "level": "none", "label": "No Regrouping (scalar=0.0)"},
            {"scalar": 0.33, "level": "ones", "label": "Regroup Ones (scalar=0.33)"},
            {"scalar": 0.67, "level": "tens", "label": "Regroup Tens (scalar=0.67)"},
            {"scalar": 1.0, "level": "double", "label": "Regroup Both (scalar=1.0)"}
          ],
          "default_scalar": 0.0
        },
        ...
      ],
      "contextual_variants": [
        {
          "name": "task_type",
          "label": "Task Type",
          "options": ["find_sum", "find_addend"],
          "default": "find_sum"
        },
        ...
      ],
      "formatters": [
        {
          "name": "mcq",
          "label": "Multiple Choice",
          "supports_all_variants": true
        },
        {
          "name": "number_line_read",
          "label": "Number Line (Read)",
          "variant_restrictions": {"task_type": ["find_sum"]}
        },
        ...
      ]
    }
    """
    from backend.app.practice_gen.compatibility import (
        COMPATIBILITY,
        VARIANTS_BY_DNA,
        FORMATTER_VARIANT_SUPPORT,
        get_supported_variants,
    )

    # Resolve node info
    info = _pg_registry.get_node_info(node_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found.")

    dnas = _pg_registry.get_node_dnas(node_id)
    if not dnas:
        raise HTTPException(status_code=404, detail=f"No DNA found for node '{node_id}'.")

    primary_concept = dnas[0]
    grade = info.get("grade", 1)
    competency = info.get("competency", "")

    # Extract quarter from node_id (e.g., mat_g1_na_q2_3 -> quarter=2)
    import re as _re
    match = _re.match(r'mat_g(\d+)_\w+_q(\d+)_\d+', node_id)
    quarter = int(match.group(2)) if match else 1

    # Get competency-specific bounds from parsed competency text
    competency_bounds = _pg_registry.get_node_competency_bounds(node_id)

    # Get axes from existing catalog (these are the difficulty dimensions)
    axes = _get_axes_for_concept(primary_concept)

    # Build difficulty_dimensions with proper handling of continuous vs discrete
    difficulty_dimensions = []

    for axis in axes:
        axis_name = axis["name"]
        dim_type = axis.get("dim_type", "discrete")
        
        if dim_type == "continuous":
            # Use competency-specific bounds when available so that scalar=1.0
            # matches the LC's actual numeric ceiling (e.g. "sums up to 20" →
            # max=20, not the catalog's generic default_max=1000).
            # Fall back to catalog defaults for lab exploration beyond the LC.
            bounds_for_axis = competency_bounds.get(axis_name)
            if isinstance(bounds_for_axis, tuple) and len(bounds_for_axis) == 2:
                min_val = bounds_for_axis[0]
                max_val = bounds_for_axis[1]
            else:
                min_val = axis.get("default_min", 1)
                max_val = axis.get("default_max", 100)
            
            divisions = axis.get("divisions", 5)
            
            scale_type = axis.get("scale", "linear")
            options = []
            for i in range(divisions):
                scalar = i / (divisions - 1) if divisions > 1 else 0.0
                
                if scale_type == "logarithmic":
                    from backend.app.practice_gen.axes_catalog import log_scale_value
                    value = log_scale_value(min_val, max_val, scalar)
                else:
                    if isinstance(min_val, float) or isinstance(max_val, float) or (max_val - min_val <= 2):
                        value = round(min_val + scalar * (max_val - min_val), 2)
                    else:
                        value = int(min_val + scalar * (max_val - min_val))
                        
                options.append({
                    "scalar": round(scalar, 2),
                    "value": value,
                    "label": f"Up to {value} (scalar={scalar:.2f})",
                })
            
            # Add advanced (bridge zone) scalar from DIFFICULTY_LEVEL_MAP for all continuous dimensions
            from backend.app.practice_gen.dna.base import DIFFICULTY_LEVEL_MAP
            bridge_scalar = DIFFICULTY_LEVEL_MAP[4]
            if scale_type == "logarithmic":
                from backend.app.practice_gen.axes_catalog import log_scale_value
                bridge_value = log_scale_value(min_val, max_val, bridge_scalar)
            else:
                if isinstance(min_val, float) or isinstance(max_val, float) or (max_val - min_val <= 2):
                    bridge_value = round(min_val + bridge_scalar * (max_val - min_val), 2)
                else:
                    bridge_value = int(min_val + bridge_scalar * (max_val - min_val))
                    
            options.append({
                "scalar": bridge_scalar,
                "value": bridge_value,
                "label": f"Up to {bridge_value} (scalar={bridge_scalar:.2f}) [Advanced]",
            })
            
            difficulty_dimensions.append({
                "name": axis_name,
                "label": axis["label"],
                "dim_type": "continuous",
                "min_value": min_val,
                "max_value": max_val,
                "divisions": divisions,
                "options": options,
                "default_scalar": axis.get("default", 0.0),
            })
        else:
            # Discrete dimension: filter options based on competency bounds when applicable
            levels = axis.get("options", [])

            # Filter regrouping options by max operand value from competency
            if axis_name == "regrouping" and primary_concept in ("addition", "subtraction"):
                # Determine the max operand value from competency bounds
                max_operand = None

                if primary_concept == "addition":
                    if "max_sum" in competency_bounds:
                        bounds_tuple = competency_bounds["max_sum"]
                        if isinstance(bounds_tuple, tuple) and len(bounds_tuple) == 2:
                            max_operand = bounds_tuple[1]
                elif primary_concept == "subtraction":
                    if "max_minuend" in competency_bounds:
                        bounds_tuple = competency_bounds["max_minuend"]
                        if isinstance(bounds_tuple, tuple) and len(bounds_tuple) == 2:
                            max_operand = bounds_tuple[1]
                    else:
                        # Fall back to per-grade bounds
                        from backend.app.practice_gen.dna.na.subtraction import _PARAM_BOUNDS
                        g_key = f"g{max(1, min(grade, 3))}"
                        if g_key in _PARAM_BOUNDS:
                            max_operand = _PARAM_BOUNDS[g_key]["a"][1]

                # Filter levels to only include viable regrouping places
                if max_operand:
                    max_places = _get_max_regrouping_places(max_operand)
                    place_count_map = {
                        "none": 0,
                        "one_place": 1,
                        "two_places": 2,
                        "three_places": 3,
                        "four_places": 4,
                        "ones": 1,
                        "tens": 1,
                        "double": 2,
                    }
                    filtered_levels = [
                        lv for lv in levels
                        if place_count_map.get(lv["value"], 0) <= max_places
                    ]
                    if filtered_levels:
                        levels = filtered_levels

            # Filter number_range options by max_minuend value from competency
            elif axis_name == "number_range" and primary_concept == "subtraction":
                max_minuend = None
                if "max_minuend" in competency_bounds:
                    bounds_tuple = competency_bounds["max_minuend"]
                    if isinstance(bounds_tuple, tuple) and len(bounds_tuple) == 2:
                        max_minuend = bounds_tuple[1]

                # Filter to only show options up to (and slightly beyond) the specified bound
                if max_minuend:
                    filtered_levels = [
                        lv for lv in levels
                        if lv.get("value", 10000) >= max_minuend
                    ]
                    if filtered_levels:
                        levels = filtered_levels

            d = len(levels)
            options = []

            for i, opt in enumerate(levels):
                scalar = i / (d - 1) if d > 1 else 0.0
                options.append({
                    "scalar": round(scalar, 2),
                    "level": opt["value"],
                    "label": f"{opt['label']} (scalar={scalar:.2f})",
                })

            difficulty_dimensions.append({
                "name": axis_name,
                "label": axis["label"],
                "dim_type": "discrete",
                "options": options,
                "default_scalar": 0.0,
            })

    # Build contextual_variants from compatibility.py, filtered by curriculum gates
    from backend.app.practice_gen.compatibility import is_variant_available_at

    variants = VARIANTS_BY_DNA.get(primary_concept, {})
    contextual_variants = []
    for var_name, var_options in variants.items():
        # Skip if this is already a difficulty dimension
        if any(d["name"] == var_name for d in difficulty_dimensions):
            continue

        # Filter variant options by curriculum availability at this grade/quarter
        available_options = [
            opt for opt in var_options
            if is_variant_available_at(primary_concept, var_name, opt, grade, quarter)
        ]

        # Only include variant if at least one option is available
        if available_options:
            contextual_variants.append({
                "name": var_name,
                "label": var_name.replace("_", " ").title(),
                "options": available_options,
                "default": available_options[0] if available_options else None,
            })

    # Build formatters list from compatibility table (union across all DNAs)
    available_formatters = sorted(set(itertools.chain.from_iterable(
        COMPATIBILITY.get(dna, ["mcq"]) for dna in dnas
    )))

    # Drop formatters whose display ceiling is below this node's number range.
    # E.g. emoji_pictorial renders quantities as literal emoji and cannot show
    # values > 100 (FORMATTER_NUMERIC_LIMITS), so it must NOT be offered on a
    # grade-3 node whose sums reach 9999 — it would only ever raise. The node's
    # ceiling is the largest upper bound across its numeric competency axes.
    from backend.app.practice_gen.compatibility import FORMATTER_NUMERIC_LIMITS
    node_max_value = max(
        (b[1] for b in competency_bounds.values()
         if isinstance(b, tuple) and len(b) == 2),
        default=0,
    )
    available_formatters = [
        fmt for fmt in available_formatters
        if FORMATTER_NUMERIC_LIMITS.get(fmt, {}).get("max_val", float("inf")) >= node_max_value
    ]
    if not available_formatters:
        available_formatters = ["mcq"]  # mcq is always renderable (no numeric limit)

    formatters = []

    # Formatter display names
    FORMATTER_LABELS = {
        "mcq": "Multiple Choice",
        "cloze": "Fill in the Blank (Cloze)",
        "numeric_input": "Numeric Input",
        "ordering": "Ordering",
        "true_false": "True/False",
        "error_detect": "Error Detection",
        "number_line_read": "Number Line (Read)",
        "number_line_set": "Number Line (Set)",
        "number_bond": "Number Bond",
        "array_grid_read": "Array Grid (Read)",
        "array_grid_set": "Array Grid (Set)",
        "place_value_blocks_read": "Place Value Blocks (Read)",
        "place_value_blocks_set": "Place Value Blocks (Set)",
        "peso_money_read": "Money (Read)",
        "peso_money_build": "Money (Build)",
        "clock_read": "Clock (Read)",
        "clock_set": "Clock (Set)",
        "bar_chart_read": "Bar Chart (Read)",
        "bar_chart_set": "Bar Chart (Set)",
        "pictograph_read": "Pictograph (Read)",
        "fraction_model_read": "Fraction Model (Read)",
        "fraction_shade": "Fraction Model (Shade)",
        "ruler_measure": "Ruler Measurement",
        "grid_area": "Grid Area",
        "sort_order": "Sort Order",
        "shape_board": "Shape Board",
        "ten_frame": "Ten Frame",
        "balance_scale": "Balance Scale",
        "pattern_sequence": "Pattern Sequence",
        "calendar_read": "Calendar (Read)",
        "categorize": "Categorize",
        "fill_in_table": "Fill in Table",
    }

    # Map formatter → the DNA that actually contributes it (first DNA wins),
    # so a multi-DNA node's variant restrictions come from the DNA that
    # declares the formatter, not always primary_concept — a formatter only
    # supported by a non-primary DNA would otherwise look up an empty
    # restriction set and be shown as "supports all variants" when it doesn't.
    fmt_to_dna: dict = {}
    for dna_name in dnas:
        for fmt in COMPATIBILITY.get(dna_name, []):
            if fmt not in fmt_to_dna:
                fmt_to_dna[fmt] = dna_name

    for fmt in available_formatters:
        source_dna = fmt_to_dna.get(fmt, primary_concept)
        dna_restrictions = FORMATTER_VARIANT_SUPPORT.get(source_dna, {})
        fmt_restrictions = dna_restrictions.get(fmt)
        if fmt_restrictions is None:
            # No restrictions - supports all variants
            formatters.append({
                "name": fmt,
                "label": FORMATTER_LABELS.get(fmt, fmt),
                "supports_all_variants": True,
            })
        else:
            # Has restrictions
            formatters.append({
                "name": fmt,
                "label": FORMATTER_LABELS.get(fmt, fmt),
                "supports_all_variants": len(fmt_restrictions) == 0,
                "variant_restrictions": fmt_restrictions if fmt_restrictions else None,
            })

    return {
        "node_id": node_id,
        "primary_concept": primary_concept,
        "grade": grade,
        "competency": competency,
        "difficulty_dimensions": difficulty_dimensions,
        "contextual_variants": contextual_variants,
        "formatters": formatters,
    }



@router.get("/api/matatag/lab/interests")
def get_matatag_lab_interests():
    """
    Return ALL available interest themes for word problem personalization.
    
    All data comes from data/interest_bank.json - the single source of truth.
    Update that file to add/modify interests without code changes.
    
    Note: Grade bands are ignored - all interests are available for all grades.
    
    Returns:
        - interest_id: Key for the interest (matches key in interest_bank.json)
        - name: Display name
        - emoji: Visual indicator
    """
    from backend.app.practice_gen.generators.interest import _INTERESTS
    
    interests = []
    
    # Return ALL interests from the JSON file (no grade filtering)
    for interest_id, data in _INTERESTS.items():
        interests.append({
            "interest_id": interest_id,
            "name": data.get("name", interest_id.replace("_", " ").title()),
            "emoji": data.get("emoji", "📦"),
        })
    
    # Sort by name for consistent display
    interests.sort(key=lambda x: x["name"])
    
    # Add "Random" option at the beginning
    interests.insert(0, {
        "interest_id": None,
        "name": "Random (any theme)",
        "emoji": "🎲",
    })
    
    return {
        "interests": interests,
        "source": "data/interest_bank.json",
        "total_count": len(_INTERESTS),
    }



@router.get("/api/matatag/lab/generate")
def matatag_lab_generate(
    node_id: str = Query(..., description="MATATAG node_id, e.g. mat_g1_na_q1_8"),
    axis_values: Optional[str] = Query(None, description="JSON-encoded axis selections"),
    seed: Optional[int] = Query(None, description="Optional seed for reproducibility"),
    difficulty: Optional[float] = Query(None, description="Difficulty scalar 0.0-1.0"),
    format_preference: Optional[str] = Query("auto", description="'visual', 'mcq', or 'auto'"),
    db: Session = Depends(get_db),
):
    """
    Generate a practice problem for the MATATAG Problem Lab.

    Works for ALL 151 G1-3 nodes.
    format_preference controls which type is returned:
      'visual' → always visual (error if unavailable)
      'mcq'    → always MCQ
      'auto'   → random 50/50 when both available, otherwise whichever is available
    """
    # Resolve node info
    info = _pg_registry.get_node_info(node_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found.")
    grade = info.get("grade", 1)
    competency = info.get("competency", "")

    # Load config for MATATAG nodes to maintain a single source of truth
    _allowed_fmt = None
    _allowed_diff = None
    _allowed_ctx = None
    try:
        _cfg = db.query(models.CompetencyConfiguration).filter_by(node_id=node_id).first()
        if _cfg:
            _allowed_fmt = _cfg.allowed_formatters
            _allowed_diff = _cfg.allowed_difficulties
            _allowed_ctx = _cfg.allowed_contexts
    except Exception as db_err:
        print(f"[DB Warning] Unable to fetch CompetencyConfiguration: {db_err}. Using defaults.")

    # Compute effective difficulty from axis values
    dnas = _pg_registry.get_node_dnas(node_id)
    primary_concept = dnas[0] if dnas else ""
    parsed_axes = {}
    if axis_values:
        try:
            parsed_axes = json.loads(axis_values)
        except (json.JSONDecodeError, ValueError):
            parsed_axes = {}

    if difficulty is not None:
        effective_difficulty = max(0.0, min(1.0, difficulty))
    else:
        effective_difficulty = _compute_difficulty_scalar(primary_concept, parsed_axes)

    if seed is None:
        import random as _rand
        seed = _rand.randint(10000, 999999)

    # Determine allowed formatters based on format_preference
    allowed_fmt = None
    if format_preference == "visual":
        # Filter for non-textual formatters
        from backend.app.practice_gen.compatibility import get_formatters_for_dna
        dnas = _pg_registry.get_node_dnas(node_id)
        if dnas:
            all_fmts = get_formatters_for_dna(dnas[0])
            allowed_fmt = [f for f in all_fmts if f not in ["mcq", "numeric_input", "cloze"]]
    elif format_preference == "mcq":
        allowed_fmt = ["mcq"]
    elif format_preference and format_preference != "auto":
        allowed_fmt = [format_preference]

    # Intersect explicit formatting preference with DB allowed formats if they exist
    if allowed_fmt and _allowed_fmt:
        final_fmts = [f for f in allowed_fmt if f in _allowed_fmt]
    else:
        final_fmts = allowed_fmt or _allowed_fmt

    try:
        skeleton = pipeline.run(
            node_id=node_id,
            difficulty_profile=parsed_axes if parsed_axes else {"range": effective_difficulty},
            seed=seed,
            allowed_formatters=final_fmts,
            allowed_difficulties=_allowed_diff,
            allowed_contexts=_allowed_ctx,
            is_student_path=True
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

    # Cache for answer submission
    MATATAG_SKELETON_CACHE[skeleton.get("skeleton_id", skeleton.get("problem_id"))] = skeleton

    # Build unified response
    is_visual = skeleton.get("is_visual", False)

    # For MCQ, normalise options to a list [{key, text}]
    mcq_options = []
    correct_key = None
    if not is_visual:
        format_data = skeleton.get("format_data", {})
        raw_opts = skeleton.get("options", format_data.get("options", format_data.get("mcq_options", [])))
        correct_key = skeleton.get("correct_key", format_data.get("correct_key"))
        
        # Determine correct key if missing
        if not correct_key and isinstance(raw_opts, dict):
            for k, v in raw_opts.items():
                if isinstance(v, dict) and v.get("trap") is None:
                    correct_key = k
                    break
        elif not correct_key and isinstance(raw_opts, list):
            for opt in raw_opts:
                if opt.get("is_correct"):
                    correct_key = opt.get("key")
                    break

        if isinstance(raw_opts, dict):
            for k in ["A", "B", "C", "D"]:
                if k in raw_opts:
                    opt = raw_opts[k]
                    if isinstance(opt, dict):
                        mcq_options.append({"key": k, "text": str(opt.get("text", opt.get("value", "")))})
                    else:
                        mcq_options.append({"key": k, "text": str(opt)})
        elif isinstance(raw_opts, list):
            for opt in raw_opts:
                mcq_options.append({"key": opt.get("key"), "text": str(opt.get("text", opt.get("value", "")))})

    return {
        "skeleton_id": skeleton.get("skeleton_id", skeleton.get("problem_id")),
        "node_id": node_id,
        "competency_text": competency,
        "grade": grade,
        "difficulty": effective_difficulty,
        "axis_values": parsed_axes,
        "primary_concept": primary_concept,
        "available_formats": final_fmts,
        "format_used": skeleton.get("format", "visual" if is_visual else "mcq"),

        # Question content
        "stem": skeleton.get("stem", skeleton.get("question_text", "")),
        "is_visual": is_visual,

        # Visual fields (only when is_visual=True)
        "visual_type": skeleton.get("visual_type"),
        "visual_params": skeleton.get("visual_params"),
        "question_mode": skeleton.get("question_mode"),
        "all_traps": skeleton.get("all_traps"),

        # MCQ fields (only when is_visual=False)
        "mcq_options": mcq_options,
    }



@router.post("/api/matatag/lab/submit")
def matatag_lab_submit(
    skeleton_id: str = Query(..., description="Skeleton ID from /api/matatag/lab/generate"),
    student_answer: str = Query(..., description="Student answer: option key (A/B/C/D) for MCQ, or JSON for visual"),
):
    """
    Grade a MATATAG Lab answer.  Handles both visual and MCQ skeleton types.

    Returns:
    {
        "is_correct": bool,
        "correct_answer": str,
        "trap_triggered": str | null,
        "explanation": str
    }
    """
    skeleton = MATATAG_SKELETON_CACHE.get(skeleton_id)
    if not skeleton:
        # Attempt to regenerate from skeleton_id using v2 pipeline
        try:
            # Extract seed from format "{node_id}_{seed}"
            match = re.search(r"_(\d+)$", skeleton_id)
            seed_val = int(match.group(1)) if match else None
            node_id = skeleton_id.rsplit('_', 1)[0] if match else skeleton_id
            
            from backend.app.practice_gen.pipeline import run as _pg_run
            # Parse grade level from node ID
            grade_match = re.search(r"mat_g(\d+)", node_id)
            grade_val = int(grade_match.group(1)) if grade_match else 1
            skeleton = _pg_run(node_id=node_id, seed=seed_val, is_student_path=True)
        except Exception:
            raise HTTPException(status_code=404, detail="Question session expired. Please generate a new problem.")

    is_visual = skeleton.get("is_visual", False) and skeleton.get("answer_collection") != "mcq"
    is_correct = False
    correct_answer_str = ""
    trap_triggered = None

    if is_visual:
        # Delegate to the existing visual submit logic
        visual_params = skeleton.get("visual_params", {})
        question_mode = skeleton.get("question_mode", "")

        try:
            parsed = json.loads(student_answer) if isinstance(student_answer, str) else student_answer
        except (json.JSONDecodeError, ValueError, TypeError):
            parsed = student_answer

        # Validate against the CACHED skeleton's correct_answer (not a regenerated one)
        # Regeneration without axis_values would produce a different problem
        correct_raw = skeleton.get("correct_answer")
        visual_type = skeleton.get("visual_type", "")

        # A submission equal to the recorded correct answer is correct, whatever the
        # visual type. Without this, each widget parser had to reconstruct every text
        # form the generator can emit, and ClockSet did not: a `set_fill_in_blank`
        # ClockSet node records correct_answer '9:35 p.m.', the student types exactly
        # that, and `int("35 p.m.")` raised -> graded wrong (§10, mat_g2_mg_q4_1).
        #
        # Deliberately NOT solved by parsing digits out of both sides: '9:35 a.m.' and
        # '9:35 p.m.' both reduce to [9, 35], so that fix would mark a genuinely wrong
        # answer correct -- worse than the bug. Exact value equality cannot.
        if answers_match(student_answer, correct_raw):
            return {
                "is_correct": True,
                "correct_answer": str(correct_raw),
                "trap_triggered": None,
                "explanation": f"Correct! The answer is {correct_raw}.",
            }

        if visual_type == "PesoMoney":
            # Student submits the total amount as a number
            try:
                student_val = int(str(parsed).replace("₱", "").strip())
            except (ValueError, TypeError):
                student_val = -1
            is_correct = student_val == int(str(correct_raw))
            correct_answer_str = str(correct_raw)

        elif visual_type == "ClockSet":
            # Student submits {"hours": h, "minutes": m}. A side that does not parse as a
            # time is None, never a sentinel: both sides used to fall back to (-1, -1), so
            # an unparseable submission against a non-time key ('3' hours) compared equal
            # and a wrong or malformed answer was graded CORRECT (§10 grading_refusal_10,
            # mat_g1_mg_q4_4 seeds 8, 10, 21, 29, 39).
            student_hm = None
            correct_hm = None
            try:
                if isinstance(parsed, dict) and "hours" in parsed and "minutes" in parsed:
                    student_hm = (int(parsed["hours"]), int(parsed["minutes"]))
                elif isinstance(parsed, str) and ":" in parsed:
                    sh, sm = [int(x) for x in parsed.split(":")]
                    student_hm = (sh, sm)
            except (ValueError, TypeError):
                student_hm = None

            # correct_raw may be (h, m) tuple, [h, m] list, or "(h, m)" string
            if isinstance(correct_raw, (list, tuple)) and len(correct_raw) == 2:
                correct_hm = (int(correct_raw[0]), int(correct_raw[1]))
            elif isinstance(correct_raw, str):
                # Parse "(3, 20)" or "3:20" or "[3, 20]"
                nums = [int(x) for x in re.findall(r'\d+', correct_raw)]
                if len(nums) >= 2:
                    correct_hm = (nums[0], nums[1])
            is_correct = student_hm is not None and student_hm == correct_hm
            correct_answer_str = str(correct_raw)

        elif visual_type == "SortOrder":
            import ast as _ast
            try:
                if isinstance(parsed, str):
                    try:
                        parsed = json.loads(parsed)
                    except json.JSONDecodeError:
                        parsed = _ast.literal_eval(parsed)
                if isinstance(correct_raw, str):
                    try:
                        correct_raw = json.loads(correct_raw)
                    except json.JSONDecodeError:
                        correct_raw = _ast.literal_eval(correct_raw)
                # Compare element by element with type coercion
                if isinstance(parsed, list) and isinstance(correct_raw, list):
                    is_correct = (len(parsed) == len(correct_raw) and
                                  all(str(a) == str(b) for a, b in zip(parsed, correct_raw)))
                else:
                    is_correct = str(parsed) == str(correct_raw)
            except (json.JSONDecodeError, ValueError, TypeError):
                is_correct = str(parsed) == str(correct_raw)
            correct_answer_str = str(correct_raw)

        elif visual_type == "Categorize":
            import ast as _ast
            try:
                if isinstance(parsed, str):
                    try:
                        parsed = json.loads(parsed)
                    except json.JSONDecodeError:
                        parsed = _ast.literal_eval(parsed)
                if isinstance(correct_raw, str):
                    try:
                        correct_raw = json.loads(correct_raw)
                    except json.JSONDecodeError:
                        correct_raw = _ast.literal_eval(correct_raw)
                # Normalize keys to strings for comparison
                if isinstance(parsed, dict) and isinstance(correct_raw, dict):
                    parsed_norm = {str(k): str(v) for k, v in parsed.items()}
                    correct_norm = {str(k): str(v) for k, v in correct_raw.items()}
                    is_correct = parsed_norm == correct_norm
                else:
                    is_correct = str(parsed) == str(correct_raw)
            except (json.JSONDecodeError, TypeError):
                is_correct = str(parsed) == str(correct_raw)
            correct_answer_str = str(correct_raw)

        else:
            # Fallback: direct comparison
            is_correct = str(parsed) == str(correct_raw)
            correct_answer_str = str(correct_raw)
    else:
        # Non-visual: check format before defaulting to MCQ key compare.
        fmt = skeleton.get("format", "mcq")
        if fmt in ("cloze", "fill_in_blank"):
            # Cloze / fill-in-blank: the student submits a typed answer string
            # (e.g. "1/2", "<").  Compare case-insensitively against
            # correct_answer, NOT the MCQ correct_key.
            is_correct = str(student_answer).strip().lower() == str(skeleton.get("correct_answer", "")).strip().lower()
            correct_answer_str = str(skeleton.get("correct_answer", ""))
        elif fmt == "numeric_input":
            try:
                student_val = float(str(student_answer).strip().replace(",", "").replace("₱", ""))
                correct_val = float(str(skeleton.get("correct_answer")).replace(",", "").replace("₱", ""))
                is_correct = abs(student_val - correct_val) < 0.001
            except (ValueError, TypeError):
                is_correct = str(student_answer).strip() == str(skeleton.get("correct_answer"))
            correct_answer_str = str(skeleton.get("correct_answer"))
        elif fmt == "ordering":
            import ast as _ast
            try:
                if isinstance(student_answer, str):
                    try:
                        student_seq = json.loads(student_answer)
                    except json.JSONDecodeError:
                        student_seq = _ast.literal_eval(student_answer)
                else:
                    student_seq = student_answer
                correct_seq = skeleton.get("correct_answer")
                if isinstance(correct_seq, str):
                    try:
                        correct_seq = json.loads(correct_seq)
                    except json.JSONDecodeError:
                        correct_seq = _ast.literal_eval(correct_seq)
                is_correct = [str(x) for x in student_seq] == [str(x) for x in correct_seq]
            except:
                is_correct = str(student_answer).strip() == str(skeleton.get("correct_answer"))
            correct_answer_str = str(skeleton.get("correct_answer"))
        elif fmt == "true_false":
            # Strict parse: an unrecognised submission is NOT silently False.
            # See services.scoring.parse_bool_answer.
            is_correct = bool_answers_match(student_answer, skeleton.get("correct_answer"))
            correct_answer_str = str(skeleton.get("correct_answer"))
        elif fmt == "error_detect":
            try:
                student_parsed = json.loads(student_answer) if isinstance(student_answer, str) else student_answer
            except:
                student_parsed = {"has_error": True, "correct_value": student_answer}
            correct_ans = skeleton.get("correct_answer")
            expected_has_error = correct_ans.get("has_error", True) if isinstance(correct_ans, dict) else True
            expected_value = correct_ans.get("correct_value") if isinstance(correct_ans, dict) else correct_ans
            student_has_error = student_parsed.get("has_error", True) if isinstance(student_parsed, dict) else True
            student_value = student_parsed.get("correct_value", student_answer) if isinstance(student_parsed, dict) else student_answer
            if expected_has_error:
                if student_has_error:
                    try:
                        is_correct = abs(float(str(student_value)) - float(str(expected_value))) < 0.001
                    except:
                        is_correct = str(student_value) == str(expected_value)
                else:
                    is_correct = False
            else:
                is_correct = not student_has_error
            correct_answer_str = str(correct_ans)
        elif skeleton.get("answer_collection") not in ("mcq", None):
            # Not an MCQ: grade by VALUE. Falling through to the key comparison below
            # marked correct `sort_order` submissions wrong (§10) -- "[10, 9, 8]" was
            # tested against "A". Keyed off answer_collection rather than a format-name
            # list, so a future formatter returning a list does not re-open this.
            #
            # Only diverts when answer_collection is EXPLICITLY non-mcq. An earlier form
            # also diverted when `correct_key` was falsy, which would have stolen genuine
            # MCQs whose key is derived from their options in the branch below.
            is_correct = answers_match(student_answer, skeleton.get("correct_answer"))
            correct_answer_str = str(skeleton.get("correct_answer"))
        else:
            # MCQ: compare selected key to correct_key
            raw_opts = skeleton.get("options", {})
            correct_key = skeleton.get("correct_key")
            if not correct_key:
                for k, v in raw_opts.items():
                    if isinstance(v, dict) and v.get("trap") is None:
                        correct_key = k
                        break
            is_correct = (normalize_option_key(student_answer)
                          == normalize_option_key(correct_key or "A"))

            # Get the text of the correct option for display
            correct_opt = raw_opts.get(correct_key, {})
            if isinstance(correct_opt, dict):
                correct_answer_str = str(correct_opt.get("text", correct_opt.get("value", correct_key)))
            else:
                correct_answer_str = str(correct_opt)

            # Check if student triggered a trap
            selected_opt = raw_opts.get(normalize_option_key(student_answer), {})
            if not is_correct and isinstance(selected_opt, dict):
                trap_triggered = selected_opt.get("trap")

    explanation = (
        f"Correct! The answer is {correct_answer_str}."
        if is_correct
        else f"Not quite. The correct answer is {correct_answer_str}."
    )

    return {
        "is_correct": is_correct,
        "correct_answer": correct_answer_str,
        "trap_triggered": trap_triggered,
        "explanation": explanation,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# MATATAG LAB V2 — New Practice Gen Pipeline
# Uses the new DNA → Context → Formatter pipeline with full formatter control
# ═══════════════════════════════════════════════════════════════════════════════

from pydantic import BaseModel as PydanticBaseModel

class LabV2GenerateRequest(PydanticBaseModel):
    """Request body for /api/matatag/lab/v2/generate"""
    node_id: str
    formatter: Optional[str] = None
    difficulty_profile: Optional[Dict[str, Any]] = None  # {axis: level_or_value}
    variant_values: Optional[Dict[str, Any]] = None      # {variant: value}
    interest_theme: Optional[str] = None                 # Interest ID for word problem personalization
    seed: Optional[int] = None
    allowed_difficulties: Optional[Dict[str, List[Any]]] = None
    allowed_contexts: Optional[Dict[str, List[Any]]] = None
    allowed_formatters: Optional[List[str]] = None

class LabV2SubmitRequest(PydanticBaseModel):
    """Request body for /api/matatag/lab/v2/submit"""
    problem_id: str
    student_answer: Any

class LabV2ConfigSaveRequest(PydanticBaseModel):
    allowed_difficulties: Optional[Dict[str, List[Any]]] = None
    allowed_contexts: Optional[Dict[str, List[Any]]] = None
    allowed_formatters: Optional[List[str]] = None


@router.get("/api/matatag/node/{node_id}/capabilities")
def get_node_capabilities(node_id: str):
    """Introspect DNA to return available axes, variants, and formatters."""
    from backend.app.practice_gen.registry import NODE_TO_DNA
    from backend.app.practice_gen.generators.base_generator import _import_dna_module
    
    dnas = NODE_TO_DNA.get(node_id)
    if not dnas:
        raise HTTPException(status_code=404, detail="Node not found in registry")
        
    primary_dna_name = dnas[0]
    try:
        dna_module = _import_dna_module(primary_dna_name)
        dna_instance = getattr(dna_module, f"{primary_dna_name.upper()}_DNA", None)
    except Exception:
        dna_instance = None
    
    if not dna_instance:
        return {"difficulty_axes": {}, "compatible_formatters": []}
        
    return {
        "difficulty_axes": getattr(dna_instance, "difficulty_axes", {}),
        "compatible_formatters": getattr(dna_instance, "compatible_formatters", [])
    }


@router.post("/api/matatag/node/{node_id}/config")
def save_node_config(node_id: str, req: LabV2ConfigSaveRequest, db: Session = Depends(get_db)):
    """Save the enabled checkboxes for a node, with curriculum validation."""
    from backend.app.models import CompetencyConfiguration
    from backend.app.practice_gen.compatibility import is_variant_available_at
    import re

    # Extract grade/quarter from node_id
    match = re.match(r"mat_g(\d+)_[a-z]+_q(\d+)_\d+", node_id)
    if not match:
        raise HTTPException(status_code=400, detail=f"Invalid node_id format: {node_id}")

    grade = int(match.group(1))
    quarter = int(match.group(2))

    # Get node info to know which LC this is
    info = _pg_registry.get_node_info(node_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found.")

    dnas = _pg_registry.get_node_dnas(node_id)
    if not dnas:
        raise HTTPException(status_code=404, detail=f"No DNA found for node '{node_id}'.")

    primary_concept = dnas[0]

    # Validate allowed_contexts against curriculum gates
    if req.allowed_contexts is not None:
        for var_name, opts in req.allowed_contexts.items():
            if opts and isinstance(opts, list):
                for opt in opts:
                    if not is_variant_available_at(primary_concept, var_name, opt, grade, quarter):
                        raise HTTPException(
                            status_code=400,
                            detail=f"Variant '{var_name}={opt}' is not available until Grade {grade} Quarter {quarter} in the curriculum."
                        )

    # Validate formatter-variant compatibility: every enabled formatter must
    # support every enabled (variant, value) combo per FORMATTER_VARIANT_SUPPORT.
    # This prevents saving a config that would crash the orchestrator at
    # generate time (e.g. enabling fraction_shade + operation=subtract when the
    # cap restricts fraction_shade to identify_name/equivalent). Without this
    # check, the q4_7 bug was saved silently and only surfaced as a crash
    # (Lab) or a silent "No options available" fallback (portal).
    from backend.app.practice_gen.compatibility import FORMATTER_VARIANT_SUPPORT
    if req.allowed_formatters and req.allowed_contexts:
        fmt_caps = FORMATTER_VARIANT_SUPPORT.get(primary_concept, {})
        for fmt_name in req.allowed_formatters:
            caps = fmt_caps.get(fmt_name)
            if not caps:
                continue
            for var_name, allowed_vals in caps.items():
                if not allowed_vals:
                    continue
                enabled_vals = req.allowed_contexts.get(var_name, [])
                for val in enabled_vals:
                    if val not in allowed_vals:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Formatter '{fmt_name}' does not support variant '{var_name}={val}'. "
                                   f"Supported values: {allowed_vals}. Disable '{fmt_name}' or unselect '{var_name}={val}'."
                        )

    config = db.query(CompetencyConfiguration).filter_by(node_id=node_id).first()
    if not config:
        config = CompetencyConfiguration(node_id=node_id)
        db.add(config)

    if req.allowed_difficulties is not None:
        config.allowed_difficulties = req.allowed_difficulties
    if req.allowed_contexts is not None:
        config.allowed_contexts = req.allowed_contexts
    if req.allowed_formatters is not None:
        config.allowed_formatters = req.allowed_formatters

    db.commit()
    return {"status": "success"}


@router.get("/api/matatag/node/{node_id}/config")
def get_node_config(node_id: str, db: Session = Depends(get_db)):
    """Read the enabled checkboxes for a node."""
    from backend.app.models import CompetencyConfiguration
    config = db.query(CompetencyConfiguration).filter_by(node_id=node_id).first()
    if not config:
        return {"allowed_difficulties": {}, "allowed_contexts": [], "allowed_formatters": []}
    return {
        "allowed_difficulties": config.allowed_difficulties or {},
        "allowed_contexts": config.allowed_contexts or [],
        "allowed_formatters": config.allowed_formatters or []
    }


def _generate_lab_v2_student_problem(
    *,
    node_id: str,
    formatter: Optional[str],
    difficulty_profile: Optional[dict],
    seed: int,
    interest_theme: Optional[str],
    allowed_formatters: Optional[list[str]] = None,
    allowed_difficulties: Optional[dict] = None,
    allowed_contexts: Optional[dict] = None,
    forced_dna: Optional[str] = None,
) -> dict:
    """Pure generation seam used by the Lab v2 route and equivalence gate."""
    from backend.app.practice_gen.pipeline import run

    return run(
        node_id=node_id,
        formatter=formatter,
        difficulty_profile=difficulty_profile,
        seed=seed,
        student_interest=interest_theme,
        allowed_formatters=allowed_formatters,
        allowed_difficulties=allowed_difficulties,
        allowed_contexts=allowed_contexts,
        is_student_path=True,
        forced_dna=forced_dna,
    )


@router.post("/api/matatag/lab/v2/generate", response_model=FormattedProblem)
def matatag_lab_v2_generate(req: LabV2GenerateRequest, db: Session = Depends(get_db)):
    """
    Generate a practice problem using the new practice_gen pipeline.
    """
    from backend.app.practice_gen.pipeline import run
    from backend.app.practice_gen.registry import get_node_info

    # Get node info for grade
    info = get_node_info(req.node_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Node '{req.node_id}' not found.")
    grade = info.get("grade", 1)

    # Merge difficulty_profile and variant_values into combined profile
    # The DNA's generate_params will read both difficulty axes and variants from this dict
    combined_profile = {}
    if req.difficulty_profile:
        combined_profile.update(req.difficulty_profile)
    if req.variant_values:
        combined_profile.update(req.variant_values)

    # Generate seed if not provided
    seed = req.seed
    if seed is None:
        import random as _rand
        seed = _rand.randint(10000, 999999)
    try:
        # Single source of truth (docs/pgen_contract.md "Matatag Lab as
        # Single Source of Truth"): the Lab's Generate Preview MUST render
        # exactly what the student portal will serve for the same enabled
        # options. The previous is_lab=True widened the Lab beyond the LC's
        # competency bounds (e.g. G1 addition scalar=1.0 → 1000 in the Lab
        # vs 20 in the portal for 47 nodes), so the preview lied about what
        # students see. Drop is_lab so the Lab runs through the same
        # competency-bound clamp as the portal. The is_lab parameter is
        # retained in the orchestrator for a future opt-in "explore beyond
        # LC" toggle, but no caller exercises it now.
        problem_dict = _generate_lab_v2_student_problem(
            node_id=req.node_id,
            formatter=req.formatter,
            difficulty_profile=combined_profile if combined_profile else None,
            seed=seed,
            interest_theme=req.interest_theme,
            allowed_formatters=req.allowed_formatters,
            allowed_difficulties=req.allowed_difficulties,
            allowed_contexts=req.allowed_contexts,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

    # Cache for answer submission
    problem_id = problem_dict.get("problem_id")
    if problem_id:
        PRACTICE_GEN_CACHE[problem_id] = problem_dict

    return problem_dict



@router.post("/api/matatag/lab/v2/submit")
def matatag_lab_v2_submit(req: LabV2SubmitRequest):
    """
    Grade an answer from the v2 pipeline.

    Handles all formatter types:
    - mcq: Compare selected key (A/B/C/D) to correct_key
    - numeric_input: Compare numeric value to correct_answer
    - cloze: Compare filled text to correct_answer
    - Visual formats: Compare based on visual_type

    Returns:
    {
        "is_correct": bool,
        "correct_answer": str,
        "trap_triggered": str | null,
        "explanation": str
    }
    """
    problem = PRACTICE_GEN_CACHE.get(req.problem_id)
    if not problem:
        raise HTTPException(
            status_code=404,
            detail="Problem session expired. Please generate a new problem."
        )

    fmt = problem.get("format", "mcq")
    correct_answer = problem.get("correct_answer")
    format_data = problem.get("format_data", {})
    answer_collection = problem.get("answer_collection", "")
    is_correct = False
    trap_triggered = None

    # Normalize student answer
    student_answer = req.student_answer

    if fmt == "mcq" or answer_collection == "mcq":
        # MCQ: compare selected key to correct_key.
        # Also handles visual formats with MCQ answer collection (e.g., read_mcq)
        mcq_options = format_data.get("options") or format_data.get("mcq_options") or []
        correct_key = format_data.get("correct_key", "")

        # If no correct_key in format_data, derive from correct_answer
        if not correct_key and isinstance(correct_answer, str) and len(correct_answer) == 1:
            correct_key = correct_answer

        # Accept ONLY the key (A/B/C/D) — matching the portal and lab v1
        # graders.  Accepting the option value too produced a divergence
        # (portal=False, v1=False, v2=True for value submissions).
        if correct_key and normalize_option_key(student_answer) == normalize_option_key(correct_key):
            is_correct = True

        # Check if student triggered a trap (distractor)
        if not is_correct:
            for opt in mcq_options:
                opt_key = opt.get("key", "").upper()
                opt_val = str(opt.get("value", ""))
                if opt_key == str(student_answer).strip().upper() or opt_val == str(student_answer).strip():
                    trap_triggered = opt.get("trap")
                    break

    elif fmt == "numeric_input":
        # Numeric: compare numeric values
        try:
            student_val = float(str(student_answer).strip().replace(",", "").replace("₱", ""))
            correct_val = float(str(correct_answer).replace(",", "").replace("₱", ""))
            is_correct = abs(student_val - correct_val) < 0.001
        except (ValueError, TypeError):
            is_correct = str(student_answer).strip() == str(correct_answer)

    elif fmt == "cloze" or fmt == "fill_in_blank":
        # Cloze: compare text (case-insensitive)
        is_correct = str(student_answer).strip().lower() == str(correct_answer).lower()

    elif fmt == "ordering":
        # Ordering: compare sequence
        import ast
        try:
            if isinstance(student_answer, str):
                student_seq = json.loads(student_answer)
            else:
                student_seq = student_answer
            correct_seq = correct_answer
            if isinstance(correct_seq, str):
                correct_seq = json.loads(correct_seq)
            is_correct = student_seq == correct_seq
        except (json.JSONDecodeError, ValueError):
            is_correct = str(student_answer).strip() == str(correct_answer)

    elif fmt == "true_false":
        # True/False: both sides must PARSE as booleans and agree. An unrecognised
        # submission is not silently False -- see services.scoring.parse_bool_answer.
        is_correct = bool_answers_match(student_answer, correct_answer)

    elif fmt == "error_detect":
        # Error detect: two-step answer
        # correct_answer is {"has_error": bool, "correct_value": int}
        # student_answer is JSON: {"has_error": bool, "correct_value": str/int}
        try:
            student_parsed = json.loads(student_answer) if isinstance(student_answer, str) else student_answer
        except (json.JSONDecodeError, ValueError):
            student_parsed = {"has_error": True, "correct_value": student_answer}

        expected_has_error = correct_answer.get("has_error", True) if isinstance(correct_answer, dict) else True
        expected_value = correct_answer.get("correct_value") if isinstance(correct_answer, dict) else correct_answer

        student_has_error = student_parsed.get("has_error", True) if isinstance(student_parsed, dict) else True
        student_value = student_parsed.get("correct_value", student_answer) if isinstance(student_parsed, dict) else student_answer

        if expected_has_error:
            # There IS an error: student must say has_error=True AND give correct value
            if student_has_error:
                try:
                    is_correct = abs(float(str(student_value)) - float(str(expected_value))) < 0.001
                except (ValueError, TypeError):
                    is_correct = str(student_value) == str(expected_value)
            else:
                is_correct = False  # Student said no error, but there is one
        else:
            # There is NO error: student must say has_error=False
            is_correct = not student_has_error

    else:
        # Visual formats or unknown - try direct comparison
        # For visual formats, the answer might be in various formats
        is_visual = problem.get("is_visual", False)
        if is_visual:
            visual_type = problem.get("visual_type", "")
            try:
                parsed = json.loads(student_answer) if isinstance(student_answer, str) else student_answer
            except (json.JSONDecodeError, ValueError, TypeError):
                parsed = student_answer

            # Handle specific visual types
            if visual_type == "NumberLine":
                try:
                    student_val = int(str(parsed))
                    correct_val = int(str(correct_answer))
                    is_correct = student_val == correct_val
                except (ValueError, TypeError):
                    is_correct = str(parsed) == str(correct_answer)
            else:
                # Generic comparison, through the SHARED shape-keyed comparator.
                # This branch used to be `str(parsed) == str(correct_answer)`: raw, so a
                # submission of "  1/4  " for a key of "1/4" was refused here while the
                # portal and Lab v1 (which both route through answers_match) accepted it.
                # Measured 2026-09-12: 9 of 256 whitespace-padded value submissions, all
                # set_click / set_fill_in_blank -- formats this `elif` chain does not name,
                # which is the same unrecognised-format fallthrough §10 was built for.
                is_correct = answers_match(parsed, correct_answer)
        else:
            # Fallback: the shared shape-keyed comparator, not a raw string compare.
            is_correct = answers_match(student_answer, correct_answer)

    # Build explanation
    correct_display = str(correct_answer)
    if fmt == "mcq" or answer_collection == "mcq":
        # Show the text of the correct option
        all_options = format_data.get("options") or format_data.get("mcq_options") or []
        c_key = format_data.get("correct_key", "")
        if not c_key and isinstance(correct_answer, str) and len(correct_answer) == 1:
            c_key = correct_answer
        for opt in all_options:
            if opt.get("key") == c_key or opt.get("is_correct"):
                correct_display = f"{opt.get('key', c_key)}: {opt.get('value', opt.get('text', correct_answer))}"
                break
    elif fmt == "error_detect":
        has_error = format_data.get("has_error", True)
        correct_value = format_data.get("correct_value")
        actor = format_data.get("actor_name", "the student")
        actors_answer = format_data.get("actors_answer")
        if has_error:
            correct_display = f"No, {actor} is wrong. The correct answer is {correct_value}."
        else:
            correct_display = f"Yes, {actor} is correct! The answer is {correct_value}."

    explanation = (
        f"Correct! {correct_display}"
        if is_correct
        else f"Not quite. {correct_display}"
    ) if fmt == "error_detect" else (
        f"Correct! The answer is {correct_display}."
        if is_correct
        else f"Not quite. The correct answer is {correct_display}."
    )

    return {
        "is_correct": is_correct,
        "correct_answer": correct_display,
        "trap_triggered": trap_triggered,
        "explanation": explanation,
    }



@router.get("/api/matatag/progress/{student_id}")
def get_matatag_progress(student_id: int, db: Session = Depends(get_db)):
    """
    Get a student's MATATAG progress organized by content area with grade/quarter position.
    
    Returns:
    {
        "student_grade": 1,
        "content_areas": [
            {
                "key": "NA",
                "title": "Number and Algebra",
                "color": "#8b5cf6",
                "emoji": "🔢",
                "current_grade": 1,
                "current_quarter": 1,
                "quarter_competencies": 10,
                "quarter_mastered": 3,
                "quarter_active": 1,
                "total_competencies": 45,
                "total_mastered": 3
            },
            ...
        ]
    }
    """
    student = db.query(models.StudentProfile).filter(models.StudentProfile.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    
    student_grade = student.grade if student.grade > 0 else 1
    
    # Content area mapping
    content_areas = {
        "na": {"key": "NA", "title": "Number and Algebra", "color": "#8b5cf6", "emoji": "🔢"},
        "mg": {"key": "MG", "title": "Measurement and Geometry", "color": "#f59e0b", "emoji": "📐"},
        "dp": {"key": "DP", "title": "Data and Probability", "color": "#10b981", "emoji": "📊"},
    }
    
    result = {
        "student_grade": student_grade,
        "content_areas": []
    }
    
    for area_code, area_info in content_areas.items():
        # Find all nodes for this content area
        # Node ID pattern: mat_g{grade}_{area}_{quarter}_{num}
        nodes = db.query(models.SkillNode).filter(
            models.SkillNode.id.like(f"mat_g%_{area_code}_%")
        ).all()
        
        if not nodes:
            # No nodes in DB yet - use defaults
            result["content_areas"].append({
                **area_info,
                "current_grade": student_grade,
                "current_quarter": 1,
                "quarter_competencies": 0,
                "quarter_mastered": 0,
                "quarter_active": 0,
                "total_competencies": 0,
                "total_mastered": 0
            })
            continue
        
        # Parse node IDs to organize by grade and quarter
        # e.g., mat_g1_na_q2_3 -> grade=1, quarter=2, num=3
        import re
        node_info = []
        for n in nodes:
            match = re.match(r"mat_g(\d+)_([a-z]+)_q(\d+)_(\d+)", n.id)
            if match:
                node_info.append({
                    "id": n.id,
                    "grade": int(match.group(1)),
                    "area": match.group(2),
                    "quarter": int(match.group(3)),
                    "num": int(match.group(4)),
                    "title": n.title
                })
        
        # Get mastery states for this student
        node_ids = [n["id"] for n in node_info]
        mastery_states = db.query(models.MasteryState).filter(
            models.MasteryState.student_id == student_id,
            models.MasteryState.skill_id.in_(node_ids)
        ).all()
        mastery_map = {m.skill_id: m.status for m in mastery_states}
        
        # Determine current position (first non-mastered node at or below student's grade)
        # Sort by grade, then quarter, then num
        node_info.sort(key=lambda x: (x["grade"], x["quarter"], x["num"]))
        
        # Filter to nodes at or below student's grade level
        eligible_nodes = [n for n in node_info if n["grade"] <= student_grade]
        
        # Find current position - first node that's not mastered
        current_grade = student_grade
        current_quarter = 1
        for n in eligible_nodes:
            status = mastery_map.get(n["id"], "not_started")
            if status != "mastered":
                current_grade = n["grade"]
                current_quarter = n["quarter"]
                break
        else:
            # All mastered - move to next available
            if eligible_nodes:
                last = eligible_nodes[-1]
                current_grade = last["grade"]
                current_quarter = min(last["quarter"] + 1, 4)
                if current_quarter > 4:
                    current_grade = min(last["grade"] + 1, 10)
                    current_quarter = 1
        
        # Count competencies in current quarter
        quarter_nodes = [n for n in node_info if n["grade"] == current_grade and n["quarter"] == current_quarter]
        quarter_mastered = sum(1 for n in quarter_nodes if mastery_map.get(n["id"]) == "mastered")
        quarter_active = sum(1 for n in quarter_nodes if mastery_map.get(n["id"]) == "active")
        
        # Total counts
        total_mastered = sum(1 for n in node_info if mastery_map.get(n["id"]) == "mastered")
        
        result["content_areas"].append({
            **area_info,
            "current_grade": current_grade,
            "current_quarter": current_quarter,
            "quarter_competencies": len(quarter_nodes),
            "quarter_mastered": quarter_mastered,
            "quarter_active": quarter_active,
            "total_competencies": len(node_info),
            "total_mastered": total_mastered
        })
    
    return result





# ===========================================================================
# INTRO CONTENT ENDPOINTS
# ===========================================================================

from backend.app.intro_gen import generate_intro_content, get_available_intro_nodes, get_interest_themes



@router.get("/api/matatag/intro/nodes")
def list_intro_nodes():
    """List all nodes that have intro content available."""
    return {"nodes": get_available_intro_nodes()}



@router.get("/api/matatag/intro/interests")
def list_intro_interests(grade: int = 1):
    """List interest themes available for a grade level."""
    return {"interests": get_interest_themes(grade)}



@router.get("/api/matatag/intro/{node_key}")
def get_intro_content(node_key: str, interest: str = None, seed: int = None, student_id: int = None, db: Session = Depends(get_db)):
    """
    Generate intro content for a MATATAG node.
    
    - node_key: e.g., "g1_na_q1"
    - interest: optional interest theme key (e.g., "basketball", "pets")
    - seed: optional seed for reproducibility
    - student_id: optional student ID to load interest preference dynamically
    """
    if student_id and not interest:
        student = db.query(models.StudentProfile).filter(models.StudentProfile.id == student_id).first()
        if student:
            interests_str = _combined_interests(student).lower()
            available_interests = get_interest_themes(student.grade or 1)
            for item in available_interests:
                key = item["key"].lower()
                if key in interests_str:
                    interest = item["key"]
                    break
                    
    result = generate_intro_content(node_key, interest_key=interest, seed=seed)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result



@router.post("/api/matatag/intro/{node_key}/viewed")
def mark_intro_viewed(node_key: str, student_id: int, db: Session = Depends(get_db)):
    """Mark the intro for a node as viewed by a student."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    stmt = pg_insert(models.NodeIntroView).values(
        student_id=student_id,
        node_key=node_key,
    ).on_conflict_do_nothing(constraint="uq_student_node_intro")
    db.execute(stmt)
    db.commit()
    record = db.query(models.NodeIntroView).filter_by(
        student_id=student_id, node_key=node_key
    ).first()
    return {"status": "ok", "viewed_at": record.viewed_at.isoformat() if record else None}



@router.get("/api/matatag/intro/{node_key}/status")
def get_intro_status(node_key: str, student_id: int, db: Session = Depends(get_db)):
    """Check whether a student has viewed the intro for a node."""
    record = db.query(models.NodeIntroView).filter_by(
        student_id=student_id, node_key=node_key
    ).first()
    if record:
        return {"viewed": True, "viewed_at": record.viewed_at.isoformat()}
    return {"viewed": False, "viewed_at": None}

