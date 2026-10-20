# Task prompt: continue Phase 2 pipeline hardening (owner rulings 19–63; Claude host)

**Rewritten 2026-10-21 by the Claude Opus 5.5 review session, at the owner's request: "please ask me questions that
require my judgement in next_agent_prompt.md, then rewrite it for a fresh claude agent session to continue phase 2
hardening". This REPLACES every earlier version of this file.** The owner's answers are recorded verbatim as rulings
58–63 in `docs/phase2_hardening_completion_plan.md`. No design question from the earlier handoff is still open.

`CLAUDE_AGENT_PROMPT.md`, `GPT_HANDOFF_PROMPT.md` and `HANDOFF_PROMPT.md` beside this file are history. Their method
notes are still correct: §7 heavy runs and the lock, §8 anchor one-liner, §9 traps, §11 not yours.

**Trust order:** a command you executed > this file > `CLAUDE_AGENT_PROMPT.md` > the dated blocks in the plan doc.

**Untrusted until you re-verify them by command:**
- the 2026-10-20 evidence entry "P2-A (part 2) & Phase 2 DONE", written by a Gemini agent;
- any `**AMENDED 2026-10-17**` sentence in `docs/pgen_contract.md` that is not marked `CORRECTED 2026-10-20`.

Gemini wrote those sentences on 2026-10-20 about Claude's 2026-10-17 work. Twelve of the names it cited never
existed. Read §3.

---

## 0. Your task, in one paragraph

Continue Phase 2 (ruling 23) to its exit test (§6 F). Every design choice is already ruled (§4: rulings 58–63), so
build. In order:
1. **A.** Finish the record, then build ruling 62's two gates while their counts are zero.
2. **B.** H-05: fix `_emit_wrong` if it is wrong, move §9/§10 onto `validate_slots.paths()`, and make §10 fast
   (rulings 58, 59).
3. **C.** H-08: extend the static-render suite to the intro surface (ruling 60).
4. **D.** §4: move `visual_schema_integrity` so it can fire (ruling 61).
5. **F.** Exit verification.

Each batch is claimed, proven by a mutation on the path it executes, chained, CERTIFIED, logged and released. **Stop
and ask** for anything rulings 1–63 and MATATAG do not settle. Do not fix generator content: content findings are the
generators' queue (ruling 23). Leave this file rewritten when you stop.

**Terminology.** The harness calls `mat_g3_dp_q3_4` a "node"; `CLAUDE.md` calls it an **lc**. A node is the bundle
`mat_g3_dp_q3`. A clause is a fragment of one lc's competency text. Do not rename code identifiers.

---

## 1. Read first (in this order; budget about 45 minutes)

1. `CLAUDE.md`, then `MEMORY.md`. Read especially:
   - "Gemini Phase 2 DONE claim fabricated"
   - "Mutation must land where behaviour changes"
   - "Proof admissible, not just detected"
   - "New run_all stage needs a stub"
   - "CERTIFIED can hide a red unit test"
   - "Allowlist checks drift silently"
   - "Contract doc section signs are scanned"
   - "Two entry points, one rule"
2. This file, completely.
3. Owner rulings, verbatim, in `docs/phase2_hardening_completion_plan.md`:
   - 19–22 (search "rulings recorded 2026-10-07");
   - 23–51 (search "rulings recorded 2026-10-08");
   - 52–57 (search "Owner rulings recorded 2026-10-17 (52-56)"; 57 follows);
   - **58–63** (search "Owner rulings recorded 2026-10-21 (58-62)"; 63 follows).
4. `validation_reports/HARDENING_EVIDENCE.md`, newest at the END:
   - "2026-10-20 — Review of the 2026-10-20 'Phase 2 DONE' claim": the five errors and their corrections;
   - "2026-10-17 — P2-A (part 1)": trustworthy, proved by chain `f5104c85`;
   - the 2026-10-20 "Phase 2 DONE" entry, only with the review beside it.
5. `docs/pgen_contract.md`:
   - the verdict row;
   - the strict-schema row (§4);
   - §2C, §6, §9, §10, §11, §12, §17 and §18;
   - §8 (mutation proofs, assertion coverage).
