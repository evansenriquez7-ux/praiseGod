# US Math Review & PG Pipeline Architecture Plan (`MathKernels` + `CVCombinators` + `Formatters/Engines`)

> **Doc Species:** Explainer & Phase 1 Migration Blueprint (per `source/legacy_pipeline_reference/DOC_RULES.md` R3 — design rationale and tracked migration plan; binding rules and invariants live in `review/AGENTS.md` and `review/verify_plan.py`).

## 1. Executive Summary (For a Fresh Agent)

The US CCSSM fork (`509` standards, `1,888` active digital LCs + `11` observational + `1` retired in `source/knowledge_graph/us_math_kg_v1.json`) originally inherited the MATATAG root project's **58-DNA** grouping (`roots[]` in `review/us_specs_plan.json`), where each DNA owned siloed `symbolic_forms[]` (`90` total) and regex-matched free-text CV rows (`281` total).

That 58-DNA grouping created two structural problems:
1. **Cross-DNA mathematical duplication:** Identical mathematical states (such as `y = m·x + b`) were re-specified across 6+ separate DNAs (`ratio_proportion`, `linear_functions`, `relations_functions`, `expressions`, `linear_equations`, `inequalities_2var`, `bivariate_regression`), and several DNAs split a single math state into multiple `symbolic_forms` purely because question-asking projections (like `< / = / >` comparison or equation rearrangements) were not factored out.
2. **Phase 2 & Phase 3 combinatorial bloat:** Treating DNAs as generator classes with per-variant methods leads to 58 sprawling Python modules (~281 bespoke variant branches × 57 formatters), inviting shared-dict key collisions (`M12`) and silent fallbacks (`M2`).

**The New Architecture:** We retire the 58-DNA middleman and align **Phase 1 review**, **Phase 2 code**, and **Phase 3 testing** 1-to-1 around **three orthogonal, composable layers**:
1. **Layer A — `math_kernels` (~35–40 top-level mathematical state & constraint-solver specs):** Replaces the 58 DNAs as the top-level partition of all `1,888` active digital LCs and the top coverage bar on the visualizer, with **Kernel Modes / Views** (`.forms` / pinned presets) replacing `symbolic_forms`.
2. **Layer B1 — `cv_combinators` (9 shared, branch-free task-projection schemas + 1 construction adapter):** Replaces the 281 free-text CV regex rows with explicit, deterministic **per-LC bindings** producing a format-agnostic **`TaskProjection`**.
3. **Layer B2 — `formatters` (57) & shared `engines` (16):** Pure presentation, story-context, and interactive `onAnswer` UI delivery consuming `TaskProjection` without computing math or mutating answers.

Human review in Phase 1 remains split into **two independently locked stages** (`review_ledger.json` via `spec_locks.py`), **reviewed by LC** on the live visualizer (`https://poppy-quartz-m5dr.here.now/`):
- **Stage A (Complete Headless Math & Task Core):** Locks Layer A (`math_kernels`, modes, DD bounds & `domain_constraints`) + Layer B1 (`cv_combinators`, per-LC bindings, `answer_contracts`, stage/target-guarded `error_patterns`, and vocab/language gates).
- **Stage B (Presentation, Context & Interactive UI Delivery):** Locks Layer B2 (`formatters`, `engines`, per-LC/slice textual & visual `slice_routes`, word-problem `eligible_spines`, formatter-level `required_answer_form`, and interactive `onAnswer` UI contracts).

---

## 2. End-to-End Dataflow Across Phases 1, 2, and 3

```mermaid
flowchart LR
    LC["Per-LC Declarative Spec<br/>(us_specs_plan.json)<br/>standard :: lc_uuid"]
    K["Layer A: MathKernel<br/>(~35-40 classes)<br/>mode + DD bounds + seed"]
    MS["MathState<br/>.symbols (exact Rational/SymPy)<br/>.forms · .properties · .step_trace"]
    C["Layer B1: CVCombinator<br/>(9 branch-free classes)<br/>+ stage-guarded error_patterns<br/>+ global vocab gates"]
    TP["TaskProjection (Headless)<br/>givens · target · answer_contract<br/>distractors · stem_slots · hints"]
    F["Layer B2: Formatter / Engine<br/>(57 formatters / 16 engines)<br/>+ eligible_spines (word problems)"]
    FP["FormattedProblem<br/>Student UI + Typed Grader"]

    LC --> K --> MS --> C --> TP --> F --> FP
```

