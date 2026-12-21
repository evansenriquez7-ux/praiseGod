# US Math Knowledge Graph & Edge Provenance

**Species: explainer** (see `../legacy_pipeline_reference/DOC_RULES.md`). Binding rules live in [`us_kg_contract.md`](us_kg_contract.md) and [`us_rulings.md`](us_rulings.md); this document explains how the knowledge graph and its edges were built from the US standards source docs, what gaps existed in upstream data, and how the gap-closing edges were audited and pruned.

---

## 1. How the Knowledge Graph Nodes Were Created from Source Docs

1. **Standards text authority (`../ccssm_text/`):**
   - `CC-math-0.8.0.json` contains `517` non-folder CCSSM statements: `8` Standards for Mathematical Practice (`MP.1`–`MP.8`, excluded as process standards) and **`509` content standards** (`385` Standards + `124` Sub-standards).
   - Joined via `CCSSI-identifiers-v2.json` GUIDs, all **`509` content standards match 1-to-1** with `us_math_kg_raw_v1.json` and `us_math_kg_v1.json` (`0` missing, `0` extra), and all `128` CCSSM clarifications are preserved in KG descriptions.
2. **Upstream KG snapshot (`us_math_kg_raw_v1.json`):**
   - Earliest immutable upstream artifact in this repo, combining **Achieve the Core Coherence Map** (nodes, descriptions, `builds_towards` / `part_of` / `relates_to` edges, HS course tags) and **Learning Commons KG v1.17.0** (`1,900` Learning Component links across `1,889` unique digital LCs + `11` `classroom_observational` LCs).
3. **Deterministic curation (`rebuild_us_math_kg.py` → `us_math_kg_v1.json`):**
   - Restored `U+FFFD` glyphs (`□` in `1.OA.D.8`, `3.OA.A.4`), normalized `(+)` STEM flags (`55` nodes), `★` Modeling flags (`82` nodes), rigor `aspects`, K–8 vs HS course isolation, and deterministic LC ordering + `assessable_mode` (`11` `classroom_observational` LCs in `K.OA.A.1` [10] and `G-CO.A.5` [1]).
4. **CCSSM-vs-KG reconciliation findings (recorded in `us_rulings.md`):**
   - **Symbol-font glyph corruptions (`US-OD-19`):** `5` standard descriptions (`8.EE.A.2` `Ö2`, `8.NS.A.2` `Ö2` & `p^(2)`, `F-IF.A.3` `n ³ 1`, `G-GPE.B.4` `Ö3`, `N-CN.B.5` `Ö3i`) and `1` LC (`G-CO.C.10 :: a8d28aa9` `180º`) differ from `CC-math-0.8.0.json` and are normalized per `US-OD-19`.
   - **Upstream LC errata (`US-OD-03`):** `4` faulty LCs corrected (`G-SRT.B.4 :: f8da1536` SSA→SAS, `G-CO.C.9 :: 810a8c70` & `6fae1902` congruent→supplementary, `N-RN.A.2 :: 3b685deb` `1.3`→`1/3`) and `1` retired (`F-IF.C.7d :: 753a49d0` exponential vertical asymptotes, covered by `F-IF.C.7e`).

---

## 2. How Prerequisite Edges Were Created from Upstream Source Docs

Written CCSSM text does not publish a formal edge table; upstream edges come from Achieve the Core's Coherence Map inside `us_math_kg_raw_v1.json`:
- **`757` `builds_towards`** (directed prerequisite progression)
- **`124` `part_of`** (sub-standard → parent standard membership)
- **`284` `relates_to`** (non-prerequisite topical association)

### Upstream Edge Removal (Owner-Approved, `US-OD-02`)
- **Removed `1` inverted upstream edge (`G-SRT.A.1 -> G-CO.A.5`):** `G-CO.A.5` (Congruence) covers only rigid motions (*rotation, reflection, translation*) and feeds `G-CO.B.6` (congruence), whereas `G-SRT.A.1` (Similarity) covers dilations, which combine with rigid motions in `G-SRT.A.2` (similarity). Keeping `G-SRT.A.1 -> G-CO.A.5` gated basic rigid motions behind dilations; `G-CO.A.5` remains grounded by its other `3` upstream inputs (`8.G.A.2`, `8.G.A.3`, `G-CO.A.4`).
- This leaves **`756` `upstream_v1` `builds_towards` edges** (+ `124` `part_of`).