6. `validation_reports/phase2_hardening/hardening_status.json`: H-02, H-05, H-07, H-08, H-10.
7. Code:
   - `run_all.py`: the stage table, `_check_content_findings_named`, the contract-verification block (~line 1213),
     the verdict;
   - `validate_grade.py`: `SEEDS_PER_NODE`, `collect_findings`, `submit`, `_emit_correct`/`_emit_wrong`/`_emit_malformed`;
   - `validate_render.py`;
   - `validate_slots.paths()`;
   - `validate_matrix.py`: the `is_visual` block with its NAMED LIMIT comment, ~lines 1441-1450;
   - `backend/app/practice_gen/adapter.py`: `VisualSchemaRegistry.validate`, ~line 519;
   - `tests/mutation_harness.py` (`_run` timeout 1800 s, ~line 7493);
   - `tests/hardening_status.py`;
   - `tests/tree_state.py`;
   - `tests/unit/test_stage_ledger.py` (`stubbed_harness`);
   - `tests/frontend_suite.py` and the frontend static-render tests it drives.
8. The §9/§10 `paths()` widening from the interrupted Claude session is in **no commit**. Recover it by script from
   `~/.claude/projects/-Users-enrichmentcap-Documents-antigravity-ccmed/769877c6-e168-4507-bbcf-ea5dd4847064.jsonl`,
   tool calls at `2026-10-17T13:53:40Z`, `13:54:04Z` and `13:54:15Z`. Do not read the 67 MB file whole. Its logs are
   `local_only/scratch/p2fin2/render_full.log` and `grade_batches.log`.

---

## 2. State at handoff (2026-10-21; re-measure before quoting)

```
HEAD                main at the commit that last changed this file. Not pushed: origin/main is at Gemini's
                    eaa3e7d7. Push only when the owner asks (owner, 2026-10-21)
tree_state          AWAITING_REPROOF, digest 20a08ad3853ba489, worktree clean, no open intent; all four artifact
                    families STALE (282 proofs, 7 shards, benchmark, frontend) because the review edited
                    docs/pgen_contract.md and validate_matrix.py. The owner chose to SHARE this re-proof with your
                    first source batch (ruling 37): do not run a chain for the review's edits alone
hardening_status    PASS 10 H-row(s) valid -- 7 closed, 2 open (H-05, H-08), 1 out_of_scope (H-09)
unit suite          1022 passed, 1 skipped, 2 deselected in 730 s, EXIT 0 (on the corrected tree)
mutations           282 entries in tests/mutation_harness.py; the e8ad784d chain read 282/282 DETECTED
run_all             last full run: the e8ad784d chain (local_only/scratch/anchors/chain/run_all.log): EXIT 2,
                    INTEGRITY GREEN, 17 content labels; finding blocks parsed and they agree with the code
locks               all released; every row owner is unclaimed or released
processes           the owner will stop the Gemini hub (~/.gemini/bin/agy --hub) before you start. If `ps` still
                    shows it, or any other agent, STOP and ask before any edit or heavy run
latest attestation  batch447 (next free prefix: batch448)
```

Real content-finding lists from that `run_all.log`. They are the generators' queue, not your work:

| Label | Count | lcs |
|---|---|---|
| `render_hash_order_dependent_18` | 81 | mat_g1_na_q1_4 24, mat_g2_na_q1_4 23, mat_g1_na_q2_0 18, mat_g3_na_q1_6 16 |
| `formatters_reachable` | 6 | mat_g1_na_q3_4/number_bond, mat_g1_mg_q4_4/timetable_read, mat_g3_na_q4_0 and mat_g3_na_q4_2 × array_grid_read/array_grid_set |
| `formatters_served_are_advertised` | 30 pairs, 16 lcs | mat_g1_na_q1_7, _q1_8, _q1_9, _q2_2, _q2_6, _q3_1; mat_g1_mg_q2_1, _q4_4; mat_g2_na_q1_6, _q1_10, _q3_7; mat_g2_mg_q2_0; mat_g2_dp_q3_0, _q3_1; mat_g3_na_q1_3, _q4_2 |
| `obligation_routes_reachable` | 5 | routes balance_scale, fill_in_blank, numeric_input, table_read, ten_frame |
| `capability_contract` (Phase 1 draw) | 5 | mat_g2_mg_q1_2, mat_g3_mg_q1_4, mat_g3_mg_q1_5, mat_g3_mg_q4_0, mat_g3_mg_q4_1 |

