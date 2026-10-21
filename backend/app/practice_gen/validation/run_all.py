"""
Practice Generation — Validation Harness Runner

Runs the validators in the practice problem generation pipeline, in two bands.

PHASE 1 -- artifact-free. Runnable on a fresh clone by an agent that has authored
nothing. This is the fix-until-green loop:
  §0    pytest tests/unit (the harness's own tests — fast suite, slow deselected)
  §3    validate_dna (structure, feasibility, distractors)
  §2*   validate_compat (registry, coverage, monotonicity, reachability, producibility)
        validate_interest (interest invariance)
        validate_vocab (vocabulary gating and concept constraints, full-node mode)
  §1*/§4 validate_matrix (exhaustive behavioural matrix)
  §6A-E validate_capability_provision (declared, cited, covered, provided)
  §9    validate_render      §10 validate_grade      §8 validate_coverage
  §7    validate_census

PHASE 2 -- needs an agent-authored artifact on disk before it can run at all:
  §5/§6F-H validate_carried (the retired per-sample gates' frozen records, H6, rulings
        25/55: validation_reports/judgment/ and validation_reports/attestation/ are read,
        never re-filed; their confirmed defects are carried as content)
  §17   validate_stem_review (validation_reports/stem_review/)

The seam is artifact-dependence, not "does it need an LLM" -- every check here is
programmatic; the LLM only ever PRODUCES the artifact. Phase 2 is gated on Phase 1
being green, because a review or attestation is a judgment about specific rendered
seeds and any Phase 1 fix that changes generation invalidates it.

`--phase 1` / `--phase 2` runs one band and exits on that band alone. The phase of each
§-ref lives in `_manifest.CHECK_PHASE` -- one registry, read here and by
validate_capability, held complete by §8's `check_phase_registry_8` -- and is reconciled
against the phase it actually ran in by the Two-Direction block below.

EXIT CODES (owner ruling 27, landed 2026-10-09 as batch H2):
  0  integrity green and no content finding
  2  integrity green and content findings exist -- the generator work queue
  1  integrity failure: a stage crashed or never ran, a printed label is unclassified, a
     check whose label `_manifest.FINDING_CLASS` classes INTEGRITY failed (a mutation
     proof that does not hold, a stale artifact, registry drift, a unit test, ...)
Every finding is classified by the assertion LABEL that reports it -- the label on each
`  FAIL <label>` line a stage prints, and the `check` of each matrix finding -- never by
its message text. See `_classify_verdict`.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Dict, Optional, Set

# Hermeticity is pinned in this package's `__init__`, which runs before any submodule and
# therefore also covers `python -m ...validate_X` -- the form every mutation command uses.
# See `backend/app/practice_gen/validation/__init__.py` for the measurement, the Protocol 3
# banner, and the limitation this does NOT close.
from backend.app.practice_gen.validation import _PINNED_DATABASE_URL

from backend.app.practice_gen.validation import (
    validate_compat,
    validate_dna,
    validate_interest,
    validate_capability,
    validate_matrix,
    validate_census,
    validate_language,
    validate_reference,
    validate_options,
    validate_render,
    validate_grade,
    validate_obligations,
    validate_coverage,
    validate_vocab,
    validate_exhibit,
    validate_slots,
    validate_composition,
    validate_hint_contract,
    validate_stem_review,
    validate_carried,
    validate_determinism,
    validate_prose,
)
from backend.app.practice_gen.validation.validate_matrix import run_matrix_validation
from backend.app.practice_gen.validation._manifest import (
    CHECK_PHASE,
    CONTENT,
    FINDING_CLASS,
    INTEGRITY,
    finding_class,
    finding_key,
    refs_in_phase,
)

_PGEN_CONTRACT_PATH = Path(__file__).resolve().parents[4] / "docs" / "pgen_contract.md"
_OPERATOR_DOC_PATH = Path(__file__).resolve().parents[4] / "docs" / "testing_pipeline.md"

# §8 inventory: the assertions the RUNNER owns, as opposed to the ones it re-reports for
# the modules it drives. Each must be proven by a mutation naming it in
# `Mutation.asserts`, or excused in validate_coverage.UNPROVEN_ASSERTIONS.
ASSERTIONS = (
    "unit_tests",                          # §0: the fast suite passes
    # Every Phase 1 stage body runs inside the socket guard (2026-09-16). Declared here
    # rather than under §10 because it is a property of the RUNNER, not of the grading
    # contract -- §10's `grading_hermetic_10` keeps its own, narrower claim.
    "phase1_hermetic",
    # §0 is 399 tests and §8 does not inventory them one by one; §7's unit_tests floor
    # guards their number. A test a mutation names individually is inventoried here.
    "subtraction_candidate_pool_bounded",  # tests/unit/test_subtraction_candidate_pool.py
    # The judgment packet's sample allocation (plan step 2). Declared separately for the
    # same reason the line above is: a mutation that drives ONE test file proves that
    # property, not the §0 stage gate. Asserting `unit_tests` for these made the
    # allowlisted `unit_tests` entry read as proven, which §8 caught immediately as a
    # paid debt left on the register -- an accurate complaint about an inaccurate claim.
    "packet_variant_coverage_uncapped",    # tests/unit/test_packet_allocation.py
    "packet_interest_pinned",              # tests/unit/test_packet_allocation.py
    "attester_provider_variant_stratification",  # tests/unit/test_attester_packet_stratification.py
    # Owner ruling 22 (2026-10-07): every required clause classified once, selectors on
    # structured values only, needs_instrumentation nodes refused. Its own label for the
    # same reason as the line above -- its mutations drive ONE test file.
    "attester_clause_enumeration",         # tests/unit/test_clause_enumeration.py
    # The three-state determination (H-10, 2026-09-21). Declared here for the same reason
    # as the two lines above: its mutation drives ONE test file, so asserting `unit_tests`
    # would make the allowlisted `unit_tests` entry read as proven. `tests/tree_state.py`
    # is deliberately NOT a run_all stage -- it reports on the harness's own artifacts
    # rather than on pipeline behaviour, the same standing `tests/hardening_status.py` has
    # -- but the label it owns is still inventoried, because the verdict it can get wrong
    # (`certified` on a stale tree) tells the next session to skip the re-proof chain.
    "tree_state_certification",            # tests/unit/test_tree_state.py
    # A closed H-row carries per-check evidence in `progress` (owner ruling 62, 2026-10-21).
    # Inventoried here for the reason the line above gives: `tests/hardening_status.py` is
    # not a run_all stage either, but a closure it passes tells the next session a blocker
    # is done.
    "hardening_closure_evidenced",         # tests/hardening_status.py
    # Renderer invocation isolation (owner ruling 8, 2026-09-22). Declared here for the
    # same reason as the lines above -- its mutations drive ONE test file. The property
    # is not a pipeline behaviour but an EVIDENCE-INTEGRITY one, which is why it earns a
    # label of its own: `tests/frontend_renderer.py` is funnelled through by six call
    # sites including BOTH §5 and §6F, and when two of them collided it did not crash, it
    # silently attached one run's rendered visual evidence to the other run's samples.
    # Measured cost: §6F recorded 55 findings under concurrent load on a tree that had
    # 61, against 61 on three clean runs. A stage figure that moves with no source change
    # is the symptom. (A §5 figure of 1253-against-1252 was cited here originally and was
    # MISATTRIBUTED -- that difference is `_stage_judgment_reviews_5` appending one
    # aggregate finding the module's own CLI never emits, so both numbers are correct for
    # their entry point. Corrected 2026-09-22.)
    "renderer_invocation_isolation",       # tests/unit/test_frontend_renderer_isolation.py
    # The mutation runner's kill-safety marker is per invocation (2026-09-23). Declared
    # here for the same reason as the lines above -- its mutations drive ONE test file.
    # Like the renderer's, the property is EVIDENCE INTEGRITY: the marker was one fixed
    # path, so when two agents ran the corpus concurrently one run's normal exit deleted
    # the other's marker and four plants escaped into the worktree, two into commits.
    "mutation_marker_invocation_isolation",  # tests/unit/test_mutation_killsafe.py
    # A restored plant leaves no bytecode behind (2026-09-23). Found by executing the
    # corpus: a sub-second planted run put the restore in the plant's own second, and a
    # same-length plant's .pyc stayed live after the source was byte-identical -- seven
    # §6 baselines red, invisible to `restored_clean` and to `input_digest`.
    "mutation_restore_purges_bytecode",      # tests/unit/test_mutation_killsafe.py
    # A multi-file plant is all-or-nothing (2026-09-24). `_apply` validated an anchor and
    # wrote that file before looking at the next, so a plant whose SECOND anchor had moved
    # left the FIRST planted in real source with every recovery path blind to it: the
    # raise escaped before `originals` was returned, and `_IN_FLIGHT` was only updated on
    # the line after. Two mutations, because the fix has two sites -- validate every
    # anchor first, and register each file before its write lands.
    "mutation_apply_is_all_or_nothing",      # tests/unit/test_mutation_killsafe.py
    # The hint contract (2026-09-25): a hint chain explains the item it serves. It
    # replaced `fraction_hint_self_consistency`, which gated ONE dimension on ONE DNA
    # after a blind review found add-hints on subtract items (mat_g3_na_q4_7, 11 of
    # 19). The class was never fractions-specific: calendar hints asserting
    # "27 - 24 = 4", division hints asserting "82 ÷ 2 = 0", descending sorts walked
    # ascending, clock hands on timetables. One label per DIMENSION, because each is a
    # separate way to be wrong and each is proven by its own planted defect; the rule
    # itself is `backend/app/practice_gen/hint_contract.py`, called by the gate AND by
    # `adapter.apply_formatter` on every served problem.
    # MOVED 2026-10-10 (H5, ruling 30): the eleven per-dimension labels are now declared by
    # validate_hint_contract (§16), the content stage that sweeps the live tree.
    "packet_cross_process_determinism",     # tests/unit/test_phase_d_regressions.py
    # Every visual schema is classified as a medium or unmediated -- the direction
    # that fails on a NEW visual type rather than silently not covering it.
    "hint_contract_visuals_classified",    # tests/unit/test_hint_contract.py
    # The rule binds in production, not only in the gate.
    "hint_contract_enforced_at_serving",   # tests/unit/test_hint_contract.py
    # A hint builder that raises fails the item by name. `base_generator` swallowed
    # these until 2026-09-25 and shipped the item with NO hints.
    "hint_generation_fails_loud",          # tests/unit/test_hint_contract.py
    # A property statement keyed False must be false (found by the contract's own
    # guard: "Is (a × b) × 2 the same as a × (b × 2)?" keyed False at scalar 0.0).
    "property_statement_key_matches_truth",  # tests/unit/test_hint_contract.py
    # A filed review's `overall` follows from its own verdicts (2026-09-25). The filer is
    # tests-side tooling, but the stored field feeds `legacy_review_queue.json`'s census.
    "review_overall_matches_findings",      # tests/unit/test_file_reviews.py
    # One dispatch prefix, one reply: the filer refuses to overwrite a .responses copy
    # another record's digest binds (76 Phase B/C records broken that way, 2026-09-28).
    "review_response_copy_not_overwritten",  # tests/unit/test_file_reviews.py
    "contract_doc_matches_registry",
    "operator_doc_covers_registry",
    "two_direction_contract_match",
    # The stage ledger (H-03, 2026-09-12). Two directions, because a stage can fail to
    # produce a verdict in two different ways and they are not the same finding:
    "stage_failure_reaches_verdict",  # a stage that ran and reported findings fails the
                                      # run, read from the ledger rather than a flag per name
    "stage_ledger_complete",   # a scheduled stage never reached a verdict (crashed, or
                               # never entered after a fail-fast abort)
    "stage_phase_matches_manifest",  # a stage runs in a band its own refs are not
                                     # registered to (two registries, one fact)
    "stage_crashed_",          # one named stage raised. An f-string label: §8 inventories
                               # it by family, the way validate_matrix's are, because the
                               # stage name is part of the label and there are fifteen.
    # The exit-code split (owner ruling 27, H2, 2026-10-09). Each is its own label because
    # each is a separate way the verdict can be wrong, proven by its own mutation in
    # tests/unit/test_verdict.py:
    "finding_class_registry_complete",  # FINDING_CLASS vs the §8 inventory, both directions
    "finding_label_unclassified",       # a stage reported a label FINDING_CLASS does not
                                        # name, or failed without reporting any label
    "verdict_integrity_exits_1",        # an integrity finding reaches exit 1, whatever
                                        # content findings sit beside it
    "verdict_content_exits_2",          # content findings alone reach exit 2: not 1 (a
                                        # content leak into integrity) and not 0
)


def _parse_contract_section_refs() -> Set[str]:
    """
    Extract every '§1A'-style reference from docs/pgen_contract.md's rule
    table (R4/§3.5 doc_rem.md: the doc is the single source of truth for
    which checks are binding — a contract row pointing at a check this
    module doesn't know how to execute must fail CI, not drift silently).
    """
    if not _PGEN_CONTRACT_PATH.exists():
        raise FileNotFoundError(
            f"pgen_contract.md not found at '{_PGEN_CONTRACT_PATH}' — cannot verify "
            f"the contract table's checks are all implemented."
        )
    text = _PGEN_CONTRACT_PATH.read_text(encoding="utf-8")
    return set(re.findall(r"§[\w-]+", text))


# Single source of truth mapping contract sections to validation checkers.
# Keys are cross-checked against docs/pgen_contract.md's own §-refs below —
# a row in the doc naming a §-ref not in this dict (or vice versa) is a
# doc/harness drift and fails run_all (see the Two-Direction check).
CONTRACT_CHECKS: Dict[str, str] = {
    "§0": "pytest tests/unit: the harness's own unit tests pass (slow suite deselected)",
    "§1A": "validate_matrix: boundary exactness (0.0/1.0)",
    "§1B": "validate_matrix: containment sweep (monotonicity and window bounds)",
    "§1A-reach": "validate_matrix: scalar 1.0 reaches the competency maximum region",
    "§1C": "validate_matrix: execution matrix (variant x formatter combinations)",
    "§1C-reverse": "validate_matrix: reverse check (excluded combinations raise clear errors)",
    "§1C-coverage": "validate_matrix: every node/DNA/formatter has a non-empty execution matrix",
    "§1D": "validate_matrix: vocabulary/concept lint on final formatted output",
    "§1E": "validate_matrix: answer-key & interest theme invariance on formatted output",
    "§1F": "validate_matrix: question stem does not leak its own answer",
    "§1G": "validate_matrix: rendered visual payload is real and self-consistent",
    "§1H": "validate_matrix: every check a node's composition makes applicable actually ran on that node",
    "§1I": "validate_matrix: a true/false item family may not key every sample the same way",
    "§2": "validate_compat: registry/compatibility coverage & monotonicity",
    "§2B": "validate_compat: every formatter a node advertises can actually be served for it",
    "§2D": "validate_compat: a saved configuration may not serve content outside a node's competency",
    "§2E": "validate_compat: the correct option's position must not be predictable from the seed",
    "§2C": "validate_compat: a formatter a node advertises must be reachable by the student path, not merely servable when pinned",
    "§2F": "validate_compat: every node id referenced in the app must exist in the registry",
    "§2G": "validate_compat: every node's competency bounds parse to a well-formed shape — the tree-wide property behind the fixture table",
    "§2I": "validate_compat: a discrete variant a node DECLARES must be one it can actually produce — a shrinking floor; the silent packet skip that hid 65 of these is now recorded",
    "§2L": "validate_exhibit: a discrete variant a node DECLARES must reach the render -- recorded in given_values, or changing the problem against every sibling value -- and every Attester packet must build (content findings: run_all exits 2)",
    "§2J": "validate_compat: a competency naming a medium the learner works in (illustrate, represent, concrete, models, draw) is served in it on >= 50% of student-path items, every such clause classified (ruling 15)",
    "§2K": "validate_compat: the portal's batch feed (/practice/{id}/batch) serves exactly what the single-item student path serves, under the route's own default config",
    "§2H": "validate_compat: a competency naming BOTH cases of a dimension must not be bound to one of them — §2G proves bounds are well-formed, this proves they are faithful",
    "§3": "validate_dna: structural checks and difficulty profiles feasibility",
    "§4": "adapter runtime gate (VisualSchemaRegistry.validate on every served visual payload), observed by validate_matrix: a refusal is visual_schema_integrity at every generation site, by type (owner ruling 65); recorded only under is_visual, so ~67 of 151 nodes; non-visual response shape rests on the Pydantic model at runtime",
    "§5": "validate_carried PHASE 2 (H6, owner rulings 25/55): the retired §5 judgment records are frozen (carried_records_frozen), and every non-PASS verdict on a record that still replays is a content finding by lc + seed (or ruling 52's substitute) + owed build; validate_judgment's record checks are no longer a gate",
    "§6": "validate_capability PHASE 1: competency requirements declared, cited, covered, and provided — artifact-free, runs with validation_reports/attestation/ absent",
    "§6D": "validate_capability PHASE 1: a capability carried only by a generic textual formatter is not provided",
    "§6E": "validate_capability PHASE 1: a capability carried only by a `bounds` list most of the table shares is not provided",
    "§6F": "validate_carried PHASE 2 (H6, owner rulings 25/55): a standing NOT_PROVIDED verdict the provider table still claims, in a batch that still replays, is a content finding by lc + capability + owed build; no attestation is owed after retirement",
    "§6G": "validate_carried PHASE 2 (H6): the frozen attestation corpus, which carried 0 §6G findings at retirement (2026-10-17), is byte-identical (carried_records_frozen)",
    "§6H": "validate_carried PHASE 2 (H6): the frozen attestation corpus, which carried 0 §6H findings at retirement (2026-10-17), is byte-identical (carried_records_frozen)",
    "§7": "run_all: the suite's own census (nodes, unit tests, mutations) has not shrunk below its floor",
    "§8": "validate_coverage: every assertion the harness can emit is either proven by a mutation or on a shrinking allowlist",
    "§1J": "validate_language: an explicit count and its noun must agree in the rendered student text, nested quoted statements included",
    "§1K": "validate_options: a choice item must offer distinguishable choices, and exactly one of them may answer the question",
    "§1M": "validate_reference: a stem that points at a display must be served with one drawn",
    "§9": "validate_render: the payload a node emits must be renderable by the React component the student sees",
    "§10": "validate_grade: a known-correct answer must be graded correct, a known-wrong or malformed one refused, by all three graders — hermetically",
    "§11": "validate_obligations: the student-path obligation manifest is derived twice and agrees, and no registered formatter route is unreachable",
    "§12": "validate_render: current digest-bound React static-render evidence executes every production-reachable visual type and describes emitted markup",
    "§13": "validate_render: a correct interaction emitted by every production interactive visual route is accepted by the shared backend answer comparator",
    "§16": "validate_hint_contract: every lc's hint chains, on its stratified seeds, satisfy hint_contract.hint_chain_violations; a CONTENT stage labelled per dimension (owner ruling 30, moved from the unit suite in H5)",
    "§15": "validate_composition: a value a clause selector chose reaches non-hint learner-read text (by slot provenance, decided on fully instrumented renders), and a hint never quotes a run of numbers the item does not show (text stopgap); owner rulings 35/36",
    "§14": "validate_slots: every learner-read field is the text of a recorded template fill whose every slot lies inside its declared domain (structured slots, owner rulings 28/33/34)",
    "§18": "validate_determinism: every validate_slots.paths() render is identical under PYTHONHASHSEED 0 and 12345, so a seed reproduces its problem in every process (owner ruling 54); a differing render is content",
    "§17": "validate_stem_review: every lc's current stem families (validate_slots.paths) carry a fresh, valid, confirmed blind LLM approval and every clause is ruled producible (the stem review gate, owner rulings 24/26/44)",
}

_LAST_UNIT_TEST_COUNT: list = [None]


# ─── The stage ledger (H-03) ──────────────────────────────────────────────────
#
# MEASURED 2026-09-12, on this tree, by monkeypatching one mid-run stage to raise:
#
#     run_all returned      : None
#     run_all raised        : RuntimeError: planted stage crash
#     stage after the crash reached? grade_§10   : False
#     stage after the crash reached? coverage_§8 : False
#     stage after the crash reached? census_§7   : False
#     two-direction section printed : False
#     final summary printed         : False
#     any line naming the crash     : False
#
# One stage raising took THREE further gates (§10, §8, §7), the two-direction tripwire
# and the summary with it, and printed nothing naming what had been lost. An operator saw
# a traceback; they did not see that §10 never ran. That is worse than a red run, because
# a red run at least tells you which obligations were checked.
#
# So every stage is now DECLARED before anything executes, and each runs behind an
# exception boundary. The ledger records five states:
#
#   scheduled  -- declared for this phase, never reached (an earlier fail-fast abort).
#                 A FAILURE: an obligation nobody checked is not an obligation that passed.
#   attempted  -- entered, not finished (visible only if the process is killed outright)
#   completed  -- ran to the end and reported PASS
#   failed     -- ran to the end and reported findings. Its §-refs leave the two-direction
#                 comparison exactly as they did before: the stage DID run and DID report.
#   crashed    -- raised. Its §-refs STAY in the expected set, so the tripwire reports them
#                 as registered-but-not-executed and the crash cannot quietly delete its
#                 own obligations. That is the plan's requirement in one line: "a crash
#                 cannot remove its own expected references".
#
# `--fail-fast` still stops early, but stops AFTER recording, so even an aborted run says
# what it did and did not reach.


class StageResult:
    """One scheduled harness stage and what became of it."""

    __slots__ = ("name", "phase", "refs", "title", "state", "ok", "detail", "seconds",
                 "labels", "output")

    def __init__(self, name: str, phase: int, refs: tuple, title: str) -> None:
        self.name = name
        self.phase = phase
        self.refs = refs
        self.title = title
        self.state = "scheduled"
        self.ok: Optional[bool] = None
        self.detail = ""
        self.seconds = 0.0
        # Every assertion label this stage REPORTED as a finding, in order: each
        # `  FAIL <label>` line its body printed, plus any a stage body appends itself
        # (the matrix's structured findings). The verdict classifies the run from these.
        self.labels: list = []
        # Everything the stage body printed, kept for `content_finding_named` (ruling 52),
        # which reads every content block a stage reported.
        self.output = ""

    def __repr__(self) -> str:  # pragma: no cover - diagnostics only
        return f"StageResult({self.name!r}, {self.state!r}, ok={self.ok!r})"


# A finding line: exactly two spaces, FAIL, one space, an identifier. The identifier is
# the assertion label; §8 (`printed_check_labels`) already requires every literal
# `  FAIL <label>` site to be an identifier it inventories, so this reads an enforced
# convention rather than prose. Deeper-indented lines are detail and never match.
_FINDING_LINE = re.compile(r"^  FAIL ([A-Za-z_][A-Za-z0-9_]*)")


class _StdoutTee:
    """Write through to the real stdout while keeping a copy for label extraction."""

    def __init__(self, target) -> None:
        import io

        self._target = target
        self._copy = io.StringIO()

    def write(self, text: str) -> int:
        self._copy.write(text)
        return self._target.write(text)

    def flush(self) -> None:
        self._target.flush()

    def getvalue(self) -> str:
        return self._copy.getvalue()

    def __getattr__(self, name):  # fileno, isatty, encoding ... belong to the real stream
        return getattr(self._target, name)


def _printed_labels(text: str) -> list:
    """Every label a stage's output reported under `  FAIL <label>`, in order."""
    return [m.group(1) for m in map(_FINDING_LINE.match, text.splitlines()) if m]


class StageLedger:
    """The declared schedule, and the state each stage actually reached."""

    def __init__(self) -> None:
        self._stages = []

    def schedule(self, name: str, phase: int, refs: tuple, title: str) -> StageResult:
        if any(s.name == name for s in self._stages):
            raise ValueError(f"stage {name!r} is scheduled twice; stage names are keys")
        stage = StageResult(name, phase, refs, title)
        self._stages.append(stage)
        return stage

    def __iter__(self):
        return iter(self._stages)

    def get(self, name: str) -> StageResult:
        for stage in self._stages:
            if stage.name == name:
                return stage
        raise KeyError(name)

    def run(self, name: str, body) -> bool:
        """
        Execute one scheduled stage behind an exception boundary and a network guard.

        Returns the stage's ok flag. A crash becomes a NAMED failure that returns False
        and lets the run continue, instead of an exception that erases every stage after
        it along with the summary.

        THE NETWORK GUARD (`phase1_hermetic`). Every PHASE 1 stage body runs inside
        `tests.hermetic_db.no_network()`, so an outbound non-loopback connection from any
        of them is a named failure rather than a gate whose answer depends on an external
        host (H-01, Protocol 6). Until 2026-09-16 the socket guard ran in §10 alone --
        `hermetic_database()` is called in exactly one place, `validate_grade` -- so the
        other thirteen Phase 1 stages had no assertion covering outbound connections and
        a new network dependency would have surfaced only as flaky redness.

        A violation is recorded as `crashed`, not `failed`, and deliberately: the stage
        aborted without reaching a verdict, so its §-refs must stay in the expected set
        for the two-direction tripwire instead of being discarded the way a stage that
        genuinely ran and said "no" discards them.

        KNOWN LIMITATIONS (Scaling Mandate 6), each measured rather than assumed:
          * **The guard covers this process only.** `unit_tests` and `census_7` run pytest
            through `subprocess.run`, and `behavioural_matrix` fans out through
            `multiprocessing.Pool`, so a connection opened inside a CHILD process is not
            seen. Those three stages are guarded for their parent-side work alone.
          * **Phase 2 stages are not guarded.** The owed work named a Phase-1-wide gate
            and this is exactly that; §5 and §6F-§6H remain uncovered.
          * Everything `no_network()` itself cannot see stays invisible here: a C
            extension bypassing `socket.socket.connect`, and anything on loopback, which
            is allowed because `fastapi.testclient` needs it.
        """
        import time
        import traceback
        from contextlib import nullcontext

        from tests.hermetic_db import HermeticNetworkError, no_network

        from contextlib import redirect_stdout

        stage = self.get(name)
        stage.state = "attempted"
        started = time.monotonic()
        tee = _StdoutTee(sys.stdout)
        try:
            with (no_network() if stage.phase == 1 else nullcontext()), redirect_stdout(tee):
                ok = bool(body())
            # Read from what the stage PRINTED, whatever it returned: a stage that prints
            # `FAIL <label>` and returns True (§2L did, by design, until H2) still reported
            # a finding, and `stage_failure_reaches_verdict` could not see it.
            stage.output = tee.getvalue()
            stage.labels.extend(_printed_labels(stage.output))
            stage.state = "completed" if ok else "failed"
            stage.ok = ok
            return ok
        except HermeticNetworkError as exc:
            # Before the generic boundary below, or this reads as `stage_crashed_<name>`
            # and the one thing worth naming -- that a Phase 1 gate reached the network --
            # is the one thing the operator would not be told.
            stage.state = "crashed"
            stage.ok = False
            stage.detail = f"phase1_hermetic: {exc}"
            print(f"  FAIL phase1_hermetic: stage {name!r} attempted an outbound network "
                  f"connection, so its verdict would have depended on an external host "
                  f"(H-01, Protocol 6). {exc}")
            print(f"    - The ref(s) {list(stage.refs) or '(none)'} this stage would have "
                  f"executed are NOT marked executed, and stay in the expected set.")
            return False
        except BaseException as exc:  # noqa: BLE001 - a crash must not escape a stage
            stage.state = "crashed"
            stage.ok = False
            stage.detail = f"{type(exc).__name__}: {exc}"
            print(f"  FAIL stage_crashed_{name}: {stage.detail}")
            for line in traceback.format_exc().strip().splitlines()[-4:]:
                print(f"    | {line}")
            print(f"    - The ref(s) {list(stage.refs) or '(none)'} this stage would have "
                  f"executed are NOT marked executed, and stay in the expected set, so the "
                  f"two-direction check reports them rather than inheriting silence.")
            return False
        finally:
            stage.seconds = time.monotonic() - started


def _check_stage_phases(ledger: "StageLedger") -> list:
    """
    Every ref a stage declares must be registered to that stage's own phase.

    THE DRIFT THIS CATCHES: `_manifest.CHECK_PHASE` decides which band a contract ref
    belongs to, and the stage schedule decides which band actually RUNS it. They are two
    registries describing one fact, so they can disagree -- move §9 to Phase 2 in the
    manifest and `render_contract_9` still runs in Phase 1, where `--phase 2` would then
    report it as registered-but-never-executed forever and `--phase 1` would execute a ref
    it is not supposed to own. Nothing compared them until 2026-09-12.

    Not to be confused with run_all's `misphased` reconciliation further down, which
    compares `executed_phase` against the same registry `_record_phase` reads it from --
    defensive, and UNREACHABLE by construction while both sides share one source. That is
    recorded as a limitation rather than proved by a contrived plant.
    """
    problems = []
    for stage in ledger:
        for ref in stage.refs:
            registered = CHECK_PHASE.get(ref)
            if registered is None:
                problems.append(
                    f"stage {stage.name!r} declares ref {ref} which has no entry in "
                    f"_manifest.CHECK_PHASE, so `run_all --phase N` cannot place it."
                )
            elif registered != stage.phase:
                problems.append(
                    f"stage {stage.name!r} runs in phase {stage.phase} but declares ref "
                    f"{ref}, which _manifest.CHECK_PHASE registers to phase {registered}. "
                    f"One of the two is wrong; a ref cannot be owned by a stage in a band "
                    f"it is not registered to."
                )
    if problems:
        print(f"  FAIL stage_phase_matches_manifest: {len(problems)} stage/ref phase disagreement(s)")
        for problem in problems:
            print(f"    - {problem}")
    return problems


def _print_hermeticity_banner() -> None:
    """
    Say what was pinned, so the pin at the top of this module is not a silent default.

    Protocol 3 forbids silent defaults, and overriding a variable the operator may have set
    deliberately is exactly the kind of thing that has to announce itself -- otherwise the
    next person to debug a connection error has no way to know the harness took the wheel.
    The line also lands in the saved run log, which is what makes a filed run's hermeticity
    auditable after the fact rather than assumed.
    """
    had = _PINNED_DATABASE_URL
    if had:
        # Show only the scheme and host. The value is a live credential and this output is
        # pasted into evidence logs and commit messages.
        shown = had.split("://", 1)[0] + "://" + had.split("@")[-1].split("/")[0] \
            if "://" in had and "@" in had else "<set>"
        print(f"  DATABASE_URL pinned to empty for this run (was {shown}). "
              f"No band of this harness may use production Postgres.")
    elif had == "":
        print("  DATABASE_URL was already empty; pinned empty for this run.")
    else:
        print("  DATABASE_URL was unset; pinned empty for this run.")
    print("  Every Phase 1 stage body runs inside the socket guard (phase1_hermetic); an "
          "outbound non-loopback connection from one is a named failure.")
    print("  LIMITATION: the guard covers THIS process only. unit_tests and census_7 run "
          "pytest through subprocess, and behavioural_matrix fans out through "
          "multiprocessing, so a connection opened in a child process is not seen. "
          "Phase 2 stages are not guarded. See docs/pgen_contract.md §10.")


def _print_stage_ledger(ledger: "StageLedger", phase: Optional[int]) -> list:
    """
    Print the ledger and return the named failures it produces.

    A `scheduled` stage -- declared for this run and never entered -- is a failure in its
    own right. Before this existed, a fail-fast abort and a clean run of a smaller suite
    produced the same output.
    """
    in_scope = [s for s in ledger if phase is None or s.phase == phase]
    print("\n--- Stage Ledger ---")
    symbol = {"completed": "PASS", "failed": "FAIL", "crashed": "CRASH",
              "scheduled": "NOT RUN", "attempted": "INCOMPLETE"}
    for stage in in_scope:
        mark = symbol.get(stage.state, stage.state.upper())
        print(f"  {mark:<10} {stage.name:<30} phase {stage.phase}  {stage.seconds:6.1f}s"
              f"{'  ' + stage.detail if stage.detail else ''}")

    failures = []
    for stage in in_scope:
        if stage.state == "crashed":
            failures.append(f"{stage.name} CRASHED: {stage.detail}")
        elif stage.state in ("scheduled", "attempted"):
            failures.append(
                f"{stage.name} was scheduled for phase {stage.phase} and reached state "
                f"{stage.state!r}: its obligations {list(stage.refs) or '(none)'} were "
                f"never checked. An unchecked obligation is a failure, not a pass."
            )
    counts = {k: len([s for s in in_scope if s.state == k]) for k in symbol}
    print(f"  scheduled={len(in_scope)} completed={counts['completed']} "
          f"failed={counts['failed']} crashed={counts['crashed']} "
          f"not_run={counts['scheduled']} incomplete={counts['attempted']}")
    if failures:
        print(f"  FAIL stage_ledger_complete: {len(failures)} stage(s) did not run to a verdict")
        for failure in failures:
            print(f"    - {failure}")
    else:
        print("  PASS stage_ledger_complete: every scheduled stage ran to a verdict")
    return failures


def _run_unit_tests() -> bool:
    """
    Run the fast unit suite and report it as a harness stage (§0).

    Subprocess rather than in-process pytest: the validators are already imported here
    with module-level state (CAPABILITY_PROVIDERS is mutated by several mutation tests),
    and pytest collecting into this same interpreter would let a test's monkeypatching
    leak into the stages that run afterwards. A clean interpreter is the only honest way
    to run tests that plant mutations in the modules this harness is about to use.
    """
    import subprocess

    repo_root = Path(__file__).resolve().parents[4]
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/unit", "-q", "-p", "no:cacheprovider"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(repo_root)},
    )
    tail = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    summary = tail[-1] if tail else "(no output)"
    # "343 passed, 1 skipped, 2 deselected, 1 warning in 202.98s" -> 343. Recorded so §7
    # can assert the suite did not silently shrink; a test that stops running stops gating.
    m = re.search(r"(\d+) passed", summary)
    _LAST_UNIT_TEST_COUNT[0] = int(m.group(1)) if m else None
    if proc.returncode == 0:
        print(f"  PASS unit_tests ({summary})")
        return True
    print(f"  FAIL unit_tests ({summary}):")
    for line in proc.stdout.splitlines():
        if line.startswith("FAILED") or line.startswith("ERROR"):
            print(f"    - {line}")
    return False


