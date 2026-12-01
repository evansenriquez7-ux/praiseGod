# Deterministic Progression Strategy for Adaptive K–12 Math

**Doc species:** Explainer (design rationale and evidence-backed architecture; contains no binding contract rules — see [`docs/DOC_RULES.md`](DOC_RULES.md)).

---

## 1. Problem Statement & Design Invariants

Even with a curriculum-faithful practice problem generator for every US Common Core standard, sub-standard, and `LearningComponent` (and corresponding MATATAG learning competency), **deciding when a learner is ready to advance, review, or remediate** is an independent engineering and learning-science problem.

A mastery progression policy navigates three competing failure modes:
- **False mastery (premature advancement):** A learner passes via short-term working memory, rapid guessing, worked-example hints, or pattern-matching a single template, then stalls on downstream standards.
- **Over-practice (unnecessary grinding):** A learner who already demonstrates durable competence is trapped repeating redundant low-signal items, eroding motivation and instructional time.
- **Wheel-spinning (unproductive persistence):** A learner repeatedly fails the same skill without converging toward mastery because of an unaddressed prerequisite gap or persistent misconception (Beck & Gong, 2013).

This document specifies a **100% deterministic, auditable, pure-function progression architecture** grounded in peer-reviewed cognitive science and the exact structure of [`data/us/us_math_kg_v1.json`](../data/us/us_math_kg_v1.json), [`data/us/matatag_to_us_math_crosswalk_v1.json`](../data/us/matatag_to_us_math_crosswalk_v1.json), and the `practice_gen` v2 pipeline. Four design invariants govern every rule below:
1. **Pure deterministic replayability:** Given the same append-only attempt log, static curriculum graph, student horizon, and evaluation timestamp, readiness and next-item prescriptions replay bit-for-bit identically — with no stochastic routing rolls and no opaque ML weights.
2. **Curriculum-faithful scope:** Progression bands step inside the competency's full curriculum range rather than silently clamping numeric ceilings below the written standard.
3. **Scaffolding fade to unassisted ceiling:** Worked examples, hints, and concrete/visual manipulatives support learning, but only unassisted ceiling-level performance earns advancement.
4. **Non-blocking retention confirmation:** Same-session accuracy awards provisional readiness so the learner is never frozen waiting for a calendar boundary, while full certified mastery locks in after delayed retrieval.

---

## 2. Peer-Reviewed Research & Curriculum Foundation

Every gate in this architecture maps directly to an established body of evidence:

| Pillar | Primary Source(s) | Core Finding Applied Here |
| :--- | :--- | :--- |
| **Mastery Learning & Decision Rules** | Bloom (1968); Kulik, Kulik, & Bangert-Drowns (1990); Pelánek & Řihák (2017) | Learners advance on demonstrated mastery criteria paired with corrective feedback rather than seat time. Simple streak and sliding-window rules match complex probabilistic tracers when calibrated to balance false mastery against over-practice under slip and guess noise. |
| **Knowledge Space Theory (KST)** | Doignon & Falmagne (1985, 1999); Falmagne & Doignon (2011) | Readiness is defined by the **outer fringe** of a learner's knowledge state on a prerequisite DAG: a target node enters the fringe only when **all** effective prerequisites are satisfied, while diagnostic fringe probing credits ancestors via the surmise relation without redundant grinding. |
| **Spacing & Delayed Retrieval** | Cepeda, Pashler, Vul, Wixted, & Rohrer (2006); Roediger & Karpicke (2006) | Same-session accuracy reflects short-term working memory rather than durable retention. Confirmed mastery requires unassisted retrieval after an overnight/inter-session delay, followed by expanding spaced review. |
| **Interleaved & Varied Practice** | Rohrer & Taylor (2007); Rohrer (2012); Rohrer, Dedrick, & Stershic (2015) | Blocked repetition on one template allows mechanical execution on autopilot. Interleaving problem types and representations forces **strategy discrimination** and produces large gains on delayed math assessments. |
| **Scaffolding Fade, CRA & Fluency** | Fuchs et al. (2021, WWC 2021006); National Mathematics Advisory Panel (2008); Renkl & Atkinson (2003) | Concrete–Representational–Abstract (CRA) instruction and worked-example fading build schema acquisition, but scaffolds fade to unassisted solving before certification. Conceptual understanding and procedural automaticity are distinct goals: speed ceilings apply specifically to fluency targets, not multi-step strategy or reasoning tasks. |
| **Rapid-Guessing Psychometrics** | Wise & Kong (2005); Wise & DeMars (2006) | Separating solution behavior from rapid guessing requires response-time thresholds scaled to reading load and response format; a flat timer either misses rapid guessing on long items or penalizes fluent recall on short constructed items. |
| **Wheel-Spinning Detection** | Beck & Gong (2013) | Learners who fail to master a skill within a bounded practice window rarely benefit from endless repetition on that same skill; deterministic persistence caps trigger prerequisite diagnosis, educator alerts, and lateral rotation. |
| **Standards Coherence & Granular Components** | Achieve the Core — *Coherence Map*; Learning Commons (2025) *Knowledge Graph* v1.17.0 | `learning_components` are horizontal sibling skills supporting a standard. `builds_towards` encodes prerequisite dependency, `part_of` encodes sub-standard composition, `relates_to` marks non-gating lateral links, and `aspects` / `modeling` distinguish *conceptual understanding*, *Procedural Skill and Fluency*, *Application*, and mathematical modeling. |