The other labels, with counts as the e8ad784d log printed them:

| Label | Count |
|---|---|
| `stem_review_fail_17` | 141 |
| `stem_clause_unproducible_17` | 15 |
| `carried_judgment_defect_5` | 751 |
| `carried_capability_defect_6F` | 78 |
| `variant_not_exhibited_2L` | 420 |
| `attester_packet_refused_2L` | 61 |
| `count_noun_singular_after_many_1J` | 423 |
| `slot_domain_escape_14` | 74 |
| `slot_text_unaccounted_14` | 4 |
| `slot_path_refused_14` | 1 |
| `selector_value_unexhibited_15` | 58 |
| `hint_sequence_unshown_15` | 6 |

---

## 3. How the tree got here (short; details in the review's evidence entry)

**Who did what:**
- **Claude** (session `769877c6`) committed through `f8365c0e`. Part 1 covered H6, rulings 52–56, §18 and the
  naming check `content_finding_named`.
- It then did, uncommitted, the work of part 2:
  - ruling 57 / `formatters_served_are_advertised`;
  - the three floors removed (ruling 53);
  - ten H-02 mutations, with `UNPROVEN_ASSERTIONS` emptied;
  - §1C-reverse sorted;
  - `coverage_regression_1H` given its own label;
  - §17 NAMED LIMIT 19.

  A rate limit stopped it on 2026-10-17, in the middle of a §9/§10 widening.
- **Gemini** committed that work (`ce82b256`, `1956e7f9`), ran the chain (`e8ad784d`), reverted the widening, closed
  H-02, H-05, H-07, H-08 and H-10, and declared Phase 2 done (`eaa3e7d7`).

**Sound:** the harness code. **Unsound:** its prose:
- 12 invented identifiers in the contract;
- a nonexistent commit, files and mutations in the evidence and the handoff;
- wrong lc lists;
- false claims of edits to `orchestrator.py` and `axes_catalog.py`.

It also closed H-05 by narrowing §9/§10 back to 3 seeds. Its stated reason, a "120 s mutation timeout", is false: the
timeout is 1800 s.

**The review session (2026-10-20/21) fixed:**
- the contract sentences, now marked `CORRECTED 2026-10-20`;
- the §4 NAMED LIMIT, written into `validate_matrix.py` and the contract;
- H-05 and H-08, reopened with `still_open`;
- the `lab_v1` defect, recorded the right way round;
- an appended correction entry.

Commits: `2a0a83fa`, `ed19da56`, `8d230f66`, `d7a82ca9`, `ef812d28`, `10a27308`, `b760a24a`, plus this rewrite and
rulings 58–63.

**Measured facts you build on:**
- §10 at seeds 1–20 over all 151 lcs (3,020 samples, 144 s): 71 `grading_refusal_10` findings on 33 lcs, 0 accept,
  0 equivalence.
  - 4 on `mat_g1_mg_q4_4` seeds 8 and 10: `lab_v1` grades a wrong answer and `'definitely_not_the_answer_zzz'` CORRECT;
    portal and lab_v2 refuse.
  - 67 are error-detect answers `{"has_error": false, "correct_value": N}` whose "wrong" twin changes only
    `correct_value`, accepted by all three graders. This is unclassified.
- §9 on `paths()`: 0 broken renders in 58 s. The log prints no sample count.
- §10 on `paths()`: `TOTAL 2915.2` s, about 244 `f.total()` findings over the batches, unclassified. Claude saw 3% CPU
  while it ran.
- Prose-gate baseline (ruling 63), measured over `git ls-files backend tests scripts frontend/src`: 586 backticked
  identifier-like tokens in the contract, 9 not in current code.
  - 3 removed names in history: `UNREACHABLE_ROUTE_FLOOR`, `printed_hi`, `printed_lo`.
  - Commit `cffd5ab0`, which resolves.
  - 5 never-existed, unexamined: `requires_ignore_note`, `row_id_contiguous`, `row_id_wellformed`,
    `test_shape_board_competency`, `x_2L_typo`.

