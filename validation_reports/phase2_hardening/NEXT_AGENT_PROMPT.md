# Task prompt: take `run_all` from exit 2 to exit 0 — Phase 1 content to zero, then the Phase 2 re-judging

**Rewritten 2026-10-21 by `claude-opus-5-5-p2c-20261021` (Claude Opus 5.5), at the owner's request. This REPLACES every
earlier version of this file**, including the version written earlier the same day that framed the work as "generator
work" without the sequence below. The owner chose the sequence on 2026-10-21. `CLAUDE_AGENT_PROMPT.md`,
`GPT_HANDOFF_PROMPT.md` and `HANDOFF_PROMPT.md` beside this file are history. Their method notes still hold (heavy runs,
the lock, the anchor check, the traps). Where they disagree with this file, this file wins.

**Trust order:** a command you executed > this file > the evidence log > older handoffs. Re-measure every number below
before you quote it.

---

## 0. Read this first: "Phase 2" means two different things here

The owner was confused by this on 2026-10-21. Do not repeat the confusion in your reports.

| Term | Meaning | Status on 2026-10-21 |
|---|---|---|
| **Harness Phase 1** | the deterministic stages: `_manifest.CHECK_PHASE` value 1, which `run_all --phase 1` runs | the checks are proven; **9 of 20 stages fail on content** |
| **Harness Phase 2** | the stages that read LLM-judge records (§5, §6F-§6H, §17): `CHECK_PHASE` value 2 | the gates are proven; **both stages fail on content** |
| **"Phase 2 hardening"** | the work programme in `docs/phase2_hardening_completion_plan.md`. Owner ruling 23 defines it as "harden the testing pipeline; it does not fix the problem generators" | **DONE**: see the evidence entry "2026-10-21 — Phase 2 DONE (supersedes the 2026-10-20 claim)" at the end of `validation_reports/HARDENING_EVIDENCE.md` |

Harness Phase 1 last read zero findings on 2026-09-09: `run_all --phase 1 EXIT 0`, with 72 mutations, recorded in
`HARDENING_EVIDENCE.md` under "2026-09-09 — Phase 1 is green". The hardening work since then added deterministic checks
in band 1. They found defects that were already in the generators:

| Added | Labels |
|---|---|
| 2026-10-09 | §2L (`variant_not_exhibited_2L`, `attester_packet_refused_2L`) |
| 2026-10-10 | §1J; §14 (`slot_domain_escape_14`, `slot_text_unaccounted_14`); §15 |
| 2026-10-13 | §14 `slot_path_refused_14` |
| 2026-10-17 | §18 |
| 2026-10-20 | `formatters_served_are_advertised`; the §6 `draw` floor of 5 removed |
| 2026-10-21 | §10 widened to every path |

The first-added date of each label is from `git log -S<label> -- backend tests`. **When you report status, name the band
and the stage, never just "Phase 2".**

## 1. Your task

Drive `run_all` to **exit 0** (CLAUDE.md, "Generator (content) work is done"). That requires two things:

- `run_all` exits 0;
- every judgment item in `docs/pgen_judgment.md` has its evidence artifact filed.

Work in this order. The order is the owner's choice.

1. **Harness Phase 1 content to zero.** Fix the generators until all 20 band-1 stages pass (section 4).
2. **Fix what the Phase 2 records name.** The standing §17 FAILs, the NOT_PRODUCIBLE clauses and the carried §5/§6F
   defects are generator work too. Do it before re-judging, so each lc is judged once on content that is meant to pass
   (section 5).
3. **Re-judge.** Every generator change stales the §17 review of the lc it touches. Run one §17 campaign over every lc
   whose review is stale, missing or owed (section 6).
4. **Loop until `run_all` exits 0** (section 7).

The order matters for this reason. A §17 verdict is bound to the lc's packet hash, so any Phase 1 fix that changes what
an lc prints makes that lc's review stale (`stem_review_stale_17`). Judging before Phase 1 is clean pays for the judges
twice.

**The harness is not yours.** `backend/app/practice_gen/validation/` and `docs/pgen_contract.md` are read-only for this
task (CLAUDE.md, File Management). So is the mutation table `tests/mutation_harness.py`, which belongs to the harness. If
a finding seems to need a harness edit, or you find a harness defect, **stop and ask the owner** (section 3). Push only
when the owner asks.