### Gaps in Upstream-Only Edges
Because Achieve the Core's Coherence Map omitted several topics — notably HS `(+)` STEM (`N-VM.*` vectors/matrices, `A-REI.C.8–9`, `S-MD.*` decision theory) and several K–8 time, money, measurement, and counting standards — using `upstream_v1` alone leaves:
- **`79` ungrounded non-Kindergarten nodes** (`39` in G1–8, `40` in HS) with `0` incoming `builds_towards` prerequisites (which would unlock Day 1 alongside Kindergarten under DAG-only gating).
- **`150` of `509` nodes** unreachable from Kindergarten via `builds_towards` + `parent -> child`.
- **`33` weakly connected components** (`20` completely isolated nodes with `0` upstream edges of any kind).
- **`27` K–7 dead-end sinks** with `0` outgoing `builds_towards` edges.

---

## 3. Gap-Closing Edges (`ccmed_curated`) & Minimal Pruning (`US-OD-02`)

In `rebuild_us_math_kg.py` (commit `5ef61709`), `163` `ccmed_curated` `builds_towards` edges were originally authored to close those gaps (`wcc=1`, `0` ungrounded non-K nodes, `0` K–7 sinks, `12/12` gates in `validate_us_kg.py`).

Because invented edges are kept minimal and non-redundant (`US-OD-02`), the `163` edges were audited on 2026-12-21 and pruned to **`93` owner-approved minimal gap-closing edges** (`70` removed):

| Disposition | Count | Basis |
|---|---:|---|
| **Dropped — transitive / redundant** | `37` | Already implied by a `>= 2`-hop path (including `8.G.A.1 -> G-CO.A.5`, implied by `upstream_v1` alone). |
| **Dropped — purely extra** | `24` | Target was already grounded by `upstream_v1` AND source was not a K–7 sink (closed zero topological gaps). |
| **Dropped — weak (owner-rejected)** | `9` | `5.NBT.A.4->N-Q.A.2`, `6.RP.A.3d->N-Q.A.3`, `5.NBT.A.4->6.NS.B.3`, `3.G.A.2->3.MD.C.6`, `S-ID.A.2->S-MD.A.1`, `6.SP.B.5->8.SP.A.4`, `4.G.A.2->7.G.A.2`, `8.G.B.6->8.G.B.7` (parallel), `3.MD.B.3->6.SP.B.4` (`3.MD.B.3` intentionally terminal G3 categorical-graph sink). |
| **Kept — owner-approved minimal gap-closing** | **`93`** | Closes all `79` ungrounded non-K nodes, all `33` islands, and `26/27` K–7 sinks (including `4.MD.A.2 -> 6.NS.C.5`, explicitly owner-confirmed). |

### Resulting Minimal DAG Topology (`US-OD-02`)
- **Edges:** `756` `upstream_v1` + `93` owner-approved `ccmed_curated` = **`849` `builds_towards`** (+ `124` `part_of`).
- **Completeness:** `0` ungrounded non-K nodes, `0` unreachable from Kindergarten (`509/509`), `1` weakly connected component, `0` cycles, `1` intentional K–7 sink (`3.MD.B.3`).
- *(Note: the frozen `us_math_kg_v1.json` snapshot in this directory still reflects the pre-pruning `163` curated edges from commit `5ef61709`; Stage A plan/verifier alignment enforces the pruned `93`-edge owner ruling from `us_rulings.md`.)*