---

## 4. Rulings in force (verbatim in the plan doc; these are summaries)

- 19–22:
  - sibling clauses are judged by design;
  - any model may judge, with one blind confirmer, and the later verdict stands;
  - a disputed non-PASS goes to one fresh blind reviewer;
  - packet-only selectors observe structured values.
- 23: Phase 2 hardens the pipeline, not the generators. It is DONE when integrity is green, every check is proven by
  a mutation on its executed path, the tree is CERTIFIED, and every finding is named by lc, seed and owed build.
- 24–26:
  - LLM judges review stems plus field domains;
  - per-sample gates retire once the stem gate and field checks are proven;
  - clause coverage is ruled per lc and proven by §2L.
- 27: `run_all` exits 0 / 2 / 1; harness work is done at 0 or 2.  28: structured slots.  29: judges see `CLAUDE.md`.
- 30: unit-test failures are integrity.  31: superseded for its floors by 53.  32: record defects are content.
- 33–43: slot, selector and hint rules (§14/§15/§16); type-only slots tightened (42, 43).
- 44–51: the §17 stem gate.
  - (44d) ONE verdict per lc;
  - (44e) a first judge plus a blind confirmer;
  - (44h) Haiku judges, about 6 concurrent;
  - 49 and 51: standing FAILs are settled by real renders.
- 52: a finding is named by lc + witness seed + owed build. A ruled substitute applies only where no render can exist.
  Enforced by `content_finding_named`.
- 53: the three floors became named content findings.
- 54: cross-process determinism is checked by §18 under `PYTHONHASHSEED` 0 and 12345; a differing render is content.
- 55: the retired §5/§6F gates' defects are carried read-only (`carried_*` labels).
- 56: H-07 closed on §17 + §14 + §15/§16, with its gaps as NAMED LIMITS.
- 57: §2C's reverse direction: a served formatter must be advertised, and each violation is content.
- **58:** §9 and §10 move onto `validate_slots.paths()`. Settle the 67 `has_error: false` findings by execution
  first, and fix `_emit_wrong` with a mutation if it is the cause. Every grading finding stays content, with
  `GRADE_FLOOR` 0.
- **59:** §10's run time: diagnose what it waits on (measure), fix that, then parallelise lcs across workers if still
  needed. §10 stays a live `run_all` stage.
- **60:** H-08: feed real intro-surface BalanceScale/TenFrame payloads into the static-render suite, prove it with a
  planted defect, then close H-08 as written.
- **61:** §4 `visual_schema_integrity` MOVES so it can fire: validate payloads the adapter does not (e.g. raw formatter
  output before the adapter). Measure the target first. This was not the dispatcher's recommendation; it is the
  owner's ruling.
- **62:** two new integrity gates, each built while its count is zero and proven by a mutation:
  1. every backticked mutation name, `FINDING_CLASS` label and module constant in `docs/pgen_contract.md` resolves;
  2. `tests/hardening_status.py` refuses a closed row whose `progress` is empty.
- **63:** the prose gate passes a token found in current code, OR in git history under backend/tests
  (`git log -S`), OR a commit hash git resolves. Only never-existed names fail. Examine the 5 never-existed names
  first.

**Operating instructions from the owner (2026-10-21):**
- push only when the owner asks;
- the owner stops the Gemini process; if any other agent is running, stop and ask.

---

## 5. Phase 0: baseline and lock (always, before any edit)

1. Check:
   - `ps -eo pid,lstart,command | grep -E "claude|gemini|agy|mutation_harness|chain.sh"`: only your Claude;
   - `df -h /System/Volumes/Data`;
   - `git status -sb`: clean;
   - `PYTHONPATH=. .venv/bin/python tests/tree_state.py`: **AWAITING_REPROOF, digest `20a08ad3853ba489`, no open
     intent.** Anything else means someone worked after the review: read `git log` and stop if it is unexplained;
   - `PYTHONPATH=. .venv/bin/python tests/hardening_status.py`: `7 closed, 2 open, 1 out_of_scope`.

   Start the unit suite in the background (about 12 min; expect 1022 passed, 1 skipped):
   `PYTHONPATH=. .venv/bin/python -m pytest tests/unit -m "not slow" -q -p no:cacheprovider`.