def run_all(fail_fast: bool = False, phase: Optional[int] = None) -> int:
    """
    Run the harness. `phase=1` runs only the artifact-free band, `phase=2` only the band
    that needs an agent-authored artifact, `None` runs everything.

    --phase 1 exists because "Phase 1 is done" was not a claim this runner could make.
    The seam was decided per-ref for §6 on 2026-09-08 but 28 of the 35 refs carried no
    phase at all, so asserting Phase 1 meant running ten commands by hand and reading
    them -- which the Definition of Done exists to forbid. The band each stage belongs to
    is read from `_manifest.CHECK_PHASE`, never restated here.
    """
    if phase not in (None, 1, 2):
        raise ValueError(f"phase must be 1, 2 or None; got {phase!r}")
    banner = ("RUNNING ALL PRACTICE PROBLEM GENERATION VALIDATORS" if phase is None
              else f"RUNNING PHASE {phase} VALIDATORS "
                   f"({'artifact-free' if phase == 1 else 'needs an agent-authored artifact'})")
    print("======================================================================")
    print(banner)
    print("======================================================================")
    _print_hermeticity_banner()
    print()

    def _runs(p: int) -> bool:
        """True if the band `p` is in scope for this run."""
        return phase is None or phase == p


    # The DECLARED SCHEDULE. Every stage is named before anything runs, so the ledger can
    # tell "never reached" from "ran and passed" -- which straight-line code cannot.
    # `refs` is what the stage marks executed when it COMPLETES; the matrix's refs are
    # observed rather than declared (see its stage body), so it declares the set it is
    # held to and contributes the observed ones.
    ledger = StageLedger()
    _matrix_refs = ("§1A", "§1A-reach", "§1B", "§1C", "§1C-reverse", "§1C-coverage",
                    "§1D", "§1E", "§1F", "§1G", "§1H", "§1I", "§4")
    for _name, _phase, _refs, _title in (
        ("unit_tests",          1, ("§0",),  "Unit Tests (the harness's own tests)"),
        ("dna",                 1, ("§3",),  "DNA Structural and Parameter Checks"),
        ("compatibility",       1, ("§2", "§2B", "§2C", "§2D", "§2E", "§2F", "§2G",
                                    "§2H", "§2I", "§2J", "§2K"),
                                           "Compatibility, Coverage & Monotonicity"),
        ("interest_invariance", 1, (),      "Interest Invariance Checks"),
        ("vocabulary",          1, (),      "Vocabulary & Concept Gating Audits"),
        ("behavioural_matrix",  1, _matrix_refs, "Exhaustive Behavioral Matrix Validation"),
        ("capability_phase1",   1, (),      "Capability Contract Phase 1 (§6A-§6E)"),
        ("count_noun_1J",       1, ("§1J",), "Count/Noun Agreement (§1J)"),
        ("option_degeneracy_1K", 1, ("§1K",), "Option Degeneracy (§1K)"),
        ("dangling_reference_1M", 1, ("§1M",), "Dangling Visual Reference (§1M)"),
        ("variant_exhibit_2L",  1, ("§2L",), "Declared Variants Reach the Render (§2L)"),
        ("slot_domains_14",     1, ("§14",), "Structured Slots and Field Domains (§14)"),
        ("determinism_18",      1, ("§18",), "A Seed Reproduces Its Problem in Every Process (§18)"),
        ("composition_15",      1, ("§15",), "Composition: Selected Values and Hinted Runs (§15)"),
        ("hint_contract_16",    1, ("§16",), "Hint Contract over the Live Tree (§16)"),
        ("render_contract_9",   1, ("§9", "§12", "§13"),  "Render Contract (§9/§12/§13)"),
        ("grading_contract_10", 1, ("§10",), "Grading Contract (§10)"),
        ("assertion_coverage_8", 1, ("§8",), "Assertion Coverage (§8)"),
        ("obligation_manifest_11", 1, ("§11",), "Obligation Manifest (§11)"),
        ("census_7",            1, ("§7",),  "Suite Census (§7)"),
        ("carried_defects_5_6", 2, ("§5",),  "Carried Defects of the Retired §5/§6F Gates (H6)"),
        ("stem_review_17",      2, ("§17",), "Stem Review Gate (§17)"),
    ):
        if phase is None or phase == _phase:
            ledger.schedule(_name, _phase, _refs, _title)

    executed_checks: Set[str] = set()
    # Which PHASE each executed §-ref actually ran in, against which
    # validate_capability.CHECK_PHASE is reconciled below. Recorded rather than
    # assumed, for the same reason validate_matrix records LAST_EXECUTED_CHECKS: a
    # check that silently changes band is a check whose cost moved without anyone
    # deciding to move it.
    executed_phase: Dict[str, int] = {}

    def _phase_refs(phase: int) -> Set[str]:
        """The §6 refs registered to `phase` that this runner also contracts for.

        `CHECK_PHASE` also phases §6A/§6B/§6C, which findings cite but CONTRACT_CHECKS
        does not register as separate rows; intersecting keeps the two-direction check
        comparing like with like instead of reporting three permanent phantoms.
        """
        # validate_capability.CHECK_PHASE, NOT the harness-wide one: this records which
        # refs the CAPABILITY stages executed, and those are §6's alone. Reading the
        # manifest here made `_record_phase(1)` mark all 34 phase-1 refs executed from
        # inside the §6 stage -- the two-direction tripwire then passed only because the
        # other stages happened to have run too, and the misphased lookup below crashed
        # with KeyError('§4'). A run that claims a check ran because a registry lists it
        # is the exact failure this block exists to catch.
        return {ref for ref, p in validate_capability.CHECK_PHASE.items()
                if p == phase and ref in CONTRACT_CHECKS}

    def _record_phase(phase: int) -> None:
        for ref in _phase_refs(phase):
            executed_checks.add(ref)
            executed_phase[ref] = phase

    # 1. Unit tests (§0) — the harness's own tests.
    #
    # run_all did not run pytest until 2026-08-20, and the cost of that blind spot is
    # measured: two capability-gate tests sat red on HEAD for an unknown number of ticks
    # (one of them guarding the very freshness machinery §6F depends on), and a reroute
    # in an earlier tick broke three orchestrator tests that stayed red for three more
    # ticks while every tick report said the tree was clean. Green stages over red tests
    # is exactly the "green is not evidence" failure this harness exists to prevent.
    #
    # Deselects `slow` (tests/pytest.ini does this by default): the two slow tests spawn
    # process pools and take 15-40 minutes each, which is what made a plain pytest run
    # look like a deadlock for five ticks. The fast suite is ~35s, so it runs FIRST --
    # there is no sense spending 40 minutes on the matrix when the harness's own tests
    # are broken.
    def _stage_unit_tests() -> bool:
        print("--- Unit Tests (the harness's own tests) ---")
        ok = _run_unit_tests()
        if ok:
            executed_checks.add("§0")
        return ok

    if _runs(1):
        unit_ok = ledger.run("unit_tests", _stage_unit_tests)
        if not unit_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        unit_ok = True

    def _stage_dna() -> bool:
        print("\n--- DNA Structural and Parameter Checks ---")
        dna_results = validate_dna.validate_all_dnas()
        dna_failed = [c for c, errs in dna_results.items() if any(not e.startswith("WARN") for e in errs)]

        feasibility_results = validate_dna.run_all_feasibility_checks()
        feasibility_failed = [c for c, errs in feasibility_results.items() if errs]

        dna_ok = len(dna_failed) == 0 and len(feasibility_failed) == 0
        if dna_ok:
            executed_checks.add("§3")
        elif fail_fast:
            print("  ABORT after DNA validation (fail-fast active)")
            return dna_ok
        return dna_ok

    if _runs(1):
        dna_ok = ledger.run("dna", _stage_dna)
        if not dna_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        dna_ok = True

    # 2. Compatibility
    def _stage_compatibility() -> bool:
        print("\n--- Compatibility, Coverage & Monotonicity ---")
        compat_ok = validate_compat.validate_all()
        if compat_ok:
            executed_checks.add("§2")
            executed_checks.add("§2B")
            executed_checks.add("§2D")
            executed_checks.add("§2E")
            executed_checks.add("§2C")
            executed_checks.add("§2F")
            executed_checks.add("§2G")
            executed_checks.add("§2H")
            executed_checks.add("§2I")
            executed_checks.add("§2J")
            executed_checks.add("§2K")
        elif fail_fast:
            print("  ABORT after compatibility validation (fail-fast active)")
            return compat_ok
        return compat_ok

    if _runs(1):
        compat_ok = ledger.run("compatibility", _stage_compatibility)
        if not compat_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        compat_ok = True

    # 3. Interest Invariance
    def _stage_interest_invariance() -> bool:
        print("\n--- Interest Invariance Checks ---")
        interest_results = validate_interest.validate_all_interest_invariance()
        interest_failed = [c for c, errs in interest_results.items() if errs]
        interest_ok = len(interest_failed) == 0
        if not interest_ok and fail_fast:
            print("  ABORT after interest invariance (fail-fast active)")
            return interest_ok
        return interest_ok

    if _runs(1):
        interest_ok = ledger.run("interest_invariance", _stage_interest_invariance)
        if not interest_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        interest_ok = True

    # 4. Vocabulary & Concept Gating (Full-Node Mode)
    def _stage_vocabulary() -> bool:
        print("\n--- Vocabulary & Concept Gating Audits (Full-Node Mode) ---")
        vocab_results = validate_vocab.run_all_vocab_audits(sample_count=2)
        vocab_failed = []
        for nid, audit in vocab_results.items():
            if audit["pass_rate"] < 1.0:
                vocab_failed.append((nid, audit["violations"]))
        vocab_ok = len(vocab_failed) == 0
        if not vocab_ok:
            print(f"  FAIL vocab_audit_pass_rate ({len(vocab_failed)} node(s) below 1.00):")
            # Every violation, one finding each, by lc and seed (rulings 23, 52).
            for nid, violations in vocab_failed:
                for violation in violations:
                    print(f"    - {nid}: {violation}. Owed: remove the vocabulary or concept "
                          f"past the lc's gate (Content Rule 1).")
            if fail_fast:
                return vocab_ok
        else:
            print("  PASS vocabulary gating audit (all nodes)")
        return vocab_ok

    if _runs(1):
        vocab_ok = ledger.run("vocabulary", _stage_vocabulary)
        if not vocab_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        vocab_ok = True

    # 5. Exhaustive Behavioral Matrix
    def _stage_behavioural_matrix() -> bool:
        print("\n--- Exhaustive Behavioral Matrix Validation ---")
        # Run matrix validator. We set workers=0 for auto-detection.
        matrix_code = run_matrix_validation(fail_fast=fail_fast, workers=0)
        matrix_ok = matrix_code == 0
        # The matrix prints a finding as `[dna / formatter] check (seed N)`, not as a
        # `  FAIL <label>` line, so its labels are read from its structured findings
        # (owner ruling 27): one label per finding, the `check` it names. A failed matrix
        # run with NO structured finding reports no label, and the verdict reads that as
        # integrity (`finding_label_unclassified`) rather than guessing.
        ledger.get("behavioural_matrix").labels.extend(
            str(f.get("check")) for f in validate_matrix.LAST_FAILURES)
        # The matrix's §-refs are *observed*, not assumed: validate_matrix records an
        # id at each check site when that site actually evaluates an assertion.
        # `.update(...)`, never `|=`: inside a stage function an augmented assignment
        # REBINDS the name and makes it local, which is an UnboundLocalError rather
        # than a contribution to the outer set. Caught by test_stage_ledger.py the
        # first time it ran, which is what those tests are for.
        executed_checks.update(validate_matrix.LAST_EXECUTED_CHECKS)

        # §1H — per-node applicability. The union above proves each check ran SOMEWHERE;
        # this proves each ran on every node whose own composition demands it. Without it a
        # check can quietly stop reaching 150 of 151 nodes and the suite still reports green.
        applicability_errors = validate_matrix.applicability_failures(
            validate_matrix._EXECUTED_BY_NODE
        )
        # §1E, §4 and §1I depend on what a seed happens to produce, so applicability cannot
        # predict them and a node that silently stops exercising one is invisible. Comparison
        # against the last recorded run can see it.
        # Printed under its OWN label since 2026-10-17 (H-02): until then a regression was
        # appended to the applicability list and printed as per_node_applicability_1H, so
        # `coverage_regression_1H` was inventoried and classified but never emitted.
        regression_errors = validate_matrix.coverage_regressions(
            validate_matrix._EXECUTED_BY_NODE
        )
        executed_checks.add("§1H")
        if applicability_errors:
            matrix_ok = False
            print(f"  FAIL per_node_applicability_1H (§1H applicability, {len(applicability_errors)} node(s)):")
            for e in applicability_errors[:10]:
                print(f"    - {e}")
            if len(applicability_errors) > 10:
                print(f"    ... and {len(applicability_errors) - 10} more.")
        else:
            print(f"  PASS §1H applicability (all {len(validate_matrix._EXECUTED_BY_NODE)} "
                  f"nodes ran every check their composition makes applicable)")
        if regression_errors:
            matrix_ok = False
            print(f"  FAIL coverage_regression_1H ({len(regression_errors)} node(s) stopped "
                  f"exercising a check they ran on the recorded run):")
            for e in regression_errors[:10]:
                print(f"    - {e}")
            if len(regression_errors) > 10:
                print(f"    ... and {len(regression_errors) - 10} more.")
        else:
            print("  PASS coverage_regression_1H (no node stopped exercising §1E/§4/§1I)")

        if not matrix_ok and fail_fast:
            print("  ABORT after matrix validation (fail-fast active)")
            return matrix_ok
        return matrix_ok

    if _runs(1):
        matrix_ok = ledger.run("behavioural_matrix", _stage_behavioural_matrix)
        if not matrix_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        matrix_ok = True

    # 7. Capability Contract (§6) — in its two phases.
    #
    # The seam is NOT "does this check need an LLM": every §6 check is programmatic,
    # and the LLM's only job is to PRODUCE an attestation, never to validate one. The
    # seam is whether a check needs an AGENT-AUTHORED ARTIFACT to exist before it can
    # run at all. §6A–§6E do not (knowledge graph, `requires`, CAPABILITY_PROVIDERS:
    # 75 findings in 0.1s, runs with validation_reports/attestation/ absent). §6F–§6H
    # do, and freshness re-renders every attested seed: 90 findings in 9.9s.
    #
    # Until 2026-09-08 both ran on ONE boolean and added their six §-refs together, so
    # 75 findings that belong in the fix-until-green loop were filed in a ~865-finding
    # Phase-2 backlog and nothing in the harness could tell the two bands apart. The
    # phase of each ref is read from validate_capability.CHECK_PHASE rather than
    # restated here — one registry, so a second copy cannot disagree with it.
    def _print_tagged(tagged: list, title: str) -> None:
        """Print §6's findings one `  FAIL <label>` group per label, CONTENT first.

        The INTEGRITY labels (ground truth, declaration sync, the phase seam) print under
        their own names so the verdict classifies them apart from the content rollup
        `capability_contract` -- which is what makes a lock violation exit 1 and a missing
        provider exit 2 when both sit in the same stage (owner ruling 27).
        """
        groups: Dict[str, list] = {}
        for label, finding in tagged:
            groups.setdefault(label, []).append(finding)
        order = sorted(groups, key=lambda lb: (lb != validate_capability.CONTENT_ROLLUP, lb))
        for label in order:
            errs = groups[label]
            if label == validate_capability.CONTENT_ROLLUP:
                print(f"  FAIL {label} ({title}, {len(errs)} content finding(s)):")
            else:
                print(f"  FAIL {label} ({title}, {len(errs)} finding(s)):")
            # Content prints whole (ruling 23: every finding by name); integrity is cut at 10.
            shown = errs if label == validate_capability.CONTENT_ROLLUP else errs[:10]
            for err in shown:
                print(f"    - {err}")
            if len(errs) > len(shown):
                print(f"    ... and {len(errs) - len(shown)} more.")

    def _stage_capability_phase1() -> bool:
        print("\n--- Capability Contract Phase 1 (artifact-free — §6A–§6E) ---")
        tagged = validate_capability.provision_findings_tagged()
        # No floor since 2026-10-17 (owner ruling 53): every content finding is reported by
        # name (exit 2), and an integrity finding exits 1 by its own label.
        provision_ok = not validate_capability.provision_failed(tagged)
        if provision_ok:
            _record_phase(1)
            print("  PASS capability_contract (Phase 1: no content or integrity finding)")
        else:
            _print_tagged(tagged, "Phase 1")
            if fail_fast:
                return provision_ok
        return provision_ok

    if _runs(1):
        provision_ok = ledger.run("capability_phase1", _stage_capability_phase1)
        if not provision_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1
    else:
        provision_ok = True

    # PHASE 2 -- the retired per-sample gates (H6, owner rulings 25 and 55). §5's judgment
    # reviews and §6F-§6H's attestations stopped being gates once §17 and §14 were each
    # proven by mutation. Their records are frozen history; the defects they confirmed are
    # carried into the generator work queue by ONE content stage, named by lc + seed (or
    # ruling 52's substitute) + owed build, and cleared only when the reviewed render no
    # longer replays (the lc then owes a §17 re-judgment). validate_judgment and
    # validate_capability's Phase 2 checks stay in the tree with their mutations; run_all
    # no longer runs them, because no record can be filed against them.
    def _stage_carried_defects_5_6() -> bool:
        print("\n--- Carried Defects of the Retired §5/§6F Gates (H6) ---")
        ok = validate_carried.validate_all()
        if ok:
            executed_checks.add("§5")
            _record_phase(2)
        return ok

    if _runs(2):
        carried_ok = ledger.run("carried_defects_5_6", _stage_carried_defects_5_6)
        if not carried_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1

    def _stage_stem_review_17() -> bool:
        print("\n--- Stem Review Gate (§17) ---")
        # Owner rulings 24/26/44 (H4): the LLM half of ruling 24. Every lc's stem families, on
        # the paths §14 domain-checks, must carry a fresh, valid, confirmed blind approval, and
        # every clause must be ruled producible. Phase 2: it reads validation_reports/stem_review/.
        # Its labels are CONTENT except stem_family_unpacketed_17 and stem_review_hash_drift_17.
        ok = validate_stem_review.validate_all()
        if ok:
            executed_checks.add("§17")
        return ok

    if _runs(2):
        stem_ok = ledger.run("stem_review_17", _stage_stem_review_17)
        if not stem_ok and fail_fast:
            _print_stage_ledger(ledger, phase)
            return 1

    # The six stages below are all Phase 1: each reads code, the knowledge graph or the
    # harness's own bookkeeping, and none needs an agent-authored artifact on disk. Until
    # 2026-09-12 they shared ONE `if _runs(1):` block, so a raise in any of them took the
    # remaining five, the two-direction tripwire and the summary with it (H-03, measured).
    # Each is now its own scheduled stage behind its own exception boundary.
    #
    # Each marks its ref executed only when it COMPLETES. That is a deliberate change from
    # the unconditional `executed_checks.add(...)` these six used to do: with the ledger
    # driving the two-direction comparison, a failed stage's refs are removed from BOTH
    # sets, so the net result is identical -- and a CRASHED stage now keeps its refs in the
    # expected set instead of quietly deleting its own obligations.
    def _stage_count_noun_1J() -> bool:
        print("\n--- Count/Noun Agreement (§1J) ---")
        # Two bounded mechanical lints on the text a pupil READS, added 2026-09-12. They
        # sit next to §9 because all three drive the student path rather than stopping at
        # FormattedProblem. Neither is a test of age-appropriate language: §1D owns
        # vocabulary gating and the judgment reviews own reading load. Both were activated
        # at a measured zero (Scaling Mandate 5) -- §1J after four live stems were fixed.
        ok = validate_language.validate_all()
        if ok:
            executed_checks.add("§1J")
        return ok

    def _stage_option_degeneracy_1K() -> bool:
        print("\n--- Option Degeneracy (§1K) ---")
        ok = validate_options.validate_all()
        if ok:
            executed_checks.add("§1K")
        return ok

    def _stage_dangling_reference_1M() -> bool:
        print("\n--- Dangling Visual Reference (§1M) ---")
        # The third bounded lint on what a pupil READS, added 2026-09-21. Activated at a
        # measured zero (Scaling Mandate 5): the four nodes whose stems pointed at an
        # undrawn display -- mat_g1_na_q4_1, mat_g2_mg_q4_2, mat_g3_mg_q1_4,
        # mat_g3_mg_q1_5 -- were all given the visual their competencies name BEFORE this
        # gate landed, so its baseline is genuinely zero rather than dispositioned around.
        ok = validate_reference.validate_all()
        if ok:
            executed_checks.add("§1M")
        return ok

    def _stage_variant_exhibit_2L() -> bool:
        print("\n--- Declared Variants Reach the Render (§2L) ---")
        # Owner ruling 26: §2I proves a declared variant renders; this proves the render
        # SHOWS it, and builds every Attester packet so a refused one is named before any
        # dispatch. Its two labels are CONTENT (owner ruling 27, H2): a finding fails this
        # stage and makes run_all exit 2 -- the generator work queue -- not 1.
        ok = validate_exhibit.validate_all()
        if ok:
            executed_checks.add("§2L")
        return ok

    def _stage_slot_domains_14() -> bool:
        print("\n--- Structured Slots and Field Domains (§14) ---")
        # Owner rulings 24/28/33/34 (H3): every learner-read field must be the text of a
        # template fill its generator recorded, with every slot inside its declared domain.
        # Un-instrumented sites are CONTENT findings that shrink as the rollout proceeds
        # (ruling 34); only an unresolvable domain id is integrity.
        ok = validate_slots.validate_all()
        if ok:
            executed_checks.add("§14")
        return ok

    def _stage_determinism_18() -> bool:
        print("\n--- A Seed Reproduces Its Problem in Every Process (§18) ---")
        # Owner ruling 54: every path §14 checks is rendered under two PYTHONHASHSEEDs in
        # child processes and compared. A differing render is CONTENT (lc + seed + owed);
        # a failed child or differing path sets is integrity.
        ok = validate_determinism.validate_all()
        if ok:
            executed_checks.add("§18")
        return ok

    def _stage_composition_15() -> bool:
        print("\n--- Composition: Selected Values and Hinted Runs Reach the Item (§15) ---")
        # Owner rulings 35/36 (H5): what a selector chose must reach the item, decided by
        # slot provenance where §14 accounts every field (undecided renders are counted,
        # never guessed), plus a labelled text stopgap for hints quoting unshown runs.
        # Both labels are CONTENT and never refuse serving.
        ok = validate_composition.validate_all()
        if ok:
            executed_checks.add("§15")
        return ok

    def _stage_hint_contract_16() -> bool:
        print("\n--- Hint Contract over the Live Tree (§16) ---")
        # Owner ruling 30 (H5): the live hint sweep left the unit suite, where one
        # generator's hint defect made the run integrity-red. Same seeds, same rule,
        # labelled by dimension; content.
        ok = validate_hint_contract.validate_all()
        if ok:
            executed_checks.add("§16")
        return ok

    def _stage_render_contract_9() -> bool:
        print("\n--- Render Contract (§9/§12) ---")
        # The first stage that looks past FormattedProblem at what the STUDENT receives.
        # Everything above validates the pipeline's data; this asks whether the React
        # component can render it. It was an ungated auditor until 2026-08-28 and had been
        # holding 12 critical findings across 4 nodes the whole time.
        ok = validate_render.validate_all()
        if ok:
            executed_checks.add("§9")
            executed_checks.add("§12")
            executed_checks.add("§13")
        return ok

    def _stage_grading_contract_10() -> bool:
        print("\n--- Grading Contract (§10) ---")
        # The worst defect class in the system: a pupil does the mathematics right and is
        # told they are wrong. Three graders serve answers and can disagree about one.
        # Hermetic and bidirectional since 2026-09-12 (H-01): it also submits a
        # known-wrong and a malformed answer and requires all three graders to REFUSE
        # them, because an always-true grader passed the accept-only version perfectly.
        ok = validate_grade.validate_all()
        if ok:
            executed_checks.add("§10")
        return ok

    def _stage_assertion_coverage_8() -> bool:
        print("\n--- Assertion Coverage (§8) ---")
        # Replaces "N of M checks proven", which counted a contract REF as proven when one
        # of its sub-assertions was. validate_matrix alone emits 38 assertion labels behind
        # ~11 refs, so that number flattered the harness considerably.
        ok = validate_coverage.validate_all()
        if ok:
            executed_checks.add("§8")
        return ok

    def _stage_obligation_manifest_11() -> bool:
        print("\n--- Obligation Manifest (§11) ---")
        # Counts the reachable student-path space WITHOUT generating anything, twice, by
        # two different traversals of the production tables. The plan's recorded figure of
        # 4,325 obligations could not be reproduced and its probe is not on disk, which is
        # exactly what this acceptance check exists to catch.
        ok = validate_obligations.validate_all()
        if ok:
            executed_checks.add("§11")
        return ok

    def _stage_census_7() -> bool:
        print("\n--- Suite Census (§7) ---")
        ok = validate_census.validate_all()
        if ok:
            executed_checks.add("§7")
        return ok

    # These stages' results reach the verdict through the LEDGER (`failed_stages` below),
    # not through one flag per name. Until 2026-10-09 this loop dispatched each result to
    # a flag by an if/elif on the stage name, and its catch-all `else` was census_7's:
    # dangling_reference_1M, added later, had no branch, so its result was written into
    # census_ok and overwritten by census_7 a moment after. Measured that day with the
    # unit suite's own stubbed harness: §1M failing and every other stage green ->
    # run_all(phase=1) returned 0 while the ledger printed `FAIL dangling_reference_1M`.
    # A name-keyed dispatch is an allowlist, and an allowlist drifts silently.
    if _runs(1):
        for _stage_name, _stage_body in (
            ("count_noun_1J", _stage_count_noun_1J),
            ("option_degeneracy_1K", _stage_option_degeneracy_1K),
            ("dangling_reference_1M", _stage_dangling_reference_1M),
            ("variant_exhibit_2L", _stage_variant_exhibit_2L),
            ("slot_domains_14", _stage_slot_domains_14),
            ("determinism_18", _stage_determinism_18),
            ("composition_15", _stage_composition_15),
            ("hint_contract_16", _stage_hint_contract_16),
            ("render_contract_9", _stage_render_contract_9),
            ("grading_contract_10", _stage_grading_contract_10),
            ("assertion_coverage_8", _stage_assertion_coverage_8),
            ("obligation_manifest_11", _stage_obligation_manifest_11),
            ("census_7", _stage_census_7),
        ):
            _stage_ok = ledger.run(_stage_name, _stage_body)
            if not _stage_ok and fail_fast:
                print(f"  ABORT after {_stage_name} (fail-fast active)")
                _print_stage_ledger(ledger, phase)
                return 1

    print("\n--- Two-Direction Contract Verification ---")
    contract_match_ok = True
    registry_refs = set(CONTRACT_CHECKS.keys())

    # Keep the three directions independent. Until 2026-09-15 they shared one try block:
    # a contract-doc failure skipped the operator-doc and executed-ref checks entirely,
    # and all three failures were mislabeled as two_direction_contract_match.
    try:
        # (doc_rem.md §3.5 drift tripwire) docs/pgen_contract.md is the single
        # source of truth for which §-refs are binding. A contract row naming
        # a §-ref this module doesn't implement — or an implemented check the
        # doc doesn't mention — is drift, and fails the run.
        doc_refs = _parse_contract_section_refs()
        if doc_refs != registry_refs:
            raise AssertionError(
                f"Drift between docs/pgen_contract.md and run_all.py's CONTRACT_CHECKS registry!\n"
                f"  In contract doc but not implemented: {doc_refs - registry_refs}\n"
                f"  Implemented but not in contract doc: {registry_refs - doc_refs}"
            )
        print("  PASS contract_doc_matches_registry")
    except (AssertionError, FileNotFoundError) as exc:
        print(f"  FAIL contract_doc_matches_registry: {exc}")
        contract_match_ok = False

    try:
        # The OPERATOR doc drifts the same way and had no tripwire. Measured 2026-08-28:
        # docs/testing_pipeline.md was 83 lines last touched 2026-07-31 and named 3 of the
        # 24 checks then registered, while asserting a "CI-enforced harness" that had been
        # deleted six weeks earlier. Someone deploying or operating this reads that file.
        #
        # Deliberately a FLOOR, not equality: pgen_contract.md is the binding table and
        # must match exactly, whereas testing_pipeline.md is prose that explains a subset.
        # Requiring every ref would force boilerplate; requiring a floor stops it rotting.
        text = _OPERATOR_DOC_PATH.read_text(encoding="utf-8")
        named = {r for r in registry_refs if r in text}
        floor = 12
        if len(named) < floor:
            raise AssertionError(
                f"docs/testing_pipeline.md names only {len(named)} of "
                f"{len(registry_refs)} registered checks (floor {floor}). The operator "
                f"documentation has fallen behind the pipeline it describes; a reader "
                f"is being told about a harness that no longer exists. Missing: "
                f"{sorted(registry_refs - named)[:12]}"
            )
        print(f"  PASS operator_doc_covers_registry ({len(named)}/{len(registry_refs)} refs, floor {floor})")
    except (AssertionError, FileNotFoundError) as exc:
        print(f"  FAIL operator_doc_covers_registry: {exc}")
        contract_match_ok = False

    try:
        # The PROSE drifts too, and `contract_doc_matches_registry` reads only `§` tokens.
        # Measured 2026-10-20: it passed with twelve backticked names in the contract that no
        # commit under backend/ or tests/ ever held (owner rulings 62-63). Every backticked
        # name or commit hash must exist in current code or in history; see validate_prose.
        if validate_prose.report(_PGEN_CONTRACT_PATH):
            contract_match_ok = False
    except (RuntimeError, FileNotFoundError) as exc:
        print(f"  FAIL contract_prose_identifiers_resolve: {exc}")
        contract_match_ok = False

    try:
        # Compare the checks the contract table claims are binding against the
        # checks the harness *observed itself* running. Under --phase, only the band
        # that ran is in scope -- comparing a phase-1 run against all 35 refs would
        # report every phase-2 ref as "registered but not executed" forever, which
        # would make the drift tripwire useless in exactly the mode meant to be run
        # after every edit.
        expected_subset = set(CONTRACT_CHECKS.keys())
        if phase is not None:
            expected_subset &= refs_in_phase(phase)
        # LEDGER-DRIVEN since 2026-09-12 (H-03). This used to be six hand-written
        # `if not X_ok: discard(...)` pairs, and they were wrong in two directions at
        # once: the ref lists were incomplete (§2C-§2I were never discarded with §2, and
        # §1J/§1K/§9/§10/§8/§7 had no pairs at all), and a stage that CRASHED discarded
        # its refs exactly like one that ran and reported -- so a crash deleted its own
        # obligations from the comparison meant to notice they were missing.
        #
        # Now: a FAILED stage's refs leave both sets, as before. A CRASHED or NEVER-RUN
        # stage's refs STAY in the expected set, so the tripwire below names them.
        for _stage in ledger:
            if phase is not None and _stage.phase != phase:
                continue
            if _stage.state == "failed":
                expected_subset -= set(_stage.refs)
                executed_checks -= set(_stage.refs)
        # Per PHASE, not per stage: a red Phase 1 no longer suppresses the §6F/§6G/§6H
        # rows, and a red Phase 2 no longer suppresses §6/§6D/§6E. Six hand-written
        # discard pairs on one boolean is what made the seam invisible here too.
        for _phase, _stage_name in ((1, "capability_phase1"), (2, "carried_defects_5_6")):
            try:
                if ledger.get(_stage_name).state != "failed":
                    continue
            except KeyError:
                # DISPOSITION: checked -- a stage absent from the ledger was not scheduled
                # for this --phase run, so it owes no refs and there is nothing to discard.
                # The ledger itself reports any stage that WAS scheduled and never ran.
                continue  # not scheduled in this --phase run
            for _ref in _phase_refs(_phase):
                expected_subset.discard(_ref)
                executed_checks.discard(_ref)

        if executed_checks != expected_subset:
            raise AssertionError(
                f"Drift between contract registry and executed harness verifications!\n"
                f"  Executed but not registered: {executed_checks - expected_subset}\n"
                f"  Registered but not executed: {expected_subset - executed_checks}"
            )

        # Third direction, added with the §6 phase split: a ref must have run in the
        # phase it is REGISTERED to. `_record_phase` derives its refs from CHECK_PHASE,
        # so this catches the remaining way they can disagree — a stage calling
        # `_record_phase` with the wrong phase, which would otherwise only show up as a
        # confusing "registered but not executed" for the refs it skipped.
        #
        # This is the runner's half of the reconciliation and it is only reachable by a
        # full `run_all`. The half a mutation can prove in ten seconds is
        # validate_capability's `capability_phase_partition_6`, which holds each half's
        # FINDINGS to the same registry.
        misphased = {ref: (got, validate_capability.CHECK_PHASE.get(ref))
                     for ref, got in executed_phase.items()
                     if got != validate_capability.CHECK_PHASE.get(ref)}
        if misphased:
            raise AssertionError(
                f"Drift between validate_capability.CHECK_PHASE and the phase each check "
                f"actually ran in!\n"
                + "\n".join(f"  {ref}: ran in Phase {got}, registered as Phase {want}"
                             for ref, (got, want) in sorted(misphased.items()))
            )
        print("  PASS two_direction_contract_match")
    except (AssertionError, FileNotFoundError) as exc:
        print(f"  FAIL two_direction_contract_match: {exc}")
        contract_match_ok = False

    # The ledger, printed before the verdict. A run that crashed a stage and a run that
    # passed a smaller suite used to look the same from here; now the schedule and what
    # became of each stage are on the page, and an unreached obligation is a failure in
    # its own right rather than an absence nobody can see.
    ledger_failures = _print_stage_ledger(ledger, phase)
    phase_problems = _check_stage_phases(ledger)
    if not phase_problems:
        print("  PASS stage_phase_matches_manifest: every stage's refs are registered to "
              "the band that stage runs in")
    ledger_failures = ledger_failures + phase_problems
    naming = content_naming_failures(ledger, phase)
    integrity, content = _classify_verdict(ledger, phase)
    integrity += [f"content_finding_named: {p}" for p in naming]
    if not contract_match_ok:
        integrity.append("the two-direction contract checks above failed "
                         "(contract_doc_matches_registry / operator_doc_covers_registry / "
                         "contract_prose_identifiers_resolve / two_direction_contract_match)")
    integrity = ledger_failures + integrity
    return _print_verdict(integrity, content, phase)


