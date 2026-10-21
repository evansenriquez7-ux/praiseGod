# Task prompt: generator work on a hardened pipeline (Phase 2 DONE 2026-10-21; owner rulings 19-65)

**Rewritten 2026-10-21 by `claude-opus-5-5-p2c-20261021` (Claude Opus 5.5) at the end of Phase 2. This REPLACES every
earlier version of this file.** Phase 2 (harden the testing pipeline, owner ruling 23) met its exit test on
main at the commit that last changed this file. Read the evidence entry "2026-10-21 — Phase 2 DONE (supersedes the 2026-10-20 claim)" at the END of
`validation_reports/HARDENING_EVIDENCE.md`. The 2026-10-20 "Phase 2 DONE" entry above it was withdrawn by the review
and is not the basis of anything.

`CLAUDE_AGENT_PROMPT.md`, `GPT_HANDOFF_PROMPT.md` and `HANDOFF_PROMPT.md` beside this file are history. Their method
notes are still correct: heavy runs and the lock, the anchor one-liner, the traps.

**Trust order:** a command you executed > this file > the evidence entry it names > older handoffs.

---

## 0. Your task, in one paragraph

Fix the problem generators. The work queue is `run_all`'s content findings (exit 2): every finding names its lc, a
witness seed (or ruling 52's substitute) and what to build. Generator work is DONE when `run_all` exits **0** (CLAUDE.md
Definition of Done). The harness is not yours to edit while you do it: `backend/app/practice_gen/validation/` and
`docs/pgen_contract.md` are read-only for a generator task (CLAUDE.md File Management). If you find a harness defect, stop
and report it to the owner; a defect in a check costs every node that check certifies. Push only when the owner asks.

## 1. Read first

1. `CLAUDE.md`, then `MEMORY.md`.
2. This file.
3. The 2026-10-21 Phase 2 DONE evidence entry (end of `HARDENING_EVIDENCE.md`).
4. Owner rulings 19-65 in `docs/phase2_hardening_completion_plan.md`. 64 and 65 are the newest: search
   "Owner rulings recorded 2026-10-21 (64-65)".
5. `docs/pgen_contract.md`: the rows for whatever label you work on.

## 2. State at handoff (re-measure before quoting)

```
HEAD                main at the commit that last changed this file (main; not pushed -- origin/main is Gemini's eaa3e7d7; push when the owner asks)
tree_state          CERTIFIED, digest af81fd104e626bf0 (final chain p2cCD, artifacts 1c0ec09a), worktree clean, no open intent
hardening_status    PASS 10 H-row(s) valid -- 9 closed (each with per-check `progress`), 1 out_of_scope (H-09)
unit suite          run on the tree of the commit that added this line; its result is recorded by the next commit (below the evidence entry and here)
mutations           287 in tests/mutation_harness.py; the p2cCD chain read 287/287 DETECTED, 0 SURVIVED, 0 INVALID
run_all             EXIT 2, INTEGRITY GREEN, 18 content labels (local_only/scratch/p2cCD/chain/run_all.log)
locks               all released; no open tree_state intent
```

## 3. The generator queue (final run_all, local_only/scratch/p2cCD/chain/run_all.log; counts parsed from its finding blocks)