---

## 3. Gap Analysis Against the Current Codebase

Inspecting the live persistence and routing stack ([`backend/app/models.py`](../backend/app/models.py), [`backend/app/schemas.py`](../backend/app/schemas.py), [`backend/app/routes/practice_router.py`](../backend/app/routes/practice_router.py), [`backend/app/services/curriculum.py`](../backend/app/services/curriculum.py), and [`backend/app/routes/parent.py`](../backend/app/routes/parent.py)) reveals seven concrete limitations in the current baseline:

1. **Single-granularity mastery (`MasteryState`):** Mastery is tracked per `skill_id` and transitions to `status = "mastered"` at `consecutive_correct >= 3` within one session (`practice_router.py`), allowing 3 correct answers on a single easy template to certify a multi-component standard.
2. **Worked-example and assistance credit leak:** When `consecutive_incorrect >= 1`, `get_practice_question` automatically sets `is_worked_example = True` and attaches `worked_example_steps = skeleton.get("hints")`, and learners can open Socratic chat (`SocraticChatRequest` in `schemas.py`) mid-item. Yet neither `AnswerSubmitRequest` nor `Attempt` records assistance, so `submit_practice_answer` credits assisted solves toward the 3-in-a-row mastery streak.
3. **Disjunctive (`ANY`) edge unlock plus bulk grade jump:** On mastery, `submit_practice_answer` unlocks every outgoing `SkillEdge` target as soon as *any single* incoming prerequisite finishes. Immediately after, `check_and_advance_subject_frontier` (`curriculum.py`) unlocks an entire next grade in bulk once active/review rows in the current grade hit zero, bypassing fine-grained cross-grade prerequisite chains.
4. **Stochastic and incomplete spaced repetition:** `submit_practice_answer` hardcodes `interval_days = 4.0` followed by `2x` doubling (never updating `ease_factor` despite the SM-2 comment). Worse, `get_practice_question` surfaces due `SpacedRepetition` cards only behind a non-deterministic `random.random() < 0.20` roll, and the MATATAG path returns early via `get_matatag_skill_for_quarter` before ever consulting `SpacedRepetition`.
5. **Flat 3,000ms telemetry floor (`MIN_THINKING_TIME_MS = 3000`):** A single global threshold penalizes fluent mental math (e.g., `3 + 4 = 7` answered cleanly in 1.4s) while treating 50%-guess `true_false` items, 25%-guess 4-option `mcq` items, and constructed/interactive-set items identically.
6. **Unused misconception telemetry (`Attempt.trap_selected`):** `Attempt` already logs `trap_selected` from `practice_gen` `ErrorPattern` distractors, yet neither progression nor remediation inspects repeated misconception labels.
7. **No structured backward diagnosis or wheel-spinning halt:** Repeated failure sets `status = "review"` after 2 consecutive errors, without walking backward along incoming `builds_towards` edges or halting unproductive persistence.

---

## 4. Empirical Graph & Pipeline Grounding

Any deterministic engine over this repository operates on the exact data shapes verified in disk artifacts rather than idealized textbook graphs.

### 4.1 Verified Topology of `data/us/us_math_kg_v1.json`