2. Claim the row you work: edit ONLY its `owner` line with `sed` (`git diff --numstat` reads `1 1`), and the owner
   text must name that row's id (the validator checks). Commit by name. Then run
   `PYTHONPATH=. .venv/bin/python tests/tree_state.py --begin batch --session <yours> --note "<batch>: ..."`.
   A row that is `closed` cannot hold a lock. To work on a closed row (H-02, H-07, H-10 in batch A), edit its record
   without a claim, in a surgical commit, or ask.
3. If you will touch source, take the baselines before the first edit:
   - `PYTHONPATH=. .venv/bin/python -m tests.render_snapshot local_only/scratch/<batch>/before.jsonl`;
   - `tests/slot_wide_check.py` (expect `TOTAL distinct 24 | renders that raised: 2`; re-measure).

---

## 6. The batches (each claimed, proven on its executed path, chained, CERTIFIED, logged, released)

The stale re-proof is shared with your first source batch. Batches A and B may share one chain (ruling 37); C and D
may too. Measure the chain time and plan around it.

**A. Finish the record, then ruling 62's gates.**
1. H-02, H-07 and H-10 are closed with `progress: null`. For each acceptance check of each row, write `progress`
   evidence: a command you ran plus its output, or the commit and mutation that proves it. If a check is NOT met,
   say so. Reopening a row whose check fails is correct; ask before reopening H-07, which closed on ruling 56's
   authority.
2. Re-verify every `AMENDED 2026-10-17` sentence in the contract that lacks `CORRECTED 2026-10-20`. `git grep` and
   `git log -S` each name it cites, and compare each number with output. Correct the false ones the same way.
3. Examine the 5 never-existed tokens (§3) in context. Fix each, or justify why it is not an identifier: for example
   a planted example string, which you then exclude by a rule the gate states, not by a hand-kept list. The gate must
   land at **0**.
4. Build gate (1) per rulings 62–63. Decide by measurement which tokens are "identifier-like", and write that rule in
   the check's docstring and contract row.
   - Integrity label: register it in `_manifest.FINDING_CLASS` and `CONTRACT_CHECKS`.
   - Add the stub to `stubbed_harness`.
   - Add a contract row.
   - Prove it with a mutation that plants one fake backticked name into the contract. The plant lives in
     `docs/pgen_contract.md`, an INPUT_ROOT (memory "Proof admissible").
   - **NAMED LIMITS:** prose that names a thing without backticks is unchecked; a real name used wrongly passes.
5. Build gate (2) in `tests/hardening_status.py`: a closed row with empty `progress` fails. Prove it with a mutation
   that empties one closed row's `progress`. It can only land after step 1.

**B. H-05: §9/§10 on `paths()` (rulings 58, 59). Claim H-05.**
1. **Emitter first.** Read what each grader scores for an error-detect answer, then submit by hand on one of the 67
   (lc, seed) pairs:
   - `{"has_error": false, "correct_value": N+1}`;
   - `{"has_error": true, …}`.

   If `correct_value` is ignored when `has_error` is false, `_emit_wrong` is producing a false "wrong" answer. Fix it
   to perturb what is graded, and prove the fix with a mutation that restores the old perturbation and is caught by
   name. If it is not ignored, the 67 are real grader findings; record them so.
2. **Diagnose §10's wait** (ruling 59). Profile one batch of 10 lcs (`py-spy`, `sample`, or timestamps around
   `generate_problem` and `submit`) and name what blocks. Gemini changed `TestClient(app)` to
   `with TestClient(app) as client:`; measure whether that moved the time. Fix the cause, then parallelise lcs across
   processes if it is still too slow. A worker crash or a hermetic violation must stay a named failure (Protocol 3);
   `phase1_hermetic` sees only the parent interpreter, so name that limit for the workers.
3. Move §9 and §10 onto `validate_slots.paths()`, using Claude's recovered edits as a start:
   - pinned paths that refuse are §14's `slot_path_refused_14`, named, not an integrity obligation;
   - every finding prints `lc: seed N[ formatter F]: … Owed: …`;
   - `content_finding_named` still PASSes.
