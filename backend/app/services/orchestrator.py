from typing import Any, Dict, List, Optional
import random

from backend.app.practice_gen.dna.base import FormattedProblem, QuestionContext
from backend.app.practice_gen.registry import get_node_dnas, get_node_competency_bounds
from backend.app.practice_gen.compatibility import (
    FormatterNotEligible,
    get_formatters_for_dna,
    get_compatible_formatters_for_variant,
)
from backend.app.practice_gen.axes_catalog import get_axes_for_concept
from backend.app.practice_gen.adapter import _get_dna_instance, _uniform_choice, apply_formatter, apply_experience
from backend.app.practice_gen.medium_composition import compose_for_node
from backend.app.practice_gen.generators.base_generator import generate_context

class PracticeOrchestrator:
    """
    Bridge Layer separating the generation logic from the FastAPI routing/server layer.
    Replaces direct `pipeline.run` and `adapter.py` top-level functions to handle
    dependency injection and state management context wrapping.
    """
    
    @staticmethod
    def generate_problem(
        node_id: str,
        seed: Optional[int] = None,
        difficulty_profile: Optional[Dict[str, Any]] = None,
        interest_theme: Optional[str] = None,
        formatter: Optional[str] = None,
        experience: str = "standard",
        experience_config: Optional[Dict] = None,
        allowed_formatters: Optional[List[str]] = None,
        allowed_difficulties: Optional[Dict[str, List[Any]]] = None,
        allowed_contexts: Optional[Dict[str, List[str]]] = None,
        is_lab: bool = False,
        is_student_path: bool = False,
        forced_dna: Optional[str] = None,
    ) -> FormattedProblem:
        if seed is None:
            seed = random.randint(10000, 99999)
        rng = random.Random(seed)
        
        # Merge allowed configs into a local difficulty_profile
        local_difficulty_profile = dict(difficulty_profile) if difficulty_profile else {}
        
        # If the UI sends multi-select variants as a list, pick one randomly for this generation
        keys_to_remove = []
        for k, v in local_difficulty_profile.items():
            if isinstance(v, str):
                v = v.strip()
                if v.startswith("[") and v.endswith("]"):
                    import ast
                    try:
                        v = ast.literal_eval(v)
                    except Exception:
                        pass
                elif "," in v:
                    v = [opt.strip() for opt in v.split(",") if opt.strip()]
            
            if isinstance(v, list) and len(v) > 0:
                local_difficulty_profile[k] = rng.choice(v)
            elif v in ("", "any", "random", None):
                keys_to_remove.append(k)
                
        for k in keys_to_remove:
            del local_difficulty_profile[k]

        # §2D — a saved configuration may not reach past the node's competency.
        #
        # These two branches used to apply whatever they were handed, unchecked. Measured
        # 2026-08-27 on mat_g3_na_q3_1, whose competency binds task_type to four PROPERTY
        # types with max_product=90: a config naming task_type='two_step' rendered
        # "What is 40 x 10?" -- a product of 400, and a task the clause does not name. The
        # same route leaked NOT_YET_KNOWN vocabulary into Grade 1 ("737 is 7 hundreds,
        # 3 tens, and 7 ones" on mat_g1_na_q2_4).
        #
        # Every §1A/§1B/§1D check enforces bounds on the PIPELINE path; this path routed
        # around all of them, so a configuration that was legal when it was saved -- or
        # never legal at all -- served content beyond the grade. MATATAG adherence is the
        # first identity of this system, so the offered options are intersected with the
        # node's CURRENT bounds and an empty intersection raises. Silently falling back to
        # an unconstrained pick would hide exactly the stale-config case this exists to
        # catch (CLAUDE.md #3: no silent defaults).
        _bounds_cache: Dict[str, Dict[str, Any]] = {}

        def _competency_allows(dim: str, options: List[Any]) -> List[Any]:
            """Options this node's competency actually permits for `dim`."""
            if not _bounds_cache:
                for _dna in (get_node_dnas(node_id) or []):
                    try:
                        _bounds_cache[_dna] = get_node_competency_bounds(node_id, _dna) or {}
                    except Exception:
                        _bounds_cache[_dna] = {}
            bound_vals = None
            for _b in _bounds_cache.values():
                if dim in _b:
                    bv = _b[dim]
                    # Only a LIST bound is a literal set of option values. Two other bound
                    # shapes exist and neither can be compared against raw options:
                    #
                    #   * a 2-tuple is a (min, max) numeric range, enforced downstream by
                    #     the generators and asserted by §1A/§1B;
                    #   * a bare string is a SCOPE SENTINEL whose meaning lives in the
                    #     DNA's scope resolution -- mat_g1_na_q1_0 binds
                    #     skip_interval='by_1' while the Lab offers ['1','2','5',...], and
                    #     mat_g3_na_q3_1 binds table='6_7_8_9'. Comparing the two
                    #     vocabularies as strings is a category error: it refused 144
                    #     legitimate configs on three nodes when this gate first landed.
                    #
                    # KNOWN GAP, named rather than papered over: a configuration CAN still
                    # reach past a sentinel-bound axis. Closing it needs the sentinel
                    # resolved to its value set, which is per-DNA scope logic. The defect
                    # that motivated §2D (task_type bound to a literal list) is covered.
                    if not isinstance(bv, list):
                        return list(options)
                    bound_vals = {str(x) for x in bv}
                    break
            if bound_vals is None:
                return list(options)          # unbound axis: the config is free to choose
            return [o for o in options if str(o) in bound_vals]

        for _source, _label in ((allowed_difficulties, "allowed_difficulties"),
                                (allowed_contexts, "allowed_contexts")):
            if not _source:
                continue
            for dim, opts in _source.items():
                if not (opts and isinstance(opts, list) and len(opts) > 0):
                    continue
                if _label == "allowed_difficulties" and dim in local_difficulty_profile:
                    continue
                permitted = _competency_allows(dim, opts)
                if not permitted:
                    raise ValueError(
                        f"§2D: configuration offers {dim}={opts!r} for node '{node_id}', "
                        f"but its competency permits none of those values. Serving one "
                        f"would put content outside the node's curriculum in front of a "
                        f"student. This usually means a saved configuration outlived a "
                        f"competency change -- re-save it against the current bounds."
                    )
                local_difficulty_profile[dim] = rng.choice(permitted)

        dna_names = get_node_dnas(node_id)
        if not dna_names:
            raise ValueError(f"No DNA mappings found for node_id '{node_id}'")

        primary_concept = forced_dna if (forced_dna and forced_dna in dna_names) else dna_names[0]

        # Vocabulary gating injection
        from backend.app.practice_gen.registry import _KG_NODES
        node_kg = _KG_NODES.get(node_id, {})
        not_yet_known = node_kg.get("NOT_YET_KNOWN", [])
        if "remainder" in not_yet_known and "remainder" not in local_difficulty_profile:
            local_difficulty_profile["remainder"] = "none"

        # Inject non-continuous variants from competency bounds
        # This ensures variants like 'operation'='add_subtract' are applied even in lab mode
        competency_bounds = get_node_competency_bounds(node_id, primary_concept)
        if not is_student_path and not is_lab and difficulty_profile:
            for k, v in difficulty_profile.items():
                if k in competency_bounds:
                    bound_val = competency_bounds[k]
                    if isinstance(bound_val, tuple) and len(bound_val) == 2:
                        continue  # Continuous bounds
                    # Discrete bounds check
                    if k == "regrouping":
                        if bound_val is False and v not in ("none", False):
                            raise ValueError(f"Boundary violation: requesting out-of-bounds discrete variant regrouping='{v}' on non-student path.")
                        if bound_val is True and v not in ("ones", True, "one_place"):
                            raise ValueError(f"Boundary violation: requesting out-of-bounds discrete variant regrouping='{v}' on non-student path.")
                    else:
                        # Compare on the string form. The competency bounds and the
                        # Lab's variant vocabulary disagree on scalar type for some
                        # axes — registry.py binds missing_number's `tables` as ints
                        # [2,3,4,5,10] while VARIANTS_BY_DNA declares them as strings
                        # — so an identity comparison rejected the Lab's own valid
                        # selection ("tables='2' is out of bounds" against a bound
                        # list that contains 2). This restores the intended check
                        # rather than relaxing it: the value must still be inside the
                        # competency's allowed set.
                        if isinstance(bound_val, list):
                            if str(v) not in {str(b) for b in bound_val}:
                                raise ValueError(f"Boundary violation: requesting out-of-bounds discrete variant {k}='{v}' on non-student path.")
                        else:
                            if str(v) != str(bound_val):
                                raise ValueError(f"Boundary violation: requesting out-of-bounds discrete variant {k}='{v}' on non-student path.")

        _bound_injected = set()      # keys filled from the PRIMARY concept's bounds just below
        for k, v in competency_bounds.items():
            if not isinstance(v, tuple) and k not in local_difficulty_profile:
                local_difficulty_profile[k] = v
                _bound_injected.add(k)

        def _own_profile(d: str):
            """The profile and competency bounds DNA `d` is judged against when a formatter
            is named: `d`'s OWN discrete bounds in place of the primary concept's.

            Competency bounds are per (lc, DNA), but the profile above is filled from the
            primary concept's only. On mat_g1_mg_q4_4 (time_reading, calendar) that put
            time_reading's context='word_problem' in front of `calendar`, which declares no
            context axis, so a named formatter refused calendar while the student path
            served it; and calendar's own sentinel 'days_and_months' was never in the
            profile to narrow (§2C formatters_served_are_advertised, owner ruling 67).
            Used only where a formatter is named, so the student path is unchanged.
            """
            if d == primary_concept:
                return local_difficulty_profile, competency_bounds
            own = get_node_competency_bounds(node_id, d)
            prof = {k: v for k, v in local_difficulty_profile.items() if k not in _bound_injected}
            for k, v in own.items():
                if not isinstance(v, tuple) and k not in prof:
                    prof[k] = v
            return prof, own

        # Single source of truth for normalizing scalars (0.0-1.0) into proper dimension values
        axes = get_axes_for_concept(primary_concept)
        _scope_axis_bound = False
        for axis in axes:
            if axis.get("dim_type") == "continuous":
                axis_name = axis["name"]
                if axis_name not in local_difficulty_profile:
                    # A continuous axis the node's COMPETENCY bounds is a scope
                    # parameter, not a difficulty knob: `max_sum (0, 20)` is the
                    # curriculum saying "sums up to 20", and MATATAG expects the
                    # pupil to meet that whole range. Pinning it to the catalog
                    # default froze every such node near the bottom of its own
                    # range, because the default is 0.5 and the mapping below is
                    # logarithmic -- 0.5 lands at roughly a quarter of the ceiling.
                    #
                    # Measured before this fix: 45 of the 49 (node, continuous
                    # competency bound) pairs in the tree served less than HALF
                    # their competency ceiling, and nothing on the student path
                    # could raise them. The student portal calls the pipeline with
                    # no difficulty_profile at all, so the catalog default was the
                    # only value a pupil ever saw:
                    #
                    #   mat_g1_na_q1_9  "sums up to 20"    -> ceiling 5,   two
                    #                   distinct answers (2 and 3) across 200 seeds
                    #   mat_g1_na_q2_6  "sums up to 100"   -> ceiling 14
                    #   mat_g3_na_q2_1  bound (0, 10000)   -> ceiling 250
                    #
                    # A blind Attester ruled `sums up to 20` NOT_PROVIDED on that
                    # first node, and it was right: the node cannot reach its own
                    # curriculum scope. Content Rule 3 -- address the full scope of
                    # the competency, not merely stay inside it.
                    #
                    # So sample the scope axis per seed instead of pinning it. `rng`
                    # is seeded from the problem seed, so this stays deterministic
                    # (Protocol 6) and a set of problems now spans the range the
                    # competency names. `number_difficulty` is deliberately NOT
                    # included: it is the adaptivity input, never a competency
                    # bound, and randomising it would fight the mastery engine
                    # rather than widen curriculum coverage.
                    bound = competency_bounds.get(axis_name)
                    if isinstance(bound, tuple) and len(bound) == 2:
                        # 1.0, not a sample. The competency's ceiling IS the scope
                        # MATATAG grants, so the candidate pool should be the whole of
                        # it; where the pupil lands inside it is what difficulty decides.
                        #
                        # Sampling the ceiling instead (the first version of this fix)
                        # put a uniform scalar through a LOGARITHMIC mapping, which
                        # yields log-uniform ceilings -- mostly small ones. It lifted
                        # mat_g1_na_q1_9 from 2 distinct answers to 11 but left p50=2,
                        # p90=5 on a ceiling of 20, and a blind Attester ruled `sums up
                        # to 20` NOT_PROVIDED a second time, correctly: "bridging-to-ten
                        # and the 10-to-20 region are wholly untested".
                        local_difficulty_profile[axis_name] = 1.0
                        _scope_axis_bound = True
                    else:
                        local_difficulty_profile[axis_name] = axis.get("default", 0.5)

        # With the scope axis opened to the full competency range, `number_difficulty`
        # is what places the item inside it -- and on the student path nothing ever set
        # it either, so every problem a pupil ever saw was generated at the catalog
        # default of 0.5. Vary it per seed so a practice set spans the range the
        # competency names.
        #
        # This does NOT fight the mastery engine. The block above only fills axes ABSENT
        # from the profile, so a caller-supplied number_difficulty is left untouched;
        # this changes behaviour only where nothing specified a difficulty at all, which
        # today is every student-path request (practice_router.py passes no
        # difficulty_profile). Confined to nodes carrying a competency-bound scope axis:
        # whether a frozen 0.5 is also wrong for the rest of the tree is a larger
        # question, named in the ledger rather than answered by a side effect.
        #
        # Two things had to land before this was safe, and both are now in:
        # addition.py's candidate pool is bounded (it was O(ceiling^2) and spun for 141
        # CPU-minutes at a ceiling of 10 000), and the zero factor is out of
        # multiplication's default table pool (it rendered empty grids).
        if _scope_axis_bound and "number_difficulty" not in (difficulty_profile or {}):
            local_difficulty_profile["number_difficulty"] = rng.random()

        for axis in axes:
            if axis.get("dim_type") == "continuous" and axis["name"] in local_difficulty_profile:
                val = local_difficulty_profile[axis["name"]]
                if isinstance(val, (float, int)) and val <= 2.0:
                    if is_lab:
                        # For lab manual testing, use axis default bounds
                        min_val = axis.get("default_min", 1)
                        max_val = axis.get("default_max", 100)
                    else:
                        competency_bounds = get_node_competency_bounds(node_id, primary_concept)
                        bounds = competency_bounds.get(axis["name"])
                        if bounds:
                            min_val, max_val = bounds
                        else:
                            min_val = axis.get("default_min", 1)
                            max_val = axis.get("default_max", 100)
                    
                    scale_type = axis.get("scale", "linear")
                    # Calculate window ceiling t_hi if not number_difficulty
                    if axis["name"] != "number_difficulty":
                        divisions = axis.get("divisions", 5)
                        w = 1.0 / divisions
                        t_val = val * (1.0 - w) + w
                    else:
                        t_val = val

                    if scale_type == "logarithmic":
                        from backend.app.practice_gen.axes_catalog import log_scale_value
                        mapped_val = log_scale_value(min_val, max_val, t_val)
                    else:
                        if isinstance(min_val, float) or isinstance(max_val, float) or (max_val - min_val <= 2):
                            mapped_val = round(min_val + t_val * (max_val - min_val), 2)
                        else:
                            mapped_val = int(min_val + t_val * (max_val - min_val))
                    local_difficulty_profile[axis["name"]] = mapped_val

        # Grade/quarter parsed up front: the candidate-DNA filter below needs them
        # to apply curriculum availability, and they were previously derived only
        # further down (after DNA selection had already happened).
        import re as _re
        _g_match = _re.search(r"mat_g(\d+)", node_id)
        _node_grade = int(_g_match.group(1)) if _g_match else 1
        _q_match = _re.search(r"_q(\d+)", node_id)
        _node_quarter = int(_q_match.group(1)) if _q_match else 1

        # Filter DNAs by requested formatter or allowed_formatters and variant compatibility
        from backend.app.practice_gen.compatibility import (
            VARIANTS_BY_DNA,
            is_variant_supported,
            is_variant_available_at,
            FORMATTER_NUMERIC_LIMITS,
            FORMATTER_VARIANT_SUPPORT,
        )
        node_max_value = max(
            (b[1] for b in competency_bounds.values()
             if isinstance(b, tuple) and len(b) == 2),
            default=0,
        )
        valid_dnas = []
        for d in dna_names:
            available_for_d = get_formatters_for_dna(d)
            # node_max_value comes from competency_bounds, which can be empty
            # for nodes relying purely on axis-scalar defaults (no explicit
            # per-node override) — that must not silently disable the numeric
            # filter (default=0 would let a >100 emoji_pictorial group through).
            # Fall back to this DNA's own param_bounds ceiling for the grade.
            d_max_value = node_max_value
            if d_max_value <= 0:
                import re as _re
                _grade_match = _re.search(r"mat_g(\d+)", node_id)
                _grade = int(_grade_match.group(1)) if _grade_match else 1
                d_bounds = _get_dna_instance(d).param_bounds.get(f"g{_grade}", {})
                d_max_value = max(
                    (b[1] for b in d_bounds.values() if isinstance(b, tuple) and len(b) == 2),
                    default=0,
                )
            # Filter by numeric limit
            available_for_d = [
                fmt for fmt in available_for_d
                if FORMATTER_NUMERIC_LIMITS.get(fmt, {}).get("max_val", float("inf")) >= d_max_value
            ]
            if formatter and formatter not in available_for_d:
                continue
            if allowed_formatters and not any(f in available_for_d for f in allowed_formatters):
                continue
            
            # Ensure the DNA is compatible with the requested variant profile.
            # This must run even when no formatter was requested: a node with
            # multiple candidate DNAs (e.g. shapes_2d + comparing_ordering)
            # can have a competency-bound value in local_difficulty_profile
            # (e.g. task_type="compare_shapes") that is meaningless -- and a
            # generation-time crash, not silently ignored -- for a sibling
            # DNA that reuses the same variant *name* with a disjoint set of
            # values. Reject any candidate DNA whose own registered variant
            # vocabulary doesn't recognize a value it's about to receive,
            # regardless of whether a specific formatter was requested.
            dna_compatible = True
            for var_name, var_val in local_difficulty_profile.items():
                registered_values = VARIANTS_BY_DNA.get(d, {}).get(var_name)
                if registered_values is not None and var_val not in registered_values:
                    # Only a real cross-DNA incompatibility if var_val is a
                    # genuine, enumerable variant value for *some other*
                    # candidate DNA on this node -- not a composite/scope
                    # ground-truth value (e.g. missing_number's operation=
                    # "addition_subtraction") that was never a literal
                    # Lab-selectable option for any DNA in the first place.
                    # base_generator.py's own curriculum-gate check exempts
                    # these same composite values for the same reason.
                    is_enumerable_elsewhere = any(
                        var_val in VARIANTS_BY_DNA.get(other, {}).get(var_name, [])
                        for other in dna_names if other != d
                    )
                    if is_enumerable_elsewhere:
                        dna_compatible = False
                        break
            if dna_compatible and formatter:
                dim_names = {axis["name"] for axis in get_axes_for_concept(d)}
                d_profile, d_bounds = _own_profile(d)
                for var_name, var_val in d_profile.items():
                    if var_name in dim_names:
                        continue  # Skip difficulty dimensions
                    
                    # If this is a registered variant for the concept, check if it's supported.
                    #
                    # Only *Lab-selectable* values are checked against
                    # FORMATTER_VARIANT_SUPPORT. local_difficulty_profile also carries
                    # the registry's competency bindings, and some of those are
                    # composite ground-truth scopes the DNA resolves internally rather
                    # than literal options (counting's skip_interval="by_1", patterns'
                    # pattern_type="increasing_or_decreasing", ask_type="identify_valid").
                    # FORMATTER_VARIANT_SUPPORT enumerates only literal options, so such
                    # a scope was never "supported" for any formatter and rejected every
                    # candidate DNA — meaning any request that named a formatter (i.e.
                    # every Lab preview) raised "Formatter 'X' is not supported by any
                    # DNA" for the 22 nodes bound this way. Same exemption, and same
                    # reasoning, as the composite-value carve-out just above.
                    #
                    # A synthesized scope is still checked when the compatibility
                    # table *explicitly restricts this variant for this formatter* —
                    # that is the table author declaring "this formatter can only
                    # render these values of this axis", which is exactly how a
                    # visual formatter refuses a scope it cannot draw (see
                    # patterns/pattern_sequence restricting ask_type).
                    registered_values = VARIANTS_BY_DNA.get(d, {}).get(var_name)
                    if registered_values is not None:
                        formatter_restrictions = FORMATTER_VARIANT_SUPPORT.get(d, {}).get(formatter)
                        explicitly_restricted = (
                            isinstance(formatter_restrictions, dict)
                            and var_name in formatter_restrictions
                        )
                        # The exemption covers only values the *registry* injected
                        # from this node's competency bounds and that no DNA lists
                        # as a literal option. A caller-supplied value (the Lab
                        # sending operation='add' to `fractions` at G1Q4) is still
                        # checked, so a sibling DNA can serve the request rather
                        # than the pipeline raising further downstream.
                        bound_val = d_bounds.get(var_name)
                        is_registry_scope = (
                            bound_val is not None
                            and str(var_val) == str(bound_val)
                            and var_val not in registered_values
                        )
                        if is_registry_scope and not explicitly_restricted:
                            continue
                        # A composite sentinel the DNA expands per seed is asked as the
                        # set of its members (owner ruling 67), through the table the
                        # DNA's own resolution reads. Compared literally, it is supported
                        # by no formatter that restricts the axis, so this path refused
                        # pairs the student path serves -- it checks the EXPANDED value
                        # -- and 30 such pairs were never advertised (§2C). Expanded even
                        # where a formatter's caps list the sentinel itself
                        # (ruler_measure lists 'compare_length_or_distance'): the DNA
                        # never hands the formatter the sentinel, only a member, and the
                        # student path refuses a member the caps omit.
                        _members = _get_dna_instance(d).expand_scope(var_name, var_val, _node_grade)
                        if _members is not None:
                            var_val = _members
                        # A competency naming SEVERAL values of one variant binds the
                        # list of them (registry._parse_competency_bounds: counting's
                        # `direction`, fractions' `fraction_model`, multiplication's
                        # `group_form`). A list is not a value, so passing it straight
                        # to is_variant_supported asked "does this formatter support
                        # the literal list?" -- always no -- and disqualified every
                        # DNA, which surfaced as `Forced DNA 'counting' not compatible`
                        # on mat_g1_na_q1_0/emoji_pictorial.
                        #
                        # The right question is whether the formatter can render AT
                        # LEAST ONE of the named values. It is then narrowed to
                        # exactly the supported subset once the DNA is chosen (see
                        # `_narrow_listed_variants` below), so a formatter that can
                        # only draw part of the competency still cannot be handed the
                        # part it cannot draw -- emoji_pictorial keeps counting
                        # forward while mcq/cloze serve both directions.
                        if isinstance(var_val, (list, tuple)):
                            if not any(
                                is_variant_supported(d, formatter, var_name, v)
                                and is_variant_available_at(
                                    d, var_name, str(v), _node_grade, _node_quarter)
                                for v in var_val
                            ):
                                dna_compatible = False
                                break
                            continue
                        if not is_variant_supported(d, formatter, var_name, var_val):
                            dna_compatible = False
                            break
                        # Curriculum availability is part of "can this DNA serve
                        # this request", not just formatter support: `fractions`
                        # registers operation='add', but base_generator's gate
                        # rejects it at G1Q4, so selecting the DNA here only moved
                        # the failure downstream. Disqualifying it lets a sibling
                        # DNA on the node serve the request instead.
                        if not is_variant_available_at(d, var_name, str(var_val), _node_grade, _node_quarter):
                            dna_compatible = False
                            break
                    else:
                        # DNA doesn't register this variant.
                        # For context, non-pure values require a word problem/story capability.
                        if var_name == "context" and var_val != "pure":
                            dna_compatible = False
                            break
                        # An axis the formatter RESTRICTS that VARIANTS_BY_DNA does not
                        # declare. The student path's filter checks it (on the resolved
                        # value) and refuses; this path skipped it and served the pair,
                        # so mat_g3_na_q4_0 advertised array_grid_read -- caps
                        # task_type=['find_quotient'] -- for task_type=['number_line_jumps',
                        # 'inverse_of_multiplication'] and rendered quotient arrays the
                        # competency does not name, and no student seed ever served it
                        # (§2C formatters_reachable). Same rule, asked of the bound: does
                        # the formatter show at least one value it names?
                        _caps_vals = (FORMATTER_VARIANT_SUPPORT.get(d, {}).get(formatter) or {}).get(var_name)
                        if isinstance(_caps_vals, list) and _caps_vals and var_val is not None:
                            _vals = (_get_dna_instance(d).expand_scope(var_name, var_val, _node_grade)
                                     or (list(var_val) if isinstance(var_val, (list, tuple)) else [var_val]))
                            if not any(str(v) in {str(c) for c in _caps_vals} for v in _vals):
                                dna_compatible = False
                                break
                # An axis the formatter restricts and nothing has decided gets pinned to
                # one of the caps' values further down -- but only to a value the
                # curriculum has reached here. When it has reached none, the formatter
                # cannot serve this DNA at this node: time_reading's timetable_read, cloze
                # and mcq draw only task_type='elapsed_time' (G2 Q4), and at
                # mat_g1_mg_q4_4 they served G2 elapsed-time items or raised.
                if dna_compatible:
                    for _cn, _cv in (FORMATTER_VARIANT_SUPPORT.get(d, {}).get(formatter) or {}).items():
                        if (isinstance(_cv, list) and _cv and d_profile.get(_cn) is None
                                and not any(is_variant_available_at(d, _cn, str(v), _node_grade, _node_quarter)
                                            for v in _cv)):
                            dna_compatible = False
                            break
            if not dna_compatible:
                continue

            valid_dnas.append(d)
            
        if forced_dna:
            if forced_dna not in valid_dnas:
                raise ValueError(f"Forced DNA '{forced_dna}' not compatible or supported for node '{node_id}'")
            valid_dnas = [forced_dna]
        if not valid_dnas:
            raise FormatterNotEligible(f"Formatter '{formatter}' is not supported by any DNA for node '{node_id}'")

        dna_name = rng.choice(valid_dnas)
        dna = _get_dna_instance(dna_name)
        if formatter and dna_name != primary_concept:
            # Generate from the profile this DNA was admitted on (see _own_profile).
            local_difficulty_profile = dict(_own_profile(dna_name)[0])

        if not formatter and allowed_formatters and len(allowed_formatters) == 1:
            formatter = allowed_formatters[0]

        # Narrow a competency's LIST-valued variant bound to what the chosen
        # formatter can actually render, before the DNA resolves it. The
        # compatibility loop above admits a DNA when the formatter can draw at
        # least one named value; without this, the DNA's own rng could then pick
        # one of the others -- emoji_pictorial (FORMATTER_VARIANT_SUPPORT pins it
        # to direction='forward') would eventually be handed 'backward' and draw
        # a countdown it has no way to represent.
        #
        # Narrowing rather than clearing is deliberate: the competency still
        # names every value, so the ones this formatter cannot draw stay
        # reachable through the formatters that can, which is what keeps §6C
        # provision honest instead of quietly dropping half an LC.
        if formatter:
            for _var_name, _var_val in list(local_difficulty_profile.items()):
                # A composite sentinel narrows exactly like a list of its members
                # (owner ruling 67); left whole when the formatter shows them all.
                _members = dna.expand_scope(_var_name, _var_val, _node_grade)
                if _members is not None:
                    _var_val = _members
                if not isinstance(_var_val, (list, tuple)):
                    continue
                # An undeclared axis the formatter restricts narrows too (see the
                # candidate filter above); any other undeclared axis is left alone.
                if (VARIANTS_BY_DNA.get(dna_name, {}).get(_var_name) is None
                        and not (FORMATTER_VARIANT_SUPPORT.get(dna_name, {}).get(formatter) or {}).get(_var_name)):
                    continue          # not a declared variant axis; e.g. skip_pool
                _supported = [
                    v for v in _var_val
                    if is_variant_supported(dna_name, formatter, _var_name, v)
                    and is_variant_available_at(
                        dna_name, _var_name, str(v), _node_grade, _node_quarter)
                ]
                if _supported and len(_supported) < len(_var_val):
                    local_difficulty_profile[_var_name] = _supported

        if formatter:
            from backend.app.practice_gen.compatibility import FORMATTER_VARIANT_SUPPORT
            if dna_name in FORMATTER_VARIANT_SUPPORT and formatter in FORMATTER_VARIANT_SUPPORT[dna_name]:
                caps = FORMATTER_VARIANT_SUPPORT[dna_name][formatter]
                for variant_name, allowed_vals in caps.items():
                    # `.get(...) is None`, NOT `not in`. The profile carries declared
                    # variant axes as explicit `None` when the competency binds no value,
                    # so a key-presence test read "already decided" for an axis that was
                    # in fact undecided, and the formatter's restriction was skipped.
                    # Measured 2026-09-21 on mat_g3_mg_q1_4: `task_type` sat at None,
                    # `geometry_figure` declared `task_type: ["recognize_model"]`, the pin
                    # never happened, and the DNA then handed the formatter a
                    # `draw_construct` pool item with no figure to draw -- 10 of 30 seeds
                    # raising. This is trap 1 exactly: the restriction was correct and was
                    # defeated one stack frame later.
                    #
                    # Pinning an UNDECIDED axis is not the silent substitution §1C-reverse
                    # forbids: a value the competency actually names stays in the profile
                    # and is narrowed, not replaced, by the list-valued block above.
                    #
                    # Only values the curriculum has reached at this node are pinned. The
                    # caps list what the formatter can draw, not what the grade has been
                    # taught: on mat_g2_mg_q4_3 mcq pinned geometric_lines'
                    # task_type='draw_construct' (gated to G3 Q1) and the render raised
                    # (§14 slot_path_refused_14, seeds 17 and 29); on mat_g1_mg_q4_4
                    # cloze/mcq pinned time_reading's 'elapsed_time' and served G2
                    # elapsed-time items to G1. No reachable value leaves the axis undecided,
                    # for the DNA to resolve, exactly as when the formatter has no caps.
                    if allowed_vals and local_difficulty_profile.get(variant_name) is None:
                        _reached = [v for v in allowed_vals
                                    if is_variant_available_at(dna_name, variant_name, str(v),
                                                               _node_grade, _node_quarter)]
                        if _reached:
                            local_difficulty_profile[variant_name] = rng.choice(_reached)

            # Feed the formatter's display ceiling to the DNA so it clamps its
            # generated magnitudes to what the formatter can actually render.
            # e.g. emoji_pictorial (max_val=100) cannot show a group of 744 —
            # the addition/subtraction DNAs already honor `formatter_max_val`
            # (they clamp max_result/max_minuend), but nothing was setting it,
            # so an emoji-served subtraction generated 3-digit minuends and the
            # formatter raised. Inject it from FORMATTER_NUMERIC_LIMITS.
            from backend.app.practice_gen.compatibility import FORMATTER_NUMERIC_LIMITS
            fmt_limit = FORMATTER_NUMERIC_LIMITS.get(formatter, {}).get("max_val")
            if fmt_limit is not None:
                local_difficulty_profile["formatter_max_val"] = fmt_limit

        # Grade level from the node id, via the one parser generate_context's
        # curriculum gate also uses -- two copies of this could disagree about which
        # grade a node is, and the gate would then refuse or admit the wrong variants.
        from backend.app.practice_gen.compatibility import node_grade_quarter
        effective_grade, _ = node_grade_quarter(node_id)

        ctx = generate_context(dna, node_id, effective_grade, seed, local_difficulty_profile, interest_theme, is_lab=is_lab, is_student_path=is_student_path)

        if formatter is None:
            available = get_formatters_for_dna(dna_name)
            # Same node_max_value=0 fallback as the candidate-DNA filter above:
            # an empty competency_bounds must not silently disable the numeric
            # filter and let e.g. emoji_pictorial through for a >100 value.
            picked_max_value = node_max_value
            if picked_max_value <= 0:
                picked_bounds = dna.param_bounds.get(f"g{effective_grade}", {})
                picked_max_value = max(
                    (b[1] for b in picked_bounds.values() if isinstance(b, tuple) and len(b) == 2),
                    default=0,
                )
            # Filter by numeric limit
            available = [
                fmt for fmt in available
                if FORMATTER_NUMERIC_LIMITS.get(fmt, {}).get("max_val", float("inf")) >= picked_max_value
            ]
            # `picked_max_value` is what the DNA was *allowed* to produce; the
            # formatter has to render what it actually *did* produce, and those
            # differ whenever a node's DNAs disagree. node_max_value is derived
            # from `primary_concept`'s bounds only, so on mat_g2_na_q3_0
            # (['multiplication', 'counting']) it was multiplication's
            # max_product=100 — which admits emoji_pictorial (max_val 100) even
            # though the co-mapped `counting` DNA had already generated a
            # sequence ending at 578. `formatter_max_val`, the hook that lets a
            # DNA clamp itself to the formatter, is only injected when the
            # caller *names* a formatter (see above), and on this path the
            # formatter is not chosen until after generate_context — so nothing
            # clamped anything and emoji_pictorial raised at render time for
            # ~3% of seeds on that node. Filter on the generated magnitude.
            def _magnitudes(val):
                if isinstance(val, bool):
                    return
                if isinstance(val, (int, float)):
                    yield abs(val)
                elif isinstance(val, (list, tuple)):
                    for item in val:
                        yield from _magnitudes(item)

            generated_peak = max(
                (m for v in (ctx.values or {}).values() for m in _magnitudes(v)),
                default=0,
            )
            available = [
                fmt for fmt in available
                if FORMATTER_NUMERIC_LIMITS.get(fmt, {}).get("max_val", float("inf")) >= generated_peak
            ]
            from backend.app.practice_gen.compatibility import FORMATTER_VARIANT_SUPPORT
            caps = FORMATTER_VARIANT_SUPPORT.get(dna_name, {})
            filtered_available = []
            for fmt in available:
                fmt_caps = caps.get(fmt, {})
                compatible = True
                for variant_name, allowed_vals in fmt_caps.items():
                    ctx_val = ctx.values.get(variant_name)
                    if ctx_val is None and ctx.difficulty_profile:
                        ctx_val = ctx.difficulty_profile.get(variant_name)
                    if ctx_val and allowed_vals and ctx_val not in allowed_vals:
                        compatible = False
                        break
                if compatible:
                    filtered_available.append(fmt)
            available = filtered_available
            # Ruling 15: drop the text formatters composed away for a medium node.
            available = compose_for_node(node_id, available)

            if allowed_formatters:
                available = [fmt for fmt in available if fmt in allowed_formatters]
            if not available:
                raise ValueError(f"No compatible formatters available for DNA '{dna_name}' on node '{node_id}' (seed {seed})")
            formatter = _uniform_choice(rng, available)

        # The filter above runs ONLY when the formatter was not pinned, so a caller
        # naming a formatter reached `apply_formatter` with no caps check at all -- which
        # is how the Lab kept serving "Look at the fraction models" with nothing drawn
        # after the student path had been fixed. Same rule, same function, both paths.
        from backend.app.practice_gen.compatibility import assert_formatter_supports
        # `ctx.difficulty_profile`, NOT `local_difficulty_profile`: the filter above reads
        # the profile the CONTEXT ended up with, and the two differ -- `division` records
        # remainder='0' in the requested profile while the formatter cap is written
        # 'none', so reading the requested profile refused 10 of 40 seeds on
        # mat_g2_na_q3_4 that the filter had already accepted. (That two-vocabulary
        # mismatch between a DNA's axis values and a cap's allowed values is real and is
        # NOT fixed here; it is only no longer read from the side that sees it.)
        assert_formatter_supports(dna_name, formatter, ctx.values or {},
                                  ctx.difficulty_profile or local_difficulty_profile,
                                  node_id, seed)

        problem = apply_formatter(ctx, formatter, rng)
        if interest_theme is not None:
            rendered = problem.question_text.lower()
            if not any(term.lower() in rendered for term in ctx.interest_visible_terms):
                if not ctx.interest_cue:
                    raise AssertionError(
                        f"interest cue missing for requested theme={interest_theme!r} "
                        f"(node={node_id}, DNA={dna_name}, seed={seed})"
                    )
                problem.question_text = f"{ctx.interest_cue} {problem.question_text}"
        # Annotate the problem with the DNA concept that was actually chosen.
        # Without this, the auditor cannot do per-DNA content checks (it would
        # fall back to the first DNA in the node's list, which is not
        # necessarily the one the orchestrator picked). This was the root
        # cause of the v-final "Fractions DNA concept overridden" violations:
        # the audit thought 'fractions' was picked, but the orchestrator
        # actually picked 'comparing_ordering' (because 'fractions' doesn't
        # support the 'ordering' formatter). See docs/testing_pipeline.md.
        try:
            problem.formatter_name = formatter
        except Exception:
            pass
        try:
            problem.dna_name = dna_name
        except Exception:
            # Some FormattedProblem subclasses may not allow attribute
            # assignment; fall back silently. The audit's check still works
            # via the orchestrator's run-time filter, just less precisely.
            pass
        return apply_experience(problem, experience, experience_config)

    @staticmethod
    def generate_batch(
        node_id: str,
        count: int = 5,
        difficulty_profile: Optional[Dict[str, Any]] = None,
        interest_theme: Optional[str] = None,
        experience: str = "standard",
        allowed_formatters: Optional[List[str]] = None,
        allowed_difficulties: Optional[Dict[str, List[Any]]] = None,
        allowed_contexts: Optional[Dict[str, List[str]]] = None,
    ) -> List[FormattedProblem]:
        """
        A batch is `count` independent student-path items, each selected exactly as the
        single-item path selects it.

        This used to PRE-PICK a formatter per item from the DNA-level list, before the
        item's context existed, and pin it -- skipping a repeat of the previous pick. The
        pin was chosen blind to the variant the item would then generate, so it was often
        one that could not serve it. Measured 2026-10-02 through `pipeline.run_batch` with
        the route's own all-enabled config: 439 of 755 batches raised (403
        FormatterNotEligible, plus hint and runtime errors that only pinned combinations
        reach) on 123 of 151 nodes -- an HTTP 500 on /practice/{id}/batch, the portal's
        practice feed. Every harness check sampled the single path, so none saw it. It also
        omitted `is_student_path=True` although only the student portal calls it, and the
        skip-the-last-formatter rule was a routing bias R-4 forbids.
        """
        if not get_node_dnas(node_id):
            raise ValueError(f"No DNA mappings found for node_id '{node_id}'")
        base_seed = random.randint(10000, 99999)
        return [
            PracticeOrchestrator.generate_problem(
                node_id=node_id,
                seed=base_seed + i,
                difficulty_profile=difficulty_profile,
                interest_theme=interest_theme,
                experience=experience,
                allowed_formatters=allowed_formatters,
                allowed_difficulties=allowed_difficulties,
                allowed_contexts=allowed_contexts,
                is_student_path=True,
            )
            for i in range(count)
        ]
