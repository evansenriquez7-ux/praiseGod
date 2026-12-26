# US Math KG — Single-Source-of-Truth Review Pipeline

Minimal, pure-data review architecture for `review/source/knowledge_graph/us_math_kg_v1.json` (`509` standards, `1,888` active digital LCs + `11` observational LCs + `1` retired LC across `58` Root DNAs).

## Files in `review/`
- **`us_specs_plan.json`** — **Single Source of Truth** (the ONLY spec file edited during review: all 58 Root DNAs, 57 formatters [6 textual with unified `cloze` + 51 visual], 16 engines, 12 answer contracts, 12 canonical answer forms, 4 canonical slice bound keys, 290-term finite `us_math_vocab_registry` + 5-band `english_language_gates`, 29 vocab homonym guards, 6 prerequisites, 19 legacy plan `owner_decisions`, 47 Phase-1 refs, and Stage B delivery rules).
- **`source/knowledge_graph/us_rulings.md`** — Frozen source contract of owner rulings (`US-OD-01..06, 09, 10, 12, 19`) tracing KG construction, edge curation, source-standard interpretation, and PG scope decisions.
- **`verify_plan.py`** — Thin reader script running 51 programmatic checks + 128 planted-defect self-tests directly over `us_specs_plan.json`, `review_ledger.json`, and frozen `review/source/` (including check 39: 6-bucket effective-closure lock enforcement for `APPROVED` DNAs via `spec_locks.py`, check 40: `review/source/SHA256SUMS` frozen-source integrity, check 41: `domain_constraints` non-negative subtraction & nonzero-divisor guards across all 58 DNAs, check 42: atomic `symbolic_forms` composability & multi-form rationale enforcement, check 48: concise CV `symbol_legend` & grounded `pg_example` verification, check 49: bound-vs-slice symbol & envelope parity, check 50: non-trivial `domain_constraints`, and check 51: zero-LC regex coverage & multi-CV collision precision for pending DNAs).
- **`spec_locks.py`** — Shared 6-bucket closure hash module (`dd`, `cv`, `forms_and_slices`, `dna_other`, `referenced_shared`, `global_policy`) enforcing that general changes cannot silently alter approved DNAs.
- **`build_visualizer.py`** — Thin reader script building the 58-DNA interactive live visualizer (`review_site/index.html` + companion `review_site/examples.html` + `review_site/.herenow/data.json` Site Data manifest) and deterministic `(standard::lc_uuid)` obligation map (`us_lc_obligations.json`).
- **`review_ledger.json`** — Tracks `APPROVED` / `PENDING` status and 6-bucket `lock` hashes + `approved_commit` per DNA.
- **`review_site/index.html`** — Live 58-DNA visualizer published to https://poppy-quartz-m5dr.here.now/ (with per-DNA Approved & Locked checkbox backed by `here.now` Site Data, concise CV symbol legends, and clickable PG output example modal links).
- **`review_site/examples.html`** — Companion reference page listing all 210 Phase-1 spec-derived PG output examples for pending DNAs #8–#58, anchored by `#<root_name>--<sf_id>--<vi>`.

## Commands
```bash
# 1. Verify all 51 checks + 128 planted-defect self-tests over us_specs_plan.json
PYTHONPATH=. .venv/bin/python review/verify_plan.py
PYTHONPATH=. .venv/bin/python review/verify_plan.py --self-test

# 2. Rebuild the 58-DNA live visualizer & all LC obligations
PYTHONPATH=. .venv/bin/python review/build_visualizer.py

# 3. Sync live Approved checkboxes from here.now Site Data into review_ledger.json & rebuild
PYTHONPATH=. .venv/bin/python review/build_visualizer.py --sync-approvals

# 4. Approve/lock or re-lock a DNA from CLI (human judgment required)
PYTHONPATH=. .venv/bin/python review/build_visualizer.py --approve addition_subtraction --reason "Owner approved"
PYTHONPATH=. .venv/bin/python review/build_visualizer.py --relock addition_subtraction --reason "Owner approved DD bound migration"
PYTHONPATH=. .venv/bin/python review/build_visualizer.py --relock-affected --reason "Owner approved global migration"

# 5. Update the live here.now visualizer in-place (will not use local html for manual review)
(cd review/review_site && /Users/enrichmentcap/.gemini/skills/here-now/scripts/publish.sh . --slug poppy-quartz-m5dr --client antigravity)
```