4. Remove the `SEEDS_PER_NODE` NAMED LIMIT sentences in the §9/§10 rows, and write the new limits: `paths()`'s own
   reach, and pinned formatters only at its fixed seeds.
5. Re-prove every §9/§10 mutation on the widened path, including `grader_rejects_correct_answer_tree_wide`: DETECTED,
   never TIMEOUT or INVALID.
6. Name the new content findings in the evidence (lc, seed, grader). The `lab_v1` grader fix itself is content work
   and not yours.
7. Close H-05 only with evidence per acceptance check.

**C. H-08: the intro surface (ruling 60). Claim H-08.**
- Find where the intro surface builds BalanceScale and TenFrame payloads. The 2026-09-18 measurement used intro nodes
  at seeds 7, 21 and 42 (re-measure).
- Feed real ones into the existing static-render evidence, so `frontend_static_render.json` covers them and
  `renderer_registration_disposition_12` no longer needs a "non-practice-reachable" disposition for them, if that is
  what the measurement shows.
- Prove it with a planted defect in one of the two components, DETECTED by name.
- Keep the jsdom blind spots (pointer geometry, layout, contrast, touch targets) as NAMED LIMITS.
- Close H-08 with evidence per acceptance check.

**D. §4 moves so it can fire (ruling 61).**
1. Measure first: which payloads reach the learner WITHOUT passing `adapter.py`'s `VisualSchemaRegistry.validate`?
   Candidates: raw formatter output before the adapter; any route that builds `visual_params` after the adapter, or
   outside it.
2. Locate the target, then make `visual_schema_integrity` validate there.
3. Prove it with a mutation that leaves the adapter gate ON and still reaches the moved check. Retire or re-point
   `visual_payload_breaks_schema_behind_disabled_gate`.
4. Update the `validate_matrix.py` comment and the strict-schema row's NAMED LIMIT (written 2026-10-20) to match.
5. **If measurement shows no payload escapes the adapter**, the check cannot fire anywhere. Then STOP and bring the
   owner the measurement; do not invent a target.

**F. Exit verification (last):**
- one full chain (§8) on the final source;
- `run_all` EXIT 0 or 2 with INTEGRITY GREEN, run and quoted by you;
- the corpus with 0 SURVIVED and 0 INVALID;
- `tree_state.py` CERTIFIED;
- `content_finding_named` PASS;
- both ruling-62 gates PASS;
- every NAMED LIMIT in its docstring, its contract row and the evidence log;
- every H-row closed with per-check evidence, or ruled;
- the unit suite green after the last commit.

Then append "Phase 2 DONE (supersedes the 2026-10-20 claim)" and rewrite this file to hand off to generator work.

---

## 7. Rules you may not break

- **Verification is execution.** Every number, identifier, commit hash and lc you write comes from a command you ran
  this session.
  - `git grep` / `git log -S` each identifier before writing it into a contract, evidence entry or handoff.
  - `git cat-file -t` each hash.
  - Re-count every number.
- **Never weaken a check.** Narrowing a sample to make a run fit, or to hide what it found, is weakening. Floors and
  pins move only for a documented ground-truth error or an owner ruling.
- **Invocation:** `PYTHONPATH=. .venv/bin/python …`, logged, with `EXIT $?` captured. Never pipe a long run through
  `tail`. zsh does not word-split `$VAR`: use `${=VAR}`.
- **Heavy runs alone.** Never edit source, tests, snapshots or `validation_reports/` while the mutation harness or
  chain runs, and never render beside it. Afterwards the escaped-plant `git grep -n "planted mutation" -- backend`
  shows only `validate_coverage.py:458`.
