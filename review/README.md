# US Math KG — Single-Source-of-Truth Review Pipeline (`us_specs_plan_v2`)

Standalone, pure-data Stage A review architecture for `review/source/knowledge_graph/us_math_kg_v1.json` (`509` standards, `1,888` unique active digital LCs [`1,893` `standard::lc_uuid` pairs] + `11` observational LCs + `1` retired LC across `45` `math_kernels`, `103` modes, and `10` branch-free `cv_combinators`).

## Files in `review/`
- **`us_specs_plan.json`** (`us_specs_plan_v2`) — **Standalone Single Source of Truth** (the ONLY spec file edited during review: `45` `math_kernels`, `103` modes, `10` `cv_combinators`, `161` worked `cv_examples`, `1,893` `lc_bindings` with inline `mode_dd_specs` [`2,083` typed DD cells + `dd_slices` + `domain_constraints` + `feasibility_witness`], `57` formatters, `16` engines, `12` answer contracts, `12` canonical answer forms, `290`-term `us_math_vocab_registry`, `5`-band `english_language_gates`, `29` vocab homonym guards, and Stage B delivery rules). Zero runtime dependency on `review/scratch/` or legacy 58-DNA specs.
- **`source/knowledge_graph/us_rulings.md`** — Frozen source contract of owner rulings (`US-OD-01..06, 09, 10, 12, 19`).
- **`verify_plan.py`** — Standalone reader script running 10 checks + 16 planted-defect self-tests directly over `us_specs_plan.json`, `review_ledger.json`, and frozen `review/source/` (including `SHA256SUMS` integrity, SymPy form parsing, branch-free combinators, 1,893-LC coverage, typed DD/slice/witness evaluation, enum/domain hygiene, worked examples, and non-blocking stale-approval digest computation). Zero `backend.` or `scratch/` imports.
- **`build_visualizer.py`** — Standalone reader script building the 45-Kernel Stage A interactive visualizer (`review_site/index.html` + `review_site/.herenow/data.json`) and deterministic `us_lc_obligations.json` directly from `us_specs_plan.json`.
- **`review_ledger.json`** (`review_ledger_v2`) — Tracks `APPROVED` / `PENDING` status per `math_kernel` with `approved_digest` + `approved_commit` for non-blocking stale-aware badges (`✓ Approved` vs `↻ Modified since approval`).
- **`review_site/index.html`** — Live Stage A visualizer published to https://poppy-quartz-m5dr.here.now/.

## Commands
```bash
# 1. Verify all 10 checks + 16 planted-defect self-tests over us_specs_plan.json
.venv/bin/python review/verify_plan.py
.venv/bin/python review/verify_plan.py --self-test

# 2. Rebuild the standalone 45-Kernel Stage A visualizer & LC obligations
.venv/bin/python review/build_visualizer.py

# 3. Sync live Approved checkboxes from here.now Site Data into review_ledger.json & rebuild
.venv/bin/python review/build_visualizer.py --sync-approvals

# 4. Mark a math_kernel APPROVED or PENDING from CLI (human judgment required)
.venv/bin/python review/build_visualizer.py --approve whole_add_sub --reason "Owner approved"
.venv/bin/python review/build_visualizer.py --set-pending whole_add_sub

# 5. Update the live here.now visualizer in-place
(cd review/review_site && /Users/enrichmentcap/.gemini/skills/here-now/scripts/publish.sh . --slug poppy-quartz-m5dr --client antigravity)
```
