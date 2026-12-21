# US Math Knowledge Graph Contract

**Doc species:** Contract (binding invariants paired 1-to-1 with enforcing checks in [`backend/app/us_graph/validate_us_kg.py`](../backend/app/us_graph/validate_us_kg.py); see [`docs/DOC_RULES.md`](DOC_RULES.md)).

Source of truth: [`data/us/us_math_kg_v1.json`](../data/us/us_math_kg_v1.json), deterministically built from [`data/us/us_math_kg_raw_v1.json`](../data/us/us_math_kg_raw_v1.json) by [`scripts/rebuild_us_math_kg.py`](../scripts/rebuild_us_math_kg.py).

## Binding Gates (12/12 Enforced & Mutation-Proven)

| Gate ID | Binding Rule | Enforcer |
| :--- | :--- | :--- |
| `us_kg_inventory` | Exactly `509` canonical CCSSM nodes (`385` Standards, `124` Sub-standards), `0` domain sequential numbering gaps, and `0` corrupted `U+FFFD` glyphs in descriptions or LCs. | `validate_us_kg.py` |
| `us_kg_dag_connected` | `0` dangling endpoints, `0` self-loops, `0` duplicate edges, `0` cycles in `builds_towards` and `builds_towards ∪ part_of` (either orientation), and `1` single weakly connected component across all `509` nodes (`0` orphans). | `validate_us_kg.py` |
| `us_kg_k_grounded` | Every non-Kindergarten Standard and Sub-standard has $\ge 1$ effective `stage == "entry"` prerequisite, and all `509` nodes are reachable from Kindergarten via `entry` `builds_towards` + `part_of`. | `validate_us_kg.py` |
| `us_kg_no_k7_sinks` | Every `K–7` Standard family and Sub-standard has $\ge 1$ effective outgoing `builds_towards` edge. | `validate_us_kg.py` |
| `us_kg_monotonicity` | `grade(source) <= grade(target)` on all `builds_towards` edges; `min_course(source) <= min_course(target)` on all HS `stage == "entry"` edges in both Traditional and Integrated pathways. | `validate_us_kg.py` |
| `us_kg_part_of_sound` | Sub-standards inherit ONLY direct prerequisites attached to their parent (never siblings' prerequisites) and inherit their parent's outgoing targets (`0` sibling leaks, `0` blind-downstream sub-standards). | `validate_us_kg.py` + `parent.py` |
| `us_kg_transitive_exact` | Every `builds_towards` edge carries `is_transitive` equal to exact $\ge 2$-hop reachability in `builds_towards`, defining the exact Hasse cover (`is_transitive == false`). | `validate_us_kg.py` |
| `us_kg_plus_wap_clean` | `is_plus` is `true` on the exact `55` CCSSM `(+)` nodes (and `false` elsewhere), `0` `is_plus` nodes carry `"widely applicable prerequisite"`, `0` descriptions retain inline `"(+)"` prefixes, and core non-`(+)` HS nodes all carry IM courses. | `validate_us_kg.py` |
| `us_kg_k8_course_clean` | `hs_courses_traditional == []` and `hs_courses_integrated == []` for every node with `grade != "HS"`. | `validate_us_kg.py` |
| `us_kg_rigor_modeling` | `aspects` uses canonical Title Case (`"Conceptual Understanding"`, `"Procedural Skill and Fluency"`, `"Application"`); `100%` of CCSSM Modeling domains (`N-Q`, `A-CED`, `F-LE`, `G-MG`, `S-ID`, `S-IC`, `S-MD`) have `modeling == true`; all fluency and word-problem/real-world standards carry their matching aspect. | `validate_us_kg.py` |
| `us_kg_lc_structured` | Every node's `learning_components` carries contiguous `order_index == [0..k-1]`, valid `assessable_mode` (`"digital"` \| `"classroom_observational"`), valid HS `course_stage`, and `G-SRT.C.8` prerequisite on trig LCs inside `A-CED.A.1`. | `validate_us_kg.py` |
| `us_kg_rebuild_idempotent` | `build_us_math_kg()` over `data/us/us_math_kg_raw_v1.json` reproduces `data/us/us_math_kg_v1.json` identically. | `validate_us_kg.py` |

## Verification & Mutation Proof
- Validator CLI: `.venv/bin/python -m backend.app.us_graph.validate_us_kg` (exit `0` = all 12 gates clean; exit `1` = named violations).
- Planted-mutation suite: `.venv/bin/pytest tests/unit/test_us_math_kg.py -v` proves each of the 12 gates catches its own planted violation by exact gate ID.
- Named limits: Crosswalk alignment (`data/us/matatag_to_us_math_crosswalk_v1.json`) and US-native `practice_gen` vocabulary gating (`student_vocab`, `NOT_YET_KNOWN`, `sentence_max_words`) are outside this contract and deferred to a separate contract when US-native problem generation begins.