| Label | Count | Notes |
|---|---|---|
| `carried_judgment_defect_5` | 751 | frozen §5 defects; each clears when its render changes, then the lc owes a §17 re-judgment |
| `count_noun_singular_after_many_1J` | 423 | count/noun agreement in rendered text |
| `variant_not_exhibited_2L` | 420 | a declared variant that never reaches the render: build it or undeclare it (Content Rule 4) |
| `stem_review_fail_17` | 141 | standing §17 stem FAILs; each names the failing families |
| `render_hash_order_dependent_18` | 81 | mat_g1_na_q1_4 24, mat_g2_na_q1_4 23, mat_g1_na_q2_0 18, mat_g3_na_q1_6 16 (distractor order) |
| `carried_capability_defect_6F` | 78 | frozen §6F NOT_PROVIDED capabilities |
| `slot_domain_escape_14` | 74 | a rendered value outside its declared domain |
| `attester_packet_refused_2L` | 61 | packets that cannot be built |
| `selector_value_unexhibited_15` | 58 | a selector's choice that never reaches non-hint text |
| `formatters_served_are_advertised` | 30 pairs, 16 lcs | advertise it, or stop serving it (ruling 57) |
| `stem_clause_unproducible_17` | 15 | NOT_PRODUCIBLE clauses (ruling 52's substitute) |
| `grading_refusal_10` | 14 | NEW: Lab v1 grades a wrong and a malformed answer CORRECT on mat_g1_mg_q4_4 (student seeds 8, 10, 21, 29, 39; pinned clock_set at 3, 29); the grader is in matatag_router.py |
| `formatters_reachable` | 6 | mat_g1_na_q3_4/number_bond, mat_g1_mg_q4_4/timetable_read, mat_g3_na_q4_0 and mat_g3_na_q4_2 x array_grid_read/array_grid_set |
| `hint_sequence_unshown_15` | 6 | |
| `capability_contract` | 5 | a `draw`-family capability with no interactive provider: mat_g2_mg_q1_2 (draw_effect), mat_g3_mg_q1_4 (draw_geometric_object), mat_g3_mg_q1_5 (draw_line_relationships), mat_g3_mg_q4_0 (draw), mat_g3_mg_q4_1 (drawing_the_line_of_symmetry); an interactive visual formatter suffices (rulings 13-18, 31) |
| `obligation_routes_reachable` | 5 | routes balance_scale, fill_in_blank, numeric_input, table_read, ten_frame: declare them in a DNA that can serve them, or deregister them |
| `slot_text_unaccounted_14` | 4 | |
| `slot_path_refused_14` | 1 | pinned mcq on mat_g2_mg_q4_3 at seeds 17 and 29 |

The finding text in the run log is authoritative. Each finding prints `lc: seed N[ formatter F]: ... Owed: ...`, and
most also print a `Reproduce:` call.

## 4. How to work a finding

1. Phase 0 every session:
   - check that `ps` shows only your session;
   - `git status` is clean;
   - `PYTHONPATH=. .venv/bin/python tests/tree_state.py` reads CERTIFIED (anything else: read `git log` and the open
     intent before touching anything);
   - run the fast unit suite: `PYTHONPATH=. .venv/bin/python -m pytest tests/unit -m "not slow" -q -p no:cacheprovider`.
2. Reproduce the finding at its seed before editing (Protocol 6).
3. Fix toward the MATATAG competency text, never past it (Content Rule 4). Cite the clause in the commit and the
   evidence log.
4. Any edit under `mutation_proof.INPUT_ROOTS` stales all 287 proofs. Batch your generator edits, then run the chain
   once:
   - `PYTHONPATH=. .venv/bin/python tests/tree_state.py --begin chain --force --session <id> --note "..."`
   - `nohup zsh validation_reports/phase2_hardening/h4c_tools/chain.sh <batch> > local_only/scratch/<batch>/chain.nohup 2>&1 &`
   - It takes about 5 h: corpus ~70-80 min, 7 shards ~27 min each, run_all ~55 min. Commit the four artifact families
     by name, run `--complete`, and confirm CERTIFIED.
5. A generator change stales §17 stem reviews and carried §5 records for that lc. That is content, and it shows up in
   `stem_review_fail_17` / `carried_defect_rejudge_owed`; re-judging follows rulings 44-51.

## 5. Rules you may not break

- Verification is execution: quote the command and its output for every number you write.
- Never weaken a check. Floors and pins move only for a documented ground-truth error or an owner ruling.
- Invocation: `PYTHONPATH=. .venv/bin/python ...`. Never pipe a long run through `tail`.
  - `tests.render_snapshot` takes a PATH as its first argument: `--help` writes a file named `--help`.
- Heavy runs alone: no edits or renders beside the chain or the mutation harness. Do not commit during a chain either:
  the pre-commit hook re-extracts the code graph and could capture a planted mutation.
- Stage by name; end commits with your true model line; never `--amend` a cited commit.
- Records are append-only.
- Not yours:
  - the ✝️/`bible` theme;
  - `requires`/`requires_ignore`;
  - opening H-11;
  - supersession and CSI-R1-R3;
  - H-09;
  - renaming identities or "node" in code;
  - discarding filed records;
  - `.claude/worktrees/agent-aaac714fac3fe0cc6`.

## 6. The harness's named limits you will meet (in the contract rows, docstrings and the evidence log)

- **§9/§10** reach is `validate_slots.paths()`: student seeds 1-40 plus every advertised formatter pinned at 3, 17 and
  29. Variants, profiles, interests and experiences are not graded.
- **§12** executes the practice components only. App.jsx's inline intro renderer is not executed: 29 visual types,
  891 payloads (ruling 64).
- **§4** is the adapter gate. Intro payloads are never schema-validated (ruling 65).
- **The prose gate** checks backticked names only. A real name used wrongly passes, and any text under an input root
  vouches for a name.
- **`hardening_closure_evidenced`** proves `progress` is non-empty, not that it is complete.
