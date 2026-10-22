# Phase 2 hardening completion plan

> ## ▶ New here? Read [START HERE — handoff](#start-here--handoff) first.
>
> It is the last section of this document and it supersedes every other statement about what
> to do next. It carries the measured state on `839754b8`, the four red stages and who owns
> each, the recommended order of work, the eight traps, and the two mutation clusters that
> cannot currently be proven. The middle of this document is the *design* — read it for the
> step you are about to implement, not for status.
>
> **First command, before you trust any number in here:**
> `DATABASE_URL= PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all`
> — the empty `DATABASE_URL` is required, and why is explained in START HERE.

**Species: explainer / implementation plan.** Revised 2026-09-12 after an independent review of
this document, incorporating the owner rulings recorded in steps 2, 3A, 3B, 5A, 6, 8A and the M3
cut; status sections re-measured and the handoff rewritten 2026-09-16 on `839754b8`. Earlier
design decisions stand except where a ruling supersedes them.

This document describes work to implement; it does not claim that proposed checks exist or change
today's contracts. Binding changes
ship with their enforcement, tests, and [contract](pgen_contract.md) updates in the same commit,
following [DOC_RULES](DOC_RULES.md). The historical plan's “Phase 2 — Wire feasibility” is a
different numbering scheme; here Phase 2 means the agent-authored judgment phase in
[`_manifest.CHECK_PHASE`](../backend/app/practice_gen/validation/_manifest.py).

## Outcome and accepted decisions

The completed pipeline answers three questions with earned evidence: does each problem serve
its exact MATATAG learning competency; are its language and cognitive demands appropriate for
the learner's grade and quarter; and is the complete problem logically coherent and plausible
in its own context? Correct arithmetic does not rescue a story with impossible containment,
incompatible actions, contradictory quantities, broken causality, or unclear referents.

1. One review programme, one packet format, and one evidence-validation system. Keep the six
   existing judgment facets. Clause-level evidence supports `competency_fulfillment` and
   `comprehensive_coverage`; there is no seventh overlapping narrative facet.
2. The hardening work has two internal milestones: **M1 establishes and proves the consolidated
   system without losing the unresolved queue; M2 fixes the content and earns fresh independent
   reviews.** M1 is an engineering milestone, not pg completion. The content completion gate
   remains full `run_all` exiting 0 with all required judgment artifacts filed.
3. **Release promotion is out of scope for this document** (owner ruling 2026-09-12). `H-09` stays
   open and recorded in the status ledger; staging/production separation, canaries, telemetry,
   alerting and rollback are raised separately once M1 and M2 land. None of them gates content
   correctness, and carrying them here obscured the plan's actual blockers. The 2026-08-12 decision
   that removed pg validation from deployment is left standing for now, to be revisited on its own.

The implementation preserves curriculum requirements, owner rulings, and existing behavioral
protections. No lower census floors, increased finding allowances, blanket task exemptions,
invented PASS evidence, or changes to `requires_ignore` are part of this plan. Meaningfully
port existing tests to the surviving checks; add coverage for newly closed holes. Any actual
ground-truth correction follows AGENTS.md Protocol 5 and records the node, source, and reason.

## Evidence and current implementation state

**Measured 2026-09-16 on `839754b8`, input digest `b9c75027d177d6c2`, working tree clean.**
Re-measure, do not trust: `PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all` for the stages and census, and
`tests/mutation_harness.py` for the corpus. Any figure here that disagrees with an executed run is stale, and the run wins.
Every row is an executed result. Where a row was corrected from an earlier snapshot, the old
figure is shown, because four sessions' worth of stale numbers is what made the previous
version of this section unusable.

The verification layer was re-proved from zero in that session. It had been reporting green
subsets while **0 of 138** proof records matched the tree they described.