# ─── Every content finding is named (owner rulings 23 and 52) ─────────────────

def content_naming_failures(ledger: "StageLedger", phase: Optional[int]) -> list:
    """
    `content_finding_named`: every content finding a stage reported names its lc (or
    route), a witness seed or ruling 52's substitute, and an owed build -- and every one is
    printed. Read from each stage's own captured output (`validate_naming`), and for the
    matrix from its structured findings through the text it prints (`named_finding`).
    INTEGRITY: an unnamed finding is the harness failing ruling 23's exit test, not content.
    """
    from backend.app.practice_gen.validation import validate_naming

    lcs, routes = validate_naming._known_lcs(), validate_naming._known_routes()
    problems: list = []
    for stage in ledger:
        if phase is not None and stage.phase != phase:
            continue
        if stage.state not in ("completed", "failed"):
            continue  # crashed / never run: the ledger already fails integrity
        problems += validate_naming.problems_in_output(stage.output, stage.name, lcs=lcs, routes=routes)
        if stage.name == "behavioural_matrix":
            for f in validate_matrix.LAST_FAILURES:
                if finding_class(str(f.get("check")), family=True) != CONTENT:
                    continue
                text = validate_matrix.named_finding(f)
                missing = validate_naming.finding_problems(text, lcs, routes)
                if missing:
                    problems.append(f"stage 'behavioural_matrix': {f.get('check')} finding "
                                    f"{text[:160]!r} lacks {'; '.join(missing)} (ruling 52).")
    if problems:
        print(f"  FAIL content_finding_named ({len(problems)}):")
        for p in problems:
            print(f"    - {p}")
    else:
        print("  PASS content_finding_named: every content finding names its lc, a witness seed "
              "(or ruling 52's substitute) and its owed build, and every one is printed")
    return problems