| Metric | Verified Value | Architectural Implication |
| :--- | :--- | :--- |
| **Total nodes** | `509` (`385` `Standard`, `124` `Sub-standard` across `43` parent standards) | Both standards and sub-standards carry `learning_components` (min `1`, median `3`, max `42`). |
| **Learning Components** | `1,905` entries (`1,900` unique UUIDs) | **5 UUIDs are shared** between a parent standard and its `part_of` child (`F-BF.B.4`/`F-BF.B.4b`: 1; `N-VM.B.4`/`N-VM.B.4a`: 4). Progress keys by unique `component_id` UUID so learners are never forced to master the same UUID twice. |
| **`builds_towards` edges** | `757` directed edges (`0` cycles / `0` non-trivial SCCs) | Verified DAG today; graph loader still runs a topological check at startup to fail fast on future edits. |
| **`relates_to` edges** | `284` edges (`142` symmetric pairs) | Lateral companion links used exclusively for interleaving and transfer review, never for gating. |
| **`part_of` edges** | `124` 1-hop `Sub-standard -> Standard` edges | **57 sub-standards** have `0` direct incoming `builds_towards` edges because prerequisites attach to their parent (e.g., `1.NBT.B.2a/b/c -> 1.NBT.B.2`). **18 parent standards** have `0` direct incoming `builds_towards` edges because prerequisites land on their sub-standards (e.g., `3.MD.C.7`). **24 `builds_towards` edges** connect sibling sub-standards of the same parent (e.g., `3.MD.C.7a -> 7b -> 7c -> 7d`). |
| **True zero-prerequisite roots** | `73` nodes (`11` K, `28` G1–8, `34` HS) | Even after `part_of` inheritance, 28 G1–8 strand-entry standards (e.g., `1.MD.B.3`, `2.MD.C.8`, `6.NS.C.5`, `8.G.B.7`) and 34 HS standards have no incoming `builds_towards` edges. A deterministic horizon gate keeps them out of a Kindergartener's Day-1 fringe. |
| **`aspects` field** | `"conceptual understanding"` (`85`, lowercase), `"Application"` (`44`), `"Procedural Skill and Fluency"` (`37`); **`367` nodes (`72.1%`) have `aspects: []`** | `aspects` is a multi-valued `list[str]`: **23 nodes carry 2–3 aspects** (e.g., `2.NBT.B.5` carries both `"conceptual understanding"` and `"Procedural Skill and Fluency"`). Empty `aspects` is the majority case, and `17` nodes carry `modeling: true`. |
| **`cluster_type` field** | `"major cluster"` (`221`), `"none"` (`105`), `"widely applicable prerequisite"` (`87`), `"additional cluster"` (`53`), `"supporting cluster"` (`43`) | All five enum values require explicit deterministic handling (`"none"` occurs primarily in HS). |
| **HS course pathways** | `192` HS nodes (`137` in `hs_courses_traditional`, `137` in `hs_courses_integrated`, `55` with both lists empty) | HS progression filters by selected pathway; the 55 stem/`(+)` standards with empty course lists unlock when their incoming `builds_towards` prerequisites in the active pathway are satisfied. |

### 4.2 Verified Crosswalk & `practice_gen` v2 Seams

- **MATATAG crosswalk ([`data/us/matatag_to_us_math_crosswalk_v1.json`](../data/us/matatag_to_us_math_crosswalk_v1.json)):** Maps `506` MATATAG LCs (`430` `high`, `64` `medium`, `12` `low`) via `best_match.us_id` and `best_match.best_learning_component_id`, matching `196` unique US standards at `high`+`medium` confidence (`200` including `low`; `1` to `18` MATATAG LCs per matched US standard, max `18` on `3.MD.B.3`) and leaving `313` unmatched US standards. Crucially, among matched US standards, only **`28`** have 100% of their `LearningComponent` UUIDs covered by `best_learning_component_id`, while **`172` have partial LC UUID coverage**. The crosswalk also provides **`855` `projected_prerequisite_edges`** (`source_matatag -> target_matatag` via `via_us_source -> via_us_target`), allowing native MATATAG tracks to run on the same DAG engine.
- **Pipeline difficulty and formatter seams ([`backend/app/services/orchestrator.py`](../backend/app/services/orchestrator.py), [`backend/app/practice_gen/axes_catalog.py`](../backend/app/practice_gen/axes_catalog.py), [`backend/app/practice_gen/adapter.py`](../backend/app/practice_gen/adapter.py), [`backend/app/practice_gen/dna/base.py`](../backend/app/practice_gen/dna/base.py), [`backend/app/practice_gen/pipeline.py`](../backend/app/practice_gen/pipeline.py)):**
  - `PracticeOrchestrator` pins competency-bound continuous scope axes (such as `max_sum` and `range`) to `1.0` so generated items span the full written competency range (see [`docs/pgen_contract.md`](pgen_contract.md) §1A-reach), while `number_difficulty` (`0.0–1.0`, aligned with `DIFFICULTY_LEVEL_MAP` `{1: 0.2, 2: 0.5, 3: 0.8, 4: 1.1}` in `dna/base.py`) and discrete axes (`regrouping`, `task_type`, etc.) control cognitive demand within that scope.
  - Progression bands map cleanly onto `PracticeOrchestrator` without violating §1A-reach:
    - `scaffolded`: `number_difficulty` in `[0.0, 0.35)`, `experience="scaffolded"`, preferring `visual-set` / `visual-read` CRA formatters when compatible.
    - `core`: `number_difficulty` in `[0.35, 0.70)`, `experience="standard"`, uniform mix across allowed formatters.
    - `ceiling`: `number_difficulty` in `[0.70, 1.0]`, `experience="mastery_drill"` (unassisted), exercising full discrete variant complexity (e.g., regrouping or multi-step variants when bound by the competency).
  - Across the `36` registered formatters in `COMPATIBILITY` (`adapter.py`), response contracts fall into four distinct guessing regimes: `binary_choice` (`true_false`, boolean part of `error_detect`; $P_{\text{guess}} = 0.50$), `mcq` (`mcq` and visual-read MCQ formatters with `answer_collection="mcq"`; $P_{\text{guess}} = 0.25$), `ordering` (`ordering`, `sort_order`, `categorize`; $P_{\text{guess}} = 1/k!$ or $1/2^k$), and `constructed` / `interactive_set` (`cloze`, `numeric_input`, `fill_in_table`, `number_bond`, `fraction_shade`, and `*_set` / `peso_money_build` manipulatives; $P_{\text{guess}} \approx 0$).

---

