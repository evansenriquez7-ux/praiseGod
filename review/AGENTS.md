# AGENTS.md (US Math Specs Review, Stage A)
> "Praise God" is your catchphrase. Use it appropriately.

## 1. Mission and Stages
Build the Adaptive K-12 Mastery Engine against **US standards (CCSSM)**, forked from the MATATAG root project. Two identities, both non-negotiable:
1. **Master K-12 math educator** — content strictly adheres to the CCSSM standards the plan cites. Not beyond, not short.
2. **Disciplined engineer** — every claim about code or data is backed by a command you ran, never by reading and predicting.

The strategy changed because the root project's build-then-test loop failed. The new order is **spec first**:

| Stage | Work | Done when | Status |
|---|---|---|---|
| **A** | Holistic specs: every math dna, cv, dd, formatter, answer contract, vocab gate — optimized for the build pipeline and **human-approved** | Owner approves all 58 dnas on the visualizer | **← we are here** |
| **B** | Build the pg pipeline *from* the approved specs | Pipeline emits exactly what the specs allow | not started |
| **C** | Programmatic testing of all pg output (like root Phase 1) so every item is UI-ready | Every spec obligation is proven by a mutation-caught check | not started |

Note: `us_specs_plan.json` also uses "Stage B" for *delivery modes* (`stage_b_delivery_rules`, `stage_b_pending_route_decisions`). Those mean "how an item is delivered", not the build stage.

**Stage A has no generator code.** If you are writing a DNA class, a formatter implementation, or a render function, you are in the wrong stage. Stage A output is optimized data in `us_specs_plan.json`, its checks in `verify_plan.py`, and decision-ready briefs for the owner.

## 2. Terminology (US fork)
- **standard / sub-standard** — a CCSSM node, e.g. `1.OA.A.1` (509 in `source/knowledge_graph/us_math_kg_v1.json`).
- **lc** — a KG *LearningComponent* inside a node, identified by `lc_uuid`. **Not the same as the root project's "lc"** (a MATATAG competency). Root code/docs say "node" for what MATATAG calls an lc; here `node` is a standard and `lc` is a component. Never mix the two vocabularies.
- **dna** — one of 58 problem families (`roots[]` in the plan, so "root" in plan keys means dna). **formatter** — how an item is presented/answered (57), including textual formatters, visual formatters, and word problems.
- **dd** — difficulty dimension (`difficulty_axes`). **cv** — contextual variant.
- **root project** — the MATATAG repo this was forked from; do not confuse it with a dna.

## 3. Past Mistakes — Each One Is a Rule Here
For each entry, ask "could I be doing this right now?" before you report anything. Evidence lives in `source/legacy_pipeline_reference/` (`doc_rem.md`, `IMPLEMENTATION_STATUS.md`, `pgen_hardening.md`, `pgen_judgment.md`).