# ─── The verdict (owner ruling 27, batch H2) ─────────────────────────────────

def finding_class_registry_failures() -> list:
    """
    `finding_class_registry_complete`: FINDING_CLASS names exactly the labels the harness
    can emit -- §8's inventory -- in BOTH directions, and nothing else.

    Unclassified-but-emitted is the drift an allowlist suffers silently: a new check would
    reach the verdict as `finding_label_unclassified` only on the day it first FAILS, which
    may be the day it matters. Classified-but-emitted-by-nothing is a stale row that would
    classify a label nobody prints -- including a future check that reuses the name.
    """
    inventory = validate_coverage.harness_assertion_labels() | set(ASSERTIONS)
    problems = []
    for label in sorted(inventory - set(FINDING_CLASS)):
        problems.append(
            f"label {label!r} can be emitted (it is in the §8 inventory) but "
            f"_manifest.FINDING_CLASS does not classify it, so the verdict cannot say "
            f"whether its failure is integrity (exit 1) or content (exit 2). Classify it "
            f"by the rule written above FINDING_CLASS."
        )
    for label in sorted(set(FINDING_CLASS) - inventory):
        problems.append(
            f"_manifest.FINDING_CLASS classifies {label!r}, which no validator declares "
            f"and no check site emits. Fix the spelling against the emitting site or "
            f"delete the row."
        )
    for label, cls in sorted(FINDING_CLASS.items()):
        if cls not in (INTEGRITY, CONTENT):
            problems.append(f"_manifest.FINDING_CLASS[{label!r}] = {cls!r}, which is "
                            f"neither {INTEGRITY!r} nor {CONTENT!r}.")
    return problems