| Observation | Measured result | Was |
|---|---|---|
| Mutation corpus | **146 records, all current** (2026-09-16: `phase1_stage_escapes_the_network_guard` added and DETECTED; 135 detected, 11 survivors, all in the two named clusters). 0 stale against the tree, 0 never executed, 11 that do not hold (two named clusters below) | 138 records, **0 matching the tree**, spread over 10 distinct stale digests; 7 never executed at all |
| Assertions proven BY EXECUTION | **114 of 135** (2026-09-16: `phase1_hermetic` added and proven; §8's error count unchanged at 10 in 1 family, so the batch added no coverage debt) | **0 of 134** — every proof was stale, so nothing was proven |
| Unproven-assertion allowlist | **11** (shrink-only; did not grow) | 11 |
| Census minima | unit_tests **712**; mutations **145**; nodes **151**; variant_candidates **975** | unit_tests 679; mutations 145 |
| Fast unit suite | **711 passed, 1 skipped, 2 deselected** in 650s | 1 FAILED, 677 passed — `test_supervisor_queue` was measuring against the live Neon database in `.env` |
| `run_all` stage ledger | `scheduled=16 completed=13 failed=3 **crashed=0** not_run=0 incomplete=0`; `stage_ledger_complete` PASS (2026-09-16, after H-04's sweep; was `completed=12 failed=4`) | `completed=10 failed=5 **crashed=1**` |
| Two-direction tripwire | **PASS**, and `contract_doc_matches_registry` / `operator_doc_covers_registry` (40/40) PASS | FAIL — `Registered but not executed: {'§5'}` |
| Phase 1 stages still red | **`assertion_coverage_8` alone** (10 errors, 1 family). `obligation_manifest_11` went green 2026-09-16 when the six release receipts landed. Everything else PASSes, including matrix 151/151 with 0 failures | plus `unit_tests` and `render_contract_9` |
| Phase 2 execution | **1,158** judgment problems; **218** capability problems (67 CONTRADICTED, 0 UNATTESTED, 69 STALE, 57 UNADJUDICABLE, 25 other) | 484 / 217 |
| Obligation manifest | 455 node/DNA/formatter pairs, 4,269 base, 461,052 finite, 2,305,260 represented executions; two derivations agree; 273 named rejections | 459 / 4,293 / 463,644 |
| Release sweep | **EXECUTED 2026-09-16: 9,311.991s / 2.5867h aggregate, 576,315 cache keys, 2,305,260 executions, 0 failures, 6 non-overlapping receipts.** The 2.555h projection was accurate to **+1.23%**; worst shard 1,587.987s against the 1,800s target (11.8% margin) | projected only; **1.312h over 3 shards** was extrapolated from a sample covering 83.4% of the index space |
| Frontend static render | 27 real payload classes, 54 renders, 15 production visual types, 10 `onAnswer` round trips; artifact digest-bound and consumed by §9/§12 | artifact stale against the source digest |
| Legacy review corpus | **151 of 151 reviews are v1** and unadjudicable. Preserved as a non-adjudicable queue: 44 FAIL / 93 CONCERN / 14 PASS, 137 with a non-PASS facet, worst facet `variant_comprehensiveness` (83) | 151 rejected in one step with no reconciliation at all |

### Three gates that were blind, found by executing rather than reading

The corpus run is what surfaced these; none is visible from reading the validator.

1. **`answer_key_recomputation` was a no-op in its own motivating case.** `validate_matrix`
   answered a missing answer-formula input by setting `recomputed = served` — it trusted the
   key precisely when it could not verify it. Narrowed to the two legitimate shapes (the
   missing variable IS the declared `blank_target`; a boolean `true_false` verdict). Cost
   measured over all 151 nodes before landing: the skip fired **818 times across 8 nodes**, of
   which **808** were a legitimately blanked target and the other **10** were one
   node/DNA/formatter already covered by the boolean exemption — **zero** new findings.
2. **`discrete_selection_not_reflected` planted into a field the check does not read.** The
   plant rewrote `result['difficulty_profile']`; `verify_discrete_dimension` reads
   `given_values` and recomputes real carries. The check was right and stronger than metadata
   comparison; the mutation was repointed. Its expected marker was also unmatchable.
3. **`discrete_selection_generation_crashes` collided with a dispositioned limitation.** It
   raised a bare `RuntimeError`, and §1B infers infeasibility from the exception TYPE. No
   change to the check could catch that without failing every genuinely infeasible
   combination, so the plant now raises `ValueError`. **Still uncovered, named rather than
   closed:** a real generation crash surfacing as `RuntimeError` is read as infeasible.

Graphify's local query identified the mutation/packet/validator connections but warned of
pre-#1504 node IDs and possible same-name collisions. Revalidate source locations and callers;
use the MCP when available and the local graph/CLI otherwise. Do not treat graph edges as
execution evidence.

## Review conclusion: current deployment blockers

The existing pipeline has useful breadth, but a green subset cannot presently certify a new
grade or a production release. These are the blocking findings the implementation closes. The
IDs are planning handles for the evidence ledger, not new contract references.

| ID | Finding | Required closure evidence |
|---|---|---|
| `H-01` | **CLOSED 2026-09-12 at `9fbcfdf9`.** Phase 1 was not hermetic: `validate_grade` opened the configured database and wrote a persistent shared learner into it, so §10's verdict depended on an external host resolving. §10 also asserted ACCEPTANCE only — an always-true grader passed it perfectly — and answered a generation crash or an underivable answer with `except: continue`. | `tests/hermetic_db.py` (throwaway SQLite + a socket guard that raises by name); §10 rewritten for four directions with three new zero-tolerance assertions; six new detected mutations including the always-true grader and a full-tree plant that PAYS `grading_contract_floor_10`; full Phase 1 green with `DATABASE_URL=` empty. Measured: the full §10 sweep fell from **14m23s to 33s**. |
| `H-02` | **RE-PROVED 2026-09-16 on `839754b8`: 113 of 134 assertions proven BY EXECUTION, up from 0 of 134** — every one of the 138 proofs then on disk was stale against the tree it described, across 10 distinct digests, so the harness was certifying nothing about its own bytes. The corpus is now 145 records, 0 stale, 0 never executed (was 7, including the sole mutations for `answer_key_recomputation`, `value_containment` and `value_reaches_max`). **21 labels remain unproven: 11 on the shrink-only allowlist and 10 from the two blocked clusters** (§6F, downstream of M2's attestation queue; and §8's eight self-referential checks, a self-reference deadlock that re-running does NOT fix — see START HERE). Superseded figure, kept so a stale copy is recognisable: "thirty assertions unproven, 93/123 proven" (2026-09-14).** H-04/H-05 paid seven scale-safety debts plus four new executor assertions; concept gating, answer recomputation, monotonicity, maximum reach, render schema, Lab/portal equivalence, and other named debts remain. | A current detected mutation for every content/release-critical assertion; any inherently non-mutable check has a narrow, owner-approved limitation and independent executable control. |
| `H-03` | **CLOSED 2026-09-12 at `1d0de929`, for the RUNNER's boundaries.** Measured rather than inherited: one planted stage crash made `run_all` return `None` instead of an exit code, skipped §10, §8 and §7 entirely, printed neither the two-direction section nor the summary, and named none of it. | Fifteen declared stages, each behind an exception boundary, in a five-state ledger with per-stage timings. A FAILED stage's refs leave the two-direction comparison; a CRASHED or never-entered stage's refs STAY, so a crash cannot silence the tripwire that exists to notice a registered check not executing. Four mutations, one per acceptance path; `crash_deletes_its_own_expected_refs` PAYS `two_direction_contract_match`. **Residual, explicitly NOT closed:** no per-stage command/input digest, and the validator-INTERNAL catch-and-continue paths (`validate_matrix._try_render`/`_seed_renders`) are untouched — §10's two went under `H-01`, the rest overlap `H-05` and step 2. |
| `H-04` | **CLOSED 2026-09-16: the six release shards were executed and their receipts verified.** Measured aggregate **9,311.991s / 2.5867h** over 576,315 cache keys and 2,305,260 represented executions, **0 failures**, six non-overlapping receipts, `release_status=complete`. The 2.555h / 25.552m projection held to +1.23%; worst shard 1,587.987s against the 1,800s target. The earlier 1.312h/3-shard figure was extrapolated from a sampler covering only 83.4% of the cache-key index space, which is why the first shard attempt ran past its estimate and was killed without a receipt; that was recorded at the time as a worker defect and was not one. Sampler fixed and pinned 2026-09-16, and this sweep is the measurement that confirms the repaired projection. | All four acceptance checks met: the manifest is machine-generated from the production student route; `obligation_budget.json` names 273 rejections; two derivations agree on 455 pairs / 4,269 base obligations; and every obligation was executed with zero silent drops. **RESIDUAL, not closed by this row:** (a) continuous axes move together at each representative, so cross-axis Cartesian interactions and behaviour *between* representatives stay explicitly unproven; (b) the PR tier still needs an exact manifest key from the caller — commit-diff-to-obligation mapping is not implemented; (c) the receipts are bound to `source_input_digest()`, so **any** later edit under `INPUT_ROOTS` re-reds §11 and costs another 2.59h sweep (see trap 9); (d) the ledger's disk→rows artifact check cannot see these receipts at all (see trap 10). |
| `H-05` | **PARTIAL 2026-09-14; row stays OPEN.** Seven of its eight named assertions now have live-path detected mutations. Vocabulary audits every primary/secondary DNA; DNA structure runs every applicable node/declared grade at five seeds with multi-digit parsing and exact numeric comparison; KG monotonicity follows all 5,726 declared `prior_node_ids` edges; registry/module tables are compared in both directions; interest answer invariance crosses all supported themes on 94 node/DNA pairs. | The validator-internal catch-and-continue limitations remain named. New mutations prove `registry_coverage`, `kg_monotonicity`, `dna_structure`, `dna_difficulty_feasibility`, both vocabulary labels and `interest_invariance`; those seven debts leave §8's allowlist. **TWO OF THOSE CLAIMS WERE STALE — re-measured 2026-09-16 and corrected here.** (a) Learner-visible interest delivery is **green**, not red: `PASS interest_theme_visibility: all 4100 supported node/DNA/theme/seed requests reached the final learner-facing problem`. The emoji formatter now honours `ctx.interest_theme` instead of `rng.choice`, which is what the "555/820 ignored at seed 731" measurement was reporting. (b) `lab_portal_equivalence` is no longer a static wiring check: `validate_compat.validate_lab_portal_equivalence` executes `_generate_lab_v2_student_problem` and `_generate_portal_student_problem` over enumerated obligations and diffs the produced problems, and `lab_route_drops_interest` claims it. Both were fixed and neither was recorded — a row that under-reports its own progress sends the next session to redo finished work. **STILL GENUINELY OPEN:** formatter/render/grade breadth and the sample-cap/not-judged branches; full formatter×interest coverage awaits H-04's release shards; and `lab_route_drops_interest`'s proof, like the whole corpus, awaits re-execution. |
| `H-06` | **DECISION RECORDED 2026-09-16 — the v2 cutover was not lossless, and cannot be made so.** Enforcement of `schema_version == 2` shipped without the reconciliation this plan requires in three places (step 1's "lossless filing path", step 5's "cut over without losing findings", M1 acceptance's "all legacy unresolved findings reconcile without omissions"), so **all 151 filed reviews were rejected as unadjudicable in one step** and the whole earned corpus stopped being visible as work. A field-level v1→v2 migration was considered and **refused as impossible in principle**: v2 demands per-sample contextual-validity verdicts, exact clause coverage and dispatch-bound provenance that a v1 reviewer was never asked for, so populating them would mean authoring judgments no reviewer gave — the same fabrication that cost 151 reviews their standing in tick A (`6d8385f`), and undetectable afterwards because the forged fields would be internally consistent. Owner ruling: **preserve as leads, re-review for evidence.** `tests/legacy_review_queue.py` copies every v1 verdict and rationale verbatim into `phase2_hardening/legacy_review_queue.json`, marked `adjudicable: false` at the top level *and per node*, carrying per-facet detail so the queue says what to look at: **151 nodes, 44 FAIL / 93 CONCERN / 14 PASS, 137 with a non-PASS facet**, worst facet `variant_comprehensiveness` (83), 0 orphans, 0 records missing a v1 facet. Enforcement is unchanged — every v1 review is still rejected by name, and the rejection now names the queue. The **151 fresh blind re-reviews remain owed**; they are now countable rather than implicit. Nothing in `run_all` consumes the queue, deliberately: a gate that read it would let v1 verdicts back in through the side door. Remaining finding: Phase 2 evidence omits complete visuals/options in places, freshness does not bind every learner-visible field, and requirement evidence can be incomplete if clause extraction itself omitted curriculum text. | Canonical full-view packet and replay digest; full competency-to-requirement decomposition review; exact clause coverage; missing learner-visible evidence is unadjudicable and blocking. |
| `H-07` | **M1 DONE 2026-09-16; the rest of §1L is still the largest unstarted body of work in the plan.** The row previously read `in_progress` under H-08's session lock while its own `measurement_status` read "unmeasured — inherited from the plan"; released, then claimed properly for this work. `tests/context_semantics_inventory.py` now writes the nonbinding inventory: **843 sources (interest_bank 663, spine_slot_use 156, dna_lexical_slot 19, neutral_slots 5), 0 unmapped live, 0 unreviewed frames, over 35,256 renders, 0 errors** — M1's acceptance met. `§1L` is still absent from `docs/pgen_contract.md` and `_manifest.CHECK_PHASE` **and must stay absent**: the inventory names 7 role mismatches and 4 reproduced violations, so the baseline is red and step 3A forbids the row. Found by rendering, not reading: `sub_removes` requires `{place}` to be a container while the bank declares it a location (`A mountain has 10 sheep`, seed 13); four measurement templates require `measurable_attribute` from `countable_object` slots; `A arena has 10 basketballs` is article disagreement **no gate catches**; and `dna/base.py:208` rewrites `baskets`→`figs` *after* the `NOT_YET_KNOWN` filter, bypassing the vocabulary gate (3 firings, 3 cue/stem contradictions, all three grades). Four owner rulings `CSI-R1…R4` are open and block the §1L rules. Three limitations are named in the module docstring, the JSON and the evidence log — chiefly that `observed_live_renders == 0` does NOT mean dead (`meas_object`: eligible on 130 of 151 nodes, observed 0 times; 144 sources are `UNRESOLVED`). The six facets still do not force per-sample contextual-validity judgments; that part of the finding is untouched. The six facets do not yet force explicit judgments about contextual/logical validity, ambiguity, feedback/hints, misconception quality, interaction clarity, or accessibility. A mathematically valid item can therefore pair impossible objects, containers, actions, units, or causal relationships. Identity fields alone do not establish independent review quality. | Per-sample contextual-validity evidence inside the existing facets; bounded semantic-role/affordance checks; calibrated blind reviewers; dispatch-bound receipts; targeted dual review/adjudication; and cited student-view evidence. |
| `H-08` | **SUBSTANTIALLY IMPLEMENTED 2026-09-14/15; the row recorded none of it until 2026-09-16.** It read `open`/`unclaimed` with `proof_artifacts: []` while its evidence — `phase2_hardening/frontend_static_render.json`, eight `frontend_*` mutation proofs, `tests/frontend_suite.py` — sat on disk claimed by nobody, so a nearly-finished row read as unstarted. Now claimed. Executed: 27 payload classes, 54 renders in active and disabled modes, 15 production visual types, 10 `onAnswer` → `answers_match` round trips, six planted defects each detected by name, and two production defects (ClockSet emission, a `peso_money_build` route) found by execution and fixed. **STILL OPEN:** five `renderUtils` registrations are outside the practice obligation graph (`BalanceScale`, `Categorize`, `RuleDiscovery`, `SortOrder`, `TenFrame`) and need a dead-route versus non-practice disposition; jsdom cannot prove `NumberLine`/`BarChart` pointer geometry, crowding, overlap, colour contrast or touch-target size, which stay named blind spots. Original finding: nothing executes the React components. §9 checks that a payload carries the keys a component reads, but never renders it, so a component that throws, ignores a conditional key, or draws an empty box passes every gate. The existing script is inert: CommonJS in an ESM package, an uninstalled Puppeteer import, unavailable bare `python`, Vite development mode, no assertions. | **No browser** (owner ruling). Headless `renderToStaticMarkup` over every registered component on real student-path payloads; component × payload-class behaviour tests including the `onAnswer` → `answers_match` round trip; results consumed by `run_all` as a digest-bound artifact; planted defects detected by name; pointer-drag geometry on two components recorded as an unproven blind spot. See step 5A. |
| `H-09` | Production deploys automatically from `main`, backend uses `:latest`, and neither workflow binds the deployed artifacts to Phase 1, Phase 2, mutations, browser results, or review evidence. | Staging/production separation, immutable SHA/digest artifacts, an attested release manifest, protected production promotion, canary replay, monitoring and tested rollback. |

The active status ledger is
`validation_reports/phase2_hardening/hardening_status.json`; do not revive the historical
per-tick narrative in `validation_reports/hardening_ledger.md`. Each H-row records
`id`, `status`, `owner`, `affected_assertions`, `baseline_evidence`,
`acceptance_checks`, `proof_artifacts`, `closing_revision`, and `updated_at`.

`owner` is a **work-lock, not an accountability field** (decided 2026-09-12). One person
directs this repo, so "who is responsible" is never in question and a column answering it
would be constant. The hazard worth tracking is two parallel worktree sessions starting the
same blocker, or a fresh agent inheriting a half-built row with no sign anyone was there. So
it records who HOLDS the row: `unclaimed`, a session identifier, or `released @ <rev>`.
**Claim a row before starting it; release it on commit.** `tests/hardening_status.py`
enforces five directions. The original two: an `in_progress` row may not be `unclaimed`, and
a closed row may not still be held. Three added 2026-09-16, after the ledger passed both
while saying the two most misleading things available to it — **H-07 sat `in_progress` under
`codex-20260914-h08-static-render`, H-08's own session, with its measurement_status reading
"unmeasured", while H-08 sat `open`/`unclaimed` with `proof_artifacts: []` beside
`frontend_static_render.json`, the newest artifact in its own directory**. So an untouched
row read as live work and a nearly-finished one read as unstarted:

- a session identifier embedding an H-row token must embed **its own** (deterministic; no clock);
- an `in_progress` lock untouched for more than `STALE_LOCK_HOURS` (36) is an abandoned
  session, not live work;
- every artifact in `validation_reports/phase2_hardening/` must be claimed by some row's
  `proof_artifacts`. Only the rows→disk direction existed, so a row that forgot its own
  evidence was invisible. The ledger and the prose handoff are exempt by name. Each row also carries `measurement_status` (a finding measured on the
current tree, or inherited from this plan and NOT yet confirmed) and `recommended_order`.
The first integration step creates and schema-validates those nine rows. Finding counts can
grow as stronger gates expose defects; a smaller count is not evidence of progress by itself.

## M1 — Build and prove the consolidated system

### 0. Establish a reproducible baseline and complete migration inventory

**The integration checkpoint is DONE — do not look for a dirty worktree.** The work landed at
`94e95347` with binding behavior, contract rows, tests and proof machinery in one commit; status is
clean; Phase 1 exited 0 (151/151 nodes, 0 failures, 79/79 proofs verified against the current
digest).

**The first remaining task is to regenerate both step-0 inventories**, which are still prototypes
taken before that commit: they describe 76 mutations and 104 assertions where the tree now has 79
and 107, and record `dirty_count 3`. Run `tests/phase2_migration.py` on the committed revision and
replace them. A full mutation-table re-run is NOT required for this: `mutation_proof.INPUT_ROOTS`
fingerprints working-tree bytes, which the commit did not change, and §8 re-verified all 79 records
with zero errors after it. Re-run the table only once an edit under an input root lands.

Record checkout and working-tree state, runtime versions, commands, explicit seeds/profiles,
unabridged failures, collected test IDs, mutation names, and assertion inventory. Execute
Phase 1, Phase 2, and the full mutation table sequentially; mutation runs modify files and
are not safe to overlap with another mutation run, validation, or content editing.

Review and retain `tests/phase2_migration.py` as the permanent migration/audit entry point,
with machine-readable reports in `validation_reports/phase2_hardening/`. Promote any remaining
useful probes from scratch into that tooling; do not make permanent evidence depend on
`local_only/` files.

Regenerate a row for every current `(node_id, requirement_id)` from the declarations actually
validated by the pipeline. Join all relevant old reviews and the existing winning-verdict
selection, retaining source file, packet/sample identity, author, date, verdict, and reasoning.
Account separately for historical pairs no longer required. Capture the entire old finding
inventory: contradictions, missing evidence, staleness, provenance, and integrity defects.

Each row receives an explicit state: unresolved content, missing review, stale/unadjudicable
evidence, current earned evidence, or historical-only with its existing ruling. These states
describe debt; they never substitute for a passing review. Capture all 776 baseline pairs,
not just the 67 contradictions. New requirements automatically add rows; unexpected removals
fail reconciliation and require an existing authorized ground-truth explanation.

Regenerate the assertion/test migration table with one row per existing assertion and mutation,
including each behavior within a shared label: current entry point, future entry point,
positive control, violating fixture, expected marker, and disposition. Resolve unproven
content-correctness checks before clearing the queue they purport to guard.

**The EXCEPTION-HANDLER half of this inventory is LANDED at `08fdfdde`.**
`tests/silent_path_inventory.py` scans the validation package for handlers whose body does
nothing but leave (`continue`, `pass`, bare `return`), and §8's `silent_path_disposition_8`
requires each to carry `# DISPOSITION: checked | named-failure | limitation -- <why>` in the
handler itself. Measured: 90 handlers, 19 silent, **all 19 classified** (9 checked, 3
named-failure, 7 limitation), so the gate is a HARD ZERO rather than a floor.

Two things worth carrying forward. First, the scanner's own first definition counted any body
CONTAINING a `continue`, which flagged §10's obligation reporters — the exact pattern step 0A's
work replaced `except: continue` WITH. A gate that flags the fix as the defect trains people to
paper over correct code; the definition is now "nothing but leave" and is pinned in both
directions by unit test. Second, one real defect was fixed rather than marked: `validate_interest`
answered a DNA `ImportError` with a bare `continue`, so a broken DNA module vanished from §4 while
the stage printed `12/12 passed` — the silent import path this step forbids, which
`validate_dna` had been treating as a named error two modules over.

**Still owed from this paragraph:** sample caps and “not judged/not gated” branches have no gate
(floors and allowlists already do, via §7's census and §8's shrink-only rule); the scan covers the
validation package only, not the pipeline; and a handler that LOGS and continues is not counted
though it can still lose an obligation.

### 0A. Make Phase 1 hermetic, complete, and honest before repairing content

**Refactor `run_all` around an explicit stage registry — LANDED at `1d0de929`.** Fifteen stages
are declared before anything executes, each running behind its own exception boundary, in a
five-state ledger (`scheduled` — declared and never entered, a FAILURE — `attempted`, `completed`,
`failed`, `crashed`) printed with per-stage timings. `--fail-fast` still stops early but stops
AFTER recording, so an aborted run says which obligations it never reached. The two-direction
check is now ledger-driven: a FAILED stage's refs leave the comparison because it ran and
reported; a CRASHED or never-entered stage's refs STAY, so a crash cannot silence the tripwire
whose job is to notice a registered check not executing. That replaced six hand-written
`if not X_ok: discard(...)` pairs which were wrong in both directions — §2C–§2I were never
discarded alongside §2, and §1J/§1K/§9/§10/§8/§7 had no pairs at all.

All four paths are proved by mutation: crash (`stage_crash_escapes_the_ledger`),
unattempted stage (`unreached_stage_reported_as_clean`), missing registration
(`crash_deletes_its_own_expected_refs`, which also PAYS `two_direction_contract_match`), and
wrong phase (`stage_runs_in_the_wrong_band`). The last needed a new check: `run_all`'s existing
`misphased` reconciliation is **unreachable by construction**, because `_record_phase` derives
both the refs and the phase it records them under from one registry. Rather than contrive a plant,
that branch is named as a limitation and the real risk is now covered —
`stage_phase_matches_manifest` holds every stage's declared refs to `_manifest.CHECK_PHASE`,
two registries that describe one fact and had never been compared.

**Still open from this paragraph, and not claimed:** the stage record carries no per-stage
command/input digest; and the validator-INTERNAL catch-and-continue paths named in this row's
`H-03` finding (`validate_matrix._try_render`, `_seed_renders`) are untouched. §10's two were
removed under `H-01`; the remainder belong to step 2 and `H-05`.

**Make grading local and deterministic — LANDED at `9fbcfdf9`.** `tests/hermetic_db.py` binds
`backend.app.database` to a throwaway SQLite file at the one seam every caller passes through
(`get_engine`'s cached `_engine`/`_SessionFactory`), so FastAPI's `get_db` and every direct
`SessionLocal()` are covered without a per-route override; the file is deleted on exit, so no
learner survives. Inside the block every outbound non-loopback socket raises
`HermeticNetworkError` by name, which turns a future network dependency into a loud named failure
rather than a gate that sometimes passes.

§10 now runs four directions per sample against all three production grader entry points, each
under its own assertion: ACCEPT (`grading_contract_10` / `grading_contract_floor_10`), REFUSE a
known-wrong AND a malformed submission (`grading_refusal_10`), ACCEPT an equivalent rendering
(`grading_equivalence_10`), and OBLIGATION — every `(node, seed)` executes or fails BY NAME
(`grading_obligation_10`), replacing the two `except: continue` paths. `grading_hermetic_10`
reports any outbound connection from the graded path. An always-false grader
(`grader_rejects_correct_answer`, and now `grader_rejects_correct_answer_tree_wide` on the floor
path) and an always-true grader (`grader_accepts_wrong_answer`) each have a detected mutation, as
do the malformed-boolean coercion, the dropped key normalisation, an unexecutable obligation, and
an outbound connection.

**Three real defects were fixed at their root to reach a zero baseline** (Scaling Mandate 5), each
of them a shared-default or a duplicated-comparison bug of the kind §10 exists for:
`Attempt.selected_answer` is `Column(String)` while the ordering/clock/currency contracts submit
lists and dicts (bound raw, dialect-dependent — now serialised at the persistence boundary); all
three graders shared `str(v).lower() in ("true","yes","t","1")`, which has **no failure value**, so
gibberish was graded CORRECT on every False-keyed `true_false` item (now one strict
`services.scoring.parse_bool_answer`); and the MCQ key comparison was hand-written seven times with
only Lab v2 stripping whitespace, so `"  B  "` against a key of `"B"` was refused by portal and Lab
v1 and accepted by Lab v2 on **211 of 256** samples (now one `normalize_option_key`), with Lab v2's
unrecognised-format fallback routed through `answers_match` like the portal's.

**NOT gated, measured and recorded:** decimal rendering. `"73.0"` against a key of `73` is refused
on **122 of 122** whole-number fill-in-blank/cloze samples, by all three graders alike — a shared
strictness, not a disagreement. Whether a MATATAG whole-number blank admits a decimal form is a
curriculum ruling (Protocol 5), so it is named in the contract row, the validator docstring and the
evidence log rather than quietly gated in either direction.

Still OPEN from this paragraph: breadth. §10 runs three seeds per node, not the step 0B obligation
manifest, and `_emit_wrong` derives ONE perturbation of the key rather than searching adversarially
— a grader that accepts a *differently* wrong answer is not caught. Both are named limitations in
the validator docstring; the first is `H-04`'s, the second is `H-02`'s.

Strengthen the current Phase 1 modules against that manifest:

- DNA checks exercise every declared grade and profile, parse multi-digit grades, use exact typed
  comparisons, and treat invalid distractors as failures. Feasibility exclusions come from the
  same production gate and are proved in both directions.
- Compatibility checks cover KG→registry and registry→KG, every used and unused compatibility
  declaration, actual prerequisite edges, true reverse refusal, and behavioral Lab/student-portal
  equivalence. Existing reachability/dangling floors are driven to zero or justified by an owner
  ruling before production.
- Vocabulary and concept checks run every applicable DNA and final formatter output. Import or
  provenance loss fails. The vocabulary universe comes from the whole ordered KG; current-node
  introductions are allowed, later introductions are refused, and secondary DNA mappings receive
  the same audit.
- Interest checks run every applicable node/DNA and supported theme, prove that the theme reached
  learner-visible context, and compare mathematical invariants on the final problem. A missing or
  ignored theme is a failure rather than vacuous invariance.
- Language/options checks classify every produced domain as checked or unproved. Count/noun/verb
  agreement covers text and visual labels. Choice validation includes displayed identity, exact
  semantic equivalence, and exactly one answer satisfying the requested representation.
- Render checks validate conditional as well as unconditional component keys, then execute every
  component headlessly per step 5A. Grade checks consume the same rendered answer contract.
  Payload-only inspection remains a fast diagnostic and does not stand in for an executed render.

Update each affected contract row and validator limitation with the enforcing change. Before the
content queue is edited, run every new or strengthened check against a clean control and a planted
violation that reaches the production entry point. M1 cannot pass while a content-correctness
assertion remains in `UNPROVEN_ASSERTIONS`.

### 0B. Build and budget the student-path obligation manifest

First enumerate without generating. Derive only combinations reachable for each node through the
production registries and gates; do not multiply every node by every DNA, formatter, or interest
when production cannot select that pairing. The report
`validation_reports/phase2_hardening/obligation_budget.json` records counts by node, DNA,
formatter, discrete profile, continuous boundary/equivalence class, experience, theme/context
family, renderer, and response mode. It also names rejected combinations and the production rule
that makes each unreachable.

**The 4,325 figure this section used to quote is NOT REPRODUCIBLE and has been superseded**
(2026-09-12, `ade21efb`). The probe that produced "4,325 allowed obligations across 463
node/DNA/formatter pairs" is not on disk, and no candidate model recovers either number —
measured across four: `COMPATIBILITY` scope gives 474 pairs with 3,063 summed / 5,238 crossed;
advertised scope gives 459 with 2,950 / 5,060. A count nobody can re-derive is a number, not
evidence, which is exactly what this step's own "two independent derivations agree" acceptance
check exists to catch.

`tests/obligation_manifest.py` now states its model explicitly and derives the count by two
different traversals of the production tables; §11 (`validate_obligations`) fails if they
disagree. Its first result, 5,060, was still wrong: executing 1,000 representative entries
produced 152 production refusals and traced them to `_reachable_values` passing `node_id` to
`is_variant_available_at`, whose first argument is the DNA concept. Every production caller
passes the DNA. **Superseded 2026-09-16 by 455 pairs / 4,269 base / 461,052 finite — production removed four incompatible `peso_money_build` routes. The figures in this paragraph are the 2026-09-14 derivation, kept for the reasoning; use the state table for current counts.** Corrected and agreeing at the time: 459 (node, DNA, formatter) pairs, 4,293 base
obligations, 18,906 continuous class crossings.** Crossing 27 interest request paths and four
experience wrappers yields 463,644 finite obligations. Five seeds per obligation means
2,318,220 represented executions, reduced to 579,555 generator/formatter calls by caching only
the common result immediately before the four production experience wrappers. Execute that volume
in the Python/backend harness, where problems can be generated and checked without browser startup,
DOM work, screenshots, or network round trips. Continuous/context/experience crossings in the
completed manifest can only increase that count. Do not multiply the same corpus through the
frontend. The frontend layer has a different equivalence relation, defined in step 5A: component ×
payload class, not node × formatter × variant — a component's behaviour is a function of its
params, not of which competency produced them.

The executor and benchmark now live in `tests/obligation_executor.py`. Measured 2026-09-14 on
the four-worker reference configuration: 1,000 cache keys / 4,000 represented executions,
17.136 seconds, median 6.993 ms, p95 32.068 ms, 112,369,664-byte peak RSS, zero failures.
That projects 2.759 hours for the release and six 27.588-minute modulo shards. The artifact is
digest-bound at `validation_reports/phase2_hardening/obligation_benchmark.json`.

Record median and
p95 time, memory, projected serial/parallel runtime, shard count, and cache keys. Initial
operational targets on the documented four-core reference runner are at most 30 minutes for the
pull-request tier, at most 30 minutes per release shard, and at most four hours wall time for all
release shards. Exceeding a target triggers caching, sharding, or generator optimization; it never
drops a required obligation or substitutes pairwise sampling for an exhaustive finite contract.

The pull-request backend tier runs every explicitly identified changed obligation plus fixed
cross-family sentinels and reports that it is partial. The release backend tier executes the complete manifest with the
required 5–10 deterministic seeds per obligation. It enumerates the Cartesian product of reachable
finite variants. Continuous domains declare curriculum-derived boundary and equivalence classes,
and those representatives cross the applicable finite dimensions.
Unpartitioned infinite behavior stays explicitly unproven. Each obligation is executed or rejected
by the production route for a named contradiction; candidate filtering, acceptance budgets, and
random misses cannot turn an obligation into a pass.

Acceptance for `H-04`: enumeration is deterministic; two independent derivations agree on the
reachable count; deletion of a route, profile, boundary class, context family, or response mode is
caught by name; every release shard is complete and non-overlapping; their union equals the
manifest; and the complete measured run meets the budget or has an approved optimization plan
before content repair proceeds.

### 1. Define the merged evidence record and lossless filing path

Implement a versioned judgment record with the following structure. Field names below are
the planned schema; none is an additional pedagogical facet.

| Field | Meaning and planned enforcement |
|---|---|
| `schema_version`, `node_id` | Explicit supported version and exact registered node |
| `competency_snapshot`, `requirements_snapshot` | Exact competency, grade/quarter context, and current requirement IDs/clauses; compare to live ground truth |
| `packet_digest`, `sampling_version` | Bind review to the actual delivered packet and sampling policy |
| `samples_reviewed` | Complete canonical reviewer-visible content, with replayable sample identities |
| `sample_assessments` | Per-sample checks for mathematical validity, contextual/logical validity, ambiguity, and learner-facing clarity; every delivered sample receives an explicit verdict and reasoning |
| `clause_evidence` | Exactly one entry for every required ID, without unknown or duplicate entries |
| Each clause entry | PASS/CONCERN/FAIL, reasoning, supporting `sample_ids`, reviewer and dispatch attribution |
| `findings` | The existing six verdicts/rationales; the two coverage/fulfillment facets reference the clause entries |
| `overall` | PASS only when all six facets and all required clause verdicts are PASS |
| Dispatch provenance | Delivered-packet digest, reviewer identity, date, blind-review declaration, and exact returned response reference |

A PASS clause cites at least one sample in the delivered packet that the independent reviewer
judges to exhibit it. A seed existing somewhere in the node is insufficient. A requirement
with several named subcases has evidence for those subcases, or receives CONCERN/FAIL. Do not
permit “unknown,” missing data, or an unobserved requirement to become PASS by default.

Before clause verdicts are accepted, the reviewer also checks that `requirements_snapshot`
losslessly decomposes the complete MATATAG competency. This is a schema prerequisite within
`competency_fulfillment`, not a seventh facet. A missing verb, object, range, representation,
subcase, or construction/recognition distinction makes the packet unadjudicable and blocks PASS.
Prove omission, duplication, altered wording, and unknown-clause paths against the full original
competency text; otherwise a perfect review of an incomplete declaration can still certify less
than the curriculum requires.

Every reviewed sample receives a contextual/logical-validity verdict within
`competency_alignment` and `cognitive_capacity`. The reviewer checks that entities can
reasonably participate in the stated action; objects fit their container or location; units and
attributes belong to the object; quantities and state transitions agree; pronouns and referents
are unambiguous; cause precedes and supports the result; and the situation is familiar enough
that implausibility does not distract from the intended mathematics. For example, “Mary put two
fruit bowls in her wallet and took one fruit bowl out” fails even if the subtraction and keyed
answer are correct. One invalid sample makes the node review non-PASS until the shared cause is
fixed and affected evidence is renewed.

Validate clause reasoning individually for presence, provenance, and template reuse; top-level
rationales do not stand in for clause reasoning. Preserve the old clause-level skeleton
threshold and provenance behaviors. Separate literal citations from hypothetical remediation
text so quote checks do not misclassify a proposed future example as observed evidence.

Extend `tests/judgment_batches.py` and implement a merged filing helper under `tests/`.
The helper joins reviewer responses to opaque packet item IDs, copies the exact delivered
samples, rejects missing/duplicate/foreign responses, and never authors or upgrades a verdict.
Retain the old filing helper's checks before retiring it.

Preserve both existing review-capacity protections: at most 25 nodes per reviewer identity
and at most 25 clause verdicts per blind dispatch. Plan batches by both limits. A future node
with more than 25 clauses uses several attributed dispatches and one consolidated node record;
it does not gain a larger exemption. The final node review references the complete clause
set. One programme does not promise exactly one dispatch regardless of content size.

Keep generator authors and independent reviewers separate. Reviewers receive the exact
competency, grade/quarter context, clauses, and rendered evidence; no generator source,
provider claims, previous verdicts, or defect-finding prompts. Preserve opaque mapping for
clause review. Independence remains a process property that identities alone cannot prove;
retain dispatch receipts and document that limitation.

Qualify the review process with a hidden calibration set containing known clean examples and
planted pedagogical defects, including mathematically correct but contextually impossible
stories. A reviewer/dispatcher identifies the defect class and cites the
right evidence before live verdicts are admissible. New capability types, construction tasks,
and high-risk interactive items receive two independent reviews with adjudication on
disagreement. Bind dispatch receipts and raw returned responses to packet and response digests;
self-declared reviewer names or blindness flags alone do not establish custody or independence.

### 2. Unify rendering, sample coverage, and freshness before retiring packets

Use one canonical sample renderer for packet construction, filing checks, and freshness,
explicitly on the student serving path. Reuse `_stratified_seeds` as the starting coverage
algorithm, not as a claim of exhaustive semantic coverage.

Make a sample's replay identity explicit: node, seed, requested difficulty profile/variant,
formatter constraints, experience, and serving mode. Record effective output choices too.
Existing reserved seed ranges can be decoded for legacy replay; new records do not depend
on seed arithmetic alone to describe a requested profile. Do not force unreachable variants
and then count them as capabilities students can receive.

Canonical content includes stem, resolved answer value, options, hint, cloze template,
visual type and full visual payload, and relevant response/interaction configuration.
Preserve False/0/missing distinctions and existing answer-slot equivalence tests. Pure option
reordering is equivalent only where presentation order is not part of the task; an ordered
or position-referenced task retains its observable order. No truncated visual excerpts as
the stored evidence of record.

For visual/interactive competency claims, reviewers receive a **textual description of what is
actually drawn**, browser-free. Today `_render_sample` reduces every sample to `seed`, `formatter`,
`question_text`, `correct_answer`, `options`, `hint`, `cloze_text` — **no visual fields at all**.
That is this document's own "judgment omits visual fields" and "corrupt recorded visual fields
produce no freshness error" rows, and the direct cause of `comprehensive_coverage` being scored PASS
twice on a number line that drew nothing: on a text-only surface, a stem *saying* "equal jumps" is
indistinguishable from a picture that draws them. A payload naming a drawing tool does not
demonstrate that a pupil can draw with it. Four constraints, in order of importance:

1. **Derive the description from the RENDERED OUTPUT, never from the payload.** `jump_count` and
   `jump_size` are read inside a branch and §9 enforces unconditional keys only, so a payload can
   carry its jumps while the component's guard fails and draws none. A payload-derived description
   would report "3 equal jumps of 5"; a render-derived one reports "no jump marks drawn". Describing
   the payload would rebuild the exact illusion this closes, and would be a second model free to
   drift from the component.
2. **One renderer, two consumers.** Parse the description from the step 5A static render, so packet
   construction, filing checks and freshness all read the same artifact rather than a third path.
3. **Emit countable structure, not only prose** — element counts, grid dimensions, tick counts,
   distinct labels and colours, group sizes. "A 4×5 grid of 20 unit squares, 12 shaded" is
   judgeable; "a grid of squares" is not. This is what makes `scale_appropriateness`'s visual-density
   subcriterion answerable at all.
4. **The describer is itself a check and carries its own mutation.** Plant a drawn element the
   description omits and confirm it is caught. An unproven describer feeding Phase 2 is worse than
   none, because it manufactures reviewer confidence.

Bind visual evidence to its sample and renderer inputs/version; relevant frontend changes invalidate
it even if backend text stays identical. **Named limit, recorded in the packet docstring, the
contract row and the reviewer guidance:** a textual description cannot carry crowding, overlap,
colour contrast, or real touch-target size. Those are answerable only to the extent constraint 3
quantifies them, and a clean description is never evidence of a clean layout.

Freshness checks compare the complete reviewed content, current competency/requirements,
sampling policy, and required sample identities. Additional historical samples cannot replace
a newly required sample. Missing visual or option data is unadjudicable evidence, not absence
of drift. A changed requirement cannot inherit its old PASS under an unchanged ID.

Audit `_stratified_seeds`, `_seed_renders`, `_try_render`, and their callers for the existing
catch-and-skip paths. Replace silent candidate loss with named reproducible failures. Derive
coverage obligations from the current allowed formats, discrete variants, and relevant numeric
boundaries; record obligations, attempted seeds, and gaps. Fixed budgets can bound work but
cannot silently turn unobserved obligations into completed coverage. Finite sampling does not
prove universal correctness; state its domain and limits in the docstring, contract, and log.

**Fix the sample allocation before step 7 dispatches anything.** A review campaign run on today's
allocation structurally cannot see cases the reviewer is being asked to judge. Each node currently
gets at most 19 samples in four **disjoint** groups — 5 base seeds with nothing pinned, ≤5
format-stratified, ≤3 max-difficulty with every continuous axis at 1.0 at once, ≤6 variant-coverage
with one discrete variant pinned. Formatter coverage is genuinely stratified and was designed; the
other dimensions were not. Measured 2026-09-12:

| Gap | Measurement | Fix |
|---|---|---|
| **Interest/theme has zero allocation** — the dimension that generates the *story*, and therefore drives both contextual coherence and language appropriateness | `interest` appears **0 times** in `judgment_packets.py`, although `pipeline.run()` already accepts `student_interest` | Pin 3 interest buckets per node: a themed interest, a contrasting theme, the neutral default. **One parameter.** |
| **30% of declared variants are permanently unreviewable** | 975 candidate `(variant, value)` pairs across 151 nodes against a cap of 6; **68 nodes exceed it**, leaving **292 pairs no packet can ever contain**. §7's census floor counts *candidates*, not coverage, so it cannot notice | Remove the cap so all 975 are reachable (+292 samples) |
| **Continuous difficulty has two points, not a range** | the auto-path default and all-axes-at-1.0; never one axis at a time, so "which axis made this too hard" is unobservable | Add a mid point; make max per-axis |
| **`experience` is never varied** | `run()` accepts it; the packet builder never passes it | Cover the reachable experiences |

That yields roughly 28 samples per node, about 4,200 tree-wide. **Named limit:** the groups remain
marginal, not crossed — a visual formatter at max difficulty with a pinned variant is still only
sampled by chance. State that in the sampling docstring, the contract row and the evidence log
rather than letting the packet imply joint coverage it does not have.

Prove the seed-set freshness gate first where its baseline is clean. For other new evidence
checks, use isolated valid control corpora and planted violations through the real production
entry points before activating them on legacy records. Synthetic fixtures stay under tests;
they are never filed as genuine reviews. After activation, production migration debt remains
a loud Phase 2 failure. An already-red rollup is not evidence that a new mutation was detected.

### 3. Finish the landed §1J/§1K bounded lints

`validate_language.py`/§1J and `validate_options.py`/§1K are **landed at `94e95347`** with their
`run_all` and `CHECK_PHASE` registration, contract rows, and detected mutations. Re-measured on the
committed tree: §1J 0 findings over 9,060 student-path samples; §1K 0 findings over 6,752
option-bearing samples of 9,060. Nothing here needs reviewing or landing again; what remains is
only the declared bounded extensions below. Preserve their declared limitations rather than treating their current zero
finding counts as complete language or semantic coverage. Keep mechanical per-clause provision
in Phase 1; declarations/reachability do not certify semantic fulfillment.

For agreement, start with explicit count/noun constructions and shared inflection logic used
by generators. Validate actual rendered student text, including nested problem statements;
use renderer context to distinguish an intentionally quoted erroneous statement from an
accidental grammatical defect. Cover singular/plural, irregular and invariant nouns, units,
and valid expressions such as “1 less” with positive and negative controls. Unknown linguistic
constructions are a documented coverage limit, not silently classified as correct grammar.

For options, distinguish identical displayed choices, semantic equivalence, and ambiguity
under the question's requested representation. Use exact typed numeric normalization where
applicable; avoid floating-point equality and unrestricted symbolic guesses. A task asking
for a particular representation can legitimately offer equal-valued representations, but
still fails on indistinguishable choices or multiple answers satisfying that request. No
blanket representation-task exclusion. Unsupported equivalence domains remain explicitly
unproven and require judgment evidence; future formatter/domain registrations declare support
or a named limitation rather than silently bypassing the check.

For each existing lint, define its domain and valid counterexamples; add controls for every
claimed branch; fix every occurrence of a shared root cause; and keep the zero-finding gate
with current detected mutations. Do not certify an extension by planting a defect whose
expected failure already appears in its control run. These remain bounded lints rather than
complete machine tests of age-appropriate language or common sense. Vocabulary, concept
gating, cognitive load, exact LC mapping, and full narrative plausibility retain their
existing checks and Phase 2 review.

### 3A. Build contextual logic as a separately staged capability

Treat contextual logic as its own project and reserve planned contract reference §1L. The
enforcing commit adds §1L together to `CONTRACT_CHECKS`, `CHECK_PHASE`,
`docs/pgen_contract.md`, `docs/testing_pipeline.md`, its assertion inventory, controls,
and detected mutations. No §1L contract row is added while the live baseline is red.

Start with a nonbinding inventory of every context source, template/spine, and slot use. The
interest bank alone currently has 26 themes and 663 role entries (552 distinct strings) across
actors, objects, places, `item1`, and `item2`; it is not a one-session lint migration. Produce
`context_semantics_inventory.json` with each source location, live combination count, proposed
semantic role, ambiguity requiring human ruling, and migration status.

Define reusable typed roles and affordances: actor, countable object, substance, container,
location, action, measurable attribute, unit, and state transition. A template declares the
roles and relationships it requires. Prefer small composable declarations near the context
source over a blacklist of absurd sentences. Annotate and validate one closed context family
against isolated controls first, then expand family by family. Before §1L activation, every
current source and reachable template/role combination is mapped or fails the migration
inventory by name; there is no grandfathered “unknown means pass” path.

The eventual validator checks rendered combinations for plausible containment/capacity,
object/action compatibility, attribute/unit compatibility, consistent before/action/after
quantities, and declared causal/reference relationships. Prove it through the production
renderer with a planted “two fruit bowls in a wallet, take one out” violation, valid fruit/basket
and coins/wallet controls, and incompatible action, unit, and state-transition mutations.

Acceptance for §1L: inventory has zero unmapped live sources; clean isolated controls pass;
each declared violation is detected by name; the full live baseline has zero findings before
the contract row activates; mutation proof is current; and Phase 2 packets cover every context
family. Subtle common-sense, cultural, and narrative coherence remains mandatory per-sample
judgment rather than being silently inferred from §1L.

### 3B. Generalize the clause→payload rule table

`tests/unit/test_media_the_competency_names.py` already asks the question that neither §9 nor §1G
can: does the picture depict **the thing the clause names**? It pins that the number line draws its
jumps and that `emoji_pictorial` draws the operation it is keyed to — and it lives in a unit test
precisely because the component reads `jump_count`/`jump_size` inside a branch, so the AST classes
them conditional and §9 enforces unconditional keys only.

It is a Scaling Mandate 4 stopgap: a hand-written two-node list. Generalize it into a declared rule
table, one assertion per clause family, anchored on §6's existing 776 `(node, requirement)` pairs —
"clause names equal jumps" → the payload carries `jump_count`/`jump_size` and their product equals
the keyed answer; "clause names a pictograph" → the payload carries the pictograph structure;
"the item draws countable objects" → those objects come from the problem's interest set or the
neutral defaults. Build **family by family, each activated at a measured zero** with its own control
and planted violation: a wrong assertion here is a wrong gate. Retire the two hand-written node pins
once their clauses are covered. Each rule cites the MATATAG clause it derives from and is ground
truth thereafter, editable only under AGENTS.md Protocol 5 with node, source and reason recorded.

This moves §6F's "judge the drawn artifact against the clause" — deferred under D-1 — out of agent
attestation for its **declared-feature** half. §6F keeps the judgment half.

**Its first expected finding already exists.** `fmt_emoji_pictorial.py:134` selects the emoji as
`rng.choice(_ALL_EMOJIS)` from a hardcoded 40-emoji table and **never reads interest context** —
`ctx` is consulted only for `values`, `dna_concept`, `correct_answer`, `node_id`, `seed` — while
`data/interest_bank.json` carries a per-interest `emoji` field. A pupil whose interest is `ppop`
(🎤) is shown a random 🌮. The text layer is interest-aware and the visual layer is interest-blind.
§4 `validate_interest` misses it: that is exactly the "missing or ignored theme is vacuous
invariance" hole `H-05` names. Per Scaling Mandate 5, fix the formatter first, then activate the
rule at a measured zero — do not activate the gate against a red baseline.

### 4. Make mutation coverage depend on executed evidence

The core design is **landed at `94e95347`** in `mutation_proof.py`, `tests/mutation_harness.py`,
`tests/isolated_corpus.py`, and `validate_coverage.py`. Verified on the committed revision: 79
detected, Phase-1-admissible records under a single input digest, and the proof consumer reports
zero errors, zero stale, 68/107 assertions proven BY EXECUTION. Retain the rule that
`validate_coverage.proven_assertions()` consumes validated results rather than `Mutation.asserts`
declarations. Mutation executions remain serialized. What remains of this step is the hardening
below, not the core mechanism.

The proof record includes schema version, mutation name/definition digest, asserted labels,
expected and observed markers, baseline and planted exit statuses, commands, node/seed/sample
identity, fixture manifest, environment/dependency fingerprint, and source/input digest. Bind
it to actual working-tree bytes, including uncommitted/new relevant files, not only git HEAD.
Include review/attestation fixture inputs when a tested check consumes them. Migrate all
custody mutations onto isolated deterministic review corpora, rendered through the production
pipeline and validated through the real entry points. Thus the proof bundle consumed in
Phase 1 never depends on genuine agent-authored review files. Live-corpus integration checks
remain Phase 2 work. Exclude only explicitly identified output files from fingerprints;
do not broadly exclude `validation_reports/` and accidentally omit consumed fixture inputs.

Before landing, correct `mutation_proof.py`'s stale phase-boundary docstring: it still describes
24 of 76 mutations touching genuine review corpora and being inadmissible, while
`tests/isolated_corpus.py` has moved those plants and all 79 current records are admissible.
Re-audit every named limitation against behavior whenever its implementation changes.

Reject missing, partial, stale, malformed, interrupted, survived, or unrelated-crash evidence.
Require the claimed failure absent in the baseline and present after the planted violation
reaches the real code path. Record the matching diagnostic, not merely the first unrelated
failure line. Publish completed proof results atomically only after mutation restoration and
input-digest verification. Check file restoration and preserve normal matrix reports.

Avoid recursive proof generation: `run_all` consumes completed proofs; it does not invoke the
mutation runner. Refactor mutations that use broad `run_all` wrappers to exercise their actual
production assertion entry points directly. Test the proof consumer itself with isolated proof
fixtures and controlled fingerprint inputs, then include those executions in the final proof
bundle. No public bypass flag that makes ordinary coverage validation accept stale proofs.

Test deletion of a result, changed sources/fixtures, changed mutation definitions, wrong
failure labels, dirty-tree edits, and interrupted writes. Preserve coverage inventory checks
and the shrink-only unproven allowlist. Existing allowlisted content-correctness gates remain
blockers until proved; do not reclassify new failures as “known unproven” to finish M1.

The whole-tree input digest intentionally invalidates every proof after a relevant edit. The
current 79-record run totals 716 seconds, with a 125-second slowest mutation. Run the affected
mutation while developing a check, then run the complete table after each coherent integration
checkpoint, at M1 acceptance, after the final M2 content change, and immediately before the
release manifest. Budget 15 minutes on the measured host for each full re-proof; if it exceeds
that target, record the measured time and optimize the runner rather than accepting stale proof.

### 5. Re-anchor the phase boundary and cut over without losing findings

Replace the attestation-directory-only probe with a boundary check guarding all agent-authored
review inputs consumed by the merged system. Exercise Phase 1 with those corpora inaccessible
in isolated tests, and detect forbidden reads even when they do not change today's findings.
Retain phase-registration/partition checks. Prove the new boundary by a mutation that actually
reads the merged evidence from a Phase 1 entry point; a missing symbol or dead reader is not
a successful proof. Machine-generated mutation results are Phase 1 inputs, not agent judgments;
Phase 1 can rebuild them from code and isolated test fixtures without a genuine review corpus.

Run old and new validators against controlled equivalent evidence during migration. Map every
old assertion, relevant unit test, and mutation to its surviving behavior before deleting the
old entry point. Preserve all old failure obligations, including per-clause seed provenance,
template detection, batch limits, and all freshness branches; allow additional honest failures.

Old records remain immutable historical evidence. Versioned new reviews live within the single
`validation_reports/judgment/` programme. Derive active evidence from actual filed records,
not a self-declared `supersedes` string. A newer malformed/non-PASS submission cannot expose
an older PASS as a silent fallback. Archival records do not become independently current merely
because they remain on disk. Missing new-schema reviews are reported explicitly.

Validate the migration inventory against current requirements and new evidence in Phase 2.
An old unresolved row closes only with current independent PASS evidence for that requirement
or an existing authorized ground-truth ruling. Copying an old negative verdict into a queue
is acceptable; presenting it as a new blind judgment is not. Missing legacy evidence is debt,
not permission to drop a row. Keep the reconciliation check until the entire queue is closed.

At cutover, consolidate runtime judgment enforcement into `validate_judgment.py`; retire the
attestation-only runtime, packet and filing helpers once their replacements pass. Update
`run_all.py`, `_manifest.py`, imports, assertion inventories, docstrings, and caller tests.
Port existing behavioral tests instead of reducing `CENSUS_FLOORS`; do not pad the count with
tests that merely mirror implementation. Query Graphify and search the tree for all retired
symbols, distinguishing archival citations from dangling executable callers.

Update the contract, judgment guide/schema example, and owner sequencing record together
with enforcing code. Record the accepted consolidation as superseding D-1's separate
re-attestation workflow, retaining its principle of reviewing stable content. Preserve D-2's
root-cause approach. Do not alter curriculum rulings R-1 through R-5.

### 5A. Close H-08 in Phase 1, without a browser

**Owner ruling 2026-09-12: a production-path browser gate is not feasible and is not built.**
Delete `frontend/run_servers_and_test.js` rather than repairing it — `require` in an ESM package,
Puppeteer absent from `package.json` and `node_modules`, bare `python` unavailable on this host,
Vite development mode, and no assertions. Remove `npm run test:e2e` from step 8's command block.

H-08's real content is three questions, and all three are programmatic. §9 already answers the
first and is already Phase 1 (`_manifest.CHECK_PHASE["§9"] == 1`), so nothing here moves a
frontend check *into* Phase 2 — it moves the rest of them *into* Phase 1 beside it.

| | Question | Mechanism |
|---|---|---|
| a | Does the payload carry every key the component reads? | §9 today — keys from the component AST via `tests/frontend/extract_visual_contract.mjs` |
| b | Does the component execute on that payload without throwing or drawing an empty box? | **New.** Headless static render |
| c | Does the render faithfully show what the payload declares? | **New.** Same static render, richer assertions |

**Static render.** The 22 components in `frontend/src/components/VisualSkeletons.jsx` are plain
functions of `({ params, onAnswer, disabled })` importing only `react` and `lucide-react`; every
`window.` reference sits inside a `useEffect`, which does not run under server rendering. Render
each with `react-dom/server`'s `renderToStaticMarkup` under Node, fed the student-path payloads §9
already builds. Assert no throw, and that output is not degenerate for features the payload
declares — a number line carrying `jump_count`/`jump_size` that emits zero jump marks is the
regression case, and is invisible to §9 because the component reads those keys inside a branch and
the AST therefore classes them conditional. §9 already shells out to `node`, so this crosses no new
dependency boundary.

**Component behaviour and edge cases.** Unit is *component × payload class*, not LC: behaviour is a
function of params, not of which competency produced them. 22 components × roughly eight classes
(empty, one element, typical, boundary/max, disabled/read-only, correct-answer round trip, wrong
answer, malformed) ≈ 180 tests running in seconds under `vitest` + `jsdom` +
`@testing-library/react` (three dev dependencies; `vite` is already present). Do **not** sweep the
obligation manifest through the DOM: the backend already owns that corpus per step 0B, and 20 of
the 22 components are driven purely by `onClick`/`onChange`, so payload breadth adds no frontend
path. This closes one seam nothing covers today — the value a component *emits* through `onAnswer`
for the correct selection must equal the keyed answer and be graded CORRECT by
`services.scoring.answers_match`. §10 tests graders against the key and §9 tests payloads against
the component's key list; the emitted value is untested by both.

**Registration — all of this is Phase 1, and must be registered as such.** The new checks take
their own §-refs (§1J/§1K are taken), and the enforcing commit adds each to `CONTRACT_CHECKS`,
`_manifest.CHECK_PHASE` with value **1**, `docs/pgen_contract.md`, `docs/testing_pipeline.md`,
its module `ASSERTIONS` inventory, its controls, and its detected mutations — together, per
Protocol 7. The phase seam is decidable and these are on the Phase 1 side of it: none of them
reads `validation_reports/judgment/` or `validation_reports/attestation/`, so all run on a fresh
clone with no agent-authored artifact. `check_phase_registry_8` will fail the build if a ref is
added without a phase, so this is enforced rather than remembered.

Frontend results reach `run_all` as a **consumed artifact**, on the `mutation_proof.py` pattern:
the suite writes a machine-readable result bound to the input digest, and `run_all` verifies and
consumes it. A gate that regenerates its own evidence is not a gate, and this keeps `run_all`
Python-only at runtime.

**Named blind spot, recorded in the contract row and the validator docstring:** `jsdom` has no
layout engine, so `getBoundingClientRect()` returns zeros and the `clientX → value` arithmetic in
`NumberLineInteractive` and `BarChartInteractive` degenerates. Their `onClick`/`onChange` paths are
tested; pointer-drag geometry on those two components stays **unproven**, and is not described
otherwise. `@dnd-kit` is confined to `App.jsx` and `PracticeView.jsx`; no visual skeleton uses
drag-and-drop. The durable fix is to give every visual a non-pointer input path — an accessibility
improvement that also removes the blind spot — not to reintroduce a browser.

Acceptance for H-08: every registered component appears in the static-render coverage artifact with
a real student-path payload; planted defects (a thrown render, a dropped conditional key, a
degenerate visual, an `onAnswer` value disagreeing with the key) are each detected **by name**; the
emitted-value round trip runs for every component with an `onAnswer`; the artifact is bound to the
input digest and rejected when stale; and no test depends on an external database, a development
server, an arbitrary sleep, or a globally installed interpreter.

### M1 acceptance

- Phase 1 exits 0; all new lints are at zero findings; no increased allowances or lower census floors.
- Phase 1 completes with network disabled and an empty external database configuration; every
  scheduled stage appears in the ledger and every obligation is executed or fails by name.
- All new, migrated, and existing content-correctness guards have named detected mutations on
  the current inputs, with valid controls and completed machine-readable proof evidence.
- No content, coverage, render, grade, or evidence result is warning-only, silently skipped,
  tolerated by a numeric floor, or classified as checked when its semantic domain is unsupported.
- **§1L (step 3A) is NOT an M1 gate.** It is a separately staged capability; M1 requires only that
  its nonbinding `context_semantics_inventory.json` exists with zero unmapped live sources recorded,
  and that no §1L contract row has been added against a red baseline. Whichever context families are
  annotated by then pass their isolated controls and detect their planted containment, action, unit
  and state-transition violations through the rendered student path; families not yet annotated are
  named as unproved, not assumed clean.
- Each clause→payload family activated under step 3B has zero findings, cites the MATATAG clause it
  derives from, and detects its planted violation. The interest-blind emoji formatter is fixed
  before its family activates, so the gate is proved at a measured zero rather than against a red
  baseline.
- `_stratified_seeds` covers every declared `(variant, value)` pair with no per-node cap, pins
  interest explicitly, and varies difficulty across more than two points — measured, not asserted.
  Joint crossing remains uncovered and is named as a limit rather than implied.
- The Phase 1 frontend checks meet step 5A acceptance and publish complete component coverage;
  pointer-drag geometry on the two pointer components is recorded as an unproven blind spot rather
  than described as covered.
- Current requirements and all legacy unresolved findings reconcile without omissions.
- No seventh facet, no second active attestation programme, no vacuous phase-boundary check.
- The two known semantic examples remain regression fixtures: `mat_g2_mg_q4_2/hours_in_a_day`
  and `mat_g3_mg_q1_6/draw_segment_of_given_length`. Preserve their defective packets and exact
  seeds with provenance. Independent review establishes their semantic failure; validator
  mutations establish enforcement of missing/non-PASS clause evidence. Also test corrected
  positive controls; do not require repaired live nodes to fail forever.
- Full `run_all` is executed and its remaining content/re-review failures reported explicitly.
  Those failures are expected debt at M1, never described as a completed pg pipeline.

## M2 — Resolve the content and earn current reviews

### 6. Fix all content by root cause, including required capabilities

Group the consolidated findings by shared DNA, generator, formatter, adapter, packet, and
frontend cause. For each group, query affected callers and enumerate all affected nodes,
then verify the exact MATATAG clause and cumulative vocabulary/concept boundary for each LC.
Reproduce the defect on explicit seeds and profiles before editing.

Build missing variants, formatters, drawing/interaction surfaces, or other capabilities when
the written competency requires them. A recognition MCQ is not sufficient evidence for a
construction verb. Carry required behavior through backend output, compatibility, student
routing, frontend rendering/input, and answer evaluation; inspect actual student interaction.
Keep the Lab's diagnostic behavior separate from evidence of student-path availability.

Honor existing R-1 through R-5 decisions. Before the affected content queue is cleared, close
the currently documented enforcement gaps for R-3's scoped visual-rate requirement and R-4's
unbiased allowed-combination selection with named mutations, using step 3's control-first,
zero-baseline activation procedure. Derive routing checks from actual allowed
combinations and sampling logic; measure fixed-seed rendered outcomes as corroboration, not
an arbitrary “close enough” replacement for the owner's numeric rule. A rule scoped by the
owner to one LC stays scoped there through explicit policy data; it is not a node-specific
exception invented to pass a test. Do not equate independently uniform choices with uniform
choice over allowed joint combinations without demonstrating the equivalence.

Ratchet the existing capability finding allowance to zero as the missing required artifacts
are built. Do not unregister a required capability to remove a contradiction. Generator-fix
work leaves validators and the contract read-only; separate harness changes into independently
justified, mutation-proved work, as required by AGENTS.md.

After each coherent cause fix, run affected validators and mutations. Run the full mutation
table after each stable integration batch, as scheduled in step 4, before accepting its proof
bundle. Diagnose any survivor by observing whether its plant reaches the live path; repair the
fixture or gate according to the cause. Recompute affected packets/review debt, including
transitive frontend changes. Cite each served competency clause in the commit and evidence log.
No blanket re-review while shared content is still changing. Batch re-review **per root-cause
group**, not per individual fix: a later fix to shared code invalidates a review already paid for.

**Every confirmed contextual/logical defect becomes permanent.** §1L (step 3A) gates the
relationships its declarations express, and says itself that subtle common-sense, cultural and
narrative coherence stay per-sample judgment. A defect in that remainder is caught **once** unless
it is pinned, and nothing stops it returning when a generator changes — §1J/§1K catch their class
forever; an undeclared contextual defect does not. So each confirmed contextual or logical finding
produces both:

1. a **pinned regression fixture** — the defective packet, exact seed, and provenance; and
2. a **mutation** proving whatever now catches it.

Where the defect falls inside a relationship §1L already models, the fix is a **new declaration in
that context family**, which is how §1L's coverage grows from evidence rather than from guessing
which relationships matter — and which makes step 3A's annotation *aimed* at the families that
actually produce defects instead of exhaustive and hopeful. Where it falls outside, the fixture at
minimum pins node and seed so re-review is targeted rather than blanket, and the class is recorded
as a candidate for a future §1L role. This generalizes the two fixtures named in M1 acceptance
(`mat_g2_mg_q4_2/hours_in_a_day`, `mat_g3_mg_q1_6/draw_segment_of_given_length`) from examples
into a standing rule. It is the mechanism by which review generates gates, and under the Scaling
Mandate it is what stops grades 4–10 inheriting a defect class that was only ever fixed once.

### 7. Review stable content in one programme

After mechanical checks and root-cause fixes settle, build current merged packets for every
registered node. Validate packet completeness before dispatch. Reviewers independently assess
the existing six facets and all clause entries using complete samples and relevant visual/
interaction evidence. Neither the fixer nor a migration script supplies their verdicts.

Size the campaign from the generated packet inventory before dispatch. At today's 776 required
pairs, the 25-clause limit implies at least 32 dispatches for one clean clause round; the
25-node-per-reviewer limit implies at least 7 independent reviewer identities across 151 nodes.
Those are lower bounds: dual review of new/high-risk capabilities and nodes split across
dispatches increase them. Reserve capacity for the initial round plus two corrective rounds,
initially 96 dispatch-equivalents and 21 reviewer-round identity slots, then replace the reserve
with exact counts once the merged packet builder reports clause and dual-review assignments.
Record completed, rejected, expired, and redispatched packets so capacity cannot be inferred
from the number of files.

The latest recorded re-review moved from PASS=14/CONCERN=95/FAIL=42 to
PASS=14/CONCERN=93/FAIL=44. Schedule around the demonstrated likelihood of real corrective work;
do not assume the first merged round will pass or pre-author its replacement verdicts.

The six facets use explicit subcriteria so “pedagogically sound” is assessable without adding
another top-level verdict:

| Existing facet | Required subcriteria in reviewer evidence |
|---|---|
| `competency_fulfillment` | Complete competency decomposition; correct action (identify, solve, explain, draw, construct); mathematical and answer correctness |
| `comprehensive_coverage` | Every named clause, range, representation, and subcase appears in reachable student-path evidence |
| `cognitive_capacity` | Reading load, working-memory steps, abstraction, prerequisite concepts, directions, and contextual familiarity fit the grade and quarter |
| `variant_comprehensiveness` | Variants are meaningful, reachable, distinct, and proportioned without hiding required or rare cases |
| `competency_alignment` | Stem, options, hints, feedback, visuals, interaction, and grading all ask and reward the exact LC; the story's entities, actions, units, containment, causality, and state transitions are mutually coherent |
| `scale_appropriateness` | Quantities, contexts, vocabulary, visual density, touch/keyboard demands, and time-on-task suit the learner |

Across those facets, reviewers explicitly address contextual and logical validity, ambiguity,
the uniqueness of the correct response, distractor misconception quality, hint/feedback
correctness and helpfulness, interaction clarity, and basic accessibility of text and controls.
The reviewer records this for every sample, not only in a node-level summary. A top-level PASS
without subcriterion reasoning and cited samples is incomplete evidence.

File exact returned judgments through the merged filing helper. Resolve FAIL/CONCERN findings
by fixing content and re-reviewing affected nodes; do not edit reviewer reasoning to obtain
PASS. Plan one coordinated review campaign, with as many corrective rounds as actual findings
require. Any later relevant edit invalidates the affected evidence and mutation proofs.

### 8. Final verification and evidence filing

On stable inputs, execute the following commands, preserving exit statuses and full output.
The frontend command becomes available in step 5A. Run them sequentially; use the environment's
asynchronous process sessions for long runs. The mutation command publishes the proof artifact
reviewed in step 4.

```sh
PYTHONPATH=. .venv/bin/python tests/mutation_harness.py
PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all --phase 1
PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all --phase 2
PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all
npm --prefix frontend ci
npm --prefix frontend run lint -- --max-warnings=0
npm --prefix frontend run build
npm --prefix frontend test
```

`npm --prefix frontend test` is the Phase 1 frontend suite from step 5A: static render over every
registered component plus the component × payload-class behaviour tests. Its coverage artifact is
part of this final evidence and is bound to the input digest.

`pytest tests/unit -m slow` is **not** in this sequence — see step 8A. Use targeted unit tests while
implementing individual changes; `run_all` covers the fast unit selection. If a verification step
changes a consumed input, regenerate the affected proof/review evidence and repeat only the checks
invalidated by that change before the final full run.

### 8A. Retire the two `slow` audits as gates, keeping the module

`tests/exhaustive_checklist_auditor.py` is a 1,473-line second copy of rules the harness now owns
from ground truth, and the copy has been the wrong one at least three recorded times: the
scalar-versus-value mismatch behind ~93% false findings, the SoC regex-stem-digit false positives,
and `mat_g1_dp_q3_0` scored CLEAN while serving a BarChart with an empty payload. Its vocabulary
dimension is a hand-written ten-word `FORBIDDEN_WORDS` list applied globally, where §1D reads
per-node `NOT_YET_KNOWN`/`cumulative_vocab` from the knowledge graph — the list is grade-blind and
cannot know `divisor` is forbidden at G2 and correct at G4, so it passes everything at grades 4–10.
That is Scaling Mandate 4 exactly. `validate_render`'s docstring already demotes the auditor:
it pins each advertised formatter and so never exercises the auto-select path students receive.

`test_parallel_audit` asserts only `run_audit(parallel=True) == run_audit(parallel=False)` — it
tests a `ProcessPoolExecutor`, not content, and its five-node sample includes `mat_g1_dp_q3_0`.
Neither test is mutation-proven; `unit_tests` sits in `UNPROVEN_ASSERTIONS`.

Disposition:

1. **Keep the module.** Five fast unit tests import its predicates
   (`test_regrouping_feasibility`, `test_formatter_supports_profile`,
   `test_semantic_leak_carveouts`, `test_strict_scalar_tolerance`), and
   `tests/run_checklist_audit.sh` keeps it available as a diagnostic sweep. Only `run_audit` is
   what the two slow tests drive.
2. **Produce the migration map first**, as step 0 already requires: one row per auditor dimension →
   the § check that owns it today. Delete a dimension only once it has a live owner. A dimension
   with **no** § owner is a real gap to build as a § check, never a reason to keep the auditor as a
   gate.
3. **The one unique dimension is breadth** — the auditor enumerates *pinned* formatter × profile
   combinations where the harness samples the student path. Step 0B's obligation manifest subsumes
   it; record it as folded into H-04 rather than lost.
4. Neither slow test enters the release lane. Both are deleted once their map rows have owners.

Stated as a limit: neither test was executed for this assessment, so their current pass/fail is
unknown. The claim is that their assertions restate rules the harness owns from better sources —
the migration map is what converts that reading into evidence.

Append commands, verbatim outputs, exit codes, checkout/input digests, seeds/profiles, detected
mutation markers, and node/clause evidence references to
[`validation_reports/HARDENING_EVIDENCE.md`](../validation_reports/HARDENING_EVIDENCE.md).
Store reusable audit reports under `validation_reports/phase2_hardening/`, and reusable
fixtures/tools under `tests/`. Record each remaining inherent limitation in its validator
docstring, contract row, and evidence log. No content-correctness guard described as working
without current mutation proof.

**M2 content completion means all of the following, on the same final inputs:** full `run_all` exits 0;
every registered node has complete, current, independent PASS evidence for all six facets and
every requirement; migration has no unresolved required rows; required capability provision
has no residual findings; the complete mutation table is detected with valid proof records;
no new silent skips, weakened checks, or reduced census floors have been introduced. Report
actual runtime and dispatch counts as costs; smaller code or fewer findings alone is not success.

## M3 — out of scope for this plan

**Owner ruling 2026-09-12: release promotion, staging/production separation, canary replay,
operational telemetry, alerting and rollback are cut from this document** and raised separately
once M1 and M2 land. None of them gates content correctness, they depend on infrastructure access
this plan does not assume, and carrying them here made the plan's scope unreadable against its
actual blocker (`H-09` stays open and unaddressed, recorded as such in the status ledger).

Two things from that section are *not* lost, because they are not release concerns:

- **The regression-feedback rule** — "feed reproducible incidents back into a permanent regression
  fixture and mutation where a guard was missing" — is re-homed into **step 6**, where it applies to
  review findings rather than production incidents. It is the single most load-bearing sentence that
  was sitting inside M3.
- **The digest discipline** (a candidate is bound to its exact inputs; rebuilding any input makes a
  different candidate) already exists in the harness as `mutation_proof.INPUT_ROOTS` and is enforced
  by §8. Nothing further is required here.

When M3 is revived, it starts from `H-09`'s row in
`validation_reports/phase2_hardening/hardening_status.json`, not from this section.

## Implementation file map

| Area | Current state and remaining changes |
|---|---|
| `backend/app/practice_gen/validation/judgment_packets.py` | Canonical student-path samples, explicit replay inputs, visual evidence, complete sampling obligations |
| `backend/app/practice_gen/validation/validate_judgment.py` | Merged schema, clause enforcement, expanded freshness/provenance, active-review resolution |
| `tests/judgment_batches.py`; new merged filing helper in `tests/` | Exact delivery, dual batch limits, response joins, immutable filing |
| `backend/app/practice_gen/validation/validate_capability.py` | Keep mechanical requirements/provision; migrate attestation behaviors and boundary enforcement |
| `validation/validate_language.py`, `validate_options.py` | **Landed `94e95347`.** §1J/§1K registered and green; only their declared bounded extensions remain |
| Planned contextual-logic validator and context declarations | Step 3A inventory, typed semantic roles/affordances, §1L registration, zero-baseline activation, and Phase 2 context-family coverage |
| `tests/mutation_harness.py`, `tests/isolated_corpus.py`, `validation/mutation_proof.py`, `validate_coverage.py`, `validation_reports/mutation_proofs/` | **Landed `94e95347`.** Executed-proof mechanism green; `mutation_proof.py`'s docstring still says "24 of the 76 mutations … `phase1_admissible: false`" where all 79 records are now `true` — fix that drift |
| `validation/run_all.py`, `validation/_manifest.py` | Stage registry/ledger, crash isolation, real check registration, phase boundaries, and honest summaries |
| `validation/validate_grade.py` and grader fixtures | Hermetic bidirectional grading over every response contract, without external database state |
| `validation/validate_render.py`; frontend component-contract tooling | Conditional payload enforcement; headless static render over every component; render-derived visual description consumed by the judgment packet |
| `validation/validate_dna.py`, `validate_compat.py`, `validate_vocab.py`, `validate_interest.py`, `validate_matrix.py` | Scale-safe obligation coverage; eliminate representative-only, first-DNA, G1–3, warning-only, and silent-skip paths |
| Existing `tests/unit/test_attestation_freshness.py`, `test_capability_contract.py`, `test_judgment_*` | Port all retained behaviors; add negative controls and new gap coverage |
| `tests/attester_packets.py`, `tests/attester_file.py` | Retire after parity and caller checks; preserve historical attestation files |
| `tests/phase2_migration.py`; `validation_reports/phase2_hardening/requirement_inventory.json`, `assertion_migration.json` | Existing but stale step-0 tooling/reports; review and regenerate after integration |
| Planned `validation_reports/phase2_hardening/hardening_status.json`, `obligation_budget.json`, `context_semantics_inventory.json` | Machine-checkable H-row status, coverage sizing/sharding, and contextual-semantic migration |
| Context entities/templates and DNA/formatters/compatibility/adapter/frontend paths discovered per cause | Typed semantic roles/affordances, curriculum-directed fixes, and required response surfaces |
| `frontend/package.json`; `tests/frontend/` | `vitest` + `jsdom` + `@testing-library/react`; static render and component × payload-class behaviour tests; delete `run_servers_and_test.js`. **No browser runner, no Puppeteer, no `test:e2e`** |
| `tests/exhaustive_checklist_auditor.py`; `tests/unit/test_checklist_audit.py`, `test_parallel_audit.py` | Keep the module (five fast tests import its predicates); retire both `run_audit` gates after the dimension→§-owner migration map (step 8A) |
| `.github/workflows/`, release-manifest tooling, deployment configuration | Exact-revision CI gates, immutable digests, staging/production separation, canary and rollback |
| Backend/frontend observability paths | Release/node/formatter/profile telemetry and replay without learner PII |
| `docs/pgen_contract.md`, `docs/pgen_judgment.md`, `docs/pgen_rulings.md` | Atomic enforcement updates, six-facet schema, accepted sequencing decision |

In rows abbreviated as `validation/...`, the directory is
`backend/app/practice_gen/validation/`. **"Landed `94e95347`"** means committed, executed, and
verified green on that revision — not that the step's remaining hardening is complete.

## Evidence for preparation and implementation-state review

The following executions occurred in this conversation before implementation. They verify
the baseline diagnosis and relevant existing tests; they do not certify M1 or M2.

```text
git rev-parse --short HEAD
c007b8ae

PYTHONPATH=. .venv/bin/python local_only/scratch/plan_fold_review/probe.py
```

Verbatim excerpts from the review probe:

```text
live_pairs=787 NOT_PROVIDED=79 CONTRADICTED=67
CONTRADICTED_nodes=43
required_pairs=776 required_NOT_PROVIDED=68 historical_pairs_not_required=11
attestation_freshness_errors=150
mat_g1_na_q1_2 seed=42 visual_only_corruption_errors=[]
empty_clause_map_schema_errors=[]
unexecuted_assertion_reported_proven=True
```

```text
PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_attestation_freshness.py tests/unit/test_judgment_antitemplate.py tests/unit/test_judgment_answer_resolution.py -q
32 passed in 0.28s

PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_capability_contract.py -q
35 passed, 1 skipped in 32.35s
```

The pipeline-wide deployment review then produced these current results:

```text
PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all --phase 1
PASS unit_tests (472 passed, 1 skipped, 2 deselected, 1 warning in 82.09s (0:01:22))
Nodes Checked: 151
Nodes Passed:  151
Nodes Failed:  0
PASS capability_contract (Phase 1: all nodes declare, cite, cover, and are provided for)
sqlalchemy.exc.OperationalError: (psycopg2.OperationalError) could not translate host name
"ep-winter-bird-ao6aql6n.c-2.ap-southeast-1.aws.neon.tech" to address:
nodename nor servname provided, or not known

PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all --phase 2
FAIL judgment_reviews (484 problem(s) — non-PASS verdicts or incomplete reviews)
FAIL capability_contract (Phase 2, 217 problem(s): 67 CONTRADICTED, 0 UNATTESTED,
76 STALE (§6F), 74 UNADJUDICABLE (no recorded options))
SOME PHASE 2 CHECKS FAILED. Please review the output above.

PYTHONPATH=. .venv/bin/python -c 'from backend.app.practice_gen.validation import validate_coverage as v; print(f"unproven_assertions={len(v.UNPROVEN_ASSERTIONS)}")'
unproven_assertions=39

PYTHONPATH=. .venv/bin/python -m pytest tests/unit -q --collect-only -p no:cacheprovider
473/475 tests collected (2 deselected) in 0.77s

(working directory: frontend) npm run build
✓ built in 743ms

(working directory: frontend) npm run lint
✖ 225 problems (0 errors, 225 warnings)

node frontend/run_servers_and_test.js
ReferenceError: require is not defined in ES module scope
```

The critique review added these current working-tree measurements:

```text
mutation proof corpus
proofs 79
detected_true 79
phase1_admissible_true 79
mcq_reviewed_without_options [(True, True)]
duration_count 79
duration_sum_seconds 716.0
duration_max_seconds 125.0

stored step-0 inventories
requirement_inventory.json: head c007b8ae, dirty_count 3
assertion_migration.json: head c007b8ae, dirty_count 2
assertion_migration.json: mutations_registered 76

current repository status
23 modified or untracked paths

interest-bank semantic-migration size
actors entries 160 distinct 147
objects entries 160 distinct 149
places entries 135 distinct 90
item1 entries 104 distinct 94
item2 entries 104 distinct 82
all_entries 663
all_distinct 552

current §1C assignment enumeration
nodes=151 node_dna_formatter_pairs=463 allowed_assignments=4325
backend_problems_at_5=21625 backend_problems_at_10=43250
at_0.5s_each: five_samples=180.2min ten_samples=360.4min
at_1s_each: five_samples=360.4min ten_samples=720.8min
```

The skipped unit test is not proof of a guard. Step 0 re-audits the actual mutation evidence and
replaces backlog-dependent fixtures where needed. This plan revision changes only the plan; the
harness and generator work listed above landed at `94e95347` after the integration checkpoint
passed; this document landed at `d5c752d1`.

### Review measurements, 2026-09-12 (post-revision critique)

Read-only measurements taken while reviewing this document. They support the owner rulings recorded
in steps 2, 3B, 5A, 6, 8A and the M3 cut. No test was run; each is reproducible from the tree.

```text
# Judgment packet carries no visual fields (step 2)
_render_sample -> {seed, formatter, question_text, correct_answer, options, hint, cloze_text}
grep -c interest backend/app/practice_gen/validation/judgment_packets.py
0
# ...although pipeline.run() already accepts student_interest

# Variant coverage cap (step 2)
candidate (variant, value) pairs across 151 nodes : 975
cap per node                                      : 6
nodes exceeding the cap                           : 68
pairs no packet can ever contain                  : 292

# Emoji formatter is interest-blind (step 3B)
fmt_emoji_pictorial.py:134  emoji = rng.choice(_ALL_EMOJIS)
grep -c interest backend/app/practice_gen/formatters/visual/fmt_emoji_pictorial.py
0
# ...although data/interest_bank.json carries a per-interest `emoji` field

# Frontend component input paths (step 5A)
components in VisualSkeletons.jsx            : 22
driven purely by onClick/onChange            : 20
using getBoundingClientRect/clientX          : 2  (NumberLine, BarChart)
@dnd-kit in any visual skeleton              : 0  (App.jsx and PracticeView.jsx only)
puppeteer in frontend/package.json           : 0
§9 already shells out to `node`              : yes (extract_visual_contract.mjs, Babel)

# Auditor duplicates ground truth (step 8A)
tests/exhaustive_checklist_auditor.py FORBIDDEN_WORDS : 10 words, global, grade-blind
validate_vocab reads per-node NOT_YET_KNOWN / cumulative_vocab from the KG
fast unit tests importing the auditor's predicates    : 4

# Interrupted agent's tree validates clean (integration checkpoint)
registered mutations 79 / proof records 79 ; missing 0 ; orphan 0
all detected=true ; all restored_clean=true ; all phase1_admissible=true
distinct input_digest across all 79 records : 1
full mutation table wall time               : 716s total, 125s worst case
```

### Integration checkpoint executed 2026-09-12 — HISTORICAL, superseded

**Not the tree you start from.** This block and the measurements above it are kept as the record of how the 2026-09-12 state was reached; its figures (79 records, 68 proven, 39 allowlisted) are four sessions stale. Current state is in the state table near the top and the `START HERE — handoff` section at the end, which wins over anything here.

```text
$ PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all --phase 1
EXIT=0
  PASS unit_tests (472 passed, 1 skipped, 2 deselected, 1 warning in 80.06s)
  Nodes Checked: 151 / Nodes Passed: 151 / Nodes Failed: 0
  Total Failures Observed: 0
  PASS §1H applicability (all 151 nodes ran every check their composition makes applicable)
  PASS capability_contract (Phase 1: all nodes declare, cite, cover, and are provided for)
  PASS count_noun_agreement_1J: 0 findings over 9060 student-path sample(s);
       2588 singular-after-many construction(s) observed and NOT judged (limitation 1)
  PASS option_degeneracy_1K: 0 findings over 6752 option-bearing sample(s) of 9060;
       43 equal-valued DISTRACTOR pair(s) NOT gated; 7673 pair(s) in an equivalence
       domain this gate cannot compare
  PASS render_contract_floor_9: 0 broken renders (floor 0)
  PASS grading_contract_floor_10: 0 mis-gradings (floor 0)
  PASS mutation_proof_integrity_8: 79 executed mutation proof(s) verified against the
       current source/fixture digest
  PASS assertion_coverage_8: 68/107 harness assertions proven BY EXECUTION, 39 knowingly unproven
  PASS census: nodes=151 unit_tests=473 mutations=79 variant_candidates=975
  PASS contract_doc_matches_registry / operator_doc_covers_registry (37/37) /
       two_direction_contract_match
PHASE 1 PASSED SUCCESSFULLY!

$ grep -cE "FAIL|Traceback|OperationalError|could not translate" phase1.log
0

$ git log --oneline -2
d5c752d1 docs(plan): phase 2 hardening plan revised after review
94e95347 harness(§8)+content(§1J/§1K): coverage counts executed mutations now

# re-verified AFTER the commit
proof errors 0 | stale_tree_only 0 | records 79 | proven-by-execution 68 |
unproven allowlist 39 | §8 coverage errors 0
```

**H-01 did NOT reproduce, and that makes it worse rather than better.** This document
previously recorded Phase 1 crashing on Neon DNS before coverage/census. On the same code a
few hours later it passed §10, because the network happened to be up. `validate_grade` still
opens `SessionLocal`, so Phase 1's verdict depends on an external host resolving. That is
non-determinism in a gate (Protocol 6), not merely a crash — state it that way in `H-01`'s
row rather than as "crashes on DNS".

## START HERE — handoff

**Revision: 2026-09-22, measured after the H-06 attestation campaign (tree CERTIFIED).** The revision lives in this line
rather than in the heading, because a heading carrying a commit hash makes the anchor
that points at it break every time the section is refreshed.

> ### ⚠ 2026-09-22 (late) — OWNER RULINGS ACTED ON. THE §6 QUEUE IS NOW PURE CONTENT DEBT.
>
> Supersedes the block below it, which is kept for its reasoning and for the campaign record.
>
> **`capability_phase2` = 55, and EVERY remaining finding is CONTRADICTED.** Zero STALE, zero
> UNATTESTED, zero missing-options, zero missing-visual, §6G integrity 0 errors, §6H plurality
> PASS. Digest `3907ad23d1b84972` unmoved; no re-proof owed. 218 → 55 over two sessions.
>
> **The 7-node structural blocker is CLEARED**, under the owner's ruling that filed blind
> evidence may be retired only once replaced by new valid blind evidence. Order: re-attest the
> 7 nodes (35 items, two Haiku dispatches, `batch113`/`batch114`, 33 PROVIDED / 2 NOT_PROVIDED),
> machine-verify per record that every CONSULTED pair is superseded, then retire. Retirement is
> ITERATIVE — deleting the reporting record promotes the previous holder of the orphan pair — and
> converged over 4 rounds, 13 records. **The Definition of Done is no longer unreachable by
> construction.**
>
> **But the HARNESS DEFECT is not fixed, only its findings are.** The supersession test still
> counts a verdict on a capability nothing consults as live ownership, so any future grade whose
> `requires_ignore` grows reproduces it and needs the same manual retirement chain. Fix (b) below
> is still the only version that scales.
>
> **NEW, and owner-owned: `requires` extraction promotes NON-NORMATIVE material into mandatory
> capabilities.** Three instances, all measured: a disjunction flattened into a conjunction
> (`mat_g1_na_q3_7`, "objects, images, **or** numbers" → all three required); an `e.g.` example
> promoted to a requirement (`mat_g1_na_q3_6`, `numbers_example`/`letters_example`); and one
> branch of a parenthetical disjunction made compulsory while the other was ignored
> (`mat_g1_na_q4_6`, `in_pictures` required, `orally` ignored). Reach: **6 nodes** have ≥2
> alternatives of one disjunction separately required (`mat_g1_na_q1_2`, `mat_g1_na_q3_7`,
> `mat_g2_mg_q2_1`, `mat_g2_mg_q2_2`, `mat_g3_mg_q2_1`, `mat_g3_mg_q2_4`) and **2** carry
> `example`-derived requirements (`mat_g1_na_q3_2`, `mat_g1_na_q3_6`). Four of the six pass today
> only because the pipeline happens to serve every alternative, so it is LATENT and grows with
> grade level. **This manufactures content debt no generator can clear** — nothing can make
> "objects" and "numbers" both true when MATATAG said "or". It is `requires`/`requires_ignore`,
> human-authored ground truth under §6B, locked in `data/skeletons/requires_ignore.lock.json`, so
> correcting it is a `data/` edit and still carries node id, source and reason (Protocol 5).
>
> **EXACTLY 4 of the 55 CONTRADICTED are this, not content** — `mat_g1_na_q3_6`
> `numbers_example` + `letters_example`, and `mat_g1_na_q3_7` `objects` + `images`. An earlier
> draft said 3: `mat_g1_na_q4_6` `in_pictures` was on that list and has since cleared to
> PROVIDED, while `concrete_models`/`objects` on `mat_g1_na_q3_4`, `mat_g2_na_q3_5` and
> `mat_g3_mg_q2_2` read "concrete **and** pictorial models" / "masses **of** objects" — those are
> CONJUNCTIONS and therefore genuine debt. **Test each one for "or"/"e.g." against the competency
> text before classifying it**; the distinction is the whole finding.
>
> **AUTHORISED BY THE OWNER FOR THE NEXT SESSION (ruling 7).** And the correction is NOT a new
> schema field: the annotation convention already collapses a disjunction into ONE requirement on
> `mat_g2_mg_q2_1` (`m_or_cm`), `mat_g3_mg_q2_1` (`grams_kilograms_and_or_milligrams`) and
> `mat_g3_mg_q2_4` (`liters_and_or_milliliters`), and was simply applied inconsistently elsewhere.
> So the fix is to make `data/skeletons/vocab_annotation.json` follow its own convention, rebuild
> the KG, update the orphaned `CAPABILITY_PROVIDERS` entries, and RE-ATTEST every touched node —
> a renamed capability id has no attestation and would report UNATTESTED, which is worse than the
> CONTRADICTED it removed. Full executable spec, including the latent cases to fix while their
> baseline is still clean, is in the handoff's "NEXT SESSION" section.
>
> **RULING 5 DISCHARGED, and it qualifies the campaign — read this before building anything.**
> A clean reproducibility control was run: same prompt, same packet, fresh Haiku identities, so
> only the rater varies. `d01` (hardest batch) **76.5%** agreement, `d20` (the 1.00-findings/node
> tail) **96.0%**, **combined 37/42 = 88.1%**. Control verdicts were NOT filed — they are a
> measurement, not evidence. Five substantive disagreements, and their direction matters:
> **2 of the 5 CONTRADICTED on `mat_g2_na_q3_5` did not reproduce** (the control passed
> `formation_of_equal_groups` and `objects`, citing GridArea visuals the first rater called
> absent), while `similar_fractions` and `fraction_tiles` were filed PROVIDED and the control
> failed both — so the queue may UNDER-count debt as well as over-count it. On
> `concrete_pictorial` round 1 passed on ONE seed in ten and the control failed it on the other
> nine, which is arguably the better reading and which nothing in the packet format makes an
> Attester weigh.
>
> §6F's contract — "a blind Attester ruled X on this rendered content" — remains literally true
> of all 741 verdicts. What the control removes is the right to treat any SINGLE verdict as
> settled. The aggregate (218 → 55) rests on hundreds of verdicts and is far more robust than any
> row in it. **Operational rule: never commit engineering effort to a lone CONTRADICTED — confirm
> it with a second independent dispatch first.** One Haiku dispatch against days of formatter
> work. At 88% agreement, dual-dispatching the 55 would be expected to overturn ~6. This is the
> measured basis for the "targeted dual review/adjudication" H-06's acceptance already names.
> Limits of the control: 42 of 741 verdicts, a purposive not random sample, Haiku-against-Haiku
> only (ruling 4 forbids a stronger-model comparison, so shared systematic bias is unmeasured),
> and run on the FIRST prompt because that is the one the filed verdicts used.
>
> **Owner rulings recorded 2026-10-01 (11-14), binding; numbered after the 2026-09-22 list below:**
>
> 11. **Attester model on the Claude host is Claude Haiku 4.5**, both for the 46 STALE attestations and
>     for W2 confirmation dispatches. The record names the model that judged (ruling 4/10).
> 12. **'Concrete' on screen means virtual manipulatives.** These are interactive objects the pupil moves
>     or groups, such as counters, blocks and sticks. A static picture remains pictorial and does not
>     satisfy a 'concrete' clause.
> 13. **'Draw' is satisfied by any interactive visual formatter.** Whenever a MATATAG competency says
>     *draw*, an interactive visual formatter for that competency fulfils the written requirement; a
>     freehand canvas is not required. This refines ruling 1's medium test and ruling 3 for the verb
>     *draw* only. A non-interactive item, such as a multiple-choice question about drawing, still does
>     not satisfy it.
> 14. **`2 × 1 = ___` is in scope** for *multiplication or division by 2, 3, 4, 5, and 10*
>     (`mat_g2_na_q3_7`): a factor of 1 is allowed when the other factor is a named table. The bare
>     connector requirement clauses (`with_regrouping: with` on `mat_g2_na_q1_9` and
>     `mat_g3_na_q2_1`) are **left untouched and named**. They are human-authored ground truth.
> 15. **Medium clauses are met by SET COMPOSITION to at least 50%** (owner, 2026-10-02). When a
>     competency names a medium the learner works in (*illustrate, represent, concrete, models,
>     draw*) and the node's allowed formatters already include visual or interactive ones that R-4's
>     uniform selection serves only incidentally, compose that node's allowed formatter set so that
>     visual or interactive formatters make up at least half of it. This follows R-3, and it never
>     uses a weight (R-4). Add fitting existing formatters where safe, and drop text formatters only
>     as far as needed. Text items remain a minority. Each set change is proved, re-attested, and
>     covered by a mutation.
> 16. **Build the missing interactive formatter** (owner, 2026-10-02). Where a concept has no
>     interactive manipulative or drawing formatter at all, Content Rule 4 applies: build it. Examples
>     are counters the pupil groups for *concrete*, and a grid on which the pupil slides or reflects a
>     shape for *draw*. Each build needs a backend formatter, a frontend component, a mutation, a
>     contract row, re-attestation, and the full re-proof chain.
>  17. **Regrouping items stay; the regrouping algorithm's words wait** (owner, 2026-10-03). The
>     expanded-form nodes `mat_g1_na_q2_4` ("Add numbers by expressing addends as tens and ones")
>     and `mat_g2_na_q1_8` ("Add numbers with sums up to 1000 in expanded form") KEEP items whose
>     sums need regrouping (19 + 48, 858 + 129): expanded form decomposes into tens and ones, so
>     "5 tens + 17 ones" is part of the competency. But no hint may say *carry*, *borrow* or
>     *regroup* on a node whose vocabulary does not yet include regrouping; such hints speak in
>     tens and ones, and within-20 items count on or count back.
>  18. **A fact belongs to the N table when EITHER factor is N** (owner, 2026-10-03). "Multiply
>     numbers using the 2, 3, 4, 5, and 10 multiplication tables" includes 6 x 2 and 2 x 6, and
>     "properties of multiplication for the 6, 7, 8, and 9 multiplication tables" includes 3 x 6
>     and the 0 and 1 facts the competency names. Two blind reviewers (w2v1, mat_g2_na_q3_2 and
>     mat_g3_na_q3_1) failed both nodes reading every factor as owing membership in the named set;
>     this ruling is binding reviewer instruction, as ruling 14 already is for 2 x 1.
>
> **Owner rulings recorded 2026-10-07 (19-21), binding.** These follow a review of the W2 sessions:
> 68 of 124 CONTRADICTED findings said the clause appears in 1-4 of 10 samples, and one late
> single-judge record could overturn earlier majorities by last-file-wins.
>
> 19. **Enumerated sibling clauses are judged by design, not by share of samples** (owner,
>     2026-10-07). A clause that is one item of a list in the competency (skip intervals, graph
>     orientations, likelihood words, coin and bill types, named figures) is PROVIDED when the
>     generator serves it by design and it is observed in at least 2 samples of a packet stratified
>     so that every sibling is sampled. Design means a variant or DNA path that produces it. Ruling
>     15's 50% standard applies to medium clauses by set composition, not to sibling items. A clause
>     that is not part of an enumeration stays under ruling 9 as written. No dispatch prompt may state
>     a numeric threshold that no ruling states.
> 20. **Any model family may judge** (owner, 2026-10-07). This supersedes the 2026-09-25 decision that
>     reviewer families must be consistent, and the host-relative model rules (4, 10, 11) as
>     constraints on WHICH model judges. What stays absolute is that the identity names the model that
>     actually judged, and that no existing record is renamed. **Quorum for attestations: one
>     confirming judge.** Any attestation verdict that would clear or create a CONTRADICTED finding is
>     confirmed by one further independent blind judge on the same packet. Where the two disagree,
>     the confirming (later) judge's verdict stands. Named consequence: a single judge flipped 22.4% of
>     verdicts in W2 step 2, so this quorum accepts that noise level in exchange for cost. Records are
>     never edited; the confirming record supersedes by last-file-wins, as the validator already does.
> 21. **A disputed reviewer claim is settled by one other reviewer** (owner, 2026-10-07). When the
>     dispatcher believes a non-PASS claim in a review is false (for example, a render at the cited
>     seed disproves it), the reply is not set aside on that belief. The node goes to one fresh blind
>     reviewer that has seen none of the earlier exchange, and that reviewer's verdict settles the
>     claim. The disproving render and the outcome are recorded in the evidence log. The existing
>     set-aside grounds are unchanged: an overall that contradicts its own verdicts, JSON still
>     unparseable after one repair, or a skipped sample.
> 22. **Packet-only attester selectors are approved, with two conditions** (owner, 2026-10-07).
>     Ruling 19's stratification needs to know how to observe each sibling. Where a sibling has no
>     exact provider variant, or shares a broad one (`certain` and `impossible` share
>     `scenario_type = certain_impossible`; skip counts have none), `CAPABILITY_PROVIDERS` may carry
>     packet-only `attester_selectors`. These take no part in Phase-1 provision. The conditions:
>     (a) a selector observes **structured generator values only**, never a substring of learner-facing
>     question or answer text, because a phrase match such as "square" can also match "square units";
>     (b) **every required clause is classified**, either as a stratum (a reachable exact variant or a
>     selector) or as explicitly not enumerated, with the competency wording cited. A clause with
>     neither classification fails loudly by name. A hand-kept list of selectors must never let an
>     unlisted sibling be judged the old way in silence. This was raised by the GPT session's
>     `1c4f6f85` boundary. Its 21-capability selector table covered 37 of the 68 "rare" findings, and
>     nothing flagged the other 31.
>
> **Owner rulings recorded 2026-10-08 (23-26), binding.** These redefine what Phase 2 hardening is for.
> Terminology: the harness's "node" ids (`mat_g3_dp_q3_4`) are what `CLAUDE.md` calls an **lc**; a CLAUDE.md
> node is the grade-subdomain-quarter bundle (`mat_g3_dp_q3`). Each lc is judged independently of the other lcs
> in its node. A **clause** is a fragment of one lc's written competency text (§6A/§6B).
>
> 23. **Phase 2 hardens the testing pipeline; it does not fix the problem generators** (owner, 2026-10-08).
>     The goal is a pipeline hardened enough to catch every error Phase 1 misses, so that when the whole
>     pipeline runs, agents can find and fix every generator error from its output. Phase 2 is DONE when
>     harness integrity is green: every check proven by a mutation that lands on its executed path, the tree
>     CERTIFIED, and every finding reported by name with its lc, seed and what to build. Content findings are
>     the generators' work queue, not a Phase 2 blocker. `run_all` is to be **split**: an integrity verdict
>     that must exit 0, and a content-findings report with its own exit code. The split supersedes "`run_all`
>     exits 0" as Phase 2's definition of done; `CLAUDE.md`'s Definition of Done is updated in the same
>     commit that lands the split (Protocol 7).
> 24. **LLM judges review stems, not seeded samples** (owner, 2026-10-08). The unit of LLM review is the stem
>     template (spines, DNA f-strings, formatter wrappers that add learner-facing text) together with the
>     declared domain of every field that fills it: the values, nouns, units and number ranges each slot can
>     take. The judge rules whether any value in those domains can produce an error (wording, vocabulary
>     gating, scope, pedagogy). Deterministic checks then prove every rendered field stays inside the domain
>     the judge approved, and cover what a stem cannot show: formatter rewraps, hint/stem agreement, count-noun
>     agreement, visuals, value-dependent defects. A stem approval is only safe if its fields cannot escape it.
> 25. **The per-sample LLM gates are replaced, and their history kept** (owner, 2026-10-08).
>     `judgment_reviews_5` and the `capability_phase2` attestation queue are retired as gates only once the
>     stem-level gate and the field-domain checks are each proven by mutation. Filed review and attestation
>     records stay as read-only history and are never edited or deleted; defects they confirmed are carried
>     into the generator work queue.
> 26. **Clause coverage is ruled per lc from stems and declared variants, then proven by an exhibit check**
>     (owner, 2026-10-08). The LLM judge reads the lc's stem families and declared variants and rules whether
>     every clause of its competency can be produced. A deterministic check proves each declared variant
>     actually changes, or is recorded in, the rendered problem. §2I's render-does-not-raise test does not
>     prove this (see the 2026-10-08 evidence entry "Declared variants that are never exhibited").
>     Whether a non-exhibited variant is built or undeclared follows Content Rule 4: build it when the lc's
>     competency names it, undeclare it otherwise, with the clause cited.
> 27. **`run_all` has three exit codes** (owner, 2026-10-09). 0 = integrity green and no content findings;
>     2 = integrity green and content findings exist (the generator work queue); 1 = integrity failure.
>     Harness work is done at 0 or 2; generator work is done at 0. One command. `CLAUDE.md`/`AGENTS.md`'s
>     Definition of Done was updated to this on 2026-10-09, ahead of the code; until the split lands
>     `run_all` still exits 1 on content findings.
> 28. **Stem fields are identified by structured slots** (owner, 2026-10-09). Each DNA, spine and
>     text-adding formatter emits its template plus a structured slots record (slot name, value, domain id).
>     The domain check proves the rendered text equals the template filled with those slots and that every
>     value lies in its domain. Slots are never inferred from learner-facing text (as ruling 22a). Emitting
>     slots is pipeline instrumentation, not generator content repair.
> 29. **Judges see `CLAUDE.md` by design** (owner, 2026-10-09). Judges are dispatched with the project
>     instructions loaded, so they understand why the pipeline must be hardened and why their verdict matters.
>     This reverses the Phase 3 note that called the inheritance a blindness limit. `CLAUDE.md` now carries a
>     judge section ("If you are a judge"): judge only the packet, no repo reads, code runs or Graphify, both
>     lenient passes and false findings are failures, Rule 4 is not a judge's lens, and output only the
>     requested format. Blindness still means: no provider tables, no other judges' records, no node-to-key
>     mapping beside the packet. Each record's delivery field states that `CLAUDE.md` was loaded.
> 30. **A failing unit test is an integrity failure, for now** (owner, 2026-10-09, asked during H2).
>     Every failure of the §0 fast suite makes `run_all` exit 1, including the deterministic tests that
>     render live generator output (measured at H2: 157 of 1050 collected -- 151 per-lc
>     `test_no_served_hint_contradicts_its_item`, 6 lc-parametrized -- plus
>     `test_invariant_holds_across_the_live_tree`). No LLM is involved in these tests. H5 (hint/stem
>     agreement) moves the live-output sweeps into a content stage that names lc and seed and exits 2.
> 31. **H2 changes no floor** (owner, 2026-10-09). A floor keeps absorbing the content findings it
>     tolerates and printing PASS; each is recorded as a named limit with its count (§6 Phase 1: the 5
>     `draw` capabilities on mat_g2_mg_q1_2, mat_g3_mg_q1_4, mat_g3_mg_q1_5, mat_g3_mg_q4_0 and
>     mat_g3_mg_q4_1; `formatters_reachable` 6; `obligation_routes_reachable` 5), and a later batch makes
>     them report as content. The owner restated with this ruling that an interactive visual formatter
>     suffices for `draw` (rulings 13-18); these five lcs do not have one yet.
> 32. **Defects in the filed §5 and §6F-§6H records are content** (owner, 2026-10-09). STALE,
>     provenance, plurality and boilerplate findings exit 2, because their remedy is re-review or
>     re-attestation and both gates are retired in H6 (ruling 25). The harness's own checks inside those
>     stages stay integrity, tagged by the function that emits them, never by message text.
> 33. **Structured slots cover everything the learner reads** (owner, 2026-10-10, asked during H3).
>     Question stem, option text, true/false statements, error-detect worked solutions, cloze text
>     and hints all carry slots and are checked against declared domains, because H4's judges review
>     hint templates too and a domain they approve must be enforced. Measured at H3: learner text is
>     authored at about 1,250 sites (51 spine templates, ~729 DNA f-strings, ~458 formatter
>     f-strings), and 43% of student-path stems are rebuilt by the formatter rather than the DNA.
> 34. **An un-instrumented site is a shrinking content finding** (owner, 2026-10-10). Until every site
>     is instrumented, each one is a named content finding (exit 2, by lc and seed) that shrinks as
>     the rollout proceeds; text outside its domain or not matching its template is content too. The
>     check is proven by mutations on already-instrumented lcs. (Ruling 28 calls emitting slots
>     "instrumentation"; classing the gap as integrity would hold run_all at exit 1 for the whole
>     multi-session rollout.)
> 35. **Selector survival is decided by record, with a text stopgap until the record can decide**
>     (owner, 2026-10-10, asked during H5). A value a clause selector chose survives into the item when
>     some non-hint learner-read field is a recorded fill whose slots derive from it (slot provenance,
>     `slots.S(..., src=...)`). The record decides only renders whose every learner-read field is a
>     recorded fill; until the §14 rollout reaches an lc, a narrow text rule, labelled a stopgap, catches
>     a hint quoting numbers the item does not show. Measured at H5: matching numbers between hint and
>     item flagged 1,000 of 3,020 samples, mostly noise, and literal selector values were absent from
>     1,528 of 2,548 matching samples, because selectors read enum tags and steps a learner never sees
>     as literals; neither is a usable rule on its own.
> 36. **New H5 hint checks are content stages only** (owner, 2026-10-10). They report by lc and seed
>     (exit 2) and do not refuse serving; `hint_contract`'s existing dimensions stay enforced at serving.
> 37. **The H3 rollout may batch many slices under one re-proof chain** (owner, 2026-10-11, asked after
>     H3-R1). The "one batch, one chain per session" pacing of the handoff brief is lifted for the rollout:
>     several DNA/formatter slices may be instrumented in one session, each proven byte-identical by
>     `render_snapshot` and its own dev loop, with ONE chain at the end over all of them.
> 38. **`format_data.error_label` is metadata** (owner, 2026-10-11). It holds a trap identifier, never
>     prose (measured: `none` 231 and `unknown_error` 135 over 7,285 renders; nothing in `frontend/src` reads
>     it), so §1J and §14 class it as a tag, as H3 did for `format_data.context`.
> 39. **Error-detect carries the misconception's ErrorPattern label** (owner, 2026-10-11). A planted wrong
>     answer's `error_label` and `analytics.trap_triggered` name the ErrorPattern that produced it (read
>     from the generator's own `distractors_provenance`), the same code an MCQ option carries as its `trap`;
>     a distractor no pattern produced stays `unknown_error`. This is a content change (generator analytics),
>     authorised by the owner inside Phase 2.
> 40. **Indefinite articles agree with the sound of the next word, by one shared rule, gated** (owner,
>     2026-10-11). "A art fair" (mat_g2_na_q2_7 seed 17, spine `sub_removes`) is fixed at the source, and every
>     template that writes "a"/"A" before a slot chooses the article through one helper that decides by
>     SOUND with a named exception list ("a university", "a USB drive", "a ukulele"; "an ukay-ukay", by
>     Filipino pronunciation). A §1J content check (exit 2) using the SAME helper reports any disagreement,
>     proven by a mutation on a clean lc. Fixing the findings is authorised inside Phase 2.
> 41. **Selector survival closes over VALUE-level provenance** (owner, 2026-10-11, asked when the H3
>     rollout made every render decidable). With every learner-read field a recorded fill, §15 decided
>     all 1,351 selector matches by record and reported 211 `selector_value_unexhibited_15` (H5: 16), most
>     of them items that show the choice through a value the DNA picked BECAUSE of the selector (`a = 0`
>     under `task_type == "zero_identity"`), which slot-only provenance cannot see. Generators therefore
>     also declare, where a value is chosen, which `values` keys it derives from
>     (`slots.derives(key, src=...)`, recorded only under capture: no rendered byte changes), and §15
>     closes over those declarations. Declarations are the generator's own claim, reviewed by H4.
> 42. **H4 approves an lc's stems only after that lc's type-only slots are tightened** (owner,
>     2026-10-11, asked at the end of the H3 rollout). Measured: 63% of recorded slot-fills (1,233
>     distinct site/slot pairs) are `num.derived`/`text.derived`, which bound the type, not the value,
>     so a judge's approval of such a domain would not bound what the learner can read. Before H4
>     approves an lc, every derived slot that lc reaches is tightened to `value:`/`E`/`R`/`enum:`/`bank:`/
>     `fill`, or carries a named per-slot reason it cannot be. This rolls out lc by lc, like H3, tracked
>     by a harness count.
> 43. **A type-only slot's "named reason" is a registered kind plus its source values; the count covers
>     every recorded slot** (owner, 2026-10-12, asked at the start of H4-0). Two choices, both the
>     options the dispatcher recommended. (a) A reason is `slots.derived(x, src=(...), why="<kind>")`:
>     `why` must be a key of a registry in `slots.py` (`DERIVED_REASONS`, e.g. `arithmetic`), each kind
>     with a one-line meaning that says what checks it; and §14 also requires `src` to be non-empty with
>     every key present in the generator's `values` at that render, or the slot still counts. Kinds are
>     visible in the diff, countable per kind and reviewed by H4's judges; the harness never names a
>     slot. Rejected: a free-text reason (cannot be counted or audited by kind) and a registered kind
>     without the `src` check (anchored to nothing a judge can see). (b) `slot_domain_type_only_14`
>     counts every type-only slot RECORDED during an lc's render, learner-reachable or not, which is what
>     ruling 42's own 1,233 measurement counted; a fill that is not learner text (the converter's
>     `{interaction_mode}_{answer_collection}`, a regex, `term_{i}`) is tightened by turning it back into
>     plain code, which §14's accounting catches if it was learner text after all. Rejected: counting
>     only slots reachable from learner-read fields (new closure logic, a new blind spot, and a number
>     that diverges from the ruling's measurement).
> 44. **The H4 stem review gate's design** (owner, 2026-10-13, asked at the start of H4 through eight
>     questions; the owner chose the dispatcher's recommended option for each except (d)). Measured that day at
>     the 20 student seeds: 2,867 (lc, family) pairs over all recorded fills, 2,643 over fills that reach
>     learner-read text.
>     (a) **Family.** A family is (spine id or call site, template). Only fills that reach learner-read
>     text are reviewed. A wrapper is collapsed into what it prints only when every slot is `fill` AND it
>     adds no letters or digits (`{answer}`, `{p0}, {p1}`): 2,465 pairs. Rejected: collapsing every
>     all-`fill` wrapper (2,267), which hides 74 wrapper templates that add words, such as
>     `{statement}. True or False?` on 47 lcs; no collapse (2,643); every recorded fill (2,867).
>     (b) **Paths.** §14 and H4 are widened to ONE shared enumeration, defined in one place: student seeds
>     1-40 plus every advertised formatter pinned at seeds 3, 17 and 29. Every reviewed family is then also
>     domain-checked. A pinned render that refuses is a named finding, never skipped. Measured: seeds 21-40
>     reach 132 more families on 45 lcs, and pinned formatters 89 more on 23 lcs. Rejected: the 20 student
>     seeds only; H4 wider with §14 unchanged (approved domains nothing enforces).
>     (c) **Freshness binds resolved content.** Template, renderer, and per slot: domain kind and
>     id/basis; `enum:`/`bank:` by the resolved member list (editing the bank stales it); a runtime `E` by
>     the union of its members and an `R` by its lowest lo and highest hi over the enumerated renders
>     (deterministic: fixed seeds); `value:<key>`; `src`, `_src`, reasons; and the lc's `derives`/`computes`.
>     Both directions are proven by mutation. Rejected: kind + basis only (adding a bank entry or widening a
>     draw would not stale an approval); per-render members (any rng-order change stales).
>     (d) **Verdict shape: one overall verdict per lc**, no per-family verdicts. (The dispatcher had
>     recommended per-family verdicts plus an overall.)
>     (e) **Quorum: every lc gets a first judge and one independent blind confirmer on the same packet;
>     the later verdict stands** (ruling 20 as written; about 302 dispatches). On a FAIL the reasoning must
>     quote the failing template(s) verbatim from the packet, checked by quote provenance, so the finding
>     still points at a stem. Rejected: confirming FAILs only; a single judge.
>     (f) **Classification.** CONTENT (exit 2), named by lc and owed build: a FAIL verdict; an lc with no
>     review; a stale review; a malformed, unconfirmed or superseded-only record (as ruling 32).
>     INTEGRITY (exit 1) only for the harness itself: the packet builder or family enumeration raising, an
>     unresolvable domain, a filed packet digest the builder code cannot reproduce. At landing every lc reads
>     "no review": 151 content findings until the campaign. Rejected: missing/stale as integrity.
>     (g) **Clause coverage (ruling 26) is ruled by the stem judge, per clause, and gated.** The packet
>     lists each clause; the judge marks it PRODUCIBLE / NOT_PRODUCIBLE, quoting the template that produces
>     it; NOT_PRODUCIBLE is a content finding by lc and clause. §6F attestations and §2L stay as they are
>     until H6.
>     (h) **Judges are Haiku, about 6 concurrent; ask again before the first dispatch.** Build and prove
>     the gate, run the chain, then show the owner one real packet and ask for a go-ahead before batch441.
>     Every reply is audited against its packet.
> 45. **The §17 judge campaign is approved, to start in a fresh session** (owner, 2026-10-13, asked at the end of
>     H4 under ruling 44h after the gate was proven and the tree CERTIFIED at `ff48377c`, with the real sample packet
>     for mat_g3_dp_q3_4 shown: `local_only/scratch/h4/sample/prompt.txt`, 19,199 characters, 12 families, 9
>     clauses). The campaign as designed: 151 lcs x 2 Haiku judges (a first judge and a blind confirmer) = about 302
>     dispatches, about 6 concurrent, filed through `tests/stem_file.py` from batch441, every reply audited against
>     its packet. Rejected: a 5-lc pilot first; starting in the H4 session; not yet.
> 46. **The §17 packet says where the learner reads each family, and a reply names family ids** (owner,
>     2026-10-14, asked in the H4-C session after the first real dispatch; the owner chose the dispatcher's
>     recommended option for both questions). The first judge (S441-001, mat_g1_dp_q3_0) FAILed the family
>     `{member}` as "printed alone as the whole stem"; measured over that lc's 43 renders, it is only ever an
>     answer choice (`distractors`, `format_data.options`), F01-F03 only hints and F08 the only `question_text`.
>     The packet printed none of this: 436 of 2,561 families are bare one-slot templates such as `{answer}` or
>     `{member}`, on 145 of 151 lcs. The reply was not filed.
>     (a) **Fix the packet, then run the campaign.** Each family carries the learner-read fields its text was
>     observed in (`appears_in`: `question_text`, `hints`, `correct_answer`, `distractors`, `format_data.*`)
>     and the families it is printed inside (`nested_in`); both are part of the freshness hash
>     (`HASH_VERSION` 2); the judge's instructions say what the fields are. A harness batch first: regression
>     test, mutation, fixture re-run, one chain to CERTIFIED; then the campaign on fresh packets. Rejected: an
>     instructions-only change (a judge still cannot tell which bare family is which field); running the
>     campaign as built (many false FAILs on option and hint families expected).
>     (b) **A reply quotes family ids too.** On 54 of 151 lcs two families print the identical template (e.g.
>     `{answer}` from the options and from an item bank), so a quoted template cannot say which family it
>     means, and `stem_review_fail_17` mapped a quote to one family arbitrarily. A reply names
>     `failing_families` beside `failing_templates`, and each clause a `family` beside its `template`; ids
>     and quotes must agree exactly; the finding names every family the judge named. Ruling 44e's template
>     quote is kept. Rejected: naming every family that prints a quoted template (over-inclusive); leaving it
>     as a named limit.
> 47. **The §17 packet prints an item bank row by row** (owner, 2026-10-14, asked in the H4-C session after
>     the second real dispatch; the owner chose the dispatcher's recommended option). Rebuilt on ruling 46's
>     packets, the S441-001 judge (mat_g1_dp_q3_0) FAILed on three grounds: '20 pesos' among the options
>     while "peso" is NOT_YET_KNOWN, and 15+-word questions under sentence_max_words 15, both shown by the
>     packet; and "keyed answers are unbounded in coherence" -- a question could be keyed to another row's
>     answer -- which is false: pictographs.py draws one `_INTERVIEW_POOL` row whole, and measured over the
>     lc's 43 renders independently of the builder, every question is printed with its own row's answer and
>     options. The packet printed each bank field as its own flat, de-duplicated list, so no judge could
>     tell which answer a question is keyed to -- or check that a bank's keyed answers are right. 20 of 151
>     lcs (55 families, 3 banks) draw from a bank. The reply audited clean and was not filed.
>     **Fix the packet, then run the campaign.** A bank is printed once, in `banks`, as its rows (each with
>     the fields the lc prints from it); a bank slot names its bank and field; `one_row_per_problem` says
>     whether every render enumerated printed its fields of that bank from one row -- OBSERVED per render,
>     never assumed (`fmt_pictograph` fills a bank's symbol and subject at different call sites). All part
>     of the freshness hash (`HASH_VERSION` 3); the judge's instructions say a one-row bank is judged row by
>     row. A harness batch first, as ruling 46: regression test, mutations, fixture re-run (with a bank lc
>     added, so a bank mutation reaches a freshness-checked record), one chain to CERTIFIED; then the
>     campaign on fresh packets. Rejected: running the campaign as built and setting aside replies that rest
>     on cross-row pairing (no judge could check a bank's keys on those 20 lcs; the gap would stand as a
>     named limit).
>
> 48. **A §17 judge judges only what the pg can print** (owner, 2026-10-14, asked in the H4-C session after
>     the first fan-out on ruling 47's packets; the owner stated the principle -- "should judge based only on
>     what is possible for the pg output to output" -- then chose the dispatcher's recommended option on each of
>     three questions, the third after the dispatcher reported that its second recommendation did not work).
>     Seven first judges ran (S441-001..006, one re-dispatch). Checked against real renders, three FAILs rested
>     on text the lc never prints: S441-004 (mat_g1_dp_q3_3) FAILed four templates on "chart", a member of
>     `E(("table", "chart"), "'table' gated by cumulative_vocab")`, though the lc introduces "table" and none
>     of its 43 renders prints "chart"; S441-005 (mat_g1_mg_q1_0) FAILed on 'circle'/'corner' rows of a shared
>     `_ITEM_POOL` the lc's filter never draws (its 43 renders offer only triangle, square, rectangle, "none
>     of these") and on the gated 'sides'; S441-003 (mat_g1_dp_q3_2) FAILed {subj} as printable with another
>     theme's categories, though the categories are the drawn `_THEMES` row's own (13/13 compare renders
>     paired; the packet showed them as a separate runtime list).
>     (a) **The packet shows only text the pg can print**, with a count of what it leaves out; freshness binds
>     what is shown. This departs from ruling 44c's "union of its members" on the owner's authority.
>     Rejected: every declared member shown, marked printed / not seen (a judge still reads "chart" and must
>     reason about the gate, which is how S441-004 went wrong).
>     (b) **"Can print" is decided by sampling only where sampling settles it: bank rows.** The dispatcher
>     first recommended deciding every member by a wider sample, and the owner chose it; measured before
>     building, on 46 lcs (student seeds 41-1040 and every advertised formatter pinned at 41-240): every bank
>     row first drawn outside the enumerated renders was drawn by seed 240 and none later, but other runtime
>     domains never saturate (about 2,000 new members per 100 seeds at seeds 641-1040; 57 of 178 unprinted
>     members of 3-6-member domains print later), while every gate's other word never printed. The owner then
>     chose: **bank rows** are shown when drawn on the enumerated paths or on student seeds 41-240;
>     **vocabulary gates** are recorded as gates (`slots.G`) at their 36 sites -- an instrumentation edit to
>     generator files, byte-identical, approved by the owner although the batch's orders keep it out of
>     generator content -- so the packet shows the one word the gate gives the lc and §14 checks that word is
>     the one printed; **other runtime domains** keep every declared member (sampling cannot tell rare from
>     impossible), a named limit. Rejected: sampling everything (lenient by measurement: possible text a judge
>     never sees); bank rows only, gates left as they were (judges keep FAILing on "chart"-type words).
>     (c) **A runtime slot read from the drawn bank row is shown as that row's field**, observed per render
>     (never predicted), with no generator edit. Not asked separately: the dispatcher's question on it was
>     withdrawn when the owner stated the principle, which it follows from (a subject printed with another
>     theme's categories is not something the pg can print).
>     (d) **Slots sharing a domain say whether a render repeated a value** (asked the same day, after the
>     ruling-48 pilot; the owner chose the dispatcher's recommended option). Built on (a)-(c), three pilots:
>     S441-005 PASSed with none of its old grounds; S441-004 FAILed on two templates over sentence_max_words
>     15 -- real (renders of 22-26 and up to 19 words); S441-003 FAILed `{p0}, {p1}, {p2}` as able to
>     print one category twice, which no render does (243 renders, 0 repeats) -- the packet printed the
>     three slots under one domain and said nothing about repeats (409 families on 101 lcs print such
>     groups). Each group now carries `distinct_in_every_render`, observed over the enumerated renders and
>     student seeds 41-240 (as ruling 47 observes one row), never assumed: measured, 237 groups on 58 lcs
>     DO repeat. The chain launched on (a)-(c) was stopped 30 minutes in (in the mutation corpus; no plant
>     left, source unchanged) and re-run once on (d). Rejected: running as built and settling each such
>     FAIL by confirmer and ruling 21.
>     (e) **Each vocabulary-gate word is its own family** (asked the same day, during the first fan-out on
>     (d); the owner chose the dispatcher's recommended option, after ruling 49 below). Every gate word an lc
>     prints through `VocabGated.resolve`'s `{term}` was one family nested in every parent any of its words
>     fills; judges dropped any gate word into any gate slot (S441-013, S441-014, S441-015, S442-017). 83 of
>     151 lcs print more than one gate word through it. Unlike ruling 49's open-ended joint facts, this is one
>     observable keying artifact: a fill whose every slot is a gate is keyed by its gate too. The chain on (d)
>     was stopped in its mutation corpus (no plant left, source unchanged); the 46 first replies taken on (d)'s
>     packets were set aside unfiled and re-dispatched. Rejected: continuing under ruling 49.
>
> 49. **The campaign runs on ruling 48's packets; a standing FAIL is settled by real renders** (owner,
>     2026-10-14, asked in the H4-C session after the ruling-48d pilot; the owner chose the dispatcher's
>     recommended option). Six pilots on HASH_VERSION 4/5 packets: two PASS (S441-002, S441-005), two FAILs on
>     real grounds (S441-001: '20 pesos' with peso NOT_YET_KNOWN, 19-23-word sentences; S441-004: 22-26-word
>     sentences), and two FAILs on combinations the packet does not rule out and no render prints: S441-003
>     (the `{v}` of `{join} or {v}` repeating one of `{p0}, {p1}, {p2}`, across two nested families; 0 in the
>     renders) and S441-006 (`{answer}` repeating `values['result']` "could be a number 1-100" -- it prints only
>     the bank answer, 74/74; and duplicate answer choices -- 0 of 249 renders). A template-plus-domain
>     packet cannot state every joint fact (which slots combine across families, which value a key copies,
>     which choices cannot coincide); each fix closed one shape and the next pilot found another.
>     **Run the campaign as designed** (first + blind confirmer; the later verdict stands). The dispatcher
>     checks every ground of every standing non-PASS against real renders; where a ground is false, ruling 21
>     applies (one more fresh blind judge, the disproof logged). NAMED LIMIT: the packet states joint facts
>     only within one template (ruling 48d), not across families or answer choices. Rejected: one more packet
>     batch for problem-level facts (answer choices distinct, a list distinct across nested templates, the
>     values a `value:<key>` slot printed) -- judges may still find other shapes; adding rendered examples to
>     packets (a change to ruling 24's design).
>     (Ruling 48e, a specific keying artifact found after this ruling, was fixed under its own question; ruling
>     49 governs every other joint fact.)
> 50. **A §17 packet shows what a generated value prints** (owner, 2026-10-15, asked in the H4-C session after the
>     audit of the 151 first judges on HASH_VERSION 6 packets). 81 of 151 replies could not be filed: 213 quoted
>     spans their packet does not contain (mostly example renders the judge composed: "has 1 marbles", "There is 2
>     group of 3 apple", "nineteen hundred", "Start at Friday and count on ..."), 13 read 2,000 lines of a longer
>     prompt, 2 called a Claude Docs MCP tool. Measured: all 2,122 "repeats a generated value" slots on 144 of 151
>     lcs name a key `declared_bounds` never states (it holds only task_type/context selectors), while the judge's
>     instructions said the range "is set by the declared bounds" -- named limit 3 -- so a judge cannot see what
>     {comparison}, {unit}, {word_form} print and guesses. The owner chose the dispatcher's recommendation: close
>     limit 3 -- each value slot shows what renders printed for it (numbers as observed lo-hi, other values as their
>     observed members, sampled like other runtime domains), and the instructions say never to put an example render
>     in quotation marks -- then rebuild, pilot one judge, re-chain, and rerun all 151 firsts. This reverses part
>     of ruling 49, which rejected "the values a `value:<key>` slot printed" in one more packet batch; the
>     question put to the owner gave the measured cost (81 of 151 unfileable) but did not cite that rejection,
>     an omission by the dispatcher reported to the owner afterwards. Rejected: proceed as designed (redo the
>     81 under the gap); prompt wording only (judges still cannot see generated words). Built: 2,122 of 2,122
>     value slots show printed values (1,812 numeric lo-hi, 310 lists, longest 240), prompts over 2,000 lines
>     14 -> 19. Pilot S441-009 (mat_g1_mg_q2_1, HASH_VERSION 7): audit clean, no span outside its packet; it
>     cited `longer`/`shorter` and 2-9 from the packet; its FAIL (a singular count noun after 2-9 in F01/F03)
>     is false on real renders (729 number-noun pairs over paths() and seeds 41-240, all agree), the
>     cross-slot joint fact ruling 49 settles by a fresh blind judge.
>     (b) **Printed numbers are shown as lossless runs** (asked the same day, during the first fan-out on (a);
>     the owner first asked why the generator does not print every number 2-10, was answered that the
>     competency names the 2, 3, 4, 5 and 10 tables so the generator is right and the display misleads, and
>     then chose the dispatcher's recommendation). (a) showed a generated number as its lowest and highest
>     printed value; on mat_g2_na_q3_2/_3 the table factor prints only 2, 3, 4, 5 and 10 and showed as 2-10,
>     and S444-012/S444-013 FAILed on "7 x 8", which no render prints. Every number is now shown as runs of
>     consecutive integers (`printed_runs`, `HASH_VERSION` 8); the 95 first replies taken on HASH_VERSION 7
>     are set aside unfiled and every first reruns. Rejected: keep the pair and settle each gap ground by
>     renders and ruling 21. Found in passing, a content finding left for the generator queue: seed 17 at
>     three pinned formatters prints "48 / 8" on mat_g2_na_q3_6 and _9, outside their tables.
> 51. **Ruling 21 only where every ground is false** (owner, 2026-10-16, asked in the H4-C session during the
>     HV8 confirmer round; the owner chose the dispatcher's recommended option). Ruling 49 checks every ground of
>     every standing non-PASS against real renders, and ruling 21 sends one fresh blind judge wherever a ground is
>     false. On group S441, 12 of 16 FAIL lcs had at least one ground the renders disprove, but 11 of those 12
>     also had at least one real printed ground; the 4 ruling-21 judges that returned all said FAIL, 3 re-asserting
>     disproved grounds (ruling 49's named limit: the packet cannot state joint facts across families, so fresh
>     judges re-derive the same domain claims). Options offered: (a) ruling 21 only where every ground is false
>     [recommended]; (b) every false ground, as written (about 110 judges); (c) pause ruling 21 until the full
>     table. **Every disproof is logged in the evidence log; where at least one ground is real and printed, the
>     confirmer's FAIL stands (the verdict is not in dispute); a ruling-21 judge is dispatched only where every
>     ground of the standing record is disproved by the renders.** Already dispatched before the ruling (outcomes
>     recorded): S441-003-r1 (set aside, quote), S441-004-r1 FAIL, S441-009-r1 FAIL, S441-010-r2 FAIL,
>     S441-012-r1 FAIL, S441-013-r1 (set aside, quote). Under ruling 51, S441-004 and S441-009 were the all-false
>     cases and the ruling-21 outcome there stands. Rejected: (b) and (c).
>
> **Owner rulings recorded 2026-10-17 (52-56), binding.** Asked one at a time at the start of the session that
> finishes Phase 2, under `NEXT_AGENT_PROMPT.md` §5.1, each with numbers measured that session; the owner chose the
> dispatcher's recommended option on all five. The answer chosen is quoted verbatim.
>
> 52. **A finding is named by lc + witness seed + owed build** (owner, 2026-10-17; §5.1 question 1). Measured: 7 of
>     12 content labels already name all three (`stem_review_fail_17` a witness seed and owed build on 141 of 141;
>     §2L variant 420/420; §14 and §15 all); five do not: `judgment_reviews` 751 (449 cite one sample whose seed is
>     in the record, 302 lc-wide; no owed build), `capability_contract` 78 (owed build on all; seeds only inside the
>     quoted judge text), `stem_clause_unproducible_17` 15 (no seed: nothing renders), `count_noun_1J` 423 (seed, no
>     owed build), `attester_packet_refused_2L` 61 (seed on 41, no owed build). Chosen: "Each finding prints lc +
>     seed + owed build. The seed must be a render that shows the defect, from the record or from
>     validate_slots.paths(). Only where no render can exist (a NOT_PRODUCIBLE clause, a packet refused before any
>     render, an lc-wide verdict on a retired record) does lc + clause/template/capability + owed build count,
>     marked as a ruled substitute. A new integrity check fails any content finding without these fields; it is
>     built while that count is zero." Rejected: lc-wide findings without a seed where a witness exists; a seed
>     always (unnameable NOT_PRODUCIBLE clauses; conflicts with ruling 44d).
> 53. **The three floors become named content findings** (owner, 2026-10-17; §5.1 question 2; supersedes ruling
>     31's "floors unchanged" for these three). Measured: `formatters_reachable` floor 6 (mat_g1_na_q3_4
>     number_bond; mat_g1_mg_q4_4 timetable_read; mat_g3_na_q4_0 and mat_g3_na_q4_2 array_grid_read and
>     array_grid_set), `obligation_routes_reachable` floor 5 (balance_scale, fill_in_blank, numeric_input,
>     table_read, ten_frame; route-level, no lc owns them), §6 Phase 1 floor 5 (the `draw` capabilities on
>     mat_g2_mg_q1_2, mat_g3_mg_q1_4, mat_g3_mg_q1_5, mat_g3_mg_q4_0, mat_g3_mg_q4_1). Chosen: "Each floored item
>     is reported as a content finding (exit 2), named by lc (or route) + witness seed where a render exists + owed
>     build. The floor number goes away, so a 7th unreachable pair is reported by name instead of hidden. Each check
>     stays proven by mutation. Route-level items name the route and the owed build ('declare it in a DNA or
>     deregister it')." Rejected: only the lc-owned floors; keeping all three as documented limits.
> 54. **Cross-process determinism is checked; a differing render is content** (owner, 2026-10-17; §5.1 question
>     3). Measured: all 7,285 `validate_slots.paths()` renders under PYTHONHASHSEED=0 and 12345 differ on 81, all on
>     the four comparing_ordering lcs (mat_g1_na_q1_4 24, mat_g2_na_q1_4 23, mat_g1_na_q2_0 18, mat_g3_na_q1_6 16),
>     only in the order of `distractors` and `given_values.distractors` (format_data identical). Chosen: "Add a
>     §14-paths stage that renders under two fixed hash seeds and diffs them. Its harness parts (renders raised,
>     path sets differ) are integrity; each differing render is a CONTENT finding by lc + seed + field + owed build
>     ('make the order independent of hash order'). That is 81 findings on 4 lcs today. The stage is proven by a
>     mutation that iterates a set on a clean lc." Rejected: differences as integrity (red until a generator fix,
>     outside Phase 2); no check, a named limit.
> 55. **H6 carries the retired gates' defects in a read-only content stage** (owner, 2026-10-17; §5.1 question 4;
>     applies ruling 25). Measured: `judgment_reviews` 751 findings on 73 lcs (449 per sample, 302 lc-wide; none
>     stale); `capability_contract` 78 CONTRADICTED on 42 lcs; 69 of the 73 and 39 of the 42 lcs are also §17
>     FAILs. Chosen: "One read-only content stage (exit 2) reports each defect from the frozen records. Per-sample
>     ones are named by lc + seed + facet + owed build. lc-wide ones and the 78 capabilities are named by lc +
>     clause/capability + owed build, plus a witness seed where the record cites one (ruling 52's substitute). A
>     defect clears when its reviewed render no longer replays to the reviewed digest, because the generator
>     changed it; that lc's §17 review is then stale and must be re-judged. NAMED LIMIT: §17 judges stems, not
>     samples, so a cleared defect is re-judged only to §17's depth. Records are never edited." Rejected: a frozen
>     queue file run_all no longer reports; history only.
> 56. **H-07 closes on §17 + §14 + §15/§16 with its gaps written as NAMED LIMITS** (owner, 2026-10-17; §5.1
>     question 5). Measured against §17's Rule 1 (`tests/stem_file.py`): it asks for an incorrect or misleading
>     statement, unreadable wording, vocabulary or concepts past the gates, context or load past the grade, and
>     scope; hints and answer choices are judged as families; it does not name ambiguity, misconception quality,
>     interaction clarity or accessibility; no judge was calibrated on a planted defect; §1L does not exist.
>     Chosen: "Close H-07 against §17 + §14 + §15/§16 (hint checks) as they stand. Write NAMED LIMITS in the
>     contract §17 row, the evidence log and the row: ambiguity, misconception quality, interaction clarity and
>     accessibility are not separately judged; judges are uncalibrated; there are no §1L checks. No re-dispatch.
>     This is weaker than the row's written acceptance checks, on your authority." Rejected: widening Rule 1 and
>     re-running the campaign; building §1L and calibrated reviewers as written; ruling H-07 out of scope.
>
> 57. **§2C checks the reverse direction too: a formatter the student path serves must be one the lc advertises;
>     each violation is content** (owner, 2026-10-17; asked during batch P2-A part 2, after the gap was found by
>     execution while removing the floors). Measured over student seeds 1-40: on 16 lcs the student path served a
>     formatter the lc's own NODE_FORMATTER_EXCLUSIONS excludes -- 30 (lc, formatter) pairs, 262 renders (e.g.
>     mat_g3_na_q4_2 serves balance_scale at seed 1; mat_g2_dp_q3_0 serves pictograph_set on 22 of 40 seeds); the §1
>     matrix and the §11 obligation manifest derive from the advertised set, so they never validated those pairs,
>     and §11 called balance_scale a route no obligation can reach. Chosen: "Add the reverse direction to §2C: a
>     formatter the student path serves must be one the lc advertises. Each served-but-excluded pair is a CONTENT
>     finding by lc + witness seed + owed build ('advertise it, or stop serving it'): 30 findings on 16 lcs today.
>     It is proven by a mutation on a clean lc. The §11 manifest's resulting blind spot (it under-counts production
>     by these pairs) is written as a NAMED LIMIT that closes as the findings are fixed." Rejected: the same check as
>     integrity (red until a generator/registry fix, outside Phase 2); a named limit only.
>
> **Owner rulings recorded 2026-10-21 (58-62), binding.** Asked by the review session of the 2026-10-20 "Phase 2
> DONE" claim (see that review's evidence entry), one question per ruling, each with numbers measured that session.
> The answer chosen is quoted verbatim; the option text the owner chose is quoted after it.
>
> 58. **H-05: §9 and §10 move onto `validate_slots.paths()`, emitter first** (owner, 2026-10-21). Measured: §9/§10
>     grade 3 seeds per lc (11, 42, 64); seeds 1-20 over all 151 lcs gave 71 `grading_refusal_10` findings on 33 lcs
>     those seeds miss (4 real: mat_g1_mg_q4_4 seeds 8/10, lab_v1 grades a wrong and a malformed answer CORRECT; 67
>     error-detect `has_error: false` items whose wrong twin changes only `correct_value`); on `paths()` §9 found 0 in
>     58 s and §10 about 244 in 49 min (2026-10-17). Chosen: "paths(), emitter first" -- "Move both stages onto
>     validate_slots.paths() (~7,285 renders, the enumeration §14/§17/§18 share). First settle by execution whether
>     the 67 has_error:false findings are an _emit_wrong false positive; if so fix the emitter, proven by a mutation,
>     so the widened gate's baseline holds only real findings. Every grading finding stays content (GRADE_FLOOR 0)."
>     Rejected: student seeds 1-40 only; keeping 3 seeds as a NAMED LIMIT.
> 59. **§10's run time: diagnose, then parallelise** (owner, 2026-10-21). Measured: about 49 min serially on
>     `paths()`, the process at 3% CPU (waiting, not computing). Chosen: "Diagnose, then parallelise" -- "Find what the
>     process waits on first (measure, don't guess), fix it, then run lcs across worker processes if still needed.
>     Keeps §10 a live stage inside run_all." Rejected: accepting it serial; a sharded digest-bound artifact like §11.
> 60. **H-08: extend the static-render suite to the intro surface, then close** (owner, 2026-10-21). Measured
>     2026-09-18: BalanceScale 15 and TenFrame 18 intro payloads over 24 intro nodes, 0 errors; neither is executed by
>     the suite. Chosen: "Extend the suite" -- "Feed real intro-surface BalanceScale/TenFrame payloads into the existing
>     renderToStaticMarkup suite, prove it with a planted defect, then close H-08 as its acceptance check is written."
>     Rejected: closing with a NAMED LIMIT; splitting into H-11.
> 61. **§4 `visual_schema_integrity` moves so it can fire** (owner, 2026-10-21; NOT the dispatcher's
>     recommendation, which was to keep it as a second layer). Measured: `adapter.py` calls
>     `VisualSchemaRegistry.validate` on every generated problem, so the matrix check never sees a bad payload; its
>     mutation proves it only with the adapter call planted off. Chosen: "Move it so it can fire" -- "Restructure so
>     the matrix validates payloads the adapter does not (e.g. raw formatter output before the adapter). More work;
>     the target is not yet measured." Rejected: keeping it as a second layer; removing it.
> 62. **Two new gates: contract-prose identifiers and evidenced closures** (owner, 2026-10-21). Measured:
>     `contract_doc_matches_registry` passed with 12 identifiers in `docs/pgen_contract.md` that occur in no commit
>     touching `backend/` or `tests/`; `tests/hardening_status.py` passed with H-02, H-07 and H-10 closed and
>     `progress: null`. Chosen: "Build both" -- "(1) Integrity check: every backticked mutation name, FINDING_CLASS
>     label and module constant in pgen_contract.md must resolve in code. (2) hardening_status.py refuses a closed row
>     whose progress is empty." Each is built while its count is zero and proven by a mutation. Rejected: the prose gate
>     only; neither.
>
> 63. **The ruling-62 prose gate resolves a name in code OR in history** (owner, 2026-10-21; asked after measuring
>     ruling 62's baseline). Measured: 586 backticked identifier-like tokens in `docs/pgen_contract.md`, 9 not in
>     current code -- 3 removed names the contract describes as removed (`UNREACHABLE_ROUTE_FLOOR`, `printed_hi`,
>     `printed_lo`), 1 commit hash (`cffd5ab0`), and 5 found in no commit under backend/ or tests/
>     (`requires_ignore_note`, `row_id_contiguous`, `row_id_wellformed`, `test_shape_board_competency`,
>     `x_2L_typo`; not yet examined). Chosen: "Resolve in code or history" -- "A token passes if it exists in current
>     code OR in git history under backend/tests (git log -S), or is a commit hash that git resolves. Only
>     never-existed names fail. The next agent first examines the 5 never-existed names and fixes or justifies each,
>     so the gate lands at zero." Rejected: an explicit removal marker; current code only.
>
> **Owner rulings recorded 2026-10-21 (64-65), binding.** Asked by the session continuing Phase 2
> (`claude-opus-5-5-p2c-20261021`) after measuring the premises of rulings 60 and 61; one question each, asked
> together while the A+B chain ran. The answer chosen is quoted verbatim; the option text the owner chose follows.
>
> 64. **H-08 is closed on practice payloads; the intro surface is a NAMED LIMIT** (owner, 2026-10-21; refines ruling
>     60, whose premise the code contradicts). Measured: the intro surface (`frontend/src/App.jsx`) draws
>     BalanceScale and TenFrame with its own inline `vt === ...` branches -- it imports `renderVisualInner` but calls
>     it 0 times -- so the registered BalanceScale/TenFrame components never render there; practice serves
>     BalanceScale on the student path, 30 renders over `validate_slots.paths()` on mat_g1_na_q3_1, mat_g2_na_q3_7
>     and mat_g3_na_q4_2 through the served-but-unadvertised `balance_scale` route, which the static-render suite
>     missed because its corpus came from advertised formatters only; TenFrame has 0 practice renders. Chosen:
>     "Practice payloads (Recommended)" -- "Feed the 30 real practice student-path BalanceScale payloads into the
>     suite (corpus also drawn from SERVED formatters), prove with a planted defect in the registered BalanceScale
>     component, record TenFrame as a dead registration (no surface renders it), correct the record that said both
>     'serve the intro surface', and close H-08. App.jsx's inline intro renderer (29 visual types, 891 payloads)
>     stays unexecuted, written as a NAMED LIMIT." Rejected: the same plus opening H-11; ruling 60 literally (intro
>     payloads into the registered components, code no intro learner runs); executing App.jsx's intro renderer now.
> 65. **§4 is proven at the adapter gate; the matrix's unreachable second layer retires** (owner, 2026-10-21;
>     refines ruling 61). Measured on all 7,285 `paths()`: every served problem passes `adapter.apply_formatter`
>     once; 0 of 2,428 visual payloads change after its `VisualSchemaRegistry.validate`; experience wrappers and the
>     practice route never write `visual_params`; 0 served payloads are invalid. The only learner-facing payloads
>     never schema-validated are the intro surface's: 891 payloads, 29 types over 24 intro nodes at seeds 7, 21
>     and 42; 20 types have no schema; of the 8 that share a name with a practice schema, 240 fail it and 42 pass,
>     but App.jsx's inline renderer reads different keys by design. Chosen: "Prove the adapter gate (Recommended)"
>     -- "The adapter's runtime validate IS §4's enforcement on practice. Retire the matrix's unreachable second
>     layer and prove the adapter gate directly: a mutation planting an invalid payload with the gate ON, caught by
>     name as a refused generation. Write 'intro payloads are never schema-validated' as a NAMED LIMIT tied to
>     H-08/H-11." Rejected: validating intro payloads against practice schemas (240 content findings that may be
>     contract mismatches); building intro schemas; keeping the second layer.
>
> **Owner rulings recorded 2026-10-21 (66-67), binding.** Asked by the generator-work session that took `run_all`
> toward exit 0 (Claude Opus 5.5), while clearing §2C `formatters_served_are_advertised` (ruling 57). Both questions
> asked together; the owner chose the recommended option on both. The answer chosen is quoted verbatim; the option
> text follows.
>
> 66. **mat_g1_na_q1_9 and mat_g1_na_q2_6: pictured items are "problems given in pictures"** (owner, 2026-10-21).
>     Measured over student seeds 1-40: number_bond / number_line_read / number_line_set served on 19 and 16 seeds;
>     the registry binds context='word_problem' but addition's putting_together/counting_up branches return
>     context 'pure', so 0 of 40 renders on either lc carry it. Chosen: "Yes, advertise them (Recommended)" -- "Under
>     R-2 the picture arm is satisfied by number bonds and number lines. Bind context as ['word_problem','pure'] so
>     the Lab can serve these formatters with context narrowed to 'pure'; the 6 pairs become advertised and are then
>     validated by §1C/§11/§14/§15." Rejected: stop serving them; advertise and also build story problems in those
>     branches.
> 67. **A composite scope sentinel is expanded through one table, on both paths** (owner, 2026-10-21). Measured: the
>     other 24 served-but-unadvertised pairs (14 lcs) share one cause -- a registry scope sentinel the DNA expands
>     at generation; the student path checks the expanded value, the explicit/Lab path checks the sentinel literally
>     and refuses, so the exclusion regen never advertises the pair. Chosen: "One expansion table (Recommended)" --
>     "Each DNA declares its sentinel→members table once and its own resolution reads that table (student-path renders
>     unchanged byte for byte). The orchestrator's explicit path expands a sentinel through the same table and narrows
>     to the members the formatter supports, as it already does for list-valued scopes. All 24 pairs become advertised,
>     and new grades get the same rule." Rejected: a student-path guard that serves only advertised formatters.
>
> **Owner rulings recorded 2026-10-21 (68-69), binding.** Asked by the same session after two harness blind spots
> were found by execution while clearing §2C; both asked together; the owner chose the recommended option on both.
>
> 68. **§1D matches the inflected forms of a NOT_YET_KNOWN term** (owner, 2026-10-21; authorises a harness edit in
>     this generator session). Measured: `validate_vocab._text_contains_term` (also read by validate_matrix) matches
>     whole words only, so 'minute' does not match 'minutes'; over student seeds 1-40 (question + hints) 298 hits on
>     8 lcs -- real on 6 (minutes: mat_g1_mg_q4_0 40, mat_g1_mg_q4_4 11; digits: mat_g1_na_q1_7 40, q1_9 33, q1_8 22;
>     sides: mat_g1_na_q1_8 10; centavos: mat_g1_na_q4_3 40, "centavos can be written as a decimal"), false on 3
>     ('points' as a verb). Chosen: "Fix the gate now (Recommended)" -- "You authorise a harness edit in this
>     session as its own commit: §1D also matches the inflected forms (-s/-es) of every NOT_YET_KNOWN term and its
>     synonyms, proven by a new mutation caught by name, with the contract row and evidence log updated. The real
>     hits become content findings by lc + seed, which I then fix in the generators. Verb-sense collisions like
>     'points' are written as a NAMED LIMIT (or handled by a reviewed exemption list)." Rejected: fix content only
>     and log the gap; leave both.
> 69. **§2C `formatters_reachable` covers single-formatter lcs** (owner, 2026-10-21). Measured: `validate_compat`
>     skips any lc advertising fewer than 2 formatters, which hid mat_g1_mg_q2_1 (advertised only ruler_measure,
>     which the student path never served). Chosen: "Remove the skip now (Recommended)" -- "Same harness commit as
>     above: the check also covers single-formatter lcs, proven by a mutation on a single-formatter lc, with the
>     contract row updated. Measured before the edit and after, so any new finding is reported by name." Rejected:
>     a NAMED LIMIT only.
> 70. **`formatter_refused_at_node` asks what the orchestrator asks** (owner, 2026-10-21; authorises the harness
>     edit and the Q-B re-point it needs). Measured after ruling 67: the predicate (read by §1C-reverse, the §11
>     obligation manifest and `lab_portal_equivalence`) and the orchestrator disagreed on 28 routes -- 26 the
>     predicate called refused that the orchestrator serves and advertises (a composite sentinel compared
>     literally), 2 it called obligations that the orchestrator refuses (mat_g1_mg_q4_4 time_reading/cloze and
>     /mcq: caps task_type=['elapsed_time'], gated to G2 Q4). Chosen: "Authorise, read the DNA table
>     (Recommended)" -- "In the same harness commit as rulings 68-69: the predicate expands a sentinel through the
>     DNA's own scope_members table (no re-derived copy), keeps ANY-overlap, and takes the node's grade/quarter to
>     refuse a formatter whose caps on an undecided axis are all curriculum-unreached. Call sites pass node
>     grade/quarter; the 5612 anchor is re-pointed at the changed line and the mutation is re-proven by name. Before/
>     after obligation counts are measured and pinned counts in test_obligation_executor.py updated only after
>     confirming the new routes are served." Rejected: avoiding the harness edit (§2C stays red until a harness
>     session).
> 71. **The three dead practice routes are deregistered** (owner, 2026-10-21; settles the curriculum question the
>     2026-09-12 evidence entry left open). Measured after ruling 67: §11 `obligation_routes_reachable` names 3 (was
>     5) -- numeric_input (declared by 16 DNAs, omitted from COMPATIBILITY, 0 lcs), fill_in_blank the route
>     (time_reading, calendar; omitted from COMPATIBILITY; 0 lcs), ten_frame (no DNA; 0 practice renders, ruling 64);
>     no G1-3 competency names a ten frame or a separate numeric-entry presentation. Chosen: "Deregister all three
>     (Recommended)" -- "Remove the three entries from adapter.FORMATTER_ROUTES (practice routes only; the
>     fill_in_blank answer_collection value, the formatter modules and intro_gen's ten frames are untouched) and drop
>     numeric_input/fill_in_blank from the DNA-level compatible_formatters lists that COMPATIBILITY already omits. A
>     later grade whose competency needs one re-registers it with a DNA. Unit tests that call these routes directly
>     are fixed or report their failure to you." Rejected: wiring numeric_input in; leaving them as findings.
> 72. **Every predicate rejection is executed: a gate at zero** (owner, 2026-10-21; harness work). Measured: ruling
>     70's curriculum branch is provable by an existing check (`lab_portal_equivalence`), its sentinel-expansion
>     branch by none -- a predicate that wrongly refuses an advertised, served route only narrows what §1 and §11
>     sweep, and nothing executes a rejection; the predicate rejects 3 advertised routes (mat_g1_mg_q4_4
>     time_reading/cloze and /mcq; mat_g2_na_q2_2 addition/number_line_read) and production refuses all 3 at seeds
>     3, 17 and 29. Chosen: "Build it at zero (Recommended)" -- "Add an INTEGRITY check to §11
>     (validate_obligations): every FORMATTER_VARIANT_SUPPORT rejection is executed with forced_dna at seeds 3, 17,
>     29 and must be refused by production; a served rejection fails by (lc, dna, formatter, seed). Proven by a
>     mutation that makes the predicate compare sentinels literally again (caught on mat_g1_na_q1_7
>     addition/number_bond). Its run-all stub, contract row and evidence entry included (ruling 52 naming)."
>     Rejected: a NAMED LIMIT only.
> 73. **§1C-reverse asks about a sentinel as its members** (owner, 2026-10-21; harness work). Measured: after ruling 67
>     the matrix reported 32 `reverse_compatibility_check` findings on 7 addition lcs (mat_g1_na_q1_7, q2_5,
>     mat_g2_na_q1_9, q2_2, mat_g3_na_q2_1, q2_3), each requesting task_type='models_strategies' with a formatter whose
>     caps list its members, not the sentinel, as a must-raise. Chosen: "Yes, same rule (Recommended)" -- "In the
>     harness commit: §1C-reverse expands a sentinel through the DNA's scope_members table and counts it as excluded
>     only when the formatter supports NONE of its members (the predicate's ANY rule), so a sentinel the formatter can
>     serve in part is not requested as a must-raise. Proven by a mutation that reverts the expansion and is caught by
>     name (reverse_compatibility_check on mat_g1_na_q1_7). A sentinel no member of which the formatter shows still
>     must raise." Rejected: refusing a caller-requested sentinel while expanding a bound one.
> 74. **mat_g1_mg_q2_1's loss of §4 is intended; the §1H baseline is re-recorded** (owner, 2026-10-21). Measured:
>     §1H `coverage_regression_1H` names mat_g1_mg_q2_1, which stopped exercising §4 because its only visual,
>     ruler_measure, is no longer advertised (never served by the student path; it now advertises the cloze and mcq it
>     serves). Chosen: "Intended: re-record (Recommended)" -- "Follow the documented remedy in the harness commit,
>     and record in the evidence log that mat_g1_mg_q2_1 lost §4 because ruler_measure was never served there
>     (\"Compare lengths and distances using non-standard units\" names no ruler)." Rejected: building ruler_measure
>     support for compare/compare_distance.
> 75. **Q-B: three §16 mutations re-pointed at the lines that now carry their behaviour** (owner, 2026-10-21). The
>     §1D/§1J generator fixes moved the anchors of `hint_length_compare_always_longer` and
>     `hint_length_unit_ignores_item_unit` (length_measurement.py: the hints count with the plural label
>     `unit_words`) and `hint_ones_column_says_write` (addition.py: the 'Add the ones' line dedented when its
>     `if knows_place_value:` wrapper went). Chosen: "Approve all three (Recommended)" -- "Edit the three mutations'
>     anchor/plant text as described, run each with tests/mutation_harness.py --only to show DETECTED by name
>     before committing, and record the re-points in the evidence log." The second plants both `unit_word` and
>     `unit_words`, since planting only `unit_word` would no longer reach the counted hint text. Rejected: reverting
>     the content fixes.
> 76. **The §1J naming test plants its control defect** (owner, 2026-10-21). `test_a_real_1J_finding_is_named` read
>     a live defect on mat_g2_na_q2_2 ('401 prayer journal'); this session fixed it (`count_noun_singular_after_many_1J`
>     423 -> 0 tree-wide), so the control found nothing. Chosen: "Plant it in the test (Recommended)" -- "Inside the
>     test only, monkeypatch dna.base.to_plural_phrase to return its input, so mat_g2_na_q2_2's real spine site prints
>     '401 prayer journal' again and the real §1J check emits the real finding; then assert it is named as before.
>     Same lc, same site, same check; the plant is undone when the test ends. Documented in the test's docstring."
>     Rejected: a synthetic finding string.
> 77. **mat_g1_mg_q4_4 does not serve calendar/cloze** (owner, 2026-10-22; asked after chain g1's frontend step
>     failed). Measured: `frontend_answer_roundtrip_13` requires the visual component to emit the keyed answer for every
>     payload with interaction_mode 'set' or answer_collection != 'mcq'; calendar/cloze on mat_g1_mg_q4_4 (an
>     obligation since ruling 67) is a display Calendar beside a typed blank ("If today is Monday, what day of the week
>     was it 2 days ago?", key 'Saturday'), and CalendarInteractive can emit only a date or a day count. Chosen: "Stop
>     serving calendar cloze here" -- "No harness edit: make calendar/cloze ineligible on mat_g1_mg_q4_4 so the route
>     leaves the obligations. Removes a typed day-of-week problem that the competency (\"days in a week\") covers."
>     Rejected: declaring which components collect a typed answer (a harness edit); building a Calendar weekday input.
> 78. **Stale-record findings are cleared by re-judging, not renamed** (owner, 2026-10-22; asked after chain g1b's
>     run_all exited 1). Measured: `content_finding_named` failed on 47 `stem_review_stale_17` and 23
>     `carried_defect_rejudge_owed` findings -- first firings, made stale by this session's content commits -- which
>     name the lc and the owed build but no witness seed. Chosen: "Leave harness, re-judge" -- "No harness edit. The
>     findings clear only after the §17 re-judge campaign files fresh records. The message-shape gap stays for the
>     next time a review goes stale." Rejected: adding the ruling-52 substitute marker to the record-level messages.
> 79. **The benchmark's shard recommendation gets margin** (owner, 2026-10-22). Measured: the benchmark projected
>     1794 s per shard at 4 shards; the shards ran 2671-2857 s (target 1800 s). Its 1000-key sample took 13.3 s
>     against 21.6 s the run before for the same total work (~11,400 s). Chosen: "Also add margin" -- "Also change
>     the obligation_executor benchmark (e.g. a safety factor or a larger sample) so the recommended shard count
>     leaves headroom. This is a harness edit to tests/obligation_executor.py." Rejected: re-running at 7 shards
>     with no executor edit.
> 80. **Q-A: CAPABILITY_PROVIDERS may be edited under three rules** (owner, 2026-10-22). Asked with the queue in
>     front of it: 291 §2L class-D declared variants no DNA reads (cited by provider entries: spine 3, table 8,
>     calendar_feature 6, precision 10, ...), 78 carried_capability_defect_6F standing NOT_PROVIDED verdicts, and the 5
>     capability_contract 'draw' gaps. Chosen: "Authorize as proposed (Recommended)" -- "All three categories under the
>     rules above. A provider is never added for an artifact that doesn't exist, and every deletion or re-point names
>     its clause and render." The rules: (1) re-point an entry only to the artifact that renders the same clause value,
>     verified by a render, never to an absent artifact; (2) where the lc's competency names the capability, build the
>     artifact (Content Rule 4) and leave the entry pending re-attestation, otherwise delete the entry so the gap is
>     reported by name; (3) build each interactive draw formatter and register it only after a blind Attester rules it
>     PROVIDED. Every edit cites its clause in the commit and the evidence log. Rejected: re-points only; per-entry asks.
> 81. **A DNA declares which variant axes apply; §2L/§2I ask it** (owner, 2026-10-22). Measured: part of
>     the 392 variant_not_exhibited_2L findings are axes that do not apply to what the lc serves -- multiplication/
>     division 'table' on lcs naming no table (~44), comparing_ordering's direction/proximity/context where that DNA
>     is mapped but never served (mat_g1_mg_q1_1, mat_g3_mg_q2_2, _q2_5: 40 of 40 seeds to the other DNA), and
>     'direction' on the compare-only mat_g1_na_q1_3. Chosen: "DNA declares applicability (Recommended)" -- "Harness
>     edit: each DNA states which variant axes apply under the lc's bound task (a DNA.variant_applies hook, like
>     scope_members), and the §2L/§2I candidate list asks it. Proven by a mutation; contract row and named
>     limit. Generic, so G4-10 DNAs inherit it. Never-served secondary DNA mappings are fixed in production
>     (unmapped), not hidden." Rejected: production-only bindings; per-axis hand helpers.
>
> **Owner rulings recorded 2026-09-22, binding on the next session:**
>
> 1. **The medium test.** When a clause names a medium, decide from the competency's grammar
>    which role it plays: the thing the learner must work IN (*illustrate/represent/model/draw
>    … using X*) → it must actually be rendered; a delivery mode or story context (*given orally
>    or in pictures*) → a worded context can satisfy it. Ambiguous → judge on the stricter
>    reading and say so. **Never encode the answer in the dispatch prompt** — this session's
>    first prompt did, asserting that any medium clause needs the medium present, and that is
>    the §6 analogue of the 2026-08-20 transcription defect.
> 2. **Filed blind evidence may be deleted ONLY once replaced by new valid blind evidence**, and
>    the replacement must be verified per record, per pair, before anything is removed.
> 3. **The `draw`-verb findings require a valid visual formatter** — a question ABOUT drawing
>    does not satisfy a competency that says draw. Source work.
> 4. **Haiku subagents extend to ALL agents reviewing sample pg output**, the §5 review campaign
>    included. Name the model that actually judged in the record.
> 6. **All three workstreams complete under the handoff** — no `H-11`. `H-06` carries the
>    capability content debt, the structural defect, and the 151 owed judgment re-reviews.
> 7. **The §6B ground-truth correction is AUTHORISED for the next session.** Sign-off is given;
>    the node ids, competency text and reason still go in the commit and evidence log (Protocol
>    5). The ruling is the sign-off, not a substitute for the record.
> 10. **DISPATCH MODEL IS HOST-RELATIVE** (owner, 2026-09-22). Ruling 4 required Haiku
>    subagents for every agent reviewing sample pg output. That was written for a Claude-hosted
>    session and its purpose was cost and rate-limit safety, not Haiku specifically. **A
>    ChatGPT-hosted agent uses **GPT-5.6-Terra on LIGHT THINKING** subagents instead.**
>    (Owner, restated precisely 2026-09-23. Earlier text in this plan and in filed records
>    abbreviates it to `gpt-terra`; that is the SAME model, not a different one. New
>    identities spell it out — `blind-attester-gpt-5.6-terra-light-<batch>-<YYYYMMDD>` —
>    because a rater family is now a recorded variable and an abbreviation that drifts is
>    how two families come to look like one.)** The principle is
>    unchanged: a cheap, separate, blind judge, dispatched never self-run, with modest
>    concurrency.
>
>    **What ruling 4 keeps, absolutely: the record names the model that ACTUALLY judged.**
>    `attested_by` is the only thing that makes §6H attester plurality and §5 reviewer plurality
>    checkable. Labelling a `gpt-terra` verdict as Haiku, or the reverse, is a false evidentiary
>    claim — not a cosmetic slip. Identity strings stay dispatcher-assigned (measured 2026-09-10:
>    three independently dispatched blind agents all converged on variations of one self-chosen
>    name, which would have silently collapsed plurality).
>
>    **NAMED CONSEQUENCE — this is a SECOND instrument variable, and it compounds with ruling 9.**
>    All 741 filed verdicts were judged by Claude models. A `gpt-terra` verdict is a different
>    rater FAMILY, not merely a different rater. The measured 88.1% inter-rater agreement (76.5%
>    on the hardest batch) is **Haiku-against-Haiku** and does NOT transfer across families;
>    cross-family agreement is **unmeasured**. Ruling 5's control deliberately held the family
>    fixed for exactly this reason, and this session measured what an instrument change can do:
>    a prevalence-weighing prompt flipped 6 of 18 clauses that two independent raters had each
>    passed. **So a cross-family NOT_PROVIDED against a Claude-era PROVIDED is not, on its own,
>    a regression** — nothing currently separates a genuine finding from a family effect. After
>    a mixed batch the corpus can differ in both STANDARD and RATER FAMILY at once, and any
>    figure drawn from it must say so. The clean experiment, if one is wanted, is ruling 5's
>    shape with family as the only variable.
>
> 9. **PREVALENCE IS NOW PART OF THE STANDARD** (owner, 2026-09-22). An Attester must weigh
>    HOW OFTEN a clause is exhibited across the samples it is shown, not merely whether any
>    one sample exhibits it. This supersedes the packet format's silence on prevalence, which
>    the limitations list had named only in words.
>
>    **Measured basis, and it is why this is a real change and not a clarification.** On the
>    same 18 clauses over 4 nodes, same packets, same Haiku model, the ONLY variable being
>    whether the prompt asked for prevalence:
>
>    | prompt | PROVIDED | NOT_PROVIDED |
>    |---|---|---|
>    | prevalence weighed | 12 | **6** |
>    | neutral (the standard the 741 filed verdicts used) | 16 | **2** |
>
>    All six clauses the prevalence-weighed dispatch failed had been ruled PROVIDED by TWO
>    independent blind Attesters each. Four flipped back under the neutral prompt. So this is
>    an INSTRUMENT effect, not rater variance, and it is large: a third of the clauses moved.
>
>    **CONSEQUENCE, stated rather than discovered later: every one of the 741 filed verdicts
>    was earned on the superseded standard.** `capability_phase2`'s current 53 is therefore a
>    number produced by the OLD instrument. Applying the new standard to a handful of nodes
>    while the rest sit on the old one would make that figure the output of two different
>    instruments at once, which is precisely the defect this plan treats as unacceptable
>    elsewhere. **So the ruling is recorded and scoped, NOT half-applied:** it takes effect as
>    a corpus-wide re-dispatch campaign, and until that campaign runs the corpus stays
>    internally consistent on the old standard and every figure from it must be read as such.
>
>    **What the campaign costs**, so it is not under-scoped the way the §5 one was: ~151 nodes
>    and ~776 pairs, ≤25 clause items per dispatch (§6G) and ≤25 nodes per identity (§6H), so
>    roughly 33 Haiku dispatches for one clean round — the same shape as the campaign that took
>    218 → 55. It touches no source, so it owes NO re-proof. Expect the finding count to RISE:
>    on this sample the new standard was stricter on 4 of 18 clauses, and a count that rises
>    because the instrument got sharper is progress, not regression.
>
>    **`batch115` (4 records, 2026-09-22) is on the neutral standard** and is the first thing
>    the campaign should replace. The prevalence-weighed verdicts for those same 18 clauses
>    were measured and deliberately NOT filed; they are in the evidence log, and they are a
>    measurement rather than evidence, exactly as ruling 5's control was.
>
> 8. **The fixed-path renderer is to be FIXED in the next session.** It is a blocker in its own
>    right, not an operating note: it has corrupted two recorded figures, in both directions
>    (§6F by −6, §5 by +1). Two halves must both be fixed — a unique per-invocation path, AND
>    `node_id` in `case_id`, because `case_id` currently omits it so ids collide across processes
>    and the existing loud guard passes while the evidence belongs to another run. The mutation
>    must target that SILENT path, not the loud `RuntimeError`. Spec in the handoff.
>
> ### ⚠ 2026-09-22 — PHASE B's ATTESTATION CAMPAIGN IS COMPLETE (superseded by the block above).
>
> Supersedes every block below it, which are kept for their reasoning. Where they
> disagree, this wins. **The campaign the two previous handoffs sent you at no longer
> exists as work**: all 144 clearable nodes have been re-attested and every dispatch is
> filed. What is left is not more attestation.
>
> **The tree is CERTIFIED** at input digest `3907ad23d1b84972` — unchanged, because the
> campaign touched no source. `tests/tree_state.py` exits 0; the ledger runs to `H-10`
> and PASSes at 3 closed / 6 open / 1 out_of_scope. `H-06` is `released @ 28400eb4`,
> still OPEN.
>
> **Red stages, re-measured 2026-09-22, each stage run ALONE:**
>
> | Stage | Count | Change |
> |---|---|---|
> | `judgment_reviews_5` | **1252** | the recorded 1253 was a POLLUTED measurement, not a change — see below |
> | `capability_phase2` | **61** | **DOWN from 218.** 54 CONTRADICTED + 7 structurally blocked |
> | `assertion_coverage_8` | 3 in 1 family (§6F) | unchanged; re-run and still INVALID against a red baseline |
>
> **What the campaign did**, in full in `HARDENING_EVIDENCE.md` (2026-09-21/22): 33
> dispatches, one blind Attester identity each, 144/144 clearable nodes, 741 fresh clause
> verdicts (687 PROVIDED / 54 NOT_PROVIDED). STALE 74 → 6, missing-options 50 → 0,
> missing-visual 27 → 1, CONTRADICTED 67 → 54. §6G integrity 0 errors and §6H plurality
> PASS throughout. No record was edited; the dispatching session authored no verdict.
>
> **CONTRADICTED fell even though 54 new NOT_PROVIDED verdicts landed.** Fresh packets
> carry render-derived visual evidence that packets built before the 2026-08-20 `_render`
> fix never did, so a large share of the old NOT_PROVIDED verdicts on medium-naming
> clauses were measuring that packet bug rather than the pipeline. Blind re-judgement
> against what now renders overturned them. Expect no such windfall a second time.
>
> **THE REMAINING 61 CANNOT BE CLEARED BY MORE ATTESTATION. Do not plan another campaign.**
> The residual splits in two, and both halves need a SOURCE edit and therefore the full
> ~3.4h re-proof chain:
>
> 1. **54 CONTRADICTED = genuine content debt** across 35 nodes, each now backed by blind
>    evidence naming the exact gap. **They are NOT one kind of work — measured 2026-09-22:
>    24 name a physical or visual MEDIUM, 30 name a verb, range or scope.** The medium 24 split
>    again, and not evenly in difficulty: ~8 are abstract medium words (`concrete`,
>    `concrete_models`, `objects`, `images`, `in_pictures`, `groups_of_objects`) where the live
>    question is whether a worded context satisfies the clause or a visual must be DRAWN — an
>    OWNER reading of MATATAG that should be ruled ONCE for the whole class, or 35 nodes will get
>    35 inconsistent calls; ~11 name a specific drawable artifact (`fraction_charts`,
>    `square_grids`, `equal_jumps_on_a_number_line`, `balance_scale`, `square_tile_array`), which
>    is unambiguous build work; and ~5 name the VERB `draw` (`draw_geometric_object`,
>    `draw_segment_of_given_length`, `drawing_the_line_of_symmetry`, `draw_effect`), which needs
>    a real draw affordance rather than a multiple-choice question ABOUT drawing — the exact
>    defect §6F's own docstring cites as its founding case. Concentrations: `objects` (3),
>    `6_7_8_and_9_multiplication_tables` (2), `concrete`/`concrete_models`,
>    `images`/`in_pictures`, `different_size`/`different_orientation`, `peso_coins_only`,
>    `write_value`, `fifties`. Each needs the artifact BUILT or the provider entry
>    DELETED. Content Rule 4 governs which: if the competency names it, building it is the
>    fix; if it does not, the entry goes. Example: `mat_g2_na_q4_3`'s competency names
>    denominators 2, 3, 4, 5, 6 and 8, and an Attester checked every fraction in all ten
>    samples and found only thirds and fifths ever render.
> 2. **7 are a STRUCTURAL HARNESS DEFECT and are nobody's content debt.**
>    `_attestation_staleness` skips a predecessor record only when EVERY
>    `(node_id, capability_id)` pair it holds is owned by a later record. Seven live
>    records each hold a pair whose capability has left the node's `requires` — `orally`,
>    `given_orally`, `arts`, `rhythmic_properties`, `visual_elements` — and those five ids
>    were measured to appear in **no** node's `requires` anywhere in the tree and in **no**
>    `CAPABILITY_PROVIDERS` entry. They are rulings nothing consults. Because
>    `attester_packets.build()` derives its items FROM `requires`, no replacement packet can
>    ever take ownership of them, so the predecessor stays in the freshness pass and
>    re-reports for ever. Editing a record is forbidden and deleting one destroys genuine
>    blind evidence. The affected nodes are `mat_g1_na_q1_9`, `mat_g1_na_q2_6`,
>    `mat_g1_na_q3_3`, `mat_g1_na_q3_6`, `mat_g1_na_q4_6`, `mat_g2_na_q2_5`,
>    `mat_g2_na_q2_8`. Full diagnosis in
>    `phase2_hardening/attestation_campaign.json` → `structural_blocker_diagnosis`.
>
>    **It is not a G1–3 artifact.** Any future grade whose `requires_ignore` grows, or any
>    `requires` id renamed after attestation, inherits a permanently un-clearable finding.
>    And because `capability_phase2` can then never reach 0, the three §6F mutations stay
>    INVALID and `assertion_coverage_8` stays red — so **the Definition of Done is blocked
>    on this defect**, not merely inconvenienced by it.
>
>    **THOSE 7 NODES WERE EXCLUDED FROM THE CAMPAIGN and were never re-attested.** Their
>    predecessor record is still their ONLY coverage, so every *required* capability on them
>    rests on evidence §6F has already ruled unusable. Re-attesting them is owed work in its
>    own right, whichever remedy is chosen, and costs no re-proof.
>
>    **THERE ARE THREE REMEDIES, not one, and the cheap-looking one was MEASURED and is a
>    trap on its own:**
>
>    * **(a) Delete the 7 predecessor records.** `validation_reports/attestation/` is outside
>      the fingerprint, so this costs NO re-proof — which makes it look like the cheap win.
>      **Measured 2026-09-22 by doing it (records moved aside, §6F run alone, then restored):
>      61 → 82, creating 25 UNATTESTED.** Deletion removes the only coverage those nodes have,
>      so on its own it makes the queue WORSE. It becomes viable only AFTER the 7 nodes are
>      re-attested, and it still means deleting filed blind evidence, which the protocol
>      discourages — so it needs an explicit owner ruling even then. What it would discard is
>      only verdicts on capabilities nothing consults, because every consulted pair would by
>      then carry a fresh verdict.
>    * **(b) Fix the supersession test** — disregard verdict pairs whose capability is not in
>      the node's current `requires`, since such a pair is a ruling no check consults, which is
>      the rationale `_attestation_staleness`'s own docstring already gives for skipping
>      fully-superseded records. Preserves every record. It is a source edit and owes a mutation
>      catching its own planted violation BY NAME, a `docs/pgen_contract.md` row in the same
>      commit (Protocol 7), and the chain.
>    * **(c) Accept it.** Then `capability_phase2` never reaches 0 and the Definition of Done is
>      unreachable by construction. State that rather than drifting into it.
>
>    **Choosing between them is the OWNER's call**, not a session's; none was taken
>    unilaterally. (b) is the one that scales, because it also immunises every future grade.
>
> **The recommended order is therefore inverted from every previous handoff.** The cheap,
> no-re-proof work is done. Everything remaining costs the chain, so BATCH IT: the
> supersession fix and as much of the 54-finding content debt as you can carry, in one
> batch, then one chain. Read trap 1 (scan all 150 anchors first), trap 2 (benchmark AFTER
> the last commit) and trap 12 (cosmetic edits cost 3.4h) before the first edit.
>
> **[SUPERSEDED 2026-09-22 (later) — THIS DIAGNOSIS IS WRONG. BOTH NUMBERS ARE CORRECT.**
> `run_all._stage_judgment_reviews_5` (run_all.py:760-764) appends ONE aggregate finding the
> module's own CLI never emits, when `FAIL > 0 or CONCERN > 0`. Measured directly on a clean
> tree, nothing else running: module = 1252, stage = 1253, `reviewed=151 PASS=14 CONCERN=93
> FAIL=44`. It is a TWO-ENTRY-POINT difference, not concurrency pollution, and it is
> deterministic. Do not hunt a concurrency bug for it, and do not 'correct' either figure —
> quote the entry point alongside the number. Full proof in `HARDENING_EVIDENCE.md`.]**
>
> ~~**The previously recorded `judgment_reviews_5` figure of 1253 was wrong, and proving it
> cost nothing.**~~ §5 reports **1252**, stable across two clean runs. `git log` shows
> `validation_reports/judgment/` untouched since the 2026-09-21 handoff commit `664fbe46`, and
> `git diff` shows NO source change under `INPUT_ROOTS` across the same range — so §5's inputs
> are byte-identical to the tree the 1253 was taken on, and a gate with identical inputs that
> is stable at 1252 cannot have legitimately been 1253. The earlier figure was measured while
> something else was running. **1252 is the number; do not "restore" 1253.**
>
> **A trap was re-paid this session and its direction is new — and it cuts BOTH ways.** `validate_capability
> --phase 2` run concurrently with a running `validate_judgment` reported **55** findings;
> run alone it reported **61**, three times. Both funnel through
> `tests/frontend_renderer.py`'s single fixed path. The documented symptom of trap 11 was
> §5 CRASHING loudly; here §6F silently UNDER-reported by six. A lower §6F count is not
> progress unless it was measured with nothing else running.

> ### ⚠ 2026-09-21 EVENING — PHASE A IS LANDED AND RE-PROVED (superseded by the block above).
>
> Supersedes the morning block below, which is kept for its reasoning. Where they
> disagree, this wins.
>
> **The tree is CERTIFIED again**, on the Phase A batch. All four digest-bound artifact
> families are fresh against `3907ad23d1b84972`: 150 mutation proofs, six release shards,
> the benchmark, the frontend static render. `tests/tree_state.py` now tells you this in
> one command instead of an ad-hoc script plus a paragraph — that machinery is item 1.
>
> **All four Phase A items are done.** `H-10` is open for the first time and holds the
> interruption-safety work. §1J's reach went 21,604 -> 73,300 texts linted (×3.4) and it
> now lints hints, which it never had. §1M is a NEW stage — a stem that points at a
> display must be served with one — activated at a genuinely zero baseline after all four
> undrawn-referent nodes were given the visuals their competencies name. `scheduled` is
> therefore **17**, not 16.
>
> **Red stages, re-measured on this tree — the same three, all M2's:**
>
> | Stage | Count | Change |
> |---|---|---|
> | `judgment_reviews_5` | **1253** | **UP from 1221 (+32)** — see below |
> | `capability_phase2` | **218** — 67 CONTRADICTED, 0 UNATTESTED, 74 STALE, 50 UNADJUDICABLE, 27 other | unchanged in total |
> | `assertion_coverage_8` | 3 in 1 family (§6F) | unchanged; still unfixable by re-running |
>
> **Phase A made `judgment_reviews_5` WORSE and that is correct.** Changing a generator
> makes every review of its old output STALE, and a stale verdict is unearned. The four
> nodes that gained visuals are exactly the nodes whose filed reviews now describe content
> that no longer renders. A generator fix does not clear a §6F finding and it can create
> §5 ones. The remedy is a blind re-review, which is Phase B.
>
> **So Phase B is now the whole of the remaining work**, and nothing in Phase A shortened
> it. Start at `START HERE`'s Phase B section: the nine ripe nodes, dispatch-based blind
> attestation, `tests/attester_packets.py` and `tests/attester_file.py`. Note that
> `mat_g1_na_q4_1`, `mat_g3_mg_q1_4`, `mat_g3_mg_q1_5` and `mat_g2_mg_q4_2` have all
> changed TODAY and must be attested against what they render NOW.
>
> **Two traps this session paid for, in full:**
>
> 1. **Scan all 150 mutation anchors before running the corpus after a source batch.** The
>    run aborted at 54/150 because a batch edit moved one anchor. The scan is two seconds;
>    the abort was fifty minutes.
> 2. **Re-run the benchmark AFTER the last source commit, not before.** A commit landing
>    between the benchmark and the corpus leaves `obligation_benchmark_11` red at baseline,
>    and its mutation then scores INVALID rather than DETECTED.

> ### ⚠ 2026-09-21 — READ THIS BEFORE THE REST OF THIS SECTION
>
> Blocks dated 2026-09-16 and 2026-09-19 below are kept for their reasoning. Their NUMBERS
> are superseded here. Where any of them disagree with this block, this block wins.
>
> **The tree is CERTIFIED.** Not mid-batch, not mid-re-proof. HEAD `2d335e8c`, worktree
> clean, digest `90ed5464a45073d9`, and all FOUR digest-bound artifact families verified
> fresh against it: six release shards, the benchmark, the frontend static render, and
> 147/147 mutation proofs with 0 stale. This is the first certified tree in this plan's
> history and it is PERISHABLE — any edit under `INPUT_ROOTS` costs a ~3.4h re-proof.
>
> **What the 2026-09-19 mid-BATCH re-proof bought, and what it cost.** Running the held
> chain turned `run_all` red on FOUR stages, not three. The extra one was `count_noun_1J`,
> 8 findings, all on `mat_g2_na_q3_0` — the node the batch had just fixed. Waking the
> "5 threes" register up shipped a second defect behind the first: it was interpolated as
> a bare plural, so `b == 1` read "1 threes". The batch had landed with matrix 151/151,
> compat 13/13, render 6/6 and 739 unit tests green, and shipped the regression anyway,
> because the only gate that catches it runs in the chain that was being held. **A content
> batch separated from its re-proof is not merely unproven — it can be wrong in a way its
> own session's evidence cannot show.** Fixed at `e23a4ffe` and re-proved in full.
>
> **Red stages, all re-measured 2026-09-21 on this tree — no inherited figures:**
>
> | Stage | Count | Why it is red |
> |---|---|---|
> | `judgment_reviews_5` | **1,221** | M2 content debt. (The long-quoted 1,158 was inherited, never measured.) |
> | `capability_phase2` | **218** — 67 CONTRADICTED, 0 UNATTESTED, 73 STALE, 53 UNADJUDICABLE, 25 other | M2 content debt |
> | `assertion_coverage_8` | 3 in 1 family (§6F) | **Cannot be fixed by re-running.** See below. |
>
> `scheduled=16 completed=13 failed=3 crashed=0`. Everything else PASSes, including
> `obligation_manifest_11` (459 pairs / 4,281 discrete obligations; 6 shards covering
> 577,935 cache keys / 2,311,740 executions) and §1J at 0 findings / 9,060 samples.
>
> **`assertion_coverage_8` is NOT a broken check and re-running the corpus will never fix
> it.** The three §6F mutations come back `INVALID — the unmutated command baseline exited
> 1`. The runner REFUSED TO SCORE them, because their baseline command is
> `capability_phase2`, which is red with 218 findings. This is Mandate 5 seen from the
> wrong end: a gate whose baseline is already red cannot be distinguished from the noise it
> sits in. **Only clearing the attestation queue clears it.** Do not spend 70 minutes
> re-running the corpus expecting movement here.
>
> ### Owner rulings, 2026-09-21 — these supersede standing rules where they conflict
>
> 1. **`backend/app/practice_gen/validation/` is now EDITABLE**, lifting the read-only rule
>    in AGENTS.md File Management. Condition: every new or changed check must be shown
>    catching its own planted violation BY NAME (Mandate 1) and ship its
>    `docs/pgen_contract.md` row in the same commit (Protocol 7).
> 2. **The H-row cap is lifted.** `tests/unit/test_hardening_status.py:50` pins rows with
>    `assert ids == {f"H-0{n}" for n in range(1, 10)}`, which cannot express `H-10`. Widen
>    it to two digits, with the contract row and the test in the same commit. This is a
>    documented ground-truth limit, NOT weakening a check to pass — the distinction is that
>    the assertion encodes a typo-class constraint, not a safety property. A 2026-09-16
>    agent correctly withdrew `H-10` rather than edit this without a ruling; the ruling now
>    exists.
> 3. **A handoff can occur at ANY moment** — hardware and environment failures are outside
>    a session's control. "Must end certified" is therefore NOT the rule. **The pipeline
>    must instead accommodate arbitrary interruption**, which today it does not: see the
>    state-machinery item below. Sessions should still prefer to end certified when they
>    can.
> 4. **The whole 218-finding capability queue is one campaign**, not a nine-node errand. It
>    will span sessions and must be resumable.
> 5. **The 6 undrawn-referent nodes are to be FIXED FIRST, then gated.** Drawing the
>    referent on all 6 comes before the gate lands, so the gate's baseline is genuinely
>    zero rather than dispositioned-around (strict Mandate 5).
> 6. **Blind attestation is performed by DISPATCH to a separate agent** that has neither the
>    answer key nor the dispatching session's context. The dispatching agent never authors
>    a verdict and never re-files one.


This section supersedes every earlier "what a fresh session should do" block in this
document. Those blocks are gone; if you are reading advice about starting `H-03`, or about a
79/85/105-record corpus, or about a dirty worktree, you are reading a copy older than this
one.

### Confirm the tree before trusting any number here

```sh
git log --oneline -1                                   # expect 9dbf9ee5 or a descendant
git status --porcelain                                 # expect EMPTY
PYTHONPATH=. .venv/bin/python tests/hardening_status.py
#  -> PASS hardening_status: 9 H-row(s) valid — 3 closed, 5 open, 1 out_of_scope
```

**A SOURCE EDIT WAS MADE ON 2026-09-16 (`tests/context_semantics_inventory.py`), so the
mutation corpus and the six release receipts were re-proved after it.** The digest moved
`922b182a…` → `f4a692a8…` (256 → 257 input files). If `obligation_manifest_11` is red when
you arrive, check whether a later edit moved it again before assuming a gate broke.

**No `DATABASE_URL=` prefix is needed — this was DECIDED and implemented 2026-09-16.**

```sh
PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.run_all
```

`run_all` pins the database URL empty at import and prints what it overrode, so the
documented command is now the command the evidence is proved with. The prefix still works
and is harmless. Why it mattered: `.env` carries a live Neon URL, and on identical bytes
`test_queue_counts_all_three_bands` FAILED in 15.89s unprefixed and PASSED in 153.15s with
the variable empty — a gate whose answer depends on the operator's environment is not a gate
(Protocol 6). The pin is announced rather than silent (Protocol 3) and is covered by
`tests/unit/test_run_all_hermetic_pin.py`.

**What that did NOT do — and it was BUILT on 2026-09-16.** Pinning a URL is
configuration, not enforcement. `hermetic_database()` is still called in exactly ONE place,
`validate_grade`, and `grading_hermetic_10` is still scoped to "the graded path". What
changed is that the other stages are no longer unwatched: `StageLedger.run` now runs every
PHASE 1 stage body inside `tests.hermetic_db.no_network()`, catching `HermeticNetworkError`
ahead of the generic crash boundary so the violation is named `phase1_hermetic` rather than
folded into `stage_crashed_<name>`, and recording it as `crashed` so the stage's refs stay in
the expected set. `phase1_stage_escapes_the_network_guard` is DETECTED in the full table.

**Its blind spots are real and are named everywhere they should be** (docstring, contract row,
mutation comment, test module): the guard patches ONE interpreter, so a connection opened
inside a child of `unit_tests`, `census_7` or `behavioural_matrix` is invisible; Phase 2
stages are unguarded; loopback is allowed. And the mutation drives the real `StageLedger`
through a unit test, not a live `run_all`, because `run_all --phase 1`'s baseline is red on
`assertion_coverage_8` — it proves the guard's PLACEMENT, not that a real validator's
connection is caught. Do not describe this gate as total.

### What is true right now

**Three** stages are red and every one of them is named. Nothing is warning-only, nothing
is silently skipped, and `crashed=0`. Re-measured 2026-09-17 after the H-07/§1L M1 source edit
and its full re-proof — **the same three, unchanged**, which is the evidence that the edit
regressed nothing:
`scheduled=16 completed=13 failed=3 crashed=0 not_run=0 incomplete=0`, and the run ends on
`SOME ALL TESTS CHECKS FAILED`:

| Red stage | What it is | Whose work |
|---|---|---|
| `judgment_reviews_5` | **1,158** Phase 2 findings. Genuine content debt | M2 / step 7 |
| — | *(2026-09-18: §6F is now the ONLY surviving mutation cluster, so M2 is the sole remaining blocker in the harness. Clearing the attestation queue takes the corpus to 147/147.)* | |
| `capability_phase2` | **218** attestation findings (67 CONTRADICTED, 69 STALE, 57 UNADJUDICABLE, 25 other) | M2 / step 6 |
| `assertion_coverage_8` | **3 errors, 1 family** — §6F ONLY, since 2026-09-17 on `f293e2ff` (was 10 errors across two clusters). `mutation_proof_integrity_8` fell 33 -> 9 in the same move and `silent_path_disposition_8` now PASSes. The §8 cluster below is CLOSED; every remaining error names a §6F attestation mutation | `H-02` (remainder is M2-blocked) |

`obligation_manifest_11` was the fourth and **is green**: the six release shards were re-run
on 2026-09-17 against the current digest and `obligation_release_shards_11` reports 576,315
cache keys / 2,305,260 executions with no overlap, `obligation_benchmark_11` PASS alongside
it. Read trap 9 before you edit anything, because that green is bound to an exact source
digest — and note that trap 9's cost model was **incomplete until 2026-09-17**: three
artifacts bind the digest, not two.

Everything else PASSes: unit tests (722 passed, 1 skipped), DNA, compatibility, interest invariance,
vocabulary, the behavioural matrix at 151/151 with zero failures, `capability_phase1`, §1J,
§1K, §9/§12, §10, §7, §11, and the two-direction tripwire.

### The two mutation clusters that cannot currently be proven

These are the whole of `assertion_coverage_8`. They need **different** fixes, and conflating
them is how the previous version of this document ended up telling readers to write
mutations that already existed.

**Cluster 1 — §6F, three mutations** (`attestation_drops_options`,
`attestation_leaks_into_phase1`, `contradicted_attestation`). Their baseline is
`validate_capability` unscoped, which exits 1 on the 218 genuine attestation findings, so
every proof is rejected for a red baseline. They **cannot** be scoped to `--phase 1`: that
band never executes a §6F check, so the plant would SURVIVE while the command merely looked
narrowed, which is worse than the red. **Owner ruling 2026-09-16: name them, do not
allowlist them.** These three gates were built against an already-red baseline, which is the
hazard Mandate 5 exists to name. They become provable when the attestation queue clears —
i.e. this cluster is downstream of M2, not of any harness work.

**Cluster 2 — §8, eight mutations — CLOSED 2026-09-17 on `f293e2ff`. The text below is kept as the record of the deadlock and of how it was broken; it is no longer live work.** All eight now run `pytest tests/unit/test_coverage_selfcheck.py`, which drives the REAL `validate_coverage_tagged` over the REAL tree with ONE seam stubbed, `_proof_state`, and all eight score `base=0 planted=1` in a full table run (143/146 detected, was 135/146). The recommended close below was the one taken. TWO things the deadlock had hidden, both now fixed: `coverage_map_gap` anchored on the `worker_crash` allowlist entry, which no longer exists — the allowlist shrank 29 -> 11, so that plant matched ZERO lines and could never have landed even against a green baseline (Mandate 2's other cause, invisible because the runner rejects on the baseline BEFORE it plants); and `source_edited_without_reproof` had to be re-aimed at the digest comparison in `mutation_proof.verify_proof`, because no unit test can hold its end-to-end direction still. NAMED TRADE: §8's EXECUTION accounting is stubbed out and stays provable only against a green live corpus. Original description follows.

**Cluster 2 — §8, eight mutations** (`allowlist_keeps_a_paid_debt`,
`allowlist_names_a_phantom_label`, `contract_check_declares_no_phase`, `coverage_map_gap`,
`mutation_asserts_an_unknown_label`, `silent_handler_without_a_disposition`,
`source_edited_without_reproof`, `undeclared_check_reports_itself`). This is a genuine
**self-reference deadlock**, and it is the most interesting unsolved problem in the harness:
their baseline IS §8, §8 is red because their labels are unproven, and their labels are
unproven because the baseline is red.

**Do not just re-run them.** The documented delete-and-rerun remedy was executed on
2026-09-16 and **3 of 4 attempts stayed INVALID**; only `declarations_out_of_sync` came back
DETECTED, and only because its command was already `validate_capability --phase 1`.
Recommended close, not yet attempted: drive these eight through a unit test against a
**stubbed** coverage state rather than the live validator — exactly the move H-03's contract
row already names as its own accepted blind spot for the stage-ledger mutations. That trades
"proved against the real gate" for "proved at all", so record the trade in the contract row
when you make it.

### Recommended order of work

1. ~~**`H-04`'s release sweep**~~ — **DONE 2026-09-16.** Six shards executed sequentially on
   four workers, 9,311.991s aggregate (+1.23% against the repaired 2.555h projection), 0
   failures, `release_status=complete receipts=6`. The row is closed with four named
   residuals. **Re-running it is the price of any future source edit** — see trap 9 — so
   whoever next touches `INPUT_ROOTS` should batch every edit, then re-run:
   ```sh
   PYTHONPATH=. .venv/bin/python tests/obligation_executor.py --tier release \
       --workers 4 --shard-count 6 --shard-index N        # N = 0..5, ~25.5m each
   PYTHONPATH=. .venv/bin/python tests/obligation_executor.py --tier verify-release
   ```
2. **`H-07` / §1L (plan step 3A) — M1 DONE 2026-09-16; M2–M5 remain the largest unstarted
   body of work in this plan.** `tests/context_semantics_inventory.py` now produces
   `validation_reports/phase2_hardening/context_semantics_inventory.json`: **843 sources in
   four families, 0 unmapped live, 0 unreviewed frames, measured over 35,256 renders with 0
   errors**. M1's acceptance is met. `§1L` remains **deliberately absent** from
   `docs/pgen_contract.md` and `_manifest.CHECK_PHASE`, and must stay absent — the inventory
   is what measures the red baseline that forbids the row (7 role mismatches, 4 reproduced
   violations). Adding a §1L row now is precisely the Mandate 5 hazard.

   **What it found, all rendered rather than reasoned:** `sub_removes` is the only template
   that makes `{place}` *hold* objects, while the bank declares every `places` entry a
   `location` (127 eligible nodes, 55 affected live entries) — `A mountain has 10 sheep …
   left in the mountain?` (`mat_g1_na_q3_3` seed 13). Four measurement templates require
   `measurable_attribute` from slots supplying `countable_object`. `A arena has 10
   basketballs` is article/noun disagreement that **no current gate catches** (§1J checks
   count/noun only). And `dna/base.py:208` silently rewrites the themed object `baskets` to
   **`figs`** *after* the `NOT_YET_KNOWN` filter has run, so the cue promises baskets, the
   stem delivers figs, and a word in no vocabulary list reaches a learner — 3 firings
   measured, 3 contradictions, across all three grades.

   **`CSI-R4` was RULED ON 2026-09-17 and is closed:** *"'figs' is fine for any grade level.
   As long as a substituted word is something that would normally fit in a typical 'basket',
   then the substituted word is ok."* Keep the substitution. The ruling supplies the declared
   rule §1L needs here — **an object placed inside a container frame must plausibly fit that
   container** — and it *widens* the work rather than ending it: the hard-coded rule fires only
   for the literal string `baskets`, so `One basket has 28 hamster cages` and `There were 10
   jars in a box` still render. The end state is a declared containment rule over every
   container-like object, not a second hard-coded string. **The inventory JSON still reads
   `CSI-R4: OPEN`** because its text lives in `tests/context_semantics_inventory.py`, under
   `INPUT_ROOTS`; recording a behaviour-free annotation there costs a ~3.7h re-proof, so per
   trap 9 it is batched with the next source edit under this row.

   **Next (M2):** `CSI-R1…R3` remain the owner's, not the next agent's. Do not hand-patch
   V2–V4: the correct fix *is* the §1L capability step 3A defers. Read the inventory's three named limitations before
   trusting any liveness number in it — `observed_live_renders == 0` does **not** mean dead
   (`meas_object` is statically eligible on 130 of 151 nodes and was observed 0 times), and
   144 sources sit at `liveness: "UNRESOLVED"` for that reason.
3. ~~**`H-08`'s five uncovered registrations**~~ — **DISPOSITIONED AND GATED 2026-09-18 on
   `e49b0cb4`.** All five now carry a required disposition in
   `validate_render.UNREACHABLE_REGISTRATION_DISPOSITIONS`, enforced in BOTH directions by
   `renderer_registration_disposition_12` (undispositioned registration fails; a disposition
   naming something no longer unreachable fails as stale). Measurement CORRECTED the earlier
   description of all five as legacy/dead: `Categorize`, `RuleDiscovery` and `SortOrder` are
   dead routes with no emitter on any surface, but `BalanceScale` (15 payloads) and
   `TenFrame` (18) are LIVE on the intro surface, so deleting them would have broken a
   student-facing route. Pointer geometry on `NumberLine`/`BarChart` remains a named blind
   spot; jsdom cannot prove it and it must not be described as covered.

   **THE ROW IS STILL OPEN, AND ON PURPOSE.** H-08's own finding — "nothing executes the
   React components" — remains literally TRUE of the intro surface.
   `/api/matatag/intro/{node_key}` is live, serves 24 nodes, and its cards are drawn by ~25
   inline `vt === '...'` branches in `frontend/src/App.jsx` emitting **29 distinct visual
   types**, most with no `renderUtils` registration at all. `tests/frontend_suite.py` never
   loads `App.jsx`. So §12 covers the PRACTICE registry only, and those renderers are today
   exactly as unexecuted as the practice ones were before H-08 began. Closing H-08 on the
   practice half would describe a half-covered gate as total. Owner-ruled 2026-09-18 to be
   NAMED rather than closed; building the coverage is a new blocker and needs an H-row,
   which is the owner's call (see the two-digit-row conflict below).

   Found while measuring, NOT fixed, because a DNA edit belongs to its own change:
   `comparing_ordering` declares `visual_home='SortOrder'` and `missing_number` declares
   `visual_home='BalanceScale'`, but `base_generator.py:630` reads `visual_home` only when
   `dna_type == 'visual_read'` and both DNAs are `algorithmic`. Observed on real generated
   problems — `visual_type=None` at every seed tried — so both declarations are measured
   no-ops. A future agent adding `visual_home='X'` to an algorithmic DNA gets silence.
4. **M2 content work** (steps 6 and 7) — the 218 attestation findings and the 1,158 review
   findings. This is the bulk of the remaining project and it unblocks §6F cluster 1.
   **The 151 fresh blind re-reviews are owed and are now countable.** See below.
5. ~~**The Phase-1-wide hermeticity gate**~~ — **DONE 2026-09-16**, together with trap 10's
   fix, deliberately batched so the pair cost one corpus re-run and one sweep between them
   rather than two of each. Its blind spots are named above and must not be read as closed.
6. **`H-06`'s remainder** and the §8 deadlock (cluster 2) as capacity allows.

### The review corpus: what was decided, and what you must not do

All 151 filed reviews are v1 (`schema_version: None`); the validator requires v2, so all 151
are unadjudicable. A field-level v1→v2 migration was considered on 2026-09-16 and **refused
as impossible in principle**: v2 demands per-sample contextual-validity verdicts, exact
clause coverage and dispatch-bound provenance that no v1 reviewer was ever asked for, so
populating those fields means authoring judgments nobody gave. That is the fabrication that
cost 151 reviews their standing in tick A (`6d8385f`), and it would be undetectable
afterwards because the forged fields would be internally consistent.

Owner ruling: **preserve as leads, re-review for evidence.** The prior verdicts live in
`validation_reports/phase2_hardening/legacy_review_queue.json`, marked `adjudicable: false`
at the top level *and per node*, with per-facet detail so the queue says what to look at.
Rebuild it with `PYTHONPATH=. .venv/bin/python tests/legacy_review_queue.py --write`.

Use it to **prioritise** re-review. Never cite it as evidence, never copy a v1 rationale into
a v2 review, and note that a v1 `PASS` records only that someone once wrote PASS — tick A
found template rationales in that corpus.

### Traps, all of them measured

1. **Any edit under `mutation_proof.INPUT_ROOTS` invalidates the entire 145-record corpus.**
   `INPUT_FILES` includes `docs/pgen_contract.md`, so **editing the contract invalidates
   every proof.** The 2026-09-16 session had to run the corpus end to end twice for exactly
   this reason. Batch all edits, then run the table once:
   `DATABASE_URL= PYTHONPATH=. .venv/bin/python tests/mutation_harness.py` (~70 min).
2. **`source_edited_without_reproof` self-poisons.** During a full run the corpus is
   legitimately mixed, so §8's baseline is red with the very marker this mutation expects and
   the runner correctly refuses to score it. Its own failed record then keeps the baseline
   red forever. The remedy is to delete the record and re-run alone — but see cluster 2: on
   2026-09-16 that remedy no longer sufficed, so treat this as part of the deadlock rather
   than a one-line fix.
3. **A surviving mutation has two causes and you must tell them apart by instrumenting the
   real path** (Mandate 2). All three genuine survivors of the 2026-09-16 run had *different*
   causes: one broken check, one plant aimed at a field the check never reads, one plant whose
   exception type collided with a dispositioned limitation. Reading the validator would have
   misdiagnosed all three. Render the sample, print the value, prove the planted bug arrives.
4. **`--only` cannot validate a fixture pinned by other mutations.** A fixture invalidated by
   same-session content work only shows up in the FULL table run.
5. **A scratch script importing `run_all` needs an `if __name__ == "__main__"` guard**, or
   every process-pool worker re-runs Phase 1.
6. **Do not run anything heavy concurrently with `run_all`.** `tests/frontend_renderer.py`
   writes to one fixed path, `local_only/scratch/frontend_packet_render/{corpus,result}.json`,
   with no PID, no uuid and no lock, and six call sites funnel through it. Running the unit
   suite alongside `run_all` on 2026-09-16 made §5 CRASH with
   `renderer returned active evidence for [~400 packets], expected [5]` — one invocation
   consumed evidence another produced. §5 completes cleanly when run alone. **This is unfixed
   and is a real defect, not merely an operating note:** the loud outcome is a crashed gate,
   the quiet one is wrong visual descriptions attached to review packets.
7. **Never assert `unit_tests` on a mutation that drives a single test file.**
8. **Every `§` token in `docs/pgen_contract.md` is scanned as a contract reference**, prose
   included.
9. **The release sweep must be the LAST source-affecting act of a session.** Each shard
   receipt records `source_input_digest()` — the same `INPUT_ROOTS` digest the mutation
   corpus uses — and `release_receipt_findings` fails every receipt whose digest is stale
   (`tests/obligation_executor.py`, the `source/input digest is stale` finding). So an edit
   to `backend/app`, `tests`, `scripts`, `data`, `frontend/src`, `docs/pgen_contract.md` or
   `docs/testing_pipeline.md` **re-reds `obligation_manifest_11` and costs another 2.59h**.
   Measured 2026-09-16: creating one file under `tests/` moved the digest from
   `b9c75027…` to `b96e7962…`. This is correct behaviour for a release gate — it certifies
   bytes, not intentions — but it means the recommended order above is only valid for a
   session that makes no source edits. **Do the hermeticity gate, or any other `INPUT_ROOTS`
   work, BEFORE the sweep, never after.**

   **THE COST MODEL ABOVE WAS INCOMPLETE, corrected 2026-09-16 by paying it.** A source edit
   invalidates **three** artifacts, not two. Besides the 146-record corpus and the six shard
   receipts, `validation_reports/phase2_hardening/obligation_benchmark.json` binds the same
   `source_input_digest()`. Adding `tests/context_semantics_inventory.py` moved the digest
   `922b182a…` → `f4a692a8…` (256 → 257 input files) and produced a **twelfth** surviving
   mutation, `obligation_benchmark_outlives_source §11`, which belongs to neither documented
   cluster. It survived for cluster-1's reason, not because the check broke: its
   `baseline_must_not_contain=["FAIL obligation_benchmark_11"]` cannot hold while the
   benchmark is stale. Diagnosed by running the real check, per Mandate 2:
   ```sh
   $ ...validate_obligations --only benchmark     #  FAIL obligation_benchmark_11: source/input digest is stale
   $ ...tests.obligation_executor --tier benchmark --sample-size 1000    # 15.7s, failures=0
   $ ...validate_obligations --only benchmark     #  PASS obligation_benchmark_11
   ```
   It is cheap — **15.7 seconds**, against ~70 min for the corpus and ~2.5h for the sweep —
   but a session that re-runs only the two documented artifacts is left with a survivor it
   will mistake for a broken gate. **Re-run the benchmark FIRST, then the corpus, then the
   sweep.**

   **AND THERE IS A FOURTH, found 2026-09-18 under H-08.**
   `validation_reports/phase2_hardening/frontend_static_render.json` also carries
   `source_input_digest`, and `frontend_artifact_fresh_12` reds when it is stale. `run_all`
   does NOT regenerate it — that module contains no reference to it at all. It currently
   survives a source edit only INCIDENTALLY, because five mutations run `tests.frontend_suite`
   as their command and rewrite it as a side effect of the corpus run. So a session that
   edits source and re-runs only the three documented artifacts gets §12 current by accident
   rather than by design, and if those five mutations were ever scoped or removed, an edit
   would leave §12 stale with no documented remedy. Regenerate it explicitly, after every
   source edit and before the corpus:
   ```sh
   DATABASE_URL= PYTHONPATH=. .venv/bin/python tests/frontend_suite.py   # ~10s
   ```
10. **FIXED 2026-09-16, kept as the record of a hole that reported green.** The ledger's
   disk→rows artifact check could not see the release receipts.
   `tests/hardening_status.py::_unclaimed_artifacts` walks `ARTIFACT_DIR.iterdir()` and
   skips anything that is not a file, while the executor writes to
   `validation_reports/phase2_hardening/obligation_release_shards/` — a **subdirectory**.
   So the six most expensive artifacts in the plan directory are exempt from the exact
   two-direction check built on 2026-09-16 to stop evidence going unclaimed; it is the H-08
   shape, one directory level down. H-04 names the six receipts individually in
   `proof_artifacts` so the rows→disk direction (which uses `.exists()`) does bind them,
   but that was a manual patch over a blind spot, not a fix. It now recurses with `rglob`,
   a row may claim a whole directory, and exemptions are keyed to the path relative to the
   artifact directory so a nested file cannot inherit a top-level exemption by name. Proved
   by planting an unclaimed file in the receipts subdirectory and watching it be named.
   **The lesson outlives the fix:** this was found by READING the check, never by the check
   firing — a gate with a hole in it reports green through the hole, so `iterdir()` in any
   other reconciliation is worth the same suspicion.

### Rules this handoff will not let you skip

- **The Definition of Done is an executed `run_all` with its output shown.** It is currently
  **NOT met** and this document does not claim otherwise. Do not report a green subset as
  completion, and do not describe Phase 1 as green while `assertion_coverage_8` and
  `obligation_manifest_11` are red. (As of 2026-09-16 `obligation_manifest_11` is green;
  `assertion_coverage_8` is not, so Phase 1 is still not green.)
- **Claim an H-row before starting it and release it on commit.** The lock is enforced from
  five directions now, including that a session identifier embedding an H-row token must
  embed *its own* — that check exists because the H-08 worker claimed H-07, leaving the
  untouched row reading as live work and the nearly-finished row reading as unstarted.
- **Every artifact in `validation_reports/phase2_hardening/` must be claimed by some row's
  `proof_artifacts`.** The disk→rows direction is enforced; an unclaimed artifact fails the
  gate.
- **Never weaken a check to make it pass.** If a gate is red, the bug is in the pipeline. The
  one exception is documented ground-truth error, reported with node ID and justification.
- **Leave every limitation named in writing** — docstring, `docs/pgen_contract.md` row, and
  the evidence log. A gate described as total is how the next agent stops looking.
- **File an Evidence section** in `validation_reports/HARDENING_EVIDENCE.md` with the exact
  commands, verbatim output, and seeds for anything found or fixed.