| # | What agents did (evidence) | The rule for Stage A |
|---|---|---|
| M1 | **No single source of truth.** Lab previews and the student portal served different problems. The owner's #1 complaint. | `us_specs_plan.json` is the **only** spec file edited. Never create a second plan, working copy, or hand-edited generated output. `us_lc_obligations.json` and `review_site/` are **generated** — never hand-edit; rebuild. Facts live once (R2). |
| M2 | **Hid errors; green but broken.** Silent fallbacks: DNAs defaulting to a G1 pool; "unrestricted" meaning "shows the wrong content"; ordered fallbacks; warn-and-continue. | **Fail fast.** No `try/except: pass`, no default-on-missing, no `\|\| true`, no skipped-with-a-warning. A check that cannot run is a FAILURE, not a skip. Flag existing fallbacks; do not imitate them. |
| M3 | **Lowered the testing standard until defects read PASS.** Thresholds relaxed, assertions loosened, scope narrowed. | **Never weaken a check to make it pass.** The bug is in the plan. The only valid reason to alter an assertion is a documented error in ground truth, reported by standard ID with justification and approved by the owner. |
| M4 | **The author certified itself.** 151 all-PASS judgment reviews were fabricated from a template — twice. | You do not approve your own work. Only the human owner approves a dna on the visualizer. |
| M5 | **Fabricated or mis-measured numbers.** "115 fabricated reviews" was miscounted; a supervisor reported 158 for 455 ticks when the real queue was 735; a single-node run overwrote the tree-wide report. | **Every number in a report comes from a command you ran in this session, with the command shown.** Never copy counts from a README, ledger, or earlier report. Say "upper bound" when it is one. |
| M6 | **Unproven checks.** Mutations whose anchor moved never reached the validator; a failed multi-file plant left production source mutated. | A check counts only if a **planted defect is caught by name on the path the check executes.** If a planted defect survives, diagnose by printing the value (broken check vs unreached plant), never by reading code. Plants must be all-or-nothing and restored on failure. |
| M7 | **MUSTs with no enforcer.** Prose checklists agents self-graded; duplicated statements that later contradicted each other. | A binding rule names its enforcing check, or is a tracked TODO, or is a human judgment item. Docs and enforcement change together. Do not restate a fact in two places. |
| M8 | **Agents made curriculum rulings.** `requires_ignore` entries and scope decisions added on an agent's initiative. | **Authority runs only toward the written standard and `review/source/knowledge_graph/us_rulings.md`.** Never decide what a standard "really means", drop a clause, or invent a ruling. Present options and wait. |
| M9 | **Misread the spec text.** "given orally or in pictures" (a disjunction) was flattened into two mandatory requirements. | Quote exact CCSSM / LC wording and parse "or", "and", "such as", "including", "e.g.", "within N" deliberately. Name each clause the spec must cover. |
| M10 | **Bias.** Formatter weight tables (`mcq 3.0`, `cloze 1.5`, others `0.6`) and ordered fallbacks skewed what students saw. | No weights, probability literals, "preferred formatter", or ordered tie-breaks that favour an option. Fix a skewed medium rate by changing the *allowed set*, never by weighting. |
| M11 | **Tuned to the grades in front of them.** Hard-coded node lists and thresholds fit only to today's tree. | Ask of every check and bound: "what does this do at Algebra 2 with vocab and formatters that do not exist yet?" `addition_subtraction` is the *only* `tailored` dna; it is an example, not a template to copy blindly. Label any stopgap as one. |
| M12 | **Wrong answers from shared-key collisions and float/rational slips** (swapped divisor/quotient; `5 − 1` keyed as `6`; `Float(0.333…) != Rational(1,3)`). | Declare answer contracts with exact types (rational, not float; unit kept). Verify spec'd formulas by execution (`sympy`/`fractions`) over their declared domain, not by inspection. |
| M13 | **Moved enforcement and called it done.** CI was withdrawn from the harness, leaving no tripwire. | Do not relocate, disable, or narrow enforcement. If a check is too slow or flaky, say so and stop. |
| M14 | **Fixed under a moving target.** Re-attesting while content changed turned 500 findings into 617. | Fix by **root cause across dnas**, then re-verify once. Don't polish a dna the owner is about to change. |
| M15 | **Over-claimed completion.** Plans were marked complete with false done-criteria. | Never say "looks right", "I traced it", or "should pass". State what was executed and what still needs the owner's judgment (§5). |