def _classify_verdict(ledger: "StageLedger", phase: Optional[int]):
    """
    (integrity failures, {content label: [stage, ...]}) for every in-scope stage.

    The labels come from what each stage REPORTED (`StageResult.labels`), and each is
    classified by `_manifest.FINDING_CLASS`. A stage that crashed or never ran is the
    ledger's failure (`stage_ledger_complete`), already integrity. A stage that FAILED
    without reporting a single label is integrity too: the verdict cannot tell what kind
    of finding it was, and guessing content would let a harness failure exit 2.
    """
    integrity = []
    content: Dict[str, list] = {}
    for stage in ledger:
        if phase is not None and stage.phase != phase:
            continue
        if stage.state not in ("completed", "failed"):
            continue  # crashed / never run: reported by the ledger as integrity
        family = stage.name == "behavioural_matrix"
        for label in stage.labels:
            cls = finding_class(label, family=family)
            if cls is None:
                integrity.append(
                    f"finding_label_unclassified: stage {stage.name!r} reported "
                    f"'FAIL {label}', a label _manifest.FINDING_CLASS does not name, so "
                    f"whether it is integrity or content is undecided. Treated as "
                    f"integrity until it is classified.")
            elif cls == INTEGRITY:
                integrity.append(f"{label} (stage {stage.name})")
            else:
                # Keyed by the registry row, so a matrix family's axis variants
                # (`window_containment_0.5_range`, `..._max`) are one entry, not dozens.
                key = finding_key(label, family=family)
                content.setdefault(key, [])
                if stage.name not in content[key]:
                    content[key].append(stage.name)
        if stage.state == "failed" and not stage.labels:
            integrity.append(
                f"finding_label_unclassified: stage {stage.name!r} FAILED without "
                f"reporting any `  FAIL <label>` line or structured finding, so the "
                f"verdict cannot tell integrity from content. Treated as integrity.")
    registry = finding_class_registry_failures()
    for problem in registry:
        print(f"  FAIL finding_class_registry_complete: {problem}")
    if not registry:
        print(f"  PASS finding_class_registry_complete: {len(FINDING_CLASS)} label(s) "
              f"classified, equal to the §8 inventory")
    integrity += [f"finding_class_registry_complete: {p}" for p in registry]
    return integrity, content