## 5. The 4-Layer Deterministic Progression State Machine

The engine consists of two pure, side-effect-free functions over the append-only attempt log and static graph:

```text
evaluate_readiness(attempt_log, kg, student_horizon, now_utc)
  -> ReadinessSnapshot {
       component_states,
       node_states,
       outer_fringe,
       review_queue,
       remediation_targets,
       intervention_alerts
     }

prescribe_next_item(snapshot, session_log, now_utc)
  -> ItemPrescription { component_id, node_id, purpose, difficulty_band, formatter_policy, reason }
```

### Canonical `AttemptRecord` & Clean-Solve Validity

Every graded attempt supplies these deterministic fields:

```text
AttemptRecord:
  attempt_id:       str       # monotonic id for strict total ordering
  component_id:     str       # unique LearningComponent UUID (or MATATAG LC id)
  node_id:          str       # e.g. "1.OA.C.6" or "mat_g1_na_q1_9"
  seed:             int       # deterministic generator seed
  dna_concept:      str       # e.g. "addition"
  difficulty_band:  str       # "scaffolded" | "core" | "ceiling"
  variant_signature:str       # canonical sorted (formatter, discrete_variants) tuple
  formatter:        str       # one of the 36 registered formatters
  response_format:  str       # "binary_choice" | "mcq" | "ordering" | "constructed" | "interactive_set"
  is_correct:       bool
  assistance_used:  bool      # true if hint viewed, is_worked_example == True, or Socratic chat used
  trap_selected:    str|None  # ErrorPattern label if a known misconception distractor was picked
  stem_word_count:  int
  is_visual:        bool
  response_time_ms: int
  timestamp_utc:    datetime
  local_date:       date|None # student local calendar date for overnight consolidation checks
```

An attempt counts as a **clean solve** if and only if:
- `is_correct == True`
- `assistance_used == False` (worked examples, hints, and Socratic rescues support learning, never mastery credit — Renkl & Atkinson, 2003)
- **Format-calibrated anti-guess validity passes (Wise & Kong, 2005; Wise & DeMars, 2006):**
  - For closed-choice formats (`mcq`, `binary_choice`, small-set `ordering`):
    `response_time_ms >= clamp(800 + ms_per_word(grade) * stem_word_count + (400 if is_visual else 0), 1200, 4000)`
    where `ms_per_word(grade)` decreases monotonically by reading maturity (e.g., `250ms` in K–1, `180ms` in G2–3, `130ms` in G4–5, `90ms` in G6–HS).
  - For `constructed` and `interactive_set` formats: a motor-sanity floor of `response_time_ms >= 500` applies, so fluent recall (e.g., typing `7` for `3 + 4` in `1,200ms`) is rewarded rather than penalized.

---

### Layer 1 — Atomic Component Lifecycle & Intra-Component Band Stepping

Each unique `component_id` UUID progresses independently through a deterministic lifecycle: `locked -> active -> provisional -> mastered <-> review`, plus `diagnostic_inferred` (KST bypass credit) and an orthogonal `flagged_for_intervention` alert (wheel-spinning guard).

#### Intra-Component Scaffolding Stepping (Inside `active`)
- **Entry band:** New `active` components enter at `core` so capable learners advance quickly without grinding `scaffolded` items.
- **Step up:** `scaffolded -> core` after **2 consecutive clean solves**; `core -> ceiling` after **2 consecutive clean solves** (or **1 unassisted clean solve** at `core` when the learner has `0` prior errors on the component, minimizing over-practice).
- **Step down:** **2 consecutive non-clean attempts** step `ceiling -> core` or `core -> scaffolded`, switching the formatter policy to CRA visual/interactive models and enabling worked-example fading (`experience="scaffolded"`).

#### `active -> provisional` Advancement (3-Gate Conjunction)
A component transitions from **`active` $\rightarrow$ `provisional`** when all three deterministic gates pass simultaneously:

1. **Ceiling Accuracy & Guess-Resistance Gate (Bloom, 1968; Pelánek & Řihák, 2017):**
   - At the `ceiling` band, the learner achieves either **3 consecutive clean solves** OR **4 clean solves out of the last 5 ceiling attempts with the last 2 consecutive clean** (tolerating one careless slip while preserving recent stability).
   - **Binary-choice (`true_false`) cap:** At most **1** `binary_choice` attempt counts toward the standard 3-in-a-row / 4-of-5 window (preventing a $0.5^3 = 12.5\%$ random-guess false-mastery rate). If a component's generator offers *only* `binary_choice`, the gate tightens to **5 consecutive clean solves** (or **6 of 7** ending in **3 consecutive clean**), holding random-guess false mastery to $\le 3.1\%$ (comparable to 4-option MCQ at $0.25^3 = 1.56\%$).
2. **Representational & Structural Transfer Gate (Rohrer, 2012; Fuchs et al., 2021):**
   - The passing ceiling clean solves span at least $\min(2, |\text{servable\_signatures}|)$ distinct `variant_signature` values (mixing distinct formatters or discrete problem structures when available).
   - Whenever the component exposes an abstract/unscaffolded formatter, at least **1** passing ceiling solve occurs in that abstract representation (CRA fading).