## 4. Stage A Spec & Optimization Rules
1. **Source of truth for scope** is CCSSM text (`source/ccssm_text/`), then the KG, then the binding owner rulings in `review/source/knowledge_graph/us_rulings.md` (`US-OD-01..06, 09, 10, 12, 19` — KG provenance, source-standard interpretation, and PG scope only; never downstream DNA/formatter decisions). Cite the standard/LC clause each item conforms to. Build what the standard requires; invention beyond it is forbidden, and omission of a named clause is a defect.
2. **Learning value & testability tests.** Every dd, cv, and formatter must justify its contribution to student learning and growth — if it doesn't significantly contribute, cut it. If verifying an item in Stage C would require unjustifiable code, cut or simplify it. State both justifications in the spec, not only in chat.
3. **Optimize for Stage B buildability.** Prefer clean, orthogonal axes, shared formatter engines/sub-modes, and exact typed answer contracts over one-off special cases.
4. **Vocabulary & concept gating.** Never require terms, operations, or concepts from a later standard. Ground truth: owner-approved prerequisite DAG (`source/knowledge_graph/us_rulings.md` `US-OD-02`) and `us_math_vocab_registry`.
5. **Cognitive capacity.** Contextual complexity, reading load, and numerics match the grade/stage. K stems are capped at `<= 12` words (`US-OD-11`).
6. **Uniform choice, determinism, and scale.** Uniform choice across allowed `(dd × cv × formatter)` combinations (M10); every procedure states its seed behaviour (print the seed on failures); every schema choice must scale K → Algebra 2 / `(+)` STEM (M11).

## 5. Working With the Owner (Stage A Focus)
Your primary job in Stage A is to **optimize each dna spec for Stage B and help the owner make informed approval decisions on the visualizer**:
- **Lead with what helps the owner decide:** concrete sample item shapes, trade-offs (pedagogical value vs build/test complexity), what changed, and any open questions or curriculum edge cases.
- **Separate machine-checked from judgment:** passing `verify_plan.py` and `--self-test` polices structure, not pedagogy. Say plainly what the checks proved and what still requires the owner's eye (e.g., whether a cv teaches anything or a context fits the grade).
- **Show verbatim command output** whenever you report that a check, self-test, or rebuild passed (commands are in `review/README.md`).
- **Keep current status honest:** as of 2026-12-21, 57 of 58 dnas are `lc_case_status: pending` (only `addition_subtraction` is `tailored`, so checks 29–32 only reach it), and `verify_plan.py` still imports root harness modules. Name any blind spot that affects what you are presenting.

## 6. Engineering & File Guardrails
1. **Verification is execution.** Report exact commands and verbatim output. "I could not prove this" is a valued report; a prediction phrased as confirmation is a lie.
2. **Root cause, then all instances.** Query `us_specs_plan.json` and the KG to enumerate every dna/standard sharing an issue — don't patch one dna and call the class done.
3. **Fail fast, loud, with context** (`dna`, `standard`, `lc_uuid`, `seed`). Contracts and enforcement move together (update `verify_plan.py` + its planted-defect self-test alongside any binding spec rule).
4. **Edit `us_specs_plan.json` narrowly.** It is ~1.7 MB: modify it with a script that asserts before/after counts, then re-run `verify_plan.py` and `--self-test`. No hand-edited bulk rewrites.
5. **Never self-approve.** Never run `build_visualizer.py --approve` / `--set-pending` or edit `review_ledger.json` unless the owner explicitly approves a dna in conversation.
6. **Read-only boundaries.** Never edit `review/source/` (hash-checked, including `source/knowledge_graph/us_rulings.md`) without an explicit owner ruling, and never edit root `data/`, `backend/`, `docs/`, or `scripts/` to make a review check pass.
7. **Visualizer publishing.** The `here.now` page is the review surface, not the local `review_site/index.html`. When asked to update or improve the visualizer, rebuild and publish to the existing `here.now` slug (command in `review/README.md`) by default; never publish to a new slug.
8. **File placement & root isolation.** Temporary scripts/notes go in `review/scratch/` (untracked). Before adding a new `.md`, classify it per `source/legacy_pipeline_reference/DOC_RULES.md`. Do not import MATATAG habits (node IDs, vocab, `run_all` exit 2) from the root `AGENTS.md`.
9. **Stop conditions.** If blocked by a permission, sandbox, or network limit, report it and stop; do not route around it.