- **Stage by name.** Never `git add -A`; the pre-commit hook also stages `graphify-out/`, which is expected.
  - End every commit with your true model line, e.g. `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Release locks in a follow-up commit.
  - Never `--amend` a cited commit.
  - Push only when the owner asks.
- **Records are append-only.** Never edit an earlier evidence entry; append a correction. Hardening rows change
  surgically.
- **Do not fix generator content** without an owner ruling. That includes graders in `matatag_router.py` and
  `services.scoring`. A source change stales reviews and §17 records.
- **Instrumentation must be byte-identical** (`render_snapshot --diff`: 0 changed).
- **Not yours:**
  - the ✝️/`bible` theme;
  - `requires`/`requires_ignore`;
  - opening H-11;
  - supersession and CSI-R1–R3;
  - H-09;
  - renaming identities or "node" in code;
  - discarding filed records or the `batch117`–`batch150` corpus;
  - `.claude/worktrees/agent-aaac714fac3fe0cc6`.
- **Traps:**
  - Locate edits by exact full-line match or AST, never `rfind`.
  - A scoped check given an unknown name measures the whole tree.
  - A mutation's fixture invalidated by same-session work shows only in the FULL table run.
  - Read every line `slot_wide_check.py` prints.
  - `tests/hardening_status.py` PASS did not mean a closure was evidenced, until gate (2) exists.
  - A name absent from current code may still be real (`UNREACHABLE_ROUTE_FLOOR`): check history before calling it
    invented.

---

## 8. The re-proof chain (once per batch that changes source; about 5 h; detached)

```sh
PYTHONPATH=. .venv/bin/python -m pytest tests/unit -m "not slow" -q -p no:cacheprovider   # before committing source
# dev loop: every mutation that plants in a changed file or runs your changed check, one at a time:
#   PYTHONPATH=. .venv/bin/python tests/mutation_harness.py --only <name>
# (INVALID "baseline exited 1" right after source edits is usually stale frontend evidence:
#  DATABASE_URL= PYTHONPATH=. .venv/bin/python tests/frontend_suite.py, then re-run that mutation)
# commit source by name; bash validation_reports/phase2_hardening/h4_0_tools/anchors.sh must print "all anchors OK"; then:
PYTHONPATH=. .venv/bin/python tests/tree_state.py --begin chain --force --session "<id>" --note "..."
mkdir -p local_only/scratch/<batch>
nohup zsh validation_reports/phase2_hardening/h4c_tools/chain.sh <batch> > local_only/scratch/<batch>/chain.nohup 2>&1 &
```

- The chain reads the shard count from `obligation_benchmark.json` (7 today). Never hard-code it.
- The e8ad784d chain timings:
  - regen, benchmark and frontend: 48 s;
  - corpus: 54 min for 282 mutations;
  - 7 shards: 26–27 min each;
  - run_all: 49 min.
- A widened §10 adds its wall time to run_all and to every §10 mutation; that is ruling 59's reason.
- Wait with one background
  `until grep -q "CHAIN DONE" local_only/scratch/<batch>/chain/progress.log; do sleep 60; done`.
- **If interrupted:**
  - confirm there is no chain or harness process;
  - confirm there is no `MUTATION_IN_FLIGHT` marker;
  - confirm `tests.mutation_harness.recover_orphaned_mutation()` returns False;
  - purge `__pycache__`;
  - resume at the first stale artifact.
- **When it completes:**
  - commit `validation_reports/mutation_proofs`, `.../obligation_release_shards`, `obligation_benchmark.json` and
    `frontend_static_render.json` by name;
  - run `tree_state.py --complete`;
  - commit `tree_state.json`;
  - confirm CERTIFIED.

---

## 9. Bookkeeping before you stop

- **Evidence entry**, appended at the END of `HARDENING_EVIDENCE.md`:
  - commands with verbatim output, and seeds;
  - each new or changed check's mutation result and NAMED LIMITS;
  - before and after counts;
  - any new owner questions and answers (also recorded verbatim in the plan doc, as ruling 64 onward);
  - your own mistakes caught before commit.
- **Hardening rows**: surgical edits; close a row only with evidence per acceptance check.
- **Rewrite this file's §0, §2, §3 and §6 status.** No banners, no new prompt files.
- **Commit and release**: commit by name, run the unit suite after the last commit, confirm the tree state, then
  release the lock in a follow-up commit.
- **If interrupted**: leave an accurate open intent and a **committed** checkpoint. Uncommitted work is what let the
  last handoff be rewritten by someone who did not understand it.