3. **Aspect-of-Rigor & Modeling Gate (Exact `us_math_kg_v1.json` Schema):**
   - Evaluates the conjunctive union of every tag present in `node.aspects` and `node.modeling`:
     - **`aspects == []` (367 nodes) or `"conceptual understanding"` (85 nodes):** Gates 1 and 2 govern (no speed ceiling).
     - **`"Application"` (44 nodes) or `modeling == True` (17 nodes):** At least **1** passing ceiling clean solve uses a contextual word-problem or modeling spine when supported by the component's generator.
     - **`"Procedural Skill and Fluency"` (37 nodes):** Applies a grade-and-operation-calibrated median `response_time_ms` ceiling **only on components explicitly targeting automaticity/fluency** (identified by component metadata or fluency wording such as *"Fluently add within 10"* in `1.OA.C.6`, evaluated on `constructed` responses, e.g., $\le 4000\text{ms}$ for Grade 1 sums within 10). Multi-step strategy components inside the same standard (such as *"Add within 20, using strategies such as counting on, making ten..."* in `1.OA.C.6`) remain untimed so strategy execution is never penalized.
     - **Multi-aspect standards (23 nodes, e.g., `2.NBT.B.5`):** Every applicable aspect condition holds together.

---

### Layer 2 — Overnight Retrieval Confirmation & Deterministic Spaced Review

To separate same-session working memory from durable retention (Cepeda et al., 2006; Roediger & Karpicke, 2006), passing Layer 1 awards **`provisional`** rather than certified `mastered`.

- **Overnight Cold-Check Eligibility:** A `provisional` component mastered at `t_provisional` becomes eligible for its single interleaved ceiling cold-check once `now_utc >= t_provisional + 16 hours` **and** `now_local_date > provisional_local_date` (or `now_utc >= t_provisional + 24 hours` when `local_date` is unavailable). Using a 16-hour overnight boundary prevents daily-schedule lockout (e.g., finishing at 4:30 PM Monday and practicing at 3:30 PM Tuesday) while still guaranteeing sleep-dependent consolidation.
- **Deterministic Warm-Up Interleaving (Replacing `random.random() < 0.20`):** At the start of each session block, `prescribe_next_item` allocates a bounded warm-up budget of up to **3** due items, sorted deterministically:
  1. Eligible `provisional` cold-checks first (oldest `t_provisional` first, tie-broken by `component_id`).
  2. Overdue `review` items next (highest overdue ratio `(now_utc - due_utc) / interval_days` first, tie-broken by `component_id`), interleaved with companion `relates_to` skills to preserve strategy discrimination (Rohrer & Taylor, 2007; Rohrer et al., 2015).
- **Cold-Check Outcome:**
  - **Clean solve** $\rightarrow$ transitions **`provisional` $\rightarrow$ `mastered`** at spaced-repetition step $s = 0$ (`next_review_due = now_utc + 3 days`).
  - **Non-clean (incorrect, assisted, or rapid-guess)** $\rightarrow$ drops **`provisional` $\rightarrow$ `active`** at `core`, requiring a short 2-clean-solve re-stabilization at `ceiling` to regain `provisional` and schedule a fresh overnight cold-check.
- **Full `mastered <-> review` Lifecycle:**
  - Expanding deterministic interval ladder: `INTERVAL_LADDER_DAYS = [3, 7, 21, 60, 120]`.
  - When `now_utc >= next_review_due_utc`, the component transitions **`mastered` $\rightarrow$ `review`** and enters `review_queue`.
  - **Clean solve on `review`** $\rightarrow$ advances $s \leftarrow \min(s + 1, 4)$, sets `next_review_due = now_utc + INTERVAL_LADDER_DAYS[s]`, and returns **`review` $\rightarrow$ `mastered`**.
  - **Non-clean on `review`** $\rightarrow$ resets $s \leftarrow 0$ and drops **`review` $\rightarrow$ `provisional`** (requiring a 2-clean ceiling re-stabilization + overnight cold-check to re-enter `mastered`). Crucially, a lapsed review **does not retroactively lock downstream nodes already in progress**; downstream nodes pause for remediation only if struggle triggers fire on them directly.
- **Non-Blocking UX:** While a component awaits its overnight cold-check in `provisional`, the learner immediately continues to sibling components in the same standard or starts unlocked downstream nodes at `scaffolded`/`core` difficulty.

---

### Layer 3 — Node Roll-Up (`part_of` Union, Cluster Policy, & Crosswalk Servability)

A US standard $N$ in [`data/us/us_math_kg_v1.json`](../data/us/us_math_kg_v1.json) rolls up deterministically from its deduplicated component set:

1. **Sub-Standard Component Union (`part_of`):**
   - If $N$ has incoming `part_of` sub-standards $\{S_1, \dots, S_k\}$ (43 parent standards), $N$'s required component set is the **UUID-deduplicated union** of $N$'s own `learning_components` and every $S_i$'s `learning_components` (handling the 5 shared UUIDs in `F-BF.B.4` and `N-VM.B.4`).