### Exact List of the `93` Owner-Approved Gap-Closing Edges
- **K–2 (`20`):** `K.CC.A.2 -> 1.NBT.A.1`, `K.CC.A.2 -> 1.OA.C.5`, `K.CC.A.3 -> 1.MD.B.3`, `K.CC.A.3 -> K.CC.B.5`, `K.CC.A.3 -> K.CC.C.7`, `K.CC.B.5 -> 1.NBT.A.1`, `K.CC.B.5 -> 1.OA.A.1`, `K.OA.A.3 -> 1.OA.D.7`, `1.G.A.2 -> 2.G.A.2`, `1.MD.A.2 -> 2.MD.B.6`, `1.NBT.A.1 -> 2.MD.B.6`, `1.NBT.A.1 -> 2.NBT.A.2`, `1.NBT.B.3 -> 2.NBT.A.4`, `2.MD.A.1 -> 2.MD.D.9`, `2.MD.B.5 -> 3.MD.A.2`, `2.MD.B.5 -> 3.MD.D.8`, `2.MD.C.7 -> 3.MD.A.1`, `2.MD.C.8 -> 4.MD.A.2`, `2.MD.D.10 -> 3.MD.B.3`, `2.MD.D.9 -> 3.MD.B.4`
- **G2–5 (`21`):** `2.NBT.A.2 -> 2.MD.C.8`, `2.NBT.A.3 -> 4.NBT.A.2`, `2.NBT.A.4 -> 4.NBT.A.2`, `2.NBT.B.5 -> 2.MD.C.8`, `2.NBT.B.5 -> 2.NBT.B.7`, `2.NBT.B.6 -> 3.NBT.A.2`, `2.NBT.B.9 -> 3.NBT.A.2`, `3.G.A.2 -> 4.NF.A.1`, `3.MD.A.1 -> 4.MD.A.2`, `3.MD.C.7d -> 4.MD.A.3`, `3.NF.A.2 -> 3.MD.B.4`, `3.OA.A.2 -> 3.OA.A.4`, `3.OA.A.2 -> 3.OA.B.6`, `3.OA.A.3 -> 3.MD.B.3`, `4.G.A.1 -> 4.MD.C.5`, `4.G.A.3 -> 8.G.A.1`, `4.MD.A.2 -> 6.NS.C.5`, `4.MD.C.5a -> 4.MD.C.5b`, `4.MD.C.6 -> 4.MD.C.7`, `4.MD.C.6 -> 7.G.A.2`, `4.NBT.A.1 -> 4.NF.C.6`
- **G4–8 (`18`):** `4.NF.C.5 -> 4.NF.C.6`, `4.OA.A.3 -> 5.OA.A.1`, `5.G.B.4 -> G-CO.C.11`, `5.MD.A.1 -> 6.RP.A.3d`, `5.MD.C.5c -> 6.G.A.2`, `5.NBT.A.4 -> N-Q.A.3`, `6.EE.A.3 -> 7.EE.A.2`, `6.EE.C.9 -> 7.RP.A.2`, `6.G.A.4 -> 7.G.A.3`, `6.NS.A.1 -> 7.NS.A.2b`, `6.NS.C.7d -> 7.NS.A.1b`, `6.RP.A.3c -> 7.SP.C.5`, `6.RP.A.3c -> 8.SP.A.4`, `6.RP.A.3d -> N-Q.A.2`, `7.EE.B.4a -> 8.EE.C.7a`, `7.NS.A.1a -> 7.NS.A.1b`, `7.NS.A.2a -> 7.NS.A.2b`, `8.EE.A.2 -> 8.G.B.7`
- **G8–HS Core (`10`):** `8.EE.A.2 -> 8.NS.A.2`, `8.NS.A.1 -> 8.NS.A.2`, `8.SP.A.2 -> S-ID.B.6a`, `F-BF.A.1a -> F-BF.A.1c`, `F-BF.B.4 -> F-LE.A.4`, `F-IF.A.2 -> F-BF.A.1c`, `F-IF.B.4 -> S-ID.B.6a`, `F-LE.A.2 -> F-LE.A.4`, `S-CP.A.2 -> S-CP.A.5`, `S-CP.A.3 -> S-CP.A.5`
- **HS `(+)` STEM — Vectors, Matrices & Decision Theory (`24`):** `A-REI.C.6 -> N-VM.C.6`, `A-REI.C.8 -> A-REI.C.9`, `G-SRT.C.8 -> N-VM.A.1`, `N-VM.A.1 -> N-VM.A.2`, `N-VM.A.2 -> N-VM.A.3`, `N-VM.A.2 -> N-VM.B.4`, `N-VM.A.2 -> N-VM.B.5`, `N-VM.B.4 -> N-VM.C.11`, `N-VM.C.10 -> A-REI.C.9`, `N-VM.C.11 -> A-REI.C.8`, `N-VM.C.11 -> N-VM.C.12`, `N-VM.C.6 -> N-VM.C.7`, `N-VM.C.7 -> N-VM.C.8`, `N-VM.C.8 -> N-VM.C.10`, `N-VM.C.8 -> N-VM.C.11`, `N-VM.C.8 -> N-VM.C.9`, `S-CP.A.1 -> S-MD.A.1`, `S-MD.A.1 -> S-MD.A.2`, `S-MD.A.2 -> S-MD.A.3`, `S-MD.A.2 -> S-MD.A.4`, `S-MD.A.3 -> S-MD.B.5`, `S-MD.A.4 -> S-MD.B.5`, `S-MD.B.5 -> S-MD.B.6`, `S-MD.B.5 -> S-MD.B.7`