### Why Retiring the 58-DNA Layer Loses Zero Pedagogical Control
Earlier drafts kept the 58 DNAs around to hold vocabulary gates, distractors, and allowed formatters. Auditing `us_specs_plan.json` showed none of those depend on a 58-DNA wrapper:
- **Vocabulary & readability gates are already global by grade/standard:** `us_math_vocab_registry` (`290` terms with `intro_stage` and `intro_node_id`), `english_language_gates` (5 readability bands), `non_ccssm_banned_math_terms`, and `vocab_homonym_guards` (`29` guards) gate every LC by its own CCSSM stage automatically. Inside a single `linear_2var` kernel, Grade 7 `7.RP.A.2b` renders `"constant of proportionality"` while Grade 8 `8.EE.B.6` unlocks `"slope"`.
- **Formatters already route per slice / per LC (`slice_routes`):** Grade 6 proportional slices route to `double_number_line` and `tape_diagram`, while Grade 8 linear slices route to `coordinate_plane` — even within the same `linear_2var` kernel.
- **Distractors (`error_patterns`) and story spines (`eligible_spines`) scope cleanly via `applies_when`:** Tagging each distractor/spine on a kernel with `for_target` + stage/mode predicates (e.g., `for_target: "m", applies_when: "b == 0 and stage <= g7"`) prevents higher-grade traps or contexts from leaking into earlier grades while deduplicating identical misconception math (such as `(x₂ − x₁)/(y₂ − y₁)` across unit-rate inversion and slope run-over-rise).
- **Eliminates micro-DNA fragmentation:** Tiny roots (`money_usd` 3 LCs, `conic_sections` 5 LCs, `inequalities_2var` 6 LCs, `rounding` 6 LCs, `factors_multiples` 7 LCs, `sequences_series` 9 LCs, `percentages` 11 LCs) fold naturally into their true mathematical kernels, shrinking top-level review tabs from **58 overlapping DNAs to ~35–40 non-overlapping `math_kernels`**.

---

## 3. Visualizer & Schema Replacement Map

The live visualizer keeps the exact review ergonomics the owner already uses, with a cleaner 1-to-1 structural meaning:

| Legacy `us_specs_plan.json` / Visualizer Element | New `us_specs_plan.json` / Visualizer Element | Architectural Guardrail |
|---|---|---|
| **Top Proportional Bar:** `58 DNAs` (`roots[]`) | **`~35–40 MathKernels`** (`math_kernels[]`), strictly partitioning all `1,888` active digital LCs (`0` duplicates, `0` orphans) | ~30–35 **atomic base kernels** + ~4–5 **composite/higher-order kernels** (`function_relations_meta`, `function_transform_compose`, `bivariate_fit_residual`, `linear_system_2var`) that take an `inner_kernel_id` parameter so polymorphic LCs have one home tab without duplicating algebra. Keep number-domain solvers distinct where constraint semantics differ (e.g., whole-number vs fraction vs decimal vs signed rational arithmetic) so tabs stay ~15–110 LCs. |
| **Table 1 Left Header:** `symbolic_forms[].form` (`90` siloed strings) | **Kernel Modes / Algebraic Views** (`.forms` & parameter presets of that single kernel, e.g. `proportional [b=0]`, `slope_intercept [y=mx+b]`, `standard_and_vertical [Ax+By=C]`) | Modes are strictly views or parameter specializations of **one cohesive mathematical state/solver** — never combine unrelated solvers (e.g., Normal distribution vs median/IQR) as modes of a single grab-bag kernel. |
| **Table 1 Left Rows:** `symbolic_forms[].variants[]` (`281` free-text regex CV rows) | **Per-LC `cv_combinator` Bindings** (`combinator_id`, `givens → target`, `answer_contract`, targeted `error_patterns`, grounded `TaskProjection` example) | Reviewed **directly by Standard & LC** (`lc_uuid` + verbatim CCSSM/KG LC text with `EXPLICIT` / `INFERRED` badges). Zero regex-fallback matching. |
| **Table 1 Right Column:** `symbolic_forms[].bounds[]` & `slices` | **Per-Standard / Per-LC DD Bounds & `domain_constraints`** in kernel symbols | Every bounded parameter and guard symbol maps to a declared symbol on `math_kernel.symbols`. |
| **Tables 2 & 3:** Additional DD Axes & Language/Vocab Gates | **Kept in Stage A** (scoped to the kernel's standards/stages) | Stage B formatter/route fields stay out of Stage A hashes and off the Stage A approval checklist. |

---

## 4. Handling Operators, Inequalities, Multi-Step, and the 9 `CVCombinators`

### 4.1 Where Operators & Multi-Step Live (The State-Feasibility Rule)
Whether a variation belongs in **Layer A (`MathKernel`)** or **Layer B1 (`CVCombinator`)** depends on one question: *does it change intermediate mathematical constraint solving?*

1. **Inverse operators (`+` vs `−`, `×` vs `÷` over unsigned K–G6 triples) → Same Kernel + Combinator/View Projection:**
   - Sampling `part_1, part_2 ≥ 0` with `whole = part_1 + part_2 ≤ ceiling` serves *both* addition (`part_1 + part_2 = whole`) and subtraction (`whole − part_1 = part_2`), guaranteeing K–G6 subtraction never goes negative without rejection loops. In G7+ signed algebra, `3x − 4` is simply `b = -4` formatted canonically.
2. **Inequalities (`<, ≤, >, ≥`) vs Equations (`=`) → Same Boundary Kernel + `relational_inequality` Combinator:**
   - `ax + b > c`, `|ax + b| < c`, `ax² + bx + c ≥ 0`, and `Ax + By ≤ C` reuse the exact boundary roots/lines of `linear_2var`, `abs_value`, and `quadratic`. One `relational_inequality` combinator handles `a < 0` sign flips, `interval_1d` open/closed endpoints, sign-flip distractors, and 2D dashed/solid half-planes across all grades.
3. **Multiple terms & multi-step problems (`m` terms, `k` steps, `depth` grouping) → Parameterized Inside the `MathKernel`:**
   - Intermediate steps carry Stage A `domain_constraints`: e.g., Grade 2 `4 − 7 + 5 = 2` has a positive final answer `2` but an illegal negative intermediate `-3`; Grade 3 `3.OA.D.8` chains Step 1 `mul/div ≤ 100` (`v₁ = 6 × 8 = 48`) into Step 2 `add/sub ≤ 1,000` (`v₂ = 125 − 48 = 77`).
   - Therefore, variable-arity/chained kernels accept `m` / `k` / `depth` from the LC's DD bounds, enforce constraints at every internal step, and expose `.step_trace` (`[v₁, v₂, ...]`) so combinators get "stopped after Step 1" distractors (`48`), worked hints, and `A-REI.A.1` step-justification rows automatically.

### 4.2 The 9 Core Branch-Free `CVCombinators` (+ 1 Construction Adapter)
Classifying all `281` legacy CV rows across `us_specs_plan.json` shows that **9 small (~80–150 line) domain-blind combinator classes** (plus 1 compass-and-straightedge widget adapter for `tech_assisted_lc_widgets`) cover **100% of the `1,888` active digital LCs**:

| # | `combinator_id` | Legacy CV Share | Generic `project(math_states, lc_binding)` Contract (Zero Kernel/LC `if` Branches) |
|---|---|---|---|
| 1 | **`slot_solve`** | ~56% (158/281) | Projects `givens` from `state.symbols`, sets `target` symbol as answer under `answer_contract`, evaluates `for_target` distractors. |
| 2 | **`model_and_graph_synthesis`** | ~11% (31/281) | Given points/features/context, targets a full `equation`, `symbolic_expr`, or interactive graph/plot construction. |
| 3 | **`canonical_form_transform`** | ~7% (19/281) | Projects `given = state.forms[from_form]` and `target = state.forms[to_form]` (`factored`, `expanded_polynomial`, `vertex`, `scientific_notation`, base-10 decomposition). |
| 4 | **`predicate_classification`** | ~7% (19/281) | Reads `state.properties[property_key]` (e.g. `solution_count`, `primality`, `congruence_criterion`) or contrasts `positive_kernel` vs `foil_kernel` (`linear` vs `quadratic`). |
| 5 | **`two_instance_comparison`** | ~6% (16/281) | Compares a target symbol/property across 2 kernel instances (`<, =, >` or cross-representation comparison like `table` vs `equation`, or fraction scaling `(a/b)×(c/d) ⋚ a/b`). |
| 6 | **`relational_inequality`** | ~4% (11/281) | Applies `rel ∈ {<, ≤, >, ≥}` to boundary kernel(s) → `interval_1d` (with leading-sign flip) or 2D half-plane spec. |
| 7 | **`step_justification_proof`** | ~4% (11/281) | Projects `state.step_trace` (`step_0 → ... → step_k`) for algebraic step justification (`A-REI.A.1`), `error_detect`, or component geometric proofs. |
| 8 | **`equivalence_and_truth_test`** | ~4% (10/281) | Uses `target_value` inverse sampling or candidate substitution across 2 instances for `boolean` truth-tests (`1.OA.D.7`, `6.EE.B.5`) or missing-slot equivalence (`8 + 4 = 10 + ?`). |
| 9 | **`multi_instance_ordering`** | ~2% (5/281) | Samples `k ∈ [3, 5]` distinct kernel instances and emits sorted `ordered_sequence`. |
| *(+1)* | *`compass_construction`* | *0.4% (1/281)* | *Interactive compass-and-straightedge construction adapter (`geometric_lines_and_constructions`).* |

**Anti-Monolith Rule:** Kernels compute all mathematical forms (`.forms`) and predicates (`.properties`); combinators **never** contain `if kernel_id == ...` or `if lc_uuid == ...` branches.

### 4.3 Concrete Cross-Curriculum Trace (`linear_2var` + `slot_solve` + Shared Engines)
- **Kernel (`linear_2var`):** Exposes exact rationals `m, b`, standard integers `A, B, C` (`Ax + By = C`, supporting `B = 0` vertical lines `x = C/A` required by `F-LE.A.2 [b175a42f]`), distinct points `(x₁, y₁), (x₂, y₂)` (`x₁ ≠ x₂`), intercepts `x_int, y_int`, and `.table_rows`.
- **Same Combinator (`slot_solve`) across 3 different LCs:**
  - `7.RP.A.2b :: a205a83d` (G7): `mode=proportional (b=0, alias m→k)`, `givens=[x1,y1,x2,y2] → target=k` → prints G7 `"constant of proportionality"`, ratio distractors (`1/k`, `y₁`, `y₁−x₁`).
  - `8.F.B.4 :: e1ce9802` (G8): `mode=slope_intercept`, `givens=[x1,y1,x2,y2] → target=m` → prints G8 `"rate of change"`, slope distractors (`Δx/Δy`, `-m`, `b`).
  - `8.F.B.4 :: 5f3a9252` (G8): **1-character binding change** `target=b` → asks for `"initial value"`, `b`-targeted distractors (`m`, `y₁`, `-b`).
  - Swap `linear_2var` for `prism_volume` on `5.MD.C.5b :: a3ef0b2d` (`givens=[l,w,h] → target=V`): the **exact same `slot_solve` combinator** emits volume `60` and prism distractors (`l+w+h`, `l·w`, surface area) with **0 lines of code changed**.
- **Stage B Shared Engines (`table`, `geometry`, `textual`):** Render `TaskProjection` identically across `linear_2var`, `quadratic`, `transformations`, `patterns`, and `prism_volume` without knowing which kernel produced the projection.

---

## 5. Why This Pipeline Excels in Phase 2 and Phase 3

### Phase 2 (Codebase Building & Maintainability)
1. **Additive (~75 modules) instead of multiplicative ($58 \times 281 \times 57$) complexity:** Engineers build `~35–40` focused `MathKernel` solvers + `9` ~100-line `CVCombinators` + `12` `AnswerContract` graders + `16` UI `Engines` (`57` thin formatter routes), driven entirely by declarative JSON in `us_specs_plan.json`.
2. **1-to-1 spec-to-code mapping with zero DNA middleman:** Every top-level `math_kernel` in `us_specs_plan.json` maps directly to one `kernels/<kernel_id>.py` module.
3. **Clean Backend / Frontend seam:** Stage A completely specifies the headless Python math & grading engine (`TaskProjection` + Grader); Stage B completely specifies the rendering & interactive widget layer (`FormattedProblem` / React UI). Phase 2 backend construction can begin the moment Stage A is locked.

### Phase 3 (Programmatic & UI Certification)
1. **Pass A — Fast Headless Python/SymPy Proof (Stage A Contract):** Sweeps every `(lc_uuid × kernel_id[mode] × combinator_id × dd min/max/interior)` in pure Python to prove `domain_constraints`, multi-step intermediate non-negativity/divisibility, `§1A` ceiling reachability, `§1B` monotonic DD windows, `§1D` 3-layer vocab/readability gating, `§10` exact rational/symbolic grading (`M12`), and distinct stage-valid distractors.
2. **Pass B — Digest-Bound Visual & Interactive UI Proof (Stage B Contract):** Sweeps `(TaskProjection × allowed Formatters/Engines)` on the exact student-portal payload path (`M1`) to prove `§11` route reachability, `§12` browserless React static render digests, `§13` interactive `onAnswer` round-trips, and `§1C-reverse` named refusals.
3. **Surgical Fault & Mutation Isolation (`M6`):** Because the 9 combinators and 16 engines are shared and branch-free, ~30–40 planted mutations prove 100% of combinator logic curriculum-wide, and any test failure immediately localizes to `Kernel`, `Combinator`, `Grader`, or `Engine`.

---

## 6. Tracked Phase 1 Migration Sequence (For the Implementing Agent)

When executing the migration from the 58-DNA `roots[]` schema to the `math_kernels` + `cv_combinators` schema, execute these steps atomically so `us_specs_plan.json` never holds two competing representations (`M1`) and no validator invariant is dropped (`M13`):

1. **Sync Live Approvals First (`review/AGENTS.md` §6.5):** Run `PYTHONPATH=. .venv/bin/python review/build_visualizer.py --sync-approvals`. Never self-approve (`M4`); transitioning `review_ledger.json` from 58 DNA keys to ~35–40 `kernel_id` keys requires explicit owner review and confirmation.
2. **Migrate `us_specs_plan.json`:** Replace `roots[]` (`58` DNAs) and `symbolic_forms[].variants[]` with top-level `math_kernels` (~35–40 schemas), top-level `cv_combinators` (9 core schemas + `compass_construction`), and deterministic per-LC bindings covering all `1,888` active digital LCs (preserving Stage B per-slice formatter routes and `eligible_spines` with `applies_when` guards).
3. **Migrate `review/spec_locks.py`:** Key `stage_a` and `stage_b` locks by `kernel_id` — locking the complete headless math & task core (kernel schema/modes, DDs, per-LC combinator bindings, `answer_contracts`, `error_patterns`, vocab gates) in `stage_a`, and locking formatters, engines, `slice_routes`, `eligible_spines`, and `required_answer_form` in `stage_b` with zero cross-stage lock leaks.
4. **Migrate `review/verify_plan.py` + `--self-test` (`M6`, `M7`):** Adapt all 51 existing checks (specifically checks 27, 29–32, and 41–51) to the `math_kernels` + `cv_combinators` + per-LC binding schema, add symbol-completeness, stage-guarded distractor, and Kernel-Split-Rule checks, and prove every check catches its planted defect via `--self-test`.
5. **Migrate `review/build_visualizer.py` & Publish In-Place (`§6.7`):** Render the ~35–40 `math_kernels` top bar, Kernel Modes + Per-LC `cv_combinator` bindings (left column), Per-Standard/LC DD bounds (right column), LC Inspector Modal with grounded `TaskProjection` previews, and a `CVCombinators` reference modal; publish in-place to `poppy-quartz-m5dr` on `here.now`.