2. **Servable vs. Full Component Projection (MATATAG Crosswalk Compatibility):**
   - Each node partitions its required components into `servable_components(N)` (components backed by $\ge 1$ active generator) and `unbacked_components(N)`.
   - In MATATAG-backed mode (where `172` of `196` high/medium matched US standards currently have partial `best_learning_component_id` coverage), node readiness evaluates over `servable_components(N)` so progression never deadlocks on unbuilt generators: passing all servable components yields `provisional` / `mastered_servable` (promoting automatically to `mastered_full` once `unbacked_components(N)` is empty and completed). Unbacked components remain surfaced in coverage reports rather than silently hidden.
3. **Total `cluster_type` Threshold Policy (All 5 Enum Values):**
   - `"major cluster"` (`221`), `"widely applicable prerequisite"` (`87`), and `"none"` (`105`, HS core/pathway standards): **100%** of servable components at `provisional` for soft unlock, and **100%** at `mastered` for certified mastery.
   - `"supporting cluster"` (`43`) and `"additional cluster"` (`53`): **100%** by default; optionally configurable to $\ge 80\%$ only when an educator or parent explicitly enables accelerated pacing.
4. **Native MATATAG Mode:**
   - When running directly on the MATATAG curriculum without US node aggregation, each MATATAG LC acts as its own Layer 1–2 atomic component, and Layer 4 traverses the `855` `projected_prerequisite_edges` in `matatag_to_us_math_crosswalk_v1.json` (supplemented by intra-grade quarter ordering where projected edges are absent).

---

### Layer 4 — Graph Frontier (`Outer Fringe`), `part_of` Inheritance, Remediation, & Wheel-Spinning Guard

Using Knowledge Space Theory (Doignon & Falmagne, 1999; Falmagne & Doignon, 2011) and Achieve the Core Coherence Map semantics:

1. **Effective Prerequisite Graph Normalization:**
   - **Startup acyclicity assertion:** On load, verify that the `builds_towards` graph is a DAG (0 cycles); raise loudly if any future curriculum edit introduces a cycle.
   - **Sub-standard prerequisite inheritance:** For every `S --part_of--> P`, define $\text{Prereq}_{\text{eff}}(S) = \text{Prereq}(S) \cup \text{Prereq}(P)$. This fixes all `57` zero-`bt_in` sub-standards (such as `1.NBT.B.2a/b/c`) while preserving all `24` sibling `builds_towards` sequences (such as `3.MD.C.7a -> 7b -> 7c -> 7d`).
   - **Parent synthesis prerequisite rule:** For the `18` parent standards whose incoming `builds_towards` edges attach to their sub-standards rather than to the parent itself (such as `3.MD.C.7`), the parent's own synthesis `learning_components` unlock after its sub-standards reach `provisional`.
   - **Transitive contraction over unservable nodes:** If an effective prerequisite $A$ has `0` servable components (`unmatched_us_standards`), contract $A$ transitively so downstream node $B$ inherits $\text{Prereq}_{\text{eff}}(A)$ and progression never dead-ends.
2. **Conjunctive Frontier Unlock (`ALL`) + Grade-Band & HS Pathway Horizon Gate:**
   - A node $B$ with non-empty $\text{Prereq}_{\text{eff}}(B)$ enters the student's **`outer_fringe`** (`active`) when **every** $A \in \text{Prereq}_{\text{eff}}(B)$ has reached at least `provisional` (or `mastered` under strict mode).
   - **Horizon gate for true zero-prerequisite roots (`73` nodes across K–HS):** A root node with $\text{Prereq}_{\text{eff}}(B) = \emptyset$ enters `outer_fringe` when `grade_num(B) <= student_frontier_grade` (or when unlocked explicitly via diagnostic acceleration). For `HS` nodes, the active course pathway (`hs_courses_traditional` or `hs_courses_integrated`) filters eligible course roots; the `55` HS standards with empty course lists unlock only when their incoming `builds_towards` prerequisites in that pathway are satisfied.
   - **`relates_to` edges (`284` symmetric edges) never gate unlocking.**
3. **KST Diagnostic Fringe Probing (Placement & Acceleration):**
   - To avoid over-grinding during placement or acceleration, a learner can attempt a compact **diagnostic gate** on a target node $B$: **1 unassisted ceiling-level item per servable component of $B$**.
   - Passing 100% cleanly marks $B$ `provisional` (queued for overnight cold-check) and marks $B$'s unattempted `builds_towards` ancestors `diagnostic_inferred` — directly applying KST's surmise relation without forcing the learner to grind already-known lower grades.