## 2. State at handoff (re-measure before quoting)

```
HEAD               main 6cb6a4ed + the commit that writes this file; 25+ commits ahead of origin/main, NOT pushed
tree_state         CERTIFIED, live input digest af81fd104e626bf0; mutation_proofs fresh 287; release_shards fresh 7
hardening_status   PASS 10 H-row(s) valid -- 9 closed, 1 out_of_scope
unit suite         1050 passed, 1 skipped, 2 deselected in 767.83s, EXIT 0 (on 55ceff45)
anchors            all anchors OK (287 mutations)
last run_all       EXIT 2, INTEGRITY GREEN, scheduled=22 completed=11 failed=11 crashed=0
                   log: local_only/scratch/p2cCD/chain/run_all.log (final chain p2cCD on c4e5abbd)
```

Counts below were parsed from that log. "Findings" is the number of `- ` lines under the label; "lcs" is the number of
distinct lc ids at the start of those lines.

## 3. Owner questions: ask BEFORE you touch the findings they cover

Ask each one with `AskUserQuestion` when you reach it. Give the measured numbers and put the recommended option first.
Record the answer verbatim as the next ruling (66, 67, ...) in `docs/phase2_hardening_completion_plan.md`, next to
rulings 64-65.

- **Q-A. Capability findings need an edit to a harness file** (83 findings: `capability_contract` 5 and
  `carried_capability_defect_6F` 78).
  - Both findings' owed builds say to build the provider "and register that", or to "delete the entry"/"delete the
    provider entry".
  - That entry is `CAPABILITY_PROVIDERS` in `backend/app/practice_gen/validation/validate_capability.py:135`, which is
    inside the read-only harness directory.
  - Neither CLAUDE.md nor any ruling up to 65 says whether a generator agent may edit it. Rulings 13-18 and 31 say an
    interactive visual formatter satisfies a `draw` capability, but not who registers it.
  - Do the other labels first. Ask before any edit to that file.
- **Q-B. A generator fix moves a mutation anchor.**
  - Run the anchor check (section 8) after every batch of edits.
  - If an anchor no longer matches exactly once, that mutation goes INVALID, which is an integrity failure (exit 1).
  - Re-pointing it at the code the validator now executes (CLAUDE.md Scaling Mandate 2) is an edit to
    `tests/mutation_harness.py`. Stop and ask, naming the mutation, the file and the edit that moved it.
- **Q-C. A carried §5 defect, or a §17 FAIL ground, that is false on real renders and has no generator fix.**
  - A §17 standing FAIL whose every ground the renders disprove gets one fresh blind judge (rulings 49, 51 and 21).
  - A carried §5 defect clears only when its reviewed sample stops replaying, that is, when the generator changes it
    (ruling 55). The frozen records are never edited, and `carried_records_frozen` is integrity.
  - If you believe a carried §5 defect is false, do not change the render just to clear it. Bring the renders to the
    owner.

## 4. Step 1: harness Phase 1 content to zero

The 9 failing band-1 stages, from the last run's verdict block:

| Stage | Label | Findings | lcs | Owed build (from the finding text) |
|---|---|---|---|---|
| `determinism_18` | `render_hash_order_dependent_18` | 81 | 4 | make choice and order independent of hash order (iterate a list or a sorted set) |
| `grading_contract_10` | `grading_refusal_10` | 14 | 1 | make every grader refuse it |
| `compatibility` | `formatters_served_are_advertised` | 30 pairs | 16 | advertise it, or stop the student path serving it (ruling 57) |
| `compatibility` | `formatters_reachable` | 6 pairs | 4 | make the student path select it, or stop advertising it |
| `obligation_manifest_11` | `obligation_routes_reachable` | 5 routes | 0 (route-level) | declare it in a DNA that can serve it, or deregister it (ruling 53) |
| `slot_domains_14` | `slot_domain_escape_14` | 74 | 28 | keep the value inside its declared domain, or correct the declaration |
| `slot_domains_14` | `slot_text_unaccounted_14` | 4 | 2 | instrument the site with `slots.fill`/`S` (ruling 28) |
| `slot_domains_14` | `slot_path_refused_14` | 1 | 1 | make the advertised formatter serve every seed, or stop advertising it (ruling 44b) |
| `count_noun_1J` | `count_noun_singular_after_many_1J` | 423 | 6 | inflect the noun for its count (`dna.base.count_noun`) or correct the noun inventory |
| `composition_15` | `selector_value_unexhibited_15` | 58 | 20 | render what the clause selected in the item itself, or stop serving the formatter for it |
| `composition_15` | `hint_sequence_unshown_15` | 6 | 4 | the same |
| `variant_exhibit_2L` | `variant_not_exhibited_2L` | 420 | 102 | build the variant, or undeclare it; the exact remedy is per class in each finding |
| `variant_exhibit_2L` | `attester_packet_refused_2L` | 61 | 48 | emit a structured field for each `needs_instrumentation` member (ruling 22) |
| `capability_phase1` | `capability_contract` | 5 | 5 | build an interactive provider for the `draw` capability (rulings 13-18, 31). **Q-A first.** |

### A suggested order, and why

1. **`determinism_18` first.** Until a seed reproduces in every process, a "reproduced at seed N" is not reliable for
   these lcs. All 81 findings are on mat_g1_na_q1_4 (24), mat_g2_na_q1_4 (23), mat_g1_na_q2_0 (18) and mat_g3_na_q1_6
   (16), and only in `distractors` / `given_values.distractors` (ruling 54).
2. **`grading_refusal_10`.**
   - Lab v1 grades a known-wrong answer and a malformed one CORRECT on mat_g1_mg_q4_4: student seeds 8, 10, 21, 29 and
     39, and the pinned `clock_set` at seeds 3 and 29.
   - A pupil who gets it wrong is told they are right.
   - The grader is the `/api/matatag/lab/submit` handler in `backend/app/routes/matatag_router.py:964`. That is
     production code and it is yours to fix in this task.
   - Portal and Lab v2 already refuse both answers.