def _print_verdict(integrity: list, content: Dict[str, list], phase: Optional[int]) -> int:
    """Print both verdicts and return the exit code: 1, else 2, else 0 (ruling 27)."""
    scope = "ALL TESTS" if phase is None else f"PHASE {phase}"
    print("\n--- Verdict (owner ruling 27: 0 green / 2 content findings / 1 integrity) ---")
    unclassified = [i for i in integrity if i.startswith("finding_label_unclassified")]
    for line in unclassified:
        print(f"  FAIL {line}")
    if integrity:
        print(f"  INTEGRITY: FAILED ({len(integrity)}):")
        for line in integrity:
            print(f"    - {line}")
    else:
        print("  INTEGRITY: GREEN (every stage ran to a verdict and no integrity label failed)")
    if content:
        print(f"  CONTENT: {len(content)} label(s) reported findings -- the generator work "
              f"queue; each stage's own output above names them by lc and seed:")
        for label in sorted(content):
            print(f"    - {label} (stage {', '.join(content[label])})")
    else:
        print("  CONTENT: none")

    print("\n======================================================================")
    if integrity:
        print(f"{scope}: INTEGRITY FAILURE (exit 1). The harness cannot vouch for this "
              f"run; fix the integrity findings above before reading content.")
        code = 1
    elif content:
        print(f"{scope}: integrity green, CONTENT FINDINGS REMAIN (exit 2). Harness work "
              f"may stop here; generator work is not done.")
        code = 2
    else:
        print(f"{scope} PASSED SUCCESSFULLY! Praise God!")
        if phase == 1:
            print("Phase 1 is green: every check that needs no agent-authored artifact "
                  "passes, so Phase 2's reviews and attestations can be filed against "
                  "generation that will not move under them.")
        code = 0
    print("======================================================================")
    return code

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Practice Generation — Validation Harness Runner")
    parser.add_argument("--fail-fast", "-f", action="store_true", help="Exit immediately on first validator failure")
    parser.add_argument(
        "--phase", type=int, choices=(1, 2), default=None,
        help="run only one band: 1 = artifact-free (the fix-until-green loop), "
             "2 = needs an agent-authored artifact in validation_reports/. "
             "Omit to run everything.",
    )
    args = parser.parse_args()
    sys.exit(run_all(fail_fast=args.fail_fast, phase=args.phase))