4. **Deterministic Struggle Back-Trace & Misconception Trap Routing:**
   - A struggle event fires on a component of unlocked node $B$ when any of three deterministic conditions holds:
     - **2 consecutive non-clean attempts** on the component, OR
     - **$\le 40\%$ clean accuracy over the last 5 attempts**, OR
     - **2 occurrences of the exact same `trap_selected` `ErrorPattern` label within the last 4 attempts** (indicating a systematic misconception rather than random slip).
   - When triggered:
     1. If a repeated `trap_selected` label fired, log the misconception code and serve a targeted CRA visual/worked-example step addressing that misconception before generic repetition.
     2. Walk backward along $\text{Prereq}_{\text{eff}}(B)$ (bounded to `MAX_BACKTRACE_HOPS = 2` to prevent deep remediation cascades) and rank candidate prerequisites deterministically by vulnerability:
        - Tier 1: `diagnostic_inferred` (never directly verified).
        - Tier 2: `provisional` (not yet retention-confirmed).
        - Tier 3: `review` (overdue spaced repetition).
        - Tier 4: `mastered` sorted by oldest last clean solve, tie-broken lexicographically by `node_id`.
     3. Inject a **1–2 item ceiling diagnostic probe** on the top-ranked prerequisite $A_i$.
     4. If $A_i$ fails, remediate $A_i$ back to `provisional` before returning to $B$; if $A_i$ passes, keep the learner on $B$ and step $B$ down to `scaffolded` (CRA visual/interactive support) rather than looping on prerequisites.
5. **Wheel-Spinning Guard (Beck & Gong, 2013):**
   - If a component accumulates **12 total attempts** or **3 failed `scaffolded -> ceiling` remediation cycles** without reaching `provisional`, the evaluator sets `flagged_for_intervention = True`, records the recurring `trap_selected` labels and diagnostic probe outcomes in `intervention_alerts` for the parent/educator dashboard, and rotates `prescribe_next_item` laterally to another ready component or parallel node in `outer_fringe` rather than trapping the learner in an infinite loop.

---

## 6. Determinism, Explainability, & Verified Examples

### Component State Machine

```mermaid
stateDiagram-v2
    [*] --> locked
    locked --> active: "All effective Prereq met + within horizon"
    locked --> diagnostic_inferred: "KST ancestor credit from downstream diagnostic pass"
    active --> provisional: "Ceiling gate + transfer gate + aspect/fluency gate"
    provisional --> mastered: "Overnight cold-check clean solve (>=16h & new date)"
    provisional --> active: "Cold-check failed/assisted (2-solve re-drill)"
    mastered --> review: "now_utc >= next_review_due_utc"
    review --> mastered: "Clean solve (advance interval: 3d->7d->21d->60d->120d)"
    review --> provisional: "Review failed/assisted (reset interval step to 0)"
    diagnostic_inferred --> active: "Struggle back-trace probe failed"
    active --> flagged_for_intervention: "Wheel-spinning cap (>=12 attempts or >=3 failed cycles)"
```

### Verified Parent & Educator Explainability Strings

Because `evaluate_readiness` is pure and deterministic, Parental Controls can render exact, auditable reason strings directly from the graph and attempt log:

- **Conjunctive multi-prerequisite unlock (`2.NBT.B.5`):**
  *"Ready for `2.NBT.B.5`: all 4 direct prerequisites mastered — `1.NBT.C.4` (8/8 LCs), `1.NBT.C.5` (3/3 LCs), `1.NBT.C.6` (4/4 LCs), and `2.OA.B.2` (3/3 LCs) — each with overnight cold-check confirmation."*
- **Fluency vs. strategy distinction (`1.OA.C.6`):**
  *"In progress on `1.OA.C.6` (3/4 LCs mastered): strategy components within 20 passed untimed; awaiting overnight cold-check on fluency component 'Fluently subtract within 10' (median constructed RT 2,650ms <= 4,000ms ceiling; last clean solve 6h ago)."*
- **Wheel-spinning & misconception alert:**
  *"Intervention flag on `2.NBT.B.5` (12 attempts, 0 provisional): recurring misconception `forgot_regroup_carry` (3/4 recent errors); prerequisite `1.NBT.C.4` passed probe. Rotated learner laterally to `2.MD.A.1` pending parent/tutor review."*

---

## 7. Incremental Adoption Path & Harness Verification

When moving from design rationale to implementation:

1. **Expose full KG metadata:** Include `aspects` and `modeling` in [`backend/app/routes/parent.py`](../backend/app/routes/parent.py) (`_load_us_graph_payload`), as both fields already exist in [`data/us/us_math_kg_v1.json`](../data/us/us_math_kg_v1.json).
2. **Extend attempt persistence & schemas:** Add `component_id`, `difficulty_band`, `variant_signature`, `formatter`, `response_format`, `assistance_used` (capturing hints, `is_worked_example`, and Socratic chat), and `local_date` to `Attempt` ([`backend/app/models.py`](../backend/app/models.py)) and `AnswerSubmitRequest` ([`backend/app/schemas.py`](../backend/app/schemas.py)).
3. **Implement a standalone pure evaluator:** Build `evaluate_readiness()` and `prescribe_next_item()` in a zero-I/O module (e.g., `backend/app/services/progression.py`) with deterministic fixture unit tests covering every state transition before wiring into [`backend/app/routes/practice_router.py`](../backend/app/routes/practice_router.py).
4. **Replace stochastic routing & bulk unlocks:** Wire `prescribe_next_item()` into `get_practice_question` (retiring the `random.random() < 0.20` roll and unifying MATATAG spaced-repetition scheduling) and replace disjunctive `SkillEdge` / bulk-grade unlocking in `submit_practice_answer` and [`backend/app/services/curriculum.py`](../backend/app/services/curriculum.py).
5. **Promote binding rules with mutation proof:** Once live, extract binding threshold constants into a concise contract document paired with named mutation tests per [`docs/DOC_RULES.md`](DOC_RULES.md) — proving by planted mutation that rapid-guess exclusion, worked-example/hint exclusion, binary-choice streak capping, overnight cold-check timing, `part_of` prerequisite inheritance, conjunctive `ALL` unlock, and wheel-spinning escalation each fail loudly when broken.