3. **The formatter-menu findings together:** `formatters_served_are_advertised`, `formatters_reachable`,
   `obligation_routes_reachable` and `slot_path_refused_14`. They share one decision per (lc, formatter) pair:
   advertise it or stop serving it.
   - Some are linked. BalanceScale is served unadvertised on mat_g1_na_q3_1, mat_g2_na_q3_7 and mat_g3_na_q4_2 (ruling
     64), and `balance_scale` is also one of the 5 unreachable routes. Re-run §11 after the §2C decisions rather than
     predicting which routes clear.
   - Advertising a formatter exposes it to the §1C exhaustive sweep and to §11 on that lc (memory "Formatter declaration
     triggers exhaustive sweep"). Run the matrix on the lc before you commit.
   - It also changes the obligation product, so pinned counts in `tests/unit/test_obligation_executor.py` may move.
     Confirm the new pair is SERVED at several seeds before you touch those numbers.
4. **`count_noun_1J`.** 423 findings, few causes. 389 come from `hint_contract._UNIT_FORMS`
   (`backend/app/practice_gen/hint_contract.py`), which prints "centimeter"/"meter" after counts above one:
   - mat_g2_mg_q2_2: 120
   - mat_g2_mg_q2_0: 107
   - mat_g3_mg_q1_6: 106
   - mat_g2_mg_q2_3: 56

   The other 34 come from interest banks on mat_g2_na_q2_2 and mat_g3_na_q2_3 (`basketball` 21, `bible` 13). **The ✝️
   `bible` theme is not yours.** Fix those by inflecting the count noun in the generator, never by editing the bible
   bank. If inflecting cannot fix one, stop and ask.
5. **`slot_domains_14` and `composition_15`.**
6. **`variant_exhibit_2L` last:** the largest (420 on 102 lcs, plus 61 refused packets on 48 lcs), and lc by lc.
   - Each finding prints its class and owed build, with a `Reproduce:` call that passes the variant explicitly.
   - Content Rule 4 decides build versus undeclare. If the lc's MATATAG competency text names the variant, build it. If
     it does not, undeclaring it is correct.
   - Cite the competency clause in the commit and the evidence log either way. Never undeclare a variant the competency
     names.
7. **`capability_contract`**, once Q-A is answered. The 5 `draw` gaps:
   - mat_g2_mg_q1_2 `draw_effect`
   - mat_g3_mg_q1_4 `draw_geometric_object`
   - mat_g3_mg_q1_5 `draw_line_relationships`
   - mat_g3_mg_q4_0 `draw`
   - mat_g3_mg_q4_1 `drawing_the_line_of_symmetry`

**Expect band-2 numbers to rise while you do this.** That is not a regression. Each lc whose packet changes adds a
`stem_review_stale_17` finding. Each carried §5 record whose sample no longer replays moves its defects to
`carried_defect_rejudge_owed`. Step 3 pays for both.

## 5. Step 2: fix what the Phase 2 records name

| Stage | Label | Findings | lcs | Owed |
|---|---|---|---|---|
| `stem_review_17` | `stem_review_fail_17` | 141 | 141 of 151 | fix the stem or its domain in the generator, then re-review |
| `stem_review_17` | `stem_clause_unproducible_17` | 15 | 12 | build what the clause names (Content Rule 4), then re-review |
| `carried_defects_5_6` | `carried_judgment_defect_5` | 751 | 73 | fix the generator so the render passes; the lc's §17 review then goes stale and is re-judged (ruling 55) |
| `carried_defects_5_6` | `carried_capability_defect_6F` | 78 | 42 | build what the clause names, or delete the provider entry. **Q-A first.** |

- **Check every ground against real renders before you build anything** (rulings 49 and 51). In the 2026-10-14..16
  campaign many FAIL grounds were false on real renders. Examples: "chart" printed by no render; a singular count noun
  after 2-9 that 729 checked pairs disproved; "7 x 8" that no render prints. Grounds that are real and printed are
  generator work. Where every ground of a standing FAIL is disproved, ruling 21 applies (Q-C): one fresh blind judge,
  with the disproof logged.
- **A carried §5 defect clears on ANY change to its reviewed render** (`validate_carried` named limit 1).
  - Clearing one by a cosmetic change is gaming the gate: change the render because the defect is fixed, never to
    clear it.
  - Each finding prints `Reproduce: judgment_packets._render_sample('<lc>', <seed>)`. Render it before and after your
    fix and quote both in the evidence log.
- Records under `validation_reports/judgment/`, `judgment_audit/`, `attestation/` and `stem_review/` are **never
  edited** (append-only; `carried_records_frozen` is integrity).

## 6. Step 3: re-judge (the §17 campaign)

Rulings 44-51 bind the design. Run it only once band 1 is clean and step 2 is done for the lcs you will judge.

1. **Find what is owed.** Run `PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.validate_stem_review`
   and `... .validate_carried`. The lcs owed a judgment are the ones named under:
   - `stem_review_stale_17`
   - `stem_review_missing_17`
   - `stem_review_unconfirmed_17`
   - `stem_review_fail_17` (after a fix)
   - `carried_defect_rejudge_owed`
2. **Ask the owner before the first dispatch.** Give the lc count, the number of dispatches (2 per lc: a first judge and
   a blind confirmer, ruling 44e) and one real packet. Ruling 45 approved the 2026-10-13 campaign, not this one.
3. **Build the packets** (the command is from `tests/stem_file.py`'s docstring). Batches 441-447 are used; start at 448.
   ```
   PYTHONPATH=. .venv/bin/python -m backend.app.practice_gen.validation.stem_packets \
       --nodes <lc,lc,...> --prefix S448 --packets P.json --key K.json
   PYTHONPATH=. .venv/bin/python tests/stem_file.py prompt --packets P.json --item S448-001 --out prompt.txt
   ```
4. **Dispatch.**
   - Use the Agent tool with `model: "haiku"` and `effort: "medium"`, about 6 at a time (memory "Dispatch subagents on
     Haiku").
   - The judge reads only `prompt.txt`, with CLAUDE.md loaded (ruling 29).
   - A prompt over 2,000 lines needs explicit chunked Read calls: offsets 1, 1101, 2201, with limit 1100.
   - Set aside any reply from a judge that called a Claude Docs tool, and re-dispatch the same text.
   - The confirmer is blind: a fresh dispatch on the same packet. The later verdict stands.
5. **Take each reply from the transcript, never retype it.** It is the `SubagentHandback` `input.message` in
   `tasks/<id>.output`. `local_only/scratch/h4c/h4c.py` (take / audit / file) does this and audits Read coverage. It is
   gitignored and local to this machine; read it before you trust it.
6. **Audit, then file.**
   - Check every reply against its packet: quotes present in the packet, family ids agree with the quotes, and no
     composed example renders in quotation marks (ruling 50).
   - File with `tests/stem_file.py file ... --role first|confirming --judged-by <identity naming the model that
     actually judged> ...`.
   - The tool refuses a reused identity, a missing first record, an unknown quote and an existing path.
7. Pilot one lc before fanning out (memory "Stem packet field roles").

## 7. Step 4: done

`run_all` exits 0 on a CERTIFIED tree, and `docs/pgen_judgment.md`'s judgment items have their evidence artifacts filed.
Write the evidence entry and rewrite this file for whoever comes next.

## 8. How to work

### Phase 0, every session

- `ps aux | grep -E "claude|gemini|run_all|mutation_harness|chain.sh"` shows only your session.
- `git status` is clean.
- `PYTHONPATH=. .venv/bin/python tests/tree_state.py` reads CERTIFIED. Anything else: read `git log` and the open intent
  before touching anything.
- Run the fast unit suite: `PYTHONPATH=. .venv/bin/python -m pytest tests/unit -m "not slow" -q -p no:cacheprovider`
  (about 13 min).

### The dev loop: one validator, one lc

Every failing stage's validator runs alone and takes `--node-ids` as a comma-separated list. The exception is
`validate_obligations`, which takes `--routes`.

| Stage | Module (`python -m backend.app.practice_gen.validation.<module>`) |
|---|---|
| `compatibility` | `validate_compat` |
| `capability_phase1` | `validate_capability` (`--phase`) |
| `count_noun_1J` | `validate_language` |
| `variant_exhibit_2L` | `validate_exhibit` |
| `slot_domains_14` | `validate_slots` |
| `determinism_18` | `validate_determinism` |
| `composition_15` | `validate_composition` |
| `grading_contract_10` | `validate_grade` |
| `obligation_manifest_11` | `validate_obligations` |
| `carried_defects_5_6` | `validate_carried` |
| `stem_review_17` | `validate_stem_review` |

Run a validator alone and it **exits 1 when it has findings**. Measured 2026-10-21:

- `validate_determinism --node-ids mat_g1_na_q1_4` gives `FAIL render_hash_order_dependent_18 (24)`, EXIT 1, in 0.9 s;
- `validate_grade --node-ids mat_g1_mg_q4_4` gives `FAIL grading_refusal_10: 14 submission(s) ...`, EXIT 1, in 5.3 s.

Every finding also prints a `Reproduce:` call. Run it at the finding's seed before you edit (Protocol 6), and again
after.

**`run_all` is not a dev-loop tool.** Each mutation proof records the `input_digest` of every file under
`mutation_proof.INPUT_ROOTS` (`backend/app`, `tests`, `scripts`, `data`, `frontend/src`). `verify_proof` refuses a proof
whose digest differs, and `validate_coverage` reports that as `mutation_proof_integrity_8`, which is INTEGRITY. So after
any generator edit, `run_all` should exit 1 until the chain re-proves the tree. This was read from the code, not
executed. Confirm it on your first edit, and do not mistake it for a harness defect.

### Batch, then re-prove once (about 5.5 h)

Any edit under those roots stales all 287 proofs. Batch your generator edits, then:

1. Fast unit suite green. Then regenerate the formatter exclusions, which you must never hand-edit:
   `PYTHONPATH=. .venv/bin/python -m scripts.regen_formatter_exclusions`. Commit
   `backend/app/practice_gen/_generated_formatter_exclusions.py` with your source if it changed. The chain re-runs this
   step, and if it changes a file mid-chain the tree ends unclean.
2. Run the anchor check (2 s, instead of an INVALID found 80 minutes into the corpus). If it names anything, see Q-B.
   ```
   PYTHONPATH=. .venv/bin/python -c "
   from pathlib import Path; import tests.mutation_harness as mh
   print([(m.name, r) for m in mh.MUTATIONS if m.edits for r,(f,_) in m.edits.items()
          if Path(r).read_text().count(f) != 1] or 'all anchors OK')"
   ```
3. Commit the source by name, with the competency clause cited.
4. Open the intent and launch the chain:
   - `PYTHONPATH=. .venv/bin/python tests/tree_state.py --begin chain --force --session <id> --note "..."`
   - `nohup zsh validation_reports/phase2_hardening/h4c_tools/chain.sh <batch> > local_only/scratch/<batch>/chain.nohup 2>&1 &`
   - Progress is in `local_only/scratch/<batch>/chain/progress.log`. The last chain took 5 h 29 min:

     | Step | Time |
     |---|---|
     | corpus | 81 min |
     | 7 shards | about 27 min each |
     | `run_all` | 55 min |
5. **Do nothing else during the chain**: no edits, no renders, no commits. The pre-commit hook re-extracts the code graph
   from the working tree and could capture a live plant.
6. After `CHAIN DONE`, read `escaped_plants.log`. The one expected line is the comment at `validate_coverage.py:459`.
7. Commit these by name:
   - `validation_reports/mutation_proofs/`
   - `validation_reports/phase2_hardening/obligation_release_shards/`
   - `validation_reports/phase2_hardening/obligation_benchmark.json`
   - `validation_reports/phase2_hardening/frontend_static_render.json`
   - `graphify-out/` (the hook stages it)

   Then run `tests/tree_state.py --complete`, commit `tree_state.json`, and confirm CERTIFIED.

A generator change can also break a mutation fixture that pins a "clean lc". That shows up only in the full table run
(memory "--only cannot check mutation pins"). An INVALID or SURVIVED mutation is integrity: stop and diagnose (Scaling
Mandate 2), and ask before you edit the harness (Q-B).

## 9. Rules you may not break

- Verification is execution. Quote the command and its verbatim output for every number you write.
- Never weaken a check. Floors and pins move only for a documented ground-truth error or an owner ruling.
- Content Rule 4: build toward the written MATATAG competency, never past it. Cite the clause.
- Use `PYTHONPATH=. .venv/bin/python ...`. Never pipe a long run through `tail`.
- `tests.render_snapshot` takes a PATH as its first argument: `--help` writes a 14 MB file named `--help`.
- Heavy runs alone. No commits during a chain.
- Commits:
  - stage files by name, never `git add -A`;
  - end each commit with your true model line;
  - never `--amend` a cited commit.
- Records are append-only.
- Stop and ask for anything rulings 1-65 (plus any you record) and MATATAG do not settle.
- Not yours:
  - the ✝️/`bible` theme;
  - `requires`/`requires_ignore`;
  - opening H-11;
  - supersession and CSI-R1-R3;
  - H-09;
  - renaming identities or "node" in code;
  - discarding filed records;
  - `.claude/worktrees/agent-aaac714fac3fe0cc6`.
- End each report with an Evidence section.

## 10. Named limits you will meet

These are written in the contract rows, the docstrings and the evidence log. A green stage does not cover them.

- **§9/§10** reach only `validate_slots.paths()`: student seeds 1-40, plus every advertised formatter pinned at 3, 17
  and 29. Variants, profiles, interests and experiences are not graded.
- **§12** executes the practice components only. App.jsx's inline intro renderer is not executed: 29 visual types, 891
  payloads (ruling 64).
- **§4** is the adapter gate. Intro payloads are never schema-validated (ruling 65).
- **§17** judges stems and domains, not samples. Ambiguity, misconception quality, interaction clarity and accessibility
  are not separately judged, and the judges are uncalibrated (ruling 56).
- **Carried defects**:
  - freshness is per record, not per sample;
  - a cleared defect is re-judged only to §17's depth;
  - any §17 record filed after `RETIRED_AT` (2026-10-17) clears `carried_defect_rejudge_owed` whatever it says.

  All three are in `validate_carried`'s docstring.
- **The prose gate** checks backticked names only. **`hardening_closure_evidenced`** proves that `progress` is
  non-empty, not that it is complete.