---

## 8. References

- **Achieve the Core (Student Achievement Partners).** *Coherence Map for the Common Core State Standards for Mathematics (K–8)* and *Aspects of Rigor*. [achievethecore.org/coherence-map](https://achievethecore.org/coherence-map/)
- **Beck, J. E., & Gong, Y. (2013).** Wheel-spinning: Students who fail to master a skill. In H. C. Lane, K. Yacef, J. Mostow, & P. Pavlik (Eds.), *Artificial Intelligence in Education (AIED 2013)* (Lecture Notes in Computer Science, Vol. 7924, pp. 431–440). Springer, Berlin, Heidelberg.
- **Bloom, B. S. (1968).** Learning for Mastery. *Evaluation Comment*, 1(2), 1–12. UCLA Center for the Study of Evaluation of Instructional Programs.
- **Cepeda, N. J., Pashler, H., Vul, E., Wixted, J. T., & Rohrer, D. (2006).** Distributed practice in verbal recall tasks: A review and quantitative synthesis. *Psychological Bulletin*, 132(3), 354–380.
- **Doignon, J.-P., & Falmagne, J.-C. (1985).** Spaces for the assessment of knowledge. *International Journal of Man-Machine Studies*, 23(2), 175–196.
- **Doignon, J.-P., & Falmagne, J.-C. (1999).** *Knowledge Spaces*. Springer-Verlag, Berlin, Heidelberg.
- **Falmagne, J.-C., & Doignon, J.-P. (2011).** *Learning Spaces: Interdisciplinary Applied Mathematics*. Springer-Verlag, Berlin, Heidelberg.
- **Fuchs, L. S., Newman-Gonchar, R., Schumacher, R., Dougherty, B., Bucka, N., Karp, K. S., Woodward, J., Clarke, B., Jordan, N. C., Gersten, R., Jayanthi, M., Keating, B., & Morgan, S. (2021).** *Assisting Students Struggling with Mathematics: Intervention in the Elementary Grades* (WWC 2021006). Washington, DC: National Center for Education Evaluation and Regional Assistance (NCEE), Institute of Education Sciences (IES), U.S. Department of Education.
- **Kulik, C.-L. C., Kulik, J. A., & Bangert-Drowns, R. L. (1990).** Effectiveness of mastery learning programs: A meta-analysis. *Review of Educational Research*, 60(2), 265–299.
- **Learning Commons (2025).** *Learning Commons Knowledge Graph Schema & Documentation* (`StandardsFrameworkItem`, `LearningComponent`, `supports`, `buildsTowards`, `relatesTo`). [github.com/learning-commons-org/knowledge-graph](https://github.com/learning-commons-org/knowledge-graph)
- **National Mathematics Advisory Panel (2008).** *Foundations for Success: The Final Report of the National Mathematics Advisory Panel*. U.S. Department of Education.
- **Pelánek, R., & Řihák, J. (2017).** Experimental analysis of mastery learning criteria. In *Proceedings of the 25th Conference on User Modeling, Adaptation and Personalization (UMAP '17)* (pp. 156–163). ACM.
- **Renkl, A., & Atkinson, R. K. (2003).** Structuring the transition from example study to problem solving in cognitive skill acquisition: A cognitive load perspective. *Educational Psychologist*, 38(1), 15–22.
- **Roediger, H. L., & Karpicke, J. D. (2006).** Test-enhanced learning: Taking memory tests improves long-term retention. *Psychological Science*, 17(3), 249–255.
- **Rohrer, D. (2012).** Interleaving helps students distinguish among similar concepts. *Educational Psychology Review*, 24(3), 355–367.
- **Rohrer, D., & Taylor, K. (2007).** The shuffling of mathematics problems improves learning. *Instructional Science*, 35(6), 481–498.
- **Rohrer, D., Dedrick, R. F., & Stershic, S. (2015).** Interleaved practice improves mathematics learning. *Journal of Educational Psychology*, 107(3), 900–908.
- **Wise, S. L., & DeMars, C. E. (2006).** An application of item response time: The effort-moderated IRT model. *Journal of Educational Measurement*, 43(1), 19–38.
- **Wise, S. L., & Kong, X. (2005).** Response time effort: A new measure of examinee motivation in computer-based tests. *Applied Measurement in Education*, 18(2), 163–183.
